import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import * as XLSX from 'xlsx';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

function loadTsModule(relPath, mocks = {}) {
  const fullPath = path.join(srcRoot, relPath);
  const src = fs.readFileSync(fullPath, 'utf-8');
  const transpiled = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  const fakeRequire = (id) => {
    if (id in mocks) return mocks[id];
    throw new Error(`Unexpected import ${id} in ${relPath}`);
  };
  new Function('exports', 'module', 'require', transpiled)(mod.exports, mod, fakeRequire);
  return mod.exports;
}

const adaptMod = loadTsModule('lib/adaptationPhysics.ts');
const formatMod = loadTsModule('lib/format.ts');
const sheetHelpers = loadTsModule('components/export/sheetHelpers.ts', {
  '../../lib/adaptationPhysics': adaptMod,
});
const projSheet = loadTsModule('components/export/projectionSheet.ts', {
  './sheetHelpers': sheetHelpers,
});
const methSheet = loadTsModule('components/export/methodologySheet.ts', {
  './sheetHelpers': sheetHelpers,
});
const summarySheet = loadTsModule('components/export/summarySheet.ts', {
  './sheetHelpers': sheetHelpers,
});
const rawSheet = loadTsModule('components/export/rawDataSheet.ts');

test('Excel derive() matches API values verbatim for Chennai and Cairo (+10/+11)', () => {
  const cases = [
    {
      city_name: 'Chennai, India',
      lat: 13.0399,
      lng: 80.1949,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 28.8,
      era5_p95_c: 36.2,
      era5_humidity_p95: 87.0,
      peak_tx5d_c: 40.3,
      peak_txx_c: 41.4,
      heatwave_days: 22,
      mean_temp_c: 30.4,
      population: 11_470_000,
      gdp_usd: 78_000_000_000,
      death_rate: 7.1,
      vulnerability: 0.92,
      canopy_pct: 10,
      albedo_pct: 11,
      attributable_deaths: 708,
      economic_decay_usd: 2_110_000_000,
      wbt_c: 29.4,
      mitigated_deaths: 648,
      mitigated_loss_usd: 2_050_000_000,
      mitigated_temp_c: 40.1,
      mitigated_hw_days: 22,
      mitigated_wbt_c: 29.3,
      cooling_c: 0.184,
      koppen_class: 'Aw',
      canopy_max_c: 1.05,
      albedo_max_c: 0.95,
      wbt_efficiency: 0.55,
      built_up_pct: 68,
      cmip6_source: 'cmip6_ensemble_2model',
    },
    {
      city_name: 'Cairo, Egypt',
      lat: 30.0444,
      lng: 31.2357,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 22.1,
      era5_p95_c: 38.0,
      era5_humidity_p95: 58.0,
      peak_tx5d_c: 42.0,
      peak_txx_c: 44.9,
      heatwave_days: 36,
      mean_temp_c: 23.7,
      population: 21_750_000,
      gdp_usd: 105_000_000_000,
      death_rate: 5.9,
      vulnerability: 0.85,
      canopy_pct: 10,
      albedo_pct: 11,
      attributable_deaths: 2370,
      economic_decay_usd: 1_300_000_000,
      wbt_c: 25.3,
      mitigated_deaths: 2185,
      mitigated_loss_usd: 1_270_000_000,
      mitigated_temp_c: 41.8,
      mitigated_hw_days: 36,
      mitigated_wbt_c: 25.1,
      cooling_c: 0.223,
      koppen_class: 'BWh',
      canopy_max_c: 1.05,
      albedo_max_c: 0.95,
      wbt_efficiency: 0.75,
      built_up_pct: 64,
      cmip6_source: 'cmip6_ensemble_2model',
    },
  ];

  for (const api of cases) {
    const calc = sheetHelpers.derive(api);
    assert.equal(calc.attributable_deaths, api.attributable_deaths);
    assert.equal(calc.economic_decay_usd, api.economic_decay_usd);
    assert.equal(calc.wbt, api.wbt_c);
    assert.equal(calc.peak_tx5d_c, api.peak_tx5d_c);
    assert.equal(calc.heatwave_days, api.heatwave_days);
    assert.equal(calc.mean_temp_c, api.mean_temp_c);
    assert.equal(calc.death_rate, api.death_rate);
    assert.equal(calc.mitDeaths, api.mitigated_deaths);
    assert.equal(calc.mitLoss, api.mitigated_loss_usd);
    assert.equal(calc.effectTemp, api.mitigated_temp_c);
    assert.equal(calc.effectHW, api.mitigated_hw_days);

    // Partial caller fallback uses canonical computeMitigatedImpacts (NOT legacy 0.08 scalar)
    const partial = { ...api };
    delete partial.mitigated_deaths;
    delete partial.mitigated_loss_usd;
    delete partial.mitigated_temp_c;
    delete partial.mitigated_hw_days;
    const partialCalc = sheetHelpers.derive(partial);
    const expected = adaptMod.computeMitigatedImpacts({
      canopy: api.canopy_pct,
      albedo: api.albedo_pct,
      canopyMax: api.canopy_max_c,
      albedoMax: api.albedo_max_c,
      lat: api.lat,
      koppen: api.koppen_class,
      rhP95: api.era5_humidity_p95,
      baseWbtEff: api.wbt_efficiency,
      baseTxx: api.peak_txx_c,
      baseTx5d: api.peak_tx5d_c,
      baseTmean: api.mean_temp_c,
      baseP95: api.era5_p95_c,
      baseHwDays: api.heatwave_days,
      baseWbt: api.wbt_c,
      baseDeaths: api.attributable_deaths,
      baseLossUsd: api.economic_decay_usd,
      gdpUsd: api.gdp_usd,
      population: api.population,
      builtUpPct: api.built_up_pct,
    });
    assert.equal(partialCalc.mitDeaths, expected.mitDeaths);
    assert.equal(partialCalc.mitLoss, expected.mitLossUsd);

    // Verify sheets build cleanly with matching row values and zero broken B38 refs
    const cp = projSheet.buildControlPanel(api, calc);
    const ce = methSheet.buildCoreEngine(api, calc);
    const rm = summarySheet.buildReadme(api, calc);
    const pv = rawSheet.buildProvenance(api);
    assert.ok(cp.length > 35 && ce.length > 40 && rm.length > 40 && pv.length > 40);
    assert.equal(cp[25][1].f, "'Core Engine'!B39");
    assert.equal(cp[25][1].v, api.wbt_c);
  }
});

test('Phase 1 removes double-fetch, 2040 midpoint hack, hardcoded Excel substitutes, and dead audit helpers', () => {
  const mapSrc = fs.readFileSync(path.join(srcRoot, 'components/MapModule.tsx'), 'utf-8');
  const deepSrc = fs.readFileSync(path.join(srcRoot, 'components/ResearchModule.tsx'), 'utf-8');
  const methSrc = fs.readFileSync(path.join(srcRoot, 'components/MethodologyModule.tsx'), 'utf-8');
  const ctxSrc = fs.readFileSync(path.join(srcRoot, 'context/ClimateDataContext.tsx'), 'utf-8');

  assert.ok(!mapSrc.includes('fetchPrimaryCity'), 'Dashboard MapModule must not call /api/climate-risk');
  assert.ok(mapSrc.includes('hydratePrimaryData'), 'Dashboard MapModule must hydrate directly from /api/predict');
  assert.ok(!deepSrc.includes('isMidpoint'), 'ResearchModule must not interpolate 2040');
  assert.ok(!methSrc.includes('death_rate: 7.7'), 'MethodologyModule must not hardcode death_rate 7.7');
  assert.ok(!methSrc.includes('peak_tx5d_c - 8'), 'MethodologyModule must not hardcode peak_tx5d_c - 8');
  assert.ok(!ctxSrc.includes('export function auditMortality'), 'Dead auditMortality must be removed');
  assert.ok(!ctxSrc.includes('export function auditEconomics'), 'Dead auditEconomics must be removed');

  for (const name of ['sheetHelpers.ts', 'projectionSheet.ts', 'methodologySheet.ts', 'summarySheet.ts', 'rawDataSheet.ts']) {
    const rawSrc = fs.readFileSync(path.join(srcRoot, 'components/export', name), 'utf-8');
    const codeOnly = rawSrc.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
    assert.ok(!codeOnly.includes('* 0.08'), `${name} must not use legacy 0.08 post-hoc scalar`);
    assert.ok(!codeOnly.includes('0.40 * 0.20'), `${name} must not use legacy 0.40 * 0.20 ILO fraction`);
    assert.ok(!codeOnly.includes('1991–2020') && !codeOnly.includes('1991-2020'), `${name} must use 2011–2020 ERA5 P95 anchor`);
  }
});

test('snapDelta eliminates -0.0 and tiny noise residuals', () => {
  assert.ok(Object.is(formatMod.snapDelta(-0.01), 0));
  assert.ok(Object.is(formatMod.snapDelta(0.04), 0));
  assert.equal(formatMod.snapDelta(-0.2), -0.2);
  assert.equal(formatMod.snapDelta(0.3), 0.3);
  assert.ok(Object.is(formatMod.snapDelta(NaN), 0));
});

test('Excel active-mitigation export (+10/+11% Chennai 2050 SSP2-4.5) matches computeMitigatedImpacts in XLSX round-trip', () => {
  const input = {
    city_name: 'Chennai, India',
    lat: 13.0399,
    lng: 80.1949,
    ssp: 'SSP2-4.5',
    target_year: 2050,
    era5_baseline_c: 28.8,
    era5_p95_c: 36.2,
    era5_humidity_p95: 87.0,
    peak_tx5d_c: 40.3,
    peak_txx_c: 41.4,
    heatwave_days: 22,
    heatwave_days_exact: 22.4,
    mean_temp_c: 30.4,
    population: 11_470_000,
    gdp_usd: 78_000_000_000,
    death_rate: 7.1,
    vulnerability: 0.92,
    canopy_pct: 10,
    albedo_pct: 11,
    attributable_deaths: 708,
    economic_decay_usd: 2_110_000_000,
    wbt_c: 29.4,
    koppen_class: 'Aw',
    canopy_max_c: 1.05,
    albedo_max_c: 0.95,
    wbt_efficiency: 0.55,
    built_up_pct: 68,
    cmip6_source: 'cmip6_ensemble_2model',
  };

  const expected = adaptMod.computeMitigatedImpacts({
    canopy: 10,
    albedo: 11,
    canopyMax: 1.05,
    albedoMax: 0.95,
    lat: 13.0399,
    koppen: 'Aw',
    rhP95: 87.0,
    baseWbtEff: 0.55,
    baseTxx: 41.4,
    baseTx5d: 40.3,
    baseTmean: 30.4,
    baseP95: 36.2,
    baseHwDays: 22.4,
    heatwave_days_exact: 22.4,
    baseWbt: 29.4,
    baseDeaths: 708,
    baseLossUsd: 2_110_000_000,
    gdpUsd: 78_000_000_000,
    population: 11_470_000,
    builtUpPct: 68,
  });

  const calc = sheetHelpers.derive(input);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(summarySheet.buildReadme(input, calc)), 'README');
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(projSheet.buildControlPanel(input, calc)), 'Control Panel');
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(methSheet.buildCoreEngine(input, calc)), 'Core Engine');
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(rawSheet.buildProvenance(input)), 'Constants & Provenance');

  const buf = XLSX.write(wb, { type: 'buffer', bookType: 'xlsx' });
  const roundtrip = XLSX.read(buf, { type: 'buffer' });
  const cp = roundtrip.Sheets['Control Panel'];
  const ce = roundtrip.Sheets['Core Engine'];
  const pv = roundtrip.Sheets['Constants & Provenance'];

  // Active sliders pre-populated (B18=10%, B19=11%) and exact hw days (B10=22.4)
  assert.equal(cp.B10.v, 22.4);
  assert.equal(cp.B18.v, 10);
  assert.equal(cp.B19.v, 11);

  // Mitigated KPIs + Lives Saved + GDP Protected + Cooling °C match computeMitigatedImpacts()
  assert.equal(cp.B33.v, 708);
  assert.equal(cp.C33.v, expected.mitDeaths);
  assert.equal(cp.C34.v, expected.mitLossUsd);
  assert.equal(cp.C38.v, sheetHelpers.snapDelta(expected.cooling, 0.005));
  assert.equal(cp.C39.v, Math.max(0, 708 - expected.mitDeaths));
  assert.equal(cp.C40.v, sheetHelpers.snapDelta(Math.max(0, 2_110_000_000 - expected.mitLossUsd), 1));
  assert.equal(ce.B47.v, expected.mitDeaths);
  assert.equal(ce.B49.v, expected.mitLossUsd);

  // WBGT Moderate constant typo fixed (33.49°C, never 34.48°C)
  const pvText = JSON.stringify(XLSX.utils.sheet_to_json(pv, { header: 1 }));
  assert.ok(pvText.includes('33.49°C'));
  assert.ok(!pvText.includes('34.48°C'));
});
