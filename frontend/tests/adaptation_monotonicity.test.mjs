import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const adaptSrc = fs.readFileSync(path.resolve(__dirname, '../src/lib/adaptationPhysics.ts'), 'utf-8');
const transpiled = ts.transpileModule(adaptSrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = {};
new Function('exports', transpiled)(mod);
const { computeAdaptationCapexUsd, computeMitigatedImpacts } = mod;

const REGIMES = [
  { name: 'Tropical (Mumbai Am)', koppen: 'Am', lat: 19.07, tmean: 29.0, p95: 34.2, tx5d: 36.8, hw: 34, wbt: 30.4, deaths: 1240, loss: 4.2e9, rh: 90 },
  { name: 'Arid (Dubai BWh)', koppen: 'BWh', lat: 25.20, tmean: 30.5, p95: 41.0, tx5d: 44.5, hw: 40, wbt: 26.8, deaths: 620, loss: 3.8e9, rh: 55 },
  { name: 'Temperate (London Cfb)', koppen: 'Cfb', lat: 51.50, tmean: 14.5, p95: 27.0, tx5d: 30.2, hw: 18, wbt: 21.4, deaths: 210, loss: 420e6, rh: 76 },
  { name: 'Cool (Stockholm Dfb near 26C edge)', koppen: 'Dfb', lat: 59.33, tmean: 11.0, p95: 24.8, tx5d: 26.1, hw: 15, wbt: 19.0, deaths: 42, loss: 85e6, rh: 78 },
  { name: 'Warm-Mild (26C Burke/WBGT transition)', koppen: 'BWh', lat: 24.0, tmean: 22.0, p95: 25.0, tx5d: 26.2, hw: 30, wbt: 21.0, deaths: 95, loss: 941e6, rh: 50 },
];

for (const r of REGIMES) {
  test(`adaptation monotonicity holds for ${r.name}`, () => {
    const common = {
      canopyMax: 1.2,
      albedoMax: 0.9,
      lat: r.lat,
      koppen: r.koppen,
      rhP95: r.rh,
      baseTxx: r.tx5d + 1.8,
      baseTx5d: r.tx5d,
      baseTmean: r.tmean,
      baseP95: r.p95,
      baseHwDays: r.hw,
      baseWbt: r.wbt,
      baseDeaths: r.deaths,
      baseLossUsd: r.loss,
      gdpUsd: 150e9,
      population: 5e6,
      builtUpPct: 60,
    };
    const base = computeMitigatedImpacts({ ...common, canopy: 0, albedo: 0 });
    const part = computeMitigatedImpacts({ ...common, canopy: 10, albedo: 15 });
    const max = computeMitigatedImpacts({ ...common, canopy: 20, albedo: 30 });

    assert.ok(max.mitDeaths <= part.mitDeaths && part.mitDeaths <= base.mitDeaths, `deaths non-monotonic for ${r.name}`);
    assert.ok(max.mitLossUsd <= part.mitLossUsd && part.mitLossUsd <= base.mitLossUsd, `loss non-monotonic for ${r.name}`);
    assert.ok(max.mitTxx <= part.mitTxx && part.mitTxx <= base.mitTxx, `txx non-monotonic for ${r.name}`);
    assert.ok(max.mitHwDays <= part.mitHwDays && part.mitHwDays <= base.mitHwDays, `hw non-monotonic for ${r.name}`);
    assert.ok(max.mitWbt <= part.mitWbt && part.mitWbt <= base.mitWbt, `wbt non-monotonic for ${r.name}`);
  });
}

test('computeAdaptationCapexUsd scales linearly by clamped PPP ratio matching Python formula', () => {
  const ind = computeAdaptationCapexUsd({ canopyPct: 15, albedoPct: 20, population: 12_000_000, gdpUsd: 100e9, pppPriceLevelRatio: 0.2289 });
  const usa = computeAdaptationCapexUsd({ canopyPct: 15, albedoPct: 20, population: 12_000_000, gdpUsd: 100e9, pppPriceLevelRatio: 1.0 });
  const clampedLow = computeAdaptationCapexUsd({ canopyPct: 15, albedoPct: 20, population: 12_000_000, gdpUsd: 100e9, pppPriceLevelRatio: 0.12 });
  const expectedUsa = 15 * 12_000_000 * 2.5 * 0.5 + 0.20 * 100e9 * 0.08 * 0.3;
  assert.ok(Math.abs(usa.totalCapexUsd - expectedUsa) < 1e-4);
  assert.ok(Math.abs(ind.totalCapexUsd - expectedUsa * 0.2289) < 1e-4);
  assert.equal(clampedLow.pppMultiplier, 0.22);
});
