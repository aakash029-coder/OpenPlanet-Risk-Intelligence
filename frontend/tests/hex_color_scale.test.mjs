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
  computeHexCoolingDeltaC,
  getCoolingLegendStops,
  computeLstColorScaleDomain,
  linearPercentile,
  lstTempToCssColor,
  getLstLegendStops,
  LST_MASKED_FILL_COLOR,
  buildHexGeometryBase,
  recolorHexGeoJson,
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

test('Adaptation map keeps baseline-locked TXx domain and supports per-hex WorldCover cooling + toggle', () => {
  const shifted = shiftColorScaleDomain([32.0, 36.0], 0.4);
  assert.deepEqual(shifted, [31.6, 35.6]);
  const shiftedStops = getLegendStops(shifted);
  assert.equal(shiftedStops[0].label, '31.6°');
  assert.equal(shiftedStops[4].label, '35.6°');

  // Zero cooling at baseline
  const denseBuilt = { built_pct: 85, tree_pct: 5, veg_pct: 5, bare_pct: 5, water_pct: 0 };
  const parkCell = { built_pct: 5, tree_pct: 75, veg_pct: 15, bare_pct: 5, water_pct: 0 };
  const openBare = { built_pct: 20, tree_pct: 5, veg_pct: 30, bare_pct: 45, water_pct: 0 };
  assert.equal(computeHexCoolingDeltaC(denseBuilt, 0, 20, 30), 0);
  // Cool roofs cool built-up cores more than forests
  assert.ok(computeHexCoolingDeltaC(denseBuilt, 1.0, 0, 40) > computeHexCoolingDeltaC(parkCell, 1.0, 0, 40));
  // Tree canopy cools open/bare ground more than already-forested parks
  assert.ok(computeHexCoolingDeltaC(openBare, 1.0, 40, 0) > computeHexCoolingDeltaC(parkCell, 1.0, 40, 0));
  // Offline fallback (null land-cover) returns uniform base cooling
  assert.equal(computeHexCoolingDeltaC({ built_pct: null, tree_pct: null }, 0.75, 10, 20), 0.75);
  // Cooling legend stops span 0.0° -> −max
  const coolStops = getCoolingLegendStops(1.2);
  assert.equal(coolStops.length, 5);
  assert.equal(coolStops[0].label, '0.0°');
  assert.equal(coolStops[4].label, '−1.2°');

  const mapSrc = fs.readFileSync(path.join(srcRoot, 'components/MapModule.tsx'), 'utf-8');
  assert.ok(mapSrc.includes('computeColorScaleDomain(baseTemps, backendDomain)'), 'Peak TXx ramp stays locked to unmitigated baseline');
  assert.ok(mapSrc.includes("hexMapMode"), 'MapModule must expose Peak TXx | Cooling ΔT mode');

  const canvasSrc = fs.readFileSync(path.join(srcRoot, 'components/map/MapCanvas.tsx'), 'utf-8');
  assert.ok(canvasSrc.includes('max-w-[312px]'), 'Legend card widened to prevent ellipsis clipping');
  assert.ok(canvasSrc.includes('Cooling ΔT'), 'Legend card exposes Cooling ΔT toggle');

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

test('LST P5–P95 scaling handles outlier-heavy Mumbai/Phoenix distributions without compressing the core', () => {
  // Mumbai-like distribution: 18 core cells 40–45°C + 2 extreme industrial roofs at 58.5°C
  const mumbaiVals = [
    36.2, 39.8, 40.4, 40.9, 41.2, 41.5, 41.8, 42.0, 42.1, 42.4,
    42.7, 43.0, 43.2, 43.5, 43.8, 44.1, 44.5, 45.0, 56.8, 58.5,
  ];
  const mumRes = computeLstColorScaleDomain(mumbaiVals);
  assert.ok(mumRes);
  assert.ok(mumRes.domain[1] < 57.5, `P95 should clip 58.5°C spike (got ${mumRes.domain[1]})`);
  assert.equal(mumRes.hasHighOutliers, true);
  const mumStops = getLstLegendStops(mumRes.domain, mumRes);
  assert.ok(mumStops[4].label.startsWith('≥'), `Expected ≥ prefix on clipped top tick, got ${mumStops[4].label}`);
  // Outlier roof clamps cleanly to top crimson stop (#E11D48 -> rgb(225, 29, 72))
  assert.equal(lstTempToCssColor(58.5, mumRes.domain), 'rgb(225, 29, 72)');

  // Phoenix-like desert distribution: cool parks vs blazing asphalt
  const phoenixVals = [
    38.0, 44.5, 46.2, 47.0, 48.1, 49.0, 49.6, 50.2, 50.8, 51.4,
    52.0, 52.6, 53.3, 54.0, 54.8, 55.5, 56.2, 57.0, 65.0, 66.5,
  ];
  const phxRes = computeLstColorScaleDomain(phoenixVals);
  assert.ok(phxRes);
  assert.ok(phxRes.domain[0] > 38.5 && phxRes.domain[1] < 66.0);
  assert.equal(phxRes.hasLowOutliers, true);
  assert.equal(phxRes.hasHighOutliers, true);
  const phxStops = getLstLegendStops(phxRes.domain, phxRes);
  assert.ok(phxStops[0].label.startsWith('≤'));
  assert.ok(phxStops[4].label.startsWith('≥'));
});

test('LST domain helper handles small towns (<5 cells), uniform flat scenes, and masked cells', () => {
  // Small town (3 cells) falls back to [min, max]
  const small = computeLstColorScaleDomain([28.0, 30.0, 32.0]);
  assert.ok(small);
  assert.deepEqual(small.domain, [28.0, 32.0]);
  assert.equal(small.hasLowOutliers, false);
  assert.equal(small.hasHighOutliers, false);

  // Uniform/flat scene (span < 0.5°C) pads symmetrically around median with zero NaN
  const flat = computeLstColorScaleDomain([30.0, 30.0, 30.1, 30.1, 30.2, 30.2]);
  assert.ok(flat);
  assert.ok(Number.isFinite(flat.domain[0]) && Number.isFinite(flat.domain[1]));
  assert.ok(Math.abs((flat.domain[1] - flat.domain[0]) - 2.0) < 0.05);
  assert.ok(lstTempToCssColor(30.1, flat.domain).startsWith('rgb('));
  assert.equal(computeLstColorScaleDomain([]), null);

  // Linear percentile edge check
  assert.equal(linearPercentile([10, 20, 30, 40], 50), 25);

  // Partial-coverage city: missing/cloud-masked hexes render neutral muted slate, never 0°C teal
  const entries = [
    { h3: 'hex_valid', baseTempC: 38.0, ring: [[0, 0], [1, 0], [1, 1], [0, 0]] },
    { h3: 'hex_masked', baseTempC: 38.5, ring: [[0, 0], [1, 0], [1, 1], [0, 0]] },
  ];
  const fc = recolorHexGeoJson(entries, [34, 42], 0, {
    mode: 'lst',
    lstCells: { hex_valid: { lst_c: 44.0, anomaly_c: 2.0 } },
    lstDomain: [39.0, 46.0],
  });
  const validFeat = fc.features.find((f) => f.properties.h3 === 'hex_valid');
  const maskedFeat = fc.features.find((f) => f.properties.h3 === 'hex_masked');
  assert.equal(validFeat.properties.isMasked, false);
  assert.equal(validFeat.properties.lst_c, 44.0);
  assert.equal(maskedFeat.properties.isMasked, true);
  assert.equal(maskedFeat.properties.lst_c, null);
  assert.equal(maskedFeat.properties.fillColor, LST_MASKED_FILL_COLOR);
  assert.notEqual(maskedFeat.properties.fillColor, 'rgb(45, 212, 191)'); // never 0°C teal

  // Verify top-left switcher & dynamic legend note are wired cleanly in MapCanvas
  const canvasSrc = fs.readFileSync(path.join(srcRoot, 'components/map/MapCanvas.tsx'), 'utf-8');
  assert.ok(canvasSrc.includes('Projected Heat') && canvasSrc.includes('Satellite Thermal'));
  assert.ok(canvasSrc.includes('Cooler') && canvasSrc.includes('Hotter (within city)'));
  assert.ok(canvasSrc.includes('Relative 2050 2m air-heat intensity (ERA5 + CMIP6). Ranks cooler → hotter zones within this city; drives KPIs & sliders.'));
  assert.ok(canvasSrc.includes('Observed ground & roof heat (100 m LST). Ranks relative hotspots on capture date—roofs/asphalt spike hotter than 2m air; diagnostic only.'));
  assert.ok(canvasSrc.includes('Masked (cloud/swath)'));
  assert.ok(canvasSrc.includes('Cloud/water masked in Landsat scene'));
  assert.ok(typeof buildHexGeometryBase === 'function');
});

test('MapLibre hex layer paint expressions never nest ["zoom"] inside ["case", ...]', async () => {
  const canvasSrc = fs.readFileSync(path.join(srcRoot, 'components/map/MapCanvas.tsx'), 'utf-8');

  // Extract paint blocks for openplanet-hex-fill and openplanet-hex-outline
  const fillMatch = canvasSrc.match(/id:\s*HEX_FILL_LAYER_ID[\s\S]*?paint:\s*(\{[\s\S]*?\n\s*\}),/);
  const outlineMatch = canvasSrc.match(/id:\s*HEX_OUTLINE_LAYER_ID[\s\S]*?paint:\s*(\{[\s\S]*?\n\s*\}),/);
  assert.ok(fillMatch && outlineMatch, 'Could not locate fill/outline paint blocks in MapCanvas.tsx');

  const fillPaint = new Function(`return (${fillMatch[1]});`)();
  const outlinePaint = new Function(`return (${outlineMatch[1]});`)();

  const containsZoom = (node) =>
    Array.isArray(node) && (node[0] === 'zoom' || node.some(containsZoom));

  for (const [layerName, paint] of [
    ['openplanet-hex-fill', fillPaint],
    ['openplanet-hex-outline', outlinePaint],
  ]) {
    for (const [prop, expr] of Object.entries(paint)) {
      if (containsZoom(expr)) {
        assert.ok(
          Array.isArray(expr) && (expr[0] === 'interpolate' || expr[0] === 'step'),
          `${layerName}.paint.${prop}: ["zoom"] must live inside a top-level "interpolate" or "step" expression`,
        );
        const zoomInput = expr[0] === 'interpolate' ? expr[2] : expr[1];
        assert.deepEqual(
          zoomInput,
          ['zoom'],
          `${layerName}.paint.${prop}: ["zoom"] must be the direct input to top-level "${expr[0]}"`,
        );
        // Ensure no nested ["zoom"] inside stop values or case branches
        const rest = expr[0] === 'interpolate' ? expr.slice(3) : expr.slice(2);
        assert.equal(
          rest.some(containsZoom),
          false,
          `${layerName}.paint.${prop}: nested ["zoom"] forbidden inside stop outputs`,
        );
      }
    }
  }

  // Validate full style against @maplibre/maplibre-gl-style-spec
  const styleSpec = await import('@maplibre/maplibre-gl-style-spec');
  const style = {
    version: 8,
    sources: {
      'openplanet-hex-source': {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      },
    },
    layers: [
      { id: 'openplanet-hex-fill', type: 'fill', source: 'openplanet-hex-source', paint: fillPaint },
      { id: 'openplanet-hex-outline', type: 'line', source: 'openplanet-hex-source', paint: outlinePaint },
    ],
  };
  const errors = styleSpec.validateStyleMin(style);
  assert.deepEqual(errors, [], `MapLibre style validation errors: ${JSON.stringify(errors)}`);
});
