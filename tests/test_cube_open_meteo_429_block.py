"""Strict Open-Meteo HTTP 429 block & out-of-cube fallback regression tests.

Verifies that when ALL outbound `*.open-meteo.com` endpoints return HTTP 429
(Retry-After: 60), covered cities served by the offline 11,117-city climate cube
return HTTP 200 OK with zero CLIENT_FETCH_REQUIRED or UpstreamRateLimitError.
Skips cleanly on CI runners where gitignored `climate_cube_11k.parquet` is absent.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from climate_engine.api import compute as compute_mod
from climate_engine.api.errors import UpstreamRateLimitError
from climate_engine.api.main import app
from climate_engine.services.climate_cube_store import get_climate_cube_store
from climate_engine.services.cmip6_service import fetch_cmip6_projection

_CUBE_LOCAL_PATH = (
    Path(__file__).resolve().parent.parent / "climate_engine" / "data" / "climate_cube_11k.parquet"
)
_CUBE_PRESENT_LOCALLY = _CUBE_LOCAL_PATH.exists() or Path("/tmp/openplanet_climate_cube_11k.parquet").exists()

COVERED_CITIES = [
    ("Kathmandu, Nepal", 27.7172, 85.3240),
    ("Ahmedabad, India", 23.0225, 72.5714),
    ("Lagos, Nigeria", 6.5244, 3.3792),
    ("London, United Kingdom", 51.5074, -0.1278),
    ("Phoenix, United States", 33.4484, -112.0740),
    ("Delhi, India", 28.6139, 77.2090),
    ("Mumbai, India", 19.0760, 72.8777),
    ("Tokyo, Japan", 35.6762, 139.6503),
    ("New York, United States", 40.7128, -74.0060),
    ("Sao Paulo, Brazil", -23.5505, -46.6333),
]


def _block_open_meteo_with_429(attempted_urls: list[str]):
    orig_send = httpx.AsyncClient.send

    async def _guarded_send(self, request, *args, **kwargs):
        host = (request.url.host or "").lower()
        if host.endswith("open-meteo.com"):
            attempted_urls.append(str(request.url))
            return httpx.Response(
                429,
                headers={"Retry-After": "60"},
                json={"error": True, "reason": "Simulated 429 block"},
                request=request,
            )
        return await orig_send(self, request, *args, **kwargs)

    return _guarded_send


@pytest.mark.skipif(
    not _CUBE_PRESENT_LOCALLY,
    reason="Offline climate_cube_11k.parquet not present locally",
)
def test_10_covered_cities_survive_total_open_meteo_429_block(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    attempted_urls: list[str] = []

    with (
        patch.object(httpx.AsyncClient, "send", _block_open_meteo_with_429(attempted_urls)),
        patch.object(compute_mod, "_generate_hex_grid_data", new=AsyncMock(return_value=([], "mock", {}))),
        patch.object(compute_mod, "generate_strategic_analysis", new=AsyncMock(return_value={"executive": "ok"})),
        patch.object(compute_mod, "_fetch_worldbank_death_rate", new=AsyncMock(return_value=7.0)),
    ):
        client = TestClient(app)
        for city, lat, lng in COVERED_CITIES:
            for ssp in ("SSP2-4.5", "SSP5-8.5"):
                for year in ("2030", "2040", "2050"):
                    resp = client.post(
                        "/api/predict",
                        json={
                            "city": city,
                            "lat": lat,
                            "lng": lng,
                            "ssp": ssp,
                            "year": year,
                            "canopy": 0,
                            "coolRoof": 0,
                        },
                    )
                    assert resp.status_code == 200, f"{city} {ssp} {year} failed: {resp.status_code} {resp.text[:200]}"
                    body = resp.json()
                    assert body.get("code") != "CLIENT_FETCH_REQUIRED"
                    p = next(x for x in body["projections"] if str(x["year"]) == year)
                    assert p["source"].startswith("openplanet_cube_"), f"{city} {ssp} {year} used {p['source']}"
                    assert p["n_models"] == 12
                    assert p["txx_low"] <= p["peak_txx_c"] <= p["txx_high"], (
                        f"{city} {ssp} {year}: TXx ordering broken {p['txx_low']} / {p['peak_txx_c']} / {p['txx_high']}"
                    )
                    assert p["hw_days_low"] <= p["heatwave_days_exact"] <= p["hw_days_high"], (
                        f"{city} {ssp} {year}: HW ordering broken {p['hw_days_low']} / {p['heatwave_days_exact']} / {p['hw_days_high']}"
                    )
                    wb_src = body["auditTrail"]["wetbulb"]["source"]
                    assert wb_src.startswith("openplanet_cube_era5_wbt + cmip6_v2_delta")

    # Every attempted Open-Meteo call (if any) must only be non-fatal elevation enrichment, never climate/archive/forecast.
    for url in attempted_urls:
        assert "archive-api.open-meteo.com" not in url, f"Unexpected archive call: {url}"
        assert "climate-api.open-meteo.com" not in url, f"Unexpected climate call: {url}"
        assert "/v1/forecast" not in url, f"Unexpected forecast call: {url}"


@pytest.mark.skipif(
    not _CUBE_PRESENT_LOCALLY,
    reason="Offline climate_cube_11k.parquet not present locally",
)
def test_out_of_cube_and_unsupported_horizon_still_fall_back(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    # Mid-ocean coordinate must miss cube (>25 km snap)
    hit = get_climate_cube_store().lookup_index_by_coords(0.0, -30.0, max_km=25.0)
    assert hit is None

    # year > 2050 raises HorizonUnavailable cleanly (never extrapolates)
    import asyncio

    from climate_engine.services.cmip6_service import HorizonUnavailable

    base = {
        "annual_mean_c": 20.0,
        "p95_threshold_c": 30.0,
        "tx5d_baseline_c": 32.0,
        "txx_baseline_c": 33.0,
        "hw_days_baseline": 18.25,
    }
    with pytest.raises(HorizonUnavailable):
        asyncio.run(fetch_cmip6_projection(27.7172, 85.3240, "SSP2-4.5", 2070, base))

    # Unsupported SSP (ssp126) bypasses cube and triggers fallback path cleanly
    attempted_urls: list[str] = []
    from climate_engine.services import cmip6_service as cs

    cs._CACHE._cache.clear()
    cs._CMIP6_FAIL_CACHE.clear()
    with (
        patch.object(httpx.AsyncClient, "send", _block_open_meteo_with_429(attempted_urls)),
        patch.object(cs, "disk_get", return_value=None),
        patch.object(cs, "r2_get_json", new=AsyncMock(return_value=None)),
    ):
        with pytest.raises(UpstreamRateLimitError) as exc_info:
            asyncio.run(fetch_cmip6_projection(27.7172, 85.3240, "SSP1-2.6", 2050, base))
        assert exc_info.value.client_fetch is not None
        assert "cmip6_url" in exc_info.value.client_fetch
    assert os.getenv("CLIMATE_CUBE_ENABLED") == "1"
