"""
climate_engine/services/country_vault.py — Offline ~200-country empirical vault loader.

Loads `climate_engine/data/country_vault.json` once into memory (zero network calls
at runtime) and provides provenance-tagged helpers for:
  1. Non-agricultural urban outdoor labor share (ILOSTAT / World Bank WDI)
  2. City-GDP-adjusted empirical AC ownership & cooling shield (IEA 2018 / Pavanello et al. 2021)
  3. PPP price level ratio for local adaptation Capex scaling (World Bank ICP PA.NUS.PPP / PA.NUS.FCRF)
  4. National demographic & healthcare indicators (unified with socio_vault.json)
"""
from __future__ import annotations

import json
import logging
import math
import threading
from pathlib import Path
from typing import Any, Optional

from climate_engine.science.climate_regimes import (
    ClimateRegime,
    compute_ac_shield,
    compute_outdoor_labor_share,
)

logger = logging.getLogger(__name__)

_VAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "country_vault.json"
_LOCK = threading.Lock()
_LOADED = False
_COUNTRIES: dict[str, dict[str, Any]] = {}
_METADATA: dict[str, Any] = {}

PPP_MIN_CLAMP = 0.22
PPP_MAX_CLAMP = 1.45
CITY_AC_MIN = 0.02
CITY_AC_MAX = 0.95
CITY_GDP_RATIO_MIN = 0.65
CITY_GDP_RATIO_MAX = 2.0
CITY_AC_ELASTICITY = 0.45


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _ensure_loaded() -> None:
    global _LOADED, _COUNTRIES, _METADATA
    if _LOADED:
        return
    with _LOCK:
        if _LOADED:
            return
        try:
            raw = json.loads(_VAULT_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "countries" in raw:
                _COUNTRIES = {
                    str(k).upper(): v
                    for k, v in (raw.get("countries") or {}).items()
                    if isinstance(v, dict)
                }
                _METADATA = dict(raw.get("metadata") or {})
            elif isinstance(raw, dict):
                _COUNTRIES = {
                    str(k).upper(): v
                    for k, v in raw.items()
                    if isinstance(v, dict)
                }
                _METADATA = {}
            logger.info("Country vault loaded: %d ISO3 entries", len(_COUNTRIES))
        except Exception as exc:
            logger.warning("Failed to load country_vault.json: %s", exc)
            _COUNTRIES = {}
            _METADATA = {}
        _LOADED = True


def get_vault_metadata() -> dict[str, Any]:
    """Return metadata header from country_vault.json."""
    _ensure_loaded()
    return dict(_METADATA)


def get_country_entry(iso3: Optional[str]) -> Optional[dict[str, Any]]:
    """Return raw country_vault record for an ISO-3 code (case-insensitive), or None."""
    if not iso3:
        return None
    _ensure_loaded()
    return _COUNTRIES.get(iso3.strip().upper())


def get_urban_outdoor_labor_share(
    iso3: Optional[str],
    gdp_per_capita: float,
) -> tuple[float, str, Optional[int]]:
    """
    Return `(urban_outdoor_labor_share, provenance_label, emp_year)`.

    Prefers the ILOSTAT/WDI non-agricultural urban share from `country_vault.json`
    so rural farming employment never inflates metro WBGT labor losses.
    Falls back cleanly to the GDP logistic proxy when ISO3 data is absent.
    """
    entry = get_country_entry(iso3)
    if entry is not None:
        raw = entry.get("urban_outdoor_labor_share")
        yr = entry.get("emp_year")
        if raw is not None and math.isfinite(float(raw)) and 0.0 < float(raw) <= 1.0:
            yr_int = int(yr) if yr is not None else None
            lbl = f"ILOSTAT/WDI ({yr_int}) Urban Non-Agri" if yr_int else "ILOSTAT/WDI Urban Non-Agri"
            return float(raw), lbl, yr_int

    fallback = compute_outdoor_labor_share(gdp_per_capita)
    return float(fallback), "Modelled Fallback", None


def get_city_ac_estimate(
    iso3: Optional[str],
    city_gdp_per_capita: float,
    regime: ClimateRegime,
) -> dict[str, Any]:
    """
    Compute city-level residential AC penetration estimate and cooling shield.

    When `country_vault.json` has a published national AC anchor (IEA 2018 /
    Pavanello et al. 2021) AND World Bank national GDP per capita:
        city_ratio  = clamp(city_gdp_per_capita / national_gdp_per_capita_usd, 0.65, 2.0)
        city_ac_est = clamp(ac_national_pct * (city_ratio ** 0.45), 0.02, 0.95)
        ac_shield   = city_ac_est  (combined with documented 0.65 chronic / 0.50 labor weights)

    Otherwise falls back honestly to the documented income-regime logistic curve.
    """
    safe_city_gdp = max(float(city_gdp_per_capita), 500.0)
    entry = get_country_entry(iso3)

    if entry is not None:
        ac_nat = entry.get("ac_national_pct")
        nat_gdp = entry.get("national_gdp_per_capita_usd")
        if (
            ac_nat is not None
            and math.isfinite(float(ac_nat))
            and float(ac_nat) > 0.0
            and nat_gdp is not None
            and math.isfinite(float(nat_gdp))
            and float(nat_gdp) > 0.0
        ):
            city_ratio = _clamp(safe_city_gdp / float(nat_gdp), CITY_GDP_RATIO_MIN, CITY_GDP_RATIO_MAX)
            city_ac_est = _clamp(float(ac_nat) * (city_ratio ** CITY_AC_ELASTICITY), CITY_AC_MIN, CITY_AC_MAX)
            return {
                "ac_ownership_est": round(city_ac_est, 4),
                "ac_national_pct": round(float(ac_nat), 4),
                "city_gdp_ratio": round(city_ratio, 3),
                "ac_shield": round(city_ac_est, 4),
                "ac_source": "iea_pavanello_city_gdp",
                "ac_source_label": "IEA/Pavanello Country + City GDP",
            }

    modelled = compute_ac_shield(safe_city_gdp, regime)
    return {
        "ac_ownership_est": round(float(modelled), 4),
        "ac_national_pct": None,
        "city_gdp_ratio": None,
        "ac_shield": round(float(modelled), 4),
        "ac_source": "modelled_income_regime",
        "ac_source_label": "Modelled Income-Regime Curve",
    }


def get_ppp_price_level_ratio(iso3: Optional[str]) -> tuple[float, Optional[int], str, bool]:
    """
    Return `(clamped_ppp_ratio, ppp_year, source_label, is_fallback)` for Capex scaling.

    Uses World Bank ICP same-year `PA.NUS.PPP / PA.NUS.FCRF` (US = 1.00), clamped
    to `[0.22, 1.45]`. Falls back to `1.0` only when missing and flags `is_fallback=True`.
    """
    entry = get_country_entry(iso3)
    if entry is not None:
        raw = entry.get("ppp_price_level_ratio")
        yr = entry.get("ppp_year")
        if raw is not None and math.isfinite(float(raw)) and float(raw) > 0.0:
            clamped = round(_clamp(float(raw), PPP_MIN_CLAMP, PPP_MAX_CLAMP), 4)
            yr_int = int(yr) if yr is not None else None
            lbl = f"World Bank ICP ({yr_int})" if yr_int else "World Bank ICP"
            return clamped, yr_int, lbl, False

    return 1.0, None, "Default (US=1.00 fallback)", True


def compute_adaptation_capex_usd(
    canopy_pct: float,
    albedo_pct: float,
    population: float,
    gdp_usd: float,
    ppp_price_level_ratio: float = 1.0,
) -> float:
    """
    Compute PPP-adjusted 30-year illustrative urban adaptation Capex (USD).

    Matches `frontend/src/lib/adaptationPhysics.ts` verbatim:
      canopy_component = canopy_pct * pop * 2.50 * 0.50
      albedo_component = (albedo_pct / 100) * gdp_usd * 0.08 * 0.30
      total_capex_usd  = (canopy_component + albedo_component) * clamp(ppp_ratio, 0.22, 1.45)
    """
    ppp_mult = _clamp(
        float(ppp_price_level_ratio) if ppp_price_level_ratio and math.isfinite(float(ppp_price_level_ratio)) else 1.0,
        PPP_MIN_CLAMP,
        PPP_MAX_CLAMP,
    )
    canopy_usd = max(0.0, float(canopy_pct)) * max(0.0, float(population)) * 2.5 * 0.5
    albedo_usd = (max(0.0, float(albedo_pct)) / 100.0) * max(0.0, float(gdp_usd)) * 0.08 * 0.3
    return (canopy_usd + albedo_usd) * ppp_mult
