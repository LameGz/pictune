import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "pipeline_spec.json").read_text(encoding="utf-8-sig"))


class RetouchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    lowpass_radius_pct: float = Field(0.8, ge=0.3, le=2.0)
    theta_deg: Literal["auto"] | Annotated[float, Field(ge=0, le=360)] = "auto"
    feather_width_pct: float = Field(60, ge=40, le=80)
    dark_ev: float = Field(-1.6, ge=-2.5, le=-0.5)
    bright_ev: float = Field(0.8, ge=0.25, le=1.5)
    sculpt_limit_ev: float = Field(0.18, ge=0, le=0.25)
    subject_bias_limit_ev: float = Field(0.03, ge=0, le=0.03)
    dehaze_strength: float = Field(0.12, ge=0, le=0.25)
    midtone_compress_pct: float = Field(10, ge=0, le=20)
    enable_cleanup: bool = False
    max_retries: int = Field(3, ge=0, le=3)
    backend: Literal["fast", "ai"] = "fast"
