"""The director can propose recipe values. All image processing stays local."""
import base64
import json
import math
import re
from typing import Literal
from urllib.parse import urlsplit

import httpx
import cv2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .raw_io import downsize
from .recipe import RecipeV2
from .studio_engine import jpeg, render


class APIConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    base_url: str = "http://localhost:11434/v1"
    api_key: SecretStr = SecretStr("")
    model: str = Field("llava", min_length=1, max_length=160)
    privacy: Literal["offline", "stats_only", "preview_768"] = "offline"
    second_look: bool = False

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value):
        url = urlsplit(value.strip())
        if (url.scheme not in {"http","https"} or not url.hostname or url.username or
                url.password or url.query or url.fragment):
            raise ValueError("请填写兼容接口地址")
        return value.strip().rstrip("/")

    @property
    def endpoint(self):
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if self.base_url.endswith("/v1") or urlsplit(self.base_url).path.strip("/"):
            return self.base_url+"/chat/completions"
        return self.base_url+"/v1/chat/completions"


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    patch: dict
    summary: str = Field(min_length=1, max_length=240)
    regions: list[str] = Field(max_length=8)


FIELDS = RecipeV2.model_json_schema()["properties"]
EDITABLE = {k:v for k,v in FIELDS.items() if k not in {"lut_id","reference_id","high_freq_gain"}}


def checked(recipe, proposal):
    p = Proposal.model_validate(proposal)
    changes = {}
    for key, value in p.patch.items():
        if key not in EDITABLE:
            raise ValueError("未知修图参数")
        spec = EDITABLE[key]
        if key == "theta_deg" and value != "auto":
            spec = next(s for s in spec["anyOf"] if s.get("type")=="number")
        if spec.get("type") in {"integer","number"}:
            if type(value) not in {int,float} or not math.isfinite(value):
                raise ValueError("参数必须是有效数字")
            value = max(spec["minimum"], min(spec["maximum"], value))
            if spec["type"] == "integer":
                value = round(value)
        elif spec.get("type") == "boolean" and type(value) is not bool:
            raise ValueError("开关值无效")
        changes[key] = value
    recipe.patch(changes)
    return Proposal(patch=changes, summary=p.summary, regions=p.regions)


def offline(text, recipe):
    patch, notes, regions = {}, [], []
    def apply(message, region, **changes):
        patch.update(changes)
        notes.append(message)
        if region not in regions:
            regions.append(region)
    if re.search("还原自然|恢复默认|回到自然|恢复自然", text):
        defaults = RecipeV2().model_dump(include=set(EDITABLE))
        apply("恢复了自然底色", "全图", **defaults)
    if re.search("亮一点|亮一些|亮些|提亮画面|明亮|太暗", text) and not re.search("脸.{0,3}亮一点",text):
        apply("调亮了画面","全图",brightness=recipe.brightness+14)
    if re.search("暗一点|暗一些|太亮|压暗画面",text) and "背景" not in text:
        apply("调暗了画面","全图",brightness=recipe.brightness-14)
    if re.search("通透|质感强|去灰|去雾",text):
        apply("让层次更清晰","全图",clarity=recipe.clarity+20,dehaze=recipe.dehaze+22)
    if re.search("天空|天更蓝",text):
        apply("压住天空高光，增加蓝色层次","天空",sky_ev=recipe.sky_ev-.22, blue_lum=recipe.blue_lum-12,
              sky_dehaze=recipe.sky_dehaze+.16,sky_chroma=recipe.sky_chroma+.08)
    if re.search("红润|气色|肤色|白皙|人脸|脸亮",text):
        apply("柔和提亮脸部，保留自然肤色","皮肤",skin_guard=True,
              orange_lum=recipe.orange_lum+12, orange_sat=recipe.orange_sat-8,
              skin_rosy=recipe.skin_rosy+.20,skin_ev=recipe.skin_ev+.12)
    if re.search("淡一点|淡雅|别太假|太浓|自然一点",text):
        apply("减淡了风格效果","全图",strength=recipe.strength-18)
    if "胶片" in text:
        apply("换上温柔胶片风格","全图",preset_id="gold_film")
    if "电影感" in text or "青橙" in text:
        apply("换上青橙电影光色", "全图", preset_id="cinestill_cinema")
    if "日系" in text:
        apply("换上清透的日系光色", "全图", preset_id="fresh_jp_portrait")
    if re.search("暗部.{0,4}空气感|抬黑", text):
        apply("轻抬黑场，保留暗部层次", "暗部", blacks=recipe.blacks+20)
    if re.search("暖|温柔一点",text):
        apply("让光线更温暖","全图",warmth=recipe.warmth+18)
    if re.search("冷一点|冷调|冷些|凉一点",text):
        apply("调出清凉氛围","全图",warmth=recipe.warmth-18)
    if re.search("高级暗调|商业暗调",text):
        apply("换上高级商业暗调","全图",preset_id="commercial_noir")
    if re.search("深邃|背景.{0,3}暗|压暗背景",text):
        apply("压低了背景亮度","背景",background_ev=recipe.background_ev-.35)
    if not notes:
        return Proposal(patch={}, summary="还没听懂这句话。可以试试“亮一点”或“天空更蓝”。", regions=[])
    return checked(recipe, dict(patch=patch,summary="已"+"，".join(notes)+"。",regions=regions))


def chat(config, messages, transport=None, structured=False):
    headers = {}
    key = config.api_key.get_secret_value()
    if key:
        headers["Authorization"] = "Bearer "+key
    body = dict(model=config.model, messages=messages, max_tokens=480, temperature=.1)
    # The schema is also in the prompt for text-only compatible gateways.
    if structured:
        body["response_format"] = {"type":"json_object"}
    with httpx.Client(timeout=httpx.Timeout(12, connect=4), transport=transport, trust_env=False) as client:
        response = client.post(config.endpoint, json=body, headers=headers)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]


def test_connection(config, transport=None):
    if config.privacy=="offline":
        return True, "纯本地模式已就绪。"
    try:
        chat(config,[{"role":"user","content":"Reply OK."}],transport)
        return True, "连接成功，可以使用这台模型。"
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return False, "连接失败，请检查地址、模型名和密钥。"


def direct(session, text, transport=None):
    config = session.api_config
    recipe = session.recipe
    if config is None or config.privacy=="offline":
        return offline(text, recipe), "offline"
    schema = Proposal.model_json_schema()
    schema["properties"]["patch"] = dict(type="object", properties=EDITABLE, additionalProperties=False)
    system = "你是摄影调色师。仅返回符合此 Schema 的 JSON。patch 使用绝对目标值，summary 与 regions 用简短中文。"+json.dumps(schema,ensure_ascii=False)
    stats = dict(scene=session.scene.mode,histogram=session.scene.histogram,
                 sky_fraction=session.scene.sky_fraction,foliage_fraction=session.scene.foliage_fraction)
    def look(current, rgb, review):
        prompt = json.dumps(dict(request=text, statistics=stats, recipe=current.model_dump(exclude={"lut_id", "reference_id"}),
                                 review=review), ensure_ascii=False)
        content = [{"type":"text","text":prompt}]
        if config.privacy=="preview_768":
            data = jpeg(downsize(rgb,768), 82)
            url = "data:image/jpeg;base64,"+base64.b64encode(data).decode("ascii")
            content.append({"type":"image_url","image_url":{"url":url}})
        messages = [{"role":"system","content":system},
                    {"role":"user","content":content if len(content)>1 else prompt}]
        return checked(current,json.loads(chat(config,messages,transport,True)))
    try:
        first = look(recipe,session.result.rgb,False)
        if config.privacy=="preview_768" and config.second_look:
            proposed = recipe.patch(first.patch)
            frame, _ = session.frame_for(proposed)
            second = look(proposed,render(frame,proposed,session.tables,audit=False).rgb,True)
            if second.patch:
                first = Proposal(patch=first.patch | second.patch, summary=second.summary,
                                 regions=list(dict.fromkeys(first.regions+second.regions))[:8])
        return first, "api"
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, ArithmeticError, cv2.error):
        local = offline(text,recipe)
        return local.model_copy(update={"summary":"外部模型暂时不可用。"+local.summary}), "offline_fallback"
