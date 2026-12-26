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


def test_cmip6_429_fail_cache_ttl_is_capped_at_45s():
    assert cmip6_service._CMIP6_FAIL_TTL_429 == 45.0
    assert cmip6_service._CMIP6_FAIL_TTL <= 45.0
    k = "cmip6_full_test_429_ttl"
    cmip6_service._CMIP6_LAST_WAS_429[k] = True
    try:
        assert cmip6_service._cmip6_fail_ttl_for_key(k) == 45.0
    finally:
        cmip6_service._CMIP6_LAST_WAS_429.pop(k, None)


@pytest.mark.asyncio
async def test_cmip6_429_maps_to_upstream_rate_limit_error_and_http_429():
    import time

    from fastapi.testclient import TestClient

    from climate_engine.api.errors import UpstreamRateLimitError

    lat, lng = 48.1351, 11.5820  # Munich
    cell = cmip6_service._cell_key(lat, lng)
    models = list(cmip6_service.CMIP6_ALL_MODELS)
    now = time.time()
    for m in models:
        mk = f"cmip6_full_{cell}_{m}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
        cmip6_service._CMIP6_FAIL_CACHE[mk] = now
        cmip6_service._CMIP6_LAST_WAS_429[mk] = True
    try:
        assert cmip6_service._bundle_was_rate_limited(lat, lng, models) is True
        err = UpstreamRateLimitError(
            "Upstream climate projection API is temporarily rate-limited. Please retry in ~45 seconds.",
            retry_after_s=45,
        )
        app = create_app()
        client = TestClient(app)
        with patch.object(predict_router, "compute_city_projection", new=AsyncMock(side_effect=err)):
            resp = client.post(
                "/api/compute",
                json={
                    "city": "Munich, Germany",
                    "lat": lat,
                    "lng": lng,
                    "ssp": "SSP2-4.5",
                    "year": "2050",
                    "canopy": 0,
                    "coolRoof": 0,
                },
            )
        assert resp.status_code == 429
        assert resp.headers.get("retry-after") == "45"
        detail = resp.json()["detail"]
        assert "rate-limited" in detail.lower()
        assert "http" not in detail.lower()
    finally:
        for m in models:
            mk = f"cmip6_full_{cell}_{m}_{cmip6_service.CMIP6_FULL_START}_{cmip6_service.CMIP6_FULL_END}"
            cmip6_service._CMIP6_FAIL_CACHE.pop(mk, None)
            cmip6_service._CMIP6_LAST_WAS_429.pop(mk, None)
