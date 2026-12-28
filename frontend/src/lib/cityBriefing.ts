/**
 * lib/cityBriefing.ts — Canonical live dual-audience city briefing generator.
 *
 * Drives BOTH:
 *   - Dashboard compact Executive Brief (2–3 crisp sentences)
 *   - Deep Dive single-column Editorial City Briefing (3 flowing paragraphs)
 *
 * Every numeric value flows directly from `computeMitigatedImpacts()` + the active
 * city/projection payload so slider movement updates prose in 0ms with zero
 * contradiction against KPI cards, charts, or Excel exports.
 */

import { computeMitigatedImpacts } from './adaptationPhysics';
import type { UrbanProfileData } from '@/types/climate';

export interface CityBriefingInput {
  cityName: string;
  year: number | string;
  ssp: string;
  canopy: number;
  albedo: number;
  maxCanopyCap: number;
  maxRoofCap: number;
  canopyMax?: number;
  albedoMax?: number;
  lat?: number;
  koppen?: string;
  koppenLabel?: string;
  rhP95?: number;
  baseWbtEff?: number;
  baseTxx: number;
  baseTx5d: number;
  baseTmean?: number;
  baseP95?: number;
  baseHwDays: number;
  heatwave_days_exact?: number;
  baseWbt: number;
  baseDeaths: number;
  baseLossUsd: number;
  baseUhi?: number;
  gdpUsd?: number | null;
  population?: number | null;
  urbanProfile?: UrbanProfileData | null;
  aiAnalysis?: Record<string, string> | null;
}

export interface CityBriefingOutput {
  isMitigating: boolean;
  sliderPill: string;
  executiveSummary: string;
  overviewParagraph: string;
  adaptationParagraph: string;
  mechanismParagraph: string;
  forcingNote: string | null;
  liveMetrics: {
    coolingC: number;
    txxC: number;
    hwDays: number;
    wbtC: number;
    deaths: number;
    lossUsd: number;
    savedDeaths: number;
    savedLossUsd: number;
    savedHwDays: number;
  };
}

function fmtUsdShort(usd: number): string {
  const abs = Math.abs(usd);
  if (abs >= 1e12) return `$${(usd / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(usd / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(usd / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${Math.round(usd / 1e3)}K`;
  return `$${Math.round(usd).toLocaleString('en-US')}`;
}

function fmtPopCompact(pop: number | null | undefined): string | null {
  if (pop == null || !Number.isFinite(pop) || pop <= 0) return null;
  if (pop >= 1e6) return `${(pop / 1e6).toFixed(1)}M`;
  if (pop >= 1e3) return `${Math.round(pop / 1e3).toLocaleString('en-US')}K`;
  return String(Math.round(pop));
}

function formatFloodDriver(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const parts = raw
    .split(/[&,/+]|\band\b/i)
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  if (parts.length === 0) return null;
  const unique = Array.from(new Set(parts));
  const joined =
    unique.length === 1
      ? unique[0]
      : unique.length === 2
      ? `${unique[0]} and ${unique[1]}`
      : `${unique.slice(0, -1).join(', ')}, and ${unique[unique.length - 1]}`;
  const unreg = unique.some((p) => p.includes('riverine'))
    ? ' (unregulated Aqueduct 4.0 baseline — excludes local dam/levee control)'
    : '';
  return `${joined} flood exposure${unreg}`;
}

function getBiomeStrategyHint(koppen: string | undefined, waterWarn: boolean): string {
  const k = (koppen || '').trim().toUpperCase();
  if (k.startsWith('BW')) {
    return waterWarn
      ? 'xeriscape shade corridors and high-albedo cool roofs (limiting high-irrigation tree expansion under water stress)'
      : 'drought-tolerant shade corridors and high-albedo cool roofs';
  }
  if (k.startsWith('BS')) {
    return 'water-wise urban greening, shaded pedestrian corridors, and reflective roofs';
  }
  if (k === 'AF' || k === 'AM' || k === 'AW') {
    return 'high-albedo roofs paired with ventilated street-tree canopies to counter humid daytime sensible heat';
  }
  if (k === 'CFA' || k === 'CWA') {
    return 'expanded tree canopy shade and high-albedo roofs to dampen peak humid-summer heat load';
  }
  return 'targeted tree canopy coverage and reflective cool roofs';
}

export function buildCityBriefing(input: CityBriefingInput): CityBriefingOutput {
  const shortCity = input.cityName.split(',')[0]?.trim() || input.cityName;
  const effCanopy = Math.max(0, Math.min(input.canopy, input.maxCanopyCap));
  const effAlbedo = Math.max(0, Math.min(input.albedo, input.maxRoofCap));
  const isMitigating = effCanopy > 0 || effAlbedo > 0;
  const canopyMax = input.canopyMax ?? 1.2;
  const albedoMax = input.albedoMax ?? 0.8;
  const profile = input.urbanProfile ?? null;

  const imp = computeMitigatedImpacts({
    canopy: effCanopy,
    albedo: effAlbedo,
    canopyMax,
    albedoMax,
    lat: input.lat ?? 0,
    koppen: input.koppen,
    rhP95: input.rhP95,
    baseWbtEff: input.baseWbtEff,
    baseTxx: input.baseTxx,
    baseTx5d: input.baseTx5d,
    baseTmean: input.baseTmean ?? 20,
    baseP95: input.baseP95,
    baseHwDays: input.baseHwDays,
    heatwave_days_exact: input.heatwave_days_exact,
    baseWbt: input.baseWbt,
    baseDeaths: input.baseDeaths,
    baseLossUsd: input.baseLossUsd,
    baseUhi: input.baseUhi,
    gdpUsd: input.gdpUsd,
    population: input.population,
    builtUpPct: profile?.built_pct ?? null,
  });

  const savedDeaths = Math.max(0, Math.round(imp.savedDeaths));
  const savedLossUsd = Math.max(0, imp.savedLossUsd);
  const savedHwDays = Math.max(0, Math.round(input.baseHwDays - imp.mitHwDays));
  const wbtStatus =
    imp.mitWbt >= 35
      ? 'above the 35°C theoretical survivability cap'
      : imp.mitWbt >= 31
      ? 'above the 31°C empirical uncompensable limit (Vecellio et al., 2022)'
      : imp.mitWbt >= 28
      ? 'in the elevated danger buffer (assumed ≥28°C)'
      : 'below the 28°C heat-stress danger buffer';

  const sliderPill = isMitigating
    ? `Live scenario: +${effCanopy}% canopy · +${effAlbedo}% roof albedo`
    : 'Baseline: 0% canopy · 0% roof albedo';

  const activeClause = isMitigating
    ? `Active interventions (+${effCanopy}% canopy, +${effAlbedo}% roof albedo) deliver −${imp.cooling.toFixed(1)}°C peak cooling, cutting heatwave exposure by ${savedHwDays} ${savedHwDays === 1 ? 'day' : 'days'}/yr, protecting ${savedDeaths.toLocaleString('en-US')} lives/yr, and avoiding ${fmtUsdShort(savedLossUsd)}/yr in direct labor and macro loss.`
    : `Under the unmitigated baseline (0% canopy, 0% roof albedo), adjust the adaptation sliders up to city caps (+${input.maxCanopyCap}% canopy, +${input.maxRoofCap}% roof albedo) to model cooling and avoided losses in real time.`;

  // Dashboard: 2–3 crisp sentences, 0ms synced with KPI cards
  const executiveSummary =
    `By ${input.year} (${input.ssp}), ${shortCity} is projected to reach ${imp.mitTxx.toFixed(1)}°C Peak TXx with ${Math.round(imp.mitHwDays)} heatwave days/yr, ${Math.round(imp.mitDeaths).toLocaleString('en-US')} heatwave-attributable deaths/yr, and ${fmtUsdShort(imp.mitLossUsd)}/yr in direct labor and macro loss. ` +
    `${activeClause}`;

  // Deep Dive ¶1 — Plain-Language Overview
  const popStr = fmtPopCompact(input.population ?? profile?.pop_2025);
  const floodNote = formatFloodDriver(profile?.dominant_flood_type);
  const floodClause = floodNote
    ? ` Alongside extreme heat, ${shortCity} shows ${floodNote}${profile?.rx1day_mm != null ? ` (Rx1day ${profile.rx1day_mm.toFixed(0)} mm)` : ''}.`
    : '';
  const overviewParagraph =
    `For ${popStr ? `roughly ${popStr} residents in ` : ''}${shortCity}, ${input.year} under ${input.ssp} projects peak daytime temperatures of ${imp.mitTxx.toFixed(1)}°C (5-day peak mean ${imp.mitTx5d.toFixed(1)}°C) and ${Math.round(imp.mitHwDays)} days per year above the city's own historical 95th-percentile threshold. ` +
    `Peak wet-bulb temperature reaches ${imp.mitWbt.toFixed(1)}°C — ${wbtStatus}. ` +
    `Translated into human and economic terms, that exposure corresponds to an estimated ${Math.round(imp.mitDeaths).toLocaleString('en-US')} heatwave-attributable deaths/yr and ${fmtUsdShort(imp.mitLossUsd)}/yr in direct labor, reduced-form grid/infrastructure-stress, and macroeconomic loss (excluding insured physical asset damage, supply-chain cascades, VSL, and healthcare expenditure).${floodClause}`;

  // Deep Dive ¶2 — Live Adaptation & Mitigation Impact (0ms synced)
  const strategyHint = getBiomeStrategyHint((input.koppen ?? profile?.koppen_code) ?? undefined, Boolean(profile?.canopy_water_warning));
  const headroomCanopy = Math.max(0, input.maxCanopyCap - effCanopy);
  const headroomRoof = Math.max(0, input.maxRoofCap - effAlbedo);
  const adaptationParagraph = isMitigating
    ? `With the active sliders set to +${effCanopy}% urban canopy and +${effAlbedo}% reflective roof area (scaled directly from biome ceilings of ${canopyMax.toFixed(2)}°C canopy and ${albedoMax.toFixed(2)}°C albedo), dry-bulb peak heat drops by −${imp.cooling.toFixed(2)}°C (from ${input.baseTxx.toFixed(1)}°C down to ${imp.mitTxx.toFixed(1)}°C) and wet-bulb temperature shifts to ${imp.mitWbt.toFixed(1)}°C. ` +
      `Relative to the unmitigated ${input.year} baseline, this protects ${savedDeaths.toLocaleString('en-US')} lives/yr, avoids ${fmtUsdShort(savedLossUsd)}/yr in direct loss, and removes ${savedHwDays} heatwave ${savedHwDays === 1 ? 'day' : 'days'}/yr. ` +
      `Priority strategy for this climate zone emphasizes ${strategyHint}; remaining feasibility headroom is +${headroomCanopy}% canopy and +${headroomRoof}% roof albedo.`
    : `Currently displaying the unmitigated ${input.year} baseline (0% canopy, 0% roof albedo). Priority cooling levers for ${shortCity} focus on ${strategyHint}. ` +
      `Local feasibility constraints cap interventions at +${input.maxCanopyCap}% canopy and +${input.maxRoofCap}% reflective roof area (biome ceilings: ${canopyMax.toFixed(2)}°C canopy, ${albedoMax.toFixed(2)}°C albedo). Move either slider above to inspect live cooling, heatwave reduction, lives protected, and GDP preserved.`;

  // Deep Dive ¶3 — Climate Physics & Data Lineage (single-pass, zero duplicate metrics)
  const morphBits: string[] = [];
  if (profile?.lcz_label && profile.lcz_label !== 'Unclassified') morphBits.push(`${profile.lcz_label} (WUDAPT modal class) morphology`);
  if (profile?.built_pct != null) morphBits.push(`${profile.built_pct.toFixed(1)}% built cover`);
  if (profile?.building_height_avg_m != null) morphBits.push(`${profile.building_height_avg_m.toFixed(1)} m mean building height`);
  if (profile?.current_tree_canopy_pct != null) morphBits.push(`${profile.current_tree_canopy_pct.toFixed(1)}% baseline canopy`);
  if (profile?.current_surface_albedo != null) morphBits.push(`${profile.current_surface_albedo.toFixed(3)} surface albedo`);
  if (profile?.water_stress_score != null && profile.water_stress_status !== 'unknown') {
    const wsLabel = profile.water_stress_label ? ` (${profile.water_stress_label.replace(/[()]/g, '').trim()})` : '';
    morphBits.push(`water stress ${profile.water_stress_score.toFixed(1)}/5${wsLabel}`);
  } else if (profile) {
    morphBits.push('water stress unknown (no Aqueduct coverage)');
  }
  const koppenDisplay = [input.koppenLabel ?? profile?.koppen_label, input.koppen ?? profile?.koppen_code].filter(Boolean).join(' ');
  // Keep only non-redundant qualitative forcing context from causal_chain (never repeat morphology numbers)
  const rawCausal = input.aiAnalysis?.causal_chain?.replace(/\s+/g, ' ').trim() ?? '';
  const nonDupSentences = rawCausal
    .split(/(?<=[.!?])\s+/)
    .filter((s) => s.length > 0 && !/built|albedo|canopy|height|water stress|urban thermal amplification/i.test(s));
  const forcingNote = nonDupSentences.length > 0 ? nonDupSentences[0] : null;
  const forcingExtra = forcingNote ? ` ${forcingNote}` : '';
  const mechanismParagraph =
    `${shortCity} sits in a ${koppenDisplay || 'regional'} regime with ${morphBits.length ? morphBits.join(', ') : 'dense urban morphology'}, governing daytime sensible heat storage and nocturnal urban heat island retention.` +
    `${forcingExtra} ` +
    `Projections combine Copernicus ERA5 (2011–2020 analytical delta baseline; 1995–2024 decadal trend cards), the 12-model NASA NEX-GDDP-CMIP6 v2.0 offline cube (native SSP2-4.5 / SSP5-8.5, P50 median with P10–P90 spread; 7-model HighResMIP live fallback for out-of-cube, >2050, or SSP1-2.6), GHS-UCDB R2024A, and WRI Aqueduct 4.0 through Gasparrini (2017, β = 0.0801, LOOCV-calibrated unsaturated ΔT & 65% AF cap), Burke (2018) + Dunne (2013)/Kjellstrom (2018) WBGT labor blend (w = 0.35), and co-occurring Stull (2011) wet-bulb physics. Empirical country baselines use World Bank WDI / ILOSTAT non-agricultural labor, ICP PPP Capex ratios, and IEA / Pavanello (2021) AC anchors.`;

  return {
    isMitigating,
    sliderPill,
    executiveSummary,
    overviewParagraph,
    adaptationParagraph,
    mechanismParagraph,
    forcingNote,
    liveMetrics: {
      coolingC: imp.cooling,
      txxC: imp.mitTxx,
      hwDays: Math.round(imp.mitHwDays),
      wbtC: imp.mitWbt,
      deaths: Math.round(imp.mitDeaths),
      lossUsd: imp.mitLossUsd,
      savedDeaths,
      savedLossUsd,
      savedHwDays,
    },
  };
}
