from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .presets import ALIASES, STYLES, STYLE_FIELDS


class RecipeV2(BaseModel):
    """One immutable revision. All scene controls are resolution independent."""
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    preset_id: Literal["ai_auto", "portra_portrait", "fresh_jp_portrait", "velvia_landscape",
                       "gold_film", "cinestill_cinema", "provia_clean", "commercial_noir",
                       "vision3_250d_print", "c200_print"] = "ai_auto"
    strength: int = Field(80, ge=0, le=100)
    brightness: int = Field(0, ge=-100, le=100)
    warmth: int = Field(0, ge=-100, le=100)
    clarity: int = Field(0, ge=-100, le=100)
    scene_mode: Literal["auto", "landscape", "portrait", "portrait_outdoor", "commercial_coaxial"] = "auto"
    highlight_mode: Literal["blend", "reconstruct"] = "blend"
    exposure_ev: float = Field(0, ge=-3, le=3)
    wb_temp: float = Field(0, ge=-1, le=1)
    wb_tint: float = Field(0, ge=-1, le=1)
    theta_deg: Literal["auto"] | Annotated[float, Field(ge=0, le=360)] = "auto"
    feather_width_pct: float = Field(60, ge=40, le=80)
    dark_ev: float = Field(-1.6, ge=-2.5, le=-.5)
    bright_ev: float = Field(.8, ge=.25, le=1.5)
    sky_ev: float = Field(0, ge=-1.5, le=1)
    sky_dehaze: float = Field(0, ge=0, le=1)
    sky_chroma: float = Field(0, ge=-.5, le=.5)
    water_ev: float = Field(0, ge=-1, le=1)
    foliage_hue: float = Field(0, ge=-15, le=15)
    foliage_chroma: float = Field(0, ge=-.5, le=.5)
    low_evenness: float = Field(.25, ge=0, le=1)
    mid_blemish: float = Field(.15, ge=0, le=1)
    high_freq_gain: Literal[1.0] = 1.0
    skin_guard: bool = True
    skin_rosy: float = Field(0, ge=-1, le=1)
    skin_ev: float = Field(0, ge=-.6, le=.6)
    eye_clarity: float = Field(.08, ge=0, le=1)
    background_ev: float = Field(0, ge=-1.5, le=0)
    display_curve: Literal["sigmoid", "filmic"] = "sigmoid"
    lut_id: str | None = Field(None, max_length=64)
    lut_strength: int = Field(100, ge=0, le=100)

    # Display-referred Nikon controls. Coordinates are normalized sRGB.
    nikon_base: int | None = Field(None, ge=0, le=65535)
    tone_curve_points: tuple[tuple[Annotated[float, Field(ge=0, le=1)],
                                   Annotated[float, Field(ge=0, le=1)]], ...] = Field((), max_length=257)
    contrast: int = Field(0, ge=-100, le=100)
    saturation: int = Field(0, ge=-100, le=100)
    global_hue: int = Field(0, ge=-180, le=180)
    sharpening: float = Field(0, ge=-3, le=9)
    mid_sharpening: float = Field(0, ge=-5, le=5)
    midtone_hue: int = Field(0, ge=0, le=360)
    midtone_sat: int = Field(0, ge=-100, le=100)
    shadow_lum: int = Field(0, ge=-100, le=100)
    midtone_lum: int = Field(0, ge=-100, le=100)
    highlight_lum: int = Field(0, ge=-100, le=100)
    grading_balance: int = Field(0, ge=-100, le=100)
    grading_blending: int = Field(50, ge=0, le=100)

    @model_validator(mode="after")
    def ordered_curve(self):
        points = self.tone_curve_points
        if len(points) == 1 or any(a[0] >= b[0] for a, b in zip(points, points[1:])):
            raise ValueError("曲线横坐标必须严格递增且至少有两个点")
        return self

    reference_id: str | None = Field(None, max_length=64)
    reference_strength: int = Field(80, ge=0, le=100)
    ai_lut: bool = False
    auto_tone: int = Field(0, ge=0, le=100)
    highlights: int = Field(0, ge=-100, le=100)
    shadows: int = Field(0, ge=-100, le=100)
    whites: int = Field(0, ge=-100, le=100)
    blacks: int = Field(0, ge=-100, le=100)
    dehaze: int = Field(0, ge=0, le=100)
    grain: int = Field(0, ge=0, le=100)
    shadow_hue: int = Field(0, ge=0, le=360)
    shadow_sat: int = Field(0, ge=0, le=100)
    highlight_hue: int = Field(0, ge=0, le=360)
    highlight_sat: int = Field(0, ge=0, le=100)
    red_hue: float = Field(0, ge=-180, le=180)
    red_sat: int = Field(0, ge=-100, le=100)
    red_lum: int = Field(0, ge=-100, le=100)
    orange_hue: float = Field(0, ge=-180, le=180)
    orange_sat: int = Field(0, ge=-100, le=100)
    orange_lum: int = Field(0, ge=-100, le=100)
    yellow_hue: float = Field(0, ge=-180, le=180)
    yellow_sat: int = Field(0, ge=-100, le=100)
    yellow_lum: int = Field(0, ge=-100, le=100)
    green_hue: float = Field(0, ge=-180, le=180)
    green_sat: int = Field(0, ge=-100, le=100)
    green_lum: int = Field(0, ge=-100, le=100)
    aqua_hue: float = Field(0, ge=-180, le=180)
    aqua_sat: int = Field(0, ge=-100, le=100)
    aqua_lum: int = Field(0, ge=-100, le=100)
    blue_hue: float = Field(0, ge=-180, le=180)
    blue_sat: int = Field(0, ge=-100, le=100)
    blue_lum: int = Field(0, ge=-100, le=100)
    purple_hue: float = Field(0, ge=-180, le=180)
    purple_sat: int = Field(0, ge=-100, le=100)
    purple_lum: int = Field(0, ge=-100, le=100)
    magenta_hue: float = Field(0, ge=-180, le=180)
    magenta_sat: int = Field(0, ge=-100, le=100)
    magenta_lum: int = Field(0, ge=-100, le=100)

    @model_validator(mode="before")
    @classmethod
    def preset_defaults(cls, data):
        if not isinstance(data, dict):
            return data
        key = data.get("preset_id", "ai_auto")
        if not isinstance(key, str):
            raise ValueError("风格名称无效")
        key = ALIASES.get(key, key)
        if key not in STYLES:
            raise ValueError("未知风格")
        return STYLES[key].controls | data | {"preset_id": key}

    def patch(self, changes):
        values = self.model_dump()
        key = changes.get("preset_id", self.preset_id)
        leaving_camera = self.nikon_base is not None and "preset_id" in changes and changes.get("nikon_base") is None
        if leaving_camera:
            # Nikon selects ai_auto as its neutral container. An explicit click on
            # that same studio preset must restore its normal controls as well.
            return RecipeV2.model_validate({"strength": self.strength, **changes})
        if isinstance(key, str) and ALIASES.get(key, key) != self.preset_id:
            for field in ("nikon_base", "tone_curve_points", "contrast", "saturation", "global_hue",
                          "sharpening", "mid_sharpening", "midtone_hue", "midtone_sat", "shadow_lum",
                          "midtone_lum", "highlight_lum", "grading_balance", "grading_blending"):
                values.pop(field, None)
            for field in STYLE_FIELDS:
                values.pop(field, None)
        return RecipeV2.model_validate(values | changes)
