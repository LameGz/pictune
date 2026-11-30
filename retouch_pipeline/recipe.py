from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class RecipeV2(BaseModel):
    """One immutable revision. All scene controls are resolution independent."""
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    preset_id: Literal["smart_natural", "cinematic_landscape", "fresh_portrait",
                       "editorial_portrait", "film_warm", "commercial_noir"] = "smart_natural"
    strength: int = Field(75, ge=0, le=100)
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

    def patch(self, changes):
        return RecipeV2.model_validate(self.model_dump() | changes)
