/**
 * export/summarySheet.ts — "README" sheet builder for the Excel audit model.
 */

import type { ExcelExportData } from '../ExcelExport';
import type { DerivedCalc } from './sheetHelpers';

function fmtUsdShort(v: number): string {
  if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
  return `$${Math.round(v)}`;
}

export function buildReadme(d: ExcelExportData, calc: DerivedCalc): (string | number)[][] {
  const isCube = String(d.cmip6_source ?? '').startsWith('openplanet_cube_');
  const lineageLabel = isCube ? 'offline_cube_v2' : (d.data_lineage ?? 'empirical_api');
  return [
    ["╔══════════════════════════════════════════════════════════════════════╗"],
    ["║        OPENPLANET RISK INTELLIGENCE — FINANCIAL AUDIT MODEL          ║"],
    ["║                    Backend-Synced Climate Risk Output                ║"],
    ["╚══════════════════════════════════════════════════════════════════════╝"],
    [""],
    ["CITY", d.city_name],
    [
      "COORDINATES",
      `${Math.abs(d.lat || 0).toFixed(4)}°${(d.lat || 0) >= 0 ? 'N' : 'S'}, ${Math.abs(d.lng || 0).toFixed(4)}°${(d.lng || 0) >= 0 ? 'E' : 'W'}`,
    ],
    ["SCENARIO", d.ssp],
    ["TARGET YEAR", d.target_year],
    ["DATA LINEAGE", lineageLabel],
    ["GENERATED", new Date().toLocaleString()],
    [""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    ["HOW TO USE THIS MODEL"],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    [""],
    ["STEP 1", "Review the 'Control Panel' tab for exact API inputs and baseline/mitigated parity outputs"],
    ["STEP 2", "Inspect the 'Core Engine' tab for exact Gasparrini, Burke/WBGT, and WBT intermediate values"],
    ["STEP 3", "Check 'Constants & Provenance' for peer-reviewed citations vs calibrated assumptions"],
    ["NOTE", "Core outputs are locked verbatim to OpenPlanet's canonical backend compute_city_projection()"],
    [""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    ["SHEET GUIDE"],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    [""],
    ["README", "This sheet — model guide, city metadata, and headline API summary"],
    ["Control Panel", "Backend inputs, baseline outputs, and physics-input mitigation summary"],
    ["Core Engine", "Model breakdown — unsaturated Gasparrini (S = ∞, 20-event LOOCV) + Burke/WBGT + ERA5/Stull WBT"],
    ["Constants & Provenance", "Scientific constants, calibrated assumptions, API sources, citations"],
    [""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    ["MODELS USED"],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    [""],
    ["MORTALITY", "Gasparrini et al. (2017), Lancet Planetary Health — β = 0.0801 (LOOCV S = ∞, 65% AF cap)"],
    ["ECONOMICS", "Burke et al. (2015) incremental Δg (Nature 527) + Dunne (2013)/Kjellstrom (2018)/Parsons (2022) WBGT labor loss"],
    ["WET-BULB", "ERA5 co-occurring daily-max WBT P95 (Stull 2011) + CMIP6 ΔWBT, capped at 35°C (Sherwood & Huber 2010)"],
    ["CANOPY", "Bowler et al. (2010) — scaled by biome ceiling and active feasibility cap"],
    ["COOL ROOFS", "Santamouris (2015) — scaled by biome ceiling and paintable roof fraction cap"],
    ["CLIMATE", `${String(d.cmip6_source ?? '').startsWith('openplanet_cube_') ? '12-model NASA NEX-GDDP-CMIP6 v2.0 offline cube' : '7-model CMIP6 HighResMIP fallback via Open-Meteo'} — ${d.cmip6_source}`],
    [""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    ["KEY RESULTS SUMMARY (MATCHES LIVE API)"],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    [""],
    ["Attributable Deaths (baseline)", calc.attributable_deaths.toLocaleString(), "lives/yr", "Gasparrini (2017)"],
    ["Attributable Deaths (mitigated)", calc.mitDeaths.toLocaleString(), "lives/yr", "Physics-input mitigation"],
    ["Lives Saved", calc.savedDeaths.toLocaleString(), "lives/yr", "Baseline − mitigated deaths"],
    ["Economic Loss (baseline)", fmtUsdShort(calc.economic_decay_usd), "USD/yr", d.loss_label ?? "Burke (2015) Δg + WBGT labor"],
    ["Economic Loss (mitigated)", fmtUsdShort(calc.mitLoss), "USD/yr", "Physics-input mitigation"],
    ["GDP Protected", fmtUsdShort(calc.savedLoss), "USD/yr", "Baseline − mitigated direct loss"],
    ["Dry-Bulb Cooling ΔT", `${calc.coolingC.toFixed(2)}°C`, "", "Active canopy + albedo sliders"],
    ["Peak Temperature (Tx5d)", `${calc.peak_tx5d_c.toFixed(1)}°C`, "", isCube ? "12-model NEX-GDDP-CMIP6 v2.0 cube" : "Open-Meteo CMIP6 (fallback)"],
    ["Annual Heatwave Days (>P95)", `${calc.heatwave_days.toFixed(0)} days`, "", String(d.cmip6_source ?? '').startsWith('openplanet_cube_') ? "12-model NEX-GDDP-CMIP6 v2.0" : "7-model CMIP6 fallback"],
    ["Wet-Bulb Temperature", `${calc.wbt.toFixed(1)}°C`, "", "ERA5 WBT + CMIP6 ΔWBT"],
    [""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    ["LEGAL DISCLAIMER"],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"],
    [""],
    ["⚠ All outputs are research-grade estimates for analytical and educational purposes only."],
    ["⚠ Not investment advice. Not a financial instrument. Not a forecast."],
    ["⚠ Primary ranges propagate CMIP6 P10–P90 spread (12-model NEX-GDDP-CMIP6 v2.0 cube; 7-model HighResMIP fallback)."],
    ["⚠ City GDP derived from GHS-UCDB R2024A 2020 PPP × (WB Nominal / 2020 PPP ratio)."],
    ["⚠ CMIP6 projections are capped at 2050 (no post-2050 extrapolation)."],
  ];
}
