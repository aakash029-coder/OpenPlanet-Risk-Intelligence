/**
 * export/projectionSheet.ts — "Control Panel" sheet builder for the Excel audit model.
 * All baseline and mitigated outputs consume backend/canonical physics values verbatim
 * (zero legacy 0.08 post-hoc severity scalar).
 */

import type { ExcelExportData } from '../ExcelExport';
import { N, F, FMT, type DerivedCalc } from './sheetHelpers';

export function buildControlPanel(d: ExcelExportData, calc: DerivedCalc): (string | number | object)[][] {
  const isCube = String(d.cmip6_source ?? '').startsWith('openplanet_cube_');
  const era5Src = isCube ? "ERA5 2011–2020 (offline cube)" : "Open-Meteo ERA5 Archive 2011–2020";
  const cmipSrc = isCube ? "NEX-GDDP-CMIP6 v2.0 (12-model cube)" : "Open-Meteo CMIP6 (7-model fallback)";
  const hasDeathBand = typeof d.deaths_low === 'number' && typeof d.deaths_high === 'number';
  const hasEconBand = typeof d.econ_loss_low === 'number' && typeof d.econ_loss_high === 'number';
  const dLo = hasDeathBand ? Math.round(d.deaths_low as number) : Math.round(calc.attributable_deaths * 0.85);
  const dHi = hasDeathBand ? Math.round(d.deaths_high as number) : Math.round(calc.attributable_deaths * 1.15);
  const eLo = hasEconBand ? (d.econ_loss_low as number) : calc.economic_decay_usd * 0.92;
  const eHi = hasEconBand ? (d.econ_loss_high as number) : calc.economic_decay_usd * 1.08;
  const fmtUsdInt = (v: number) => `$${Math.round(v).toLocaleString('en-US')}`;
  const dBandCached = `${dLo.toLocaleString('en-US')} — ${dHi.toLocaleString('en-US')}`;
  const eBandCached = `${fmtUsdInt(eLo)} — ${fmtUsdInt(eHi)}`;
  const hwDeltaCached = calc.canopy_pct === 0 && calc.albedo_pct === 0 ? 0 : calc.deltaHW;
  const hwMitCached = calc.canopy_pct === 0 && calc.albedo_pct === 0 ? calc.heatwave_days_exact : calc.effectHW;

  return [
    ["OPENPLANET RISK INTELLIGENCE — FINANCIAL AUDIT MODEL", "", "", "", ""],
    [`City: ${d.city_name}  |  Scenario: ${d.ssp}  |  Target Year: ${d.target_year}  |  Generated: ${new Date().toLocaleDateString()}`, "", "", "", ""],
    ["", "", "", "", ""],
    ["Inputs and outputs below mirror OpenPlanet's canonical backend compute_city_projection() response verbatim.", "", "", "", ""],
    ["Core Engine tab documents every peer-reviewed equation and calibrated assumption behind each number.", "", "", "", ""],
    ["", "", "", "", ""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "", "", "", ""],
    ["CANONICAL MODEL INPUTS (FROM BACKEND API)", "", "", "", ""],
    ["Parameter", "Value", "Unit", "Data Source", "Notes"],
    ["Heatwave Days (>P95)", N(calc.heatwave_days_exact, FMT.dec2), "days/yr", `CMIP6 · ${d.cmip6_source}`, "Days exceeding ERA5 2011–2020 P95 (exact)"],
    ["Peak Temperature (Tx5d)", N(calc.peak_tx5d_c, FMT.dec2), "°C", cmipSrc, "WMO Tx5d — hottest 5-day block"],
    ["ERA5 P95 Baseline", N(calc.era5_p95_c, FMT.dec2), "°C", era5Src, "Local 95th-percentile threshold"],
    ["Population", N(calc.population, FMT.int), "persons", "GHS-UCDB R2024A", "Urban centre population"],
    ["City GDP", N(calc.gdp_usd, FMT.usd), "USD/yr", "GHS-UCDB R2024A 2020 PPP × (WB Nominal / 2020 PPP ratio)", "Estimated metro GDP"],
    ["Base Death Rate", calc.death_rate != null ? N(calc.death_rate, FMT.dec2) : N("N/A"), "per 1,000/yr", "World Bank SP.DYN.CDRT.IN / UN WPP", "Country crude death rate (no silent substitute)"],
    ["Vulnerability (V)", N(calc.vulnerability, FMT.dec2), "multiplier", "Backend mortality.py (acclim × healthcare)", "Includes regime & HDI capacity terms"],
    ["ERA5 Humidity P95", N(calc.era5_humidity, FMT.dec2), "%", era5Src, "Context P95 RH (not paired raw with Tx5d)"],
    ["Canopy Offset %", N(calc.canopy_pct, FMT.dec2), "%", "Bowler et al. (2010)", "Active canopy slider increase"],
    ["Cool Roof Offset %", N(calc.albedo_pct, FMT.dec2), "%", "Santamouris (2015)", "Active roof albedo slider increase"],
    ["", "", "", "", ""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "", "", "", ""],
    ["BASELINE OUTPUTS — EXACT BACKEND VALUES", "", "", "", ""],
    ["Metric", "Baseline Value", "Unit", "Source (Core Engine)", hasDeathBand || hasEconBand ? "CMIP6 P10–P90 Spread" : "Assumed Uncertainty Band"],
    ["Attributable Deaths", F("'Core Engine'!B21", calc.attributable_deaths, FMT.int), "lives/yr", "Core Engine B21 — Gasparrini (2017)", F("TEXT('Core Engine'!B22,\"#,##0\")&\" — \"&TEXT('Core Engine'!B23,\"#,##0\")", dBandCached)],
    ["Economic Loss", F("'Core Engine'!B31", calc.economic_decay_usd, FMT.usd), "USD/yr", "Core Engine B31 — Burke + WBGT hybrid", F("TEXT('Core Engine'!B32,\"$#,##0\")&\" — \"&TEXT('Core Engine'!B33,\"$#,##0\")", eBandCached)],
    ["Wet-Bulb Temperature", F("'Core Engine'!B39", calc.wbt, FMT.dec2), "°C", "Core Engine B39 — ERA5 WBT + CMIP6 ΔWBT", "Capped at 35°C — Sherwood & Huber (2010)"],
    ["Peak Temperature (Tx5d)", F("B11", calc.peak_tx5d_c, FMT.dec2), "°C", `Control Panel B11 — ${cmipSrc}`, "WMO Tx5d index"],
    ["Annual Heatwave Days", F("B10", calc.heatwave_days_exact, FMT.dec2), "days/yr", isCube ? "Control Panel B10 — 12-model NEX-GDDP v2.0" : "Control Panel B10 — 7-model CMIP6 fallback", "Days above ERA5 2011–2020 P95"],
    ["", "", "", "", ""],
    ["━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━", "", "", "", ""],
    ["MITIGATION SCENARIO — PHYSICS-INPUT RE-EVALUATION", "", "", "", ""],
    ["Metric", "Baseline", "With Mitigation", "Change (Mitigated − Base)", "Methodology"],
    ["Attributable Deaths", F("'Core Engine'!B21", calc.attributable_deaths, FMT.int), N(calc.mitDeaths, FMT.int), F("C33-B33", calc.deltaDeaths, FMT.int), "Re-evaluated Gasparrini on cooled inputs"],
    ["Economic Loss", F("'Core Engine'!B31", calc.economic_decay_usd, FMT.usd), N(calc.mitLoss, FMT.usd), F("C34-B34", calc.deltaLoss, FMT.usd), "Re-evaluated Burke + WBGT on cooled inputs"],
    ["Peak Temperature (Tx5d)", F("B11", calc.peak_tx5d_c, FMT.dec2), N(calc.effectTemp, FMT.dec2), F("C35-B35", calc.deltaTemp, FMT.dec2), "Dry-bulb cooling ΔT applied to inputs"],
    ["Heatwave Days (>P95)", F("B10", calc.heatwave_days_exact, FMT.dec2), N(hwMitCached, FMT.dec2), F("C36-B36", hwDeltaCached, FMT.dec2), "HW reduction = cooling_C × 3.5 days/°C (assumed)"],
    ["Wet-Bulb Temperature", F("'Core Engine'!B39", calc.wbt, FMT.dec2), N(calc.mitWbt, FMT.dec2), F("C37-B37", Number((calc.mitWbt - calc.wbt).toFixed(2)), FMT.dec2), "Biome-attenuated ΔWBT"],
    ["Dry-Bulb Cooling (°C)", N(0, FMT.dec2), N(calc.coolingC, FMT.dec2), F("C38-B38", calc.coolingC, FMT.dec2), "Biome-scaled Bowler + Santamouris"],
    ["Lives Saved", N(0, FMT.int), F("MAX(0, B33-C33)", calc.savedDeaths, FMT.int), F("C39", calc.savedDeaths, FMT.int), "Unmitigated − Mitigated deaths/yr"],
    ["GDP Protected", N(0, FMT.usd), F("MAX(0, B34-C34)", calc.savedLoss, FMT.usd), F("C40", calc.savedLoss, FMT.usd), "Unmitigated − Mitigated direct loss/yr"],
    ["", "", "", "", ""],
    ["NOTE: Legacy post-hoc 0.08 severity scalar removed in Phase 1. All mitigated outputs match the live dashboard & backend.", "", "", "", ""],
  ];
}
