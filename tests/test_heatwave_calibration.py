"""Tests for the 24-event historical heatwave benchmark & LOOCV calibration (Upgrade 3)."""
from __future__ import annotations

import json
import math
from pathlib import Path

from climate_engine.api.physics.mortality import _AF_MAX, _DT_SATURATION_C, _gasparrini_mortality
from scripts.calibrate_mortality_model import (
    BENCHMARK_PATH,
    REPORT_PATH,
    _run_loocv,
    predict_deaths,
)

ROOT = Path(__file__).resolve().parents[1]


def test_heatwave_benchmark_has_20_plus_cited_real_era5_events() -> None:
    assert BENCHMARK_PATH.exists(), "heatwave_benchmark.json must be committed offline"
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    events = data["events"]
    assert len(events) >= 20
    bounded = [e for e in events if e["event_type"] != "summer_season"]
    assert len(bounded) >= 20

    required_fields = (
        "event_id",
        "event",
        "iso3",
        "year",
        "scope",
        "exposed_population",
        "duration_days",
        "observed_excess_deaths",
        "era5_p95_c",
        "event_mean_tmax_c",
        "excess_t_c",
        "crude_death_rate",
        "hdi",
        "koppen",
        "citation",
    )
    seen_ids: set[str] = set()
    for ev in events:
        assert ev["event_id"] not in seen_ids, f"Duplicate event_id {ev['event_id']}"
        seen_ids.add(ev["event_id"])
        for f in required_fields:
            assert ev.get(f) is not None and ev.get(f) != "", f"Missing {f} in {ev['event_id']}"
        assert ev["scope"] in ("city", "regional")
        assert ev["exposed_population"] > 0
        assert ev["duration_days"] > 0
        assert ev["observed_excess_deaths"] > 0
        assert ev["excess_t_c"] >= 0


def test_loocv_calibrated_mortality_constants_and_report() -> None:
    assert math.isinf(_DT_SATURATION_C)
    assert _AF_MAX == 0.65
    assert REPORT_PATH.exists(), "docs/production_backtest_report.json must exist"
    rep = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    assert rep["bounded_heatwaves_evaluated"] >= 20
    assert rep["loocv_candidates"]["model_a_guardrails_only"]["strictly_improves_over_baseline"] is True


def test_loocv_offline_reproducibility_and_monotonicity() -> None:
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    all_cause_20 = [
        e for e in data["events"]
        if e["event_type"] != "summer_season" and e["event_id"] != "JPN_NAT_2018"
    ]
    assert len(all_cause_20) == 20
    loocv_stats, _, (full_s, full_af, _) = _run_loocv(all_cause_20, allow_scale=False, use_regime_hdi=True)
    assert math.isinf(full_s)
    assert full_af == 0.65
    assert loocv_stats["within_2x_count"] >= 9
    assert loocv_stats["mape_pct"] < 60.0

    # Strict physical monotonicity: lower excess ΔT or fewer HW days never increases deaths
    d_base = _gasparrini_mortality(5_000_000, 8.0, 6.0, 20.0, 1.0)
    d_part = _gasparrini_mortality(5_000_000, 8.0, 5.5, 18.0, 1.0)
    d_max = _gasparrini_mortality(5_000_000, 8.0, 4.5, 14.5, 1.0)
    assert d_max <= d_part <= d_base

    # Extreme excess stays safely capped at AF_max = 0.65
    pred_extreme = predict_deaths({**all_cause_20[0], "excess_t_c": 40.0}, sat_c=_DT_SATURATION_C, af_max=_AF_MAX)
    assert pred_extreme > 0
    cap_bound = _gasparrini_mortality(1_000_000, 10.0, 40.0, 365.0, 1.0)
    assert cap_bound <= int(1_000_000 * 0.01 * _AF_MAX) + 1
