/**
 * export/sheetHelpers.ts — Shared helpers, types, and backend-aligned derived values
 * for all Excel sheet builders.
 *
 * Phase 1 single-source-of-truth contract:
 * - Consumes backend API values directly (zero hardcoded death_rate=7.7, zero
 *   mean_temp = peak_tx5d - 8, zero 0.08 post-hoc severity scalar, zero legacy
 *   ILO 0.40 * 0.20 fraction, zero unsaturated Gasparrini recomputation).
 * - If a caller omits precomputed mitigated_* values while canopy_pct/albedo_pct > 0,
 *   delegates to the canonical parity-locked computeMitigatedImpacts() helper.
 */

import type { ExcelExportData } from '../ExcelExport';
import { computeMitigatedImpacts } from '../../lib/adaptationPhysics';

// ── Formula cell helper ───────────────────────────────────────────────
export function F(formula: string, fallback: number | string, fmt?: string) {
  const type = typeof fallback === 'string' ? 's' : 'n';
  const cell: { t: string; f: string; v: number | string; z?: string } = {
    t: type,
    f: formula,
    v: fallback,
  };
  if (fmt && type === 'n') cell.z = fmt;
  return cell;
}

// ── Number cell helper ────────────────────────────────────────────────
export function N(value: number | string, fmt?: string) {
  const type = typeof value === 'string' ? 's' : 'n';
  const cell: { t: string; v: number | string; z?: string } = { t: type, v: value };
  if (fmt && type === 'n') cell.z = fmt;
  return cell;
}

// ── Formats ───────────────────────────────────────────────────────────
export const FMT = {
  int:  '#,##0',
  dec2: '0.00',
  dec6: '0.000000',
  usd:  '"$"#,##0',
  pct:  '0.0"%"',
};

// ── Snap near-zero floating point deltas to 0 (no "-0.0" / "Saved -0") ─
export function snapDelta(value: number, threshold = 0.05): number {
  if (!Number.isFinite(value)) return 0;
  return Math.abs(value) < threshold ? 0 : value;
}

// ── Calibration — guards non-finite values without silently capping valid numbers
export function calibrateMetric(
  value: number,
  metricType: 'deaths' | 'loss' | 'heatwave' | 'temp',
): number {
  if (!Number.isFinite(value)) return 0;
  if (metricType === 'temp') return Math.min(Math.max(value, -50), 60);
  if (metricType === 'heatwave') return Math.min(Math.max(value, 0), 365);
  if (metricType === 'deaths') return Math.max(Math.round(value), 0);
  if (metricType === 'loss') return Math.max(value, 0);
  return value;
}

// ── Derived calc type ─────────────────────────────────────────────────
export type DerivedCalc = ReturnType<typeof derive>;

// ── Backend-aligned derivations (zero legacy silent substitutes) ───────
export function derive(d: ExcelExportData) {
  const beta = 0.0801;
  const tOpt = 13.04;
  const burkeBeta2 = 0.000487;
  const asymptote = Number.POSITIVE_INFINITY;
  const afCap = 0.65;

  const heatwave_days = calibrateMetric(d.heatwave_days ?? 0, 'heatwave');
  const heatwave_days_exact =
    typeof d.heatwave_days_exact === 'number' && Number.isFinite(d.heatwave_days_exact)
      ? calibrateMetric(d.heatwave_days_exact, 'heatwave')
      : heatwave_days;
  const peak_tx5d_c = calibrateMetric(d.peak_tx5d_c ?? 0, 'temp');
  const peak_txx_c = calibrateMetric(d.peak_txx_c ?? peak_tx5d_c, 'temp');
  const era5_p95_c = calibrateMetric(d.era5_p95_c ?? 0, 'temp');
  const era5_humidity = Number.isFinite(d.era5_humidity_p95)
    ? Math.max(0, Math.min(d.era5_humidity_p95, 100))
    : 0;
  const mean_temp_c =
    d.mean_temp_c != null && Number.isFinite(d.mean_temp_c) ? d.mean_temp_c : 0;

  const population = Math.max(0, Number.isFinite(d.population) ? d.population : 0);
  const gdp_usd = Math.max(0, Number.isFinite(d.gdp_usd) ? d.gdp_usd : 0);
  const death_rate =
    d.death_rate != null && Number.isFinite(d.death_rate) && d.death_rate > 0
      ? Math.min(d.death_rate, 50)
      : null;
  const vulnerability =
    Number.isFinite(d.vulnerability) && d.vulnerability > 0
      ? Math.max(0.1, Math.min(d.vulnerability, 5.0))
      : 1.0;
  const canopy_pct = Math.max(0, Math.min(d.canopy_pct || 0, 100));
  const albedo_pct = Math.max(0, Math.min(d.albedo_pct || 0, 100));

  // Diagnostic Gasparrini (2017) LOOCV-calibrated (unsaturated ΔT, AF_max = 0.65) matching backend mortality.py
  const rawExcess = Math.max(0, peak_tx5d_c - era5_p95_c);
  const tempExcess = rawExcess;
  const effExcess = rawExcess;
  const rr = Math.exp(beta * effExcess);
  const af = Math.min(afCap, (rr - 1) / rr);
  const hwFrac = Math.min(heatwave_days / 365, 1);

  // Diagnostic Burke, Hsiang & Miguel (2015) incremental annual warming growth-rate drag
  // (reference only — backend hybrid governs; Burke 2018 cited for mitigation context)
  const era5BaseValid =
    Number.isFinite(d.era5_baseline_c) && !(d.era5_baseline_c === 0 && mean_temp_c > 15);
  const projExcessB = Math.max(0, mean_temp_c - tOpt);
  const baseExcessB = era5BaseValid ? Math.max(0, d.era5_baseline_c - tOpt) : 0;
  const burkePen = era5BaseValid
    ? burkeBeta2 * Math.max(0, projExcessB * projExcessB - baseExcessB * baseExcessB)
    : burkeBeta2 * projExcessB * projExcessB;

  // Canonical backend outputs — consumed verbatim (no recomputation override)
  const attributable_deaths = calibrateMetric(d.attributable_deaths ?? 0, 'deaths');
  const economic_decay_usd = calibrateMetric(d.economic_decay_usd ?? 0, 'loss');
  const wbt = Number.isFinite(d.wbt_c) ? Math.min(Math.max(d.wbt_c, -50), 35.0) : 0;

  // Live Excel formula inputs matching backend economics.py regime AC shielding
  const gdpPcExcel = population > 0 ? gdp_usd / population : 12000;
  const kLow = (d.koppen_class ?? '').trim().toLowerCase();
  const acMaxExcel = kLow.startsWith('b')
    ? 0.72
    : kLow.startsWith('a')
      ? 0.58
      : ['cfa', 'cwa', 'csa', 'cwb'].includes(kLow)
        ? 0.65
        : ['dfc', 'dfd', 'dsc', 'dsd', 'dwc', 'dwd', 'et', 'ef', 'cwc'].includes(kLow)
          ? 0.30
          : 0.45;
  const acMidExcel = kLow.startsWith('b')
    ? 18000
    : kLow.startsWith('a')
      ? 22000
      : ['cfa', 'cwa', 'csa', 'cwb'].includes(kLow)
        ? 20000
        : ['dfc', 'dfd', 'dsc', 'dsd', 'dwc', 'dwd', 'et', 'ef', 'cwc'].includes(kLow)
          ? 40000
          : 35000;
  const acShieldExcel = Number((acMaxExcel / (1 + Math.pow(acMidExcel / Math.max(500, gdpPcExcel), 1.8))).toFixed(6));
  const normalShareExcel = (Math.max(0, 365 - heatwave_days_exact) / 365) * gdp_usd;
  const lMacroExcel = normalShareExcel * burkePen * (1 - 0.65 * acShieldExcel);
  // Solve L_acute from blended total: total = max(M,A) + 0.35*min(M,A) when no floor dominates
  const lAcuteExcel = Math.max(
    0,
    economic_decay_usd > lMacroExcel * 1.35
      ? economic_decay_usd - 0.35 * lMacroExcel
      : (economic_decay_usd - lMacroExcel) / 0.35,
  );

  // Mitigated outputs: prefer explicit backend/tab values; otherwise canonical TS physics helper
  const hasMitigation = canopy_pct > 0 || albedo_pct > 0;
  const needsFallback =
    hasMitigation &&
    (d.mitigated_deaths == null ||
      d.mitigated_loss_usd == null ||
      d.mitigated_temp_c == null ||
      d.mitigated_hw_days == null);

  const fallbackMit = needsFallback
    ? computeMitigatedImpacts({
        canopy: canopy_pct,
        albedo: albedo_pct,
        canopyMax: d.canopy_max_c ?? 1.2,
        albedoMax: d.albedo_max_c ?? 0.8,
        lat: d.lat ?? 0,
        koppen: d.koppen_class,
        rhP95: era5_humidity || undefined,
        baseWbtEff: d.wbt_efficiency,
        baseTxx: peak_txx_c,
        baseTx5d: peak_tx5d_c,
        baseTmean: mean_temp_c,
        baseEra5Mean: era5BaseValid ? d.era5_baseline_c : undefined,
        baseP95: era5_p95_c,
        baseHwDays: heatwave_days_exact,
        baseWbt: wbt,
        baseDeaths: attributable_deaths,
        baseLossUsd: economic_decay_usd,
        gdpUsd: gdp_usd,
        population,
        builtUpPct: d.built_up_pct ?? null,
      })
    : null;

  const coolingC = Number.isFinite(d.cooling_c)
    ? (d.cooling_c as number)
    : fallbackMit
      ? fallbackMit.cooling
      : 0;
  const effectTemp = calibrateMetric(
    Number.isFinite(d.mitigated_temp_c)
      ? (d.mitigated_temp_c as number)
      : fallbackMit
        ? fallbackMit.mitTx5d
        : peak_tx5d_c,
    'temp',
  );
  const effectHW = calibrateMetric(
    Number.isFinite(d.mitigated_hw_days)
      ? (d.mitigated_hw_days as number)
      : fallbackMit
        ? Math.round(fallbackMit.mitHwDays)
        : heatwave_days,
    'heatwave',
  );
  const mitDeaths = calibrateMetric(
    Number.isFinite(d.mitigated_deaths)
      ? (d.mitigated_deaths as number)
      : fallbackMit
        ? fallbackMit.mitDeaths
        : attributable_deaths,
    'deaths',
  );
  const mitLoss = calibrateMetric(
    Number.isFinite(d.mitigated_loss_usd)
      ? (d.mitigated_loss_usd as number)
      : fallbackMit
        ? fallbackMit.mitLossUsd
        : economic_decay_usd,
    'loss',
  );
  const mitWbt = Number.isFinite(d.mitigated_wbt_c)
    ? Math.min(Math.max(d.mitigated_wbt_c as number, -50), 35.0)
    : fallbackMit
      ? fallbackMit.mitWbt
      : wbt;

  const savedDeaths = Math.max(0, attributable_deaths - mitDeaths);
  const savedLoss = snapDelta(Math.max(0, economic_decay_usd - mitLoss), 1);

  return {
    beta,
    tOpt,
    asymptote,
    afCap,
    tempExcess,
    effExcess,
    rr,
    af,
    hwFrac,
    burkePen,
    acShieldExcel,
    lAcuteExcel,
    coolingC: snapDelta(coolingC, 0.005),
    effectTemp,
    effectHW,
    mitDeaths,
    savedDeaths,
    mitLoss,
    savedLoss,
    mitWbt,
    attributable_deaths,
    economic_decay_usd,
    wbt,
    heatwave_days,
    heatwave_days_exact,
    peak_tx5d_c,
    peak_txx_c,
    era5_p95_c,
    era5_humidity,
    mean_temp_c,
    population,
    gdp_usd,
    death_rate,
    vulnerability,
    canopy_pct,
    albedo_pct,
    era5_baseline_c: Number.isFinite(d.era5_baseline_c) ? d.era5_baseline_c : 0,
    deltaDeaths: mitDeaths - attributable_deaths,
    deltaLoss: snapDelta(mitLoss - economic_decay_usd, 1),
    deltaTemp: snapDelta(effectTemp - peak_tx5d_c, 0.05),
    deltaHW: snapDelta(effectHW - heatwave_days, 0.5),
  };
}
