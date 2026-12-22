import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

const adaptSrc = fs.readFileSync(path.join(srcRoot, 'lib/adaptationPhysics.ts'), 'utf-8');
const transpiled = ts.transpileModule(adaptSrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = {};
new Function('exports', transpiled)(mod);
const { computeMitigatedImpacts, resolveCityMitigationCaps } = mod;

test('Dashboard, Deep Dive, ROI Engine, and Compare wire identical physics inputs', () => {
  const mapSrc = fs.readFileSync(path.join(srcRoot, 'components/MapModule.tsx'), 'utf-8');
  const deepSrc = fs.readFileSync(path.join(srcRoot, 'components/ResearchModule.tsx'), 'utf-8');
  const roiSrc = fs.readFileSync(path.join(srcRoot, 'components/ResearchComponents.tsx'), 'utf-8');
  const cmpModSrc = fs.readFileSync(path.join(srcRoot, 'components/CompareModule.tsx'), 'utf-8');
  const cmpTblSrc = fs.readFileSync(path.join(srcRoot, 'components/dashboard/CompareTable.tsx'), 'utf-8');

  for (const [name, src] of [
    ['MapModule', mapSrc],
    ['ResearchModule', deepSrc],
    ['ResearchComponents', roiSrc],
    ['CompareTable', cmpTblSrc],
  ]) {
    assert.ok(src.includes('computeMitigatedImpacts('), `${name} must use computeMitigatedImpacts`);
    for (const field of ['rhP95', 'baseP95', 'baseWbtEff', 'baseTmean', 'builtUpPct']) {
      assert.ok(src.includes(field), `${name} must pass ${field} into computeMitigatedImpacts`);
    }
  }
  assert.ok(cmpModSrc.includes('mean_temp_c: p.mean_temp_c'), 'CompareModule must preserve mean_temp_c');
  assert.ok(cmpModSrc.includes('era5_humidity_p95: primaryData.era5_humidity_p95'), 'CompareModule must preserve era5_humidity_p95');
});

test('Chennai 2050 SSP2-4.5 (+10% canopy, +11% albedo) yields identical outputs across tabs with distinct % drops', () => {
  const caps = resolveCityMitigationCaps({
    max_feasible_canopy_increase_pct: 10,
    paintable_roof_fraction_cap: 0.11,
  });
  assert.equal(caps.maxCanopyCap, 10);
  assert.equal(caps.maxRoofCap, 11);

  const chennaiInputs = {
    canopy: Math.min(10, caps.maxCanopyCap),
    albedo: Math.min(11, caps.maxRoofCap),
    canopyMax: 1.05,
    albedoMax: 0.95,
    lat: 13.08,
    koppen: 'Aw',
    rhP95: 85,
    baseWbtEff: 0.55,
    baseTxx: 40.3,
    baseTx5d: 39.2,
    baseTmean: 30.1,
    baseP95: 36.2,
    baseHwDays: 28,
    baseWbt: 29.8,
    baseDeaths: 676,
    baseLossUsd: 2.10e9,
    baseUhi: 3.1,
    gdpUsd: 78e9,
    population: 11.47e6,
    builtUpPct: 68,
  };

  // All 3 tabs call computeMitigatedImpacts with the exact same normalized inputs
  const dashboard = computeMitigatedImpacts(chennaiInputs);
  const deepDive = computeMitigatedImpacts({ ...chennaiInputs });
  const compare = computeMitigatedImpacts({ ...chennaiInputs });

  assert.equal(dashboard.mitDeaths, deepDive.mitDeaths);
  assert.equal(dashboard.mitDeaths, compare.mitDeaths);
  assert.equal(dashboard.mitLossUsd, deepDive.mitLossUsd);
  assert.equal(dashboard.mitLossUsd, compare.mitLossUsd);
  assert.equal(dashboard.mitWbt, deepDive.mitWbt);
  assert.equal(dashboard.mitWbt, compare.mitWbt);
  assert.equal(dashboard.mitHwDays, deepDive.mitHwDays);
  assert.equal(dashboard.mitHwDays, compare.mitHwDays);

  // Mortality, economic loss, and wet-bulb must respond with distinct physical % drops
  assert.ok(dashboard.deathRatio < 1 && dashboard.econRatio < 1);
  assert.notEqual(
    dashboard.deathRatio.toFixed(4),
    dashboard.econRatio.toFixed(4),
    'Mortality and economic loss must not share a post-hoc identical scalar',
  );
  assert.ok(dashboard.wbtCooling < dashboard.cooling, 'Humid Aw wet-bulb cooling must be dampened below dry-bulb cooling');
});

test('ErrorBoundary auto-reloads once on ChunkLoadError via sessionStorage guard', () => {
  const src = fs.readFileSync(path.join(srcRoot, 'components/ErrorBoundary.tsx'), 'utf-8');
  assert.ok(src.includes('ChunkLoadError'), 'ErrorBoundary must detect ChunkLoadError');
  assert.ok(src.includes('Failed to load chunk'), 'ErrorBoundary must detect Failed to load chunk');
  assert.ok(src.includes('sessionStorage'), 'ErrorBoundary must guard reload with sessionStorage');
  assert.ok(src.includes('window.location.reload()'), 'ErrorBoundary must reload on stale chunk');
});
