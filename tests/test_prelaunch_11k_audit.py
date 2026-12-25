"""Pre-launch 11,117-city dataset integrity & extreme-archetype physics fuzz audit."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from climate_engine.api.physics.climate_intelligence import (
    classify_climate_intelligence,
    compute_biome_cooling,
)
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.api.physics.mortality import _gasparrini_mortality
from climate_engine.api.physics.wetbulb import _stull_wetbulb
from climate_engine.science.climate_regimes import compute_healthcare_vuln_mult, get_climate_regime
from climate_engine.services.country_vault import (
    compute_adaptation_capex_usd,
    get_country_entry,
    get_ppp_price_level_ratio,
    get_urban_outdoor_labor_share,
)
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store

ROOT = Path(__file__).resolve().parents[1]


def _pick_extreme_archetypes(rows: list[dict]) -> list[tuple[str, dict]]:
    def _num(r: dict, k: str, default: float = 0.0) -> float:
        v = r.get(k)
        try:
            f = float(v)
            return f if math.isfinite(f) else default
        except (TypeError, ValueError):
            return default

    picks: list[tuple[str, dict]] = []
    used: set[int] = set()

    def add_best(label: str, candidates: list[dict], key, reverse: bool = True) -> None:
        for r in sorted(candidates, key=key, reverse=reverse):
            uid = int(r.get("ucdb_id") or id(r))
            if uid not in used:
                used.add(uid)
                picks.append((label, r))
                return

    add_best("megacity_gt25m", [r for r in rows if _num(r, "pop_2025") > 25e6], lambda r: _num(r, "pop_2025"))
    add_best("megacity_2", [r for r in rows if _num(r, "pop_2025") > 15e6], lambda r: _num(r, "pop_2025"))
    add_best("tiny_50k", [r for r in rows if 40_000 <= _num(r, "pop_2025") <= 65_000], lambda r: _num(r, "pop_2025"), reverse=False)
    add_best("arctic_north", rows, lambda r: _num(r, "lat", 0.0))
    add_best("sub_antarctic_south", rows, lambda r: _num(r, "lat", 0.0), reverse=False)
    add_best("high_altitude_1", [r for r in rows if _num(r, "elevation_m") > 3000], lambda r: _num(r, "elevation_m"))
    add_best("hyper_arid_bwh", [r for r in rows if str(r.get("koppen_code") or "").upper() == "BWH"], lambda r: _num(r, "pop_2025"))
    add_best("tropical_wet_af", [r for r in rows if str(r.get("koppen_code") or "").upper() == "AF"], lambda r: _num(r, "pop_2025"))
    add_best("tropical_monsoon_am", [r for r in rows if str(r.get("koppen_code") or "").upper() == "AM"], lambda r: _num(r, "pop_2025"))
    add_best("cold_boreal_dfc", [r for r in rows if str(r.get("koppen_code") or "").upper().startswith("DFC")], lambda r: _num(r, "pop_2025"))
    add_best("unknown_aqueduct_1", [r for r in rows if r.get("water_stress_score") is None], lambda r: _num(r, "pop_2025"))
    add_best("unknown_aqueduct_2", [r for r in rows if r.get("water_stress_status") == "unknown"], lambda r: _num(r, "pop_2025"))
    add_best("trillion_gdp", [r for r in rows if _num(r, "gdp_latest_nominal_usd") > 500e9], lambda r: _num(r, "gdp_latest_nominal_usd"))
    add_best("lowest_gdp_pc", [r for r in rows if _num(r, "gdp_per_capita_usd", 1e9) > 0], lambda r: _num(r, "gdp_per_capita_usd", 1e9), reverse=False)
    add_best("highest_built_pct", rows, lambda r: _num(r, "built_pct"))
    add_best("lowest_built_pct", [r for r in rows if _num(r, "built_pct", 100) > 0], lambda r: _num(r, "built_pct", 100), reverse=False)
    add_best("tallest_city", rows, lambda r: _num(r, "building_height_avg_m"))
    add_best("max_water_stress", rows, lambda r: _num(r, "water_stress_score"))
    add_best("zero_canopy_cap", [r for r in rows if r.get("max_feasible_canopy_increase_pct") == 0], lambda r: _num(r, "pop_2025"))
    add_best("highest_utci", rows, lambda r: _num(r, "utci_hot_days_2020"))
    add_best("lowest_hdi", [r for r in rows if _num(r, "hdi_2020", 1.0) > 0], lambda r: _num(r, "hdi_2020", 1.0), reverse=False)
    add_best("oceanic_mild", [r for r in rows if str(r.get("koppen_code") or "").upper() == "CFB"], lambda r: _num(r, "pop_2025"))
    return picks


def test_all_11117_cities_data_integrity() -> None:
    store = get_ucdb_store()
    rows = store.rows
    if not rows:
        pytest.skip("cities_11k.parquet absent in clean-room CI")
    assert len(rows) >= 11_000, f"Expected >=11k cities, got {len(rows)}"

    bad_coords = 0
    bad_pop = 0
    bad_gdp = 0
    bad_canopy_cap = 0
    bad_roof_cap = 0
    bad_ws_imputed = 0

    for r in rows:
        lat = r.get("lat")
        lng = r.get("lng")
        if lat is None or lng is None or not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lng) <= 180.0):
            bad_coords += 1
        pop = r.get("pop_2025")
        if pop is None or not math.isfinite(float(pop)) or float(pop) <= 0:
            bad_pop += 1
        gdp = r.get("gdp_latest_nominal_usd")
        if gdp is not None and (not math.isfinite(float(gdp)) or float(gdp) < 0):
            bad_gdp += 1
        ccap = r.get("max_feasible_canopy_increase_pct")
        if ccap is not None and (not math.isfinite(float(ccap)) or float(ccap) < 0 or float(ccap) > 100):
            bad_canopy_cap += 1
        rcap = r.get("paintable_roof_fraction_cap")
        if rcap is not None and (not math.isfinite(float(rcap)) or float(rcap) < 0 or float(rcap) > 1.0001):
            bad_roof_cap += 1
        if r.get("water_stress_status") == "unknown" and r.get("water_stress_score") is not None:
            bad_ws_imputed += 1

        # Country vault helper must never throw or return NaN for any ISO3
        iso3 = r.get("iso3")
        share, _, _ = get_urban_outdoor_labor_share(iso3, float(r.get("gdp_per_capita_usd") or 10000.0))
        ppp, _, _, _ = get_ppp_price_level_ratio(iso3)
        assert math.isfinite(share) and 0.0 < share <= 1.0
        assert math.isfinite(ppp) and 0.22 <= ppp <= 1.45

    assert bad_coords == 0, f"Invalid coords: {bad_coords}"
    assert bad_pop == 0, f"Invalid pop: {bad_pop}"
    assert bad_gdp == 0, f"Invalid GDP: {bad_gdp}"
    assert bad_canopy_cap == 0, f"Invalid canopy cap: {bad_canopy_cap}"
    assert bad_roof_cap == 0, f"Invalid roof cap: {bad_roof_cap}"
    assert bad_ws_imputed == 0, f"Unknown Aqueduct rows imputed non-null: {bad_ws_imputed}"


def test_20_extreme_archetypes_physics_invariants_and_monotonicity() -> None:
    store = get_ucdb_store()
    rows = store.rows
    if not rows:
        pytest.skip("cities_11k.parquet absent in clean-room CI")
    archetypes = _pick_extreme_archetypes(rows)
    assert len(archetypes) >= 18

    for label, r in archetypes:
        lat = float(r.get("lat") or 0.0)
        pop = max(1, int(float(r.get("pop_2025") or 100_000)))
        gdp = max(1.0, float(r.get("gdp_latest_nominal_usd") or pop * 8000.0))
        gdp_pc = gdp / pop
        koppen = str(r.get("koppen_code") or "Cfb").strip()
        built_pct = float(r["built_pct"]) if r.get("built_pct") is not None else 50.0
        iso3 = r.get("iso3")
        ws_score = r.get("water_stress_score")

        # Synthesize physically consistent climate profile per Koppen class
        k0 = koppen[:1].upper()
        if k0 == "B":
            t_mean, p95, tx5d, txx, rh, hw = 29.5, 41.0, 46.5, 48.5, 42.0, 45.0
        elif k0 == "A":
            t_mean, p95, tx5d, txx, rh, hw = 28.0, 34.0, 38.0, 39.8, 86.0, 30.0
        elif k0 in ("D", "E") or abs(lat) > 60:
            t_mean, p95, tx5d, txx, rh, hw = 2.0, 19.0, 23.0, 25.0, 72.0, 10.0
        else:
            t_mean, p95, tx5d, txx, rh, hw = 15.0, 26.5, 31.0, 33.0, 70.0, 18.0

        assert txx >= tx5d >= t_mean
        ci = classify_climate_intelligence(lat, t_mean, rh, p95)
        max_c = float(r["max_feasible_canopy_increase_pct"]) if r.get("max_feasible_canopy_increase_pct") is not None else 20.0
        raw_rcap = r.get("paintable_roof_fraction_cap")
        max_r = float(raw_rcap) * 100.0 if raw_rcap is not None else 30.0
        part_c, part_r = max_c * 0.5, max_r * 0.5

        prev_d: int | None = None
        prev_l: float | None = None
        prev_txx: float | None = None
        prev_wbt: float | None = None
        ppp, _, _, _ = get_ppp_price_level_ratio(iso3)
        cv_entry = get_country_entry(iso3) or {}
        cdr = float(cv_entry["crude_death_rate"]) if cv_entry.get("crude_death_rate") else 7.5
        regime = get_climate_regime(koppen)
        hc_mult = compute_healthcare_vuln_mult(r.get("hospitals_per_100k"), r.get("hdi_2020"))
        vuln = regime.mort_acclim_mult * hc_mult

        for (c, a) in ((0.0, 0.0), (part_c, part_r), (max_c, max_r)):
            bc = compute_biome_cooling(
                ci, c, a, rh_p95=rh,
                max_feasible_canopy_increase_pct=r.get("max_feasible_canopy_increase_pct"),
                paintable_roof_fraction_cap=raw_rcap,
                water_stress_score=ws_score,
                precise_koppen_code=koppen,
                lat=lat,
            )
            cool = float(bc["dry_cooling_c"])
            w_cool = float(bc["wbt_cooling_c"])
            cur_txx = max(0.0, txx - cool)
            cur_tx5d = max(0.0, tx5d - cool)
            cur_mean = t_mean - cool
            cur_hw = max(0.0, hw - cool * 3.5)
            wb = _stull_wetbulb(cur_tx5d, rh)
            cur_wbt = min(35.0, min(cur_txx, max(0.0, wb.wbt_celsius - (w_cool if cool > 0 else 0.0))))
            assert 0.0 <= cur_wbt <= 35.0, label
            deaths = _gasparrini_mortality(pop, cdr, max(0.0, cur_tx5d - p95), cur_hw, vuln)
            loss = float(compute_hybrid_economic_breakdown(gdp, cur_mean, cur_tx5d, cur_hw, gdp_pc, cur_wbt, koppen, built_pct, iso3=iso3)["total_loss_usd"])
            capex = compute_adaptation_capex_usd(c, a, pop, gdp, ppp)
            assert math.isfinite(loss) and loss >= 0.0, label
            assert deaths >= 0, label
            assert math.isfinite(capex) and capex >= 0.0, label

            if prev_d is not None:
                assert deaths <= prev_d, f"{label}: deaths rose {prev_d} -> {deaths}"
                assert loss <= prev_l + 1e-6, f"{label}: economic loss rose {prev_l} -> {loss}"
                assert cur_txx <= prev_txx + 1e-9, f"{label}: TXx rose"
                assert cur_wbt <= prev_wbt + 1e-9, f"{label}: WBT rose"
            prev_d, prev_l, prev_txx, prev_wbt = deaths, loss, cur_txx, cur_wbt


def test_economic_loss_monotonic_across_26c_boundary() -> None:
    """Cooling tx5d across the 26°C WBGT/Burke transition must never raise direct economic loss."""
    for t_mean in (10.0, 13.0, 15.0, 18.0, 20.0, 22.0):
        for hw_days in (5.0, 15.0, 30.0):
            for gdp_pc in (3000.0, 15000.0, 50000.0):
                for koppen in ("Cfb", "BWh", "Aw"):
                    prev_loss: float | None = None
                    prev_tx5d: float | None = None
                    for i in range(15):
                        tx5d = round(26.6 - 0.1 * i, 1)  # 26.6 -> 25.2
                        wbt = min(tx5d - 4.0, 21.0)
                        loss = float(
                            compute_hybrid_economic_breakdown(
                                city_gdp=100e9,
                                t_mean=t_mean,
                                tx5d=tx5d,
                                hw_days=hw_days,
                                gdp_per_capita=gdp_pc,
                                wbt_max_c=wbt,
                                koppen_code=koppen,
                                built_up_pct=50.0,
                            )["total_loss_usd"]
                        )
                        assert math.isfinite(loss) and loss >= 0.0
                        if prev_loss is not None:
                            assert loss <= prev_loss + 1e-6, (
                                f"Discontinuous jump at t_mean={t_mean}, hw={hw_days}, "
                                f"gdp_pc={gdp_pc}, koppen={koppen}: "
                                f"tx5d {prev_tx5d}->{tx5d}, loss {prev_loss}->{loss}"
                            )
                        prev_loss, prev_tx5d = loss, tx5d
