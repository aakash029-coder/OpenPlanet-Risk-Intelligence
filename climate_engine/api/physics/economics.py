"""
climate_engine/api/physics/economics.py — Burke (2018) + ILO economic damage model.
"""
from __future__ import annotations


def apply_burke_formula(gdp_share: float, t_mean: float) -> float:
    """
    Simplified Burke (2018) macroeconomic damage function.
    Optimum annual temperature is ~13C. Only apply chronic heat penalty
    when annual mean exceeds the 13C optimum.
    """
    # Only apply chronic heat penalty when annual mean exceeds the 13°C optimum
    if t_mean <= 13.0:
        return 0.0
    temp_diff = t_mean - 13.0
    penalty_pct = (0.0127 * (temp_diff ** 2)) / 100.0
    return gdp_share * penalty_pct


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
) -> dict[str, float | str]:
    """
    Resolve economic damages and return full branch-aware component breakdown
    so headlines and derivation modals share one exact source of truth.
    """
    total_days = 365.0
    hw_days_capped = min(365.0, max(0.0, float(hw_days)))
    normal_days = max(0.0, total_days - hw_days_capped)
    safe_gdp = max(1.0, float(city_gdp))

    # 1. Baseline chronic heat operation (applies when annual t_mean > 13°C)
    normal_economy_share = (normal_days / total_days) * city_gdp
    baseline_loss_raw = apply_burke_formula(normal_economy_share, t_mean)

    # 2. Acute heatwave shock (applies to every city with heatwave days)
    extreme_economy_share = (hw_days_capped / total_days) * city_gdp

    # Local acclimatization threshold: 26°C for cool cities, scaling up to 34°C for hot cities
    adaptation_threshold = min(34.0, max(26.0, t_mean + 8.0))

    if tx5d > adaptation_threshold:
        # ILO-aligned productivity & infrastructure disruption per °C above local threshold
        heat_penalty_pct = (tx5d - adaptation_threshold) * 0.012
        extreme_loss_raw = extreme_economy_share * heat_penalty_pct
    else:
        extreme_loss_raw = apply_burke_formula(extreme_economy_share, t_mean)

    raw_sum = baseline_loss_raw + extreme_loss_raw
    total_loss = raw_sum
    baseline_loss = baseline_loss_raw
    extreme_loss = extreme_loss_raw
    branch = "burke_ilo_hybrid"
    ac_factor = 1.0

    # ── Archetype Adjustment 1: Cool / High-Altitude Anomaly Disruption Floor ──
    if tx5d < 26.0 and hw_days_capped > 0:
        anomaly_floor = city_gdp * 0.00015 * (hw_days_capped / total_days)
        if anomaly_floor > raw_sum:
            total_loss = anomaly_floor
            baseline_loss = baseline_loss_raw
            extreme_loss = max(0.0, total_loss - baseline_loss)
            branch = "cool_anomaly_floor"
        elif t_mean <= 13.0:
            branch = "cool_anomaly_floor"

    # ── Archetype Adjustment 2: Tropical High-Income Indoor Adaptation Dampener ──
    if gdp_per_capita is not None and t_mean > 24.0 and tx5d < 36.5 and gdp_per_capita > 40000:
        ac_factor = 0.38
        total_loss *= ac_factor
        baseline_loss *= ac_factor
        extreme_loss *= ac_factor
        branch = "tropical_ac_service"

    return {
        "total_loss_usd": float(total_loss),
        "baseline_loss_usd": float(baseline_loss),
        "shock_loss_usd": float(extreme_loss),
        "raw_baseline_loss_usd": float(baseline_loss_raw),
        "raw_shock_loss_usd": float(extreme_loss_raw),
        "baseline_pct_gdp": float(baseline_loss / safe_gdp * 100.0),
        "shock_pct_gdp": float(extreme_loss / safe_gdp * 100.0),
        "raw_baseline_pct_gdp": float(baseline_loss_raw / safe_gdp * 100.0),
        "raw_shock_pct_gdp": float(extreme_loss_raw / safe_gdp * 100.0),
        "total_pct_gdp": float(total_loss / safe_gdp * 100.0),
        "adaptation_threshold_c": float(adaptation_threshold),
        "ac_dampener_factor": float(ac_factor),
        "branch": branch,
    }


def compute_hybrid_economic_loss(
    city_gdp: float,
    t_mean: float,
    tx5d: float,
    hw_days: float,
    gdp_per_capita: float | None = None,
) -> float:
    """
    Resolves economic damages using a bipartite modeling approach:
    1. Baseline chronic heat operation (applies when annual t_mean > 13°C)
    2. Acute heatwave shock (applies to every city with heatwave days exceeding local adaptation threshold)
    """
    return float(
        compute_hybrid_economic_breakdown(
            city_gdp=city_gdp,
            t_mean=t_mean,
            tx5d=tx5d,
            hw_days=hw_days,
            gdp_per_capita=gdp_per_capita,
        )["total_loss_usd"]
    )


def describe_economic_scope(
    t_mean: float,
    tx5d: float,
    gdp_per_capita: float | None = None,
) -> dict[str, str]:
    """
    Return explicit scope & metric label clarifying whether damages reflect
    Burke+ILO outdoor labor & productivity exposure vs cool-climate anomaly floor.
    """
    if tx5d < 26.0:
        return {
            "label": "Outdoor & Heat-Exposed Labor Loss",
            "scope": (
                "Burke (2018) + ILO heat-stress labor proxy. Low in cool/temperate "
                "climates where peaks stay below 26°C outdoor WBGT thresholds."
            ),
        }
    if gdp_per_capita is not None and t_mean > 24.0 and tx5d < 36.5 and gdp_per_capita > 40000:
        return {
            "label": "Acclimatized Service Economy Loss (0.38× AC)",
            "scope": (
                "Burke (2018) + ILO model adjusted (0.38×) for high-income indoor "
                "air-conditioned service economies (±8% SE)."
            ),
        }
    return {
        "label": "Heat-Exposed Labor & Macro Loss",
        "scope": (
            "Burke (2018) macroeconomic decay + ILO outdoor labor productivity "
            "disruption under extreme heatwaves (±8% SE)."
        ),
    }
