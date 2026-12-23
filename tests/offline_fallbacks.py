"""Test-only offline fallback helpers moved out of production climate_engine/.

Production code strictly raises ScientificDataUnavailableError when required
upstream scientific data is missing (Rule 4). These helpers exist solely for
unit tests in tests/.
"""
from __future__ import annotations

from climate_engine.api.physics.climate_intelligence import (
    _BOREAL,
    _CONTINENTAL_HUMID,
    _MEDITERRANEAN,
    _POLAR,
    _TROPICAL_SAVANNA,
    ClimateIntelligence,
)
from climate_engine.services.cmip6_service import _SSP_GLOBAL_DELTA_2050_C


def latitude_temperature_fallback(lat: float) -> float:
    abs_lat = abs(lat)
    if abs_lat <= 15:
        base = 27.0
    elif abs_lat <= 30:
        base = 27.0 - (abs_lat - 15) * 0.6
    elif abs_lat <= 45:
        base = 18.0 - (abs_lat - 30) * 0.7
    elif abs_lat <= 60:
        base = 7.5 - (abs_lat - 45) * 0.7
    elif abs_lat <= 75:
        base = -3.0 - (abs_lat - 60) * 0.8
    else:
        base = -15.0 - (abs_lat - 75) * 0.6
    return round(base, 1)


def latitude_p95_humidity_fallback(lat: float) -> float:
    abs_lat = abs(lat)
    if abs_lat <= 15:
        return 82.0
    if abs_lat <= 25:
        return 70.0
    if abs_lat <= 35:
        return 55.0
    if abs_lat <= 50:
        return 65.0
    if abs_lat <= 65:
        return 72.0
    return 78.0


def latitude_only_macro(lat: float) -> ClimateIntelligence:
    a = abs(lat)
    if a >= 66:
        return _POLAR
    if a >= 55:
        return _BOREAL
    if a >= 40:
        return _CONTINENTAL_HUMID
    if a >= 23:
        return _MEDITERRANEAN
    return _TROPICAL_SAVANNA


def ipcc_deterministic_projection(
    baseline: dict, ssp_param: str, target_year: int, warming_factor: float, total_cooling: float
) -> dict:
    era5_tx5d = baseline["tx5d_baseline_c"]
    era5_txx = baseline.get("txx_baseline_c", era5_tx5d)
    era5_hw = baseline["hw_days_baseline"]
    era5_mean = baseline["annual_mean_c"]
    g2050 = _SSP_GLOBAL_DELTA_2050_C.get(ssp_param, 1.1)
    frac = max(0.0, (target_year - 2020) / 30.0)
    delta = max(0.0, g2050 * frac * max(0.5, warming_factor))
    raw_tx5d = round(era5_tx5d + delta, 2)
    raw_txx = round(era5_txx + delta, 2)
    raw_hw = round(era5_hw + delta * 4.0, 1)
    raw_mean = round(era5_mean + delta, 2)
    return {
        "year": target_year,
        "tx5d_c": round(raw_tx5d - total_cooling, 2),
        "tx5d_raw_c": raw_tx5d,
        "txx_c": round(raw_txx - total_cooling, 2),
        "txx_raw_c": raw_txx,
        "delta_tx5d_c": round(delta, 2),
        "delta_txx_c": round(delta, 2),
        "hw_days": round(max(0.0, raw_hw - total_cooling * 3.5), 1),
        "hw_days_raw": raw_hw,
        "mean_temp_c": round(raw_mean - total_cooling, 2),
        "mean_temp_raw_c": raw_mean,
        "delta_mean_c": round(delta, 2),
        "baseline_tx5d_c": era5_tx5d,
        "baseline_txx_c": era5_txx,
        "n_models": 0,
        "source": "ipcc_ar6_deterministic_fallback",
    }
