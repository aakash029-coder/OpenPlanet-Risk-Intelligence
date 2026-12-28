import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

const formattersSrc = fs.readFileSync(path.join(srcRoot, 'lib/formatters.ts'), 'utf-8');
const panelsSrc = fs.readFileSync(path.join(srcRoot, 'components/MapPanels.tsx'), 'utf-8');
assert.ok(
  panelsSrc.includes('formatAdaptationReason') && panelsSrc.includes('getCanopyCapCopy'),
  'MapPanels must re-export copy helpers from lib/formatters.ts',
);

const transpiled = ts.transpileModule(formattersSrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = { exports: {} };
new Function('exports', transpiled)(mod.exports);
const { formatAdaptationReason, getCanopyCapCopy } = mod.exports;

test('unknown water stress never renders 1.5/5 in adaptation recommendation copy', () => {
  const stale =
    'Current tree canopy is only 14.2% while baseline water stress is manageable (1.5/5). Expanding urban shade trees provides dual cooling.';
  const cleaned = formatAdaptationReason(stale, null, 'unknown');
  assert.ok(!cleaned.includes('1.5/5'), `Expected 1.5/5 removed, got: ${cleaned}`);
  assert.match(cleaned, /Aqueduct 4\.0 water-stress coverage is unavailable/i);

  const stale2 = 'Elevated pluvial flood risk with manageable water stress (1.5/5).';
  const cleaned2 = formatAdaptationReason(stale2, null, 'unknown');
  assert.ok(!cleaned2.includes('1.5/5'), `Expected 1.5/5 removed, got: ${cleaned2}`);

  const awkward1 =
    'Tree canopy (24.5%) and Aqueduct 4.0 water-stress coverage (unavailable) are relatively balanced. Focus on preserving existing green cover and upgrading dark roofs (albedo 0.142) in dense hotspots.';
  const fixed1 = formatAdaptationReason(awkward1, null, 'unknown');
  assert.ok(!fixed1.includes('unavailable) are relatively balanced'), `Got awkward copy: ${fixed1}`);
  assert.equal(
    fixed1,
    'Tree canopy is 24.5% (Aqueduct 4.0 water-stress coverage unavailable). Focus on preserving existing green cover and upgrading dark roofs (albedo 0.142) in dense hotspots.',
  );

  const awkward2 =
    'Tree canopy (24.5%) and water stress (1.5/5) are relatively balanced. Focus on preserving existing green cover.';
  const fixed2 = formatAdaptationReason(awkward2, null, 'unknown');
  assert.ok(!fixed2.includes('1.5/5') && !fixed2.includes('are relatively balanced'), `Got awkward copy: ${fixed2}`);
  assert.equal(
    fixed2,
    'Tree canopy is 24.5% (Aqueduct 4.0 water-stress coverage unavailable). Focus on preserving existing green cover.',
  );

  // When water stress IS known and >= 4.0, normalize "high" -> "extremely high" per WRI Aqueduct 4.0
  const real = 'Baseline water stress is high (4.2/5) with low surface albedo.';
  assert.equal(
    formatAdaptationReason(real, 4.2, 'known'),
    'Baseline water stress is extremely high (4.2/5) with low surface albedo.',
  );
  // Scores < 4.0 keep their real wording untouched
  const mod = 'Baseline water stress is medium-high (2.5/5) with low surface albedo.';
  assert.equal(formatAdaptationReason(mod, 2.5, 'known'), mod);
});

test('canopy cap badge and unknown water-stress helper text never contradict each other', () => {
  // Class default cap (30%) + unknown water stress
  const classDefaultCopy = getCanopyCapCopy(30, {
    water_stress_score: null,
    water_stress_status: 'unknown',
    canopy_water_warning: null,
  });
  assert.equal(classDefaultCopy.badgeSuffix, ' · class default');
  assert.equal(
    classDefaultCopy.helperText,
    'Unknown / No Aqueduct Coverage — using climate-class canopy default.',
  );
  assert.ok(!classDefaultCopy.helperText.includes('reflects open land only'));

  // Open-land derived cap (24%) + unknown water stress
  const openLandCopy = getCanopyCapCopy(24, {
    water_stress_score: null,
    water_stress_status: 'unknown',
    canopy_water_warning: null,
  });
  assert.equal(openLandCopy.badgeSuffix, ' · open land');
  assert.equal(
    openLandCopy.helperText,
    'Unknown / No Aqueduct Coverage — canopy cap reflects open land only.',
  );
});
