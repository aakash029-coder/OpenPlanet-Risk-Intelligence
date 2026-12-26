import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

function loadTsModule(relPath) {
  const fullPath = path.join(srcRoot, relPath);
  const src = fs.readFileSync(fullPath, 'utf-8');
  const transpiled = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('exports', 'module', 'require', transpiled)(mod.exports, mod, () => {
    throw new Error(`Unexpected import in ${relPath}`);
  });
  return mod.exports;
}

const urlState = loadTsModule('lib/urlState.ts');

test('URL state round-trip encodes and restores Chennai +10/+11 2050 SSP2-4.5 Compare Pune', () => {
  const initial = {
    city: 'Chennai, India',
    lat: 13.0399,
    lng: 80.1949,
    year: '2050',
    ssp: 'SSP2-4.5',
    canopy: 10,
    albedo: 11,
    tab: 'Compare',
    compare: 'Pune',
  };

  const qs = urlState.serializeDashboardUrlParams('', initial).toString();
  const parsed = urlState.parseDashboardUrlState(qs);

  assert.equal(parsed.city, 'Chennai, India');
  assert.equal(parsed.lat, 13.0399);
  assert.equal(parsed.lng, 80.1949);
  assert.equal(parsed.year, '2050');
  assert.equal(parsed.ssp, 'SSP2-4.5');
  assert.equal(parsed.canopy, 10);
  assert.equal(parsed.albedo, 11);
  assert.equal(parsed.tab, 'Compare');
  assert.equal(parsed.compare, 'Pune');

  // Updating tab preserves all other keys
  const afterTab = urlState.serializeDashboardUrlParams(qs, { tab: 'Deep Dive' });
  assert.equal(afterTab.get('city'), 'Chennai, India');
  assert.equal(afterTab.get('canopy'), '10');
  assert.equal(afterTab.get('albedo'), '11');
  assert.equal(afterTab.get('compare'), 'Pune');
  assert.equal(afterTab.get('tab'), 'Deep Dive');

  // Setting canopy/albedo to 0 strips them cleanly
  const cleared = urlState.serializeDashboardUrlParams(afterTab, { canopy: 0, albedo: 0 });
  assert.equal(cleared.has('canopy'), false);
  assert.equal(cleared.has('albedo'), false);
});

test('URL state parser normalizes tab casing and rejects invalid values safely', () => {
  const p = urlState.parseDashboardUrlState(
    'tab=methodology&year=2099&ssp=INVALID&lat=999&lng=-200&canopy=150&albedo=-5',
  );
  assert.equal(p.tab, 'Methodology');
  assert.equal(p.year, null);
  assert.equal(p.ssp, null);
  assert.equal(p.lat, null);
  assert.equal(p.lng, null);
  assert.equal(p.canopy, 50);
  assert.equal(p.albedo, null);
});

test('URL state parses legacy coolRoof param and serializes canonically as albedo', () => {
  const legacy = urlState.parseDashboardUrlState('city=Moscow&canopy=5&coolRoof=8');
  assert.equal(legacy.canopy, 5);
  assert.equal(legacy.albedo, 8);
  const canonical = urlState.parseDashboardUrlState('city=Moscow&canopy=5&albedo=9');
  assert.equal(canonical.albedo, 9);
  const qs = urlState.serializeDashboardUrlParams('', { city: 'Moscow', canopy: 5, albedo: 8 }).toString();
  assert.match(qs, /\balbedo=8\b/);
  assert.doesNotMatch(qs, /coolRoof=/);
});
