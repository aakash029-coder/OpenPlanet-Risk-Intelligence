"""
tests/test_r2_and_cmip6_429.py — Guards for R2 double-gzip decoding, CMIP6 429 storms, and GZip/LRU.
"""
from __future__ import annotations

import gzip
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.middleware.gzip import GZipMiddleware

from climate_engine.api.main import create_app
from climate_engine.api.routers import predict as predict_router
from climate_engine.services import cmip6_service, r2_cache


def test_r2_decode_handles_raw_gzip_and_already_decompressed_json():
    payload = {"ok": True, "city": "Mumbai", "values": [1, 2, 3]}
    raw_json = b'{"ok":true,"city":"Mumbai","values":[1,2,3]}'
    raw_gz = gzip.compress(raw_json)

    assert raw_gz[:2] == b"\x1f\x8b"
    assert r2_cache._decode_r2_json_payload(raw_gz) == payload
    assert r2_cache._decode_r2_json_payload(raw_json) == payload


@pytest.mark.asyncio
async def test_r2_get_json_accepts_both_gzip_and_auto_decompressed_responses():
    raw_json = b'{"ok": true, "source": "r2"}'
    raw_gz = gzip.compress(raw_json)

    for body in (raw_gz, raw_json):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = body

        mock_client = AsyncMock()
        mock_client.get.return_value = mock_resp
        mock_cm = AsyncMock()
        mock_cm.__aenter__.return_value = mock_client
        mock_cm.__aexit__.return_value = False

        with (
            patch.dict("os.environ", {"R2_PUBLIC_CACHE_URL": "https://cache.example.test"}, clear=False),
            patch.object(r2_cache.httpx, "AsyncClient", return_value=mock_cm),
        ):
            got = await r2_cache.r2_get_json("cache/era5_v1/test.json.gz")
        assert got == {"ok": True, "source": "r2"}


@pytest.mark.asyncio
async def test_cmip6_429_on_combined_fetch_aborts_without_7_individual_calls():
    lat, lng = 12.34, 56.78
    cell = cmip6_service._cell_key(lat, lng)
    models = list(cmip6_service.CMIP6_ALL_MODELS)

    tunnel_429 = AsyncMock(side_effect=ValueError("All 2 fetch attempts failed (direct mode). Last error: HTTP 429 Too Many Requests"))
    per_model_spy = AsyncMock(side_effect=AssertionError("Must NOT fall back to 7 individual model calls on HTTP 429!"))
    r2_miss = AsyncMock(return_value=None)
    try:
        with (
            patch.object(cmip6_service, "disk_get", return_value=None),
            patch.object(cmip6_service, "r2_get_json", r2_miss),
            patch.object(cmip6_service, "_tunnel_get", tunnel_429),
            patch.object(cmip6_service, "_fetch_cmip6_model_full", per_model_spy),
        ):
            bundle = await cmip6_service._fetch_cmip6_models_combined(lat, lng, models=models, client=None)
        assert all(v is None for v in bundle.values())
        tunnel_429.assert_awaited_once()
        per_model_spy.assert_not_called()
    finally:
        for m in models:
            mk = f"cmip6_full_{cell}_{m}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
            cmip6_service._CMIP6_FAIL_CACHE.pop(mk, None)


def test_app_enables_gzip_and_compute_lru_cache_works():
    app = create_app()
    assert any(m.cls is GZipMiddleware for m in app.user_middleware)

    key = "compute:unit-test:19.076:72.878:SSP2-4.5:2050:0.0:0.0"
    sample = {"city": "Mumbai", "ok": True}
    predict_router._lru_set(key, sample)
    try:
        assert predict_router._lru_get(key) == sample
    finally:
        predict_router._COMPUTE_LRU.pop(key, None)
