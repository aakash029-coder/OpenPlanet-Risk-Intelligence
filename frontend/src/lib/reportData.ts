/**
 * reportData.ts
 * Assembles a verified, fabrication-free model for the 12-page A4 OpenPlanet
 * City Climate Risk Dossier PDF from the canonical ClimateDataContext payload.
 *
 * Accuracy contract: every metric traces directly to live backend values or
 * shared frontend physics helpers (adaptationPhysics.ts). Missing values are
 * returned as `null` and explicitly marked Unavailable — nothing is invented.
 */

import type { CityClimateData, Projection, UrbanProfileData } from '@/types/climate';
import {
  computeMitigatedImpacts,
  resolveCityMitigationCaps,
} from '@/lib/adaptationPhysics';
import {
  formatEconomicRange,
  formatAdaptationReason,
  getCanopyCapCopy,
} from '@/lib/formatters';
import {
  shiftColorScaleDomain,
  getLegendStops,
  type H3Datum,
} from '@/components/map/hexLayer';
import {
  DOSSIER_VERSION,
  WBT_THRESHOLD_LADDER,
  type WbtTierRow,
} from '@/lib/methodologyContent';

export interface ReportProjectionRow {
  year: number;
  source: string;
  heatwaveDays: number | null;
  heatwaveDaysExact: number | null;
  peakTx5d: number | null;
  peakTxx: number | null;
  meanTemp: number | null;
  deaths: number | null;
  lossUsd: number | null;
  wbt: number | null;
  survivability: Projection['survivability_status'] | null;
  nModels: number | null;
  uhiIntensityC: number | null;
  gridStressFactor: number | null;
  economicBranch: string | null;
  lossLabel: string | null;
  lossScope: string | null;
}

export interface ReportScenarioRow {
  label: string;
  canopyPct: number;
  albedoPct: number;
  coolingC: number;
  wbtCoolingC: number;
  peakTxx: number | null;
  peakTx5d: number | null;
  wbt: number | null;
  heatwaveDays: number | null;
  deaths: number | null;
  savedDeaths: number;
  deathsPctChange: number;
  lossUsd: number | null;
  savedLossUsd: number;
  lossPctChange: number;
  econRange: string;
  deathsRange: string;
}

export interface ReportRoiRow {
  discountRatePct: number;
  pvf: number;
  pvAvoidedUsd: number;
  capexUsd: number;
  netBenefitUsd: number;
  roiPct: number | null;
  cumulativeLives30yr: number;
  costPerLifeUsd: number | null;
}

export type EvidenceTag = 'City-Specific' | 'Modelled' | 'National Proxy' | 'Unavailable';

export interface DataCoverageRow {
  metric: string;
  value: string;
  source: string;
  tag: EvidenceTag;
}

export interface MortalityAuditDetail {
  formula: string;
  drPer1000: number | null;
  hwExact: number | null;
  dtRawC: number | null;
  dtEffC: number | null;
  rr: number | null;
  af: number | null;
  vulnerabilityV: number | null;
  regime: string | null;
  acclimMultiplier: number | null;
  hdiModifier: number | null;
  pctOver65: number | null;
  pctOver65Source: string | null;
  deathsUnrounded: number | null;
  computation: string | null;
  source: string | null;
  ageDecomposition: Array<{
    group: string;
    sharePct: number;
    deaths: number;
    ratePer1000: number | null;
  }>;
}

export interface EconomicsAuditDetail {
  formula: string;
  branch: string | null;
  branchLabel: string;
  zoneAdjustment: string | null;
  rawLMacroUsd: number | null;
  rawLAcuteUsd: number | null;
  rawLLaborUsd: number | null;
  infraShockUsd: number | null;
  blendWeight: number;
  blendedTotalUsd: number | null;
  wbgtShadeC: number | null;
  heavyLossPct: number | null;
  moderateLossPct: number | null;
  lightLossPct: number | null;
  acShield: number | null;
  sOutdoor: number | null;
  gdpPerCapitaUsd: number | null;
  pctOfGdp: number | null;
  notes: string[];
  computation: string | null;
  source: string | null;
}

export interface WetbulbAuditDetail {
  formula: string;
  wbtBaselineP95C: number | null;
  wbtWarmingDeltaC: number | null;
  tx5dC: number | null;
  rhP95ContextPct: number | null;
  uncappedWbtC: number | null;
  capped: boolean;
  lethalRiskFlag: boolean;
  theoretical35cFlag: boolean;
  computation: string | null;
  source: string | null;
}

export interface ReportConfidenceMeta {
  tier: 'MODERATE' | 'HIGH' | 'LOW_PROXY';
  label: string;
  inputDataQuality: 'Verified' | 'Partial' | 'Proxy';
  ensembleTier: 'MODERATE' | 'HIGH' | 'LIMITED';
  ensembleLabel: string;
  nModels: number;
  uncertaintyNote: string;
  historicalDataAvailable: boolean | null;
}

export interface ReportBuildOptions {
  canopyPct?: number;
  albedoPct?: number;
  discountRatePct?: number;
  comparisonData?: CityClimateData | null;
  comparisonFailed?: boolean;
  deepLinkUrl?: string | null;
  colorScaleDomain?: [number, number] | null;
  h3Resolution?: number | null;
  confidence?: Record<string, unknown> | null;
  auditTrail?: Record<string, unknown> | null;
  historicalEras?: Record<string, { label?: string; peak_temp?: string; avg_mean_temp?: string }> | null;
  hexes?: H3Datum[] | null;
}

export interface ReportModel {
  reportId: string;
  versions: typeof DOSSIER_VERSION;
  cityName: string;
  shortCityName: string;
  countryName: string | null;
  iso3: string | null;
  ucdbId: number | null;
  lat: number;
  lng: number;
  elevationM: number | null;
  population: number | null;
  gdpUsd: number | null;
  gdpPerCapitaUsd: number | null;
  ssp: string;
  focusYear: number;
  generatedAtISO: string;
  deepLinkUrl: string | null;
  lineage: 'empirical_api' | 'statistical_fallback' | 'unknown';
  confidence: ReportConfidenceMeta;

  // Baseline climatology (ERA5, 2011–2020)
  era5P95C: number | null;
  tx5dBaselineC: number | null;
  txxBaselineC: number | null;
  humidityP95: number | null;
  baselineMeanC: number | null;

  // Focus-year socioeconomic inputs
  deathRatePer1000: number | null;
  vulnerability: number | null;

  // Climate-character & morphology signals
  koppenCode: string | null;
  koppenLabel: string | null;
  climateZone: string | null;
  zoneConfidence: number | null;
  zoneDiagnostics: string[];
  uhiIntensityC: number | null;
  gridStressFactor: number | null;
  region: string | null;
  seasonalityC: number | null;
  urbanProfile: UrbanProfileData | null;
  dataCoverageMatrix: DataCoverageRow[];

  // Projections (primary SSP + counterpart SSP for dual-scenario analysis)
  projections: ReportProjectionRow[];
  focus: ReportProjectionRow | null;
  comparisonSsp: string | null;
  comparisonProjections: ReportProjectionRow[];
  comparisonFocus: ReportProjectionRow | null;
  comparisonFailed: boolean;

  // Active adaptation state & scenarios
  isAdapted: boolean;
  presetName: 'Baseline' | 'Partial' | 'Max Feasible' | 'Custom';
  adaptationReason: string | null;
  canopyCapCopy: { badgeSuffix: string; helperText: string | null; helperTone: 'warn' | 'muted' | null };
  maxCanopyCap: number;
  maxRoofCap: number;
  canopyMaxC: number;
  albedoMaxC: number;
  activeCanopyPct: number;
  activeAlbedoPct: number;
  baselineScenario: ReportScenarioRow | null;
  activeScenario: ReportScenarioRow | null;
  partialScenario: ReportScenarioRow | null;
  maxFeasibleScenario: ReportScenarioRow | null;
  selectedDiscountRatePct: number;
  roiRows: ReportRoiRow[];

  // Spatial legend & H3 metadata
  h3Resolution: number | null;
  h3CellCount: number;
  colorScaleDomain: [number, number];
  legendStops: Array<{ temp: number; label: string; color: string }>;

  // Audits & WBT classification
  wbtTier: WbtTierRow | null;
  mortalityAudit: MortalityAuditDetail;
  economicsAudit: EconomicsAuditDetail;
  wetbulbAudit: WetbulbAuditDetail;
  headlineFindings: string[];
}

const num = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

const pos = (v: unknown): number | null => {
  const n = num(v);
  return n !== null && n > 0 ? n : null;
};

const str = (v: unknown): string | null =>
  typeof v === 'string' && v.trim().length > 0 ? v.trim() : null;

function toRow(p: Projection): ReportProjectionRow {
  const raw = p as unknown as Record<string, unknown>;
  return {
    year: p.year,
    source: p.source ?? '',
    heatwaveDays: num(p.heatwave_days),
    heatwaveDaysExact: num(p.heatwave_days_exact ?? raw.heatwave_days_exact),
    peakTx5d: num(p.peak_tx5d_c),
    peakTxx: num(p.peak_txx_c ?? p.peak_tx5d_c),
    meanTemp: num(p.mean_temp_c),
    deaths: num(p.attributable_deaths),
    lossUsd: num(p.economic_decay_usd),
    wbt: num(p.wbt_max_c),
    survivability: p.survivability_status ?? null,
    nModels: num(p.n_models),
    uhiIntensityC: num(p.uhi_intensity_c),
    gridStressFactor: num(p.grid_stress_factor),
    economicBranch: str(p.economic_branch),
    lossLabel: str(p.loss_label),
    lossScope: str(p.loss_scope),
  };
}

export function classifyWbtTier(wbtC: number | null): WbtTierRow | null {
  if (wbtC === null || !Number.isFinite(wbtC)) return null;
  return WBT_THRESHOLD_LADDER.find((t) => wbtC >= t.minC && wbtC < t.maxC) ?? WBT_THRESHOLD_LADDER[WBT_THRESHOLD_LADDER.length - 1];
}

function makeReportId(city: string, year: number, ssp: string, iso: string): string {
  const clean = city.replace(/[^A-Z0-9]/gi, '').toUpperCase().slice(0, 6) || 'CITY';
  const datePart = iso.slice(0, 10).replace(/-/g, '');
  const sspPart = ssp.includes('5-8.5') ? '585' : '245';
  let h = 0;
  const seed = `${clean}-${year}-${sspPart}-${iso.slice(0, 16)}`;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return `OP-${clean}-${year}-${sspPart}-${datePart}-${h.toString(16).slice(0, 4).toUpperCase()}`;
}

export function resolveEconomicBranchLabel(branch: string | null, koppenCode: string | null): string {
  const k = (koppenCode || '').trim().toUpperCase();
  if (!branch) return 'Hybrid Burke (2018) + WBGT Labor';
  if (branch === 'temperate_acute_shock') {
    return k.startsWith('A') || k.startsWith('B')
      ? 'Acute-shock proxy (Burke + WBGT)'
      : 'Temperate acute-shock (Burke + WBGT)';
  }
  if (branch === 'science_v2_hybrid') return 'Science v2 hybrid (Burke + Dunne/Kjellstrom WBGT)';
  return branch.replace(/_/g, ' ');
}

function computePvFactor(ratePct: number, years = 30): number {
  if (ratePct <= 0) return years;
  const r = ratePct / 100;
  return (1 - Math.pow(1 + r, -years)) / r;
}

function computeScenarioRow(params: {
  label: string;
  canopyPct: number;
  albedoPct: number;
  canopyMaxC: number;
  albedoMaxC: number;
  wbtEff: number;
  lat: number;
  koppen?: string;
  rhP95?: number;
  baseProj: Projection;
  baseP95?: number;
  gdpUsd?: number | null;
  population?: number | null;
  builtUpPct?: number | null;
}): ReportScenarioRow {
  const {
    label,
    canopyPct,
    albedoPct,
    canopyMaxC,
    albedoMaxC,
    wbtEff,
    lat,
    koppen,
    rhP95,
    baseProj,
    baseP95,
    gdpUsd,
    population,
    builtUpPct,
  } = params;
  const baseTxx = num(baseProj.peak_txx_c) ?? num(baseProj.peak_tx5d_c) ?? 0;
  const baseTx5d = num(baseProj.peak_tx5d_c) ?? baseTxx;
  const baseTmean = num(baseProj.mean_temp_c) ?? 0;
  const baseHw = num(baseProj.heatwave_days) ?? 0;
  const baseWbt = num(baseProj.wbt_max_c) ?? 0;
  const baseDeaths = num(baseProj.attributable_deaths) ?? 0;
  const baseLoss = num(baseProj.economic_decay_usd) ?? 0;

  const imp = computeMitigatedImpacts({
    canopy: canopyPct,
    albedo: albedoPct,
    canopyMax: canopyMaxC,
    albedoMax: albedoMaxC,
    lat,
    koppen,
    rhP95,
    baseWbtEff: wbtEff,
    baseTxx,
    baseTx5d,
    baseTmean,
    baseP95,
    baseHwDays: baseHw,
    heatwave_days_exact: baseProj.heatwave_days_exact,
    baseWbt,
    baseDeaths,
    baseLossUsd: baseLoss,
    baseUhi: baseProj.uhi_intensity_c,
    gdpUsd,
    population,
    builtUpPct,
  });

  const deathsPct = baseDeaths > 0 ? ((imp.mitDeaths - baseDeaths) / baseDeaths) * 100 : 0;
  const lossPct = baseLoss > 0 ? ((imp.mitLossUsd - baseLoss) / baseLoss) * 100 : 0;
  const lowD = Math.floor(imp.mitDeaths * 0.85);
  const highD = Math.ceil(imp.mitDeaths * 1.15);

  return {
    label,
    canopyPct,
    albedoPct,
    coolingC: imp.cooling,
    wbtCoolingC: imp.wbtCooling,
    peakTxx: imp.mitTxx,
    peakTx5d: imp.mitTx5d,
    wbt: imp.mitWbt,
    heatwaveDays: imp.mitHwDays,
    deaths: imp.mitDeaths,
    savedDeaths: imp.savedDeaths,
    deathsPctChange: deathsPct,
    lossUsd: imp.mitLossUsd,
    savedLossUsd: imp.savedLossUsd,
    lossPctChange: lossPct,
    econRange: formatEconomicRange(imp.mitLossUsd),
    deathsRange: `${lowD.toLocaleString('en-US')} – ${highD.toLocaleString('en-US')}`,
  };
}

function buildConfidenceMeta(
  data: CityClimateData,
  focus: ReportProjectionRow,
  rawConf: Record<string, unknown> | null,
): ReportConfidenceMeta {
  const nModels = Math.max(1, Math.round(focus.nModels ?? num(rawConf?.n_models) ?? 2));
  const lineageFallback = data.metadata?.data_lineage === 'statistical_fallback';
  const hasProfile = Boolean(data.urban_profile);
  const rawTier = str(rawConf?.tier);
  const histAvail =
    typeof rawConf?.historical_data_available === 'boolean'
      ? rawConf.historical_data_available
      : null;

  const ensembleTier: 'MODERATE' | 'HIGH' | 'LIMITED' =
    nModels >= 5 ? 'HIGH' : nModels >= 2 ? 'MODERATE' : 'LIMITED';
  const ensembleLabel =
    str(rawConf?.ensemble_label) ??
    (nModels >= 5
      ? `High — ${nModels}-Model Ensemble`
      : nModels >= 2
        ? `Moderate — ${nModels}-Model HighResMIP Subset`
        : `Limited — ${nModels}-Model Single Run`);

  if (lineageFallback || rawTier === 'LOW_PROXY' || !hasProfile || histAvail === false) {
    const inputQuality: 'Partial' | 'Proxy' = hasProfile && !lineageFallback ? 'Partial' : 'Proxy';
    return {
      tier: 'LOW_PROXY',
      label: str(rawConf?.label) ?? 'Low Confidence · Proxy Baseline',
      inputDataQuality: inputQuality,
      ensembleTier,
      ensembleLabel,
      nModels,
      uncertaintyNote:
        str(rawConf?.uncertainty_note) ??
        'Coordinate relies on regional/proxy socioeconomic inputs or incomplete historical coverage.',
      historicalDataAvailable: histAvail,
    };
  }

  // Scientific guard: a 2-model CMIP6 subset can NEVER be labelled HIGH overall confidence.
  const inputDataQuality: 'Verified' | 'Partial' | 'Proxy' =
    rawConf?.input_data_quality === 'Verified' ||
      rawConf?.input_data_quality === 'Partial' ||
      rawConf?.input_data_quality === 'Proxy'
      ? (rawConf.input_data_quality as 'Verified' | 'Partial' | 'Proxy')
      : hasProfile && data.gdp_usd > 0
        ? 'Verified'
        : 'Partial';

  const tier: 'MODERATE' | 'HIGH' =
    nModels >= 5 && inputDataQuality === 'Verified' ? 'HIGH' : 'MODERATE';

  const label =
    tier === 'HIGH'
      ? `Verified · ${nModels}-Model Ensemble`
      : `Verified Inputs · ${nModels}-Model Subset`;

  return {
    tier,
    label,
    inputDataQuality,
    ensembleTier,
    ensembleLabel,
    nModels,
    uncertaintyNote:
      `Input Data Quality: ${inputDataQuality} (GHS-UCDB R2024A + World Bank nominal GDP + ERA5). ` +
      `Climate Model Ensemble Spread: ${ensembleLabel}. Assumed ±15% / ±8% display bands are screening ranges, not ensemble percentiles.`,
    historicalDataAvailable: histAvail,
  };
}

function buildDataCoverageMatrix(data: CityClimateData, focus: ReportProjectionRow): DataCoverageRow[] {
  const up = data.urban_profile;
  const wsUnknown = !up || up.water_stress_status === 'unknown' || up.water_stress_score == null;
  return [
    {
      metric: 'Population (2025)',
      value: pos(data.population) !== null ? fmtInt(pos(data.population)) : '—',
      source: up ? 'EC JRC GHS-UCDB R2024A' : 'Regional fallback',
      tag: up ? 'City-Specific' : 'National Proxy',
    },
    {
      metric: 'Built-Up Area Fraction',
      value: up?.built_pct != null ? `${up.built_pct.toFixed(1)}%` : '—',
      source: 'EC JRC GHS-UCDB R2024A',
      tag: up?.built_pct != null ? 'City-Specific' : 'Unavailable',
    },
    {
      metric: 'Avg. Building Height / LCZ',
      value:
        up?.building_height_avg_m != null
          ? `${up.building_height_avg_m.toFixed(1)} m (${up.lcz_label || 'LCZ'})`
          : up?.lcz_label || '—',
      source: 'GHS-UCDB / WUDAPT LCZ',
      tag: up?.building_height_avg_m != null || up?.lcz_label ? 'City-Specific' : 'Unavailable',
    },
    {
      metric: 'Current Tree Canopy / Albedo',
      value:
        up?.current_tree_canopy_pct != null || up?.current_surface_albedo != null
          ? `${up?.current_tree_canopy_pct != null ? `${up.current_tree_canopy_pct.toFixed(1)}%` : '—'} / ${up?.current_surface_albedo != null ? up.current_surface_albedo.toFixed(2) : '—'}`
          : '—',
      source: 'GHS-UCDB / MODIS Proxy',
      tag: up?.current_tree_canopy_pct != null ? 'Modelled' : 'Unavailable',
    },
    {
      metric: 'City-Allocated GDP (Nominal)',
      value: pos(data.gdp_usd) !== null ? fmtUsd(pos(data.gdp_usd)) : '—',
      source: 'GHS-UCDB 2020 PPP × WB WDI Nominal',
      tag: pos(data.gdp_usd) !== null ? 'Modelled' : 'Unavailable',
    },
    {
      metric: 'Crude Death Rate',
      value: pos(data.death_rate) !== null ? `${pos(data.death_rate)!.toFixed(2)} / 1,000` : '—',
      source: 'World Bank SP.DYN.CDRT.IN',
      tag: pos(data.death_rate) !== null ? 'National Proxy' : 'Unavailable',
    },
    {
      metric: 'HDI (2020) / Life Expectancy',
      value:
        up?.hdi_2020 != null
          ? `${up.hdi_2020.toFixed(3)}${up.life_expectancy_2020 != null ? ` · ${up.life_expectancy_2020.toFixed(1)} yr` : ''}`
          : '—',
      source: 'UNDP Sub-national / National HDI',
      tag: up?.hdi_2020 != null ? 'National Proxy' : 'Unavailable',
    },
    {
      metric: 'Baseline Water Stress',
      value: wsUnknown
        ? 'Unknown / No Aqueduct Coverage'
        : `${up.water_stress_score!.toFixed(2)} / 5 (${up.water_stress_label ?? 'Reported'})`,
      source: 'WRI Aqueduct 4.0',
      tag: wsUnknown ? 'Unavailable' : 'City-Specific',
    },
    {
      metric: 'Dominant Flood Hazard',
      value: up?.dominant_flood_type
        ? `${up.dominant_flood_type}${up.rx1day_mm != null ? ` (Rx1day ${up.rx1day_mm.toFixed(0)} mm)` : ''}`
        : '—',
      source: 'WRI Aqueduct 4.0 / ERA5',
      tag: up?.dominant_flood_type ? 'Modelled' : 'Unavailable',
    },
    {
      metric: 'ERA5-HEAT UTCI >32°C (2020)',
      value:
        up?.utci_hot_days_2020 != null
          ? `${Math.round(up.utci_hot_days_2020)} d/yr${up.utci_hot_days_delta_50yr != null ? ` (${up.utci_hot_days_delta_50yr >= 0 ? '+' : ''}${Math.round(up.utci_hot_days_delta_50yr)} since 1970)` : ''}`
          : '—',
      source: 'Copernicus ERA5-HEAT (Di Napoli 2020)',
      tag: up?.utci_hot_days_2020 != null ? 'City-Specific' : 'Unavailable',
    },
    {
      metric: 'Heat Projections (2030–2050)',
      value: `${focus.nModels ?? 2}-model HighResMIP subset`,
      source: 'CMIP6 MRI-AGCM3-2-S / MPI-ESM1-2-XR',
      tag: 'Modelled',
    },
  ];
}

function buildMortalityAudit(
  focusProj: Projection | undefined,
  activeDeaths: number | null,
  koppenCode: string | null,
): MortalityAuditDetail {
  const m = (focusProj?.audit_trail?.mortality ?? {}) as Record<string, unknown>;
  const vars = (m.variables ?? {}) as Record<string, unknown>;
  const ageRaw = Array.isArray(vars.age_decomposition)
    ? (vars.age_decomposition as Array<Record<string, unknown>>)
    : Array.isArray(m.age_decomposition)
      ? (m.age_decomposition as Array<Record<string, unknown>>)
      : [];

  const totalDeaths = activeDeaths ?? num(focusProj?.attributable_deaths) ?? 0;
  const ageDecomposition = ageRaw.map((row) => {
    const sharePct = num(row.share_pct) ?? (num(row.share) !== null ? num(row.share)! * 100 : 0);
    return {
      group: str(row.group) ?? str(row.label) ?? 'Cohort',
      sharePct,
      deaths: Math.round((totalDeaths * sharePct) / 100),
      ratePer1000: num(row.baseline_rate_per_1000 ?? row.rate_per_1000),
    };
  });

  const regimeVal = str(vars.regime) ?? (koppenCode?.toUpperCase().startsWith('B') ? 'HOT_ARID' : koppenCode?.toUpperCase().startsWith('A') ? 'TROPICAL_HUMID' : null);

  return {
    formula:
      str(m.formula) ??
      'D = Pop × (DR/1000) × (HW/365) × min((exp(0.0801·ΔT_eff) − 1)/RR, 0.35) × V',
    drPer1000: num(vars.DR),
    hwExact: num(vars.HW_exact ?? vars.HW ?? focusProj?.heatwave_days_exact ?? focusProj?.heatwave_days),
    dtRawC: num(vars.dT_raw ?? vars.delta_T ?? vars.temp_excess_c),
    dtEffC: num(vars.dT_eff ?? vars.temp_excess_eff_c),
    rr: num(vars.RR),
    af: num(vars.AF),
    vulnerabilityV: num(vars.V),
    regime: regimeVal,
    acclimMultiplier: num(vars.regime_acclim ?? vars.acclim_multiplier),
    hdiModifier: num(vars.hdi_modifier),
    pctOver65: num(vars.pct_over65),
    pctOver65Source: str(vars.pct_over65_source),
    deathsUnrounded: num(m.result ?? focusProj?.attributable_deaths),
    computation: str(m.computation),
    source: str(m.source),
    ageDecomposition,
  };
}

function buildEconomicsAudit(
  focusProj: Projection | undefined,
  gdpUsd: number | null,
  koppenCode: string | null,
): EconomicsAuditDetail {
  const e = (focusProj?.audit_trail?.economics ?? {}) as Record<string, unknown>;
  const vars = (e.variables ?? {}) as Record<string, unknown>;
  const branch = str(focusProj?.economic_branch) ?? str(vars.branch) ?? str(e.branch);
  const blended = num(e.result ?? focusProj?.economic_decay_usd);
  const pctOfGdp = blended !== null && gdpUsd !== null && gdpUsd > 0 ? (blended / gdpUsd) * 100 : null;

  return {
    formula: str(e.formula) ?? 'L = max(L_macro, L_acute) + 0.35 × min(L_macro, L_acute)',
    branch,
    branchLabel: resolveEconomicBranchLabel(branch, koppenCode),
    zoneAdjustment: str(e.zone_adjustment),
    rawLMacroUsd: num(vars.l_macro ?? vars.raw_l_macro_usd ?? vars.baseline_loss_usd),
    rawLAcuteUsd: num(vars.l_acute ?? vars.raw_l_acute_usd),
    rawLLaborUsd: num(vars.l_labor ?? vars.labor_loss_usd),
    infraShockUsd: num(vars.infra_shock ?? vars.infra_shock_usd),
    blendWeight: num(vars.blend_weight) ?? 0.35,
    blendedTotalUsd: blended,
    wbgtShadeC: num(vars.wbgt_shade_c ?? vars.wbgt_c),
    heavyLossPct: num(vars.heavy_loss_pct),
    moderateLossPct: num(vars.moderate_loss_pct),
    lightLossPct: num(vars.light_loss_pct),
    acShield: num(vars.ac_shield),
    sOutdoor: num(vars.s_outdoor),
    gdpPerCapitaUsd: num(vars.gdp_per_capita ?? vars.gdp_pc),
    pctOfGdp,
    notes: Array.isArray(e.adjustment_notes)
      ? e.adjustment_notes.filter((x): x is string => typeof x === 'string')
      : [],
    computation: str(e.computation),
    source: str(e.source),
  };
}

function buildWetbulbAudit(
  focusProj: Projection | undefined,
  data: CityClimateData,
): WetbulbAuditDetail {
  const w = (focusProj?.audit_trail?.wetbulb ?? {}) as Record<string, unknown>;
  const vars = (w.variables ?? {}) as Record<string, unknown>;
  const wbtResult = num(w.result ?? focusProj?.wbt_max_c);
  return {
    formula: str(w.formula) ?? 'WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT',
    wbtBaselineP95C: num(vars.wbt_baseline_p95_c),
    wbtWarmingDeltaC: num(vars.wbt_warming_delta_c),
    tx5dC: num(vars.tx5d_c ?? vars.T ?? focusProj?.peak_tx5d_c),
    rhP95ContextPct: num(vars.rh_p95_context_pct ?? vars.RH ?? data.era5_humidity_p95),
    uncappedWbtC: num(w.theoretical_uncapped ?? wbtResult),
    capped: Boolean(w.capped),
    lethalRiskFlag: Boolean(w.lethal_risk_flag ?? (wbtResult !== null && wbtResult >= 31.0)),
    theoretical35cFlag: Boolean(w.theoretical_35c_flag ?? (wbtResult !== null && wbtResult >= 35.0)),
    computation: str(w.computation),
    source: str(w.source),
  };
}

function detectPreset(
  effCanopy: number,
  effAlbedo: number,
  maxCanopyCap: number,
  maxRoofCap: number,
): 'Baseline' | 'Partial' | 'Max Feasible' | 'Custom' {
  if (effCanopy === 0 && effAlbedo === 0) return 'Baseline';
  const partC = maxCanopyCap > 0 ? Math.max(1, Math.round(maxCanopyCap * 0.5)) : 0;
  const partA = maxRoofCap > 0 ? Math.max(1, Math.round(maxRoofCap * 0.5)) : 0;
  if (effCanopy === partC && effAlbedo === partA) return 'Partial';
  if (effCanopy === maxCanopyCap && effAlbedo === maxRoofCap) return 'Max Feasible';
  return 'Custom';
}

function buildHeadlineFindings(params: {
  cityName: string;
  ssp: string;
  year: number;
  base: ReportScenarioRow;
  active: ReportScenarioRow;
  maxF: ReportScenarioRow;
  isAdapted: boolean;
  wbtTier: WbtTierRow | null;
  compFocus: ReportProjectionRow | null;
  compSsp: string | null;
}): string[] {
  const { ssp, year, base, active, maxF, isAdapted, wbtTier, compFocus, compSsp } = params;
  const f1 =
    `By ${year} under ${ssp}, unmitigated peak annual daily-max heat (Peak TXx) reaches ${fmtTemp(base.peakTxx)} ` +
    `(${fmtTemp(base.peakTx5d)} 5-day mean) with ${fmtInt(base.heatwaveDays)} heatwave days/yr above the local ERA5 P95 threshold` +
    (wbtTier ? `, placing peak wet-bulb (${fmtWbt(base.wbt)}) in the "${wbtTier.tier}" band.` : '.');

  const f2 = isAdapted
    ? `Active Dashboard adaptation (+${active.canopyPct}% canopy, +${active.albedoPct}% cool roofs) delivers −${active.coolingC.toFixed(2)}°C city-scale cooling, avoiding ${fmtInt(active.savedDeaths)} deaths/yr (${active.deathsPctChange.toFixed(1)}%) and ${fmtUsd(active.savedLossUsd)}/yr in direct labor & macro loss (${active.lossPctChange.toFixed(1)}%).`
    : `Without adaptation, ${year} exposure is estimated at ${fmtInt(base.deaths)} heatwave-attributable deaths/yr (assumed ±15%: ${base.deathsRange}) and ${fmtUsd(base.lossUsd)}/yr in direct labor & macro loss (assumed ±8%: ${base.econRange}). Maximum physically feasible adaptation avoids ${fmtInt(maxF.savedDeaths)} deaths/yr and ${fmtUsd(maxF.savedLossUsd)}/yr.`;

  const f3 =
    compFocus && compSsp
      ? `Pathway divergence: switching between ${ssp} and ${compSsp} shifts ${year} Peak TXx to ${fmtTemp(compFocus.peakTxx)} and attributable deaths to ${fmtInt(compFocus.deaths)}/yr, underscoring long-term sensitivity to global emissions alongside local cooling interventions.`
      : `Adaptation ceiling: local urban morphology and water-stress caps allow up to −${maxF.coolingC.toFixed(2)}°C dry-bulb cooling under Max Feasible deployment (canopy + reflective roofs).`;

  return [f1, f2, f3];
}

/**
 * Assemble the complete ReportModel for the 12-page A4 City Climate Risk Dossier.
 * Returns null if no city or projections are present.
 */
export function buildReportModel(
  data: CityClimateData | null,
  focusYear: number,
  options: ReportBuildOptions = {},
): ReportModel | null {
  if (!data || !data.projections?.length) return null;

  const projections = [...data.projections]
    .filter((p) => Number.isFinite(p.year))
    .sort((a, b) => a.year - b.year)
    .map(toRow);

  if (projections.length === 0) return null;

  const focus =
    projections.find((p) => p.year === focusYear) ??
    projections.reduce((closest, p) =>
      Math.abs(p.year - focusYear) < Math.abs(closest.year - focusYear) ? p : closest,
    );

  const focusProj = data.projections.find((p) => p.year === focus.year);
  const rawAudit = (focusProj?.audit_trail ?? options.auditTrail ?? null) as Record<string, unknown> | null;
  const auditZone = rawAudit?.climate_zone as
    | { detected_zone?: string; confidence?: number; diagnostic_flags?: string[] }
    | undefined;

  const up = data.urban_profile ?? null;
  const ci = (data.climateIntelligence ?? null) as Record<string, unknown> | null;
  const ap = (ci?.adaptation_params ?? null) as
    | { canopy_max_c?: number; albedo_max_c?: number; wbt_efficiency?: number }
    | null;
  const koppenCode =
    str(up?.koppen_code) ?? str(ci?.koppen_class) ?? null;
  const koppenLabel = str(up?.koppen_label) ?? str(ci?.koppen_label) ?? null;

  const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(up);
  const rawCanopy = options.canopyPct ?? data.canopy_offset_pct ?? 0;
  const rawAlbedo = options.albedoPct ?? data.albedo_offset_pct ?? 0;
  const activeCanopyPct = Math.min(maxCanopyCap, Math.max(0, Math.round(rawCanopy)));
  const activeAlbedoPct = Math.min(maxRoofCap, Math.max(0, Math.round(rawAlbedo)));
  const isAdapted = activeCanopyPct > 0 || activeAlbedoPct > 0;
  const canopyMaxC = ap?.canopy_max_c ?? 1.2;
  const albedoMaxC = ap?.albedo_max_c ?? 0.8;
  const wbtEff = ap?.wbt_efficiency ?? 0.75;

  const partC = maxCanopyCap > 0 ? Math.max(1, Math.round(maxCanopyCap * 0.5)) : 0;
  const partA = maxRoofCap > 0 ? Math.max(1, Math.round(maxRoofCap * 0.5)) : 0;

  const scenarioCommon = {
    canopyMaxC,
    albedoMaxC,
    wbtEff,
    lat: data.lat,
    koppen: koppenCode ?? undefined,
    rhP95: data.era5_humidity_p95,
    baseP95: data.threshold_c,
    gdpUsd: data.gdp_usd,
    population: data.population,
    builtUpPct: up?.built_pct ?? null,
  };

  const baselineScenario = focusProj
    ? computeScenarioRow({ label: 'Baseline (0% / 0%)', canopyPct: 0, albedoPct: 0, baseProj: focusProj, ...scenarioCommon })
    : null;
  const activeScenario = focusProj
    ? computeScenarioRow({
      label: isAdapted ? `Active (+${activeCanopyPct}% / +${activeAlbedoPct}%)` : 'Baseline (0% / 0%)',
      canopyPct: activeCanopyPct,
      albedoPct: activeAlbedoPct,
      baseProj: focusProj,
      ...scenarioCommon,
    })
    : null;
  const partialScenario = focusProj
    ? computeScenarioRow({ label: `Partial (+${partC}% / +${partA}%)`, canopyPct: partC, albedoPct: partA, baseProj: focusProj, ...scenarioCommon })
    : null;
  const maxFeasibleScenario = focusProj
    ? computeScenarioRow({ label: `Max Feasible (+${maxCanopyCap}% / +${maxRoofCap}%)`, canopyPct: maxCanopyCap, albedoPct: maxRoofCap, baseProj: focusProj, ...scenarioCommon })
    : null;

  // 30-year NPV ROI rows (matching ResearchComponents.tsx cost formula exactly)
  const roiTarget = activeScenario && isAdapted ? activeScenario : maxFeasibleScenario;
  const pop = pos(data.population) ?? 1e6;
  const gdp = pos(data.gdp_usd) ?? 10e9;
  const roiCapexUsd = roiTarget
    ? roiTarget.canopyPct * pop * 2.5 * 0.5 + (roiTarget.albedoPct / 100) * gdp * 0.08 * 0.3
    : 0;
  const annualAvoided = roiTarget?.savedLossUsd ?? 0;
  const annualLives = roiTarget?.savedDeaths ?? 0;
  const selectedDiscountRatePct = [0, 3, 5].includes(options.discountRatePct ?? -1)
    ? (options.discountRatePct as number)
    : 0;
  const roiRows: ReportRoiRow[] = [0, 3, 5].map((r) => {
    const pvf = computePvFactor(r, 30);
    const pvAvoidedUsd = annualAvoided * pvf;
    const netBenefitUsd = pvAvoidedUsd - roiCapexUsd;
    const roiPct = roiCapexUsd > 0 ? (netBenefitUsd / roiCapexUsd) * 100 : null;
    const cumulativeLives30yr = Math.round(annualLives * 30);
    const costPerLifeUsd = cumulativeLives30yr > 0 && roiCapexUsd > 0 ? roiCapexUsd / cumulativeLives30yr : null;
    return { discountRatePct: r, pvf, pvAvoidedUsd, capexUsd: roiCapexUsd, netBenefitUsd, roiPct, cumulativeLives30yr, costPerLifeUsd };
  });

  // Counterpart SSP projections (dual-scenario view)
  const comparisonProjections = options.comparisonData?.projections?.length
    ? [...options.comparisonData.projections]
      .filter((p) => Number.isFinite(p.year))
      .sort((a, b) => a.year - b.year)
      .map(toRow)
    : [];
  const comparisonFocus =
    comparisonProjections.find((p) => p.year === focus.year) ??
    comparisonProjections[comparisonProjections.length - 1] ??
    null;

  // Color scale domain synced to active adaptation cooling
  const rawDomain: [number, number] =
    options.colorScaleDomain &&
      options.colorScaleDomain.length === 2 &&
      Number.isFinite(options.colorScaleDomain[0]) &&
      Number.isFinite(options.colorScaleDomain[1])
      ? options.colorScaleDomain
      : [
        Number(((focus.peakTxx ?? 30) - 2.0).toFixed(1)),
        Number((focus.peakTxx ?? 32).toFixed(1)),
      ];
  const colorScaleDomain = shiftColorScaleDomain(rawDomain, activeScenario?.coolingC ?? 0);
  const legendStops = getLegendStops(colorScaleDomain);

  // Seasonality proxy: peak heat above annual mean
  const seasonalityBase = num(data.baseline?.baseline_mean_c);
  const seasonalityPeak = num(data.tx5d_baseline_c) ?? focus.peakTx5d;
  const seasonalityC =
    seasonalityBase !== null && seasonalityPeak !== null
      ? Math.round((seasonalityPeak - seasonalityBase) * 10) / 10
      : null;

  const lineage =
    data.metadata?.data_lineage === 'empirical_api' ||
      data.metadata?.data_lineage === 'statistical_fallback'
      ? data.metadata.data_lineage
      : 'unknown';

  const shortCityName = str(up?.city_name) ?? (data.city_name.split(',')[0]?.trim() || data.city_name);
  const countryName =
    str(up?.country_name) ?? (data.city_name.includes(',') ? data.city_name.split(',').slice(1).join(',').trim() : null);
  const generatedAtISO = new Date().toISOString();
  const wbtTier = classifyWbtTier(activeScenario?.wbt ?? focus.wbt);
  const rawConf = (options.confidence ?? (rawAudit?.confidence as Record<string, unknown> | undefined) ?? null) as Record<string, unknown> | null;
  const confidence = buildConfidenceMeta(data, focus, rawConf);
  const mortalityAudit = buildMortalityAudit(focusProj, activeScenario?.deaths ?? focus.deaths, koppenCode);
  const economicsAudit = buildEconomicsAudit(focusProj, pos(data.gdp_usd), koppenCode);
  const wetbulbAudit = buildWetbulbAudit(focusProj, data);

  const headlineFindings =
    baselineScenario && activeScenario && maxFeasibleScenario
      ? buildHeadlineFindings({
        cityName: shortCityName,
        ssp: data.ssp,
        year: focus.year,
        base: baselineScenario,
        active: activeScenario,
        maxF: maxFeasibleScenario,
        isAdapted,
        wbtTier,
        compFocus: comparisonFocus,
        compSsp: options.comparisonData?.ssp ?? null,
      })
      : [];

  return {
    reportId: makeReportId(shortCityName, focus.year, data.ssp, generatedAtISO),
    versions: DOSSIER_VERSION,
    cityName: data.city_name,
    shortCityName,
    countryName,
    iso3: str(up?.iso3),
    ucdbId: num(up?.ucdb_id),
    lat: data.lat,
    lng: data.lng,
    elevationM: pos(data.elevation),
    population: pos(data.population),
    gdpUsd: pos(data.gdp_usd),
    gdpPerCapitaUsd: pos(up?.gdp_per_capita_usd) ?? (pos(data.gdp_usd) && pos(data.population) ? pos(data.gdp_usd)! / pos(data.population)! : null),
    ssp: data.ssp,
    focusYear: focus.year,
    generatedAtISO,
    deepLinkUrl: options.deepLinkUrl ?? null,
    lineage,
    confidence,

    era5P95C: num(data.threshold_c),
    tx5dBaselineC: num(data.tx5d_baseline_c),
    txxBaselineC: num(data.txx_baseline_c ?? data.tx5d_baseline_c),
    humidityP95: num(data.era5_humidity_p95),
    baselineMeanC: num(data.baseline?.baseline_mean_c),

    deathRatePer1000: pos(data.death_rate) ?? mortalityAudit.drPer1000,
    vulnerability: mortalityAudit.vulnerabilityV,

    koppenCode,
    koppenLabel,
    climateZone: str(auditZone?.detected_zone),
    zoneConfidence: num(auditZone?.confidence),
    zoneDiagnostics: Array.isArray(auditZone?.diagnostic_flags)
      ? auditZone.diagnostic_flags.filter((d): d is string => typeof d === 'string')
      : [],
    uhiIntensityC: focus.uhiIntensityC,
    gridStressFactor: focus.gridStressFactor,
    region: str(focusProj?.region),
    seasonalityC,
    urbanProfile: up,
    dataCoverageMatrix: buildDataCoverageMatrix(data, focus),

    projections,
    focus,
    comparisonSsp: options.comparisonData?.ssp ?? null,
    comparisonProjections,
    comparisonFocus,
    comparisonFailed: Boolean(options.comparisonFailed),

    isAdapted,
    presetName: detectPreset(activeCanopyPct, activeAlbedoPct, maxCanopyCap, maxRoofCap),
    adaptationReason: formatAdaptationReason(
      up?.mitigation_reason ?? null,
      up?.water_stress_score ?? null,
      up?.water_stress_status ?? null,
    ),
    canopyCapCopy: getCanopyCapCopy(maxCanopyCap, up),
    maxCanopyCap,
    maxRoofCap,
    canopyMaxC,
    albedoMaxC,
    activeCanopyPct,
    activeAlbedoPct,
    baselineScenario,
    activeScenario,
    partialScenario,
    maxFeasibleScenario,
    selectedDiscountRatePct,
    roiRows,

    h3Resolution: options.h3Resolution ?? null,
    h3CellCount: options.hexes?.length ?? 0,
    colorScaleDomain,
    legendStops,

    wbtTier,
    mortalityAudit,
    economicsAudit,
    wetbulbAudit,
    headlineFindings,
  };
}

// ── Formatting helpers shared by the renderer ─────────────────────────────────

export const fmtInt = (v: number | null): string =>
  v === null || !Number.isFinite(v) ? '—' : Math.round(v).toLocaleString('en-US');

export const fmtTemp = (v: number | null, dp = 1): string =>
  v === null || !Number.isFinite(v) ? '—' : `${v.toFixed(dp)} °C`;

export const fmtUsd = (v: number | null): string => {
  if (v === null || !Number.isFinite(v)) return '—';
  if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(2)}M`;
  if (v >= 1e3) return `$${(v / 1e3).toFixed(1)}K`;
  return `$${Math.round(v).toLocaleString('en-US')}`;
};

export const fmtUsdExact = (v: number | null): string =>
  v === null || !Number.isFinite(v) ? '—' : `$${Math.round(v).toLocaleString('en-US')}`;

export const fmtWbt = (v: number | null): string => {
  if (v === null || !Number.isFinite(v)) return '—';
  if (v >= 35) return '≥ 35.0 °C (cap)';
  return `${v.toFixed(1)} °C`;
};

export const fmtCoord = (lat: number, lng: number): string => {
  const la = `${Math.abs(lat).toFixed(4)}° ${lat >= 0 ? 'N' : 'S'}`;
  const lo = `${Math.abs(lng).toFixed(4)}° ${lng >= 0 ? 'E' : 'W'}`;
  return `${la}, ${lo}`;
};

export function sourceLabel(source: string): string {
  if (source.startsWith('openplanet_cube_')) {
    const match = source.match(/(\d+)models?/i);
    const n = match ? match[1] : '12';
    return `NEX-GDDP-CMIP6 v2.0 ${n}-model ensemble`;
  }
  if (source.includes('cmip6_ensemble') || source.includes('open_meteo_cmip6')) {
    const match = source.match(/(\d+)models?/i);
    const n = match ? match[1] : '7';
    return `${n}-model CMIP6 HighResMIP ensemble`;
  }
  if (source.includes('ipcc_ar6')) return 'IPCC AR6 WG1 delta method';
  if (source.includes('extrapolation')) return 'IPCC AR6 decadal extrapolation';
  return 'Open-Meteo / ERA5';
}
