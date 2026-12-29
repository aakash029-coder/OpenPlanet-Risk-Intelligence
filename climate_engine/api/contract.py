"""Canonical single-source-of-truth adaptation presets & display contract.

Shared verbatim by `climate_engine/api/compute.py` (JSON API -> Dashboard UI,
Excel, Open Data exports) and `climate_engine/reporting/pdf_service.py` (12-page
WeasyPrint PDF dossier) so presets, rounding, flood/water notes, economic scope
wording, remaining-risk notes, and TXx overlap flags never drift apart across
any of the 11,117 urban centres.

Heuristic Screening Proxy Note:
    Several downstream scaling constants applied through this contract are
    uncalibrated screening proxies rather than locally fitted parameters:
    - Economic macro/acute blend weight ``w = 0.35``
    - Water-stress canopy expansion caps (``15% / 10% / 5%``)
    - Linear heatwave-day shift (``3.5 d/°C`` dry-bulb cooling)
    - PPP-scaled adaptation Capex cost coefficients
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, Optional

from climate_engine.api.physics import (
    _gasparrini_mortality,
    compute_biome_cooling,
)
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.api.physics.koppen import koppen_to_macro


def resolve_caps(urban_profile: dict[str, Any] | None) -> tuple[int, int]:
    """Return integer `(max_canopy_pct, max_roof_pct)` matching frontend caps identically."""
    up = urban_profile or {}
    raw_c = up.get("max_feasible_canopy_increase_pct")
    max_c = min(50, max(0, half_up_round_int(float(raw_c)))) if isinstance(raw_c, (int, float)) else 50
    raw_r = up.get("paintable_roof_fraction_cap")
    if isinstance(raw_r, (int, float)):
        val = float(raw_r) * 100.0 if float(raw_r) <= 1.0 else float(raw_r)
        max_r = min(100, max(0, half_up_round_int(val)))
    else:
        max_r = 100
    return max_c, max_r


def half_up_round_int(x: float) -> int:
    """Match JavaScript `Math.round(x)` for positive preset percentages."""
    return int(math.floor(float(x) + 0.5))


def _evaluate_preset(
    *,
    canopy_pct: int,
    albedo_pct: int,
    base_proj: dict[str, Any],
    p95: float,
    pop: float,
    death_rate: float,
    vuln: float,
    gdp: float,
    koppen: str,
    rh_p95: float,
    built_pct: Optional[float],
    lat: float,
    up: dict[str, Any],
    iso3: Optional[str],
    ci_params: Optional[dict[str, Any]],
    baseline_mean_c: Optional[float],
    ci_obj: Any = None,
    utci_hot_days: Optional[float],
) -> dict[str, Any]:
    if ci_obj is None:
        ref_mean_c = (
            float(baseline_mean_c)
            if baseline_mean_c is not None
            else float(base_proj.get("mean_temp_c") or 20.0)
        )
        _ = (lat, ref_mean_c, rh_p95, p95)
        ci_obj = koppen_to_macro(koppen or "Cfb")
        if isinstance(ci_params, dict):
            overrides: dict[str, float] = {}
            if isinstance(ci_params.get("canopy_max_c"), (int, float)):
                overrides["canopy_cooling_max_c"] = float(ci_params["canopy_max_c"])
            if isinstance(ci_params.get("albedo_max_c"), (int, float)):
                overrides["albedo_cooling_max_c"] = float(ci_params["albedo_max_c"])
            if isinstance(ci_params.get("wbt_efficiency"), (int, float)):
                overrides["wbt_cooling_efficiency"] = float(ci_params["wbt_efficiency"])
            if overrides:
                ci_obj = replace(ci_obj, **overrides)

    bc = compute_biome_cooling(
        ci_obj,
        float(canopy_pct),
        float(albedo_pct),
        rh_p95=rh_p95,
        max_feasible_canopy_increase_pct=up.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=up.get("paintable_roof_fraction_cap"),
        water_stress_score=up.get("water_stress_score"),
        precise_koppen_code=koppen,
        lat=lat,
    )
    dry_cool = float(bc.get("dry_cooling_c", 0.0))
    wbt_cool = float(bc.get("wbt_cooling_c", 0.0))

    base_txx = float(base_proj.get("peak_txx_c") or base_proj.get("peak_tx5d_c") or 0.0)
    base_tx5d = float(base_proj.get("peak_tx5d_c") or base_txx)
    base_tmean = float(base_proj.get("mean_temp_c") or 0.0)
    base_hw = float(base_proj.get("heatwave_days_exact") or base_proj.get("heatwave_days") or 0.0)
    base_wbt = float(base_proj.get("wbt_max_c") or 0.0)
    base_deaths = int(base_proj.get("attributable_deaths") or 0)
    base_loss = float(base_proj.get("economic_decay_usd") or 0.0)

    mit_txx = max(0.0, base_txx - dry_cool)
    mit_tx5d = max(0.0, base_tx5d - dry_cool)
    mit_tmean = base_tmean - dry_cool
    # Match compute.py:345 verbatim (`round(max(0.0, mono_hw_raw - total_cooling * 3.5), 1)`)
    mit_hw = round(max(0.0, base_hw - dry_cool * 3.5), 1)
    mit_wbt = min(35.0, min(mit_txx, max(0.0, base_wbt - wbt_cool)))

    if dry_cool <= 0.0:
        mit_deaths = base_deaths
        mit_loss = base_loss
    else:
        mort_base = float(_gasparrini_mortality(pop, death_rate, max(0.0, base_tx5d - p95), base_hw, vuln))
        mort_mit = float(_gasparrini_mortality(pop, death_rate, max(0.0, mit_tx5d - p95), mit_hw, vuln))
        mort_ratio = max(0.0, min(1.0, mort_mit / mort_base)) if mort_base > 0 else 1.0
        mit_deaths = round(base_deaths * mort_ratio)
        econ_base = float(
            compute_hybrid_economic_breakdown(
                gdp, base_tmean, base_tx5d, base_hw, gdp / max(1.0, pop), base_wbt,
                koppen, built_pct, iso3=iso3, utci_hot_days=utci_hot_days,
                baseline_mean_c=baseline_mean_c,
            )["total_loss_usd"]
        )
        econ_mit = float(
            compute_hybrid_economic_breakdown(
                gdp, mit_tmean, mit_tx5d, mit_hw, gdp / max(1.0, pop), mit_wbt,
                koppen, built_pct, iso3=iso3, utci_hot_days=utci_hot_days,
                baseline_mean_c=baseline_mean_c,
            )["total_loss_usd"]
        )
        econ_ratio = max(0.0, min(1.0, econ_mit / econ_base)) if econ_base > 0 else 1.0
        mit_loss = base_loss * econ_ratio

    deaths_avoided = max(0, base_deaths - mit_deaths)
    deaths_avoided_pct = round((deaths_avoided / base_deaths) * 100.0, 1) if base_deaths > 0 else 0.0
    loss_avoided = max(0.0, base_loss - mit_loss)
    loss_avoided_pct = round((loss_avoided / base_loss) * 100.0, 1) if base_loss > 0 else 0.0

    return {
        "canopy_pct": int(canopy_pct),
        "albedo_pct": int(albedo_pct),
        "cooling_c": round(dry_cool, 3),
        "wbt_cooling_c": round(wbt_cool, 3),
        "peak_txx_c": round(mit_txx, 4),
        "peak_tx5d_c": round(mit_tx5d, 4),
        "wbt_max_c": round(mit_wbt, 2),
        "hw_days": round(mit_hw, 4),
        "deaths": int(mit_deaths),
        "deaths_avoided": int(deaths_avoided),
        "deaths_avoided_pct": float(deaths_avoided_pct),
        "economic_loss_usd": round(mit_loss, 2),
        "loss_avoided_usd": round(loss_avoided, 2),
        "loss_avoided_pct": float(loss_avoided_pct),
    }


def compute_adaptation_presets(
    *,
    base_proj: dict[str, Any],
    p95: float,
    pop: float,
    death_rate: float,
    vuln: float,
    gdp: float,
    koppen: str,
    rh_p95: float,
    built_pct: Optional[float],
    lat: float,
    urban_profile: Optional[dict[str, Any]],
    iso3: Optional[str],
    ci_params: Optional[dict[str, Any]] = None,
    ci_obj: Any = None,
    baseline_mean_c: Optional[float] = None,
) -> dict[str, dict[str, Any]]:
    """Compute canonical, strictly monotonic baseline / partial / max_feasible presets."""
    up = urban_profile or {}
    max_c, max_r = resolve_caps(up)
    part_c = max(1, half_up_round_int(max_c * 0.5)) if max_c > 0 else 0
    part_r = max(1, half_up_round_int(max_r * 0.5)) if max_r > 0 else 0
    utci_days = up.get("utci_hot_days_2020")
    utci_val = float(utci_days) if isinstance(utci_days, (int, float)) else None

    common = dict(
        base_proj=base_proj, p95=p95, pop=pop, death_rate=death_rate, vuln=vuln,
        gdp=gdp, koppen=koppen, rh_p95=rh_p95, built_pct=built_pct, lat=lat,
        up=up, iso3=iso3, ci_params=ci_params, ci_obj=ci_obj, baseline_mean_c=baseline_mean_c,
        utci_hot_days=utci_val,
    )
    baseline = _evaluate_preset(canopy_pct=0, albedo_pct=0, **common)
    partial = _evaluate_preset(canopy_pct=part_c, albedo_pct=part_r, **common)
    max_feasible = _evaluate_preset(canopy_pct=max_c, albedo_pct=max_r, **common)

    # Strict monotonicity across baseline -> partial -> max_feasible
    base_d = baseline["deaths"]
    base_l = baseline["economic_loss_usd"]
    prev = baseline
    for cur in (partial, max_feasible):
        if cur["peak_txx_c"] > prev["peak_txx_c"]:
            cur["peak_txx_c"] = prev["peak_txx_c"]
        if cur["wbt_max_c"] > prev["wbt_max_c"]:
            cur["wbt_max_c"] = prev["wbt_max_c"]
        if cur["hw_days"] > prev["hw_days"]:
            cur["hw_days"] = prev["hw_days"]
        if cur["deaths"] > prev["deaths"]:
            cur["deaths"] = prev["deaths"]
            cur["deaths_avoided"] = max(0, base_d - cur["deaths"])
            cur["deaths_avoided_pct"] = round((cur["deaths_avoided"] / base_d) * 100.0, 1) if base_d > 0 else 0.0
        if cur["economic_loss_usd"] > prev["economic_loss_usd"]:
            cur["economic_loss_usd"] = prev["economic_loss_usd"]
            cur["loss_avoided_usd"] = max(0.0, base_l - cur["economic_loss_usd"])
            cur["loss_avoided_pct"] = round((cur["loss_avoided_usd"] / base_l) * 100.0, 1) if base_l > 0 else 0.0
        prev = cur

    return {
        "baseline": baseline,
        "partial": partial,
        "max_feasible": max_feasible,
    }


def detect_cube_txx_overlap(lat: float, lng: float, elevation_m: Optional[float] = None) -> bool:
    """Return True iff any horizon (2030, 2040, 2050) has native cube SSP5-8.5 TXx < SSP2-4.5 TXx."""
    try:
        from climate_engine.services.climate_cube_store import (
            get_climate_cube_store,
            is_cube_enabled,
            max_cube_snap_km,
        )

        if not is_cube_enabled():
            return False
        st = get_climate_cube_store()
        if not st.available:
            return False
        hit = st.lookup_index_by_coords(lat, lng, max_km=max_cube_snap_km())
        if hit is None:
            return False
        idx, _ = hit
        base = st.get_scalar(idx, "era5_base11_20_txx_c")
        if base is None:
            return False
        for yr in (2030, 2040, 2050):
            b2 = st.get_delta_band(idx, "ssp245", yr, "tasmax_txx")
            b5 = st.get_delta_band(idx, "ssp585", yr, "tasmax_txx")
            if b2 is None or b5 is None:
                continue
            if float(base) + float(b5["p50"]) < float(base) + float(b2["p50"]) - 1e-6:
                return True
        return False
    except Exception:
        return False


def build_display_contract(
    *,
    econ_bd: dict[str, Any],
    wbt_max_c: float,
    urban_profile: Optional[dict[str, Any]],
    ppp_ratio: float,
    ppp_year: Optional[int],
    has_txx_overlap: bool,
) -> dict[str, Any]:
    """Build canonical human-facing strings consumed identically by UI, PDF, and exports."""
    up = urban_profile or {}
    l_macro = float(econ_bd.get("l_macro_usd") or 0.0)
    l_labor = float(econ_bd.get("l_labor_usd") or 0.0)
    total_loss = float(econ_bd.get("total_loss_usd") or 0.0)
    infra_only_proxy = l_macro <= 0.0 and l_labor < 0.05 * max(1.0, total_loss)

    if infra_only_proxy:
        econ_short = "Reduced-form acute heat/infra-stress proxy (labor & macro ≈ $0)"
        econ_long = (
            "Reduced-form acute heat/infrastructure-stress proxy only (chronic Burke macro drag "
            "and shaded-WBGT labor loss are ≈ $0 at this temperature regime); insured physical asset "
            "damage, supply-chain cascades, mortality valuation (VSL), and public healthcare outlays are excluded."
        )
    else:
        econ_short = "Direct labor & macro loss (incl. reduced-form infra stress; excl. insured assets/health)"
        econ_long = (
            "Combines reduced-form Burke macroeconomic drag with acute shaded-WBGT labor and "
            "heat/grid/infrastructure-stress shock proxies; insured physical asset damage, "
            "supply-chain cascades, mortality valuation (VSL), and public healthcare outlays are excluded."
        )

    remaining_note = (
        "passive ventilation, shade, and heat-action alerts"
        if float(wbt_max_c) < 22.0
        else "global decarbonization, indoor cooling, and heat-action alerts"
    )

    return {
        "economic_scope_short": econ_short,
        "economic_scope_long": econ_long,
        "infra_only_proxy": bool(infra_only_proxy),
        "adaptation_strategy_title": str(
            up.get("mitigation_primary_action") or "Urban tree canopy expansion and high-albedo reflective roofs"
        ),
        "adaptation_strategy_note": up.get("mitigation_reason") or None,
        "ceiling_remaining_risk_note": remaining_note,
        "has_txx_overlap": bool(has_txx_overlap),
        "ppp_price_level_ratio": round(float(ppp_ratio), 4),
        "ppp_year": int(ppp_year) if ppp_year is not None else None,
    }
