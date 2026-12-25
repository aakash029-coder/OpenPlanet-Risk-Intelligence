"""Phase 1 single-source-of-truth parity tests.

Verifies that:
1. /api/predict, /api/climate-risk, and /api/compute all delegate to
   compute_city_projection() and return identical projections (including real 2040),
   mortality, economics, wet-bulb, and metadata for Chennai and Cairo.
2. FastAPI's SimulationResponse schema preserves canonical fields needed by the
   Dashboard so MapModule never needs a redundant /api/climate-risk call.
3. Missing death rate raises ScientificDataUnavailableError (no 7.5/8.0 substitute).
4. PROMPT_VERSION is wired into llm_service.py's cache key.
5. compute_adaptation_multipliers() preserves exact golden multipliers.
"""
from __future__ import annotations

import asyncio
import inspect
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from climate_engine.api import compute as compute_mod
from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.main import app
from climate_engine.api.physics.climate_intelligence import (
    classify_climate_intelligence,
    compute_adaptation_multipliers,
)
from climate_engine.api.physics.mortality import _fetch_worldbank_death_rate, _gasparrini_mortality
from climate_engine.services import llm_service
from climate_engine.services.socioeconomic.geocoding import GeocodingResult


def _mock_city_deps(city_cfg: dict):
    """Build deterministic mocked upstream services for a single city."""
    baseline = {
        "p95_threshold_c": city_cfg["p95"],
        "annual_mean_c": city_cfg["ann_mean"],
        "tx5d_baseline_c": city_cfg["tx5d_base"],
        "txx_baseline_c": city_cfg["txx_base"],
        "hw_days_baseline": city_cfg["hw_base"],
        "_lineage": "empirical_api",
    }
    socio = {
        "population": city_cfg["pop"],
        "city_gdp_usd": city_cfg["gdp"],
        "gdp_per_capita": city_cfg["gdp"] / city_cfg["pop"],
        "country_code": city_cfg["iso2"],
        "vulnerability_multiplier": 1.0,
        "_geocoder_source": "ghs_ucdb_r2024a",
        "_gdp_is_proxy": False,
        "urban_profile": {
            "ucdb_id": city_cfg["ucdb_id"],
            "city_name": city_cfg["name"],
            "country_name": city_cfg["country"],
            "koppen_code": city_cfg["koppen"],
            "koppen_label": city_cfg["koppen_label"],
            "pop_2025": city_cfg["pop"],
            "built_pct": city_cfg["built_pct"],
            "max_feasible_canopy_increase_pct": 10.0,
            "paintable_roof_fraction_cap": 0.11,
            "water_stress_score": 3.5,
            "hospitals_per_100k": 2.0,
            "hdi_2020": 0.65,
        },
    }
    geo = GeocodingResult(
        city_population=int(city_cfg["pop"]),
        country_code=city_cfg["iso2"],
        latitude=city_cfg["lat"],
        longitude=city_cfg["lng"],
        elevation=10.0,
        elevation_source="dem",
        source="test_fixture",
    )
    ci = classify_climate_intelligence(
        lat=city_cfg["lat"],
        ann_mean_c=city_cfg["ann_mean"],
        rh_p95=city_cfg["rh_p95"],
        p95_temp_c=city_cfg["p95"],
    )

    async def fake_cmip6(lat, lng, ssp_code, yr, base, cooling, **kwargs):
        offset = {2030: 1.0, 2040: 1.7, 2050: 2.3}[yr]
        hw_add = {2030: 6.0, 2040: 11.0, 2050: 17.0}[yr]
        return {
            "tx5d_raw_c": city_cfg["tx5d_base"] + offset,
            "txx_raw_c": city_cfg["txx_base"] + offset,
            "hw_days_raw": city_cfg["hw_base"] + hw_add,
            "mean_temp_raw_c": city_cfg["ann_mean"] + offset * 0.7,
            "tx5d_c": city_cfg["tx5d_base"] + offset - cooling,
            "txx_c": city_cfg["txx_base"] + offset - cooling,
            "hw_days": max(0.0, city_cfg["hw_base"] + hw_add - cooling * 3.5),
            "mean_temp_c": city_cfg["ann_mean"] + offset * 0.7 - cooling,
            "source": "cmip6_ensemble_test",
            "n_models": 2,
        }

    async def fake_wb(lat, lng, ssp_code, yr):
        add = {2030: 0.4, 2040: 0.8, 2050: 1.2}[yr]
        return {
            "baseline_wb_c": city_cfg["wb_base"],
            "projected_wb_c": city_cfg["wb_base"] + add,
            "capped": False,
        }

    async def fake_eras(*args, **kwargs):
        return {
            "era1": {"label": "1995-2004", "peak_temp": city_cfg["txx_base"] - 0.5, "avg_mean_temp": city_cfg["ann_mean"] - 0.4},
            "era2": {"label": "2005-2014", "peak_temp": city_cfg["txx_base"] - 0.2, "avg_mean_temp": city_cfg["ann_mean"] - 0.2},
            "era3": {"label": "2015-2024", "peak_temp": city_cfg["txx_base"], "avg_mean_temp": city_cfg["ann_mean"]},
        }

    return baseline, socio, geo, ci, fake_cmip6, fake_wb, fake_eras


CITY_FIXTURES = [
    {
        "name": "Chennai",
        "country": "India",
        "query": "Chennai, India",
        "iso2": "IN",
        "ucdb_id": 1001,
        "lat": 13.0399,
        "lng": 80.1949,
        "koppen": "Aw",
        "koppen_label": "Tropical Savanna",
        "p95": 36.2,
        "ann_mean": 28.8,
        "tx5d_base": 38.0,
        "txx_base": 39.1,
        "hw_base": 5.0,
        "wb_base": 28.2,
        "rh_p95": 87.0,
        "pop": 11_470_000.0,
        "gdp": 78_000_000_000.0,
        "death_rate": 7.1,
        "built_pct": 68.0,
    },
    {
        "name": "Cairo",
        "country": "Egypt",
        "query": "Cairo, Egypt",
        "iso2": "EG",
        "ucdb_id": 1002,
        "lat": 30.0444,
        "lng": 31.2357,
        "koppen": "BWh",
        "koppen_label": "Hot Desert",
        "p95": 38.0,
        "ann_mean": 22.1,
        "tx5d_base": 39.7,
        "txx_base": 42.6,
        "hw_base": 19.0,
        "wb_base": 24.1,
        "rh_p95": 58.0,
        "pop": 21_750_000.0,
        "gdp": 105_000_000_000.0,
        "death_rate": 5.9,
        "built_pct": 64.0,
    },
]


@pytest.mark.parametrize("cfg", CITY_FIXTURES, ids=["chennai", "cairo"])
def test_all_three_endpoints_share_single_source_of_truth(cfg):
    baseline, socio, geo, ci, fake_cmip6, fake_wb, fake_eras = _mock_city_deps(cfg)
    with (
        patch.object(compute_mod, "geocode_city", new=AsyncMock(return_value=geo)),
        patch.object(compute_mod, "fetch_historical_baseline_full", new=AsyncMock(return_value=baseline)),
        patch.object(compute_mod, "fetch_live_socioeconomics", new=AsyncMock(return_value=socio)),
        patch.object(compute_mod, "_fetch_worldbank_death_rate", new=AsyncMock(return_value=cfg["death_rate"])),
        patch.object(compute_mod, "_fetch_relative_humidity_live", new=AsyncMock(return_value=cfg["rh_p95"])),
        patch.object(compute_mod, "_fetch_era5_humidity_p95", new=AsyncMock(return_value=cfg["rh_p95"])),
        patch.object(compute_mod, "fetch_historical_eras", new=AsyncMock(side_effect=fake_eras)),
        patch.object(compute_mod, "classify_koppen_live", new=AsyncMock(return_value={"koppen_code": cfg["koppen"], "source": "test", "macro": ci})),
        patch.object(compute_mod, "fetch_cmip6_projection", new=AsyncMock(side_effect=fake_cmip6)),
        patch.object(compute_mod, "fetch_wetbulb_profile", new=AsyncMock(side_effect=fake_wb)),
        patch.object(compute_mod, "_generate_hex_grid_data", new=AsyncMock(return_value=([], "test", {}))),
        patch.object(compute_mod, "generate_strategic_analysis", new=AsyncMock(return_value={"executive": "ok"})),
    ):
        client = TestClient(app)
        predict_resp = client.post(
            "/api/predict",
            json={
                "city": cfg["query"],
                "lat": cfg["lat"],
                "lng": cfg["lng"],
                "ssp": "SSP2-4.5",
                "year": "2050",
                "canopy": 10,
                "coolRoof": 11,
            },
        )
        compute_resp = client.post(
            "/api/compute",
            json={
                "city": cfg["query"],
                "lat": cfg["lat"],
                "lng": cfg["lng"],
                "ssp": "SSP2-4.5",
                "year": "2050",
                "canopy": 10,
                "coolRoof": 11,
            },
        )
        risk_resp = client.post(
            "/api/climate-risk",
            json={
                "location_hint": cfg["query"],
                "lat": cfg["lat"],
                "lng": cfg["lng"],
                "ssp": "SSP2-4.5",
                "canopy_offset_pct": 10,
                "albedo_offset_pct": 11,
            },
        )

    assert predict_resp.status_code == 200
    assert compute_resp.status_code == 200
    assert risk_resp.status_code == 200

    p = predict_resp.json()
    c = compute_resp.json()
    r = risk_resp.json()

    # SimulationResponse must retain canonical fields so Dashboard never double-fetches
    for field in ("threshold_c", "tx5d_baseline_c", "gdp_usd", "population", "death_rate", "baseline", "era5_humidity_p95"):
        assert p[field] is not None, f"/api/predict stripped canonical field {field}"
        assert p[field] == c[field] == r[field], f"Drift across endpoints on {field}"

    assert p["confidence"]["tier"] == c["confidence"]["tier"] == "MODERATE"
    assert p["confidence"]["input_data_quality"] == c["confidence"]["input_data_quality"] == "Verified"
    assert p["confidence"]["ensemble_tier"] == c["confidence"]["ensemble_tier"] == "MODERATE"
    assert p["confidence"]["ensemble_label"] == "Moderate — 2-Model HighResMIP Subset"
    assert r["confidence"]["tier"] == "MODERATE"
    assert r["confidence"]["historical_data_available"] is None

    # Real 2040 horizon and identical numeric/audit values on all three endpoints
    # (audit_trail.confidence.historical_data_available is intentionally None when include_eras=False)
    def _strip_era_flag(rows):
        out = []
        for row in rows:
            copy = {**row}
            at = dict(copy.get("audit_trail") or {})
            at.pop("confidence", None)
            copy["audit_trail"] = at
            out.append(copy)
        return out

    assert _strip_era_flag(p["projections"]) == _strip_era_flag(c["projections"]) == _strip_era_flag(r["projections"])
    years = [row["year"] for row in p["projections"]]
    assert years == [2030, 2040, 2050]

    # Headline metrics match 2050 projection record verbatim
    p2050 = next(row for row in p["projections"] if row["year"] == 2050)
    assert p["metrics"]["deaths"] == f"{p2050['attributable_deaths']:,}"
    assert p["metrics"]["heatwave"] == str(p2050["heatwave_days"])
    assert p["metrics"]["peak_txx"] == round(p2050["peak_txx_c"], 1)
    assert float(p["metrics"]["wbt"]) == round(p2050["wbt_max_c"], 1)


def test_missing_death_rate_raises_scientific_unavailable_error():
    with pytest.raises(ScientificDataUnavailableError):
        asyncio.run(_fetch_worldbank_death_rate(""))

    with pytest.raises(ScientificDataUnavailableError):
        _gasparrini_mortality(
            pop=1_000_000,
            baseline_death_rate_per1000=None,
            temp_excess_c=2.0,
            hw_days=10.0,
            vulnerability_multiplier=1.0,
        )


def test_llm_cache_key_includes_prompt_version():
    assert hasattr(llm_service, "PROMPT_VERSION")
    assert isinstance(llm_service.PROMPT_VERSION, str) and llm_service.PROMPT_VERSION
    src = inspect.getsource(llm_service.generate_strategic_analysis)
    assert "PROMPT_VERSION" in src


def test_adaptation_multipliers_golden_values():
    """Phase 3 Item 9: unsourced latFactor * skyFactor heuristic dropped -> identity (1.0, 1.0)."""
    chennai_c, chennai_a = compute_adaptation_multipliers(13.0399, "Aw")
    cairo_c, cairo_a = compute_adaptation_multipliers(30.0444, "BWh")
    pune_c, pune_a = compute_adaptation_multipliers(18.5204, "Aw")
    assert (chennai_c, chennai_a) == (1.0, 1.0)
    assert (cairo_c, cairo_a) == (1.0, 1.0)
    assert (pune_c, pune_a) == (1.0, 1.0)


def test_wrong_santamouris_doi_absent_from_repo():
    """Phase 3 Item 7 regression: Gul (2015) wrong DOI must not reappear anywhere in source/docs."""
    import pathlib

    bad_doi = "10.1016/" + "j.enbuild.2014.11.027"
    root = pathlib.Path(__file__).resolve().parent.parent
    scan_dirs = [root / "climate_engine", root / "frontend" / "src", root / "hf_space"]
    scan_files = [root / "README.md"]
    hits = []
    for f in scan_files:
        if f.exists() and bad_doi in f.read_text(encoding="utf-8", errors="ignore"):
            hits.append(str(f))
    for d in scan_dirs:
        if not d.exists():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".json"}:
                if bad_doi in p.read_text(encoding="utf-8", errors="ignore"):
                    hits.append(str(p))
    assert hits == [], f"Wrong Santamouris DOI (Gul 2015) found in: {hits}"


def test_partial_cmip6_ensemble_raises_unavailable():
    from climate_engine.services import cmip6_service as cs

    fake_daily = {
        "time": [f"{y}-06-15" for y in range(2011, 2051)],
        "temperature_2m_max": [35.0] * 40,
        "temperature_2m_mean": [28.0] * 40,
        "dew_point_2m_mean": [22.0] * 40,
    }
    baseline = {
        "p95_threshold_c": 34.0,
        "annual_mean_c": 27.0,
        "tx5d_baseline_c": 35.0,
        "txx_baseline_c": 36.0,
        "hw_days_baseline": 10.0,
    }
    # Combined CMIP6 fetch returns only 4 of 7 models (< 5 quorum) -> MUST still raise
    async def below_quorum(lat, lng, models, client):
        return {m: (fake_daily if i < 4 else None) for i, m in enumerate(models)}

    with patch.object(cs, "_fetch_cmip6_models_combined", side_effect=below_quorum):
        with pytest.raises(ScientificDataUnavailableError, match="Incomplete CMIP6 ensemble"):
            asyncio.run(cs.fetch_cmip6_projection(13.04, 80.19, "SSP2-4.5", 2050, baseline))


def test_koppen_and_wetbulb_rh_raise_on_era5_failure():
    from climate_engine.api.physics import koppen, wetbulb

    with patch.object(koppen, "fetch_era5_monthly_normals", new=AsyncMock(side_effect=ValueError("boom"))):
        with pytest.raises(ScientificDataUnavailableError):
            asyncio.run(koppen.classify_koppen_live(13.04, 80.19, ann_mean_c=28.0, rh_p95=80.0, p95_temp_c=36.0))

    with (
        patch("climate_engine.services.cmip6_service.fetch_era5_bundle", new=AsyncMock(side_effect=ValueError("boom"))),
        patch("climate_engine.services.cmip6_service.fetch_nasa_power_bundle", new=AsyncMock(side_effect=ValueError("nasa down"))),
    ):
        wetbulb._ERA5_CACHE.clear()
        with pytest.raises(ScientificDataUnavailableError):
            asyncio.run(wetbulb._fetch_era5_humidity_p95(13.04, 80.19))
