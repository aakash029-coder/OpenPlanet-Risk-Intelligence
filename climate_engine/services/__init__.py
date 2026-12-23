"""
climate_engine/services — Stateless Service Layer
"""

from __future__ import annotations

from climate_engine.services.cmip6_service import (
    PROJECTION_HORIZON_YEAR,
    HorizonUnavailable,
    fetch_cmip6_projection,
    fetch_historical_baseline_full,
)
from climate_engine.services.llm_service import (
    generate_compare_analysis,
    generate_strategic_analysis,
)
from climate_engine.services.socioeconomic import fetch_live_socioeconomics

__all__ = [
    "fetch_historical_baseline_full",
    "fetch_cmip6_projection",
    "HorizonUnavailable",
    "PROJECTION_HORIZON_YEAR",
    "fetch_live_socioeconomics",
    "generate_strategic_analysis",
    "generate_compare_analysis",
]