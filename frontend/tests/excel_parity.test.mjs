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
      baseEra5Mean: api.era5_baseline_c,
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
    baseEra5Mean: 28.8,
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

test('5-city .xlsx formula audit passes with zero error literals and respects 0% canopy cap', () => {
  // Confirm 0% canopy expansion cap never snaps back up to 5%
  const zeroCaps = adaptMod.resolveCityMitigationCaps({
    max_feasible_canopy_increase_pct: 0,
    paintable_roof_fraction_cap: 0.06,
  });
  assert.equal(zeroCaps.maxCanopyCap, 0);
  assert.equal(zeroCaps.maxRoofCap, 6);

  const profiles = [
    {
      name: 'Chennai (+10/+11)',
      city_name: 'Chennai, India',
      iso3: 'IND',
      ucdb_id: 8500,
      lat: 13.0399,
      lng: 80.1949,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 27.9,
      era5_p95_c: 37.5,
      era5_humidity_p95: 87.0,
      peak_tx5d_c: 40.3,
      peak_txx_c: 41.4,
      heatwave_days: 21,
      heatwave_days_exact: 21.4,
      mean_temp_c: 29.8,
      population: 11_466_400,
      gdp_usd: 66_655_019_077,
      death_rate: 6.64,
      vulnerability: 0.92,
      canopy_pct: 10,
      albedo_pct: 11,
      attributable_deaths: 614,
      economic_decay_usd: 2_100_622_121,
      wbt_c: 29.2,
      koppen_class: 'Aw',
      cmip6_source: 'cmip6_2model',
    },
    {
      name: 'Ratnapura (0% canopy cap sensor overlap)',
      city_name: 'Ratnapura, Sri Lanka',
      iso3: 'LKA',
      ucdb_id: 1346,
      lat: 6.6828,
      lng: 80.3992,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 26.8,
      era5_p95_c: 33.4,
      era5_humidity_p95: 90.0,
      peak_tx5d_c: 35.1,
      peak_txx_c: 36.2,
      heatwave_days: 19,
      mean_temp_c: 28.0,
      population: 92_000,
      gdp_usd: 410_000_000,
      death_rate: 6.5,
      vulnerability: 0.95,
      canopy_pct: 0,
      albedo_pct: 6,
      attributable_deaths: 6,
      economic_decay_usd: 11_200_000,
      wbt_c: 27.6,
      koppen_class: 'Af',
      built_up_pct: 12.0,
      cmip6_source: 'cmip6_2model',
    },
    {
      name: 'Malé (null water stress / unknown)',
      city_name: 'Malé, Maldives',
      iso3: 'MDV',
      ucdb_id: 165,
      lat: 4.1755,
      lng: 73.5093,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 28.1,
      era5_p95_c: 32.0,
      era5_humidity_p95: 88.0,
      peak_tx5d_c: 33.5,
      peak_txx_c: 34.4,
      heatwave_days: 28,
      mean_temp_c: 29.2,
      population: 229_283,
      gdp_usd: 2_600_000_000,
      death_rate: null,
      vulnerability: 0.88,
      canopy_pct: 0,
      albedo_pct: 0,
      attributable_deaths: 12,
      economic_decay_usd: 42_500_000,
      wbt_c: 28.3,
      koppen_class: 'Am',
      cmip6_source: 'cmip6_2model',
    },
    {
      name: 'Dhaka (37.3M megacity)',
      city_name: 'Dhaka, Bangladesh',
      iso3: 'BGD',
      ucdb_id: 6090,
      lat: 23.7764,
      lng: 90.4024,
      ssp: 'SSP5-8.5',
      target_year: 2050,
      era5_baseline_c: 26.2,
      era5_p95_c: 36.4,
      era5_humidity_p95: 89.0,
      peak_tx5d_c: 39.8,
      peak_txx_c: 41.2,
      heatwave_days: 34,
      mean_temp_c: 28.1,
      population: 37_300_000,
      gdp_usd: 118_000_000_000,
      death_rate: 5.7,
      vulnerability: 1.09,
      canopy_pct: 10,
      albedo_pct: 15,
      attributable_deaths: 2_890,
      economic_decay_usd: 5_240_000_000,
      wbt_c: 30.8,
      koppen_class: 'Cwa',
      cmip6_source: 'cmip6_2model',
    },
    {
      name: 'Beijing (BSk unified Köppen)',
      city_name: 'Beijing, China',
      iso3: 'CHN',
      ucdb_id: 8745,
      lat: 39.9042,
      lng: 116.4074,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: 13.1,
      era5_p95_c: 35.8,
      era5_humidity_p95: 68.0,
      peak_tx5d_c: 38.9,
      peak_txx_c: 40.5,
      heatwave_days: 26,
      mean_temp_c: 15.0,
      population: 18_150_580,
      gdp_usd: 514_233_800_000,
      death_rate: 7.4,
      vulnerability: 0.78,
      canopy_pct: 15,
      albedo_pct: 20,
      attributable_deaths: 1_120,
      economic_decay_usd: 2_880_000_000,
      wbt_c: 26.4,
      koppen_class: 'BSk',
      cmip6_source: 'cmip6_2model',
    },
  ];

  const BAD_LITERALS = ['#REF!', '#DIV/0!', '#NAME?', '#VALUE!', '#N/A', 'NaN', 'Infinity'];
  for (const prof of profiles) {
    const calc = sheetHelpers.derive(prof);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(summarySheet.buildReadme(prof, calc)), 'README');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(projSheet.buildControlPanel(prof, calc)), 'Control Panel');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(methSheet.buildCoreEngine(prof, calc)), 'Core Engine');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(rawSheet.buildProvenance(prof)), 'Constants & Provenance');

    const buf = XLSX.write(wb, { type: 'buffer', bookType: 'xlsx' });
    assert.ok(buf.length > 5_000, `${prof.name} .xlsx buffer unexpectedly small`);
    const rt = XLSX.read(buf, { type: 'buffer' });

    for (const sheetName of rt.SheetNames) {
      const sheet = rt.Sheets[sheetName];
      for (const [addr, cell] of Object.entries(sheet)) {
        if (addr.startsWith('!')) continue;
        const valStr = cell.v != null ? String(cell.v) : '';
        const formStr = cell.f != null ? String(cell.f) : '';
        if (typeof cell.v === 'number') {
          assert.ok(Number.isFinite(cell.v), `${prof.name} ${sheetName}!${addr} non-finite value: ${cell.v}`);
        }
        for (const bad of BAD_LITERALS) {
          assert.ok(!valStr.includes(bad), `${prof.name} ${sheetName}!${addr} cached value leaked ${bad}: ${valStr}`);
          assert.ok(!formStr.includes(bad), `${prof.name} ${sheetName}!${addr} formula leaked ${bad}: ${formStr}`);
        }
      }
    }
    // Verify 0% canopy cap stays 0 (never pushed up to 5%)
    if (prof.name.includes('0%')) {
      assert.equal(rt.Sheets['Control Panel'].B18.v, 0);
    }
    // Verify null death_rate renders clean "N/A" text (no #VALUE! or 7.7 substitute)
    if (prof.death_rate === null) {
      assert.equal(rt.Sheets['Control Panel'].B15.v, 'N/A');
      assert.equal(rt.Sheets['Core Engine'].B18.v, 'N/A');
    }
  }
});
