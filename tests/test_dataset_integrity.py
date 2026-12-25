"""Automated 11,117-city dataset, ETL, spatial-cache, and socioeconomic integrity suite."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PARQUET_PATH = ROOT / "climate_engine" / "data" / "cities_11k.parquet"
VAULT_PATH = ROOT / "climate_engine" / "data" / "socio_vault.json"

HAS_PARQUET = PARQUET_PATH.exists()


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_zero_placeholder_or_corrupted_city_names():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    assert len(df) == 11117
    names = df["city_name"].astype(str).str.strip()
    assert (names == "").sum() == 0
    assert (names == "-").sum() == 0
    assert (names == "АЗС").sum() == 0
    assert names.str.lower().isin({"unknown", "n/a", "null", "none"}).sum() == 0


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_zero_canopy_expansion_over_open_land():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    built_pct = df["built_frac_2025"].fillna(0.0) * 100.0
    canopy_pct = df["current_tree_canopy_pct"].fillna(0.0)
    max_cap = df["max_feasible_canopy_increase_pct"].fillna(0.0)

    # No city may have positive canopy expansion pushing built + canopy + max_cap > 100.0%
    over = (built_pct + canopy_pct + max_cap > 100.01) & (max_cap > 0.0)
    assert int(over.sum()) == 0, f"Found {int(over.sum())} canopy expansion violations"
    assert (max_cap >= 0.0).all()
    assert (max_cap <= 30.0).all()


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_zero_colliding_export_slugs():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    assert "export_slug" in df.columns
    slugs = df["export_slug"].astype(str).str.strip()
    assert (slugs == "").sum() == 0
    assert slugs.nunique() == len(df) == 11117


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_no_silent_water_stress_defaults():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    assert "water_stress_status" in df.columns
    null_ws = df["water_stress_score"].isna()
    assert int(null_ws.sum()) == 1724
    assert (df.loc[null_ws, "water_stress_status"] == "unknown").all()
    assert (df.loc[~null_ws, "water_stress_status"] == "known").all()
    assert (df.loc[null_ws, "water_stress_label"] == "Unknown / No Aqueduct Coverage").all()
    assert int(df.loc[null_ws, "canopy_water_warning"].notna().sum()) == 0
    assert not df.loc[null_ws, "mitigation_reason"].str.contains("1.5/5", na=False).any()


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_french_overseas_departments_separated_and_in_vault():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    expected = {
        "Réunion": ("REU", 4),
        "Martinique": ("MTQ", 1),
        "Mayotte": ("MYT", 1),
        "French Guiana": ("GUF", 1),
    }
    vault = json.loads(VAULT_PATH.read_text())
    for country, (iso3, count) in expected.items():
        sub = df[df["country_name"] == country]
        assert len(sub) == count, f"Expected {count} rows for {country}, got {len(sub)}"
        assert (sub["iso3"] == iso3).all(), f"{country} must use ISO3 {iso3}, not FRA"
        assert iso3 in vault, f"{iso3} missing from socio_vault.json"
        assert vault[iso3]["death_rate"] is not None and vault[iso3]["death_rate"] > 0
        assert vault[iso3]["gdp_per_capita"] is not None and vault[iso3]["gdp_per_capita"] > 0
        assert "INSEE" in str(vault[iso3].get("source", ""))


@pytest.mark.skipif(not HAS_PARQUET, reason="cities_11k.parquet absent in clean-room CI runner")
def test_gdp_scaling_consistency_and_density_flags():
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    # gdp_per_capita_nominal_usd must equal gdp_latest_nominal_usd / pop_2025 within $1
    recomp = df["gdp_latest_nominal_usd"] / df["pop_2025"]
    diff = (recomp - df["gdp_per_capita_nominal_usd"]).abs()
    assert float(diff.max()) < 1.0

    # Reference capitals sanity check (finite, positive, non-inverted)
    for city, country, low, high in [
        ("London", "United Kingdom", 35_000, 90_000),
        ("Cairo", "Egypt", 1_500, 10_000),
        ("La Paz", "Bolivia", 2_500, 8_000),
        ("Tromsø", "Norway", 50_000, 130_000),
    ]:
        row = df[(df["city_name"] == city) & (df["country_name"] == country)].iloc[0]
        pc = float(row["gdp_per_capita_nominal_usd"])
        assert low <= pc <= high, f"{city}, {country} gdp_pc={pc} outside [{low}, {high}]"
        assert math.isfinite(pc)

    # Extreme density outliers (>60k/km²) must be flagged explicitly
    assert "density_anomaly_flag" in df.columns
    dens = df["pop_2025"] / df["area_km2"].clip(lower=0.1)
    assert bool(df.loc[dens > 60_000.0, "density_anomaly_flag"].all())


def test_spatial_cache_keys_use_quarter_degree_cell_key():
    for rel in [
        "climate_engine/api/physics/wetbulb.py",
        "climate_engine/services/historical_service.py",
        "climate_engine/services/cmip6_service.py",
    ]:
        src = (ROOT / rel).read_text()
        assert "_cell_key(" in src, f"{rel} must use _cell_key()"
        assert "round(lat, 2)" not in src, f"{rel} must not use round(lat, 2) cache key"


def test_ucdb_store_preserves_unknown_water_stress_and_slug():
    from climate_engine.services.socioeconomic.ucdb_store import UcdbStore, get_ucdb_store

    store = get_ucdb_store()
    if not store.rows:
        pytest.skip("cities_11k.parquet absent in clean-room CI runner")

    null_row = next(r for r in store.rows if r["water_stress_score"] is None)
    prof = UcdbStore.build_urban_profile(null_row)
    assert prof["water_stress_status"] == "unknown"
    assert prof["water_stress_label"] == "Unknown / No Aqueduct Coverage"
    assert prof["canopy_water_warning"] is None
    assert prof["export_slug"]

    # High-altitude/overseas French department lookup resolves REU (not FRA)
    sd = store.lookup_by_name("Saint-Denis", "Réunion")
    assert sd is not None
    assert sd["iso3"] == "REU"


def test_pct_over65_source_provenance_and_production_backtest_report():
    import asyncio

    import httpx

    from climate_engine.services.socioeconomic import fetch_live_socioeconomics
    from climate_engine.services.socioeconomic.worldbank import fetch_country_indicators

    async def _check_ind():
        async with httpx.AsyncClient() as client:
            reu_ind = await fetch_country_indicators("REU", "RE", client)
            fra_ind = await fetch_country_indicators("FRA", "FR", client)
            return reu_ind, fra_ind

    # French DOM (null pct_over65 in socio_vault.json) must explicitly flag fallback_estimated
    reu_ind, fra_ind = asyncio.run(_check_ind())
    assert reu_ind["pct_over65_source"] == "fallback_estimated"
    # Country with observed pct_over65 must flag socio_vault
    assert fra_ind["pct_over65_source"] == "socio_vault"
    assert fra_ind["pct_over65"] == 20.0

    # When parquet is loaded, Saint-Denis (REU) profile must carry pct_over65_source
    from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store

    if get_ucdb_store().rows:
        reu_socio = asyncio.run(fetch_live_socioeconomics("Saint-Denis, Réunion"))
        assert reu_socio["pct_over65_source"] == "fallback_estimated"

    # Reproducible production backtest report must exist (20+ event LOOCV + original 5-event slice)
    report_path = ROOT / "docs" / "production_backtest_report.json"
    assert report_path.exists()
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep["summary"]["production_saturated"]["events_tested"] >= 20
    assert rep["summary"]["original_5_events_science_v2"]["events_tested"] == 5
    assert rep["summary"]["production_saturated"]["within_2x_count"] >= 8
    assert rep["loocv_candidates"]["model_a_guardrails_only"]["strictly_improves_over_baseline"] is True
    assert rep["summary"]["original_5_events_science_v2"]["within_2x_count"] == 2
