"""Tests for browser-direct Open-Meteo 429 fallback & R2 write-through ingestion."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from climate_engine.api.errors import UpstreamRateLimitError
from climate_engine.api.main import app
from climate_engine.services import cmip6_service


def _make_era5_payload(n_days: int = 3653, tmax: float = 34.0) -> dict:
    times = [f"2011-01-{(i % 28) + 1:02d}" for i in range(n_days)]
    return {
        "elevation": 612.0,
        "daily": {
            "time": times,
            "temperature_2m_max": [tmax] * n_days,
            "temperature_2m_mean": [tmax - 6.0] * n_days,
            "precipitation_sum": [0.5] * n_days,
            "relative_humidity_2m_mean": [35.0] * n_days,
            "dew_point_2m_mean": [14.0] * n_days,
            "wet_bulb_temperature_2m_max": [22.0] * n_days,
        },
    }


def _make_cmip6_payload(models: list[str], n_days: int = 14610, tmax: float = 35.0) -> dict:
    times = [f"2011-01-{(i % 28) + 1:02d}" for i in range(n_days)]
    daily: dict = {"time": times}
    for m in models:
        daily[f"temperature_2m_max_{m}"] = [tmax] * n_days
        daily[f"temperature_2m_mean_{m}"] = [tmax - 5.0] * n_days
        daily[f"dew_point_2m_mean_{m}"] = [15.0] * n_days
    return {"daily": daily}


def test_build_open_meteo_urls_strict_https():
    urls = cmip6_service.build_open_meteo_urls(24.7136, 46.6753)
    assert urls["cmip6_url"].startswith("https://climate-api.open-meteo.com/v1/climate?")
    assert urls["era5_url"].startswith("https://archive-api.open-meteo.com/v1/archive?")
    for model in cmip6_service.CMIP6_ALL_MODELS:
        assert model in urls["cmip6_url"]
    assert "latitude=24.7136" in urls["cmip6_url"]
    assert "longitude=46.6753" in urls["era5_url"]


def test_ingest_valid_full_payload_writes_exact_r2_keys(monkeypatch):
    r2_calls: list[tuple[str, object]] = []
    disk_calls: dict[str, object] = {}
    mem_calls: dict[str, object] = {}

    monkeypatch.setattr(cmip6_service, "r2_schedule_put", lambda k, v: r2_calls.append((k, v)))
    monkeypatch.setattr(cmip6_service, "disk_set", lambda k, v: disk_calls.__setitem__(k, v))
    monkeypatch.setattr(cmip6_service, "_cache_set", lambda k, v: mem_calls.__setitem__(k, v))

    lat, lng = 24.7136, 46.6753
    cell = cmip6_service._cell_key(lat, lng)
    out = cmip6_service.ingest_client_climate_payload(
        lat,
        lng,
        {
            "era5": _make_era5_payload(),
            "cmip6": _make_cmip6_payload(cmip6_service.CMIP6_ALL_MODELS),
        },
    )

    assert out == {"cell": cell, "era5_cached": True, "cmip6_models_cached": 7}
    r2_keys = {k for k, _ in r2_calls}
    assert r2_keys == {
        f"cache/era5_v1/{cell}.json.gz",
        f"cache/cmip6_v2_7model/{cell}.json.gz",
    }
    era5_bundle = dict(r2_calls)[f"cache/era5_v1/{cell}.json.gz"]
    assert era5_bundle["_grid_elevation_m"] == 612.0
    cmip6_bundle = dict(r2_calls)[f"cache/cmip6_v2_7model/{cell}.json.gz"]
    assert set(cmip6_bundle.keys()) == set(cmip6_service.CMIP6_ALL_MODELS)
    assert f"era5_bundle_{cell}_{cmip6_service.ERA5_BASELINE_START}_{cmip6_service.ERA5_BASELINE_END}" in mem_calls
    assert f"era5_bundle_{cell}_{cmip6_service.ERA5_BASELINE_START}_{cmip6_service.ERA5_BASELINE_END}" in disk_calls


def test_ingest_accepts_5_of_7_quorum(monkeypatch):
    r2_calls: list[tuple[str, object]] = []
    monkeypatch.setattr(cmip6_service, "r2_schedule_put", lambda k, v: r2_calls.append((k, v)))
    monkeypatch.setattr(cmip6_service, "disk_set", lambda k, v: None)
    monkeypatch.setattr(cmip6_service, "_cache_set", lambda k, v: None)

    subset = cmip6_service.CMIP6_ALL_MODELS[:5]
    out = cmip6_service.ingest_client_climate_payload(
        50.4501,
        30.5234,
        {"cmip6": _make_cmip6_payload(subset)},
    )
    assert out["cmip6_models_cached"] == 5
    assert out["era5_cached"] is False
    assert len(r2_calls) == 1
    assert r2_calls[0][0].startswith("cache/cmip6_v2_7model/")


@pytest.mark.parametrize(
    "bad_payload",
    [
        {},
        {"cmip6": _make_cmip6_payload(cmip6_service.CMIP6_ALL_MODELS[:4])},
        {"era5": {"daily": {"time": ["2011-01-01"], "temperature_2m_max": [30.0]}}},
        {"era5": _make_era5_payload(tmax=999.0)},
        {"cmip6": {"not_daily": []}},
        {"era5": {"daily": {"time": ["2011-01-01"] * 3653, "temperature_2m_max": ["bad"] * 3653}}},
    ],
)
def test_ingest_rejects_invalid_or_below_quorum_payloads(bad_payload):
    with pytest.raises(ValueError):
        cmip6_service.ingest_client_climate_payload(24.7136, 46.6753, bad_payload)


def test_api_compute_returns_client_fetch_required_on_429():
    client = TestClient(app)
    urls = cmip6_service.build_open_meteo_urls(24.7136, 46.6753)
    with patch(
        "climate_engine.api.routers.predict.compute_city_projection",
        new=AsyncMock(
            side_effect=UpstreamRateLimitError(
                "Rate limited",
                retry_after_s=45,
                client_fetch=urls,
            )
        ),
    ):
        resp = client.post(
            "/api/compute",
            json={
                "city": "Riyadh, Saudi Arabia",
                "lat": 24.7136,
                "lng": 46.6753,
                "ssp": "SSP2-4.5",
                "year": "2050",
                "canopy": 0,
                "coolRoof": 0,
            },
        )
    assert resp.status_code == 429
    body = resp.json()
    assert body["status"] == 429
    assert body["code"] == "CLIENT_FETCH_REQUIRED"
    assert body["cmip6_url"] == urls["cmip6_url"]
    assert body["era5_url"] == urls["era5_url"]
    assert body["retryAfter"] == 45
    assert resp.headers.get("retry-after") is not None


def test_api_compute_rejects_malformed_client_payload_with_422():
    client = TestClient(app)
    resp = client.post(
        "/api/compute",
        json={
            "city": "Riyadh, Saudi Arabia",
            "lat": 24.7136,
            "lng": 46.6753,
            "ssp": "SSP2-4.5",
            "year": "2050",
            "canopy": 0,
            "coolRoof": 0,
            "client_climate_payload": {
                "cmip6": _make_cmip6_payload(cmip6_service.CMIP6_ALL_MODELS[:3]),
            },
        },
    )
    assert resp.status_code == 422
    assert "quorum" in resp.json()["detail"].lower()


def test_api_compute_ingests_valid_client_payload_and_computes(monkeypatch):
    client = TestClient(app)
    ingested_args: list[tuple[float, float, dict]] = []

    def fake_ingest(lat, lng, payload):
        ingested_args.append((lat, lng, payload))
        return {"cell": "24.75_46.75", "era5_cached": True, "cmip6_models_cached": 7}

    monkeypatch.setattr("climate_engine.api.routers.predict.ingest_client_climate_payload", fake_ingest)
    mock_compute = AsyncMock(
        return_value={
            "metrics": {"temp": "44.2°C"},
            "hexGrid": [],
            "charts": {},
        }
    )
    with patch("climate_engine.api.routers.predict.compute_city_projection", new=mock_compute):
        resp = client.post(
            "/api/compute",
            json={
                "city": "Riyadh, Saudi Arabia",
                "lat": 24.7136,
                "lng": 46.6753,
                "ssp": "SSP2-4.5",
                "year": "2050",
                "canopy": 0,
                "coolRoof": 0,
                "client_climate_payload": {
                    "era5": {"daily": {"time": ["2011-01-01"]}},
                },
            },
        )
    assert resp.status_code == 200
    assert len(ingested_args) == 1
    assert mock_compute.await_count == 1
