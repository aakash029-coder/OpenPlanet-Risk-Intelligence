"""
tests/test_koppen_and_r2_cache.py — Verify Köppen zero-extra-call path and CMIP6/R2 reuse.
"""
from __future__ import annotations

import time
from unittest.mock import AsyncMock, patch

import pytest

from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.physics import koppen as koppen_mod
from climate_engine.services import cmip6_service


@pytest.mark.asyncio
async def test_koppen_uses_ghs_ucdb_code_with_zero_era5_calls():
    boom = AsyncMock(side_effect=RuntimeError("Open-Meteo 429 Too Many Requests"))
    with patch.object(koppen_mod, "fetch_era5_monthly_normals", boom):
        res = await koppen_mod.classify_koppen_live(
            23.0225,
            72.5714,
            ann_mean_c=27.2,
            rh_p95=48.0,
            fallback_koppen_code="BSh",
            prefer_fallback=True,
        )
    assert res["koppen_code"] == "BSh"
    assert res["main_group"] == "B"
    assert res["source"] == "ghs_ucdb_r2024a"
    boom.assert_not_called()


@pytest.mark.asyncio
async def test_koppen_falls_back_gracefully_on_era5_timeout_or_429():
    boom = AsyncMock(side_effect=TimeoutError("ERA5 archive timeout"))
    with patch.object(koppen_mod, "fetch_era5_monthly_normals", boom):
        res_ucdb = await koppen_mod.classify_koppen_live(
            23.0225,
            72.5714,
            ann_mean_c=27.2,
            fallback_koppen_code="BSh",
            prefer_fallback=False,
        )
        assert res_ucdb["koppen_code"] == "BSh"
        assert res_ucdb["source"] == "ghs_ucdb_r2024a_fallback"

        with pytest.raises(ScientificDataUnavailableError):
            await koppen_mod.classify_koppen_live(
                10.0,
                10.0,
                ann_mean_c=25.0,
                fallback_koppen_code=None,
            )


@pytest.mark.asyncio
async def test_cmip6_quorum_bundle_reused_without_duplicate_upstream_calls():
    lat, lng = 23.02, 72.57
    cell = cmip6_service._cell_key(lat, lng)
    models = list(cmip6_service.CMIP6_ALL_MODELS)
    present = models[:6]
    missing = models[6]

    fake_daily = {"time": ["2050-05-01"], "temperature_2m_max": [43.0]}
    for m in present:
        mk = f"cmip6_full_{cell}_{m}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
        cmip6_service._cache_set(mk, fake_daily)
    miss_key = f"cmip6_full_{cell}_{missing}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
    cmip6_service._CMIP6_FAIL_CACHE[miss_key] = time.time()

    r2_spy = AsyncMock(return_value=None)
    tunnel_spy = AsyncMock(side_effect=AssertionError("Must not call Open-Meteo when quorum is warm!"))
    try:
        with (
            patch.object(cmip6_service, "r2_get_json", r2_spy),
            patch.object(cmip6_service, "_tunnel_get", tunnel_spy),
        ):
            bundle = await cmip6_service._fetch_cmip6_models_combined(lat, lng, models=models, client=None)
        assert sum(1 for v in bundle.values() if v is not None) == 6
        assert bundle[missing] is None
        r2_spy.assert_not_called()
        tunnel_spy.assert_not_called()
    finally:
        cmip6_service._CMIP6_FAIL_CACHE.pop(miss_key, None)
        for m in present:
            mk = f"cmip6_full_{cell}_{m}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
            cmip6_service._CACHE._cache.pop(mk, None)
