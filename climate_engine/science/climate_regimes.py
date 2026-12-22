"""
climate_engine/science/climate_regimes.py

Science v2 5-regime climate stratification, income/AC economic attenuation,
and UCDB healthcare vulnerability multipliers across all 11,117 UCDB cities.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class ClimateRegime:
    name: str
    ac_max_shield: float
    ac_midpoint_gdp: float
    udi_wbt_factor: float
    udi_wbt_cap: float
    mort_acclim_mult: float


HOT_ARID = ClimateRegime(
    name="HOT_ARID",
    ac_max_shield=0.72,
    ac_midpoint_gdp=18000.0,
    udi_wbt_factor=-0.015,
    udi_wbt_cap=-1.2,
    mort_acclim_mult=0.85,
)

TROPICAL_WET = ClimateRegime(
    name="TROPICAL_WET",
    ac_max_shield=0.58,
    ac_midpoint_gdp=22000.0,
    udi_wbt_factor=0.0,
    udi_wbt_cap=0.0,
    mort_acclim_mult=0.90,
)

HUMID_SUBTROPICAL = ClimateRegime(
    name="HUMID_SUBTROPICAL",
    ac_max_shield=0.65,
    ac_midpoint_gdp=20000.0,
    udi_wbt_factor=-0.005,
    udi_wbt_cap=-0.4,
    mort_acclim_mult=0.95,
)

TEMPERATE = ClimateRegime(
    name="TEMPERATE",
    ac_max_shield=0.45,
    ac_midpoint_gdp=35000.0,
    udi_wbt_factor=0.0,
    udi_wbt_cap=0.0,
    mort_acclim_mult=1.15,
)

COLD_HIGHLAND = ClimateRegime(
    name="COLD_HIGHLAND",
    ac_max_shield=0.30,
    ac_midpoint_gdp=40000.0,
    udi_wbt_factor=0.0,
    udi_wbt_cap=0.0,
    mort_acclim_mult=1.10,
)

CLIMATE_REGIMES: Dict[str, ClimateRegime] = {
    "HOT_ARID": HOT_ARID,
    "TROPICAL_WET": TROPICAL_WET,
    "HUMID_SUBTROPICAL": HUMID_SUBTROPICAL,
    "TEMPERATE": TEMPERATE,
    "COLD_HIGHLAND": COLD_HIGHLAND,
}

_KOPPEN_TO_REGIME: Dict[str, ClimateRegime] = {
    # HOT_ARID
    "bwh": HOT_ARID,
    "bwk": HOT_ARID,
    "bsh": HOT_ARID,
    "bsk": HOT_ARID,
    # TROPICAL_WET
    "af": TROPICAL_WET,
    "am": TROPICAL_WET,
    "aw": TROPICAL_WET,
    "as": TROPICAL_WET,
    # HUMID_SUBTROPICAL
    "cfa": HUMID_SUBTROPICAL,
    "cwa": HUMID_SUBTROPICAL,
    "csa": HUMID_SUBTROPICAL,
    "cwb": HUMID_SUBTROPICAL,
    # TEMPERATE
    "cfb": TEMPERATE,
    "cfc": TEMPERATE,
    "csb": TEMPERATE,
    "csc": TEMPERATE,
    "dfa": TEMPERATE,
    "dfb": TEMPERATE,
    "dsa": TEMPERATE,
    "dsb": TEMPERATE,
    "dwa": TEMPERATE,
    "dwb": TEMPERATE,
    # COLD_HIGHLAND
    "dfc": COLD_HIGHLAND,
    "dfd": COLD_HIGHLAND,
    "dsc": COLD_HIGHLAND,
    "dsd": COLD_HIGHLAND,
    "dwc": COLD_HIGHLAND,
    "dwd": COLD_HIGHLAND,
    "et": COLD_HIGHLAND,
    "ef": COLD_HIGHLAND,
    "cwc": COLD_HIGHLAND,
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def get_climate_regime(koppen_code: Optional[str]) -> ClimateRegime:
    """Map any Köppen-Geiger code (case-insensitive) to its 5-regime profile."""
    if not koppen_code:
        return TEMPERATE
    key = koppen_code.strip().lower()
    if key in _KOPPEN_TO_REGIME:
        return _KOPPEN_TO_REGIME[key]
    if key.startswith("b"):
        return HOT_ARID
    if key.startswith("a"):
        return TROPICAL_WET
    if key.startswith("e"):
        return COLD_HIGHLAND
    return TEMPERATE


def compute_outdoor_labor_share(gdp_per_capita: float) -> float:
    """Smooth ILO/World Bank logistic outdoor labor share by GDP per capita."""
    safe_gdp = max(float(gdp_per_capita), 500.0)
    return 0.12 + 0.43 / (1.0 + (safe_gdp / 12000.0) ** 1.35)


def compute_ac_shield(gdp_per_capita: float, regime: ClimateRegime) -> float:
    """Logistic AC adoption shield by GDP per capita and climate regime."""
    safe_gdp = max(float(gdp_per_capita), 500.0)
    return regime.ac_max_shield / (1.0 + (regime.ac_midpoint_gdp / safe_gdp) ** 1.8)


def compute_udi_wbt_offset(
    built_up_pct: Optional[float],
    regime: ClimateRegime,
) -> float:
    """Urban Dry Island (UDI) WBGT reduction (°C) for dense arid/subtropical cities."""
    if regime.udi_wbt_factor >= 0.0 or built_up_pct is None:
        return 0.0
    excess_built = max(0.0, float(built_up_pct) - 20.0)
    if excess_built <= 0.0:
        return 0.0
    raw = excess_built * regime.udi_wbt_factor
    return max(regime.udi_wbt_cap, raw)


def compute_healthcare_vuln_mult(
    hospitals_per_100k: Optional[float],
    hdi: Optional[float],
) -> float:
    """
    Bounded [0.75, 1.35] healthcare capacity vulnerability multiplier.

    Uses World Bank / UNDP national HDI healthcare & development capacity rather
    than raw OSM/JRC mapped hospital counts, which can be incomplete or capped
    (e.g., 200+ mapped facilities in large megacities such as Cairo).
    """
    del hospitals_per_100k  # Intentionally excluded: OSM/JRC mapped counts may be incomplete/capped
    if hdi is not None and hdi > 0.0:
        hdi_term = _clamp(1.25 - 0.45 * float(hdi), 0.80, 1.25)
        return _clamp(hdi_term, 0.75, 1.35)
    return 1.0
