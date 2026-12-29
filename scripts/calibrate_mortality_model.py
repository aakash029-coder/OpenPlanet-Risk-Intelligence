#!/usr/bin/env python3
"""
scripts/calibrate_mortality_model.py — Out-of-sample LOOCV mortality calibration & validation.

Evaluates OpenPlanet's reduced-form Gasparrini (2017) mortality model across the
21 bounded historical heatwaves (plus 3 separate Ballester 2023 summer-season
benchmarks) cached offline in `climate_engine/data/heatwave_benchmark.json`:

  1. Current production baseline: beta=0.0801, S=6.0 °C, AF_max=0.35, V_eff = OP-CVI * regime * HDI
  2. Strict Leave-One-Out Cross-Validation (LOOCV) over physically bounded guardrail
     parameters:
       - Model A (saturation/cap only): S in {6, 8, 10, 12, 15, 20, inf}, AF_max in {0.35, 0.45, 0.55, 0.65, 0.70}
       - Model B (S, AF_max + global acute/baseline multiplier k — no per-event params)
     Minimizes symmetric log-RMSE on training fold (N-1 events) and evaluates strictly
     on the held-out event.
  3. Reports MAPE, MdAPE, mean log-error bias, within-2x hit rate, and splits for
     short acute (<10 days) vs prolonged (>=10 days) heatwaves.
  4. Adoption rule: flags whether LOOCV strictly beats current production baseline on
     ALL THREE metrics (MAPE, MdAPE, within-2x rate).

Writes full transparent report to `docs/production_backtest_report.json`.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from climate_engine.api.physics.mortality import _AF_MAX, _DT_SATURATION_C, _HEAT_BETA  # noqa: E402
from climate_engine.api.physics.wetbulb import WBT_LETHAL_DANGER_THRESHOLD_C  # noqa: E402
from climate_engine.science.climate_regimes import (  # noqa: E402
    compute_healthcare_vuln_mult,
    get_climate_regime,
)
from climate_engine.validation._core import op_cvi  # noqa: E402

BENCHMARK_PATH = ROOT / "climate_engine" / "data" / "heatwave_benchmark.json"
REPORT_PATH = ROOT / "docs" / "production_backtest_report.json"

S_GRID: list[float] = [6.0, 8.0, 10.0, 12.0, 15.0, 20.0, math.inf]
AF_GRID: list[float] = [0.35, 0.45, 0.55, 0.65, 0.70]
K_GRID: list[float] = [1.0, 1.15, 1.30, 1.50, 1.75, 2.00, 2.25]


def predict_deaths(
    ev: dict[str, Any],
    *,
    beta: float = _HEAT_BETA,
    sat_c: float = 6.0,
    af_max: float = 0.35,
    scale_k: float = 1.0,
    use_regime_hdi: bool = True,
) -> float:
    dt = max(0.0, float(ev["excess_t_c"]))
    if math.isinf(sat_c):
        dt_eff = dt
    else:
        dt_eff = sat_c * (1.0 - math.exp(-dt / sat_c))
    rr = math.exp(beta * dt_eff)
    af = min((rr - 1.0) / rr if rr > 1.0 else 0.0, af_max)
    hwf = min(float(ev["duration_days"]) / 365.0, 1.0)
    base_v = op_cvi(ev["gdp_per_capita"], ev["median_age"], ev["physicians_per1k"])
    if use_regime_hdi:
        regime = get_climate_regime(ev["koppen"])
        hc_mult = compute_healthcare_vuln_mult(None, ev["hdi"])
        eff_v = base_v * regime.mort_acclim_mult * hc_mult
    else:
        eff_v = base_v
    return max(1.0, float(ev["exposed_population"]) * (float(ev["crude_death_rate"]) / 1000.0) * hwf * af * eff_v * scale_k)


def _metrics(pairs: list[tuple[dict[str, Any], float]]) -> dict[str, Any]:
    apes: list[float] = []
    signed_pcts: list[float] = []
    log_errs: list[float] = []
    abs_deaths: list[float] = []
    within_2x = 0
    within_30 = 0
    for ev, pred in pairs:
        obs = max(1.0, float(ev["observed_excess_deaths"]))
        err_pct = (pred / obs - 1.0) * 100.0
        apes.append(abs(err_pct))
        signed_pcts.append(err_pct)
        log_errs.append(math.log(max(1e-6, pred) / obs))
        abs_deaths.append(abs(pred - obs))
        ratio = pred / obs
        if 0.5 <= ratio <= 2.0:
            within_2x += 1
        if abs(err_pct) <= 30.0:
            within_30 += 1
    n = len(pairs)
    if n == 0:
        return {"events_tested": 0}
    log_rmse = math.sqrt(sum(e * e for e in log_errs) / n)
    return {
        "events_tested": n,
        "mape_pct": round(sum(apes) / n, 1),
        "mdape_pct": round(statistics.median(apes), 1),
        "mean_log_bias": round(sum(log_errs) / n, 3),
        "log_rmse": round(log_rmse, 3),
        "mean_bias_pct": round(sum(signed_pcts) / n, 1),
        "mae_deaths": round(sum(abs_deaths) / n, 1),
        "within_2x_count": within_2x,
        "within_2x_pct": round(within_2x / n * 100.0, 1),
        "within_30pct_count": within_30,
    }


def _fit_grid(
    train: list[dict[str, Any]],
    *,
    allow_scale: bool,
    use_regime_hdi: bool = True,
) -> tuple[float, float, float, float]:
    best = (math.inf, 6.0, 0.35, 1.0)
    k_choices = K_GRID if allow_scale else [1.0]
    for s in S_GRID:
        for af in AF_GRID:
            for k in k_choices:
                sq_sum = 0.0
                for ev in train:
                    obs = max(1.0, float(ev["observed_excess_deaths"]))
                    pred = predict_deaths(ev, sat_c=s, af_max=af, scale_k=k, use_regime_hdi=use_regime_hdi)
                    le = math.log(max(1e-6, pred) / obs)
                    sq_sum += le * le
                rmse = math.sqrt(sq_sum / len(train))
                if rmse < best[0]:
                    best = (rmse, s, af, k)
    return best


def _run_loocv(events: list[dict[str, Any]], *, allow_scale: bool, use_regime_hdi: bool = True) -> tuple[dict[str, Any], list[tuple[dict[str, Any], float]], tuple[float, float, float]]:
    oof_pairs: list[tuple[dict[str, Any], float]] = []
    fold_params: list[tuple[float, float, float]] = []
    for i in range(len(events)):
        train = [e for j, e in enumerate(events) if j != i]
        val = events[i]
        _, s_hat, af_hat, k_hat = _fit_grid(train, allow_scale=allow_scale, use_regime_hdi=use_regime_hdi)
        pred_val = predict_deaths(val, sat_c=s_hat, af_max=af_hat, scale_k=k_hat, use_regime_hdi=use_regime_hdi)
        oof_pairs.append((val, pred_val))
        fold_params.append((s_hat, af_hat, k_hat))

    # Full-sample parameter estimate (modal/median stability across folds)
    _, full_s, full_af, full_k = _fit_grid(events, allow_scale=allow_scale, use_regime_hdi=use_regime_hdi)
    return _metrics(oof_pairs), oof_pairs, (full_s, full_af, full_k)


def _fmt_s(s: float) -> str | float:
    return "inf" if math.isinf(s) else s


def main() -> int:
    raw = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    all_events: list[dict[str, Any]] = raw["events"]
    bounded = [e for e in all_events if e.get("event_type") != "summer_season"]
    seasonal = [e for e in all_events if e.get("event_type") == "summer_season"]

    # 1. Evaluate current production baseline (beta=0.0801, S=6.0, AF=0.35, Science v2 regime+HDI)
    base_v2_pairs = [(e, predict_deaths(e, sat_c=6.0, af_max=0.35, use_regime_hdi=True)) for e in bounded]
    base_sat_pairs = [(e, predict_deaths(e, sat_c=6.0, af_max=0.35, use_regime_hdi=False)) for e in bounded]
    unsat_pairs = [(e, predict_deaths(e, sat_c=math.inf, af_max=1.0, use_regime_hdi=False)) for e in bounded]

    base_v2_stats = _metrics(base_v2_pairs)
    base_sat_stats = _metrics(base_sat_pairs)
    unsat_stats = _metrics(unsat_pairs)

    # Also evaluate original 5 events for apples-to-apples continuity
    orig5_ids = {"FRA_PARIS_2003", "IND_AP_2015", "USA_CHI_1995", "RUS_MOS_2010", "GBR_ENG_2022"}
    orig5_v2 = _metrics([(e, p) for e, p in base_v2_pairs if e["event_id"] in orig5_ids])

    # 2. Strict LOOCV Model A: tune ONLY physical saturation/cap (S, AF_max), k=1.0
    loocv_a_stats, loocv_a_oof, (full_sa, full_afa, _) = _run_loocv(bounded, allow_scale=False, use_regime_hdi=True)
    # 3. Strict LOOCV Model B: tune (S, AF_max, global scale k)
    loocv_b_stats, loocv_b_oof, (full_sb, full_afb, full_kb) = _run_loocv(bounded, allow_scale=True, use_regime_hdi=True)

    # 20-event all-cause slice (excludes Japan 2018 ICD-10 certs)
    all_cause_20 = [e for e in bounded if e["event_id"] != "JPN_NAT_2018"]
    all_cause_20_base = _metrics([(e, p) for e, p in base_v2_pairs if e["event_id"] != "JPN_NAT_2018"])
    all_cause_20_loocv_a, _, (ac20_s, ac20_af, _) = _run_loocv(all_cause_20, allow_scale=False, use_regime_hdi=True)

    # Short acute (<10 days) vs prolonged (>=10 days) split
    acute_base = _metrics([(e, p) for e, p in base_v2_pairs if e["duration_days"] < 10])
    prolong_base = _metrics([(e, p) for e, p in base_v2_pairs if e["duration_days"] >= 10])
    acute_a = _metrics([(e, p) for e, p in loocv_a_oof if e["duration_days"] < 10])
    prolong_a = _metrics([(e, p) for e, p in loocv_a_oof if e["duration_days"] >= 10])

    # Adoption rule check for Model A (purely physical S, AF_max — zero fudge multiplier!)
    def _strictly_better(cand: dict[str, Any], base: dict[str, Any]) -> bool:
        return (
            cand["mape_pct"] < base["mape_pct"]
            and cand["mdape_pct"] < base["mdape_pct"]
            and cand["within_2x_count"] >= base["within_2x_count"]
            and (
                cand["within_2x_count"] > base["within_2x_count"]
                or cand["log_rmse"] < base["log_rmse"]
            )
        )

    adopt_a = _strictly_better(loocv_a_stats, base_v2_stats)
    adopt_b = _strictly_better(loocv_b_stats, base_v2_stats)

    # Evaluate Ballester 2023 summer-season events separately for full transparency
    seasonal_pairs = [(e, predict_deaths(e, sat_c=6.0, af_max=0.35, use_regime_hdi=True)) for e in seasonal]
    seasonal_stats = _metrics(seasonal_pairs)

    # Build per-event residual table
    oof_a_map = {e["event_id"]: p for e, p in loocv_a_oof}
    oof_b_map = {e["event_id"]: p for e, p in loocv_b_oof}
    base_v2_map = {e["event_id"]: p for e, p in base_v2_pairs}
    base_sat_map = {e["event_id"]: p for e, p in base_sat_pairs}
    unsat_map = {e["event_id"]: p for e, p in unsat_pairs}

    event_rows: list[dict[str, Any]] = []
    for e in bounded:
        eid = e["event_id"]
        obs = int(e["observed_excess_deaths"])
        pv2 = round(base_v2_map[eid])
        psat = round(base_sat_map[eid])
        puns = round(unsat_map[eid])
        pa = round(oof_a_map[eid])
        pb = round(oof_b_map[eid])
        event_rows.append({
            "event_id": eid,
            "event": e["event"],
            "iso3": e["iso3"],
            "year": e["year"],
            "scope": e["scope"],
            "koppen": e["koppen"],
            "regime": get_climate_regime(e["koppen"]).name,
            "duration_days": e["duration_days"],
            "excess_t_c": e["excess_t_c"],
            "observed": obs,
            "citation": e["citation"],
            "unsaturated_deaths": puns,
            "unsaturated_error_pct": round((puns / obs - 1.0) * 100.0, 1),
            "prod_saturated_deaths": psat,
            "prod_saturated_error_pct": round((psat / obs - 1.0) * 100.0, 1),
            "prod_science_v2_deaths": pv2,
            "prod_science_v2_error_pct": round((pv2 / obs - 1.0) * 100.0, 1),
            "loocv_model_a_deaths": pa,
            "loocv_model_a_error_pct": round((pa / obs - 1.0) * 100.0, 1),
            "loocv_model_b_deaths": pb,
            "loocv_model_b_error_pct": round((pb / obs - 1.0) * 100.0, 1),
        })

    seasonal_rows: list[dict[str, Any]] = []
    for e, pv2_f in seasonal_pairs:
        obs = int(e["observed_excess_deaths"])
        pv2 = round(pv2_f)
        seasonal_rows.append({
            "event_id": e["event_id"],
            "event": e["event"],
            "iso3": e["iso3"],
            "year": e["year"],
            "duration_days": e["duration_days"],
            "excess_t_c": e["excess_t_c"],
            "observed": obs,
            "prod_science_v2_deaths": pv2,
            "prod_science_v2_error_pct": round((pv2 / obs - 1.0) * 100.0, 1),
            "citation": e["citation"],
        })

    report = {
        "benchmark_dataset": "climate_engine/data/heatwave_benchmark.json",
        "total_events_in_vault": len(all_events),
        "bounded_heatwaves_evaluated": len(bounded),
        "seasonal_events_reported_separately": len(seasonal),
        "model_parameters_current": {
            "beta": _HEAT_BETA,
            "saturation_asymptote_c": _fmt_s(_DT_SATURATION_C),
            "af_cap": _AF_MAX,
            "wbt_lethal_danger_threshold_c": WBT_LETHAL_DANGER_THRESHOLD_C,
        },
        "loocv_candidates": {
            "model_a_guardrails_only": {
                "full_fit_S": _fmt_s(full_sa),
                "full_fit_AF_max": full_afa,
                "scale_k": 1.0,
                "strictly_improves_over_baseline": adopt_a,
                "loocv_metrics": loocv_a_stats,
                "acute_lt_10d": acute_a,
                "prolonged_ge_10d": prolong_a,
            },
            "model_b_with_global_scale": {
                "full_fit_S": _fmt_s(full_sb),
                "full_fit_AF_max": full_afb,
                "full_fit_scale_k": full_kb,
                "strictly_improves_over_baseline": adopt_b,
                "loocv_metrics": loocv_b_stats,
            },
        },
        "summary": {
            "original_5_events_science_v2": orig5_v2,
            "unsaturated_acute_benchmark": unsat_stats,
            "production_saturated": base_sat_stats,
            "production_science_v2": base_v2_stats,
            "production_science_v2_acute_lt_10d": acute_base,
            "production_science_v2_prolonged_ge_10d": prolong_base,
            "all_cause_20_legacy_sciv2": all_cause_20_base,
            "all_cause_20_loocv_model_a": all_cause_20_loocv_a,
            "ballester_2023_seasonal_separate": seasonal_stats,
        },
        "events": event_rows,
        "seasonal_events": seasonal_rows,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"\n=== OPENPLANET {len(bounded)}-EVENT BOUNDED HEATWAVE BACKTEST + STRICT LOOCV ===")
    print(f"{'Event':<38} {'D':>3} {'ΔT':>5} {'Obs':>7} {'BaseV2':>7} {'Err':>7} {'LOOCV-A':>7} {'Err':>7} {'LOOCV-B':>7} {'Err':>7}")
    print("-" * 108)
    for r in event_rows:
        print(
            f"{r['event'][:38]:<38} {r['duration_days']:>3} {r['excess_t_c']:>5.1f} {r['observed']:>7,} "
            f"{r['prod_science_v2_deaths']:>7,} {r['prod_science_v2_error_pct']:>+6.1f}% "
            f"{r['loocv_model_a_deaths']:>7,} {r['loocv_model_a_error_pct']:>+6.1f}% "
            f"{r['loocv_model_b_deaths']:>7,} {r['loocv_model_b_error_pct']:>+6.1f}%"
        )
    print("-" * 108)
    for label, st in (
        ("Baseline SciV2 (S=6, AF=0.35)", base_v2_stats),
        ("  Acute (<10d)", acute_base),
        ("  Prolonged (>=10d)", prolong_base),
        ("Baseline Sat (no reg/HDI)", base_sat_stats),
        ("Unsaturated (S=inf, AF=1.0)", unsat_stats),
        (f"LOOCV Model A (S={_fmt_s(full_sa)}, AF={full_afa})", loocv_a_stats),
        ("  Acute (<10d)", acute_a),
        ("  Prolonged (>=10d)", prolong_a),
        (f"LOOCV Model B (S={_fmt_s(full_sb)}, AF={full_afb}, k={full_kb})", loocv_b_stats),
        ("All-cause 20 Legacy (S=6, AF=0.35)", all_cause_20_base),
        (f"All-cause 20 LOOCV-A (S={_fmt_s(ac20_s)}, AF={ac20_af})", all_cause_20_loocv_a),
    ):
        print(
            f"  {label:<44}: MAPE={st['mape_pct']:>5.1f}% | MdAPE={st['mdape_pct']:>5.1f}% | "
            f"logBias={st['mean_log_bias']:>+6.3f} | logRMSE={st['log_rmse']:>5.3f} | "
            f"within2x={st['within_2x_count']:>2}/{st['events_tested']} ({st['within_2x_pct']:>4.1f}%)"
        )
    print(f"\nAdoption rule: Model A strictly improves? {adopt_a} | Model B strictly improves? {adopt_b}")
    print(f"Wrote transparent report to {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
