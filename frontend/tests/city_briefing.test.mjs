import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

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
const briefingMod = loadTsModule('lib/cityBriefing.ts', {
  './adaptationPhysics': adaptMod,
});

const CHENNAI_BASE = {
  cityName: 'Chennai, India',
  year: 2050,
  ssp: 'SSP2-4.5',
  maxCanopyCap: 10,
  maxRoofCap: 11,
  canopyMax: 1.05,
  albedoMax: 0.95,
  lat: 13.0399,
  koppen: 'Aw',
  koppenLabel: 'Tropical Savanna',
  rhP95: 87.0,
  baseWbtEff: 0.55,
  baseTxx: 41.4,
  baseTx5d: 40.31,
  baseTmean: 28.66,
  baseP95: 37.5,
  baseHwDays: 21,
  baseWbt: 29.17,
  baseDeaths: 676,
  baseLossUsd: 2100622120.67,
  population: 11466400,
  gdpUsd: 66655019077,
  aiAnalysis: {
    executive_thesis: 'Figures represent the unmitigated baseline (0% canopy, 0% roof albedo).',
    causal_chain: 'Coastal humidity traps nighttime heat over dense concrete corridors.',
  },
};

test('cityBriefing updates Chennai 2050 SSP2-4.5 cleanly from 0/0 to +10/+11 with zero contradiction', () => {
  const base = briefingMod.buildCityBriefing({
    ...CHENNAI_BASE,
    canopy: 0,
    albedo: 0,
  });

  assert.equal(base.isMitigating, false);
  assert.match(base.sliderPill, /0% canopy · 0% roof albedo/);
  assert.match(base.executiveSummary, /unmitigated baseline \(0% canopy, 0% roof albedo\)/);
  assert.match(base.adaptationParagraph, /unmitigated 2050 baseline \(0% canopy, 0% roof albedo\)/);
  assert.equal(base.liveMetrics.savedDeaths, 0);

  const mit = briefingMod.buildCityBriefing({
    ...CHENNAI_BASE,
    canopy: 10,
    albedo: 11,
  });

  assert.equal(mit.isMitigating, true);
  assert.match(mit.sliderPill, /\+10% canopy · \+11% roof albedo/);
  assert.match(mit.executiveSummary, /\+10% canopy, \+11% roof albedo/);
  assert.doesNotMatch(mit.executiveSummary, /0% canopy, 0% roof albedo/);
  assert.doesNotMatch(mit.adaptationParagraph, /0% canopy, 0% roof albedo/);
  assert.match(mit.adaptationParagraph, /\+10% urban canopy and \+11% reflective roof area/);
  assert.ok(mit.liveMetrics.savedDeaths > 0);
  assert.ok(mit.liveMetrics.coolingC > 0);
  assert.ok(mit.liveMetrics.savedLossUsd > 0);
});
