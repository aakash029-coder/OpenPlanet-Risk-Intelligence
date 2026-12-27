"""
tests/test_global_accuracy.py — Global accuracy harness (§6).

Validates the OpenPlanet engine for a reference panel of cities spanning every
climate extreme, comparing each output field to a cited reputable reference
within a stated tolerance, and asserting structural invariants that catch the
known defect classes (backwards projection, null-island, inflated GDP,
non-coincident wet-bulb, mis-classified Köppen).

Run modes
---------
Default (fast, offline, deterministic):
    pytest tests/test_global_accuracy.py
  Asserts the committed fixture (tests/fixtures/engine_outputs.json) — recorded
  from live ERA5/CMIP6/World Bank/DEM APIs — against the references. This is the
  CI gate; it never touches the network, so the build cannot flake on upstream
  rate limits.

Live (re-validate against live APIs):
    pytest tests/test_global_accuracy.py -m live --run-live
  Recomputes each city from live APIs and asserts the same references/invariants.

Regenerate the fixture with:  python tests/generate_fixtures.py
"""
from __future__ import annotations

import asyncio
import json
import math
import os

import pytest

HERE = os.path.dirname(__file__)
REF_PATH = os.path.join(HERE, "reference_cities.json")
FIXTURE_PATH = os.path.join(HERE, "fixtures", "engine_outputs.json")

with open(REF_PATH, encoding="utf-8") as _fh:
    _REF = json.load(_fh)
CITIES = _REF["cities"]
TOL = _REF["_meta"]["tolerances"]

# Per-field tolerances (documented in reference_cities.json _meta.tolerances).
COORD_TOL_DEG = 0.75
TEMP_TOL_C = 2.6
ELEV_ABS_M = 60.0
ELEV_PCT = 0.12
POP_BAND = (0.5, 1.8)
# Primate/capital metros in unequal economies legitimately run well above national
# nominal GDP/capita (Delhi, Cairo, London ≈ 1.3–1.7×); the hard metro ≤ national
# cap still bounds the top. Lower bound guards against gross under-scaling.
GDP_PC_BAND = (0.5, 2.0)


# ── Fixture / live data access ─────────────────────────────────────────────────

def _load_fixture() -> dict:
    if not os.path.exists(FIXTURE_PATH):
        pytest.skip(
            "Fixture missing — run `python tests/generate_fixtures.py` to record "
            "engine outputs from live APIs."
        )
    with open(FIXTURE_PATH, encoding="utf-8") as fh:
        return json.load(fh)


_FIXTURE = _load_fixture() if os.path.exists(FIXTURE_PATH) else {}


def _engine_output(request, city: dict) -> dict:
    """Return engine output for a city — from fixture (default) or live."""
    name = city["name"]
    if request.config.getoption("--run-live"):
        from tests._engine_probe import compute_city
        return asyncio.run(compute_city(city["query"]))
    data = _FIXTURE.get(name)
    if not data:
        pytest.skip(f"No fixture entry for {name}; regenerate the fixture.")
    if not data.get("_ok", False):
        pytest.fail(f"Engine failed to compute {name}: {data.get('_error')}")
    return data


def _ids(cities):
    return [c["name"] for c in cities]


# ── Per-field accuracy vs references ───────────────────────────────────────────

@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_coordinate_not_null_island_and_near_reference(request, city):
    out = _engine_output(request, city)
    lat, lng = out["lat"], out["lng"]
    assert not (abs(lat) < 0.01 and abs(lng) < 0.01), f"{city['name']}: null-island (0,0) leak"
    dlat = abs(lat - city["ref_lat"])
    # Longitude wrap tolerance near the antimeridian (e.g. Funafuti ~179.2E).
    dlng = abs(lng - city["ref_lon"])
    dlng = min(dlng, 360.0 - dlng)
    assert dlat <= COORD_TOL_DEG and dlng <= COORD_TOL_DEG, (
        f"{city['name']}: resolved ({lat:.3f},{lng:.3f}) is "
        f"{dlat:.2f}°/{dlng:.2f}° from reference centre ({city['ref_lat']},{city['ref_lon']})"
    )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_elevation_within_tolerance(request, city):
    out = _engine_output(request, city)
    elev = out["elevation_m"]
    assert elev is not None and math.isfinite(elev)
    assert -450.0 <= elev <= 6000.0, f"{city['name']}: elevation {elev} m outside plausible global range"
    ref = city["ref_elevation_m"]
    tol = max(ELEV_ABS_M, ELEV_PCT * abs(ref))
    assert abs(elev - ref) <= tol, (
        f"{city['name']}: elevation {elev} m vs reference {ref} m (±{tol:.0f} m) "
        f"[source: {out.get('elevation_source')}]"
    )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_baseline_annual_mean_temp(request, city):
    out = _engine_output(request, city)
    t = out["baseline_annual_mean_c"]
    ref = city["ref_annual_mean_c"]
    tol = city.get("temp_tol_c", TEMP_TOL_C)  # per-city override for documented Arctic-amplification cases
    assert abs(t - ref) <= tol, (
        f"{city['name']}: baseline annual mean {t}°C vs reference {ref}°C (±{tol}°C)"
    )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_koppen_main_group(request, city):
    out = _engine_output(request, city)
    main = out["koppen_main"]
    accepted = set(city.get("koppen_alt_main", [city["koppen_main"]]))
    accepted.add(city["koppen_main"])
    assert main in accepted, (
        f"{city['name']}: Köppen {out['koppen_code']} (main '{main}') "
        f"not in accepted {sorted(accepted)} (anchor {city['koppen_anchor']})"
    )


@pytest.mark.parametrize("city", [c for c in CITIES if c.get("assert_population", True)],
                         ids=_ids([c for c in CITIES if c.get("assert_population", True)]))
def test_metro_population_band(request, city):
    out = _engine_output(request, city)
    pop = out["population"]
    ref = city["ref_metro_pop"]
    lo, hi = POP_BAND[0] * ref, POP_BAND[1] * ref
    assert lo <= pop <= hi, (
        f"{city['name']}: metro population {pop:,} outside [{lo:,.0f}, {hi:,.0f}] "
        f"(reference {ref:,})"
    )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_metro_gdp_scaling_and_national_cap(request, city):
    out = _engine_output(request, city)
    metro_gdp = out["metro_gdp_usd"]
    national = out["national_gdp_usd"]
    pop = out["population"]

    assert metro_gdp > 0 and math.isfinite(metro_gdp)
    # Hard invariant: metro GDP can never exceed national GDP.
    if national:
        assert metro_gdp <= national * 1.001, (
            f"{city['name']}: metro GDP ${metro_gdp/1e9:.1f}B exceeds national ${national/1e9:.1f}B"
        )
    # Implied metro GDP per capita within the documented band of national WDI —
    # only where the metro population itself is reliable (skip tiny places whose
    # census falls below the engine's 10k floor and defaults to a national figure).
    if city.get("assert_population", True):
        nat_pc = city["ref_national_gdp_pc_usd"]
        implied_pc = metro_gdp / pop if pop else 0.0
        lo, hi = GDP_PC_BAND[0] * nat_pc, GDP_PC_BAND[1] * nat_pc
        assert lo <= implied_pc <= hi, (
            f"{city['name']}: implied metro GDP/capita ${implied_pc:,.0f} outside "
            f"[${lo:,.0f}, ${hi:,.0f}] of national WDI ${nat_pc:,}"
        )


# ── Structural invariants (catch the defect classes without external data) ─────

@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_projection_monotonic_and_above_baseline(request, city):
    out = _engine_output(request, city)
    base = out["baseline_tx5d_c"]
    tx_2030 = out["projections"]["2030"]["tx5d_c"]
    tx_2050 = out["projections"]["2050"]["tx5d_c"]
    assert tx_2050 >= base, f"{city['name']}: Tx5d_2050 {tx_2050} < baseline {base} (backwards projection)"
    assert tx_2030 >= base, f"{city['name']}: Tx5d_2030 {tx_2030} < baseline {base}"
    assert tx_2050 >= tx_2030, f"{city['name']}: Tx5d_2050 {tx_2050} < Tx5d_2030 {tx_2030}"


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_heatwave_days_non_decreasing(request, city):
    out = _engine_output(request, city)
    base = out["baseline_hw_days"]
    hw_2030 = out["projections"]["2030"]["hw_days"]
    hw_2050 = out["projections"]["2050"]["hw_days"]
    assert hw_2030 >= base - 1e-6, f"{city['name']}: heatwave days 2030 {hw_2030} < baseline {base}"
    assert hw_2050 >= hw_2030 - 1e-6, f"{city['name']}: heatwave days 2050 {hw_2050} < 2030 {hw_2030}"


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_warming_delta_within_ipcc_plausible_bounds(request, city):
    out = _engine_output(request, city)
    delta = out["projections"]["2050"]["tx5d_c"] - out["baseline_tx5d_c"]
    assert 0.0 <= delta <= 6.0, (
        f"{city['name']}: 2050 warming delta {delta:.2f}°C outside IPCC-plausible [0, 6]°C"
    )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_wetbulb_below_drybulb_and_survivability(request, city):
    out = _engine_output(request, city)
    wbt = out["wbt_proj_c"]
    dry = out["projections"]["2050"]["tx5d_c"]
    assert wbt <= dry + 1e-6, f"{city['name']}: wet-bulb {wbt} > dry-bulb {dry}"
    assert wbt <= 35.0 + 1e-6, f"{city['name']}: wet-bulb {wbt} exceeds 35°C survivability cap"


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_no_nan_or_none_in_outputs(request, city):
    out = _engine_output(request, city)
    numeric_fields = [
        out["lat"], out["lng"], out["elevation_m"],
        out["baseline_annual_mean_c"], out["baseline_p95_c"], out["baseline_tx5d_c"],
        out["baseline_hw_days"], out["wbt_proj_c"], out["population"], out["metro_gdp_usd"],
        out["projections"]["2030"]["tx5d_c"], out["projections"]["2050"]["tx5d_c"],
        out["projections"]["2030"]["hw_days"], out["projections"]["2050"]["hw_days"],
    ]
    for v in numeric_fields:
        assert v is not None and isinstance(v, (int, float)) and math.isfinite(v), (
            f"{city['name']}: non-finite/None value in outputs: {v}"
        )


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_runtime_guard_does_not_degrade(request, city):
    """The runtime accuracy guard must verify (or only correct) every real city —
    never withhold data for a legitimate location on the reference panel."""
    from climate_engine.api.physics.accuracy_guard import verify_prediction
    out = _engine_output(request, city)
    _, report = verify_prediction({
        "lat": out["lat"], "lng": out["lng"], "elevation_m": out["elevation_m"],
        "koppen_main": out["koppen_main"],
        "baseline_annual_mean_c": out["baseline_annual_mean_c"],
        "baseline_tx5d_c": out["baseline_tx5d_c"],
        "baseline_hw_days": out["baseline_hw_days"],
        "tx5d_2030_c": out["projections"]["2030"]["tx5d_c"],
        "tx5d_2050_c": out["projections"]["2050"]["tx5d_c"],
        "hw_2030": out["projections"]["2030"]["hw_days"],
        "hw_2050": out["projections"]["2050"]["hw_days"],
        "wbt_proj_c": out["wbt_proj_c"], "dry_bulb_2050_c": out["projections"]["2050"]["tx5d_c"],
        "population": out["population"], "metro_gdp_usd": out["metro_gdp_usd"],
        "national_gdp_usd": out["national_gdp_usd"],
    })
    rep = report.to_dict()
    assert rep["status"] != "degraded", f"{city['name']}: guard withheld {rep['withheld']}"


@pytest.mark.parametrize("city", CITIES, ids=_ids(CITIES))
def test_koppen_classification_source_is_authoritative(request, city):
    """Köppen must come from ERA5 monthly normals, not the heuristic fallback."""
    out = _engine_output(request, city)
    assert out["koppen_source"] == "era5_monthly_normals", (
        f"{city['name']}: Köppen fell back to {out['koppen_source']} (expected era5_monthly_normals)"
    )


# ── Phase 4: 8-City Global Generalization Pipeline Suite (Offline Deterministic) ─

_EIGHT_CITY_PROFILES = [
    {
        "name": "Dublin, Ireland",
        "lat": 53.3331, "lng": -6.2489, "elev": 14.0,
        "ann_mean": 10.1, "p95": 18.8, "tx5d_base": 21.8, "txx_base": 26.8, "hw_base": 18.0,
        "rh_p95": 88.0, "koppen": "Cfb", "pop": 1_059_000, "metro_gdp": 149.4e9, "gdp_pc": 85_000,
        "txx_bounds": (24.0, 34.0), "warming_factor": 1.15,
    },
    {
        "name": "New Delhi, India",
        "lat": 28.6139, "lng": 77.2090, "elev": 216.0,
        "ann_mean": 25.3, "p95": 41.2, "tx5d_base": 43.3, "txx_base": 45.6, "hw_base": 22.0,
        "rh_p95": 48.0, "koppen": "BSh", "pop": 32_000_000, "metro_gdp": 115.0e9, "gdp_pc": 2_500,
        "txx_bounds": (44.0, 52.0), "warming_factor": 1.35,
    },
    {
        "name": "Dubai, UAE",
        "lat": 25.2048, "lng": 55.2708, "elev": 5.0,
        "ann_mean": 28.5, "p95": 42.8, "tx5d_base": 44.6, "txx_base": 46.8, "hw_base": 26.0,
        "rh_p95": 41.0, "koppen": "BWh", "pop": 3_500_000, "metro_gdp": 185.0e9, "gdp_pc": 49_000,
        "txx_bounds": (45.0, 53.0), "warming_factor": 1.40,
    },
    {
        "name": "Sydney, Australia",
        "lat": -33.8688, "lng": 151.2093, "elev": 39.0,
        "ann_mean": 18.2, "p95": 28.5, "tx5d_base": 31.2, "txx_base": 38.2, "hw_base": 20.0,
        "rh_p95": 82.0, "koppen": "Cfa", "pop": 5_300_000, "metro_gdp": 380.0e9, "gdp_pc": 65_000,
        "txx_bounds": (36.0, 45.0), "warming_factor": 1.25,
    },
    {
        "name": "Reykjavik, Iceland",
        "lat": 64.1355, "lng": -21.8954, "elev": 37.0,
        "ann_mean": 5.2, "p95": 13.5, "tx5d_base": 16.5, "txx_base": 20.1, "hw_base": 17.0,
        "rh_p95": 86.0, "koppen": "Cfc", "pop": 240_000, "metro_gdp": 19.0e9, "gdp_pc": 78_000,
        "txx_bounds": (18.0, 27.0), "warming_factor": 1.55,
    },
    {
        "name": "La Paz, Bolivia",
        "lat": -16.4897, "lng": -68.1193, "elev": 3640.0,
        "ann_mean": 9.8, "p95": 17.8, "tx5d_base": 19.2, "txx_base": 22.1, "hw_base": 19.0,
        "rh_p95": 68.0, "koppen": "Cwc", "pop": 2_050_000, "metro_gdp": 8.4e9, "gdp_pc": 3_700,
        "txx_bounds": (20.0, 28.0), "warming_factor": 1.30,
    },
    {
        "name": "Lagos, Nigeria",
        "lat": 6.4541, "lng": 3.3947, "elev": 10.0,
        "ann_mean": 27.2, "p95": 33.4, "tx5d_base": 34.4, "txx_base": 36.2, "hw_base": 24.0,
        "rh_p95": 91.0, "koppen": "Aw", "pop": 15_400_000, "metro_gdp": 41.0e9, "gdp_pc": 1_800,
        "txx_bounds": (35.0, 42.0), "warming_factor": 1.15,
    },
    {
        "name": "Tokyo, Japan",
        "lat": 35.6762, "lng": 139.6503, "elev": 40.0,
        "ann_mean": 16.3, "p95": 33.2, "tx5d_base": 35.4, "txx_base": 37.8, "hw_base": 21.0,
        "rh_p95": 84.0, "koppen": "Cfa", "pop": 37_000_000, "metro_gdp": 1_650.0e9, "gdp_pc": 34_000,
        "txx_bounds": (36.0, 44.0), "warming_factor": 1.30,
    },
]


@pytest.mark.parametrize("city", _EIGHT_CITY_PROFILES, ids=[c["name"] for c in _EIGHT_CITY_PROFILES])
def test_eight_city_global_pipeline_consistency(city):
    """
    End-to-end deterministic verification across 8 diverse global cities:
    TXx bounds + SSP monotonicity, H3 hex grid non-empty & matching legend scale,
    biome adaptation guidance without Mumbai/Chennai hardcoding, and finite impacts.
    """
    from offline_fallbacks import ipcc_deterministic_projection as _ipcc_deterministic_projection

    from climate_engine.api._helpers import _generate_hex_grid_data
    from climate_engine.api.physics.climate_intelligence import (
        climate_intelligence_to_dict,
    )
    from climate_engine.api.physics.economics import compute_hybrid_economic_loss
    from climate_engine.api.physics.koppen import koppen_to_macro
    from climate_engine.api.physics.mortality import _gasparrini_mortality

    baseline = {
        "annual_mean_c": city["ann_mean"],
        "p95_threshold_c": city["p95"],
        "tx5d_baseline_c": city["tx5d_base"],
        "txx_baseline_c": city["txx_base"],
        "hw_days_baseline": city["hw_base"],
    }

    p245 = _ipcc_deterministic_projection(baseline, "ssp245", 2050, city["warming_factor"], 0.0)
    p585 = _ipcc_deterministic_projection(baseline, "ssp585", 2050, city["warming_factor"], 0.0)

    lo_t, hi_t = city["txx_bounds"]
    assert lo_t <= p245["txx_c"] <= hi_t, f"{city['name']}: SSP245 TXx {p245['txx_c']} out of bounds"
    assert baseline["txx_baseline_c"] <= p245["txx_c"] <= p585["txx_c"]

    # Health & Economic consistency
    deaths = _gasparrini_mortality(city["pop"], 8.5, p245["delta_tx5d_c"], p245["hw_days"], 1.0)
    loss = compute_hybrid_economic_loss(
        city["metro_gdp"], p245["mean_temp_c"], p245["tx5d_c"], p245["hw_days"], city["gdp_pc"]
    )
    assert math.isfinite(deaths) and deaths >= 0.0
    assert math.isfinite(loss) and loss > 0.0  # Even La Paz / Reykjavik get realistic non-zero floor

    # Biome & Köppen guidance
    macro = koppen_to_macro(city["koppen"])
    ci_dict = climate_intelligence_to_dict(macro, precise_code=city["koppen"], rh_p95=city["rh_p95"])
    note = ci_dict["biome_adaptation_note"]
    assert "Mumbai" not in note and "Chennai" not in note

    # H3 hex grid & dynamic legend domain (must bracket hex temps with zero tropical clamping)
    hexes, _cov, grid_meta = asyncio.run(
        _generate_hex_grid_data(
            city_name=city["name"],
            city_wbt=min(p245["txx_c"] - 3.0, 29.0),
            city_temp=p245["txx_c"],
            p95_rh=city["rh_p95"],
            ann_mean=city["ann_mean"],
            center_lat_hint=city["lat"],
            center_lng_hint=city["lng"],
        )
    )
    assert len(hexes) >= 19, f"{city['name']}: collapsed hex grid ({len(hexes)})"
    temps = [h["temp_c"] for h in hexes]
    assert all(isinstance(t, (int, float)) and math.isfinite(t) for t in temps)
    assert abs(max(temps) - p245["txx_c"]) <= 0.5
    dom = grid_meta["color_scale_domain"]
    assert dom[0] <= min(temps) and dom[1] >= max(temps)
    if p245["txx_c"] < 32.0:
        assert dom[1] < 34.0, f"{city['name']}: cool city domain leaked high cap {dom}"


def test_new_delhi_unification_bounds_and_warming_delta():
    """Verify New Delhi resolves to full metro coordinates/pop/bounds (>800 hexes) and realistic 2050 warming."""
    from offline_fallbacks import ipcc_deterministic_projection as _ipcc_deterministic_projection

    from climate_engine.api._helpers import _CITY_COORDS, _coords_vault_key
    from climate_engine.services.socioeconomic import _city_vault_key, fetch_live_socioeconomics

    key = _coords_vault_key("New Delhi, India")
    assert key == "new_delhi_india"
    coord = _CITY_COORDS[key]
    assert abs(coord["lat"] - 28.6139) < 0.02
    assert abs(coord["lng"] - 77.2090) < 0.02

    assert _city_vault_key("New Delhi, India") == "new_delhi_india"
    socio = asyncio.run(fetch_live_socioeconomics("New Delhi, India"))
    assert socio["population"] >= 20_000_000

    # Tier-1 official EC JRC GHS-UCDB R2024A polygon resolves New Delhi offline (zero Nominatim)
    from unittest.mock import patch

    from climate_engine.api.physics import hex_grid as _hex_grid

    cov_ucdb = asyncio.run(_hex_grid.get_city_hexagons("New Delhi, India", 9, coord["lat"], coord["lng"]))
    assert cov_ucdb.coverage_method == "ucdb_r2024a_polygon"
    assert cov_ucdb.boundary_source == "ucdb_r2024a_polygon"
    assert len(cov_ucdb.hexagons) > 800

    # Tier-2 verified OSM relation 1942586 NCT Delhi polygon remains intact as fallback
    poly_entry = _hex_grid._CITY_POLYGONS["new_delhi_india"]
    assert poly_entry.get("osm_relation_id") == 1942586
    assert len(poly_entry["coordinates"][0]) > 50
    with patch.object(_hex_grid, "_try_ucdb_r2024a_polygon", return_value=None):
        cov = asyncio.run(_hex_grid.get_city_hexagons("New Delhi, India", 9, coord["lat"], coord["lng"]))
    assert cov.coverage_method == "verified_city_polygon"
    assert cov.boundary_source == "verified_city_polygon"
    assert len(cov.hexagons) > 800
    assert cov.coverage_area_km2 == 1484.0
    import h3
    pts = [h3.cell_to_latlng(hx) for hx in cov.hexagons]
    lats = [p[0] for p in pts]
    lngs = [p[1] for p in pts]
    assert min(lats) >= 28.38 and max(lats) <= 28.90
    assert min(lngs) >= 76.82 and max(lngs) <= 77.36
    # Verify non-rectangular silhouette: corner cells outside NCT border must NOT be present
    nw_corner = [p for p in pts if p[0] > 28.83 and p[1] < 76.92]
    se_corner = [p for p in pts if p[0] < 28.44 and p[1] > 77.30]
    assert len(nw_corner) == 0 and len(se_corner) == 0

    # Realistic IPCC AR6 warming floor for BSh (warming_factor=1.35)
    base = {"annual_mean_c": 24.44, "p95_threshold_c": 40.9, "tx5d_baseline_c": 43.14, "txx_baseline_c": 44.0, "hw_days_baseline": 18.2}
    p245 = _ipcc_deterministic_projection(base, "ssp245", 2050, 1.35, 0.0)
    p585 = _ipcc_deterministic_projection(base, "ssp585", 2050, 1.35, 0.0)
    assert p245["txx_c"] - base["txx_baseline_c"] >= 1.0
    assert p585["txx_c"] > p245["txx_c"]
