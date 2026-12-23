import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { cellToBoundary, getResolution } from 'h3-js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const exportSrcPath = path.resolve(__dirname, '../src/lib/exportOpenData.ts');
const exportSrc = fs.readFileSync(exportSrcPath, 'utf-8');

// Load pure formatters from exportOpenData.ts for node:test execution without needing tsx
const jsBody = exportSrc
  .replace(/import\s+[\s\S]*?from\s+'h3-js';\n/, '')
  .replace(/import\s+type[\s\S]*?;\n/, '')
  .replace(/export\s+interface\s+ExportOpenDataPayload\s*\{[\s\S]*?\n\}\n/, '')
  .replace(/export\s+function\s+sanitizeFilenameSlug\s*\(name:\s*string\):\s*string\s*\{/, 'function sanitizeFilenameSlug(name) {')
  .replace(/export\s+function\s+buildExportFilename\([\s\S]*?\):\s*string\s*\{/, 'function buildExportFilename(city, year, ssp, ext, disambig) {')
  .replace(/function\s+escapeCsvCell\(value:\s*unknown\):\s*string\s*\{/, 'function escapeCsvCell(value) {')
  .replace(/function\s+closeRingIfNeeded\(ring:\s*number\[\]\[\]\):\s*number\[\]\[\]\s*\{/, 'function closeRingIfNeeded(ring) {')
  .replace(/export\s+function\s+buildExportJson\(payload:\s*ExportOpenDataPayload\):\s*string\s*\{/, 'function buildExportJson(payload) {')
  .replace(/function\s+resolveH3Resolution\(hexId:\s*string\):\s*number\s*\{/, 'function resolveH3Resolution(hexId) {')
  .replace(/function\s+resolveKoppenCode\([\s\S]*?\):\s*string\s*\|\s*null\s*\{/, 'function resolveKoppenCode(ci, ciSnake) {')
  .replace(/export\s+function\s+buildExportCsv\(payload:\s*ExportOpenDataPayload\):\s*string\s*\{/, 'function buildExportCsv(payload) {')
  .replace(/const metricEntries:\s*Array<\[string,\s*number\s*\|\s*null,\s*string,\s*string\]>\s*=/, 'const metricEntries =')
  .replace(/const rows:\s*string\[\]\s*=/, 'const rows =')
  .replace(/export\s+function\s+buildExportGeoJson\(payload:\s*ExportOpenDataPayload\):\s*string\s*\{/, 'function buildExportGeoJson(payload) {')
  .replace(/const EXPORT_LICENSE_LABEL =/, 'const EXPORT_LICENSE_LABEL =')
  .replace(/type:\s*'Feature'\s+as\s+const,/g, "type: 'Feature',")
  .replace(/type:\s*'Polygon'\s+as\s+const,/g, "type: 'Polygon',")
  .replace(/export\s+function\s+triggerFileDownload[\s\S]*/, '');

const {
  sanitizeFilenameSlug,
  buildExportFilename,
  buildExportJson,
  buildExportCsv,
  buildExportGeoJson,
} = new Function(
  'cellToBoundary',
  'getResolution',
  `${jsBody}\nreturn { sanitizeFilenameSlug, buildExportFilename, buildExportJson, buildExportCsv, buildExportGeoJson };`,
)(cellToBoundary, getResolution);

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

test('buildExportJson outputs open schema and attribution metadata', () => {
  const parsed = JSON.parse(buildExportJson(SAMPLE_PAYLOAD));
  assert.equal(parsed.schema, 'openplanet-climate-export/v1');
  assert.equal(parsed.license, EXPECTED_LICENSE);
  assert.equal(parsed.coordinate_reference_system, 'WGS84 (EPSG:4326)');
  assert.equal(parsed.location.city, 'New Delhi, India');
  assert.equal(parsed.hexCells.length, 2);
  assert.equal(parsed.hexCells[0].hex_id, '88194e6d6bfffff');
});

test('buildExportCsv produces strictly rectangular RFC 4180 CSV rows', () => {
  const csv = buildExportCsv(SAMPLE_PAYLOAD);
  const lines = csv.trim().split('\n');
  assert.equal(lines.length, 1 + 1 + 5 + 2); // header + metadata + 5 summary metrics + 2 hex cells
  assert.match(lines[0], /^record_type,city,lat,lng,year,ssp,koppen_code/);
  assert.ok(lines[1].startsWith('metadata,"New Delhi, India",28.613900,77.209000,2050,SSP2-4.5,BSh,15,20,,export_metadata,'));
  assert.ok(lines[1].includes('Non-Commercial Research Only (upstream WHO GHO CC BY-NC-SA 3.0 IGO & Open-Meteo free tier'));
  assert.ok(lines[1].includes('sources=Copernicus ERA5, CMIP6 WCRP, WHO GHO, GHS-UCDB R2024A, Uber H3, OpenStreetMap ODbL'));
  assert.match(lines[2], /^summary,"New Delhi, India",28\.613900,77\.209000,2050,SSP2-4\.5,BSh,15,20,,peak_txx_c,44\.2,degC,/);
  assert.match(lines[lines.length - 1], /^hex_cell,"New Delhi, India".*893da104b03ffff,hex_peak_txx_c,43\.7,degC,risk_weight=0\.74/);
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
