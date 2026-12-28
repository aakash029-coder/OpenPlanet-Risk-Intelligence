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

const { resolveTrustedClientIp, buildForwardedIpHeaders } = loadTsModule('lib/clientIp.ts');

const mkHeaders = (map) => ({
  get: (k) => map[k.toLowerCase()] ?? null,
});

test('resolveTrustedClientIp prefers x-vercel-forwarded-for and ignores cf-connecting-ip', () => {
  const ip = resolveTrustedClientIp(
    mkHeaders({
      'cf-connecting-ip': '1.2.3.4',
      'x-vercel-forwarded-for': '198.51.100.7, 10.0.0.1',
    }),
  );
  assert.equal(ip, '198.51.100.7');

  const ignoredCf = resolveTrustedClientIp(mkHeaders({ 'cf-connecting-ip': '1.2.3.4' }));
  assert.equal(ignoredCf, null);
});

test('resolveTrustedClientIp uses rightmost public x-forwarded-for hop', () => {
  const ip = resolveTrustedClientIp(
    mkHeaders({ 'x-forwarded-for': '203.0.113.99, 198.51.100.22, 10.0.0.5' }),
  );
  assert.equal(ip, '198.51.100.22');
  assert.deepEqual(
    buildForwardedIpHeaders(mkHeaders({ 'x-real-ip': '198.51.100.8' })),
    {
      'X-Forwarded-For': '198.51.100.8',
      'X-Real-IP': '198.51.100.8',
      'X-Vercel-Forwarded-For': '198.51.100.8',
    },
  );
});
