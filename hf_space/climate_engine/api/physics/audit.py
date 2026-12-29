"""
climate_engine/api/physics/audit.py — Audit trail builder for all scientific formulas.
"""
from __future__ import annotations

import math
from typing import Optional

from .climate_zone import ZoneClassification, detect_climate_archetype
from .economics import (
    _format_usd_compact,
    compute_hybrid_economic_breakdown,
    describe_economic_scope,
)
from .mortality import _AF_MAX, _HEAT_BETA, _gasparrini_mortality, _saturating_temp_excess
from .wetbulb import WBT_LETHAL_DANGER_THRESHOLD_C, _stull_wetbulb


def _build_audit_trail(
    pop: int,
    death_rate: float,
    hw_days: float,
    temp_excess: float,
    vuln: float,
    gdp: float,
    mean_temp: float,
    tx5d: float,
    rh: float,
    zone: Optional[ZoneClassification] = None,
    true_wbt: Optional[float] = None,
    txx: Optional[float] = None,
    deaths: Optional[int] = None,
    econ_loss: Optional[float] = None,
    wbt_baseline_p95_c: Optional[float] = None,
    wbt_warming_delta_c: Optional[float] = None,
    vuln_components: Optional[dict] = None,
    confidence_obj: Optional[dict] = None,
    koppen_code: Optional[str] = None,
    built_up_pct: Optional[float] = None,
    regime_acclim_mult: Optional[float] = None,
    hdi_capacity_mult: Optional[float] = None,
    pct_over65_source: Optional[str] = None,
    iso3: Optional[str] = None,
    ppp_price_level_ratio: Optional[float] = None,
    ppp_year: Optional[int] = None,
    ppp_source_label: Optional[str] = None,
    wbt_source: Optional[str] = None,
    utci_hot_days: Optional[float] = None,
    baseline_mean_c: Optional[float] = None,
) -> dict:
    """Build a transparent, human-readable audit trail for all scientific formulas."""
    if zone is None:
        zone = detect_climate_archetype(mean_temp, rh, tx5d, true_wbt=true_wbt)

    beta = _HEAT_BETA
    dt_eff = _saturating_temp_excess(temp_excess)
    rr = math.exp(beta * dt_eff)
    af_raw = min((rr - 1.0) / rr if rr > 1.0 else 0.0, _AF_MAX)
    af = round(af_raw, 4)
    deaths_result = (
        int(deaths)
        if deaths is not None
        else _gasparrini_mortality(pop, death_rate, temp_excess, hw_days, vuln)
    )

    wbt_result = _stull_wetbulb(tx5d, rh, zone.zone)
    wbt_display = round(true_wbt if true_wbt is not None else wbt_result.wbt_celsius, 2)

    gdp_pc = gdp / max(1.0, pop)
    econ_bd = compute_hybrid_economic_breakdown(
        gdp,
        mean_temp,
        tx5d,
        hw_days,
        gdp_per_capita=gdp_pc,
        wbt_max_c=true_wbt if true_wbt is not None else wbt_display,
        koppen_code=koppen_code,
        built_up_pct=built_up_pct,
        iso3=iso3,
        utci_hot_days=utci_hot_days,
        baseline_mean_c=baseline_mean_c,
    )
    resolved_econ_loss = (
        float(econ_loss) if econ_loss is not None else float(econ_bd["total_loss_usd"])
    )
    econ_scope = describe_economic_scope(mean_temp, tx5d, gdp_per_capita=gdp_pc)
    econ_branch = str(econ_bd["branch"])

    base_loss = float(econ_bd["baseline_loss_usd"])
    shock_loss = float(econ_bd["shock_loss_usd"])
    raw_l_macro = float(econ_bd["l_macro_usd"])
    raw_l_acute = float(econ_bd["l_acute_raw_usd"])
    blend_weight = float(econ_bd["blend_weight"])
    base_pct = float(econ_bd["baseline_pct_gdp"])
    shock_pct = float(econ_bd["shock_pct_gdp"])
    total_pct = float(econ_bd["total_pct_gdp"])
    adapt_thresh = float(econ_bd["adaptation_threshold_c"])

    raw_sum = base_loss + shock_loss
    cal_factor = resolved_econ_loss / raw_sum if raw_sum > 0 else 1.0
    has_cal_diff = abs(raw_sum - resolved_econ_loss) > max(1.0, resolved_econ_loss * 1e-4)

    if econ_branch == "cool_anomaly_floor":
        econ_formula = "Loss = max(Burke_inc(T_mean, T_base), GDP × 0.00015 × (HW_days / 365))"
        econ_notes = [
            f"Cool/high-altitude P95 disruption floor active (Tx5d {tx5d:.1f}°C < 26.0°C outdoor ILO threshold)",
            "Burke, Hsiang & Miguel (2015) incremental warming drag is $0 where T_mean <= 13.04°C or T_mean <= T_base; P95 anomaly disruption reflects infrastructure & acute cold-city heatwave shock",
        ]
        econ_computation = (
            f"{_format_usd_compact(resolved_econ_loss)} = P95 cool-climate anomaly disruption "
            f"({total_pct:.4f}% GDP over {hw_days:.1f} HW days; Tx5d {tx5d:.1f}°C < 26°C)"
        )
    elif econ_branch == "temperate_acute_shock":
        econ_formula = "Loss = max(L_macro, L_acute) + 0.35 × min(L_macro, L_acute)"
        econ_notes = [
            f"Acute infrastructure exceedance active: Tx5d ({tx5d:.1f}°C) > T_adapt ({adapt_thresh:.1f}°C = min(34, max(26, T_mean + 8°C)))",
            f"Anti-double-counting blend (calibrated assumption, w={blend_weight:.2f}): max(L_macro={_format_usd_compact(raw_l_macro)}, L_acute={_format_usd_compact(raw_l_acute)}) + {blend_weight:.2f} × min(...)",
        ]
        cal_suffix = f" × {cal_factor:.3f} (calibration)" if has_cal_diff else ""
        econ_computation = (
            f"{_format_usd_compact(resolved_econ_loss)} = max("
            f"{_format_usd_compact(raw_l_macro)}, {_format_usd_compact(raw_l_acute)}) + "
            f"{blend_weight:.2f} × min(...){cal_suffix}"
        )
    else:
        econ_formula = "Loss = max(L_macro, L_acute) + 0.35 × min(L_macro, L_acute)"
        econ_notes = [
            f"Reduced-form Burke, Hsiang & Miguel (2015) incremental warming drag (T*=13.04°C, |β₂|=0.000487) applied on {max(0.0, 365.0 - min(365.0, hw_days)):.1f} non-heatwave days (T_mean={mean_temp:.1f}°C)",
            f"Dunne (2013) shaded WBGT ({econ_bd['wbgt_shade_c']:.2f}°C) + Kjellstrom (2018) / Parsons (2022) erf labor loss over {hw_days:.1f} HW days/yr",
            f"Anti-double-counting blend (calibrated assumption, w={blend_weight:.2f}): raw L_macro={_format_usd_compact(raw_l_macro)}, raw L_acute={_format_usd_compact(raw_l_acute)}, residual above L_macro={_format_usd_compact(shock_loss)}",
        ]
        cal_suffix = f" × {cal_factor:.3f} (calibration)" if has_cal_diff else ""
        econ_computation = (
            f"{_format_usd_compact(resolved_econ_loss)} = max("
            f"{_format_usd_compact(raw_l_macro)}, {_format_usd_compact(raw_l_acute)}) + "
            f"{blend_weight:.2f} × min(...){cal_suffix}"
        )

    if true_wbt is not None and wbt_baseline_p95_c is not None:
        wb_base = round(wbt_baseline_p95_c, 2)
        wb_delta = round(wbt_display - wb_base, 2)
        wb_sign = "+" if wb_delta >= 0 else "−"
        if wbt_source and str(wbt_source).startswith("openplanet_cube_"):
            wb_formula = "WBT = ERA5_WBT_p95 + CMIP6_v2_ΔWBT"
            wb_computation = (
                f"{wbt_display:.2f}°C = {wb_base:.2f}°C (ERA5 P95 WBT) "
                f"{wb_sign} {abs(wb_delta):.2f}°C (NEX-GDDP-CMIP6 v2 delta)"
            )
            wb_audit_source = (
                f"{wbt_source} (precomputed ERA5 daily-max WBT P95 + NEX-GDDP-CMIP6 v2.0 Δwbt_tx_p95)"
            )
        else:
            wb_formula = "WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT"
            wb_computation = (
                f"{wbt_display:.2f}°C = {wb_base:.2f}°C (ERA5 P95 co-occurring WBT) "
                f"{wb_sign} {abs(wb_delta):.2f}°C (CMIP6 delta)"
            )
            wb_audit_source = (
                "ERA5 observed daily-max wet-bulb (P95) + CMIP6 warming delta; "
                "Stull (2011) empirical equation on co-occurring T/RH"
            )
        wb_vars = {
            "wbt_baseline_p95_c": wb_base,
            "wbt_warming_delta_c": wb_delta,
            "tx5d_c": round(tx5d, 2),
            "rh_p95_context_pct": round(rh, 1),
            "survivability_cap": "35.0°C (Sherwood & Huber 2010)",
        }
    else:
        wb_formula = "WBT = Stull (2011) empirical equation (fallback)"
        wb_computation = f"{wbt_display:.2f}°C = Stull({tx5d:.2f}°C, {rh:.1f}%)"
        wb_audit_source = (
            "ERA5 observed daily-max wet-bulb (P95) + CMIP6 warming delta; "
            "Stull (2011) empirical equation on co-occurring T/RH"
        )
        wb_vars = {
            "wbt_baseline_p95_c": None,
            "wbt_warming_delta_c": None,
            "tx5d_c": round(tx5d, 2),
            "rh_p95_context_pct": round(rh, 1),
            "survivability_cap": "35.0°C (Sherwood & Huber 2010)",
        }

    return {
        "climate_zone": {
            "detected_zone": zone.zone.value,
            "confidence": zone.confidence,
            "diagnostic_flags": list(zone.diagnostic_flags),
            "lethal_risk_days": zone.lethal_risk_days,
            "source": "Köppen-Geiger inspired self-diagnosis from ERA5 signatures",
        },
        "mortality": {
            "formula": "Deaths = Pop × (DR/1000) × (HW/365) × AF × V",
            "variables": {
                "Pop": pop,
                "DR": round(death_rate, 2),
                "HW": round(hw_days, 1),
                "AF": af,
                "V": round(vuln, 3),
                # Screening proxy caveat: physicians/1k (health_factor) and HDI life expectancy
                # inside hdi_capacity_mult both reflect national healthcare capacity and are
                # partially collinear; treated as an uncalibrated composite ranking weight.
                "V_formula": "V = (AC × Age × Health)^(1/3) × Regime_Acclim × HDI_Capacity_Mod",
                "regime_acclim_mult": round(regime_acclim_mult, 3) if regime_acclim_mult is not None else None,
                "hdi_capacity_mult": round(hdi_capacity_mult, 3) if hdi_capacity_mult is not None else None,
                "V_components": vuln_components or {
                    "gdp_ac_factor": None,
                    "demographic_elderly_factor": None,
                    "healthcare_capacity_factor": None,
                },
                "pct_over65_source": pct_over65_source or "unknown",
                "beta": beta,
                "RR": round(rr, 4),
                "temp_excess_c": round(temp_excess, 2),
                "temp_excess_effective_c": round(dt_eff, 2),
                "AF_cap": _AF_MAX,
            },
            "computation": (
                f"{deaths_result:,} = {pop:,} × ({death_rate:.2f}/1000) × "
                f"({hw_days:.1f}/365) × {af:.4f} × {vuln:.3f}"
            ),
            "result": deaths_result,
            "source": (
                "Reduced-form acute heatwave approximation (>P95 days, LOOCV-calibrated "
                "unsaturated ΔT and AF cap 0.65 across 20 all-cause events) parameterized from Gasparrini et al. (2017)"
            ),
        },
        "economics": {
            "formula": econ_formula,
            "scope_label": econ_scope["label"],
            "scope": econ_scope["scope"],
            "zone_adjustment": zone.zone.value,
            "variables": {
                "GDP": round(gdp),
                "T_mean": round(mean_temp, 2),
                "Tx5d": round(tx5d, 2),
                "TXx": round(txx if txx is not None else tx5d, 2),
                "HW_days": round(hw_days, 1),
                **({"T_adapt": round(adapt_thresh, 2)} if econ_branch == "temperate_acute_shock" else {}),
                **({"calibration_factor": round(cal_factor, 4)} if has_cal_diff else {}),
                "wbgt_shade_c": econ_bd["wbgt_shade_c"],
                "heavy_loss_pct": econ_bd["heavy_loss_pct"],
                "moderate_loss_pct": econ_bd["moderate_loss_pct"],
                "light_loss_pct": econ_bd["light_loss_pct"],
                "baseline_loss_usd": round(base_loss),
                "shock_loss_usd": round(shock_loss),
                "raw_l_macro_usd": round(raw_l_macro),
                "raw_l_acute_usd": round(raw_l_acute),
                "blend_weight": blend_weight,
                "blend_residual_usd": round(shock_loss),
                "baseline_pct_gdp": round(base_pct, 4),
                "shock_pct_gdp": round(shock_pct, 4),
                "branch": econ_branch,
                "s_outdoor": econ_bd["s_outdoor"],
                "outdoor_labor_source": econ_bd["outdoor_labor_source"],
                "outdoor_labor_year": econ_bd["outdoor_labor_year"],
                "ac_shield": econ_bd["ac_shield"],
                "ac_ownership_est": econ_bd["ac_ownership_est"],
                "ac_national_pct": econ_bd["ac_national_pct"],
                "city_gdp_ratio": econ_bd["city_gdp_ratio"],
                "ac_source": econ_bd["ac_source"],
                "ac_source_label": econ_bd["ac_source_label"],
                "ppp_price_level_ratio": ppp_price_level_ratio,
                "ppp_year": ppp_year,
                "ppp_source_label": ppp_source_label,
            },
            "adjustment_notes": econ_notes,
            "computation": econ_computation,
            "result": round(resolved_econ_loss),
            "source": (
                "WBGT-based labor productivity loss (Dunne 2013 shaded WBGT + "
                "Kjellstrom 2018 / Parsons 2021 erf curve) + Reduced-form Burke et al. (2018) macro proxy"
            ),
        },
        "confidence": confidence_obj or {},
        "wetbulb": {
            "formula": wb_formula,
            "variables": wb_vars,
            "computation": wb_computation,
            "result": round(wbt_display, 2),
            "capped": wbt_display >= 35.0,
            "theoretical_uncapped": wbt_result.theoretical_uncapped_wbt,
            "lethal_risk_flag": bool(wbt_display >= WBT_LETHAL_DANGER_THRESHOLD_C),
            "theoretical_35c_flag": bool(wbt_result.capped_at_survivability_limit or wbt_display >= 35.0),
            "source": wb_audit_source,
        },
    }
