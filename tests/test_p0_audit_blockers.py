"""Unit tests for P0 security, physics, spatial, and HTTP contract fixes."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from climate_engine.api import compute as compute_mod
from climate_engine.api._helpers import _data_unavailable
from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.main import app
from climate_engine.api.physics.climate_intelligence import classify_climate_intelligence
from climate_engine.services.socioeconomic.geocoding import GeocodingResult
from climate_engine.settings import EnvMode, Settings


def test_settings_production_fails_closed_on_insecure_defaults():
    """Production mode must raise RuntimeError when CORS_ORIGINS='*' or default SECRET_KEY."""
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(
            ENV_MODE=EnvMode.production,
            CORS_ORIGINS="https://openplanetrisk.com",
            SECRET_KEY="dev-secret-change-in-production-min32chars",
        )

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        Settings(
            ENV_MODE=EnvMode.production,
            CORS_ORIGINS="*",
            SECRET_KEY="a-very-strong-production-secret-key-at-least-32-chars",
        )

    ok = Settings(
        ENV_MODE=EnvMode.production,
        CORS_ORIGINS="https://openplanetrisk.com,https://www.openplanetrisk.com",
        SECRET_KEY="a-very-strong-production-secret-key-at-least-32-chars",
    )
    assert ok.ENV_MODE == EnvMode.production


def test_data_unavailable_returns_http_503():
    """ScientificDataUnavailableError must map to HTTP 503, never 404."""
    exc = _data_unavailable("ERA5 unavailable")
    assert exc.status_code == 503

    client = TestClient(app)
    with patch(
        "climate_engine.api.routers.predict.compute_city_projection",
        new=AsyncMock(side_effect=ScientificDataUnavailableError("mock upstream down")),
    ):
        resp = client.post(
            "/api/compute",
            json={
                "city": "Nowhere, ZZ",
                "lat": 10.0,
                "lng": 20.0,
                "ssp": "SSP2-4.5",
                "year": "2050",
                "canopy": 0,
                "coolRoof": 0,
            },
        )
    assert resp.status_code == 503
    assert "Scientific Data Unavailable" in resp.json()["detail"]


def test_asi_submit_signature_auth_and_error_codes():
    """POST /submit must enforce HMAC signature when configured and never mask auth/JSON errors as 200."""
    client = TestClient(app)
    secret = "super-secret-asi-webhook-key-123456"
    payload_obj = {"content": [{"type": "text", "text": "What is the heat risk for Mumbai?"}]}
    payload_b64 = base64.b64encode(json.dumps(payload_obj).encode("utf-8")).decode("ascii")
    valid_sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()

    # Malformed JSON -> HTTP 400
    r_bad = client.post("/submit", content="{not-json", headers={"Content-Type": "application/json"})
    assert r_bad.status_code == 400

    with patch.dict("os.environ", {"ASI_WEBHOOK_SECRET": secret}):
        # Missing signature -> HTTP 401
        r_missing = client.post("/submit", json={"payload": payload_b64})
        assert r_missing.status_code == 401

        # Invalid signature -> HTTP 403
        r_invalid = client.post("/submit", json={"payload": payload_b64, "signature": "deadbeef"})
        assert r_invalid.status_code == 403

        # Valid signature -> HTTP 200 + rate-limit header
        with patch(
            "climate_engine.api.routers.asi._get_asi_climate_summary",
            new=AsyncMock(return_value="Mumbai ok"),
        ):
            r_ok = client.post("/submit", json={"payload": payload_b64, "signature": valid_sig})
        assert r_ok.status_code == 200
        assert "x-ratelimit-limit" in {k.lower() for k in r_ok.headers.keys()}


def test_asi_submit_production_requires_auth_config():
    """POST /submit must reject unauthenticated requests in production if no auth secret is set."""
    client = TestClient(app)
    with (
        patch.dict("os.environ", {"ASI_WEBHOOK_SECRET": ""}, clear=False),
        patch("climate_engine.api.routers.asi.settings.ENV_MODE", EnvMode.production),
        patch("climate_engine.api.routers.asi.settings.API_KEYS", ""),
    ):
        resp = client.post("/submit", json={"city": "Mumbai"})
    assert resp.status_code == 403


def _base_mocks(
    *,
    name: str,
    lat: float,
    lng: float,
    iso2: str,
    ucdb_koppen: str,
    era5_koppen: str,
    wbt_by_year: dict[int, float],
    mean_by_year: dict[int, float],
    hw_by_year: dict[int, float] | None = None,
):
    hw_map = hw_by_year or {2030: 20.4, 2040: 24.4, 2050: 28.4}
    baseline = {
        "p95_threshold_c": 35.0,
        "annual_mean_c": 10.0,
        "tx5d_baseline_c": 36.0,
        "txx_baseline_c": 38.0,
        "hw_days_baseline": 15.0,
        "_lineage": "empirical_api",
    }
    socio = {
        "population": 5_000_000,
        "city_gdp_usd": 100_000_000_000.0,
        "gdp_per_capita": 20_000.0,
        "country_code": iso2,
        "vulnerability_multiplier": 1.0,
        "_geocoder_source": "ghs_ucdb_r2024a",
        "_gdp_is_proxy": False,
        "urban_profile": {
            "ucdb_id": 1234,
            "city_name": name,
            "country_name": "Testland",
            "iso3": "CHN" if iso2 == "CN" else "ARE",
            "koppen_code": ucdb_koppen,
            "koppen_label": ucdb_koppen,
            "pop_2025": 5_000_000,
            "built_pct": 40.0,
            "max_feasible_canopy_increase_pct": 20.0,
            "paintable_roof_fraction_cap": 0.15,
            "water_stress_score": 2.0,
            "hospitals_per_100k": 2.0,
            "hdi_2020": 0.78,
        },
    }
    geo = GeocodingResult(
        city_population=5_000_000,
        country_code=iso2,
        latitude=lat,
        longitude=lng,
        elevation=10.0,
        elevation_source="dem",
        source="test_fixture",
    )
    ci = classify_climate_intelligence(lat=lat, ann_mean_c=20.0, rh_p95=60.0, p95_temp_c=35.0)

    async def fake_cmip6(la, ln, ssp_code, yr, base, cooling, **kwargs):
        off = {2030: 1.0, 2040: 1.8, 2050: 2.5}[yr]
        return {
            "tx5d_raw_c": 36.0 + off,
            "txx_raw_c": 38.0 + off,
            "hw_days_raw": hw_map[yr],
            "mean_temp_raw_c": mean_by_year[yr],
            "tx5d_c": 36.0 + off - cooling,
            "txx_c": 38.0 + off - cooling,
            "hw_days": max(0.0, hw_map[yr] - cooling * 3.5),
            "mean_temp_c": mean_by_year[yr] - cooling,
            "source": "cmip6_test",
            "n_models": 2,
        }

    async def fake_wb(la, ln, ssp_code, yr):
        return {
            "baseline_wb_c": 22.0,
            "projected_wb_c": wbt_by_year[yr],
            "capped": False,
        }

    async def fake_koppen(la, ln, **kwargs):
        return {"koppen_code": era5_koppen, "source": "era5_live", "macro": ci}

    return baseline, socio, geo, fake_cmip6, fake_wb, fake_koppen


def test_compute_monotonicity_lethal_flag_koppen_and_hw_exact():
    """Verify monotonic wbt/mean_temp, unified lethal_risk_flag >=31°C, effective_koppen, and heatwave_days_exact."""
    baseline, socio, geo, fake_cmip6, fake_wb, fake_koppen = _base_mocks(
        name="Beijing",
        lat=39.9042,
        lng=116.4074,
        iso2="CN",
        ucdb_koppen="BSk",
        era5_koppen="Dwa",
        # Non-monotonic wet-bulb (like Riyadh 23.50 -> 23.26) and mean_temp (like Denver 10.62 -> 10.59)
        wbt_by_year={2030: 30.2, 2040: 31.4, 2050: 31.11},
        mean_by_year={2030: 10.62, 2040: 10.59, 2050: 11.29},
        hw_by_year={2030: 20.4, 2040: 24.4, 2050: 28.4},
    )

    with (
        patch.object(compute_mod, "geocode_city", new=AsyncMock(return_value=geo)),
        patch.object(compute_mod, "fetch_historical_baseline_full", new=AsyncMock(return_value=baseline)),
        patch.object(compute_mod, "fetch_live_socioeconomics", new=AsyncMock(return_value=socio)),
        patch.object(compute_mod, "_fetch_worldbank_death_rate", new=AsyncMock(return_value=7.5)),
        patch.object(compute_mod, "_fetch_era5_humidity_p95", new=AsyncMock(return_value=65.0)),
        patch.object(compute_mod, "_fetch_relative_humidity_live", new=AsyncMock(return_value=55.0)),
        patch.object(compute_mod, "fetch_historical_eras", new=AsyncMock(return_value=None)),
        patch.object(compute_mod, "classify_koppen_live", new=fake_koppen),
        patch.object(compute_mod, "fetch_cmip6_projection", new=fake_cmip6),
        patch.object(compute_mod, "fetch_wetbulb_profile", new=fake_wb),
    ):
        res = asyncio.run(
            compute_mod.compute_city_projection(
                city="Beijing, China",
                lat=39.9042,
                lng=116.4074,
                ssp="SSP5-8.5",
                year=2050,
                include_hex=False,
                include_ai=False,
                include_eras=False,
            )
        )

    projs = {p["year"]: p for p in res["projections"]}

    # 1. Monotonic wbt_max_c and mean_temp_c
    assert projs[2030]["wbt_max_c"] == 30.2
    assert projs[2040]["wbt_max_c"] == 31.4
    assert projs[2050]["wbt_max_c"] == 31.4
    assert projs[2030]["mean_temp_c"] == 10.62
    assert projs[2040]["mean_temp_c"] == 10.62
    assert projs[2050]["mean_temp_c"] == 11.29

    # 2. Unified lethal_risk_flag (>=31.0°C) across metrics, projections[], and auditTrail.wetbulb
    assert res["metrics"]["lethal_risk_flag"] is True
    assert projs[2050]["lethal_risk_flag"] is True
    assert res["auditTrail"]["wetbulb"]["lethal_risk_flag"] is True
    assert projs[2030]["lethal_risk_flag"] is False
    assert projs[2050]["theoretical_35c_flag"] is False
    assert res["metrics"]["theoretical_35c_flag"] is False

    # 3. Köppen split-brain eliminated: climateIntelligence.koppen_class matches effective_koppen
    assert res["climateIntelligence"]["koppen_class"] == "BSk"

    # 4. Unrounded heatwave_days_exact exposed alongside integer heatwave_days
    assert projs[2050]["heatwave_days"] == 28
    assert projs[2050]["heatwave_days_exact"] == pytest.approx(28.4)


def test_compute_fails_fast_on_missing_death_rate_before_remote_http():
    """Unsupported ISO3 death rate must raise ScientificDataUnavailableError before fetching RH/eras."""
    baseline, socio, geo, _, _, _ = _base_mocks(
        name="NoRateCity",
        lat=15.0,
        lng=15.0,
        iso2="XX",
        ucdb_koppen="BWh",
        era5_koppen="BWh",
        wbt_by_year={2030: 25.0, 2040: 26.0, 2050: 27.0},
        mean_by_year={2030: 25.0, 2040: 26.0, 2050: 27.0},
    )
    socio["urban_profile"]["iso3"] = "ZZZ"

    mock_rh_p95 = AsyncMock(return_value=50.0)
    mock_rh_live = AsyncMock(return_value=45.0)
    mock_eras = AsyncMock(return_value=None)

    with (
        patch.object(compute_mod, "geocode_city", new=AsyncMock(return_value=geo)),
        patch.object(compute_mod, "fetch_historical_baseline_full", new=AsyncMock(return_value=baseline)),
        patch.object(compute_mod, "fetch_live_socioeconomics", new=AsyncMock(return_value=socio)),
        patch.object(
            compute_mod,
            "_fetch_worldbank_death_rate",
            new=AsyncMock(side_effect=ScientificDataUnavailableError("no rate for ZZZ")),
        ),
        patch.object(compute_mod, "_fetch_era5_humidity_p95", new=mock_rh_p95),
        patch.object(compute_mod, "_fetch_relative_humidity_live", new=mock_rh_live),
        patch.object(compute_mod, "fetch_historical_eras", new=mock_eras),
    ):
        with pytest.raises(ScientificDataUnavailableError, match="ZZZ"):
            asyncio.run(
                compute_mod.compute_city_projection(
                    city="NoRateCity",
                    lat=15.0,
                    lng=15.0,
                    ssp="SSP2-4.5",
                    year=2050,
                    include_hex=False,
                    include_ai=True,
                    include_eras=True,
                )
            )

    mock_rh_p95.assert_not_called()
    mock_rh_live.assert_not_called()
    mock_eras.assert_not_called()
