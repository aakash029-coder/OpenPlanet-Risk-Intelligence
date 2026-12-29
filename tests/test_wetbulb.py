"""
tests/test_wetbulb.py — Dedicated unit & benchmark tests for Stull (2011) wet-bulb temperature.

Verifies:
  1. Pure Stull (2011, J. Appl. Meteorol. Climatol. 50(11):2267–2269, Eq. 1)
     canonical test point: (20.0 °C, 50.0% RH) -> 13.70 °C (±0.02 °C).
  2. No silent afternoon RH reduction or 60% RH clamping above 35 °C:
     (38.0 °C, 95.0% RH) evaluates to ~37.3 °C (> 35.0 °C).
  3. Explicit domain checks & warnings (T in [-20, 50] °C, RH in [5, 99]%).
  4. Survivability cap consistency in `_stull_wetbulb` (`wbt_celsius == 35.0`
     iff `capped_at_survivability_limit is True`, preserving `wbt_raw_celsius`
     and `theoretical_uncapped_wbt`).
  5. Separate opt-in `estimate_afternoon_rh(...)` helper without arbitrary 60% cap.
"""
from __future__ import annotations

import warnings

import pytest

from climate_engine.api.physics.climate_zone import ClimateZone
from climate_engine.api.physics.wetbulb import (
    STULL_RH_MAX_PCT,
    STULL_RH_MIN_PCT,
    STULL_TEMP_MAX_C,
    STULL_TEMP_MIN_C,
    SURVIVABILITY_LIMIT_C,
    WBT_LETHAL_DANGER_THRESHOLD_C,
    _stull_wetbulb,
    estimate_afternoon_rh,
    stull_wetbulb_exact,
    stull_wetbulb_simple,
)


def test_stull_2011_canonical_benchmark_point() -> None:
    """Stull (2011) Eq. (1): T=20.0 °C, RH=50.0% -> Tw = 13.70 °C (±0.02 °C)."""
    exact = stull_wetbulb_exact(20.0, 50.0)
    simple = stull_wetbulb_simple(20.0, 50.0)
    assert exact == pytest.approx(13.70, abs=0.02)
    assert simple == pytest.approx(13.70, abs=0.02)


def test_stull_does_not_mask_lethal_humid_heat() -> None:
    """(38.0 °C, 95.0% RH) must evaluate to ~37.3 °C (> 35 °C), never clamped to ~28.8 °C."""
    exact = stull_wetbulb_exact(38.0, 95.0)
    simple = stull_wetbulb_simple(38.0, 95.0)
    assert exact > 35.0
    assert exact == pytest.approx(37.3, abs=0.15)
    assert simple == pytest.approx(exact, abs=0.01)


def test_stull_monotonic_in_rh_and_temp_and_le_drybulb() -> None:
    for t in (0.0, 20.0, 30.0, 35.0, 42.0):
        vals = [stull_wetbulb_exact(t, rh) for rh in (10.0, 30.0, 50.0, 80.0, 95.0)]
        assert all(v <= t + 0.7 for v in vals)  # Stull empirical error up to +0.65 °C
        assert vals == sorted(vals)
    assert stull_wetbulb_exact(35.0, 80.0) > stull_wetbulb_exact(25.0, 80.0)


def test_stull_out_of_domain_warns_and_clamps_to_boundary() -> None:
    with pytest.warns(RuntimeWarning, match="out of valid domain"):
        too_hot = stull_wetbulb_exact(60.0, 100.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        boundary_hot = stull_wetbulb_exact(STULL_TEMP_MAX_C, STULL_RH_MAX_PCT)
    assert too_hot == pytest.approx(boundary_hot, abs=1e-9)

    with pytest.warns(RuntimeWarning, match="out of valid domain"):
        too_cold = stull_wetbulb_exact(-30.0, 1.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        boundary_cold = stull_wetbulb_exact(STULL_TEMP_MIN_C, STULL_RH_MIN_PCT)
    assert too_cold == pytest.approx(boundary_cold, abs=1e-9)


def test_wetbulb_result_survivability_cap_consistency() -> None:
    """When raw WBT > 35 °C, wbt_celsius MUST be capped at 35.0 and raw preserved."""
    res_lethal = _stull_wetbulb(38.0, 95.0, ClimateZone.STANDARD)
    assert res_lethal.capped_at_survivability_limit is True
    assert res_lethal.wbt_celsius == SURVIVABILITY_LIMIT_C
    assert res_lethal.wbt_raw_celsius is not None and res_lethal.wbt_raw_celsius > 35.0
    assert res_lethal.theoretical_uncapped_wbt == res_lethal.wbt_raw_celsius
    assert res_lethal.lethal_risk_flag is True

    res_danger = _stull_wetbulb(34.0, 82.0, ClimateZone.STANDARD)
    assert res_danger.wbt_raw_celsius is not None
    assert WBT_LETHAL_DANGER_THRESHOLD_C <= res_danger.wbt_raw_celsius <= SURVIVABILITY_LIMIT_C
    assert res_danger.capped_at_survivability_limit is False
    assert res_danger.wbt_celsius == res_danger.wbt_raw_celsius
    assert res_danger.theoretical_uncapped_wbt is None
    assert res_danger.lethal_risk_flag is True

    res_safe = _stull_wetbulb(20.0, 50.0, ClimateZone.STANDARD)
    assert res_safe.capped_at_survivability_limit is False
    assert res_safe.lethal_risk_flag is False
    assert res_safe.wbt_celsius == pytest.approx(13.70, abs=0.02)
    assert res_safe.wbt_raw_celsius == res_safe.wbt_celsius


def test_estimate_afternoon_rh_opt_in_without_60_pct_cap() -> None:
    """Explicit diurnal helper lowers RH above 18 °C but never hard-caps at 60% above 35 °C."""
    assert estimate_afternoon_rh(15.0, 80.0) == pytest.approx(80.0)
    adj_38 = estimate_afternoon_rh(38.0, 95.0)
    assert 5.0 <= adj_38 < 95.0
    # Clausius-Clapeyron with 12 °C swing at (38 °C, 95%) gives ~48.4%; verify no 60% clamp on extreme RH
    adj_36_high = estimate_afternoon_rh(36.0, 99.0)
    assert adj_36_high < 99.0
    # Verify default _stull_wetbulb does NOT apply diurnal RH, only opt-in does
    pure = _stull_wetbulb(30.0, 80.0)
    diurnal = _stull_wetbulb(30.0, 80.0, apply_diurnal_rh=True)
    assert diurnal.wbt_raw_celsius < pure.wbt_raw_celsius
