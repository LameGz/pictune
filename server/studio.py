import uuid
from functools import lru_cache
from threading import Semaphore
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
from typing import Literal

import cv2
import numpy as np
from fastapi import APIRouter, Body, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from PIL import Image

from retouch_pipeline.ai_director import APIConfig, direct, offline, test_connection
from retouch_pipeline.color import CubeLUT, display_transform, linear_to_srgb
from retouch_pipeline.creative_posters import (
    ImageRelayConfig,
    build_creative_prompt,
    generate_creative_poster,
    list_creative_styles,
)
from retouch_pipeline.presets import STYLES
from retouch_pipeline import color_transfer
from retouch_pipeline.raw_io import decode, downsize
from retouch_pipeline.recipe import RecipeV2
from retouch_pipeline.scene_classifier import classify
from retouch_pipeline.studio_engine import Frame
from retouch_pipeline.studio_engine import QualityReview, SessionStore, image_url, jpeg, render
from retouch_pipeline.studio_samples import sample

router = APIRouter(prefix="/api/v2")
store = SessionStore()
master_slot = Semaphore(1)
audit_slot = Semaphore(1)
Demo = Literal["landscape", "portrait", "commercial"]


def session(sid):
    try:
        return store.get(sid)
    except KeyError:
        raise HTTPException(404, "这次修图会话已结束，请重新打开照片。") from None


@router.get("/presets")
def presets():
    return {k:dict(name=v.name, description=v.description) for k,v in STYLES.items()}


@lru_cache(maxsize=3)
def thumbnail(kind):
    return jpeg(linear_to_srgb(sample(kind, 580)), 89)


@router.get("/samples/{kind}.jpg")
def sample_preview(kind: Demo):
    return Response(thumbnail(kind), media_type="image/jpeg", headers={"Cache-Control":"max-age=86400"})


@lru_cache(maxsize=8)
def style_thumbnail(preset):
    kind = "portrait" if "portrait" in preset else "commercial" if preset=="commercial_noir" else "landscape"
    source = sample(kind, 236)
    proof = render(Frame(source, classify(source)), RecipeV2(preset_id=preset), {}, audit=False)
    return jpeg(proof.rgb, 86)


@router.get("/presets/{preset}/thumbnail.jpg")
def preset_image(preset: str):
    if preset not in STYLES:
        raise HTTPException(404, "未知风格")
    return Response(style_thumbnail(preset), media_type="image/jpeg", headers={"Cache-Control":"max-age=86400"})


@router.post("/session")
def create(image: UploadFile | None=File(None), demo_type: Demo | None=Form(None)):
    if bool(image) == bool(demo_type):
        raise HTTPException(422, "请选择一张照片或一份样片。")
    try:
        with master_slot:
            s = store.create(image.file if image else None, image.filename if image else "", demo_type)
        return s.payload(True)
    except (ValueError, OSError, cv2.error, Image.DecompressionBombError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/session/{sid}/preview")
def preview(sid: str, revision: int, patch: dict=Body(...)):
    s = session(sid)
    with s.lock:
        if revision != s.revision_number:
            return None
        try:
            recipe = s.recipe.patch(patch)
            frame, _ = s.frame_for(recipe)
            proof = render(frame, recipe, s.tables, audit=False)
            return {"preview":image_url(jpeg(proof.rgb)), "revision":revision}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None


@router.post("/session/{sid}/update")
def update(sid: str, patch: dict=Body(...)):
    s = session(sid)
    with s.lock:
        try:
            if "preset_id" in patch and patch["preset_id"] in STYLES:
                summary = "换上了"+STYLES[patch["preset_id"]].name+"风格。"
            else:
                labels = {"strength":"效果浓淡","warmth":"冷暖氛围","brightness":"整体明暗",
                          "scene_mode":"照片场景","clarity":"通透感","exposure_ev":"底片亮度",
                          "wb_temp":"底片冷暖","wb_tint":"白平衡色调","highlight_mode":"高光恢复",
                          "feather_width_pct":"明暗过渡","theta_deg":"主光方向","dark_ev":"暗侧亮度",
                          "bright_ev":"亮侧亮度","background_ev":"背景亮度","sky_ev":"天空亮度",
                          "sky_dehaze":"天空层次","sky_chroma":"天空蓝色","water_ev":"水面亮度",
                          "foliage_hue":"植被色调","foliage_chroma":"植被浓淡","low_evenness":"肤色均匀度",
                          "mid_blemish":"微瑕柔化","skin_guard":"肤色保护","skin_rosy":"肤色红润度",
                          "skin_ev":"脸部亮度","eye_clarity":"眼部光彩","display_curve":"显示曲线",
                          "lut_id":"导入的色彩风格","lut_strength":"色彩风格浓度"}
                summary = "调整了"+"、".join(dict.fromkeys(labels.get(k,"专业参数") for k in patch))+"。"
            s.commit(patch,summary)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "参数无效："+str(exc)) from None
        return s.payload()


@router.post("/session/{sid}/instruct")
def instruct(sid: str, text: str=Body(embed=True, min_length=1, max_length=800)):
    s = session(sid)
    with s.lock:
        proposal, driver = direct(s,text)
        previous = s.cursor
        try:
            s.commit(proposal.patch,proposal.summary)
        except (ValueError, ArithmeticError, cv2.error):
            local = offline(text,s.recipe)
            try:
                proposal = local.model_copy(update={"summary":"已改用本地调整。"+local.summary})
                s.commit(proposal.patch,proposal.summary)
            except (ValueError, ArithmeticError, cv2.error):
                proposal = local.model_copy(update={"patch":{}, "regions":[],
                                                     "summary":"这次调整未能生成预览，已保留上一版。"})
            driver = "offline_fallback"
        return s.payload() | dict(summary=proposal.summary,regions=proposal.regions,
                                  driver=driver, changed=previous!=s.cursor)


@router.get("/session/{sid}/qa")
def audit(sid: str, revision: int):
    s = session(sid)
    with audit_slot:
        return s.audit_preview(revision)


@router.post("/session/{sid}/undo")
def undo(sid: str):
    s = session(sid)
    with s.lock:
        s.move(-1)
        return s.payload()


@router.post("/session/{sid}/redo")
def redo(sid: str):
    s = session(sid)
    with s.lock:
        s.move(1)
        return s.payload()


@router.post("/session/{sid}/lut")
def upload_lut(sid: str, file: UploadFile=File(...)):
    s = session(sid)
    with s.lock:
        try:
            table = CubeLUT(file.file.read().decode("utf-8-sig"))
            key = uuid.uuid4().hex
            s.tables[key] = table
            s.commit(dict(lut_id=key,lut_strength=100),"应用了导入的色彩风格。")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return s.payload()


@router.post("/session/{sid}/reference")
def set_reference(sid: str, file: UploadFile=File(...), strength: int=Form(80, ge=0, le=100)):
    s = session(sid)
    with s.lock, master_slot:
        try:
            with TemporaryDirectory() as folder:
                path = Path(folder) / ("reference" + Path(file.filename or "").suffix.lower())
                with path.open("wb") as dest:
                    shutil.copyfileobj(file.file, dest)
                linear, meta = decode(path)
                small = downsize(linear, 512)
                if meta["kind"] == "RAW" and not meta["fallback_embedded_jpeg"]:
                    small = display_transform(small)
                stats = color_transfer.measure(small)
            key = uuid.uuid4().hex
            s.tables[key] = stats
            try:
                s.commit(dict(reference_id=key, reference_strength=strength), "应用了参考图的光色。")
            except Exception:
                del s.tables[key]
                raise
        except (ValueError, OSError, cv2.error, Image.DecompressionBombError) as exc:
            raise HTTPException(422, str(exc)) from None
        return s.payload()


@router.delete("/session/{sid}/reference")
def clear_reference(sid: str):
    s = session(sid)
    with s.lock:
        s.commit(dict(reference_id=None), "清除了参考图。")
        return s.payload()


@router.get("/session/{sid}/layer/{name}")
def layer(sid: str, name: str):
    s = session(sid)
    with s.lock:
        if name not in s.result.layers:
            raise HTTPException(404, "当前场景没有这张图层")
        pixels = np.rint(np.clip(s.result.layers[name],0,1)*255).astype(np.uint8)
        heat = cv2.applyColorMap(pixels, cv2.COLORMAP_VIRIDIS)
        return Response(cv2.imencode(".jpg",heat)[1].tobytes(), media_type="image/jpeg",
                        headers={"Cache-Control":"no-store"})


@router.get("/session/{sid}/detail")
def detail(sid: str, x: float=Query(.5,ge=0,le=1), y: float=Query(.5,ge=0,le=1)):
    s = session(sid)
    with s.lock, master_slot:
        linear, result = s.full_result()
        h, w = linear.shape[:2]
        side = min(240, h, w)
        left = int(np.clip(round(x*w)-side//2, 0, w-side))
        top = int(np.clip(round(y*h)-side//2, 0, h-side))
        crop = np.s_[top:top+side, left:left+side]
        before = linear[crop]
        if s.frame.scene_referred():
            before = display_transform(before)
        return dict(original=image_url(jpeg(linear_to_srgb(before),98)),
                    preview=image_url(jpeg(result.rgb[crop],98)), size=side, origin=[left,top])


@router.post("/session/{sid}/export")
def export(sid: str, format: Literal["jpg","tiff16","png"]="jpg"):
    s = session(sid)
    with s.lock, master_slot:
        try:
            data = s.export(format)
        except QualityReview as exc:
            raise HTTPException(409,dict(message=str(exc),qa=exc.report)) from None
    ext, mime = {"jpg": ("jpg", "image/jpeg"), "png": ("png", "image/png"), "tiff16": ("tif", "image/tiff")}[format]
    return Response(data, media_type=mime,
                    headers={"Content-Disposition":f'attachment; filename="studio-photo.{ext}"'})


def parse_config(values):
    try:
        return APIConfig.model_validate(values)
    except ValueError:
        raise HTTPException(422, "接口地址、模型名称或隐私设置无效。") from None


@router.post("/session/{sid}/api-config")
def configure(sid: str, values: object=Body(...)):
    config = parse_config(values)
    s = session(sid)
    with s.lock:
        s.api_config = config
    return dict(privacy=config.privacy, configured=True)


@router.post("/api-config/test")
def probe(values: object=Body(...)):
    ok, message = test_connection(parse_config(values))
    return dict(ok=ok,message=message)


@router.get("/creative/styles")
def creative_styles():
    return {"styles": list_creative_styles()}


@router.post("/creative/prompt")
def creative_prompt(payload: dict=Body(...)):
    style_id = str(payload.get("style_id") or "")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    include_full = bool(payload.get("include_full_skill", False))
    try:
        prompt = build_creative_prompt(style_id, params, include_full_skill=include_full)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"style_id": style_id, "prompt": prompt}


@router.post("/creative/generate")
def creative_generate(
    style_id: str=Form(...),
    base_url: str=Form(...),
    model_id: str=Form(...),
    api_key: str=Form(""),
    protocol: str=Form("auto"),
    params_json: str=Form("{}"),
    session_id: str | None=Form(None),
    image: UploadFile | None=File(None),
):
    import json as _json
    import httpx as _httpx

    try:
        params = _json.loads(params_json) if params_json else {}
        if not isinstance(params, dict):
            raise ValueError("params_json 必须是 JSON 对象")
    except ValueError as exc:
        raise HTTPException(422, f"风格参数无效：{exc}") from None

    if image is not None:
        src_bytes = image.file.read()
    elif session_id:
        s = session(session_id)
        with s.lock:
            src_bytes = s.source.read_bytes()
    else:
        raise HTTPException(422, "请先打开一张照片或上传图片。")

    relay = ImageRelayConfig(
        base_url=base_url.strip(),
        api_key=api_key.strip(),
        model_id=model_id.strip(),
        protocol=protocol.strip() or "auto",
    )
    try:
        out = generate_creative_poster(src_bytes, style_id, relay, params)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (_httpx.HTTPError, RuntimeError) as exc:
        raise HTTPException(502, f"中转站出图失败：{exc}") from None
    return {k: v for k, v in out.items() if k != "image_bytes"}
