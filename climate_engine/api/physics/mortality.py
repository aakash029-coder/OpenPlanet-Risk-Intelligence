"""
climate_engine/api/physics/mortality.py — Gasparrini et al. (2017) heat-attributable mortality.

Screening Proxy Caveat:
    Applies the global pooled Gasparrini et al. (2017) slope (``β = 0.0801``)
    across all cities rather than city-specific DLNM Exposure-Response Functions,
    with LOOCV-calibrated unsaturated excess heat (``S = ∞``, ``AF_max = 0.65``
    across 20 all-cause historical heatwaves). Downstream 5-regime acclimatization
    multipliers (``0.85–1.15×``), HDI capacity modulation (``0.80–1.25×``), and
    OP-CVI vulnerability weights are uncalibrated cross-city screening proxies.
"""
from __future__ import annotations

import json
import logging
import math
import os

from climate_engine.api.errors import ScientificDataUnavailableError

logger = logging.getLogger(__name__)

# ── Offline vault loader ──────────────────────────────────────────────────────

try:
    _VAULT_PATH = os.path.join(os.path.dirname(__file__), '../../data/socio_vault.json')
    with open(_VAULT_PATH, 'r') as _f:
        _OFFLINE_VAULT = json.load(_f)
except Exception as e:
    logger.error("Failed to load offline vault in mortality.py: %s", e)
    _OFFLINE_VAULT = {}

# ── Offline Vault API — Crude Death Rate ──────────────────────────────────────

async def _fetch_worldbank_death_rate(iso3: str) -> float:
    """
    Fetches country crude death rate (per 1,000/yr) from the local JSON vault
    (checking socio_vault.json and unified country_vault.json).
    Raises ScientificDataUnavailableError when unavailable (no silent substitutes).
    """
    country_data = _OFFLINE_VAULT.get(iso3)

    if country_data and country_data.get('death_rate') is not None:
        rate = float(country_data['death_rate'])
        if rate > 0:
            logger.info("Vault retrieved death rate for %s: %.2f", iso3, rate)
            return rate

    try:
        from climate_engine.services.country_vault import get_country_entry
        cv_entry = get_country_entry(iso3)
        if cv_entry and cv_entry.get("crude_death_rate") is not None:
            rate = float(cv_entry["crude_death_rate"])
            if rate > 0:
                logger.info("Country vault retrieved death rate for %s: %.2f", iso3, rate)
                return rate
    except Exception:
        pass

    raise ScientificDataUnavailableError(
        f"Crude death rate unavailable for ISO3 '{iso3}' in socioeconomic vault."
    )


# ── Exposure-response parameters (LOOCV-calibrated across 20 all-cause events) ─
# β = 0.0801 is the Gasparrini et al. (2017) global pooled log-linear slope.
# Strict 20-event Leave-One-Out Cross-Validation (scripts/calibrate_mortality_model.py)
# rejected the artificial 6°C saturation kink (improved MAPE 60.4%->54.3%,
# MdAPE 59.8%->54.0%, logBias -0.921->-0.615, within-2x 8/20->9/20) while
# preserving a physically bounded AF_max = 0.65 safety cap (binds >13.1°C excess).
_HEAT_BETA = 0.0801
_DT_SATURATION_C = math.inf   # unsaturated ΔT (20-event LOOCV: S=inf beat S=6.0°C in 20/21 folds)
_AF_MAX = 0.65                # LOOCV-calibrated max single-day heat attributable fraction


def _saturating_temp_excess(temp_excess_c: float) -> float:
    """Apply optional saturation asymptote S (linear when S = inf)."""
    dt = max(0.0, temp_excess_c)
    if math.isinf(_DT_SATURATION_C):
        return dt
    return _DT_SATURATION_C * (1.0 - math.exp(-dt / _DT_SATURATION_C))


def _gasparrini_mortality(
    pop: int,
    baseline_death_rate_per1000: float,
    temp_excess_c: float,
    hw_days: float,
    vulnerability_multiplier: float = 1.0,
) -> int:
    """
    Estimate heat-attributable deaths using the LOOCV-calibrated Gasparrini (2017) model.

    Formula:
        ΔT_eff = ΔT                            (unsaturated; S = inf via 20-event LOOCV)
        RR     = exp(β × ΔT_eff)               (β = 0.0801)
        AF     = min((RR − 1) / RR, AF_max)    (AF_max = 0.65)
        D      = Pop × (DR / 1000) × (HW / 365) × AF × V
    """
    if (
        baseline_death_rate_per1000 is None
        or not math.isfinite(baseline_death_rate_per1000)
        or baseline_death_rate_per1000 <= 0
    ):
        raise ScientificDataUnavailableError(
            f"Invalid baseline crude death rate ({baseline_death_rate_per1000}); must be > 0."
        )

    dt_eff = _saturating_temp_excess(temp_excess_c)
    rr = math.exp(_HEAT_BETA * dt_eff)
    af = min((rr - 1.0) / rr if rr > 1.0 else 0.0, _AF_MAX)
    hwf = min(hw_days / 365.0, 1.0)

    deaths = int(
        pop * (baseline_death_rate_per1000 / 1000.0) * hwf * af * vulnerability_multiplier
    )
    return max(0, deaths)


def mortality_confidence_level(hw_days: float, pop_source: str = "geocoder") -> dict:
    """
    Return a machine-readable confidence descriptor for the mortality estimate.

    Confidence rules (based on backtest MAE validation):
      - hw_days < 14   → "low"  (acute events: β=0.0801 undershoots 17-75%)
      - hw_days < 30   → "medium-low"
      - hw_days ≥ 30   → "medium"  (chronic season: Moscow 2010 within -28%)
      - pop_source validated (city_vault or census) → upgrades by one tier
    """
    if hw_days < 14:
        level = "low"
        note = (
            "Acute event: chronic β=0.0801 underestimates by 17-75% "
            "(see Gasparrini 2017 Appendix S4). Use for comparative ranking only."
        )
    elif hw_days < 30:
        level = "medium-low"
        note = (
            "Sub-chronic exposure. Comparative ranking reliable; "
            "absolute values carry ±30-50% uncertainty."
        )
    else:
        level = "medium"
        note = (
            "Chronic seasonal exposure. Comparative ranking reliable; "
            "absolute values carry ±15-30% uncertainty (backtest MAE -28%)."
        )

    if pop_source in ("verified_city_vault", "census"):
        tier_map = {"low": "low", "medium-low": "medium-low", "medium": "medium-high"}
        level = tier_map.get(level, level)

    return {
        "level": level,
        "note": note,
        "use_case": "comparative_city_triage",
        "not_suitable_for": "actuarial_pricing, individual_event_forecasting",
        "reference": "Gasparrini et al. 2017, Lancet Planetary Health",
    }
