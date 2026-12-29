import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import React from 'react';
import { renderToBuffer } from '@react-pdf/renderer';
import * as h3 from 'h3-js';

const require = createRequire(import.meta.url);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const srcRoot = path.resolve(__dirname, '../src');

const moduleCache = new Map();

function loadTsModule(absPath) {
  if (moduleCache.has(absPath)) return moduleCache.get(absPath).exports;
  const src = fs.readFileSync(absPath, 'utf-8');
  const transpiled = ts.transpileModule(src, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
    },
    fileName: absPath,
  }).outputText;

  const mod = { exports: {} };
  moduleCache.set(absPath, mod);

  const localRequire = (spec) => {
    if (spec === 'react') return React;
    if (spec === 'react/jsx-runtime') return require('react/jsx-runtime');
    if (spec === '@react-pdf/renderer') return require('@react-pdf/renderer');
    if (spec === 'h3-js') return h3;
    let resolved;
    if (spec.startsWith('@/')) {
      resolved = path.join(srcRoot, spec.slice(2));
    } else if (spec.startsWith('.')) {
      resolved = path.resolve(path.dirname(absPath), spec);
    } else {
      return require(spec);
    }
    const candidates = [
      resolved,
      `${resolved}.ts`,
      `${resolved}.tsx`,
      path.join(resolved, 'index.ts'),
      path.join(resolved, 'index.tsx'),
    ];
    for (const c of candidates) {
      if (fs.existsSync(c) && fs.statSync(c).isFile()) {
        return loadTsModule(c);
      }
    }
    throw new Error(`Cannot resolve ${spec} from ${absPath}`);
  };

  new Function('exports', 'module', 'require', transpiled)(mod.exports, mod, localRequire);
  return mod.exports;
}

const adaptationPhysics = loadTsModule(path.join(srcRoot, 'lib/adaptationPhysics.ts'));
const reportData = loadTsModule(path.join(srcRoot, 'lib/reportData.ts'));
const methodologyContent = loadTsModule(path.join(srcRoot, 'lib/methodologyContent.ts'));
const qrCode = loadTsModule(path.join(srcRoot, 'components/pdf/qrCode.ts'));
const pdfModule = loadTsModule(path.join(srcRoot, 'components/ClimateReportPDF.tsx'));

function makeSampleCity(overrides = {}) {
  return {
    city_name: 'Chennai, India',
    lat: 13.0399,
    lng: 80.1949,
    ssp: 'SSP2-4.5',
    canopy_offset_pct: 0,
    albedo_offset_pct: 0,
    threshold_c: 35.4,
    tx5d_baseline_c: 37.2,
    txx_baseline_c: 39.4,
    cooling_offset_c: 0,
    gdp_usd: 112_000_000_000,
    population: 11_500_000,
    death_rate: 7.4,
    era5_humidity_p95: 82,
    elevation: 6,
    baseline: { baseline_mean_c: 28.9 },
    metadata: { data_lineage: 'empirical_api' },
    climateIntelligence: {
      koppen_class: 'Aw',
      koppen_label: 'Tropical Savanna',
      adaptation_params: { canopy_max_c: 1.05, albedo_max_c: 0.95, wbt_efficiency: 0.72 },
    },
    urban_profile: {
      ucdb_id: 7421,
      city_name: 'Chennai',
      country_name: 'India',
      iso3: 'IND',
      pop_2025: 11_500_000,
      area_km2: 890,
      pop_density_per_km2: 12921,
      global_pop_rank: 35,
      country_pop_rank: 4,
      country_city_count: 1500,
      global_density_percentile: 94.2,
      built_pct: 61.5,
      global_built_percentile: 88.0,
      building_height_avg_m: 8.4,
      lcz_code: 3,
      lcz_label: 'Compact Low-Rise',
      koppen_code: 'Aw',
      koppen_label: 'Tropical Savanna',
      utci_hot_days_1970: 210,
      utci_hot_days_1990: 229,
      utci_hot_days_2020: 255,
      utci_hot_days_delta_50yr: 45,
      gdp_nominal_usd: 112_000_000_000,
      gdp_per_capita_usd: 9739,
      gdp_year: 2024,
      hdi_2020: 0.69,
      hdi_tier: 'Medium',
      life_expectancy_2020: 71.2,
      hospitals_count: 120,
      hospitals_per_100k: 1.04,
      current_tree_canopy_pct: 14.2,
      current_surface_albedo: 0.16,
      water_stress_score: null,
      water_stress_status: 'unknown',
      water_stress_label: 'Unknown',
      mitigation_primary_action: 'Reflective Cool Roofs',
      mitigation_secondary_action: 'Shaded Transit Corridors',
      mitigation_reason:
        'Tree canopy (14.2%) and manageable water stress (1.5/5) are relatively balanced.',
      max_feasible_canopy_increase_pct: 15,
      paintable_roof_fraction_cap: 0.25,
      canopy_water_warning: false,
      source: 'ghs_ucdb_r2024a',
    },
    projections: [
      {
        year: 2030,
        source: 'cmip6_ensemble_2model',
        heatwave_days: 28,
        heatwave_days_exact: 27.84,
        peak_tx5d_c: 38.4,
        peak_txx_c: 40.6,
        mean_temp_c: 29.7,
        attributable_deaths: 510,
        economic_decay_usd: 1_450_000_000,
        wbt_max_c: 29.1,
        uhi_intensity_c: 3.1,
        grid_stress_factor: 325,
        survivability_status: 'DANGER',
        n_models: 2,
        region: 'South Asia',
      },
      {
        year: 2040,
        source: 'cmip6_ensemble_2model',
        heatwave_days: 34,
        heatwave_days_exact: 34.12,
        peak_tx5d_c: 39.0,
        peak_txx_c: 41.3,
        mean_temp_c: 30.2,
        attributable_deaths: 610,
        economic_decay_usd: 1_780_000_000,
        wbt_max_c: 29.7,
        uhi_intensity_c: 3.2,
        grid_stress_factor: 416,
        survivability_status: 'DANGER',
        n_models: 2,
        region: 'South Asia',
      },
      {
        year: 2050,
        source: 'cmip6_ensemble_2model',
        heatwave_days: 41,
        heatwave_days_exact: 41.24,
        peak_tx5d_c: 39.6,
        peak_txx_c: 42.1,
        mean_temp_c: 30.8,
        attributable_deaths: 742,
        economic_decay_usd: 2_120_000_000,
        economic_branch: 'science_v2_hybrid',
        loss_label: 'Direct labor & macro loss only',
        loss_scope: 'Excludes infrastructure and healthcare',
        wbt_max_c: 31.2,
        uhi_intensity_c: 3.4,
        grid_stress_factor: 528,
        survivability_status: 'CRITICAL',
        n_models: 2,
        region: 'South Asia',
        audit_trail: {
          climate_zone: {
            detected_zone: 'LETHAL_HUMID_ZONE',
            confidence: 0.92,
            diagnostic_flags: ['high_humidity_p95'],
            lethal_risk_days: 4,
            source: 'koppen_classifier',
          },
          mortality: {
            formula: 'D = Pop * (DR/1000) * (HW/365) * AF * V',
            variables: {
              DR: 7.4,
              HW_exact: 41.2412,
              dT_raw: 4.2,
              dT_eff: 3.019,
              RR: 1.2735,
              AF: 0.2147,
              V: 1.184,
              regime: 'TROPICAL_HUMID',
              regime_acclim: 0.95,
              hdi_modifier: 0.94,
              pct_over65: 7.8,
              pct_over65_source: 'socio_vault',
              age_decomposition: [
                { group: 'Elderly (65+)', share_pct: 61.5, baseline_rate_per_1000: 44.2 },
                { group: 'Working Age (15–64)', share_pct: 33.1, baseline_rate_per_1000: 3.2 },
                { group: 'Children (0–14)', share_pct: 5.4, baseline_rate_per_1000: 1.5 },
              ],
            },
            computation: '742.18',
            result: 742.18,
            source: 'gasparrini_2017_reduced_form',
          },
          economics: {
            formula: 'L = max(L_macro, L_acute) + 0.35 * min(L_macro, L_acute)',
            zone_adjustment: 'TROPICAL_HUMID AC shield',
            variables: {
              l_macro: 1_780_000_000,
              l_acute: 971_428_571,
              l_labor: 971_428_571,
              infra_shock: 410_000_000,
              blend_weight: 0.35,
              wbgt_shade_c: 33.72,
              heavy_loss_pct: 61.8,
              moderate_loss_pct: 52.3,
              light_loss_pct: 34.1,
              ac_shield: 0.145,
              s_outdoor: 0.358,
              gdp_per_capita: 9739,
            },
            adjustment_notes: ['Science v2 hybrid blend'],
            computation: '2120000000',
            result: 2_120_000_000,
            source: 'burke_2018_dunne_2013_kjellstrom_2018',
          },
          wetbulb: {
            formula: 'WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT',
            variables: {
              wbt_baseline_p95_c: 29.8,
              wbt_warming_delta_c: 1.4,
              tx5d_c: 39.6,
              rh_p95_context_pct: 82,
              survivability_cap: '35.0°C',
            },
            result: 31.2,
            capped: false,
            theoretical_uncapped: 31.2,
            lethal_risk_flag: true,
            theoretical_35c_flag: false,
            source: 'era5_cooccurring_wbt',
          },
        },
      },
    ],
    fetched_at: Date.now(),
    fetch_duration_ms: 42,
    ...overrides,
  };
}

test('active adaptation sliders propagate identically into reportData and shifted legend range', () => {
  const data = makeSampleCity();
  const model = reportData.buildReportModel(data, 2050, {
    canopyPct: 15,
    albedoPct: 6,
    colorScaleDomain: [39.5, 42.1],
    h3Resolution: 8,
    comparisonFailed: true,
    deepLinkUrl: 'https://openplanetrisk.com/dashboard?city=Chennai%2C+India&lat=13.0399&lng=80.1949&year=2050&ssp=SSP2-4.5&canopy=15&coolRoof=6',
  });

  const expected = adaptationPhysics.computeMitigatedImpacts({
    canopy: 15,
    albedo: 6,
    canopyMax: 1.05,
    albedoMax: 0.95,
    lat: 13.0399,
    koppen: 'Aw',
    rhP95: 82,
    baseWbtEff: 0.72,
    baseTxx: 42.1,
    baseTx5d: 39.6,
    baseTmean: 30.8,
    baseP95: 35.4,
    baseHwDays: 41,
    heatwave_days_exact: 41.24,
    baseWbt: 31.2,
    baseDeaths: 742,
    baseLossUsd: 2_120_000_000,
    baseUhi: 3.4,
    gdpUsd: 112_000_000_000,
    population: 11_500_000,
    builtUpPct: 61.5,
  });

  assert.ok(model);
  assert.equal(model.isAdapted, true);
  assert.equal(model.activeCanopyPct, 15);
  assert.equal(model.activeAlbedoPct, 6);
  assert.equal(model.activeScenario.deaths, expected.mitDeaths);
  assert.equal(model.activeScenario.savedDeaths, expected.savedDeaths);
  assert.ok(Math.abs(model.activeScenario.peakTxx - expected.mitTxx) < 1e-9);
  assert.ok(model.colorScaleDomain[1] < 42.1, 'legend max should shift down under active cooling');
  assert.equal(model.wbtTier.tier, 'Lethal Risk Threshold');
  assert.equal(model.comparisonFailed, true);
});

test('scientific guards: no HIGH for 2-model subset, no 1.5/5 leak, non-collapsing $M bands', () => {
  const data = makeSampleCity();
  const model = reportData.buildReportModel(data, 2050, {
    confidence: { tier: 'HIGH', historical_data_available: true, n_models: 2 },
  });

  assert.ok(model);
  assert.equal(model.confidence.tier, 'MODERATE', '2-model subset must NEVER emit HIGH tier');
  assert.equal(model.confidence.inputDataQuality, 'Verified');
  assert.equal(model.confidence.ensembleTier, 'MODERATE');
  assert.ok(!model.confidence.label.includes('HIGH'));

  // Missing Aqueduct water stress must never leak "1.5/5" or "relatively balanced"
  assert.ok(model.adaptationReason && !model.adaptationReason.includes('1.5/5'));
  assert.ok(!model.adaptationReason.includes('relatively balanced'));
  const wsRow = model.dataCoverageMatrix.find((r) => r.metric === 'Baseline Water Stress');
  assert.equal(wsRow.tag, 'Unavailable');
  assert.ok(wsRow.value.includes('Unknown'));

  // $M band must stay 2-decimal (never "$2M – $2M")
  const smallCity = makeSampleCity({
    projections: [{ ...makeSampleCity().projections[2], economic_decay_usd: 2_120_000 }],
  });
  const smallModel = reportData.buildReportModel(smallCity, 2050);
  assert.equal(smallModel.baselineScenario.econRange, '$1.95M – $2.29M');
});

test('canonical methodology content has all sections, datasets, references, and no stale ILO 2019', () => {
  assert.equal(methodologyContent.CANONICAL_METHODOLOGY_SECTIONS.length, 6);
  assert.equal(methodologyContent.UPSTREAM_DATASETS.length, 11);
  assert.equal(methodologyContent.PEER_REVIEWED_REFERENCES.length, 20);
  assert.equal(methodologyContent.WBT_THRESHOLD_LADDER.length, 5);
  const fullText = JSON.stringify(methodologyContent);
  assert.ok(!fullText.includes('ILO (2019)'), 'must not contain stale ILO (2019) citation');
  assert.ok(fullText.includes('NEX-GDDP-CMIP6 v2.0') && fullText.includes('Thrasher B.'));
  assert.ok(fullText.includes('MRI-AGCM3-2-S') && fullText.includes('MPI-ESM1-2-XR'));
});

test('pure-TS QR encoder builds valid square matrix with finder patterns', () => {
  const mat = qrCode.encodeQrMatrix('https://openplanetrisk.com/dashboard?city=Chennai&lat=13.04&lng=80.19');
  assert.ok(mat.length >= 21 && mat.length === mat[0].length);
  // Top-left finder pattern corners must be dark
  assert.equal(mat[0][0], true);
  assert.equal(mat[0][6], true);
  assert.equal(mat[6][0], true);
  assert.equal(mat[6][6], true);
  // Center of top-left 7x7 finder (3,3) must be dark
  assert.equal(mat[3][3], true);
});

test('real @react-pdf/renderer output generates valid 13-page %PDF- buffer with graceful null map', async () => {
  const data = makeSampleCity();
  const model = reportData.buildReportModel(data, 2050, {
    canopyPct: 10,
    albedoPct: 12,
    h3Resolution: 8,
    comparisonFailed: true,
    deepLinkUrl: 'https://openplanetrisk.com/dashboard?city=Chennai&lat=13.0399&lng=80.1949&year=2050&ssp=SSP2-4.5&canopy=10&coolRoof=12',
  });
  const doc = pdfModule.ClimateReport({
    m: model,
    mapImage: null,
    extras: {
      historicalEras: {
        era1: { label: '1995–2004', peak_temp: '37.1', avg_mean_temp: '28.5' },
        era2: { label: '2005–2014', peak_temp: '37.6', avg_mean_temp: '28.8' },
        era3: { label: '2015–2024', peak_temp: '38.2', avg_mean_temp: '29.2' },
      },
      aiAnalysis: { executive_thesis: 'Elevated coastal humid-heat risk requiring cool roofs and shaded transit.' },
    },
  });

  const buf = await renderToBuffer(doc);
  assert.ok(buf.length > 15_000, `PDF too small: ${buf.length} bytes`);
  assert.equal(buf.subarray(0, 5).toString('ascii'), '%PDF-');
  const pageMatches = buf.toString('latin1').match(/\/Type\s*\/Page\b/g) ?? [];
  assert.equal(pageMatches.length, 13, `Expected 13 pages, got ${pageMatches.length}`);
  const filename = pdfModule.buildReportFilename(model);
  assert.ok(filename.includes('IND_Chennai') && filename.includes('Adapted_C10_A12') && filename.endsWith('.pdf'));
});
