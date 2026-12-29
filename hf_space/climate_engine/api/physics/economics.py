"""
climate_engine/api/physics/economics.py — Burke et al. (2015) + Dunne (2013) / Kjellstrom (2018) / Parsons (2022) WBGT economic damage model.
"""
from __future__ import annotations

import math

from climate_engine.science import (
    compute_udi_wbt_offset,
    get_climate_regime,
)
from climate_engine.services.country_vault import (
    get_city_ac_estimate,
    get_urban_outdoor_labor_share,
)

from .wetbulb import _stull_wetbulb

# Burke, Hsiang & Miguel (2015, Nature 527:235–239, doi:10.1038/nature15725)
# g(T) = beta_1 * T + beta_2 * T^2 with beta_1 = 0.0127, beta_2 = -0.000487
# => optimal annual mean temperature T* = -beta_1 / (2 * beta_2) ≈ 13.04 °C
BURKE_T_OPT_C = 13.04
BURKE_BETA2_MAG = 0.000487


def apply_burke_formula(
    gdp_share: float,
    t_mean: float,
    baseline_temp_c: float | None = None,
) -> float:
    """
    Burke, Hsiang & Miguel (2015, Nature 527:235–239) quadratic temperature-
    productivity drag (T* = 13.04 °C, |beta_2| = 0.000487 / °C²).

    When ``baseline_temp_c`` is provided (canonical production path), evaluates
    the **incremental annual warming growth-rate drag** relative to the city's
    ERA5 baseline annual mean temperature:

        delta_g = 0.000487 * max(0.0, max(0.0, T_proj - 13.04)^2
                                      - max(0.0, T_base - 13.04)^2)

    When ``baseline_temp_c`` is omitted (standalone calls), evaluates the
    exact BHM (2015) centered quadratic curve ``0.000487 * max(0.0, T - 13.04)^2``.

    Note: Applying BHM (2015)'s annual GDP growth-rate regression coefficient as
    a single-year flow loss fraction is a reduced-form screening proxy; Burke
    et al. (2018, Nature 557:549–553) provides mitigation-target context only.
    """
    proj_excess = max(0.0, float(t_mean) - BURKE_T_OPT_C)
    if baseline_temp_c is not None:
        base_excess = max(0.0, float(baseline_temp_c) - BURKE_T_OPT_C)
        delta_g = BURKE_BETA2_MAG * max(0.0, (proj_excess ** 2) - (base_excess ** 2))
        return gdp_share * delta_g
    if proj_excess <= 0.0:
        return 0.0
    return gdp_share * (BURKE_BETA2_MAG * (proj_excess ** 2))


def _kjellstrom_loss_frac(wbgt: float, mu: float, sigma: float) -> float:
    """
    Kjellstrom et al. (2018) / Parsons et al. (2022) cumulative normal
    work-capacity loss fraction at shaded WBGT (°C).
    """
    return 0.5 * (1.0 + math.erf((wbgt - mu) / (sigma * math.sqrt(2.0))))


def compute_dunne_kjellstrom_labor_loss(
    tx5d: float,
    wbt_max_c: float | None = None,
    gdp_per_capita: float | None = None,
) -> dict[str, float]:
    """
    Compute shaded WBGT via Dunne et al. (2013):
        wbgt_shade_c = 0.7 * Tw + 0.3 * Ta
    and sector work-capacity loss fractions via Kjellstrom (2018) / Parsons (2022):
        Heavy (400W):    mu=32.47, sigma=4.16
        Moderate (300W): mu=33.49, sigma=3.94
        Light (200W):    mu=35.33, sigma=3.94
    """
    if wbt_max_c is None:
        tw = _stull_wetbulb(float(tx5d), 50.0).wbt_celsius
    else:
        tw = min(float(wbt_max_c), float(tx5d))

    wbgt_shade_c = 0.7 * tw + 0.3 * float(tx5d)
    heavy_frac = _kjellstrom_loss_frac(wbgt_shade_c, 32.47, 4.16)
    mod_frac = _kjellstrom_loss_frac(wbgt_shade_c, 33.49, 3.94)
    light_frac = _kjellstrom_loss_frac(wbgt_shade_c, 35.33, 3.94)

    gdp_pc = float(gdp_per_capita) if gdp_per_capita is not None else 12000.0
    if gdp_pc >= 20000.0:
        w_heavy, w_mod, w_light = 0.08, 0.22, 0.70
    elif gdp_pc >= 4000.0:
        w_heavy, w_mod, w_light = 0.25, 0.35, 0.40
    else:
        w_heavy, w_mod, w_light = 0.45, 0.30, 0.25

    blended_frac = w_heavy * heavy_frac + w_mod * mod_frac + w_light * light_frac
    return {
        "wbgt_shade_c": round(wbgt_shade_c, 2),
        "heavy_loss_pct": round(heavy_frac * 100.0, 2),
        "moderate_loss_pct": round(mod_frac * 100.0, 2),
        "light_loss_pct": round(light_frac * 100.0, 2),
        "blended_loss_frac": float(blended_frac),
    }


def _format_usd_compact(amount_usd: float) -> str:
    """Format a USD dollar figure compactly ($B / $M / $K)."""
    if amount_usd >= 1e9:
        return f"${amount_usd / 1e9:.2f}B"
    if amount_usd >= 1e6:
        return f"${amount_usd / 1e6:.1f}M"
    if amount_usd >= 1e3:
        return f"${amount_usd / 1e3:.0f}K"
    return f"${amount_usd:,.0f}"


def compute_hybrid_economic_breakdown(
    city_gdp: float,
    t_mean: float,
    tx5d: float,
    hw_days: float,
    gdp_per_capita: float | None = None,
    wbt_max_c: float | None = None,
    koppen_code: str | None = None,
    built_up_pct: float | None = None,
    iso3: str | None = None,
    utci_hot_days: float | None = None,
    baseline_mean_c: float | None = None,
) -> dict[str, float | str | int | None]:
    """
    Resolve economic damages and return full branch-aware component breakdown
    using Science v2 5-regime stratification, country_vault ILOSTAT urban labor
    share & IEA/Pavanello city-GDP-adjusted AC shield (with honest fallbacks),
    Dunne (2013) shaded WBGT + Kjellstrom (2018) / Parsons (2022) erf labor loss,
    and Burke, Hsiang & Miguel (2015) incremental annual warming growth-rate drag
    (reduced-form screening proxy; Burke et al. 2018 cited for mitigation context).
    """
    total_days = 365.0
    hw_days_capped = min(365.0, max(0.0, float(hw_days)))
    normal_days = max(0.0, total_days - hw_days_capped)
    safe_gdp = max(1.0, float(city_gdp))

    regime = get_climate_regime(koppen_code)
    udi_offset = compute_udi_wbt_offset(built_up_pct, regime)
    gdp_pc_val = float(gdp_per_capita) if gdp_per_capita is not None and gdp_per_capita > 0 else 12000.0
    s_outdoor, outdoor_labor_source, outdoor_labor_year = get_urban_outdoor_labor_share(iso3, gdp_pc_val)
    ac_info = get_city_ac_estimate(
        iso3,
        gdp_pc_val,
        regime,
        mean_temp_c=t_mean,
        utci_hot_days=utci_hot_days,
    )
    ac_shield = float(ac_info["ac_shield"])

    # 1. Baseline chronic heat operation (BHM 2015 incremental warming above ERA5 baseline, T* = 13.04°C)
    normal_economy_share = (normal_days / total_days) * city_gdp
    baseline_loss_raw = apply_burke_formula(normal_economy_share, t_mean, baseline_temp_c=baseline_mean_c)

    # 2. Acute heatwave labor productivity shock via Dunne (2013) + Kjellstrom (2018)
    extreme_economy_share = (hw_days_capped / total_days) * city_gdp
    adaptation_threshold = min(34.0, max(26.0, t_mean + 8.0))
    if wbt_max_c is not None:
        eff_wbt_max_c: float | None = float(wbt_max_c) + udi_offset
    elif udi_offset != 0.0:
        eff_wbt_max_c = _stull_wetbulb(float(tx5d), 50.0).wbt_celsius + udi_offset
    else:
        eff_wbt_max_c = None

    labor = compute_dunne_kjellstrom_labor_loss(
        tx5d=tx5d,
        wbt_max_c=eff_wbt_max_c,
        gdp_per_capita=gdp_per_capita,
    )

    burke_extreme_loss = apply_burke_formula(extreme_economy_share, t_mean, baseline_temp_c=baseline_mean_c)
    if tx5d >= 26.0 and hw_days_capped > 0:
        extreme_loss_raw = max(burke_extreme_loss, extreme_economy_share * labor["blended_loss_frac"])
    else:
        extreme_loss_raw = burke_extreme_loss

    # 2b. Acute Unadapted Infrastructure & Service Disruption Shock
    l_infra_shock = 0.0
    if hw_days_capped > 0 and tx5d > adaptation_threshold:
        exceedance_c = float(tx5d) - adaptation_threshold
        unadapted_factor = max(0.25, 1.0 - 0.70 * ac_shield)
        infra_disruption_frac = min(0.18, 0.008 * (exceedance_c ** 1.35)) * unadapted_factor
        l_infra_shock = extreme_economy_share * infra_disruption_frac

    # 3. Science v2 sector/AC attenuation + anti-double-counting combination
    l_labor = extreme_loss_raw * s_outdoor * (1.0 - 0.5 * ac_shield)
    l_acute = max(l_labor, l_infra_shock)
    l_macro = baseline_loss_raw * (1.0 - 0.65 * ac_shield)
    total_loss = max(l_macro, l_acute) + 0.35 * min(l_macro, l_acute)
    baseline_loss = l_macro
    blend_residual = max(0.0, total_loss - baseline_loss)
    branch = "temperate_acute_shock" if (l_infra_shock > l_labor and l_infra_shock >= l_macro) else "science_v2_hybrid"
    ac_factor = 1.0 - 0.65 * ac_shield

    # ── Archetype Adjustment: Cool / High-Altitude Anomaly Disruption Floor ──
    # Applied continuously whenever hw_days > 0 so cooling across tx5d=26°C cannot jump upward.
    if hw_days_capped > 0:
        anomaly_floor = city_gdp * 0.00015 * (hw_days_capped / total_days)
        if anomaly_floor > total_loss:
            total_loss = anomaly_floor
            baseline_loss = l_macro
            blend_residual = max(0.0, total_loss - baseline_loss)
            branch = "cool_anomaly_floor"
        elif tx5d < 26.0 and t_mean <= 13.0:
            branch = "cool_anomaly_floor"

    return {
        "total_loss_usd": float(total_loss),
        "baseline_loss_usd": float(baseline_loss),
        "shock_loss_usd": float(blend_residual),
        "l_macro_usd": float(l_macro),
        "l_acute_raw_usd": float(l_acute),
        "l_labor_usd": float(l_labor),
        "l_infra_usd": float(l_infra_shock),
        "blend_weight": 0.35,
        "blend_residual_usd": float(blend_residual),
        "raw_baseline_loss_usd": float(baseline_loss_raw),
        "raw_shock_loss_usd": float(extreme_loss_raw),
        "baseline_pct_gdp": float(baseline_loss / safe_gdp * 100.0),
        "shock_pct_gdp": float(blend_residual / safe_gdp * 100.0),
        "raw_baseline_pct_gdp": float(baseline_loss_raw / safe_gdp * 100.0),
        "raw_shock_pct_gdp": float(extreme_loss_raw / safe_gdp * 100.0),
        "total_pct_gdp": float(total_loss / safe_gdp * 100.0),
        "adaptation_threshold_c": float(adaptation_threshold),
        "ac_dampener_factor": float(ac_factor),
        "ac_shield": round(ac_shield, 4),
        "ac_ownership_est": ac_info["ac_ownership_est"],
        "ac_national_pct": ac_info["ac_national_pct"],
        "city_gdp_ratio": ac_info["city_gdp_ratio"],
        "ac_source": ac_info["ac_source"],
        "ac_source_label": ac_info["ac_source_label"],
        "s_outdoor": round(s_outdoor, 4),
        "outdoor_labor_source": outdoor_labor_source,
        "outdoor_labor_year": outdoor_labor_year,
        "udi_wbt_offset_c": round(udi_offset, 3),
        "regime": regime.name,
        "wbgt_shade_c": labor["wbgt_shade_c"],
        "heavy_loss_pct": labor["heavy_loss_pct"],
        "moderate_loss_pct": labor["moderate_loss_pct"],
        "light_loss_pct": labor["light_loss_pct"],
        "branch": branch,
    }


def compute_hybrid_economic_loss(
    city_gdp: float,
    t_mean: float,
    tx5d: float,
    hw_days: float,
    gdp_per_capita: float | None = None,
    wbt_max_c: float | None = None,
    koppen_code: str | None = None,
    built_up_pct: float | None = None,
    iso3: str | None = None,
    utci_hot_days: float | None = None,
    baseline_mean_c: float | None = None,
) -> float:
    """
    Resolves economic damages using a bipartite modeling approach:
    1. Reduced-form Burke, Hsiang & Miguel (2015) incremental warming drag (T* = 13.04°C)
    2. WBGT-based labor productivity loss (Dunne 2013 + Kjellstrom 2018 / Parsons 2022 erf)
    with Science v2 5-regime AC/sector attenuation.
    """
    return float(
        compute_hybrid_economic_breakdown(
            city_gdp=city_gdp,
            t_mean=t_mean,
            tx5d=tx5d,
            hw_days=hw_days,
            gdp_per_capita=gdp_per_capita,
            wbt_max_c=wbt_max_c,
            koppen_code=koppen_code,
            built_up_pct=built_up_pct,
            iso3=iso3,
            utci_hot_days=utci_hot_days,
            baseline_mean_c=baseline_mean_c,
        )["total_loss_usd"]
    )


def describe_economic_scope(
    t_mean: float,
    tx5d: float,
    gdp_per_capita: float | None = None,
) -> dict[str, str]:
    """
    Return explicit scope & metric label clarifying WBGT-based labor productivity
    loss and reduced-form Burke, Hsiang & Miguel (2015) incremental warming proxy.
    """
    if tx5d < 26.0:
        return {
            "label": "Macro & Labor Productivity Loss",
            "scope": (
                "WBGT-based labor productivity loss (Dunne 2013 shaded WBGT + "
                "Kjellstrom 2018 / Parsons 2022 erf curve) + Reduced-form Burke et al. (2015) incremental warming proxy."
            ),
        }
    if gdp_per_capita is not None and t_mean > 24.0 and tx5d < 36.5 and gdp_per_capita > 40000:
        return {
            "label": "Acclimatized Service Economy Loss (0.38× AC)",
            "scope": (
                "WBGT-based labor productivity loss (Dunne 2013 shaded WBGT + "
                "Kjellstrom 2018 / Parsons 2022 erf curve) + Reduced-form Burke et al. (2015) incremental warming proxy (0.38× AC)."
            ),
        }
    return {
        "label": "Heat-Exposed Labor & Macro Loss",
        "scope": (
            "WBGT-based labor productivity loss (Dunne 2013 shaded WBGT + "
            "Kjellstrom 2018 / Parsons 2022 erf curve) + Reduced-form Burke et al. (2015) incremental warming proxy."
        ),
    }
