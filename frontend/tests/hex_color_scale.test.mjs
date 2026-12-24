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
const {
  computeColorScaleDomain,
  shiftColorScaleDomain,
  tempToRgba,
  tempToCssColor,
  getLegendStops,
  THERMAL_STOPS,
  THERMAL_GRADIENT_CSS,
} = hexMod.exports;

const ctxSrc = fs.readFileSync(path.join(srcRoot, 'context/ClimateDataContext.tsx'), 'utf-8');
const biomeFnMatch = ctxSrc.match(/export function getBiomeAdaptationNote[\s\S]*?\n\}/);
if (!biomeFnMatch) throw new Error('getBiomeAdaptationNote not found in ClimateDataContext.tsx');
const biomeJs = biomeFnMatch[0].replace(
  /export function getBiomeAdaptationNote\([\s\S]*?\):\s*string\s*\{/,
  'function getBiomeAdaptationNote(climateIntelligence) {',
);
const getBiomeAdaptationNote = new Function(`${biomeJs}; return getBiomeAdaptationNote;`)();

test('computeColorScaleDomain tracks active city hex range with >= 1.5°C minimum span', () => {
  const istanbulDomain = computeColorScaleDomain([32.4, 33.8, 35.1]);
  assert.deepEqual(istanbulDomain, [32.4, 35.1]);

  // Sub-1.5°C noise gets padded symmetrically to 1.5°C minimum span
  const flatDomain = computeColorScaleDomain([28.0, 28.4, 28.6]);
  assert.ok(flatDomain[1] - flatDomain[0] >= 1.5);
  assert.ok(flatDomain[0] <= 28.0 && flatDomain[1] >= 28.6);

  const delhiDomain = computeColorScaleDomain([43.1, 45.4, 47.9]);
  assert.deepEqual(delhiDomain, [43.1, 47.9]);
});

test('scientific 4-stop thermal ramp matches teal-gold-coral-crimson anchors and legend sync', () => {
  assert.deepEqual(
    THERMAL_STOPS.map((s) => [s.t, s.hex]),
    [
      [0.0, '#2DD4BF'],
      [0.35, '#FACC15'],
      [0.7, '#FB7185'],
      [1.0, '#E11D48'],
    ],
  );
  assert.equal(
    THERMAL_GRADIENT_CSS,
    'linear-gradient(90deg, #2DD4BF 0%, #FACC15 35%, #FB7185 70%, #E11D48 100%)',
  );

  const domain = computeColorScaleDomain([30.0, 35.0, 40.0]);
  assert.equal(tempToCssColor(30.0, domain), 'rgb(45, 212, 191)');   // #2DD4BF (0.00)
  assert.equal(tempToCssColor(33.5, domain), 'rgb(250, 204, 21)');   // #FACC15 (0.35)
  assert.equal(tempToCssColor(37.0, domain), 'rgb(251, 113, 133)');  // #FB7185 (0.70)
  assert.equal(tempToCssColor(40.0, domain), 'rgb(225, 29, 72)');    // #E11D48 (1.00)

  // Alpha sits within 0.58–0.65 (148–166)
  for (const temp of [30.0, 33.5, 37.0, 40.0]) {
    const [, , , a] = tempToRgba(temp, domain);
    assert.ok(a >= 147 && a <= 167, `Expected alpha in [147,167] at ${temp}C, got ${a}`);
  }

  const stops = getLegendStops(domain);
  assert.equal(stops.length, 5);
  assert.equal(stops[0].temp, 30.0);
  assert.equal(stops[4].temp, 40.0);
  for (const s of stops) {
    assert.equal(s.color, tempToCssColor(s.temp, domain));
  }
});

test('Phase 2A locks legend cooling sync, warm-biome branch prose, and ErrorBoundary exits', () => {
  const shifted = shiftColorScaleDomain([32.0, 36.0], 0.4);
  assert.deepEqual(shifted, [31.6, 35.6]);
  const shiftedStops = getLegendStops(shifted);
  assert.equal(shiftedStops[0].label, '31.6°');
  assert.equal(shiftedStops[4].label, '35.6°');

  const mapSrc = fs.readFileSync(path.join(srcRoot, 'components/MapModule.tsx'), 'utf-8');
  assert.ok(mapSrc.includes('const cooledTemps = h3Data.map'), 'colorScaleDomain must track active cooled hex temps');

  const cmpSrc = fs.readFileSync(path.join(srcRoot, 'components/dashboard/CompareTable.tsx'), 'utf-8');
  assert.ok(cmpSrc.includes("isWarmBiome ? 'acute-shock' : 'temperate acute-shock'"));

  const ebSrc = fs.readFileSync(path.join(srcRoot, 'components/ErrorBoundary.tsx'), 'utf-8');
  assert.ok(ebSrc.includes('Go Home') && ebSrc.includes('Open Methodology'));

  const panelSrc = fs.readFileSync(path.join(srcRoot, 'components/MapPanels.tsx'), 'utf-8');
  const formattersSrc = fs.readFileSync(path.join(srcRoot, 'lib/formatters.ts'), 'utf-8');
  assert.ok(panelSrc.includes('getCanopyCapCopy') && formattersSrc.includes('class default'));
});

test('getBiomeAdaptationNote returns biome-specific text with zero Mumbai/Chennai hardcoding', () => {
  for (const code of ['Cfb', 'BWh', 'BSh', 'Cfc', 'Dfc', 'Aw', 'Csa', 'Dfb', 'Cfa']) {
    const note = getBiomeAdaptationNote({ koppen_class: code });
    assert.ok(note.length > 30);
    assert.equal(note.includes('Mumbai'), false);
    assert.equal(note.includes('Chennai'), false);
  }
});
