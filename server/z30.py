"""Picture Control fitting endpoints. All curves can also be generated offline."""
import base64
import io
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from retouch_pipeline.color import CubeLUT
from retouch_pipeline.nikon_np3 import bundled_cloud_recipes, bundled_gr_recipes, parse_nikon_pc
from retouch_pipeline.presets import film_table
from retouch_pipeline.raw_io import RAW_FORMATS
from retouch_pipeline.z30_curve import (PACK, encode_payload, extract_embedded_jpeg, fit_lut_to_z30_curve,
                                        fit_photo_to_z30_curve, preset_pack)

router = APIRouter(prefix="/api/z30", tags=["Z30"])


@router.get("/presets")
def presets():
    return preset_pack()


def _response(result, name):
    payload = encode_payload(name, result["lut"])
    return dict(result, payloadBase64=base64.b64encode(payload).decode("ascii"))


@router.post("/fit-filter")
def fit_filter(filter_id: str = Form(""), curve: UploadFile | None = File(None),
               name: str = Form("PicTune"), mode: Literal["auto", "neutral", "channels", "hybrid"] = Form("auto")):
    try:
        if curve is not None:
            raw = curve.file.read(4_000_001)
            if len(raw) > 4_000_000:
                raise ValueError("滤镜文件超过 4 MB")
            ext = Path(curve.filename or "").suffix.lower()
            if ext == ".cube":
                source = CubeLUT(raw.decode("utf-8-sig"))
            elif ext in (".np3", ".ncp"):
                source = parse_nikon_pc(raw)
            else:
                raise ValueError("请上传 .cube、.np3 或 .ncp")
        else:
            films = json.loads((PACK.parent / "film_pack/catalog.json").read_bytes())
            if any(r["id"] == filter_id for r in films):
                source = film_table(filter_id)
            else:
                source = next((parse_nikon_pc(raw) for row, raw in
                               (*bundled_cloud_recipes(), *bundled_gr_recipes()) if row["id"] == filter_id), None)
            if source is None:
                raise ValueError("请指定内置滤镜 ID 或上传滤镜")
        return _response(fit_lut_to_z30_curve(source, mode), name)
    except (OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/fit-photo")
def fit_photo(image: UploadFile = File(...), name: str = Form("PicTune Photo")):
    try:
        raw = image.file.read(128 * 1024 * 1024 + 1)
        if len(raw) > 128 * 1024 * 1024:
            raise ValueError("参考图超过 128 MiB")
        ext = Path(image.filename or "").suffix.lower()
        if ext in (".heic", ".heif"):
            from pillow_heif import open_heif
            raw = open_heif(io.BytesIO(raw)).to_pillow()
        elif ext in RAW_FORMATS | {".nrw"}:
            raw = extract_embedded_jpeg(raw)
            if raw is None:
                raise ValueError("参考 RAW 文件没有内嵌 JPEG")
        return _response(fit_photo_to_z30_curve(raw), name)
    except (ImportError, OSError, ValueError) as exc:
        raise HTTPException(422, "无法读取参考图或拟合曲线") from exc
