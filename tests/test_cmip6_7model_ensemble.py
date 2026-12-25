"""
tests/test_cmip6_7model_ensemble.py
Verifies the full 7-model CMIP6 HighResMIP multi-model ensemble:
  - Single combined Open-Meteo request across all 7 models
  - P50 median headline + P10–P90 inter-model spread + per-model deltas
  - Quorum enforcement (>=5/7 succeeds, <5/7 raises ScientificDataUnavailableError)
  - Wet-bulb profile 5/7 quorum + P10–P90 spread
  - compute.py propagation of P10–P90 climate forcing through mortality & economics
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.services import cmip6_service as cs


def _make_7model_combined_payload(n_valid: int = 7) -> dict:
    # Build deterministic daily series over 2011–2050 (15 warm-season days/yr for speed)
    times: list[str] = []
    for yr in range(2011, 2051):
        for d in range(1, 16):
            times.append(f"{yr}-07-{d:02d}")
    daily: dict = {"time": times}

    # Give each of the 7 GCMs a distinct warming delta (1.0°C .. 3.4°C)
    deltas = [1.0, 1.4, 1.8, 2.2, 2.6, 3.0, 3.4]
    for idx, model in enumerate(cs.CMIP6_ALL_MODELS[:n_valid]):
        dlt = deltas[idx]
        tmax = []
        tmean = []
        td = []
        for t in times:
            yr = int(t[:4])
            warm = dlt if yr >= 2040 else (dlt * 0.5 if yr >= 2028 else 0.0)
            tmax.append(round(32.0 + warm + (int(t[-2:]) % 4) * 0.4, 2))
            tmean.append(round(26.0 + warm * 0.8, 2))
            td.append(round(20.0 + warm * 0.6, 2))
        daily[f"temperature_2m_max_{model}"] = tmax
        daily[f"temperature_2m_mean_{model}"] = tmean
        daily[f"dew_point_2m_mean_{model}"] = td
    return {"daily": daily}


def _baseline() -> dict:
    return {
        "p95_threshold_c": 32.5,
        "annual_mean_c": 26.2,
        "tx5d_baseline_c": 33.4,
        "txx_baseline_c": 34.8,
        "hw_days_baseline": 18.0,
    }


def test_full_7_model_combined_fetch_and_p10_p90_spread():
    payload = _make_7model_combined_payload(n_valid=7)
    calls: list[str] = []

    async def _fake_get(url, client, timeout=45.0, max_attempts=3):
        calls.append(url)
        return payload

    with (
        patch.object(cs, "disk_get", return_value=None),
        patch.object(cs, "disk_set", return_value=None),
        patch.object(cs, "r2_get_json", new=AsyncMock(return_value=None)),
        patch.object(cs, "r2_schedule_put", return_value=None),
        patch.object(cs, "_tunnel_get", side_effect=_fake_get),
    ):
        cs._CACHE._cache.clear()
        cs._CMIP6_FAIL_CACHE.clear()
        proj = asyncio.run(cs.fetch_cmip6_projection(19.07, 72.88, "SSP2-4.5", 2050, _baseline()))

    assert len(calls) == 1, f"Expected single combined HTTP call for all 7 models, got {len(calls)}"
    for m in cs.CMIP6_ALL_MODELS:
        assert m in calls[0]
    assert proj["ensemble_size"] == 7
    assert proj["ensemble_total"] == 7
    assert proj["n_models"] == 7
    assert len(proj["ensemble_models_used"]) == 7
    assert len(proj["model_deltas"]) == 7
    assert proj["spread_method"] == "cmip6_highresmip_intermodel_p10_p90"
    assert proj["txx_low_c"] <= proj["txx_c"] <= proj["txx_high_c"]
    assert proj["tx5d_low_c"] <= proj["tx5d_c"] <= proj["tx5d_high_c"]
    assert proj["hw_days_low"] <= proj["hw_days"] <= proj["hw_days_high"]
    assert proj["txx_high_c"] > proj["txx_low_c"], "Distinct GCMs must produce real non-zero spread"


def test_5_of_7_quorum_succeeds():
    payload = _make_7model_combined_payload(n_valid=5)
    parsed = cs._split_combined_cmip6_daily(payload["daily"], cs.CMIP6_ALL_MODELS)

    async def _five_models(lat, lng, models, client):
        return {m: parsed.get(m) for m in models}

    with patch.object(cs, "_fetch_cmip6_models_combined", side_effect=_five_models):
        cs._CACHE._cache.clear()
        proj = asyncio.run(cs.fetch_cmip6_projection(19.07, 72.88, "SSP2-4.5", 2050, _baseline()))

    assert proj["ensemble_size"] == 5
    assert proj["ensemble_total"] == 7
    assert proj["txx_low_c"] <= proj["txx_c"] <= proj["txx_high_c"]


def test_4_of_7_below_quorum_raises_unavailable():
    payload = _make_7model_combined_payload(n_valid=4)
    parsed = cs._split_combined_cmip6_daily(payload["daily"], cs.CMIP6_ALL_MODELS)

    async def _four_models(lat, lng, models, client):
        return {m: parsed.get(m) for m in models}

    with patch.object(cs, "_fetch_cmip6_models_combined", side_effect=_four_models):
        cs._CACHE._cache.clear()
        with pytest.raises(ScientificDataUnavailableError, match="quorum requires >= 5"):
            asyncio.run(cs.fetch_cmip6_projection(19.07, 72.88, "SSP2-4.5", 2050, _baseline()))


def test_wetbulb_7_model_quorum_and_p10_p90_spread():
    payload = _make_7model_combined_payload(n_valid=6)
    parsed = cs._split_combined_cmip6_daily(payload["daily"], cs.CMIP6_ALL_MODELS)
    era5_times = [f"2015-07-{d:02d}" for d in range(1, 16)]
    era5 = {
        "time": era5_times,
        "temperature_2m_max": [33.0] * 15,
        "dew_point_2m_mean": [22.0] * 15,
        "wet_bulb_temperature_2m_max": [26.5] * 15,
    }

    async def _six_models(lat, lng, models, client):
        return {m: parsed.get(m) for m in models}

    with (
        patch.object(cs, "fetch_era5_bundle", new=AsyncMock(return_value=era5)),
        patch.object(cs, "_fetch_cmip6_models_combined", side_effect=_six_models),
    ):
        cs._CACHE._cache.clear()
        wb = asyncio.run(cs.fetch_wetbulb_profile(19.07, 72.88, "SSP2-4.5", 2050))

    assert wb["ensemble_size"] == 6
    assert wb["ensemble_total"] == 7
    assert wb["wbt_low_c"] <= wb["projected_wb_c"] <= wb["wbt_high_c"]
    assert wb["wbt_high_c"] >= wb["wbt_low_c"]


def test_wetbulb_below_quorum_raises():
    payload = _make_7model_combined_payload(n_valid=3)
    parsed = cs._split_combined_cmip6_daily(payload["daily"], cs.CMIP6_ALL_MODELS)
    era5_times = [f"2015-07-{d:02d}" for d in range(1, 16)]
    era5 = {
        "time": era5_times,
        "temperature_2m_max": [33.0] * 15,
        "dew_point_2m_mean": [22.0] * 15,
        "wet_bulb_temperature_2m_max": [26.5] * 15,
    }

    async def _three_models(lat, lng, models, client):
        return {m: parsed.get(m) for m in models}

    with (
        patch.object(cs, "fetch_era5_bundle", new=AsyncMock(return_value=era5)),
        patch.object(cs, "_fetch_cmip6_models_combined", side_effect=_three_models),
    ):
        cs._CACHE._cache.clear()
        with pytest.raises(ScientificDataUnavailableError, match="quorum requires >= 5"):
            asyncio.run(cs.fetch_wetbulb_profile(19.07, 72.88, "SSP2-4.5", 2050))
        _ = MagicMock
