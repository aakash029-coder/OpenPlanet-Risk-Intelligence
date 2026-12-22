from climate_engine.api.physics.climate_intelligence import (
    classify_climate_intelligence,
    compute_biome_cooling,
)
from climate_engine.api.physics.economics import compute_hybrid_economic_loss
from climate_engine.api.physics.mortality import _gasparrini_mortality


def test_chennai_input_level_mitigation_distinct_physical_drops():
    """Verify Chennai 2050 SSP2-4.5 (+10% canopy, +11% albedo) applies mitigation to inputs."""
    ci = classify_climate_intelligence(13.08, 28.8, 85.0, 36.2)
    bc = compute_biome_cooling(
        ci,
        canopy_pct=10,
        cool_roof_pct=11,
        rh_p95=85.0,
        max_feasible_canopy_increase_pct=10.0,
        paintable_roof_fraction_cap=0.11,
        precise_koppen_code="Aw",
    )
    cool = bc["dry_cooling_c"]
    wbt_cool = bc["wbt_cooling_c"]
    assert cool > 0.0
    assert 0.0 < wbt_cool < cool

    # Unmitigated inputs (Chennai 2050 SSP2-4.5 representative values)
    pop = 11_470_000
    gdp = 78e9
    gdp_pc = gdp / pop
    t_mean = 30.1
    tx5d = 39.2
    p95 = 36.2
    hw = 28.0
    wbt = 29.8
    dr = 7.4
    vuln = 1.05

    d_base = _gasparrini_mortality(pop, dr, max(0.0, tx5d - p95), hw, vuln)
    d_mit = _gasparrini_mortality(pop, dr, max(0.0, tx5d - cool - p95), max(0.0, hw - cool * 3.5), vuln)
    e_base = compute_hybrid_economic_loss(gdp, t_mean, tx5d, hw, gdp_pc, wbt, "Aw", 68.0)
    e_mit = compute_hybrid_economic_loss(
        gdp,
        t_mean - cool,
        tx5d - cool,
        max(0.0, hw - cool * 3.5),
        gdp_pc,
        max(0.0, wbt - wbt_cool),
        "Aw",
        68.0,
    )

    assert 0 < d_mit < d_base
    assert 0 < e_mit < e_base
    death_pct = (d_mit / d_base) - 1.0
    econ_pct = (e_mit / e_base) - 1.0
    # Mortality and economic loss must respond with distinct, physically grounded percentages
    assert abs(death_pct - econ_pct) > 0.005
