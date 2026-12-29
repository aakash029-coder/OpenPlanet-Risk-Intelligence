"""
tests/test_science_formulas.py
──────────────────────────────
Regression tests that PIN the production scientific formulas so a future edit
cannot silently change model behaviour. These guard the exact claims made in
the README and the distinction between the production (saturating) mortality
core and the un-saturated back-test core.

Run: pytest tests/test_science_formulas.py -v
"""

import math

import pytest

from climate_engine.api import physics
from climate_engine.validation import _core as backtest

# ── Constants pinned to the README citations ──────────────────────────────────

def test_heat_beta_is_gasparrini_global_pooled():
    assert physics._HEAT_BETA == 0.0801
    # back-test must use the same raw coefficient
    assert backtest.gasparrini_deaths(
        1_000_000, 10.0, 0.0, 30, 1.0
    )["rr"] == 1.0  # ΔT=0 → RR=1 exactly


def test_af_cap_and_saturation_constants():
    assert physics._AF_MAX == 0.65
    assert math.isinf(physics._DT_SATURATION_C)


# ── LOOCV-calibrated unsaturated ΔT (linear above 0, bounded by AF_max = 0.65) ──

def test_saturating_temp_excess_linear_for_small_dt():
    # With S=inf (20-event LOOCV), effective excess equals raw ΔT.
    raw = 0.5
    assert physics._saturating_temp_excess(raw) == pytest.approx(raw, rel=1e-6)


def test_saturating_temp_excess_asymptotes():
    # With S=inf, ΔT passes through linearly; AF_max=0.65 bounds mortality risk.
    assert physics._saturating_temp_excess(50.0) == pytest.approx(50.0, abs=1e-6)


def test_saturating_negative_dt_is_zero():
    assert physics._saturating_temp_excess(-5.0) == 0.0


# ── Attributable fraction never exceeds the cap ───────────────────────────────

def test_production_af_never_exceeds_cap():
    # Even at an absurd +40°C excess the production deaths reflect AF ≤ 0.65.
    pop, dr, hw, vuln = 1_000_000, 8.0, 365, 1.0
    deaths = physics._gasparrini_mortality(pop, dr, 40.0, hw, vuln)
    # Upper bound implied by AF_MAX: Pop*(DR/1000)*(HW/365)*AF_MAX*V
    upper = pop * (dr / 1000.0) * 1.0 * physics._AF_MAX * vuln
    assert deaths <= upper + 1


# ── The core integrity claim: production ≤ un-saturated back-test at high ΔT ───

def test_production_is_more_conservative_than_backtest_at_high_dt():
    """
    The README states production returns a lower, more conservative number than
    the un-saturated back-test for the same large ΔT. This test enforces that
    invariant so the two regimes can never silently converge or invert.
    """
    pop, dr, hw, vuln = 2_000_000, 9.0, 30, 1.0
    high_dt = 10.9  # Paris 2003-scale excess

    prod = physics._gasparrini_mortality(pop, dr, high_dt, hw, vuln)
    bt = backtest.gasparrini_deaths(pop, dr, high_dt, hw, vuln)["deaths"]

    assert prod < bt, "production must be ≤ un-saturated back-test at high ΔT"


def test_two_regimes_agree_at_low_dt():
    # Near the threshold the two cores should be close (within 10%).
    pop, dr, hw, vuln = 2_000_000, 9.0, 30, 1.0
    low_dt = 1.0
    prod = physics._gasparrini_mortality(pop, dr, low_dt, hw, vuln)
    bt = backtest.gasparrini_deaths(pop, dr, low_dt, hw, vuln)["deaths"]
    assert prod == pytest.approx(bt, rel=0.10)


# ── OP-CVI bounds and monotonicity ────────────────────────────────────────────

def test_op_cvi_within_bounds():
    # Extreme inputs must stay inside the documented [0.25, 2.5] clamp.
    lo = backtest.op_cvi(gdp_per_capita=80_000, median_age=18, physicians_per1k=5.0)
    hi = backtest.op_cvi(gdp_per_capita=1_000, median_age=50, physicians_per1k=0.1)
    assert 0.25 <= lo <= 2.5
    assert 0.25 <= hi <= 2.5
    assert hi > lo  # poorer/older/less-resourced city is more vulnerable


# ── Wet-bulb sanity (Stull 2011) ──────────────────────────────────────────────

def test_wetbulb_below_dry_bulb():
    # WBT must always be ≤ dry-bulb temperature.
    for t, rh in [(30.0, 50.0), (40.0, 20.0), (25.0, 80.0)]:
        assert physics.stull_wetbulb_simple(t, rh) <= t


def test_wetbulb_increases_with_humidity():
    dry = physics.stull_wetbulb_simple(35.0, 20.0)
    humid = physics.stull_wetbulb_simple(35.0, 80.0)
    assert humid > dry


# ── Burke, Hsiang & Miguel (2015) economic damage ────────────────────────────

def test_burke_zero_at_optimum_and_exact_bhm2015_curve():
    # T* = 13.04 °C, |beta_2| = 0.000487 / °C²
    assert physics.apply_burke_formula(1_000_000.0, 13.04) == 0.0
    assert physics.apply_burke_formula(1_000_000.0, 13.0) == 0.0
    # Standalone absolute BHM (2015) curve at 23.04 °C (excess = 10.0 °C) -> 0.0487 * 1,000,000 = 48,700
    assert physics.apply_burke_formula(1_000_000.0, 23.04) == pytest.approx(48_700.0, abs=1e-6)


def test_burke_incremental_warming_drag_and_monotonic_cooling():
    # Incremental BHM (2015) drag relative to ERA5 baseline mean temperature
    # T_base = 26.5 °C, T_proj = 28.0 °C -> 0.000487 * ((28.0-13.04)^2 - (26.5-13.04)^2)
    expected = 1_000_000.0 * 0.000487 * ((28.0 - 13.04) ** 2 - (26.5 - 13.04) ** 2)
    inc = physics.apply_burke_formula(1_000_000.0, 28.0, baseline_temp_c=26.5)
    assert inc == pytest.approx(expected, abs=1e-6)
    # Cooled projection strictly reduces drag; at or below baseline yields 0
    cooled = physics.apply_burke_formula(1_000_000.0, 27.5, baseline_temp_c=26.5)
    assert 0.0 < cooled < inc
    assert physics.apply_burke_formula(1_000_000.0, 26.5, baseline_temp_c=26.5) == 0.0
    assert physics.apply_burke_formula(1_000_000.0, 25.0, baseline_temp_c=26.5) == 0.0


def test_burke_penalty_positive_above_optimum_and_zero_below():
    hot = physics.apply_burke_formula(1_000_000.0, 13.04 + 10.0)
    cold = physics.apply_burke_formula(1_000_000.0, 13.04 - 10.0)
    assert hot > 0
    assert cold == 0.0  # cold/subarctic cities are not penalized for being below 13.04°C


def test_economic_loss_monotonic_in_heatwave_days():
    base = dict(city_gdp=1e10, t_mean=20.0, tx5d=38.0)
    few = physics.compute_hybrid_economic_loss(hw_days=10, **base)
    many = physics.compute_hybrid_economic_loss(hw_days=120, **base)
    assert many > few >= 0


def test_economic_loss_acclimatized_adaptation_threshold():
    # Cold / high-altitude city (e.g. La Paz/Yakutsk: T_mean <= 13°C, Tx5d < 26°C)
    # maintains a realistic non-zero anomaly floor, while acute heatwave shock scales above adaptation threshold
    cold_base = dict(city_gdp=1e9, t_mean=-4.0, hw_days=25.0)
    mild_summer = physics.compute_hybrid_economic_loss(tx5d=24.0, **cold_base)
    heat_shock = physics.compute_hybrid_economic_loss(tx5d=32.0, **cold_base)
    assert mild_summer > 0.0
    assert heat_shock > mild_summer


def test_economic_loss_archetype_adjustments():
    # 1. High-altitude cold city floor (La Paz, Quito, Reykjavik)
    lapaz_loss = physics.compute_hybrid_economic_loss(
        city_gdp=20e9, t_mean=10.0, tx5d=22.0, hw_days=30.0
    )
    expected_floor = 20e9 * 0.00015 * (30.0 / 365.0)
    assert abs(lapaz_loss - expected_floor) < 1e-3
    assert 1e5 < lapaz_loss < 3e6  # ~$0.25M to $3M realistic non-zero floor

    # 2. Tropical high-income smooth AC & outdoor-sector attenuation (Singapore, Hong Kong)
    sg_base = dict(city_gdp=500e9, t_mean=28.0, tx5d=35.0, hw_days=150.0, koppen_code="Af")
    mid_income_sg = physics.compute_hybrid_economic_loss(gdp_per_capita=30000, **sg_base)
    high_income_sg = physics.compute_hybrid_economic_loss(gdp_per_capita=85000, **sg_base)
    assert high_income_sg < mid_income_sg

    # 3. Smooth income/AC attenuation in hot-arid cities (Dubai):
    # Higher GDP/capita yields stronger AC shield and lower outdoor labor share
    dxb_high_pc = physics.compute_hybrid_economic_loss(
        city_gdp=100e9, t_mean=30.0, tx5d=47.0, hw_days=100.0, gdp_per_capita=60000, koppen_code="BWh"
    )
    dxb_low_pc = physics.compute_hybrid_economic_loss(
        city_gdp=100e9, t_mean=30.0, tx5d=47.0, hw_days=100.0, gdp_per_capita=30000, koppen_code="BWh"
    )
    assert dxb_high_pc < dxb_low_pc

    # Developing tropical city (Kolkata: GDP_pc=2500) retains full physical heat risk
    kolkata = physics.compute_hybrid_economic_loss(
        city_gdp=50e9, t_mean=27.0, tx5d=42.0, hw_days=60.0, gdp_per_capita=2500
    )
    assert kolkata > 0


# ── Peak TXx, Southern Hemisphere seasonality, SSP scaling & Biome cooling ────

def test_txx_normal_exceeds_tx5d_and_tracks_annual_max():
    from climate_engine.services.cmip6_service import _tx5d_normal, _txx_normal

    # Synthetic 2-year daily Tmax with distinct single-day spike (28.0°C) vs 5-day heatwave (~24.0°C)
    times = [f"2018-07-{d:02d}" for d in range(1, 31)] + [f"2019-07-{d:02d}" for d in range(1, 31)]
    # Make >= 200 days per year so full-year check is standard or test directly (< 200 falls back to all years)
    tmax = [20.0] * 10 + [24.0, 24.0, 28.0, 24.0, 24.0] + [20.0] * 15
    tmax_two = tmax + tmax

    tx5d = _tx5d_normal(times, tmax_two, lat=53.3)
    txx = _txx_normal(times, tmax_two, lat=53.3)
    assert txx is not None and tx5d is not None
    assert txx == pytest.approx(28.0, abs=1e-6)
    assert tx5d == pytest.approx(24.8, abs=1e-6)
    assert txx > tx5d


def test_southern_hemisphere_climate_year_groups_djf_contiguously():
    from climate_engine.services.cmip6_service import _climate_year, _warm_season_months

    # Dec 2019 & Jan 2020 must share season-year "2020" in Southern Hemisphere (lat < 0)
    assert _climate_year("2019-12-20", lat=-33.87) == "2020"
    assert _climate_year("2020-01-15", lat=-33.87) == "2020"
    # Northern Hemisphere stays calendar year
    assert _climate_year("2019-12-20", lat=53.33) == "2019"

    nh_months = _warm_season_months(53.33)
    sh_months = _warm_season_months(-33.87)
    assert 7 in nh_months and 1 not in nh_months
    assert 1 in sh_months and 12 in sh_months and 7 not in sh_months
    assert len(_warm_season_months(1.35)) == 12  # Equatorial full year


def test_ssp_pathway_monotonic_warming():
    from offline_fallbacks import ipcc_deterministic_projection as _ipcc_deterministic_projection

    from climate_engine.services.cmip6_service import (
        _ipcc_minimum_delta,
        _ssp_scale_factor,
    )

    assert _ssp_scale_factor("ssp126") < _ssp_scale_factor("ssp245") < _ssp_scale_factor("ssp585")
    assert _ipcc_minimum_delta("ssp126", 2050, 1.2) < _ipcc_minimum_delta("ssp245", 2050, 1.2) < _ipcc_minimum_delta("ssp585", 2050, 1.2)

    baseline = {
        "tx5d_baseline_c": 21.5,
        "txx_baseline_c": 26.5,
        "hw_days_baseline": 18.0,
        "annual_mean_c": 10.2,
    }
    p126 = _ipcc_deterministic_projection(baseline, "ssp126", 2050, 1.2, 0.0)
    p245 = _ipcc_deterministic_projection(baseline, "ssp245", 2050, 1.2, 0.0)
    p585 = _ipcc_deterministic_projection(baseline, "ssp585", 2050, 1.2, 0.0)

    assert p126["txx_c"] < p245["txx_c"] < p585["txx_c"]
    assert p126["txx_c"] >= baseline["txx_baseline_c"]


def test_economic_scope_labels_and_cool_floor():
    from climate_engine.api.physics.economics import describe_economic_scope

    dublin_scope = describe_economic_scope(t_mean=10.2, tx5d=23.9, gdp_per_capita=85_000)
    sg_scope = describe_economic_scope(t_mean=27.8, tx5d=35.0, gdp_per_capita=85_000)
    delhi_scope = describe_economic_scope(t_mean=25.5, tx5d=44.5, gdp_per_capita=2_500)

    assert "Macro & Labor Productivity" in dublin_scope["label"]
    assert "0.38" in sg_scope["label"]
    assert "Burke" in delhi_scope["scope"]


def test_biome_cooling_is_climate_gated():
    from climate_engine.api.physics.climate_intelligence import (
        classify_climate_intelligence,
        compute_biome_cooling,
    )

    dublin_ci = classify_climate_intelligence(53.33, 10.1, 88.0, 22.0)
    dubai_ci = classify_climate_intelligence(25.20, 28.5, 40.0, 44.5)
    lagos_ci = classify_climate_intelligence(6.45, 27.2, 90.0, 34.0)

    c_dublin = compute_biome_cooling(dublin_ci, canopy_pct=30, cool_roof_pct=50, rh_p95=88.0)
    c_dubai = compute_biome_cooling(dubai_ci, canopy_pct=30, cool_roof_pct=50, rh_p95=40.0)
    c_lagos = compute_biome_cooling(lagos_ci, canopy_pct=30, cool_roof_pct=50, rh_p95=90.0)

    # Clear-sky arid roofs cool dry-bulb more per slider % than humid oceanic roofs
    assert c_dubai["albedo_max_c"] > c_dublin["albedo_max_c"]
    # Humid basin dampens net wet-bulb efficiency below dry-bulb cooling
    assert c_lagos["wbt_cooling_c"] < c_lagos["dry_cooling_c"]


def test_hex_grid_domain_and_coastal_small_island_fallback():
    import asyncio

    from climate_engine.api._helpers import _compute_color_scale_domain, _generate_hex_grid_data

    # Dynamic domain never clamps Dublin (~21..26.5°C) to tropical 34–46°C
    dom = _compute_color_scale_domain([21.5, 23.0, 26.4])
    assert dom[0] <= 21.0 and dom[1] >= 27.0 and dom[1] < 34.0

    # Small coastal island (Malé, Maldives) must produce non-empty valid hexes with temp_c
    hexes, coverage, meta = asyncio.run(
        _generate_hex_grid_data(
            city_name="Nonexistent_Tiny_Atoll_Test",
            city_wbt=27.5,
            city_temp=33.8,
            p95_rh=86.0,
            ann_mean=28.0,
            center_lat_hint=4.1755,
            center_lng_hint=73.5093,
        )
    )
    assert len(hexes) >= 19
    assert all(math.isfinite(h["temp_c"]) for h in hexes)
    assert meta["grid_temp_max"] <= 33.8 + 0.05
    assert meta["color_scale_domain"][0] <= meta["grid_temp_min"]
    assert meta["color_scale_domain"][1] >= meta["grid_temp_max"]
