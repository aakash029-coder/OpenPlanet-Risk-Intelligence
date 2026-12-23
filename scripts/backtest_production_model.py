#!/usr/bin/env python3
"""
scripts/backtest_production_model.py — Exact production-model historical heatwave backtest.

Evaluates the *exact* deployed OpenPlanet mortality physics:
  - Saturated Gasparrini (2017): ΔT_eff = 6.0 * (1 - exp(-ΔT / 6.0)), β = 0.0801, AF_cap = 0.35
  - OP-CVI geometric mean: (AC * Age * Health)^(1/3)
  - Science v2 regime acclimatization (`get_climate_regime(koppen)`)
  - Healthcare/HDI capacity modifier (`compute_healthcare_vuln_mult`) where UCDB HDI/osm is available
  - Unified survivability danger threshold (`WBT_LETHAL_DANGER_THRESHOLD_C = 31.0°C`)

Compares both:
  1. Unsaturated acute benchmark (`climate_engine.validation._core.gasparrini_deaths`)
  2. Production saturated model (no regime/HDI override vs full regime-adjusted)

Writes reproducible JSON output to `docs/production_backtest_report.json`.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from climate_engine.api.physics.mortality import (  # noqa: E402
    _AF_MAX,
    _HEAT_BETA,
    _gasparrini_mortality,
    _saturating_temp_excess,
)
from climate_engine.api.physics.wetbulb import WBT_LETHAL_DANGER_THRESHOLD_C  # noqa: E402
from climate_engine.science.climate_regimes import (  # noqa: E402
    compute_healthcare_vuln_mult,
    get_climate_regime,
)
from climate_engine.validation._core import gasparrini_deaths, op_cvi  # noqa: E402

REPORT_PATH = ROOT / "docs" / "production_backtest_report.json"

# Exact historical event parameters matching climate_engine/validation/*_backtest.py
# plus effective Köppen-Geiger class for Science v2 regime stratification.
EVENTS: list[dict[str, Any]] = [
    {
        "event": "Paris 2003 Heatwave (France)",
        "scope": "Île-de-France metropolitan region",
        "koppen": "Cfb",
        "population": 10_952_011,
        "death_rate": 9.1,
        "p95_baseline_c": 28.3,
        "tx5d_peak_c": 39.2,
        "hw_days": 9,
        "gdp_per_capita": 27_700,
        "physicians_per1k": 3.4,
        "median_age": 40.9,
        "hdi": 0.858,
        "hospitals_per_100k": None,
        "observed": 4_500,
        "source": "Hémon & Jougla (2003) InVS/INSEE",
    },
    {
        "event": "Andhra Pradesh 2015 Heatwave (India)",
        "scope": "Andhra Pradesh state",
        "koppen": "Aw",
        "population": 49_386_799,
        "death_rate": 7.3,
        "p95_baseline_c": 39.5,
        "tx5d_peak_c": 45.2,
        "hw_days": 12,
        "gdp_per_capita": 1_350,
        "physicians_per1k": 0.87,
        "median_age": 26.5,
        "hdi": 0.629,
        "hospitals_per_100k": None,
        "observed": 4_620,
        "source": "ICMR excess estimate (official NDMA: ~2,500)",
    },
    {
        "event": "Chicago 1995 Heatwave (USA)",
        "scope": "Cook County, Illinois",
        "koppen": "Dfa",
        "population": 5_105_067,
        "death_rate": 8.9,
        "p95_baseline_c": 31.5,
        "tx5d_peak_c": 37.5,
        "hw_days": 5,
        "gdp_per_capita": 32_000,
        "physicians_per1k": 2.7,
        "median_age": 32.2,
        "hdi": 0.880,
        "hospitals_per_100k": None,
        "observed": 739,
        "source": "Whitman et al. (1997) Am J Public Health 87(9):1515",
    },
    {
        "event": "Moscow 2010 Heatwave (Russia)",
        "scope": "Moscow city",
        "koppen": "Dfb",
        "population": 11_514_330,
        "death_rate": 14.2,
        "p95_baseline_c": 30.0,
        "tx5d_peak_c": 38.0,
        "hw_days": 44,
        "gdp_per_capita": 10_709,
        "physicians_per1k": 4.9,
        "median_age": 38.9,
        "hdi": 0.781,
        "hospitals_per_100k": None,
        "observed": 11_300,
        "source": "Revich & Shaposhnikov (2012) Eur J Epidemiol 27(2):137",
    },
    {
        "event": "England 2022 Heatwave (UK)",
        "scope": "England (national)",
        "koppen": "Cfb",
        "population": 56_537_173,
        "death_rate": 11.4,
        "p95_baseline_c": 27.0,
        "tx5d_peak_c": 34.0,
        "hw_days": 5,
        "gdp_per_capita": 45_000,
        "physicians_per1k": 3.2,
        "median_age": 40.5,
        "hdi": 0.940,
        "hospitals_per_100k": None,
        "observed": 3_271,
        "source": "UKHSA (2022) Technical Report: Heat Mortality Jul 2022",
    },
]


def _summary_stats(rows: list[dict[str, Any]], err_key: str, deaths_key: str) -> dict[str, Any]:
    abs_pct_errors = [abs(r[err_key]) for r in rows]
    signed_pct_errors = [r[err_key] for r in rows]
    abs_death_errors = [r[deaths_key] - r["observed"] for r in rows]
    within_2x = sum(1 for r in rows if -50.0 <= r[err_key] <= 100.0)
    within_30pct = sum(1 for r in rows if abs(r[err_key]) <= 30.0)
    return {
        "events_tested": len(rows),
        "mape_pct": round(sum(abs_pct_errors) / len(rows), 1),
        "mean_bias_pct": round(sum(signed_pct_errors) / len(rows), 1),
        "mae_deaths": round(sum(abs(d) for d in abs_death_errors) / len(rows), 1),
        "mean_bias_deaths": round(sum(abs_death_errors) / len(rows), 1),
        "within_2x_count": within_2x,
        "within_30pct_count": within_30pct,
    }


def main() -> None:
    results: list[dict[str, Any]] = []
    for ev in EVENTS:
        dt = round(ev["tx5d_peak_c"] - ev["p95_baseline_c"], 2)
        dt_eff = round(_saturating_temp_excess(dt), 4)
        base_v = op_cvi(ev["gdp_per_capita"], ev["median_age"], ev["physicians_per1k"])
        regime = get_climate_regime(ev["koppen"])
        hc_mult = compute_healthcare_vuln_mult(ev["hospitals_per_100k"], ev["hdi"])
        eff_v = round(base_v * regime.mort_acclim_mult * hc_mult, 4)

        unsat = gasparrini_deaths(ev["population"], ev["death_rate"], dt, ev["hw_days"], base_v)
        prod_sat = _gasparrini_mortality(ev["population"], ev["death_rate"], dt, ev["hw_days"], base_v)
        prod_v2 = _gasparrini_mortality(ev["population"], ev["death_rate"], dt, ev["hw_days"], eff_v)

        obs = ev["observed"]
        results.append({
            "event": ev["event"],
            "scope": ev["scope"],
            "koppen": ev["koppen"],
            "regime": regime.name,
            "duration_days": ev["hw_days"],
            "temp_excess_c": dt,
            "temp_excess_effective_c": dt_eff,
            "op_cvi": base_v,
            "regime_acclim_mult": regime.mort_acclim_mult,
            "hdi_capacity_mult": round(hc_mult, 4),
            "eff_vulnerability": eff_v,
            "observed": obs,
            "source": ev["source"],
            "unsaturated_deaths": unsat["deaths"],
            "unsaturated_error_pct": round((unsat["deaths"] / obs - 1.0) * 100.0, 1),
            "prod_saturated_deaths": prod_sat,
            "prod_saturated_error_pct": round((prod_sat / obs - 1.0) * 100.0, 1),
            "prod_science_v2_deaths": prod_v2,
            "prod_science_v2_error_pct": round((prod_v2 / obs - 1.0) * 100.0, 1),
        })

    report = {
        "model_parameters": {
            "beta": _HEAT_BETA,
            "saturation_asymptote_c": 6.0,
            "af_cap": _AF_MAX,
            "wbt_lethal_danger_threshold_c": WBT_LETHAL_DANGER_THRESHOLD_C,
        },
        "summary": {
            "unsaturated_acute_benchmark": _summary_stats(results, "unsaturated_error_pct", "unsaturated_deaths"),
            "production_saturated": _summary_stats(results, "prod_saturated_error_pct", "prod_saturated_deaths"),
            "production_science_v2": _summary_stats(results, "prod_science_v2_error_pct", "prod_science_v2_deaths"),
        },
        "events": results,
    }

    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("=== OPENPLANET PRODUCTION MODEL HISTORICAL BACKTEST ===")
    print(f"{'Event':<36} {'Days':>4} {'Obs':>7} {'Unsat':>7} {'Err':>7} {'Sat':>7} {'Err':>7} {'SciV2':>7} {'Err':>7}")
    print("-" * 100)
    for r in results:
        print(
            f"{r['event']:<36} {r['duration_days']:>4}d {r['observed']:>7,} "
            f"{r['unsaturated_deaths']:>7,} {r['unsaturated_error_pct']:>+6.1f}% "
            f"{r['prod_saturated_deaths']:>7,} {r['prod_saturated_error_pct']:>+6.1f}% "
            f"{r['prod_science_v2_deaths']:>7,} {r['prod_science_v2_error_pct']:>+6.1f}%"
        )
    print("-" * 100)
    for key, st in report["summary"].items():
        print(
            f"  {key:<28}: MAPE={st['mape_pct']:.1f}% | Bias={st['mean_bias_pct']:+.1f}% | "
            f"MAE={st['mae_deaths']:.1f} deaths | within_2x={st['within_2x_count']}/{st['events_tested']}"
        )
    print(f"Wrote reproducible report: {REPORT_PATH}")


if __name__ == "__main__":
    main()
