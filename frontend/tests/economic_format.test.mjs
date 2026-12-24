import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// Read formatEconomicRange implementation from shared pure lib/formatters.ts
const formattersPath = path.resolve(__dirname, '../src/lib/formatters.ts');
const fileContent = fs.readFileSync(formattersPath, 'utf-8');

// Confirm ClimateDataContext re-exports formatEconomicRange
const contextPath = path.resolve(__dirname, '../src/context/ClimateDataContext.tsx');
assert.ok(
  fs.readFileSync(contextPath, 'utf-8').includes("export { formatEconomicRange } from '@/lib/formatters'"),
  'ClimateDataContext must re-export formatEconomicRange',
);

// Extract and strip TypeScript annotations for Node test runner
const fnMatch = fileContent.match(/export function formatEconomicRange[\s\S]*?\n\}/);
if (!fnMatch) {
  throw new Error('formatEconomicRange not found in ClimateDataContext.tsx');
}

const jsCode = fnMatch[0]
  .replace('export function formatEconomicRange(usd: number): string', 'function formatEconomicRange(usd)')
  .replace('(v: number, kDecimals = 0)', '(v, kDecimals = 0)');

const formatEconomicRange = new Function(`${jsCode}; return formatEconomicRange;`)();

test('formatEconomicRange - values below $1M formatted in thousands ($161K – $189K)', () => {
  // User example: $175,000 -> low: $161,000 ($161K), high: $189,000 ($189K)
  assert.equal(formatEconomicRange(175000), '$161K – $189K');

  // La Paz cold anomaly floor (~$170,595)
  // low: 156947.4 -> $157K, high: 184242.6 -> $184K
  assert.equal(formatEconomicRange(170595), '$157K – $184K');

  // $500,000 -> low: $460K, high: $540K
  assert.equal(formatEconomicRange(500000), '$460K – $540K');
});

test('formatEconomicRange - boundary crossing ($874K – $1.03M)', () => {
  // $950,000 -> low: 874000 ($874K), high: 1026000 ($1.03M)
  assert.equal(formatEconomicRange(950000), '$874K – $1.03M');
});

test('formatEconomicRange - values above $1M use 2 decimals so $2.12M ±8% never collapses to $2M – $2M', () => {
  assert.equal(formatEconomicRange(2120000), '$1.95M – $2.29M');
  assert.equal(formatEconomicRange(2190000), '$2.01M – $2.37M');
  assert.equal(formatEconomicRange(2433659), '$2.24M – $2.63M');
  assert.equal(formatEconomicRange(60000000), '$55.20M – $64.80M');
  assert.equal(formatEconomicRange(4944243439), '$4.55B – $5.34B');
});

test('formatEconomicRange - small $K bands never collapse to identical low/high strings', () => {
  const band = formatEconomicRange(4000);
  const [lo, hi] = band.split(' – ');
  assert.notEqual(lo, hi, `Expected distinct low/high for $4K, got: ${band}`);
});

test('formatEconomicRange - handles zero gracefully', () => {
  assert.equal(formatEconomicRange(0), '$0 – $0');
});
