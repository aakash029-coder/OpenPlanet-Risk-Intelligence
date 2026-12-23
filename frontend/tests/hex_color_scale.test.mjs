import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

const hexLayerSrc = fs.readFileSync(path.join(srcRoot, 'components/map/hexLayer.ts'), 'utf-8');
const transpiled = ts.transpileModule(hexLayerSrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const hexMod = { exports: {} };
new Function('exports', 'module', 'require', transpiled)(hexMod.exports, hexMod, (id) => {
  if (id === 'h3-js') return { cellToBoundary: () => [] };
  throw new Error(`Unexpected import ${id}`);
});
const { computeColorScaleDomain, tempToRgba, tempToCssColor, getLegendStops } = hexMod.exports;

const ctxSrc = fs.readFileSync(path.join(srcRoot, 'context/ClimateDataContext.tsx'), 'utf-8');
const biomeFnMatch = ctxSrc.match(/export function getBiomeAdaptationNote[\s\S]*?\n\}/);
if (!biomeFnMatch) throw new Error('getBiomeAdaptationNote not found in ClimateDataContext.tsx');
const biomeJs = biomeFnMatch[0].replace(
  /export function getBiomeAdaptationNote\([\s\S]*?\):\s*string\s*\{/,
  'function getBiomeAdaptationNote(climateIntelligence) {',
);
const getBiomeAdaptationNote = new Function(`${biomeJs}; return getBiomeAdaptationNote;`)();

test('computeColorScaleDomain brackets cool and hot cities with span divisible by 4', () => {
  const dublinDomain = computeColorScaleDomain([23.8, 25.1, 27.6]);
  assert.ok(dublinDomain[0] <= 23.8 && dublinDomain[1] >= 27.6);
  assert.equal((dublinDomain[1] - dublinDomain[0]) % 4, 0);

  const reykjavikDomain = computeColorScaleDomain([18.4, 19.6, 20.8]);
  assert.ok(reykjavikDomain[0] <= 18 && reykjavikDomain[1] >= 21 && reykjavikDomain[1] < 34);
  assert.equal((reykjavikDomain[1] - reykjavikDomain[0]) % 4, 0);

  const delhiDomain = computeColorScaleDomain([43.1, 45.4, 47.9]);
  assert.ok(delhiDomain[0] <= 43.1 && delhiDomain[1] >= 47.9);
  assert.equal((delhiDomain[1] - delhiDomain[0]) % 4, 0);
});

test('fixed absolute thermal ramp has zero blue on hot cities (38-42C) and matches exact anchors', () => {
  const dublinDomain = computeColorScaleDomain([23.0, 25.5, 28.0]);
  const stops = getLegendStops(dublinDomain);
  assert.equal(stops.length, 5);
  assert.equal(stops[0].temp, dublinDomain[0]);
  assert.equal(stops[4].temp, dublinDomain[1]);
  const step = stops[1].temp - stops[0].temp;
  assert.ok(step >= 1 && Number.isInteger(step));
  for (let i = 1; i < stops.length; i++) {
    assert.equal(stops[i].temp - stops[i - 1].temp, step);
  }
  for (const s of stops) {
    assert.equal(s.color, tempToCssColor(s.temp, dublinDomain));
  }

  // Hot cities (38-42C) must be vivid orange-red / deep crimson with zero dominant blue
  for (const temp of [38, 39, 40, 41, 42]) {
    const [r, g, b] = tempToRgba(temp, [38, 42]);
    assert.ok(r > 180 && r > b * 3, `Expected hot red/orange at ${temp}C, got rgb(${r},${g},${b})`);
    assert.ok(b < 60, `Hot city at ${temp}C must not carry blue tint, got b=${b}`);
  }

  // Exact anchor checks
  assert.equal(tempToCssColor(18, [18, 28]), 'rgb(100, 116, 139)'); // #64748B
  assert.equal(tempToCssColor(28, [28, 34]), 'rgb(217, 119, 6)');   // #D97706
  assert.equal(tempToCssColor(34, [34, 40]), 'rgb(234, 88, 12)');   // #EA580C
  assert.equal(tempToCssColor(40, [40, 46]), 'rgb(185, 28, 28)');   // #B91C1C
  assert.equal(tempToCssColor(46, [40, 46]), 'rgb(255, 46, 46)');   // #FF2E2E
});

test('Phase 2A locks unmitigated legend domain, warm-biome branch prose, and ErrorBoundary exits', () => {
  const mapSrc = fs.readFileSync(path.join(srcRoot, 'components/MapModule.tsx'), 'utf-8');
  assert.ok(!mapSrc.includes('backendDomain[0] - cooling'), 'colorScaleDomain must remain fixed to unmitigated range');

  const cmpSrc = fs.readFileSync(path.join(srcRoot, 'components/dashboard/CompareTable.tsx'), 'utf-8');
  assert.ok(cmpSrc.includes("isWarmBiome ? 'acute-shock' : 'temperate acute-shock'"));

  const ebSrc = fs.readFileSync(path.join(srcRoot, 'components/ErrorBoundary.tsx'), 'utf-8');
  assert.ok(ebSrc.includes('Go Home') && ebSrc.includes('Open Methodology'));

  const panelSrc = fs.readFileSync(path.join(srcRoot, 'components/MapPanels.tsx'), 'utf-8');
  assert.ok(panelSrc.includes('class default'));
});

test('getBiomeAdaptationNote returns biome-specific text with zero Mumbai/Chennai hardcoding', () => {
  for (const code of ['Cfb', 'BWh', 'BSh', 'Cfc', 'Dfc', 'Aw', 'Csa', 'Dfb', 'Cfa']) {
    const note = getBiomeAdaptationNote({ koppen_class: code });
    assert.ok(note.length > 30);
    assert.equal(note.includes('Mumbai'), false);
    assert.equal(note.includes('Chennai'), false);
  }
});
