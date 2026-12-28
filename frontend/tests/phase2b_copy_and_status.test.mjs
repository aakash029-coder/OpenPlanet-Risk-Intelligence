import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

function loadTs(relPath, mocks = {}) {
  const src = fs.readFileSync(path.join(srcRoot, relPath), 'utf-8');
  const transpiled = ts.transpileModule(src, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const mod = { exports: {} };
  new Function('exports', 'module', 'require', transpiled)(mod.exports, mod, (id) => {
    if (id in mocks) return mocks[id];
    throw new Error(`Unexpected import ${id} in ${relPath}`);
  });
  return mod.exports;
}

const assumed = loadTs('lib/assumedBands.ts');
const status = loadTs('lib/statusThresholds.ts', { './assumedBands': assumed });

test('shared statusThresholds aligns wet-bulb and infrastructure fragility (never green Stable when WBT >= 28C)', () => {
  // Below 28C and low CDD -> stable
  const cool = status.getInfrastructureStatus(24.0, 120);
  assert.equal(cool.survivabilityMarginLabel, 'Stable');
  assert.equal(cool.thermalOverloadLabel, 'Within Bounds');

  // Danger WBT (>=28C) with low CDD -> MUST override green "Within Bounds"
  const danger = status.getInfrastructureStatus(29.1, 120);
  assert.equal(danger.survivabilityMarginLabel, 'Danger (assumed ≥28°C)');
  assert.equal(danger.thermalOverloadDot, 'bg-[#E89B3C]');
  assert.ok(!danger.thermalOverloadLabel.includes('Within Bounds'));
  assert.ok(!danger.survivabilityMarginLabel.includes('Stable'));

  // Critical WBT (>=31C) with low CDD -> MUST escalate to Critical
  const crit = status.getInfrastructureStatus(32.0, 100);
  assert.equal(crit.survivabilityMarginLabel, 'Critical');
  assert.equal(crit.thermalOverloadDot, 'bg-[#E05252]');
  assert.ok(crit.thermalOverloadLabel.includes('Critical'));

  // 35C+ physiological limit
  assert.equal(status.getWetBulbStatus(35.0).label, '> 35°C · Critical Physiological Limit');
});

test('Phase 2B text/naming hygiene: zero stale ensemble, SE, TxX typo, or raw CI leaks', () => {
  const files = [
    'app/support/page.tsx',
    'app/terms/page.tsx',
    'components/MapCharts.tsx',
    'components/MapModule.tsx',
    'components/MapPanels.tsx',
    'components/ResearchModule.tsx',
    'components/ResearchComponents.tsx',
    'components/map/HistoricalErasPanel.tsx',
    'components/export/rawDataSheet.ts',
    'components/export/summarySheet.ts',
  ];
  for (const rel of files) {
    const src = fs.readFileSync(path.join(srcRoot, rel), 'utf-8');
    const codeOnly = src
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/\/\/.*$/gm, '')
      .split('\n')
      .filter((line) => !line.includes('.replace('))
      .join('\n');
    assert.ok(!/multi-model ensemble/i.test(codeOnly), `${rel} leaked 'multi-model ensemble'`);
    assert.ok(!codeOnly.includes('peak TxX'), `${rel} leaked 'peak TxX' typo`);
    assert.ok(!codeOnly.includes('±8% SE'), `${rel} leaked '±8% SE'`);
    assert.ok(!/total economic loss/i.test(codeOnly), `${rel} leaked 'total economic loss'`);
    assert.ok(!codeOnly.includes('CI:'), `${rel} leaked raw 'CI:' label`);
    assert.ok(!codeOnly.includes('(Extremely High (>80%))'), `${rel} leaked nested parentheses`);
  }
});

test('Phase 2B locks identical preset names, Data Lineage list, Grid Stress units, and Methodology §09', () => {
  const panels = fs.readFileSync(path.join(srcRoot, 'components/MapPanels.tsx'), 'utf-8');
  const roi = fs.readFileSync(path.join(srcRoot, 'components/ResearchComponents.tsx'), 'utf-8');
  for (const name of ['Baseline', 'Partial', 'Max Feasible']) {
    assert.ok(panels.includes(`'${name}'`), `MapPanels missing preset ${name}`);
    assert.ok(roi.includes(`'${name}'`), `ResearchComponents missing preset ${name}`);
  }
  assert.ok(roi.includes('0.50 scaling (assumed)') && roi.includes('0.30 scaling (assumed)'));
  assert.ok(roi.includes('TODO(science)'));

  const charts = fs.readFileSync(path.join(srcRoot, 'components/MapCharts.tsx'), 'utf-8');
  for (const srcName of ['ERA5', 'ERA5-HEAT', 'Open-Meteo', 'GHS-UCDB', 'WRI Aqueduct', 'OSM', 'UN WPP 2022', 'WHO', 'World Bank']) {
    assert.ok(charts.includes(srcName), `Scope & Caveats missing lineage entry ${srcName}`);
  }

  const deep = fs.readFileSync(path.join(srcRoot, 'components/ResearchModule.tsx'), 'utf-8');
  assert.ok(deep.includes('Heatwave-period CDD, base 18°C'));

  const meth = fs.readFileSync(path.join(srcRoot, 'components/MethodologyModule.tsx'), 'utf-8');
  assert.ok(meth.includes('Status / Source') && meth.includes('Sensitivity'));
  assert.ok(meth.includes('UCDB class defaults'));
});
