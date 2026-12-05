from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .color import CubeLUT

HUES = ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta")
ALIASES = {"smart_natural": "ai_auto", "cinematic_landscape": "velvia_landscape",
           "fresh_portrait": "fresh_jp_portrait", "editorial_portrait": "portra_portrait",
           "film_warm": "gold_film"}


@dataclass(frozen=True)
class Style:
    name: str
    description: str
    controls: dict = field(default_factory=dict)
    film: str | None = None
    film_mix: int = 100
    exposure: float = 0
    warmth: float = 0
    light: float = .04


STYLES = {
    "ai_auto": Style("✨ AI 一键变好看", "按照片本身调整光色", dict(ai_lut=True, auto_tone=80, clarity=9, highlights=-9)),
    "portra_portrait": Style("🌸 柯达 Portra 质感人像", "温润肤色，柔和金光",
        dict(auto_tone=60, orange_lum=12, orange_sat=-8, clarity=-18, shadows=14,
             highlight_hue=48, highlight_sat=13, low_evenness=.48, mid_blemish=.32), "kodak-portra-400", 93, .16),
    "fresh_jp_portrait": Style("🎐 日系清透空气人像", "明亮肤色，青绿浅影",
        dict(auto_tone=72, shadows=38, blacks=16, highlights=-10, orange_lum=19, orange_sat=-10,
             green_hue=32, green_sat=-30, clarity=-16, shadow_hue=195, shadow_sat=23,
             highlight_hue=85, highlight_sat=8, low_evenness=.40), exposure=.38),
    "velvia_landscape": Style("🏔️ 富士 Velvia 电影风光", "深蓝天空，层叠山色",
        dict(auto_tone=75, dehaze=32, clarity=34, blacks=-12, shadows=12, green_hue=35,
             green_sat=-28, blue_lum=-25, blue_sat=15), "fuji-velvia-50", 64),
    "gold_film": Style("🎞️ 柯达 Gold 复古胶片", "金色日光，颗粒浅影",
        dict(auto_tone=62, blacks=24, shadows=14, grain=34, shadow_hue=210, shadow_sat=14,
             highlight_hue=65, highlight_sat=22), "kodak-gold-200", 83, .12, .14),
    "cinestill_cinema": Style("🎬 青橙电影感（CineStill）", "蓝绿暗影，琥珀暖光",
        dict(auto_tone=76, blacks=-24, shadows=-14, whites=10, green_sat=-35, yellow_sat=-28,
             shadow_hue=195, shadow_sat=48, highlight_hue=35, highlight_sat=38), "cinestill-800t", 95),
    "provia_clean": Style("☀️ 富士 Provia 通透自然", "黑白分明，干净日光",
        dict(auto_tone=95, blacks=-14, whites=15, shadows=12, dehaze=23, clarity=16), "fuji-provia-100f", 90, .12),
    "commercial_noir": Style("🖤 大师同轴商业暗调", "侧光勾勒，深邃有型"),
    "vision3_250d_print": Style("柯达 VISION3 250D × 2383", "日光电影负片印在 2383 拷贝片上",
                               film="spektra-vision3-250d-2383", film_mix=92, light=0),
    "c200_print": Style("富士 C200 × Crystal Archive II", "C200 彩色负片印在富士彩色相纸上",
                       film="spektra-c200-crystal-archive", light=0),
}

STYLE_FIELDS = set().union(*(s.controls for s in STYLES.values()))


@lru_cache(maxsize=36)
def film_table(name):
    assets = Path(__file__).parent / "assets"
    legacy = assets / "film_luts" / (name + ".cube")
    if legacy.is_file():
        return CubeLUT(legacy.read_text(encoding="utf-8"))
    return CubeLUT.from_plut((assets / "film_pack" / (name + ".lut3d.gz")).read_bytes())
