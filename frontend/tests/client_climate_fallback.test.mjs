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

const {
  isAllowedOpenMeteoUrl,
  extractClientFetchUrls,
  fetchEngineComputeWithFallback,
} = loadTsModule('lib/clientClimateFallback.ts');

const VALID_CMIP6_URL =
  'https://climate-api.open-meteo.com/v1/climate?latitude=24.7136&longitude=46.6753&start_date=2011-01-01&end_date=2050-12-31&models=MRI_AGCM3_2_S&daily=temperature_2m_max&timezone=auto';
const VALID_ERA5_URL =
  'https://archive-api.open-meteo.com/v1/archive?latitude=24.7136&longitude=46.6753&start_date=2011-01-01&end_date=2020-12-31&daily=temperature_2m_max&timezone=auto';

test('isAllowedOpenMeteoUrl strictly allows only Open-Meteo HTTPS endpoints', () => {
  assert.equal(isAllowedOpenMeteoUrl(VALID_CMIP6_URL, 'cmip6_url'), true);
  assert.equal(isAllowedOpenMeteoUrl(VALID_ERA5_URL, 'era5_url'), true);

  assert.equal(isAllowedOpenMeteoUrl(VALID_CMIP6_URL, 'era5_url'), false);
  assert.equal(isAllowedOpenMeteoUrl('http://climate-api.open-meteo.com/v1/climate?a=1', 'cmip6_url'), false);
  assert.equal(isAllowedOpenMeteoUrl('https://evil.example.com/v1/climate?a=1', 'cmip6_url'), false);
  assert.equal(isAllowedOpenMeteoUrl('https://climate-api.open-meteo.com/v1/other?a=1', 'cmip6_url'), false);
  assert.equal(isAllowedOpenMeteoUrl('https://user:pass@climate-api.open-meteo.com/v1/climate?a=1', 'cmip6_url'), false);
});

test('extractClientFetchUrls validates code and filters disallowed URLs', () => {
  assert.equal(extractClientFetchUrls({ code: 'RATE_LIMITED', cmip6_url: VALID_CMIP6_URL }), null);
  assert.equal(
    extractClientFetchUrls({ code: 'CLIENT_FETCH_REQUIRED', cmip6_url: 'https://evil.example.com/x' }),
    null,
  );
  assert.deepEqual(
    extractClientFetchUrls({
      code: 'CLIENT_FETCH_REQUIRED',
      cmip6_url: VALID_CMIP6_URL,
      era5_url: 'https://evil.example.com/bad',
    }),
    { cmip6_url: VALID_CMIP6_URL },
  );
});

test('fetchEngineComputeWithFallback fetches Open-Meteo directly and retries exactly once', async () => {
  const calls = [];
  const fakeFetch = async (url, init) => {
    calls.push({ url: String(url), body: init?.body ? JSON.parse(init.body) : null });
    if (calls.length === 1) {
      return new Response(
        JSON.stringify({
          status: 429,
          code: 'CLIENT_FETCH_REQUIRED',
          cmip6_url: VALID_CMIP6_URL,
          era5_url: VALID_ERA5_URL,
        }),
        { status: 429, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url === VALID_CMIP6_URL) {
      return new Response(
        JSON.stringify({
          daily_units: { temperature_2m_max: '°C' },
          daily: { time: ['2011-01-01'], temperature_2m_max_MRI_AGCM3_2_S: [35.1] },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    if (url === VALID_ERA5_URL) {
      return new Response(
        JSON.stringify({
          elevation: 612,
          daily: { time: ['2011-01-01'], temperature_2m_max: [34.2] },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      );
    }
    return new Response(JSON.stringify({ ok: true, city: 'Riyadh' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  const res = await fetchEngineComputeWithFallback(
    { city: 'Riyadh, Saudi Arabia', lat: 24.7136, lng: 46.6753, ssp: 'SSP2-4.5', year: '2050', canopy: 0, coolRoof: 0 },
    undefined,
    fakeFetch,
  );

  assert.equal(res.status, 200);
  const data = await res.json();
  assert.equal(data.city, 'Riyadh');
  assert.equal(calls.length, 4);
  const retryPayload = calls[3].body.payload.client_climate_payload;
  assert.deepEqual(retryPayload.cmip6, {
    daily: { time: ['2011-01-01'], temperature_2m_max_MRI_AGCM3_2_S: [35.1] },
  });
  assert.deepEqual(retryPayload.era5, {
    elevation: 612,
    daily: { time: ['2011-01-01'], temperature_2m_max: [34.2] },
  });
});

test('fetchEngineComputeWithFallback does not loop if retry also returns 429', async () => {
  let engineCalls = 0;
  const fakeFetch = async (url) => {
    if (url === '/api/engine') {
      engineCalls += 1;
      return new Response(
        JSON.stringify({
          status: 429,
          code: 'CLIENT_FETCH_REQUIRED',
          cmip6_url: VALID_CMIP6_URL,
        }),
        { status: 429, headers: { 'Content-Type': 'application/json' } },
      );
    }
    return new Response(
      JSON.stringify({ daily: { time: ['2011-01-01'], temperature_2m_max_MRI_AGCM3_2_S: [35.0] } }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    );
  };

  const res = await fetchEngineComputeWithFallback(
    { city: 'Riyadh', lat: 24.7136, lng: 46.6753, ssp: 'SSP2-4.5', year: '2050', canopy: 0, coolRoof: 0 },
    undefined,
    fakeFetch,
  );

  assert.equal(res.status, 429);
  assert.equal(engineCalls, 2);
});
