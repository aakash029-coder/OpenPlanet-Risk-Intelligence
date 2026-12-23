"""Shared assumed screening bands and heuristic constants (single source of truth).

All values are loaded from assumed_bands.json and explicitly classified as "assumed"
(no silent numeric changes in Phase 1b).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_JSON_PATH = Path(__file__).with_name("assumed_bands.json")
with _JSON_PATH.open(encoding="utf-8") as _fh:
    ASSUMED_BANDS: dict[str, Any] = json.load(_fh)

MORTALITY_DISPLAY_BAND_PCT: int = int(ASSUMED_BANDS["mortality_display_band_pct"])
ECONOMIC_DISPLAY_BAND_PCT: int = int(ASSUMED_BANDS["economic_display_band_pct"])
HEATWAVE_DAYS_DISPLAY_BAND_PCT: int = int(ASSUMED_BANDS["heatwave_days_display_band_pct"])
PEAK_TXX_DISPLAY_BAND_C: float = float(ASSUMED_BANDS["peak_txx_display_band_c"])
MORTALITY_DT_SATURATION_C: float = float(ASSUMED_BANDS["mortality_dt_saturation_c"])
MORTALITY_AF_CAP: float = float(ASSUMED_BANDS["mortality_af_cap"])
ECONOMICS_MACRO_ACUTE_BLEND_WEIGHT: float = float(ASSUMED_BANDS["economics_macro_acute_blend_weight"])
HW_DAYS_PER_COOLING_C: float = float(ASSUMED_BANDS["hw_days_per_cooling_c"])
WBT_DANGER_THRESHOLD_C: float = float(ASSUMED_BANDS["wbt_danger_threshold_c"])
WBT_CRITICAL_THRESHOLD_C: float = float(ASSUMED_BANDS["wbt_critical_threshold_c"])
WBT_SURVIVABILITY_CAP_C: float = float(ASSUMED_BANDS["wbt_survivability_cap_c"])
LAT_SKY_MULTIPLIER_MIN: float = float(ASSUMED_BANDS["lat_sky_multiplier_min"])
LAT_SKY_MULTIPLIER_MAX: float = float(ASSUMED_BANDS["lat_sky_multiplier_max"])
