"""Unit tests for R2-backed 11,422-city UCDB store, search endpoint, and urban_profile."""
from __future__ import annotations

from fastapi.testclient import TestClient

from climate_engine.api.main import app
from climate_engine.services.socioeconomic.ucdb_store import UcdbStore, get_ucdb_store


def test_cities_search_endpoint_strict_ucdb():
    client = TestClient(app)

    r_ahm = client.get("/api/cities/search?q=Ahmedabad&limit=5")
    assert r_ahm.status_code == 200
    ahm_results = r_ahm.json()["results"]
    assert len(ahm_results) >= 1
    assert ahm_results[0]["city_name"] == "Ahmedabad"
    assert ahm_results[0]["country_name"] == "India"
    assert ahm_results[0]["pop_2025"] > 7_000_000

    # Unicode / accent folding: "Mexico" matches "México"
    r_mex = client.get("/api/cities/search?q=Mexico&limit=5")
    assert r_mex.status_code == 200
    mex_results = r_mex.json()["results"]
    assert len(mex_results) >= 1
    assert any("Mexico" in item["city_name"] or "México" in item["city_name"] for item in mex_results)

    # Cities without official World Bank Nominal GDP (e.g. Pyongyang) return [] in search
    r_pyo = client.get("/api/cities/search?q=Pyongyang&limit=10")
    assert r_pyo.status_code == 200
    assert r_pyo.json()["results"] == []

    # Unlisted rural coordinate/village returns []
    r_swem = client.get("/api/cities/search?q=Swem&limit=10")
    assert r_swem.status_code == 200
    assert r_swem.json()["results"] == []


def test_ucdb_urban_profile_labels_ranks_and_null_guards():
    store = get_ucdb_store()
    assert len(store.rows) == 11117

    ahm = store.lookup_by_name("Ahmedabad", "India")
    assert ahm is not None
    profile = UcdbStore.build_urban_profile(ahm)
    assert profile["koppen_code"] == "BSh"
    assert profile["koppen_label"] == "Hot Semi-Arid"
    assert profile["lcz_label"] != "Unclassified"
    assert profile["country_pop_rank"] >= 1
    assert profile["country_city_count"] >= 1000
    assert profile["gdp_nominal_usd"] is not None and profile["gdp_nominal_usd"] > 40_000_000_000

    # Unverified cities lacking nominal GDP are excluded from the 11,117-city parquet
    assert store.lookup_by_name("Pyongyang") is None

    # Synthetic null-GDP row guard must remain None (never 0)
    null_row = {**ahm, "gdp_nominal_usd": None, "gdp_per_capita_usd": None, "hospitals_count": None, "hospitals_per_100k": None}
    null_profile = UcdbStore.build_urban_profile(null_row)
    assert null_profile["gdp_nominal_usd"] is None
    assert null_profile["gdp_per_capita_usd"] is None
    assert null_profile["hospitals_per_100k"] is None

    # New hazard, mitigation, and slider constraint fields
    assert profile["water_stress_score"] is not None
    assert profile["mitigation_primary_action"] is not None
    assert profile["max_feasible_canopy_increase_pct"] is not None
    assert profile["paintable_roof_fraction_cap"] is not None
    assert isinstance(profile["canopy_water_warning"], bool)

    # ERA5-HEAT UTCI 50yr trend (Mumbai) & 2070 climate shift (London)
    mum = store.lookup_by_name("Mumbai", "India")
    assert mum is not None
    mum_profile = UcdbStore.build_urban_profile(mum)
    assert mum_profile["utci_hot_days_2020"] == 255
    assert mum_profile["utci_hot_days_delta_50yr"] == 26
    assert "pluvial, riverine, and coastal" in mum_profile["mitigation_reason"]

    lon = store.lookup_by_name("London", "United Kingdom")
    assert lon is not None
    lon_profile = UcdbStore.build_urban_profile(lon)
    assert lon_profile["koppen_ssp585_2070"] == "Cfa"
    assert lon_profile["koppen_ssp585_2070_label"] == "Humid Subtropical"


def test_dhaka_central_coords_resolve_to_dhaka_not_savar():
    """Central Dhaka (23.7764, 90.4024) must match Dhaka (6090), not satellite Savar (6000)."""
    store = get_ucdb_store()
    hit = store.lookup_by_coords(23.7764, 90.4024)
    assert hit is not None
    assert str(hit["ucdb_id"]) == "6090"
    assert hit["city_name"] == "Dhaka"
    assert hit["pop_2025"] > 35_000_000
