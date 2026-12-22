import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const hexLayerPath = path.resolve(__dirname, '../src/components/map/hexLayer.ts');
const hexLayerSrc = fs.readFileSync(hexLayerPath, 'utf-8');

// Extract pure scale/color helpers cleanly for node:test execution
const stripped = hexLayerSrc
  .replace(/import\s+[\s\S]*?;\n/, '')
  .replace(/export\s+type\s+H3Datum[\s\S]*?\};\n/, '')
  .replace(/export\s+interface\s+HexFeatureProperties[\s\S]*/, '')
  .replace(/const PALETTE:\s*Array<\[number,\s*number,\s*number\]>\s*=/g, 'const PALETTE =')
  .replace(/export\s+function\s+computeColorScaleDomain\([\s\S]*?\):\s*\[number,\s*number\]\s*\{/, 'function computeColorScaleDomain(temps, fallbackDomain) {')
  .replace(/export\s+function\s+tempToRgba\([\s\S]*?\):\s*\[number,\s*number,\s*number,\s*number\]\s*\{/, 'function tempToRgba(tempC, domain, alphaOverride) {')
  .replace(/export\s+function\s+tempToCssColor\(tempC:\s*number,\s*domain:\s*\[number,\s*number\]\):\s*string\s*\{/, 'function tempToCssColor(tempC, domain) {')
  .replace(/export\s+function\s+getLegendStops\([\s\S]*?\):\s*Array<\{[\s\S]*?\}>\s*\{/, 'function getLegendStops(domain) {')
  .replace(/const stops:\s*Array<\{[\s\S]*?\}>\s*=\s*\[\];/, 'const stops = [];');

const {
  computeColorScaleDomain,
  tempToRgba,
  tempToCssColor,
  getLegendStops,
} = new Function(`
  ${stripped}
  return { computeColorScaleDomain, tempToRgba, tempToCssColor, getLegendStops };
`)();

const ctxPath = path.resolve(__dirname, '../src/context/ClimateDataContext.tsx');
const ctxSrc = fs.readFileSync(ctxPath, 'utf-8');
const biomeFnMatch = ctxSrc.match(/export function getBiomeAdaptationNote[\s\S]*?\n\}/);
if (!biomeFnMatch) {
  throw new Error('getBiomeAdaptationNote not found in ClimateDataContext.tsx');
}
const biomeJs = biomeFnMatch[0]
  .replace(/export function getBiomeAdaptationNote\([\s\S]*?\):\s*string\s*\{/, 'function getBiomeAdaptationNote(climateIntelligence) {');
const getBiomeAdaptationNote = new Function(`${biomeJs}; return getBiomeAdaptationNote;`)();

test('computeColorScaleDomain brackets cool and hot cities without 34-46 clamp', () => {
  const dublinDomain = computeColorScaleDomain([23.8, 25.1, 27.6]);
  assert.ok(dublinDomain[0] <= 23.8);
  assert.ok(dublinDomain[1] >= 27.6);
  assert.equal((dublinDomain[1] - dublinDomain[0]) % 4, 0);

  const reykjavikDomain = computeColorScaleDomain([18.4, 19.6, 20.8]);
  assert.ok(reykjavikDomain[0] <= 18);
  assert.ok(reykjavikDomain[1] >= 21);
  assert.ok(reykjavikDomain[1] < 34);
  assert.equal((reykjavikDomain[1] - reykjavikDomain[0]) % 4, 0);

  const delhiDomain = computeColorScaleDomain([43.1, 45.4, 47.9]);
  assert.ok(delhiDomain[0] <= 43.1);
  assert.ok(delhiDomain[1] >= 47.9);
  assert.equal((delhiDomain[1] - delhiDomain[0]) % 4, 0);
});

test('legend stop colors exactly match tempToCssColor & cool hexes stay cool-toned', () => {
  const dublinDomain = computeColorScaleDomain([23.0, 25.5, 28.0]);
  const stops = getLegendStops(dublinDomain);
  assert.equal(stops.length, 5);
  assert.equal(stops[0].temp, dublinDomain[0]);
  assert.equal(stops[4].temp, dublinDomain[1]);
  const step = stops[1].temp - stops[0].temp;
  assert.ok(step >= 1 && Number.isInteger(step));
  for (let i = 1; i < stops.length; i++) {
    assert.equal(stops[i].temp - stops[i - 1].temp, step, 'Legend ticks must be evenly spaced integers');
  }
  for (const s of stops) {
    assert.equal(s.color, tempToCssColor(s.temp, dublinDomain));
  }

  // Cool Dublin hex (~27°C) must remain calmer/cooler than extreme Delhi heat (~47°C)
  const [dr, , db] = tempToRgba(27.0, dublinDomain);
  const delhiDomain = computeColorScaleDomain([43, 48]);
  const [hr, , hb] = tempToRgba(47.0, delhiDomain);
  assert.ok(db > hb, 'Cool city hex should retain higher blue channel than 47C extreme heat');
  assert.ok(dr >= 40 && hr >= 110);
});

test('getBiomeAdaptationNote returns biome-specific text with zero Mumbai/Chennai hardcoding', () => {
  for (const code of ['Cfb', 'BWh', 'BSh', 'Cfc', 'Dfc', 'Aw', 'Csa', 'Dfb', 'Cfa']) {
    const note = getBiomeAdaptationNote({ koppen_class: code });
    assert.ok(note.length > 30);
    assert.equal(note.includes('Mumbai'), false, `${code} note leaked Mumbai`);
    assert.equal(note.includes('Chennai'), false, `${code} note leaked Chennai`);
  }
});
