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
const repoRoot = path.resolve(__dirname, '../..');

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
const assumedMod = loadTsModule('lib/assumedBands.ts');
const sheetHelpers = loadTsModule('components/export/sheetHelpers.ts', {
  '../../lib/adaptationPhysics': adaptMod,
});
const projSheet = loadTsModule('components/export/projectionSheet.ts', { './sheetHelpers': sheetHelpers });
const methSheet = loadTsModule('components/export/methodologySheet.ts', { './sheetHelpers': sheetHelpers });
const summarySheet = loadTsModule('components/export/summarySheet.ts', { './sheetHelpers': sheetHelpers });
const rawSheet = loadTsModule('components/export/rawDataSheet.ts');

// Recorded Python replay values from scripts/record_phase1b_replay.py (2050, SSP2-4.5, +0/+0 -> +10/+11)
const REPLAY_CASES = [
  {
    city: 'Chennai, India',
    lat: 13.0399,
    lng: 80.1949,
    koppen: 'Aw',
    rhP95: 87.0,
    baseP95: 37.5,
    canopyMax: 1.05,
    albedoMax: 0.95,
    baseWbtEff: 0.55,
    baseTxx: 41.4,
    baseTx5d: 40.31,
    baseTmean: 28.66,
    baseEra5Mean: 27.88,
    baseHwDays: 21,
    baseWbt: 29.17,
    baseDeaths: 676,
    baseLossUsd: 908838140.27,
    gdpUsd: 66655019077.0,
    population: 11466400.0,
    builtUpPct: 21.1,
    deathRate: 6.587,
    pyMitTxx: 41.19,
    pyMitTx5d: 40.1,
    pyMitHwDays: 20,
    pyMitWbt: 29.08,
    pyMitDeaths: 618,
    pyMitLossUsd: 726429278.3,
  },
  {
    city: 'Cairo, Egypt',
    lat: 30.069,
    lng: 31.2552,
    koppen: 'BWh',
    rhP95: 58.0,
    baseP95: 39.0,
    canopyMax: 0.95,
    albedoMax: 1.2,
    baseWbtEff: 0.85,
    baseTxx: 44.78,
    baseTx5d: 41.87,
    baseTmean: 23.78,
    baseEra5Mean: 22.81,
    baseHwDays: 36,
    baseWbt: 25.31,
    baseDeaths: 2327,
    baseLossUsd: 1206124932.94,
    gdpUsd: 58678261219.0,
    population: 25230325.0,
    builtUpPct: 22.5,
    deathRate: 5.506,
    pyMitTxx: 44.55,
    pyMitTx5d: 41.64,
    pyMitHwDays: 35,
    pyMitWbt: 25.12,
    pyMitDeaths: 2143,
    pyMitLossUsd: 1139891263.61,
  },
  {
    city: 'Pune, India',
    lat: 18.5204,
    lng: 73.8567,
    koppen: 'Aw',
    rhP95: 91.0,
    baseP95: 38.24,
    canopyMax: 1.05,
    albedoMax: 0.95,
    baseWbtEff: 0.55,
    baseTxx: 41.36,
    baseTx5d: 40.57,
    baseTmean: 25.67,
    baseEra5Mean: 24.89,
    baseHwDays: 24,
    baseWbt: 26.18,
    baseDeaths: 417,
    baseLossUsd: 295651839.58,
    gdpUsd: 26679188574.0,
    population: 6674000.0,
    builtUpPct: 22.5,
    deathRate: 6.587,
    pyMitTxx: 41.15,
    pyMitTx5d: 40.36,
    pyMitHwDays: 24,
    pyMitWbt: 26.09,
    pyMitDeaths: 377,
    pyMitLossUsd: 239147522.83,
  },
];

test('assumed_bands.json matches frontend assumedBands.ts verbatim', () => {
  const pyJson = JSON.parse(
    fs.readFileSync(path.join(repoRoot, 'climate_engine/science/assumed_bands.json'), 'utf-8'),
  );
  for (const [k, v] of Object.entries(pyJson)) {
    if (k === 'note') continue;
    assert.deepEqual(assumedMod.ASSUMED_BANDS[k], v, `Mismatch on assumed band ${k}`);
  }
});

test('Full TS vs Python mitigated deaths/loss/TXx/Tx5d/HW/WBT parity across Chennai, Cairo, Pune', () => {
  for (const c of REPLAY_CASES) {
    const tsMit = adaptMod.computeMitigatedImpacts({
      canopy: 10,
      albedo: 11,
      canopyMax: c.canopyMax,
      albedoMax: c.albedoMax,
      lat: c.lat,
      koppen: c.koppen,
      rhP95: c.rhP95,
      baseWbtEff: c.baseWbtEff,
      baseTxx: c.baseTxx,
      baseTx5d: c.baseTx5d,
      baseTmean: c.baseTmean,
      baseEra5Mean: c.baseEra5Mean,
      baseP95: c.baseP95,
      baseHwDays: c.baseHwDays,
      baseWbt: c.baseWbt,
      baseDeaths: c.baseDeaths,
      baseLossUsd: c.baseLossUsd,
      gdpUsd: c.gdpUsd,
      population: c.population,
      builtUpPct: c.builtUpPct,
    });

    const dDeaths = Math.abs(tsMit.mitDeaths - c.pyMitDeaths);
    const dDeathsPct = (dDeaths / c.pyMitDeaths) * 100;
    const dLossPct = (Math.abs(tsMit.mitLossUsd - c.pyMitLossUsd) / c.pyMitLossUsd) * 100;
    const dTxx = Math.abs(tsMit.mitTxx - c.pyMitTxx);
    const dTx5d = Math.abs(tsMit.mitTx5d - c.pyMitTx5d);
    const dWbt = Math.abs(tsMit.mitWbt - c.pyMitWbt);
    const dHw = Math.abs(Math.round(tsMit.mitHwDays) - c.pyMitHwDays);

    console.log(
      `[parity] ${c.city}: TS deaths=${tsMit.mitDeaths} vs Py=${c.pyMitDeaths} (diff=${dDeaths}, ${dDeathsPct.toFixed(2)}%) | ` +
      `TS loss=$${(tsMit.mitLossUsd / 1e6).toFixed(2)}M vs Py=$${(c.pyMitLossUsd / 1e6).toFixed(2)}M (diff=${dLossPct.toFixed(2)}%) | ` +
      `TXx=${tsMit.mitTxx.toFixed(2)}/${c.pyMitTxx.toFixed(2)} WBT=${tsMit.mitWbt.toFixed(2)}/${c.pyMitWbt.toFixed(2)} HW=${Math.round(tsMit.mitHwDays)}/${c.pyMitHwDays}`,
    );

    assert.ok(dTxx <= 0.02, `${c.city} TXx drift ${dTxx}`);
    assert.ok(dTx5d <= 0.02, `${c.city} Tx5d drift ${dTx5d}`);
    assert.ok(dWbt <= 0.05, `${c.city} WBT drift ${dWbt}`);
    assert.ok(dHw <= 1, `${c.city} HW drift ${dHw}`);
    assert.ok(dDeathsPct <= 2.0, `${c.city} deaths drift ${dDeathsPct.toFixed(2)}%`);
    assert.ok(dLossPct <= 1.0, `${c.city} loss drift ${dLossPct.toFixed(2)}%`);

    // Round-trip Excel binary write -> read cached values for Chennai, Cairo, Pune
    const excelData = {
      city_name: c.city,
      lat: c.lat,
      lng: c.lng,
      ssp: 'SSP2-4.5',
      target_year: 2050,
      era5_baseline_c: c.baseEra5Mean,
      era5_p95_c: c.baseP95,
      era5_humidity_p95: c.rhP95,
      peak_tx5d_c: c.baseTx5d,
      peak_txx_c: c.baseTxx,
      heatwave_days: c.baseHwDays,
      mean_temp_c: c.baseTmean,
      population: c.population,
      gdp_usd: c.gdpUsd,
      death_rate: c.deathRate,
      vulnerability: 1.0,
      canopy_pct: 10,
      albedo_pct: 11,
      attributable_deaths: c.baseDeaths,
      economic_decay_usd: c.baseLossUsd,
      wbt_c: c.baseWbt,
      mitigated_deaths: c.pyMitDeaths,
      mitigated_loss_usd: c.pyMitLossUsd,
      mitigated_temp_c: c.pyMitTx5d,
      mitigated_hw_days: c.pyMitHwDays,
      mitigated_wbt_c: c.pyMitWbt,
      cmip6_source: 'open_meteo_cmip6_delta_2models',
    };
    const calc = sheetHelpers.derive(excelData);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(summarySheet.buildReadme(excelData, calc)), 'README');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(projSheet.buildControlPanel(excelData, calc)), 'Control Panel');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(methSheet.buildCoreEngine(excelData, calc)), 'Core Engine');
    XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(rawSheet.buildProvenance(excelData)), 'Constants & Provenance');

    const buf = XLSX.write(wb, { type: 'buffer', bookType: 'xlsx' });
    const parsed = XLSX.read(buf, { type: 'buffer' });
    const cp = parsed.Sheets['Control Panel'];
    assert.equal(cp['B24'].v, c.baseDeaths);
    assert.equal(cp['B25'].v, c.baseLossUsd);
    assert.equal(cp['B26'].v, c.baseWbt);
    assert.equal(cp['C33'].v, c.pyMitDeaths);
    assert.equal(cp['C34'].v, c.pyMitLossUsd);
    assert.equal(cp['C35'].v, c.pyMitTx5d);
    assert.equal(cp['C36'].v, c.pyMitHwDays);
    assert.equal(cp['C37'].v, c.pyMitWbt);
  }
});
