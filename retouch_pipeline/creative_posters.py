"""Creative design-poster style modules + pluggable Image 2.5 relay client.

Encapsulates:
  1. scenes-gathered-zine-v1-3      (from Zeejay0/gathered-scenes-zine-skill, Personal Non-Commercial)
  2. scene-distillation-zine-v1-3   (from Zeejay0/gathered-scenes-zine-skill, Personal Non-Commercial)
  3. morandi-cinematic-poster       (from Zeejay0/gathered-scenes-zine-skill, Personal Non-Commercial)
  4. ink-postcard-split             (vertical 50/50 matte cream art-book postcard + ink wash deconstruction)
  5. surreal-pop-collage            (vertical 3:4 surreal flat matte pop collage)

Supports calling an external Image 2.5 / multimodal image-edit relay endpoint
(OpenAI /v1/images/edits, OpenAI-compatible /v1/chat/completions image-out, or
Gemini native generateContent) once the user configures base_url, api_key, and model_id.
"""

from __future__ import annotations

import base64
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / "skills_hub" / "gathered-scenes-zine-skill" / "skills"


@dataclass(frozen=True)
class CreativeStyleSpec:
    id: str
    name: str
    subtitle: str
    aspect_ratio: str
    license_note: str
    attribution: str | None = None
    skill_md_relpath: str | None = None
    extra_fields: tuple[dict[str, Any], ...] = ()

    def load_skill_markdown(self) -> str:
        if not self.skill_md_relpath:
            return ""
        path = SKILLS_ROOT / self.skill_md_relpath
        if path.exists():
            return path.read_text(encoding="utf-8")
        return ""

    def to_public_dict(self) -> dict[str, Any]:
        skill_available = True
        if self.skill_md_relpath:
            skill_available = (SKILLS_ROOT / self.skill_md_relpath).exists()
        return {
            "id": self.id,
            "name": self.name,
            "subtitle": self.subtitle,
            "aspect_ratio": self.aspect_ratio,
            "license_note": self.license_note,
            "attribution": self.attribution,
            "skill_installed": skill_available,
            "extra_fields": list(self.extra_fields),
        }


CREATIVE_STYLES: dict[str, CreativeStyleSpec] = {
    "scenes-gathered-zine-v1-3": CreativeStyleSpec(
        id="scenes-gathered-zine-v1-3",
        name="拾景纸刊 · 实景撕纸拼贴",
        subtitle="保留真实摄影锚点 + 顺应物势手撕纤维边 + 抽象纸面插画 + 单一跨界印刷色",
        aspect_ratio="3:5",
        license_note="个人非商业许可（Gathered Scenes Zine Personal Non-Commercial License v1.0 · @Zeejay0）",
        attribution="Visual Skill by @Zeejay0",
        skill_md_relpath="scenes-gathered-zine-v1-3/SKILL.md",
        extra_fields=(
            {"key": "mood", "label": "海报情绪 / 氛围", "placeholder": "例如：安静克制、海风与远方、秋日余温"},
            {"key": "accent_color", "label": "跨界印刷主色（可选）", "placeholder": "留空自动判断，或填：朱红 / 钴蓝 / 亮橙"},
            {"key": "micro_text", "label": "留白微型打字机文字（可选）", "placeholder": "默认英文短词，如 Stillness / After the rain"},
            {"key": "language", "label": "文字语言", "options": ["en", "zh", "bilingual"], "default": "en"},
        ),
    ),
    "scene-distillation-zine-v1-3": CreativeStyleSpec(
        id="scene-distillation-zine-v1-3",
        name="拾景纸刊 · 影像蒸馏插画",
        subtitle="不保留原照片像素，提炼情绪张力与视觉隐喻重构为极简纸面编辑插画",
        aspect_ratio="3:5",
        license_note="个人非商业许可（Gathered Scenes Zine Personal Non-Commercial License v1.0 · @Zeejay0）",
        attribution="Visual Skill by @Zeejay0",
        skill_md_relpath="scene-distillation-zine-v1-3/SKILL.md",
        extra_fields=(
            {"key": "mood", "label": "情绪命题 / 张力", "placeholder": "例如：靠近与错过、庇护与孤独、冬日静谧"},
            {"key": "solid_color_block", "label": "单色块模式", "type": "boolean", "default": False},
            {"key": "micro_text", "label": "画面文字（可选）", "placeholder": "留空由模型按画面情绪拟定"},
        ),
    ),
    "morandi-cinematic-poster": CreativeStyleSpec(
        id="morandi-cinematic-poster",
        name="莫兰迪电影排版海报",
        subtitle="100% 锁定原图画质与色彩，仅以电影级字体排版、留白与局部前后遮挡建立海报感",
        aspect_ratio="3:4",
        license_note="个人非商业许可（Gathered Scenes Zine Personal Non-Commercial License v1.0 · @Zeejay0）",
        attribution="Visual Skill by @Zeejay0",
        skill_md_relpath="morandi-cinematic-poster-zeejay/SKILL.md",
        extra_fields=(
            {"key": "mood", "label": "影片情绪 / 调性", "placeholder": "例如：文艺静谧、都市孤独、旅行纪实"},
            {"key": "title", "label": "片名标题（可选）", "placeholder": "留空自动拟定 1–4 词原创片名"},
            {"key": "tagline", "label": "副标 / 标语（可选）", "placeholder": "例如：A STUDY OF LIGHT AND STONE"},
        ),
    ),
    "ink-postcard-split": CreativeStyleSpec(
        id="ink-postcard-split",
        name="哑光米白 · 二分水墨画册明信片",
        subtitle="上半区零改动保留高清实景摄影，下半区米白留白水墨扁平几何重构 + 极简英文排版",
        aspect_ratio="3:4",
        license_note="用户自定义提示词模板（可自由使用）",
        extra_fields=(
            {"key": "title", "label": "衬线手写英文标题（可选）", "placeholder": "例如：Still Water"},
            {"key": "subtitle", "label": "无衬线英文短句（可选）", "placeholder": "例如：A quiet study of eastern rooftops after rain"},
            {"key": "mood", "label": "整体氛围补充（可选）", "placeholder": "例如：清冷克制、东方建筑美学"},
        ),
    ),
    "surreal-pop-collage": CreativeStyleSpec(
        id="surreal-pop-collage",
        name="超现实波普平涂拼贴",
        subtitle="3:4 竖版 · 保留主体原色 + 大块哑光平涂背景 + 唯一源自原图的巨物 + 弧线小元素与白色手绘涂鸦",
        aspect_ratio="3:4",
        license_note="用户自定义提示词模板（可自由使用）",
        extra_fields=(
            {"key": "subject", "label": "保留的主体（可选）", "placeholder": "留空自动识别原图核心主体，如：the woman / the cat"},
            {"key": "subject_constraint", "label": "主体细节约束（可选）", "placeholder": "例如：hands empty, no props"},
            {"key": "bg_blocks", "label": "2–3 个哑光平涂背景色块（可选）", "placeholder": "例如：flat matte dark emerald & warm brown irregular blocks"},
            {"key": "giant_element", "label": "唯一巨物（源自原图，可选）", "placeholder": "留空自动从原图提取，如：one giant ice cream cone"},
            {"key": "small_arc", "label": "弧线排列小元素群（可选）", "placeholder": "留空自动从原图提取"},
        ),
    ),
}


def list_creative_styles() -> list[dict[str, Any]]:
    return [spec.to_public_dict() for spec in CREATIVE_STYLES.values()]


def build_creative_prompt(style_id: str, params: dict[str, Any] | None = None, *, include_full_skill: bool = False) -> str:
    """Compile a self-contained, pixel-concrete generation prompt for a creative poster style."""
    if style_id not in CREATIVE_STYLES:
        raise ValueError(f"未知创意海报风格: {style_id}")
    spec = CREATIVE_STYLES[style_id]
    p = params or {}

    if style_id == "scenes-gathered-zine-v1-3":
        mood = (p.get("mood") or "").strip()
        accent = (p.get("accent_color") or "").strip()
        micro_text = (p.get("micro_text") or "").strip()
        language = (p.get("language") or "en").strip().lower()
        lang_rule = {
            "en": "仅使用极简英文微型文字（1–5 词，不要中文）",
            "zh": "仅使用极简中文微型文字（不超过 8 个汉字）",
            "bilingual": "使用克制的中英双语微型排版（主次分明，绝不做成大标题）",
        }.get(language, "默认英文微型文字")

        lines = [
            "请将上传的照片转化为一张竖版 3:5 比例的「拾景纸刊（Gathered Scenes Zine v1.3）」实景撕纸拼贴海报，严格遵循以下要求：",
            "1. 叙事焦点与顺应物势的撕纸成界：先判断照片真正的叙事焦点，根据焦点设计不规则手工撕纸撕口，不预设照片必须占 35% 或 50%，允许只保留人物、局部水面或建筑群。撕口必须沿海岸、水线、树冠、建筑轮廓或透视对角线自然发展（采用轮廓顺应、空间分割或焦点开窗之一），呈现清晰的锯齿、裸露温暖纸张纤维须边与轻微磨损。明确禁止矩形贴图、均匀白边、贴纸描边、数码蒙版感、发光或 3D 投影。",
            "2. 真景为锚、插画成场：撕裂区域内严格保留真实摄影主体、空间关系与原生质感；撕口外大面积区域（约 60%–75% 画面空间）为暖米白哑光做旧艺术纸与中度抽象的同源场景插画。撕口附近先短暂保留原照片色彩，再自然过渡为网点、干刷、粗墨块或丝网印刷语言，大幅压缩树叶/杂物等细碎细节，让大面积纸张留白成为主动设计元素。",
            "3. 单一跨界印刷主色：除中性墨色与纸底色外，仅引入一种高饱和度的印刷色彩作为构图骨架，并用一条连续色彩形块或运动轨迹跨越撕纸边界连接真实摄影与纸面插画（绝不做孤立装饰色块）。",
            f"4. 纸面物理质感与微型打字机文字：纯二维平面扫描质感，带有细腻纸纤维、克制印刷噪点与油墨吸附感。在安静留白边缘添加一处极小的复古打字机字体微型文字（占画高约 1.5%–3%，融入纸纹，禁止现代光洁数码字体）；语言规则：{lang_rule}。",
        ]
        if accent:
            lines.append(f"5. 指定跨界印刷主色：{accent}。")
        if micro_text:
            lines.append(f"6. 指定微型文字内容（原样保留，不要改写）：{micro_text}。")
        if mood:
            lines.append(f"7. 海报传达的情绪方向：{mood}。")
        if include_full_skill:
            skill_md = spec.load_skill_markdown()
            if skill_md:
                lines.append("\n--- 参考完整 Skill 规范 (scenes-gathered-zine-v1-3) ---\n" + skill_md)
        return "\n".join(lines)

    if style_id == "scene-distillation-zine-v1-3":
        mood = (p.get("mood") or "").strip()
        micro_text = (p.get("micro_text") or "").strip()
        solid_mode = bool(p.get("solid_color_block", False))
        lines = [
            "请以「影像蒸馏 · Scene Distillation Zine v1.3」将上传照片重新创作为一张极简纸面编辑插画海报（竖版 3:5，横构图源图可用 5:3）：",
            "1. 不在成品中保留原始摄影像素，仅以照片作为语义与情绪来源，提取核心命题、情绪张力与一个源自现场的视觉隐喻，大幅删减 65%–90% 写实细节。",
            "2. 采用 68%–85% 温暖米白艺术纸留白 + 剪纸块面/干墨剪影/断裂轮廓等纯二维版画插画语言，禁止写实明暗、3D 投影、贴纸描边或卡通甜腻风。",
            "3. 色彩策略：" + ("严格启用【单色块模式】：仅用一片连续高饱和色块，其余全部采用中性墨色与纸白。" if solid_mode else "采用标准单主色策略：中性墨色搭配一种明确的高纯度印刷色作为视线锚点与平衡结构。"),
        ]
        if mood:
            lines.append(f"4. 核心表达情绪 / 命题：{mood}。")
        if micro_text:
            lines.append(f"5. 指定文字（原样保留）：{micro_text}。")
        if include_full_skill:
            skill_md = spec.load_skill_markdown()
            if skill_md:
                lines.append("\n--- 参考完整 Skill 规范 (scene-distillation-zine-v1-3) ---\n" + skill_md)
        return "\n".join(lines)

    if style_id == "morandi-cinematic-poster":
        mood = (p.get("mood") or "").strip()
        title = (p.get("title") or "").strip()
        tagline = (p.get("tagline") or "").strip()
        lines = [
            "请将上传照片制作成一张竖版 3:4「莫兰迪电影排版海报（Morandi Cinematic Poster）」：",
            "1. 严格锁定原始照片底版（LOCKED SOURCE PHOTO）：除文字字形区域外，禁止重绘、调色、磨皮、加全局纸纹、改光照或改动人物与建筑结构。",
            "2. 完全通过电影级片名设计、3–4 级清晰字号层级、负空间对齐与 1–3 处自然的前后景主体遮挡关系建立剧场海报质感；严禁添加边框、胶带、假电影节桂冠、星星、贴纸、发光或厚重投影。",
            "3. 使用低饱和度莫兰迪取色（从原图采样），大标题允许在字形内部带有克制纸纤维/活版压印质感，所有小字保持清晰可读且避开人脸、眼睛与杂乱纹理。",
        ]
        if title:
            lines.append(f"4. 指定主片名：{title}。")
        if tagline:
            lines.append(f"5. 指定副标 / 标语：{tagline}。")
        if mood:
            lines.append(f"6. 电影氛围调性：{mood}。")
        if include_full_skill:
            skill_md = spec.load_skill_markdown()
            if skill_md:
                lines.append("\n--- 参考完整 Skill 规范 (morandi-cinematic-poster-zeejay) ---\n" + skill_md)
        return "\n".join(lines)

    if style_id == "ink-postcard-split":
        title = (p.get("title") or "").strip()
        subtitle = (p.get("subtitle") or "").strip()
        mood = (p.get("mood") or "").strip()
        lines = [
            "一张采用竖向二分构图的哑光米白画册明信片（竖版 3:4）：",
            "上半区（实景）：严格保留上传图片的高清写实摄影原貌。完全沿用原始景物的空间布局、物理轮廓及原生低饱和度配色，零改动，维持原生光影质感。",
            "下半区（水墨重构）：独立的米色留白区域，置入水墨扁平重构插画。提取上半部分全部景物，将其解构为极简几何形态。运用分层平涂的柔和色块，结合毛笔淡墨的晕染笔触，彻底摒弃锐利硬边。严格复刻原图整体色彩调性，但完全剔除所有细碎纹理、冗余杂物及复杂光影，仅保留纯粹的结构神韵。",
            "排版文字：画面最底端，底部居中排版。首行为优雅的衬线手写体英文标题，次行为字号更小的无衬线英文描述短句。",
            "整体质感：基于米白哑光特种纸底色，贯彻大面积留白理念。遵循极简主义东方建筑风景研究的版式逻辑，呈现出干净、克制、高级且具有学术感的视觉效果，无任何多余装饰元素。",
        ]
        if title:
            lines.append(f"首行英文标题请使用：{title}")
        if subtitle:
            lines.append(f"次行英文描述短句请使用：{subtitle}")
        if mood:
            lines.append(f"氛围补充：{mood}")
        return "\n".join(lines)

    # surreal-pop-collage
    subject = (p.get("subject") or "the main subject from the photo").strip()
    constraint = (p.get("subject_constraint") or "").strip()
    bg_blocks = (p.get("bg_blocks") or "2-3 huge flat matte irregular color blocks harmonized with the subject").strip()
    giant = (p.get("giant_element") or "one impossible giant iconic element derived directly from the original photo").strip()
    small_arc = (p.get("small_arc") or "small photo-derived motifs").strip()
    parts = [
        "surreal pop collage, vertical 3:4,",
        f"keep {subject} clearly recognizable, keep its original colors intact,",
    ]
    if constraint:
        parts.append(f"{constraint},")
    parts.extend([
        f"the background replaced by huge flat matte color shapes: {bg_blocks},",
        f"one impossible giant element: {giant},",
        f"{small_arc} in graduated sizes following an arc,",
        "a few white hand-drawn graffiti strokes,",
        "flat matte colors, no gradients, no shadows, no text, no watermark.",
    ])
    return " ".join(parts)


@dataclass
class ImageRelayConfig:
    base_url: str
    api_key: str
    model_id: str
    protocol: str = "auto"  # auto | images_edits | chat_multimodal | gemini_native
    timeout_sec: float = 120.0
    extra_headers: dict[str, str] = field(default_factory=dict)


def _normalize_image_bytes(image_bytes: bytes, max_side: int = 1600) -> tuple[bytes, str]:
    with Image.open(io.BytesIO(image_bytes)) as im:
        im = im.convert("RGB")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue(), "image/png"


def _extract_image_from_payload(payload: dict[str, Any], client: httpx.Client) -> tuple[bytes, str]:
    """Parse image bytes from common OpenAI / NewAPI / OneAPI / Gemini relay JSON responses."""
    # 1. OpenAI Images API format: {"data": [{"b64_json": "..."} or {"url": "..."}]}
    data_list = payload.get("data")
    if isinstance(data_list, list) and data_list:
        first = data_list[0]
        if isinstance(first, dict):
            if first.get("b64_json"):
                return base64.b64decode(first["b64_json"]), "image/png"
            if first.get("url"):
                r = client.get(first["url"])
                r.raise_for_status()
                return r.content, r.headers.get("content-type", "image/png").split(";")[0]

    # 2. Gemini native format: {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": ..., "data": ...}}]}}]}
    candidates = payload.get("candidates")
    if isinstance(candidates, list):
        for cand in candidates:
            parts = cand.get("content", {}).get("parts", []) if isinstance(cand, dict) else []
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data") if isinstance(part, dict) else None
                if isinstance(inline, dict) and inline.get("data"):
                    mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                    return base64.b64decode(inline["data"]), mime

    # 3. OpenAI Chat Completions multimodal / relay image-out format
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        msg = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
        # 3a. message.images (some OpenRouter / NewAPI relays)
        imgs = msg.get("images")
        if isinstance(imgs, list) and imgs:
            item = imgs[0]
            url = item.get("image_url", {}).get("url") if isinstance(item, dict) else (item if isinstance(item, str) else None)
            if url:
                return _decode_url_or_data_uri(url, client)
        # 3b. message.content list or markdown string
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "image_url":
                    url = part.get("image_url", {}).get("url") if isinstance(part.get("image_url"), dict) else part.get("image_url")
                    if url:
                        return _decode_url_or_data_uri(url, client)
                if part.get("b64_json"):
                    return base64.b64decode(part["b64_json"]), "image/png"
                if isinstance(part.get("text"), str):
                    found = _find_image_in_text(part["text"], client)
                    if found:
                        return found
        elif isinstance(content, str):
            found = _find_image_in_text(content, client)
            if found:
                return found

    raise RuntimeError(f"中转站响应中未找到图片数据，返回键: {list(payload.keys())}")


def _decode_url_or_data_uri(url: str, client: httpx.Client) -> tuple[bytes, str]:
    m = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", url.strip(), re.DOTALL)
    if m:
        return base64.b64decode(m.group(2)), m.group(1)
    r = client.get(url.strip())
    r.raise_for_status()
    return r.content, r.headers.get("content-type", "image/png").split(";")[0]


def _find_image_in_text(text: str, client: httpx.Client) -> tuple[bytes, str] | None:
    data_match = re.search(r"data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\s]+)", text)
    if data_match:
        return base64.b64decode(re.sub(r"\s+", "", data_match.group(2))), data_match.group(1)
    md_url = re.search(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", text)
    if md_url:
        return _decode_url_or_data_uri(md_url.group(1), client)
    bare_url = re.search(r"(https?://[^\s)\"']+\.(?:png|jpg|jpeg|webp)(?:\?[^\s)\"']*)?)", text, re.IGNORECASE)
    if bare_url:
        return _decode_url_or_data_uri(bare_url.group(1), client)
    return None


def generate_creative_poster(
    image_bytes: bytes,
    style_id: str,
    relay: ImageRelayConfig,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a creative poster via the configured Image 2.5 relay API."""
    if not relay.base_url or not relay.model_id:
        raise ValueError("请先配置 Image 2.5 中转站地址 (base_url) 与模型 ID (model_id)")

    spec = CREATIVE_STYLES[style_id]
    prompt = build_creative_prompt(style_id, params)
    png_bytes, mime = _normalize_image_bytes(image_bytes)
    base = relay.base_url.rstrip("/")

    headers = {"Authorization": f"Bearer {relay.api_key}"} if relay.api_key else {}
    headers.update(relay.extra_headers)

    protocol = relay.protocol
    if protocol == "auto":
        if "generativelanguage" in base or ":generateContent" in base:
            protocol = "gemini_native"
        elif any(tok in relay.model_id.lower() for tok in ("gemini", "nano-banana", "image-2.5", "image2.5", "doubao")):
            protocol = "chat_multimodal"
        else:
            protocol = "images_edits"

    with httpx.Client(timeout=relay.timeout_sec, follow_redirects=True) as client:
        if protocol == "images_edits":
            endpoint = f"{base}/images/edits" if not base.endswith("/images/edits") else base
            files = {"image": ("source.png", png_bytes, mime)}
            data = {"model": relay.model_id, "prompt": prompt, "n": "1", "response_format": "b64_json"}
            resp = client.post(endpoint, headers=headers, files=files, data=data)
            if resp.status_code in (400, 404, 405, 415) and relay.protocol == "auto":
                protocol = "chat_multimodal"
            else:
                resp.raise_for_status()
                out_bytes, out_mime = _extract_image_from_payload(resp.json(), client)
                return _pack_result(spec, prompt, protocol, out_bytes, out_mime)

        if protocol == "chat_multimodal":
            endpoint = f"{base}/chat/completions" if not base.endswith("/chat/completions") else base
            b64_src = base64.b64encode(png_bytes).decode("ascii")
            body = {
                "model": relay.model_id,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64_src}"}},
                        ],
                    }
                ],
                "max_tokens": 2048,
            }
            resp = client.post(endpoint, headers={**headers, "Content-Type": "application/json"}, json=body)
            resp.raise_for_status()
            out_bytes, out_mime = _extract_image_from_payload(resp.json(), client)
            return _pack_result(spec, prompt, protocol, out_bytes, out_mime)

        if protocol == "gemini_native":
            endpoint = (
                base
                if ":generateContent" in base
                else f"{base}/v1beta/models/{relay.model_id}:generateContent"
            )
            b64_src = base64.b64encode(png_bytes).decode("ascii")
            qparams = {"key": relay.api_key} if relay.api_key and "Authorization" not in relay.extra_headers else {}
            body = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inlineData": {"mimeType": mime, "data": b64_src}},
                        ]
                    }
                ],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
            }
            resp = client.post(endpoint, params=qparams, headers={"Content-Type": "application/json", **relay.extra_headers}, json=body)
            resp.raise_for_status()
            out_bytes, out_mime = _extract_image_from_payload(resp.json(), client)
            return _pack_result(spec, prompt, protocol, out_bytes, out_mime)

    raise ValueError(f"不支持的中转协议类型: {protocol}")


def _pack_result(spec: CreativeStyleSpec, prompt: str, protocol: str, image_bytes: bytes, mime: str) -> dict[str, Any]:
    return {
        "style_id": spec.id,
        "style_name": spec.name,
        "protocol_used": protocol,
        "prompt": prompt,
        "mime_type": mime,
        "image_bytes": image_bytes,
        "image_data_url": f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}",
        "license_note": spec.license_note,
        "attribution": spec.attribution,
    }
