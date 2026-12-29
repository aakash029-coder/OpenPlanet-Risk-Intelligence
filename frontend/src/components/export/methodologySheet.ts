/**
 * export/methodologySheet.ts — "Core Engine" sheet builder for the Excel audit model.
 * Mirrors OpenPlanet's canonical backend outputs verbatim (zero legacy ILO 0.40*0.20
 * fraction, zero peak_tx5d - 8 fallback, zero unsaturated Gasparrini overwrite).
 */

import type { ExcelExportData } from '../ExcelExport';
import { N, F, FMT, type DerivedCalc } from './sheetHelpers';

export function buildCoreEngine(d: ExcelExportData, calc: DerivedCalc): (string | number | object)[][] {
  const rows: (string | number | object)[][] = [];
  const push = (row: (string | number | object)[]) => rows.push(row);
  const blank = () => rows.push(["", "", "", "", ""]);

  push(["OPENPLANET CORE ENGINE — Canonical Model Breakdown", "", "", "", ""]);
  push([`City: ${d.city_name}  |  Year: ${d.target_year}  |  SSP: ${d.ssp}  |  Source: ${d.cmip6_source}`, "", "", "", ""]);
  blank();

  const isCube = String(d.cmip6_source ?? '').startsWith('openplanet_cube_');
  const era5Src = isCube ? "ERA5 2011–2020 (offline cube)" : "Open-Meteo ERA5 2011–2020";
  const hasDeathBand = typeof d.deaths_low === 'number' && typeof d.deaths_high === 'number';
  const hasEconBand = typeof d.econ_loss_low === 'number' && typeof d.econ_loss_high === 'number';
  const dLo = hasDeathBand ? Math.round(d.deaths_low as number) : Math.round(calc.attributable_deaths * 0.85);
  const dHi = hasDeathBand ? Math.round(d.deaths_high as number) : Math.round(calc.attributable_deaths * 1.15);
  const eLo = hasEconBand ? (d.econ_loss_low as number) : calc.economic_decay_usd * 0.92;
  const eHi = hasEconBand ? (d.econ_loss_high as number) : calc.economic_decay_usd * 1.08;
  const dBandNote = hasDeathBand ? "CMIP6 P10–P90 inter-model bound" : "Assumed ±15% fallback screening band";
  const eBandNote = hasEconBand ? "CMIP6 P10–P90 inter-model bound" : "Assumed ±8% fallback screening band";

  push(["[ A ] CLIMATE DATA INPUTS", "Value", "Unit", "Formula / Link", "Source"]);
  push(["  ERA5 P95 Threshold", F("'Control Panel'!B12", calc.era5_p95_c, FMT.dec2), "°C", "='Control Panel'!B12", era5Src]);
  push(["  ERA5 Annual Mean", N(calc.era5_baseline_c, FMT.dec2), "°C", "Backend baseline", era5Src]);
  push(["  CMIP6 Peak Tx5d", F("'Control Panel'!B11", calc.peak_tx5d_c, FMT.dec2), "°C", "='Control Panel'!B11", d.cmip6_source]);
  push(["  CMIP6 Heatwave Days", F("'Control Panel'!B10", calc.heatwave_days_exact, FMT.dec2), "days/yr", "='Control Panel'!B10", d.cmip6_source]);
  push(["  CMIP6 Mean Temp", N(calc.mean_temp_c, FMT.dec2), "°C", "Backend mean_temp_c", d.cmip6_source]);
  push(["  ERA5 Humidity P95", F("'Control Panel'!B17", calc.era5_humidity, FMT.dec2), "%", "='Control Panel'!B17", `${era5Src} (context)`]);
  push(["  Raw Temp Excess", F("MAX(0, B7 - B5)", calc.tempExcess, FMT.dec2), "°C", "=MAX(0, B7 - B5)", "Derived: CMIP6 Tx5d − ERA5 P95"]);
  blank();

  push(["[ B ] GASPARRINI (2017) LOOCV-CALIBRATED MORTALITY MODEL", "Value", "Unit", "Formula / Value", "Source"]);
  push(["  β (Beta coefficient)", N(calc.beta, FMT.dec6), "constant", "= 0.0801", "Gasparrini et al. (2017) Lancet PH"]);
  push(["  Effective Excess (S = ∞)", F("B11", calc.effExcess, FMT.dec6), "°C", "=ΔT (unsaturated)", "20-event LOOCV calibrated (beat S=6°C in 20/21 folds)"]);
  push(["  Relative Risk (RR)", F("EXP(B14 * B15)", calc.rr, FMT.dec6), "ratio", "=EXP(β × ΔT)", "Gasparrini (2017) log-linear"]);
  push(["  Attributable Fraction (AF)", F("MIN(0.65, (B16 - 1) / B16)", calc.af, FMT.dec6), "fraction", "min(0.65, (RR−1)/RR)", "65% safety cap (20-event LOOCV)"]);
  push(["  Annual Death Rate", calc.death_rate != null ? F("'Control Panel'!B15 / 1000", calc.death_rate / 1000, FMT.dec6) : N("N/A"), "fraction", "='Control Panel'!B15 / 1000", "World Bank SP.DYN.CDRT.IN"]);
  push(["  Vulnerability (V)", F("'Control Panel'!B16", calc.vulnerability, FMT.dec2), "multiplier", "='Control Panel'!B16", "Regime acclim × HDI composite capacity modifier"]);
  push(["  Population", F("'Control Panel'!B13", calc.population, FMT.int), "persons", "='Control Panel'!B13", "GHS-UCDB R2024A"]);
  push(["▶ ATTRIBUTABLE DEATHS", F("ROUND(B20 * IF(ISNUMBER(B18), B18, 0) * (B8 / 365) * B17 * B19, 0)", calc.attributable_deaths, FMT.int), "lives/yr", "=ROUND(Pop×(DR/1000)×(HW/365)×AF×V, 0)", "Live Gasparrini (2017) formula; cached = backend"]);
  push([hasDeathBand ? "  P10 Lower Bound" : "  Assumed Lower (−15%)", hasDeathBand ? N(dLo, FMT.int) : F("ROUND(B21 * 0.85, 0)", dLo, FMT.int), "lives/yr", hasDeathBand ? "CMIP6 inter-model P10" : "=ROUND(B21 * 0.85, 0)", dBandNote]);
  push([hasDeathBand ? "  P90 Upper Bound" : "  Assumed Upper (+15%)", hasDeathBand ? N(dHi, FMT.int) : F("ROUND(B21 * 1.15, 0)", dHi, FMT.int), "lives/yr", hasDeathBand ? "CMIP6 inter-model P90" : "=ROUND(B21 * 1.15, 0)", dBandNote]);
  blank();

  push(["[ C ] BURKE (2015) + DUNNE/KJELLSTROM WBGT ECONOMIC MODEL", "Value", "Unit", "Formula / Value", "Source"]);
  push(["  City GDP", F("'Control Panel'!B14", calc.gdp_usd, FMT.usd), "USD/yr", "='Control Panel'!B14", "GHS-UCDB R2024A 2020 PPP × (WB Nominal / 2020 PPP ratio)"]);
  push(["  T_optimal", N(calc.tOpt, FMT.dec2), "°C", "= 13.04", "Burke, Hsiang & Miguel (2015) Nature 527:235–239"]);
  push(["  Mean Temperature", F("B9", calc.mean_temp_c, FMT.dec2), "°C", "=B9", d.cmip6_source]);
  push(["  Burke incremental Δg (365d)", F("0.000487 * MAX(0, POWER(MAX(0, B28 - B27), 2) - POWER(MAX(0, B6 - B27), 2))", calc.burkePen, FMT.dec6), "fraction", "Incremental warming drag vs ERA5 mean", "BHM (2015) |β₂|=0.000487; Burke (2018) mitigation context"]);
  const kGrp = (d.koppen_class ?? '').trim().toUpperCase()[0] ?? '';
  const econBranchDisplay =
    d.economic_branch === 'temperate_acute_shock'
      ? kGrp === 'A' || kGrp === 'B'
        ? 'acute-shock'
        : 'temperate acute-shock'
      : d.economic_branch === 'cool_anomaly_floor'
        ? 'cool-anomaly disruption floor'
        : 'hybrid chronic–acute';
  push(["  Active Economic Branch", N(econBranchDisplay), "branch", "Anti-double-count blend", "max(L_macro, L_acute) + 0.35·min(...)"]);
  const lMacroExpr = `B26*((365-MIN(365,MAX(0,B8)))/365)*B29*(1-0.65*${calc.acShieldExcel})`;
  const lAcuteLit = Number(calc.lAcuteExcel.toFixed(2));
  const econFormula = `MAX(IF(B8>0,B26*0.00015*(MIN(365,B8)/365),0),MAX(${lMacroExpr},${lAcuteLit})+0.35*MIN(${lMacroExpr},${lAcuteLit}))`;
  push(["▶ ECONOMIC LOSS (BACKEND)", F(econFormula, calc.economic_decay_usd, FMT.usd), "USD/yr", "Live max(L_macro,L_acute)+0.35·min(...)", d.loss_label ?? "Burke (2015) Δg + WBGT labor loss"]);
  push([hasEconBand ? "  P10 Lower Bound" : "  Assumed Lower (−8%)", hasEconBand ? N(eLo, FMT.usd) : F("B31 * 0.92", eLo, FMT.usd), "USD/yr", hasEconBand ? "CMIP6 inter-model P10" : "=B31 * 0.92", eBandNote]);
  push([hasEconBand ? "  P90 Upper Bound" : "  Assumed Upper (+8%)", hasEconBand ? N(eHi, FMT.usd) : F("B31 * 1.08", eHi, FMT.usd), "USD/yr", hasEconBand ? "CMIP6 inter-model P90" : "=B31 * 1.08", eBandNote]);
  blank();

  push(["[ D ] WET-BULB TEMPERATURE (CO-OCCURRING ERA5 + CMIP6)", "Value", "Unit", "Method", "Source"]);
  push(["  Peak Temperature (Tx5d)", F("B7", calc.peak_tx5d_c, FMT.dec2), "°C", "=B7", d.cmip6_source]);
  push(["  Context RH P95", F("B10", calc.era5_humidity, FMT.dec2), "%", "=B10", `${era5Src} (context only)`]);
  push(["  Physiological Cap", N(35.0, FMT.dec2), "°C", "Hard survivability limit", "Sherwood & Huber (2010) PNAS"]);
  const wbtLockedFormula = `MIN(B38,${Number(calc.wbt.toFixed(4))})`;
  push(["▶ FINAL WBT (BACKEND)", F(wbtLockedFormula, calc.wbt, FMT.dec2), "°C", "Locked to backend ERA5 WBT + ΔWBT (capped 35°C)", "Co-occurring ERA5 WBT + CMIP6 ΔWBT"]);
  blank();

  push(["[ E ] PHYSICS-INPUT MITIGATION SUMMARY", "Value", "Unit", "Method", "Source"]);
  push(["  Canopy Offset %", F("'Control Panel'!B18", calc.canopy_pct, FMT.dec2), "%", "='Control Panel'!B18", "Active slider (capped by city feasibility)"]);
  push(["  Albedo (Cool Roof) %", F("'Control Panel'!B19", calc.albedo_pct, FMT.dec2), "%", "='Control Panel'!B19", "Active slider (capped by paintable roof area)"]);
  push(["  Dry-Bulb Cooling ΔT (°C)", N(calc.coolingC, FMT.dec2), "°C", "Biome-scaled Bowler + Santamouris", "Phase 3: direct biome canopyMax/albedoMax"]);
  push(["  Effective Peak Tx5d", N(calc.effectTemp, FMT.dec2), "°C", "Cooled input Tx5d", "Re-evaluated physics"]);
  push(["  Effective HW Days", N(calc.effectHW, FMT.dec2), "days/yr", "Cooled input HW days", "3.5 d/°C (assumed)"]);
  push(["  Mitigated Deaths", F("'Control Panel'!C33", calc.mitDeaths, FMT.int), "lives/yr", "='Control Panel'!C33", "Gasparrini re-evaluation on cooled inputs"]);
  push(["  Lives Saved", F("MAX(0, B21-B47)", calc.savedDeaths, FMT.int), "lives/yr", "=MAX(0, B21-B47)", "Unmitigated − Mitigated deaths/yr"]);
  push(["  Mitigated Economic Loss", F("'Control Panel'!C34", calc.mitLoss, FMT.usd), "USD/yr", "='Control Panel'!C34", "Burke + WBGT re-evaluation on cooled inputs"]);
  push(["  GDP Protected", F("MAX(0, B31-B49)", calc.savedLoss, FMT.usd), "USD/yr", "=MAX(0, B31-B49)", "Unmitigated − Mitigated direct loss/yr"]);
  blank();

  push([hasDeathBand || hasEconBand ? "[ F ] SENSITIVITY — CMIP6 P10–P90 ENSEMBLE SPREAD" : "[ F ] SENSITIVITY — ASSUMED SCREENING BANDS", "Lower Bound", "Point Estimate", "Upper Bound", "Uncertainty Source"]);
  push([
    "  Attributable Deaths",
    hasDeathBand ? F("B22", dLo, FMT.int) : F("ROUND(B21*0.85,0)", dLo, FMT.int),
    F("B21", calc.attributable_deaths, FMT.int),
    hasDeathBand ? F("B23", dHi, FMT.int) : F("ROUND(B21*1.15,0)", dHi, FMT.int),
    dBandNote,
  ]);
  push([
    "  Economic Loss (USD)",
    hasEconBand ? F("B32", eLo, FMT.usd) : F("B31*0.92", eLo, FMT.usd),
    F("B31", calc.economic_decay_usd, FMT.usd),
    hasEconBand ? F("B33", eHi, FMT.usd) : F("B31*1.08", eHi, FMT.usd),
    eBandNote,
  ]);
  blank();
  push(["[ G ] DIAGNOSTIC — STULL (2011) EQ. (1) ON (Tx5d, RH_p95)", "Value", "Unit", "Formula", "Caveat"]);
  const stullDiagFormula = "MIN(B38,B36*ATAN(0.151977*SQRT(B37+8.313659))+ATAN(B36+B37)-ATAN(B37-1.676331)+0.00391838*POWER(B37,1.5)*ATAN(0.023101*B37)-4.686035)";
  push(["  Stull(Tx5d, RH_p95) reference", F(stullDiagFormula, calc.wbt, FMT.dec2), "°C", "Live Stull (2011) Eq. 1 (101.325 kPa)", "Non-co-occurring upper-bound diagnostic; differs from B39"]);

  return rows;
}
