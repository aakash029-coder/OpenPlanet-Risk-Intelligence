import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { cellToBoundary, getResolution } from 'h3-js';
import ts from 'typescript';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const exportSrcPath = path.resolve(__dirname, '../src/lib/exportOpenData.ts');
const exportSrc = fs.readFileSync(exportSrcPath, 'utf-8');

const transpiled = ts.transpileModule(exportSrc, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const mod = { exports: {} };
new Function('exports', 'module', 'require', transpiled)(mod.exports, mod, (id) => {
  if (id === 'h3-js') return { cellToBoundary, getResolution };
  throw new Error(`Unexpected import ${id}`);
});
const {
  sanitizeFilenameSlug,
  buildExportFilename,
  buildExportJson,
  buildExportCsv,
  buildExportGeoJson,
} = mod.exports;

const SAMPLE_PAYLOAD = {
  city: 'New Delhi, India',
  lat: 28.6139,
  lng: 77.209,
  year: 2050,
  ssp: 'SSP2-4.5',
  adaptation: { canopy_pct: 15, cool_roof_pct: 20 },
  metrics: {
    peak_txx_c: 44.2,
    heatwave_days: 38,
    wbt_max_c: 29.8,
    attributable_deaths: 2150,
    economic_decay_usd: 4120000000,
    loss_label: 'Total Heat Loss',
    loss_scope: 'Burke macroeconomic + ILO outdoor labor',
  },
  climateIntelligence: { koppen_class: 'BSh' },
  hexes: [
    { hex: '88194e6d6bfffff', risk: 0.82, temp_c: 44.5 },
    { hex: '893da104b03ffff', risk: 0.74, temp_c: 43.7 },
  ],
};

test('filename builders produce deterministic clean slugs', () => {
  assert.equal(sanitizeFilenameSlug('São Paulo, Brazil'), 'sao-paulo-brazil');
  assert.equal(
    buildExportFilename('New Delhi, India', 2050, 'SSP2-4.5', 'geojson'),
    'openplanet-new-delhi-india-2050-ssp2-4-5.geojson',
  );
  assert.equal(
    buildExportFilename('London, United Kingdom', 2050, 'SSP2-4.5', 'csv', { iso3: 'GBR', ucdb_id: 5816 }),
    'openplanet-london-united-kingdom-gbr-5816-2050-ssp2-4-5.csv',
  );
  assert.equal(
    buildExportFilename('胶南, China', 2050, 'SSP2-4.5', 'json', { export_slug: 'location-chn-10469' }),
    'openplanet-location-chn-10469-2050-ssp2-4-5.json',
  );
});

const EXPECTED_LICENSE =
  'MIT (code) / Non-Commercial Research Only (upstream WHO GHO CC BY-NC-SA 3.0 IGO & Open-Meteo free tier; see DATA_LICENSE.md & /terms)';

test('buildExportJson outputs open schema, 7-model attribution, and &albedo= share link', () => {
  const parsed = JSON.parse(buildExportJson(SAMPLE_PAYLOAD));
  assert.equal(parsed.schema, 'openplanet-climate-export/v1');
  assert.equal(parsed.license, EXPECTED_LICENSE);
  assert.equal(parsed.coordinate_reference_system, 'WGS84 (EPSG:4326)');
  assert.equal(parsed.location.city, 'New Delhi, India');
  assert.match(parsed.attribution, /7-model CMIP6 HighResMIP/);
  assert.match(parsed.share_url, /&albedo=20/);
  assert.equal(parsed.parameters.adaptation.albedo_pct, 20);
  assert.equal(parsed.hexCells.length, 2);
  assert.equal(parsed.hexCells[0].hex_id, '88194e6d6bfffff');
});

test('cube-backed JSON/CSV/GeoJSON exports emit NEX-GDDP-CMIP6 v2.0 (CC0-1.0) and fallback-only Open-Meteo', () => {
  const cubePayload = {
    ...SAMPLE_PAYLOAD,
    city: 'Ahmedabad, India',
    cmip6_source: 'openplanet_cube_cmip6_v2_12models',
    ensemble_size: 12,
  };
  const j = JSON.parse(buildExportJson(cubePayload));
  assert.match(j.attribution, /12-model NEX-GDDP-CMIP6 v2\.0 \(CC0-1\.0\)/);
  assert.match(j.license, /CC0-1\.0/);
  assert.match(j.license, /fallback-only/);
  assert.match(j.license_notes, /fallback-only/);

  const csv = buildExportCsv(cubePayload);
  assert.match(csv, /12-model NEX-GDDP-CMIP6 v2\.0 \(CC0-1\.0\)/);
  assert.match(csv, /fallback-only/);

  const geo = JSON.parse(buildExportGeoJson(cubePayload));
  assert.match(geo.metadata.attribution, /12-model NEX-GDDP-CMIP6 v2\.0 \(CC0-1\.0\)/);
  assert.match(geo.metadata.attribution, /fallback-only/);
  assert.match(geo.metadata.license, /CC0-1\.0/);
});

test('buildExportCsv produces strictly rectangular RFC 4180 CSV rows with P10-P90 & no NaN/null leaks', () => {
  const payload = {
    ...SAMPLE_PAYLOAD,
    city: 'Ahmedabad, India',
    metrics: {
      ...SAMPLE_PAYLOAD.metrics,
      deaths_low: 1850,
      deaths_high: 2450,
      econ_loss_low: 3750000000,
      econ_loss_high: 4510000000,
      txx_low: 43.1,
      txx_high: 45.6,
    },
  };
  const csv = buildExportCsv(payload);
  const lines = csv.trim().split('\n');
  assert.equal(lines.length, 1 + 1 + 11 + 2); // header + metadata + 11 summary/P10-P90 metrics + 2 hex cells
  assert.match(lines[0], /^record_type,city,lat,lng,year,ssp,koppen_code/);
  assert.ok(lines[1].startsWith('metadata,"Ahmedabad, India",28.613900,77.209000,2050,SSP2-4.5,BSh,15,20,,export_metadata,'));
  assert.ok(lines[1].includes('share_url=https://openplanetrisk.com/dashboard?'));
  assert.ok(lines[1].includes('albedo=20'));
  assert.ok(lines[1].includes('7-model CMIP6 HighResMIP'));
  assert.ok(!/\bNaN\b|\bundefined\b/.test(csv));
  assert.match(lines[2], /^summary,"Ahmedabad, India",28\.613900,77\.209000,2050,SSP2-4\.5,BSh,15,20,,peak_txx_c,44\.2,degC,/);
  assert.match(csv, /deaths_p10,1850,deaths\/yr/);
  assert.match(csv, /econ_loss_p90_usd,4510000000,USD\/yr/);
  assert.match(lines[lines.length - 1], /^hex_cell,"Ahmedabad, India".*893da104b03ffff,hex_peak_txx_c,43\.7,degC,risk_weight=0\.74/);
});

test('buildExportGeoJson outputs valid RFC 7946 closed Polygon rings from H3 indices', () => {
  const geo = JSON.parse(buildExportGeoJson(SAMPLE_PAYLOAD));
  assert.equal(geo.type, 'FeatureCollection');
  assert.equal(geo.features.length, 2);
  const first = geo.features[0];
  assert.equal(first.type, 'Feature');
  assert.equal(first.geometry.type, 'Polygon');
  const ring = first.geometry.coordinates[0];
  assert.ok(ring.length >= 7);
  assert.deepEqual(ring[0], ring[ring.length - 1]);
  assert.equal(first.properties.hex_id, '88194e6d6bfffff');
  assert.equal(first.properties.h3_resolution, 8);
  assert.equal(geo.features[1].properties.h3_resolution, 9);
  assert.equal(first.properties.koppen_code, 'BSh');
  assert.equal(geo.metadata.license, EXPECTED_LICENSE);
});

test('buildExportGeoJson falls back cleanly to a Point Feature when hexes is empty', () => {
  const geo = JSON.parse(buildExportGeoJson({ ...SAMPLE_PAYLOAD, hexes: [] }));
  assert.equal(geo.type, 'FeatureCollection');
  assert.equal(geo.features.length, 1);
  assert.equal(geo.features[0].geometry.type, 'Point');
  assert.deepEqual(geo.features[0].geometry.coordinates, [77.209, 28.6139]);
});
