'use client';

import React from 'react';
import {
  formatDeathsRange,
  formatEconomicRange,
} from '@/context/ClimateDataContext';
import {
  formatNumber,
  formatCurrency,
  formatWetBulb,
} from '@/lib/format';
import type { UrbanProfileData } from '@/types/climate';
import type { Projection } from './SideBySideMathModal';
import { computeMitigatedImpacts } from '@/lib/adaptationPhysics';

// ── Types ──────────────────────────────────────────────────────────────────────

export interface CityResult {
  query: string;
  display_name: string;
  lat: number;
  lng: number;
  elevation: number;
  threshold_c: number;
  cooling_offset_c: number;
  era5_humidity_p95?: number;
  gdp_usd: number | null;
  population: number | null;
  projections: Projection[];
  baseline: { baseline_mean_c: number | null };
  climateIntelligence?: Record<string, unknown> | null;
  urban_profile?: UrbanProfileData | null;
  loading: boolean;
  error: string | null;
}

export interface CompareTableProps {
  okResults: CityResult[];
  compareYear: number;
  canopy: number;
  albedo: number;
  ssp: string;
  projA: Projection | null;
  projB: Projection | null;
  onMathModal: (p: { metricLabel: string; metricKey: string; valA: number | null; valB: number | null }) => void;
}

const fmt = (n: number | null | undefined, d = 1): string => formatNumber(n, d);
const fmtUSD = (n: number | null | undefined): string => formatCurrency(n);

function shortCityName(query: string): string {
  return query.split(',')[0]?.trim() || query;
}

function formatDetailDelta(
  valueA: number | null | undefined,
  valueB: number | null | undefined,
  nameA: string,
  nameB: string,
  unit: string,
  decimals = 1,
  prefix = '',
): string {
  if (valueA == null || valueB == null) return `${prefix}not comparable`;
  const roundedA = Number(valueA.toFixed(decimals));
  const roundedB = Number(valueB.toFixed(decimals));
  const delta = Math.abs(roundedA - roundedB);
  if (delta === 0) return `${prefix}Even`;
  return `${prefix}${roundedA > roundedB ? nameA : nameB} +${formatNumber(delta, decimals)}${unit}`;
}

function perCapitaDeathRate(deaths: number | null, city: CityResult): string | null {
  if (deaths == null || city.population == null || city.population <= 0) return null;
  return `${formatNumber(Math.round(deaths) / city.population * 100_000, 1)} / 100k`;
}

function gdpLossPercent(economicLoss: number | null, city: CityResult): string | null {
  if (economicLoss == null || city.gdp_usd == null || city.gdp_usd <= 0) return null;
  return `${formatNumber(economicLoss / city.gdp_usd * 100, 2)}% GDP`;
}

export function getBoundedUhiFallback(population: number | null | undefined): number {
  const pop = Math.max(100_000, population ?? 1_500_000);
  const scale = 0.72 + 0.14 * Math.log10(pop / 100_000);
  return Number(Math.min(6.0, Math.max(0.8, 3.2 * scale)).toFixed(1));
}

export function getMitigatedValue(
  baseValue: number | null | undefined,
  metricKey: string,
  baseHW: number,
  canopy: number,
  albedo: number,
  lat = 0,
  koppen?: string,
  canopyMax = 1.2,
  albedoMax = 0.8,
  ctx?: {
    proj?: Projection | null;
    city?: CityResult | null;
  },
): number | null {
  if (baseValue == null) return null;
  const proj = ctx?.proj ?? null;
  const city = ctx?.city ?? null;
  const baseWbtEff = (
    (city?.climateIntelligence as { adaptation_params?: { wbt_efficiency?: number } } | undefined)
      ?.adaptation_params?.wbt_efficiency
  );
  const imp = computeMitigatedImpacts({
    canopy,
    albedo,
    canopyMax,
    albedoMax,
    lat,
    koppen,
    rhP95: city?.era5_humidity_p95,
    baseWbtEff,
    baseTxx: proj?.peak_txx_c ?? proj?.peak_tx5d_c ?? baseValue,
    baseTx5d: proj?.peak_tx5d_c ?? baseValue,
    baseTmean: proj?.mean_temp_c ?? city?.baseline?.baseline_mean_c ?? 20,
    baseP95: city?.threshold_c,
    baseHwDays: baseHW,
    heatwave_days_exact: proj?.heatwave_days_exact,
    baseWbt: proj?.wbt_max_c ?? 24,
    baseDeaths: proj?.attributable_deaths ?? baseValue,
    baseLossUsd: proj?.economic_decay_usd ?? baseValue,
    baseUhi: proj?.uhi_intensity_c ?? 2.1,
    gdpUsd: city?.gdp_usd,
    population: city?.population,
    builtUpPct: city?.urban_profile?.built_pct ?? null,
  });
  if (['peak_txx_c', 'peak_tx5d_c', 'uhi_intensity_c'].includes(metricKey)) {
    return Math.max(0, baseValue - imp.cooling);
  }
  if (metricKey === 'wbt_max_c') return imp.mitWbt;
  if (metricKey === 'heatwave_days') return Math.max(0, Math.round(imp.mitHwDays));
  if (metricKey === 'attributable_deaths') return Math.round(baseValue * imp.deathRatio);
  if (metricKey === 'economic_decay_usd') return baseValue * imp.econRatio;
  return baseValue;
}

interface MetricConfig {
  key: string;
  label: string;
  subLabel: string;
  unit: string;
  fmt: (v: number) => string;
  fmtDelta: (d: number) => string;
  hasCalc: boolean;
}

const METRICS: MetricConfig[] = [
  {
    key: 'peak_txx_c',
    label: 'Peak TXx',
    subLabel: 'Annual peak daily max · CMIP6 + ERA5',
    unit: '°C',
    fmt: (v) => `${fmt(v)}°C`,
    fmtDelta: (d) => `+${fmt(d)}°C`,
    hasCalc: false,
  },
  {
    key: 'peak_tx5d_c',
    label: '5-Day Peak Mean (Tx5d)',
    subLabel: 'Sustained 5-day heat · Open-Meteo CMIP6',
    unit: '°C',
    fmt: (v) => `${fmt(v)}°C`,
    fmtDelta: (d) => `+${fmt(d)}°C`,
    hasCalc: false,
  },
  {
    key: 'heatwave_days',
    label: 'Heatwave Days',
    subLabel: 'Exceedance days > P95 · CMIP6 ensemble',
    unit: 'days/yr',
    fmt: (v) => `${Math.round(v)} ${Math.abs(Math.round(v)) === 1 ? 'day' : 'days'}/yr`,
    fmtDelta: (d) => `${d > 0 ? '+' : ''}${Math.round(d)} ${Math.abs(d) === 1 ? 'day' : 'days'}/yr`,
    hasCalc: false,
  },
  {
    key: 'wbt_max_c',
    label: 'Max Wet-Bulb',
    subLabel: 'Stull (2011) · ERA5 P95 humidity',
    unit: '°C',
    fmt: (v) => formatWetBulb(v),
    fmtDelta: (d) => `+${fmt(d)}°C`,
    hasCalc: false,
  },
  {
    key: 'uhi_intensity_c',
    label: 'Urban Heat Island (ΔT)',
    subLabel: 'Core-to-rural differential · Oke (1973, 1982)',
    unit: '°C',
    fmt: (v) => `+${fmt(v)}°C`,
    fmtDelta: (d) => `+${fmt(d)}°C`,
    hasCalc: false,
  },
  {
    key: 'attributable_deaths',
    label: 'Attributable Deaths',
    subLabel: 'Acute heat-only proxy · Gasparrini et al. (2017)',
    unit: 'est/yr',
    fmt: (v) => Math.round(v).toLocaleString('en-US'),
    fmtDelta: (d) => `+${Math.round(d).toLocaleString('en-US')}/yr`,
    hasCalc: true,
  },
  {
    key: 'economic_decay_usd',
    label: 'Economic Impact',
    subLabel: 'Reduced-form Burke + Dunne/Kjellstrom WBGT',
    unit: 'USD/yr',
    fmt: (v) => fmtUSD(v),
    fmtDelta: (d) => `+${fmtUSD(d)}`,
    hasCalc: true,
  },
];

function extractBaseMetric(proj: Projection, city: CityResult, metricKey: string): number | null {
  if (metricKey === 'peak_txx_c') {
    return proj.peak_txx_c ?? proj.peak_tx5d_c ?? null;
  }
  if (metricKey === 'uhi_intensity_c') {
    const raw = proj.uhi_intensity_c;
    if (typeof raw === 'number' && Number.isFinite(raw) && raw > 0 && raw <= 8.0) {
      return raw;
    }
    return getBoundedUhiFallback(city.population);
  }
  const val = (proj as unknown as Record<string, unknown>)[metricKey];
  return typeof val === 'number' && Number.isFinite(val) ? val : null;
}

function getKoppenBadge(city: CityResult, proj: Projection | null): string {
  const ucdbCode = city.urban_profile?.koppen_code;
  if (typeof ucdbCode === 'string' && ucdbCode.trim()) {
    return ucdbCode.trim();
  }
  const ci = city.climateIntelligence as { koppen_class?: unknown; zone_label?: unknown } | undefined;
  if (typeof ci?.koppen_class === 'string' && ci.koppen_class.trim()) {
    return ci.koppen_class.trim();
  }
  if (typeof proj?.climate_zone === 'string' && proj.climate_zone.trim()) {
    return proj.climate_zone.replace(/_/g, ' ');
  }
  return 'Global Grid';
}

function getPhysicalCaps(city: CityResult) {
  const profile = city.urban_profile;
  const canopyCap = profile?.max_feasible_canopy_increase_pct;
  const roofCap = profile?.paintable_roof_fraction_cap;
  return {
    canopy: canopyCap != null ? Math.max(5, Math.round(canopyCap)) : 50,
    roof: roofCap != null
      ? Math.max(5, Math.round(roofCap <= 1 ? roofCap * 100 : roofCap))
      : 100,
  };
}

function formatFloodTypes(raw: string | null | undefined): string {
  if (!raw?.trim()) return 'Not reported';
  const parts = raw.toLowerCase().split(/\s*(?:&|\/|,|\band\b)\s*/).filter(Boolean);
  const titled = parts.map((part) => part.charAt(0).toUpperCase() + part.slice(1));
  if (titled.length < 2) return titled[0] ?? 'Not reported';
  if (titled.length === 2) return `${titled[0]} and ${titled[1]}`;
  return `${titled.slice(0, -1).join(', ')}, and ${titled[titled.length - 1]}`;
}

export function CompareTable({
  okResults,
  compareYear,
  canopy,
  albedo,
  ssp,
  projA,
  projB,
  onMathModal,
}: CompareTableProps) {
  const hasMitigation = canopy > 0 || albedo > 0;
  const cityA = okResults[0];
  const cityB = okResults[1];
  const nameA = shortCityName(cityA.query);
  const nameB = shortCityName(cityB.query);

  const getMit = (v: number | null | undefined, k: string, hw = 0, city?: CityResult) => {
    const ci = city?.climateIntelligence as { koppen_class?: string; adaptation_params?: { canopy_max_c?: number; albedo_max_c?: number } } | undefined;
    const caps = city ? getPhysicalCaps(city) : { canopy: 50, roof: 100 };
    const proj = city === cityA ? projA : city === cityB ? projB : null;
    return getMitigatedValue(
      v,
      k,
      hw,
      Math.min(canopy, caps.canopy),
      Math.min(albedo, caps.roof),
      city?.lat ?? 0,
      typeof ci?.koppen_class === 'string' ? ci.koppen_class : undefined,
      ci?.adaptation_params?.canopy_max_c ?? 1.2,
      ci?.adaptation_params?.albedo_max_c ?? 0.8,
      { proj, city },
    );
  };

  const cityScenarios = [
    { city: cityA, proj: projA },
    { city: cityB, proj: projB },
  ].map(({ city, proj }) => {
    const baseTxx = proj ? extractBaseMetric(proj, city, 'peak_txx_c') : null;
    const baseDeaths = proj?.attributable_deaths ?? null;
    const baseEcon = proj?.economic_decay_usd ?? null;
    const baseHeatwaveDays = proj?.heatwave_days ?? null;
    const hw = baseHeatwaveDays ?? 0;
    const txx = hasMitigation ? getMit(baseTxx, 'peak_txx_c', hw, city) : baseTxx;
    const deaths = hasMitigation ? getMit(baseDeaths, 'attributable_deaths', hw, city) : baseDeaths;
    const econ = hasMitigation ? getMit(baseEcon, 'economic_decay_usd', hw, city) : baseEcon;
    const heatwaveDays = hasMitigation
      ? getMit(baseHeatwaveDays, 'heatwave_days', hw, city)
      : baseHeatwaveDays;

    return {
      city,
      proj,
      baseTxx,
      baseDeaths,
      baseEcon,
      txx,
      deaths,
      econ,
      heatwaveDays,
      gdpLossPct: econ != null && city.gdp_usd != null && city.gdp_usd > 0
        ? (econ / city.gdp_usd) * 100
        : null,
      coolingDelta: baseTxx != null && txx != null ? baseTxx - txx : null,
      avoidedDeaths: baseDeaths != null && deaths != null ? baseDeaths - deaths : null,
      avoidedLoss: baseEcon != null && econ != null ? baseEcon - econ : null,
    };
  });

  const rows = METRICS.map((m) => {
    const baseVals = okResults.map((r) => {
      const p = r.projections?.find((pr) => pr.year === compareYear);
      return p ? extractBaseMetric(p, r, m.key) : null;
    });
    const mitigatedVals = okResults.map((r, i) => {
      const p = r.projections?.find((pr) => pr.year === compareYear);
      return p ? getMit(baseVals[i], m.key, p.heatwave_days, r) : null;
    });
    const displayVals = hasMitigation ? mitigatedVals : baseVals;
    const vA = displayVals[0];
    const vB = displayVals[1];
    let compA = vA;
    let compB = vB;
    let deltaText: string | null = null;

    if (m.key === 'attributable_deaths' && vA != null && vB != null && cityA.population && cityB.population && cityA.population > 0 && cityB.population > 0) {
      compA = Number(((vA / cityA.population) * 100_000).toFixed(1));
      compB = Number(((vB / cityB.population) * 100_000).toFixed(1));
      const rateDiff = Number(Math.abs(compA - compB).toFixed(1));
      deltaText = rateDiff < 0.05 ? 'Even' : `${compA > compB ? nameA : nameB} +${fmt(rateDiff, 1)}/100k`;
    } else if (m.key === 'economic_decay_usd' && vA != null && vB != null && cityA.gdp_usd && cityB.gdp_usd && cityA.gdp_usd > 0 && cityB.gdp_usd > 0) {
      compA = Number(((vA / cityA.gdp_usd) * 100).toFixed(2));
      compB = Number(((vB / cityB.gdp_usd) * 100).toFixed(2));
      const pctDiff = Number(Math.abs(compA - compB).toFixed(2));
      deltaText = pctDiff < 0.01 ? 'Even' : `${compA > compB ? nameA : nameB} +${fmt(pctDiff, 2)}% GDP`;
    }

    const maxVal = Math.max(vA ?? 0, vB ?? 0);
    const maxComp = Math.max(compA ?? 0, compB ?? 0);
    const diff = compA != null && compB != null ? Math.abs(compA - compB) : null;
    const rawDiff = vA != null && vB != null ? Math.abs(vA - vB) : null;
    const leaderName =
      compA != null && compB != null
        ? Math.abs(compA - compB) < (m.key === 'economic_decay_usd' ? 0.01 : 0.05)
          ? 'Even'
          : compA > compB
          ? nameA
          : nameB
        : null;
    const barRatio =
      leaderName === 'Even' || diff == null || maxComp <= 0
        ? 0
        : Math.min(100, Math.round((diff / maxComp) * 100));

    return { m, baseVals, mitigatedVals, displayVals, maxVal, diff: rawDiff, compDiff: diff, deltaText, leaderName, barRatio };
  });

  const detailRows = [
    {
      key: 'water-stress',
      label: 'Water Stress',
      subLabel: 'UCDB water stress score and label',
      values: [cityA, cityB].map((city) => {
        const score = city.urban_profile?.water_stress_score;
        const status = city.urban_profile?.water_stress_status;
        const label = city.urban_profile?.water_stress_label;
        if (status === 'unknown' || score == null) return 'Unknown / No Aqueduct Coverage';
        const scoreText = `${fmt(score, 1)}/5`;
        return [scoreText, label].filter(Boolean).join(' · ');
      }),
      delta: formatDetailDelta(
        cityA.urban_profile?.water_stress_score,
        cityB.urban_profile?.water_stress_score,
        nameA,
        nameB,
        '/5',
      ),
    },
    {
      key: 'dominant-flood-risk',
      label: 'Dominant Flood Risk',
      subLabel: 'Dominant flood driver and Rx1day',
      values: [cityA, cityB].map((city) => {
        const profile = city.urban_profile;
        const flood = formatFloodTypes(profile?.dominant_flood_type);
        const floodLabel =
          profile?.dominant_flood_type && flood
            ? flood.toLowerCase().includes('riverine')
              ? `${flood} (Unregulated Aqueduct 4.0 baseline — excludes local dam/levee control)`
              : flood
            : null;
        const rx1day = profile?.rx1day_mm;
        return [
          floodLabel,
          rx1day == null ? null : `Rx1day ${fmt(rx1day, 1)} mm`,
        ].filter(Boolean).join(' · ') || 'Not reported';
      }),
      delta: formatDetailDelta(
        cityA.urban_profile?.rx1day_mm,
        cityB.urban_profile?.rx1day_mm,
        nameA,
        nameB,
        ' mm',
      ),
    },
    {
      key: 'adaptation-caps',
      label: 'Adaptation Caps',
      subLabel: 'Physical canopy and roof-albedo limits',
      values: [cityA, cityB].map((city) => {
        const profile = city.urban_profile;
        const caps = getPhysicalCaps(city);
        const canopy = profile?.max_feasible_canopy_increase_pct == null
          ? 'Canopy\u00A0cap not reported'
          : `Canopy\u00A0cap\u00A0+${caps.canopy}%`;
        const roof = profile?.paintable_roof_fraction_cap == null
          ? 'Roof\u00A0albedo\u00A0cap not reported'
          : `Roof\u00A0albedo\u00A0cap\u00A0+${caps.roof}%`;
        return `${canopy} · ${roof}`;
      }),
      delta: [
        formatDetailDelta(
          cityA.urban_profile?.max_feasible_canopy_increase_pct == null
            ? null
            : getPhysicalCaps(cityA).canopy,
          cityB.urban_profile?.max_feasible_canopy_increase_pct == null
            ? null
            : getPhysicalCaps(cityB).canopy,
          nameA,
          nameB,
          '%',
          0,
          'Canopy\u00A0cap\u00A0',
        ),
        formatDetailDelta(
          cityA.urban_profile?.paintable_roof_fraction_cap == null
            ? null
            : getPhysicalCaps(cityA).roof,
          cityB.urban_profile?.paintable_roof_fraction_cap == null
            ? null
            : getPhysicalCaps(cityB).roof,
          nameA,
          nameB,
          '%',
          0,
          'Roof\u00A0albedo\u00A0cap\u00A0',
        ),
      ].join(' · '),
    },
    {
      key: 'primary-mitigation',
      label: 'Primary Mitigation Action',
      subLabel: 'UCDB-recommended primary action',
      values: [cityA, cityB].map((city) => city.urban_profile?.mitigation_primary_action?.trim() || 'Not reported'),
      delta: (() => {
        const actA = cityA.urban_profile?.mitigation_primary_action?.trim();
        const actB = cityB.urban_profile?.mitigation_primary_action?.trim();
        if (actA && actB && actA.toLowerCase() === actB.toLowerCase()) return 'Same';
        return '—';
      })(),
      plainDelta: true,
    },
  ];

  const branchLabel = (branch: string | undefined, city?: CityResult) => {
    if (!branch) return 'not reported';
    const koppen = String(
      city?.urban_profile?.koppen_code ??
        (city?.climateIntelligence as { koppen_class?: string } | null | undefined)?.koppen_class ??
        '',
    ).trim().toUpperCase();
    const isWarmBiome = koppen.startsWith('A') || koppen.startsWith('B');
    const labels: Record<string, string> = {
      science_v2_hybrid: 'hybrid chronic–acute',
      temperate_acute_shock: isWarmBiome ? 'acute-shock' : 'temperate acute-shock',
      cool_anomaly_floor: 'cool-anomaly disruption floor',
    };
    return labels[branch] ?? branch.replace(/_/g, ' ');
  };
  const pathwayA = branchLabel(projA?.economic_branch, cityA);
  const pathwayB = branchLabel(projB?.economic_branch, cityB);
  const pathwayComparison = pathwayA === pathwayB
    ? `Both projections use the ${pathwayA} economic pathway.`
    : `Economic pathways differ: ${cityA.query} uses ${pathwayA}; ${cityB.query} uses ${pathwayB}.`;
  const percentText = (value: number | null) => value == null ? 'not available' : `${fmt(value, 2)}%`;
  const countText = (value: number | null, unit: string) => value == null
    ? 'not available'
    : `${formatNumber(Math.round(value), 0)} ${unit}`;
  const profileSummary = (city: CityResult) => {
    const profile = city.urban_profile;
    if (!profile) return 'UCDB morphology and hydrology not reported.';
    const parts = [
      profile.lcz_label ? `LCZ ${profile.lcz_label}` : 'LCZ not reported',
      profile.built_pct == null ? 'built cover not reported' : `${fmt(profile.built_pct, 1)}% built`,
      profile.current_tree_canopy_pct == null ? 'baseline canopy not reported' : `${fmt(profile.current_tree_canopy_pct, 1)}% baseline canopy`,
      profile.current_surface_albedo == null ? 'baseline albedo not reported' : `${fmt(profile.current_surface_albedo, 3)} baseline albedo`,
      profile.water_stress_status === 'unknown' || profile.water_stress_score == null
        ? 'water stress unknown (no Aqueduct coverage)'
        : `water stress ${fmt(profile.water_stress_score, 1)}/5${profile.water_stress_label ? ` (${profile.water_stress_label.replace(/[()]/g, '').trim()})` : ''}`,
      profile.dominant_flood_type
        ? (() => {
            const floodText = formatFloodTypes(profile.dominant_flood_type);
            const qual = floodText.toLowerCase().includes('riverine')
              ? ' — Unregulated Aqueduct 4.0 baseline (excludes local dam/levee control)'
              : '';
            return `${floodText} flood driver${profile.rx1day_mm == null ? '' : ` (Rx1day ${fmt(profile.rx1day_mm, 1)} mm)`}${qual}`;
          })()
        : 'dominant flood driver not reported',
    ];
    return parts.join('; ') + '.';
  };
  const feasibilitySummary = (scenario: typeof cityScenarios[number]) => {
    const profile = scenario.city.urban_profile;
    const caps = getPhysicalCaps(scenario.city);
    const capsText = [
      profile?.max_feasible_canopy_increase_pct == null ? 'canopy cap not reported' : `canopy cap +${caps.canopy}%`,
      profile?.paintable_roof_fraction_cap == null ? 'roof-albedo cap not reported' : `roof-albedo cap +${caps.roof}%`,
    ].join(' and ');
    const waterConstraint = profile?.canopy_water_warning == null
      ? 'water-stress constraint not reported'
      : profile.canopy_water_warning
        ? 'canopy water-stress constraint flagged'
        : 'no canopy water-stress constraint flagged';
    const action = profile?.mitigation_primary_action?.trim() || 'primary mitigation action not reported';
    return `${scenario.city.query}: ${capsText}; ${waterConstraint}; primary action ${action}. Current capped simulation: ${
      scenario.coolingDelta == null ? 'cooling not available' : `${fmt(scenario.coolingDelta, 1)}°C Peak TXx cooling`
    }, ${
      scenario.avoidedDeaths == null ? 'avoided deaths not available' : `${formatNumber(Math.round(scenario.avoidedDeaths), 0)} avoided deaths/yr`
    }, and ${
      scenario.avoidedLoss == null ? 'avoided loss not available' : `${fmtUSD(scenario.avoidedLoss)}/yr avoided economic loss`
    }.`;
  };
  const [scenarioA, scenarioB] = cityScenarios;
  const dayCountText = (value: number | null) => value == null
    ? 'not available'
    : `${formatNumber(Math.round(value), 0)} ${Math.abs(Math.round(value)) === 1 ? 'day' : 'days'}/yr`;

  return (
    <div className="space-y-6">
      {/* ── Mitigation Banner (when active) ── */}
      {hasMitigation && (
        <div className="bg-[#0D1117] border border-white/[0.10] rounded-xl px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
          <p className="font-sans text-[13px] font-medium text-[#F3F6FA]">
            Active Mitigation Scenario
          </p>
          <span className="font-sans tabular-nums text-[12px] font-medium px-2.5 py-1 rounded-md border border-[#34B37E]/30 bg-[#34B37E]/10 text-[#34B37E]">
            +{canopy}% canopy · +{albedo}% albedo · {compareYear} · {ssp}
          </span>
        </div>
      )}

      {/* ── Executive Side-by-Side City Scorecards ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {cityScenarios.map(({ city, proj, txx, deaths, econ }, idx) => {
          const koppenBadge = getKoppenBadge(city, proj);
          const popLabel = city.population
            ? `${(city.population / 1e6).toFixed(1)}M residents`
            : 'Metro estimate';

          return (
            <div
              key={`${city.query}-${idx}`}
              className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 flex flex-col justify-between gap-4"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-sans text-[11px] font-medium text-[#8B95A5]">
                      {idx === 0 ? 'Base City' : 'Comparison'}
                    </span>
                    <span className="text-slate-400" aria-hidden="true">·</span>
                    <span className="font-sans tabular-nums text-[11.5px] text-[#9AA5B4]">
                      {popLabel}
                    </span>
                    {hasMitigation && (
                      <span className="font-sans text-[10.5px] font-medium px-1.5 py-0.5 rounded border border-[#34B37E]/30 bg-[#34B37E]/10 text-[#34B37E]">
                        Mitigated
                      </span>
                    )}
                  </div>
                  <h3 className="font-sans text-[17px] sm:text-[18px] font-semibold text-[#F3F6FA] mt-0.5 truncate">
                    {city.query}
                  </h3>
                </div>
                <span className="font-sans tabular-nums text-[11.5px] font-medium px-2.5 py-1 rounded-md border border-white/[0.10] bg-[#131922] text-[#CBD5E1] shrink-0">
                  {koppenBadge}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2.5 pt-3 border-t border-white/[0.06]">
                <div className="bg-[#131922] border border-white/[0.06] rounded-lg px-3 py-2.5">
                  <p className="font-sans text-[11px] text-[#8B95A5]">Peak TXx</p>
                  <p className="font-sans tabular-nums text-[16px] sm:text-[17px] font-semibold text-[#E89B3C] mt-0.5">
                    {txx != null ? `${fmt(txx)}°C` : '—'}
                  </p>
                </div>
                <div className="bg-[#131922] border border-white/[0.06] rounded-lg px-3 py-2.5">
                  <p className="font-sans text-[11px] text-[#8B95A5]">Deaths / yr</p>
                  <p className="font-sans tabular-nums text-[16px] sm:text-[17px] font-semibold text-[#E05252] mt-0.5">
                    {deaths != null ? formatNumber(Math.round(deaths), 0) : '—'}
                  </p>
                  <p className="font-sans tabular-nums text-[12px] text-[#8B95A5] mt-0.5">
                    {perCapitaDeathRate(deaths, city) ?? 'Per-capita rate unavailable'}
                  </p>
                </div>
                <div className="bg-[#131922] border border-white/[0.06] rounded-lg px-3 py-2.5">
                  <p className="font-sans text-[11px] text-[#8B95A5]">Economic</p>
                  <p className="font-sans tabular-nums text-[16px] sm:text-[17px] font-semibold text-[#F3F6FA] mt-0.5">
                    {econ != null ? fmtUSD(econ) : '—'}
                  </p>
                  <p className="font-sans tabular-nums text-[12px] text-[#8B95A5] mt-0.5">
                    {gdpLossPercent(econ, city) ?? '% of GDP unavailable'}
                  </p>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* ── Desktop 4-Column Comparative Matrix ── */}
      <div className="hidden md:block w-full border border-white/[0.08] bg-[#0D1117] rounded-xl overflow-hidden">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-white/[0.08] bg-[#131922]">
              <th className="py-3.5 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4] w-[32%]">
                Parameter
              </th>
              <th className="py-3.5 px-4 text-right font-sans text-[13px] font-semibold text-[#F3F6FA] w-[23%] truncate">
                {cityA.query}
              </th>
              <th className="py-3.5 px-4 text-right font-sans text-[13px] font-semibold text-[#F3F6FA] w-[23%] truncate">
                {cityB.query}
              </th>
              <th className="py-3.5 px-4 text-right font-sans text-[12px] font-semibold text-[#9AA5B4] w-[22%]">
                Spread / Delta
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.06]">
            {rows.map(({ m, baseVals, mitigatedVals, displayVals, maxVal, diff, deltaText, leaderName, barRatio }) => (
              <tr
                key={m.key}
                className={`hover:bg-white/[0.025] transition-colors ${m.hasCalc ? 'cursor-pointer' : ''}`}
                onClick={() => {
                  if (!m.hasCalc || !projA || !projB) return;
                  onMathModal({
                    metricLabel: m.label,
                    metricKey: m.key,
                    valA: displayVals[0],
                    valB: displayVals[1],
                  });
                }}
              >
                <td className="py-3.5 px-4 align-top">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-sans text-[13.5px] font-semibold text-[#F3F6FA]">
                      {m.label}
                    </span>
                    {m.hasCalc && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (!projA || !projB) return;
                          onMathModal({
                            metricLabel: m.label,
                            metricKey: m.key,
                            valA: displayVals[0],
                            valB: displayVals[1],
                          });
                        }}
                        className="text-xs font-sans font-medium px-2.5 py-1 rounded-md border border-white/[0.12] bg-white/[0.04] hover:bg-white/[0.10] text-slate-200 transition-colors"
                      >
                        Inspect math
                      </button>
                    )}
                  </div>
                  <p className="font-sans tabular-nums text-[11.5px] text-[#8B95A5] mt-0.5">
                    {m.subLabel}
                  </p>
                </td>

                {okResults.map((r, i) => {
                  const baseV = baseVals[i];
                  const mitV = mitigatedVals[i];
                  const dispV = displayVals[i];
                  const isMax = dispV != null && dispV === maxVal && maxVal > 0 && diff != null && diff >= 0.05;
                  return (
                    <td key={r.query} className="py-3.5 px-4 text-right align-top">
                      {hasMitigation && baseV != null && (
                        <div className="text-[11px] font-sans tabular-nums text-slate-300 mb-0.5">
                          Unmitigated {m.fmt(baseV)}
                        </div>
                      )}
                      <span
                        className={`font-sans tabular-nums text-[15px] font-semibold ${
                          isMax
                            ? 'text-[#E89B3C]'
                            : hasMitigation
                            ? 'text-[#34B37E]'
                            : 'text-[#F3F6FA]'
                        }`}
                      >
                        {dispV != null ? m.fmt(dispV) : '—'}
                      </span>
                      {dispV != null && m.key === 'attributable_deaths' && (
                        <p className="text-xs font-sans tabular-nums text-slate-400 mt-1">
                          Band (±15%): {formatDeathsRange(dispV)}
                        </p>
                      )}
                      {m.key === 'attributable_deaths' && (
                        <p className="text-xs font-sans tabular-nums text-slate-400 mt-1">
                          {perCapitaDeathRate(dispV, r) ?? 'Per-capita rate unavailable'}
                        </p>
                      )}
                      {dispV != null && m.key === 'economic_decay_usd' && (() => {
                        const rowProj = i === 0 ? projA : projB;
                        const hasSpread =
                          typeof rowProj?.econ_loss_low === 'number' &&
                          typeof rowProj?.econ_loss_high === 'number' &&
                          (baseV ?? 0) > 0;
                        const scale = hasSpread ? dispV / (baseV || 1) : 1;
                        return (
                          <p className="text-xs font-sans tabular-nums text-slate-400 mt-1">
                            {hasSpread
                              ? `P10–P90 · ${fmtUSD(rowProj!.econ_loss_low! * scale)} – ${fmtUSD(rowProj!.econ_loss_high! * scale)}`
                              : `Assumed ±8% band · ${formatEconomicRange(dispV)}`}
                          </p>
                        );
                      })()}
                      {m.key === 'economic_decay_usd' && (
                        <p className="text-xs font-sans tabular-nums text-slate-400 mt-1">
                          {gdpLossPercent(dispV, r) ?? '% of GDP unavailable'}
                        </p>
                      )}
                      {hasMitigation && baseV != null && mitV != null && (m.key === 'heatwave_days' ? Math.round(baseV) - Math.round(mitV) > 0 : Math.abs(baseV - mitV) >= 0.05 && baseV - mitV > 0) && (
                        <p className="text-[11px] font-sans tabular-nums text-[#34B37E] mt-1">
                          {m.key === 'economic_decay_usd'
                            ? `Saved ${fmtUSD(baseV - mitV)}`
                            : m.key === 'attributable_deaths'
                            ? `Saved ${Math.round(baseV - mitV).toLocaleString('en-US')}`
                            : m.key === 'heatwave_days'
                            ? `Saved ${Math.round(baseV) - Math.round(mitV)}d`
                            : `Saved ${fmt(baseV - mitV, 1)}°C`}
                        </p>
                      )}
                    </td>
                  );
                })}

                <td className="py-3.5 px-4 text-right align-top">
                  {diff != null && leaderName ? (
                    <div className="flex flex-col items-end gap-1.5">
                      <span className="font-sans tabular-nums text-[12px] font-medium px-2 py-0.5 rounded-md border border-white/[0.08] bg-[#131922] text-[#CBD5E1] whitespace-nowrap">
                        {deltaText ?? (leaderName === 'Even' ? 'Even' : `${leaderName} ${m.fmtDelta(diff)}`)}
                      </span>
                      <div className="w-full max-w-[140px] h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-[#E89B3C]/80 transition-all duration-300 ml-auto"
                          style={{ width: `${barRatio}%` }}
                        />
                      </div>
                    </div>
                  ) : (
                    <span className="font-sans text-[12px] text-[#8490A1]">—</span>
                  )}
                </td>
              </tr>
            ))}
            {detailRows.map((row) => (
              <tr key={row.key}>
                <td className="py-3.5 px-4 align-top">
                  <span className="font-sans text-[13.5px] font-semibold text-[#F3F6FA]">{row.label}</span>
                  <p className="font-sans text-[11.5px] text-[#8B95A5] mt-0.5">{row.subLabel}</p>
                </td>
                {row.values.map((value, index) => (
                  <td key={`${row.key}-${index}`} className="py-3.5 px-4 text-right align-top">
                    <span className="font-sans tabular-nums text-[13px] text-[#CBD5E1]">{value}</span>
                  </td>
                ))}
                <td className="py-3.5 px-4 text-right align-top">
                  {'plainDelta' in row && row.plainDelta ? (
                    <span className="font-sans text-[12px] text-[#8B95A5]">
                      {row.delta}
                    </span>
                  ) : row.key === 'adaptation-caps' ? (
                    <div className="flex flex-wrap justify-end gap-1.5">
                      {row.delta.split(' · ').map((part) => (
                        <span
                          key={part}
                          className="font-sans tabular-nums text-[12px] font-medium px-2 py-0.5 rounded-md border border-white/[0.08] bg-[#131922] text-[#CBD5E1] whitespace-nowrap"
                        >
                          {part}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="font-sans tabular-nums text-[12px] font-medium px-2 py-0.5 rounded-md border border-white/[0.08] bg-[#131922] text-[#CBD5E1] whitespace-nowrap">
                      {row.delta}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* ── Mobile Comparison Cards (zero horizontal scroll) ── */}
      <div className="md:hidden space-y-3">
        {rows.map(({ m, displayVals, maxVal, diff, leaderName }) => (
          <div
            key={m.key}
            className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 space-y-3"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="font-sans text-[14px] font-semibold text-[#F3F6FA]">{m.label}</p>
                <p className="font-sans text-[11.5px] text-[#8B95A5]">{m.subLabel}</p>
              </div>
              {m.hasCalc && (
                <button
                  type="button"
                  onClick={() => {
                    if (!projA || !projB) return;
                    onMathModal({
                      metricLabel: m.label,
                      metricKey: m.key,
                      valA: displayVals[0],
                      valB: displayVals[1],
                    });
                  }}
                  className="text-xs font-sans font-medium px-2.5 py-1.5 rounded-md border border-white/[0.12] bg-white/[0.04] hover:bg-white/[0.10] text-slate-200 shrink-0"
                >
                  Inspect math
                </button>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3 pt-2 border-t border-white/[0.06]">
              {[nameA, nameB].map((shortName, i) => {
                const v = displayVals[i];
                const city = okResults[i];
                const isMax = v != null && v === maxVal && maxVal > 0 && diff != null && diff >= 0.05;
                return (
                  <div key={shortName} className="bg-[#131922] rounded-lg px-3 py-2.5">
                    <p className="font-sans text-[11px] text-[#8B95A5] truncate">{shortName}</p>
                    <p
                      className={`font-sans tabular-nums text-[16px] font-semibold mt-0.5 ${
                        isMax ? 'text-[#E89B3C]' : 'text-[#F3F6FA]'
                      }`}
                    >
                      {v != null ? m.fmt(v) : '—'}
                    </p>
                    {m.key === 'attributable_deaths' && (
                      <p className="font-sans tabular-nums text-[12px] text-[#8B95A5] mt-1">
                        {perCapitaDeathRate(v, city) ?? 'Per-capita rate unavailable'}
                      </p>
                    )}
                    {m.key === 'economic_decay_usd' && (
                      <p className="font-sans tabular-nums text-[12px] text-[#8B95A5] mt-1">
                        {gdpLossPercent(v, city) ?? '% of GDP unavailable'}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            {diff != null && leaderName && (
              <p className="font-sans tabular-nums text-[12px] text-[#9AA5B4]">
                Spread: <span className="text-[#CBD5E1] font-medium">{leaderName === 'Even' ? 'Even' : `${leaderName} ${m.fmtDelta(diff)}`}</span>
              </p>
            )}
          </div>
        ))}
        {detailRows.map((row) => (
          <div
            key={row.key}
            className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 space-y-3"
          >
            <div>
              <p className="font-sans text-[14px] font-semibold text-[#F3F6FA]">{row.label}</p>
              <p className="font-sans text-[11.5px] text-[#8B95A5]">{row.subLabel}</p>
            </div>
            <div className="grid grid-cols-2 gap-3 pt-2 border-t border-white/[0.06]">
              {[nameA, nameB].map((shortName, index) => (
                <div key={`${row.key}-${shortName}`} className="bg-[#131922] rounded-lg px-3 py-2.5">
                  <p className="font-sans text-[11px] text-[#8B95A5] truncate">{shortName}</p>
                  <p className="font-sans tabular-nums text-[13px] text-[#CBD5E1] mt-0.5">{row.values[index]}</p>
                </div>
              ))}
            </div>
            <p className="font-sans tabular-nums text-[12px] text-[#9AA5B4]">
              Delta: <span className="text-[#CBD5E1] font-medium">{row.delta}</span>
            </p>
          </div>
        ))}
      </div>

      {/* ── Comparative Analyst Summary & Footnote ── */}
      <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 sm:p-6">
        <h4 className="font-sans text-[14px] font-semibold text-[#F3F6FA] mb-3">
          Comparative Risk Brief
        </h4>
        <div className="space-y-4">
          <section>
            <h5 className="font-sans text-[12px] font-semibold text-[#CBD5E1] mb-1">Risk &amp; Economic Divergence</h5>
            <p className="font-sans text-[13px] leading-relaxed text-[#9AA5B4]">
              {cityA.query}: Peak TXx {scenarioA.txx == null ? 'not available' : `${fmt(scenarioA.txx)}°C`}, {dayCountText(scenarioA.heatwaveDays)}, {countText(scenarioA.deaths, 'attributable deaths/yr')}, and GDP loss {percentText(scenarioA.gdpLossPct)}.{' '}
              {cityB.query}: Peak TXx {scenarioB.txx == null ? 'not available' : `${fmt(scenarioB.txx)}°C`}, {dayCountText(scenarioB.heatwaveDays)}, {countText(scenarioB.deaths, 'attributable deaths/yr')}, and GDP loss {percentText(scenarioB.gdpLossPct)}.{' '}
              {pathwayComparison}
            </p>
          </section>
          <section>
            <h5 className="font-sans text-[12px] font-semibold text-[#CBD5E1] mb-1">Morphology &amp; Hydro-Climatic Contrast</h5>
            <p className="font-sans text-[13px] leading-relaxed text-[#9AA5B4]">
              {cityA.query}: {profileSummary(cityA)} {cityB.query}: {profileSummary(cityB)}
            </p>
          </section>
          <section>
            <h5 className="font-sans text-[12px] font-semibold text-[#CBD5E1] mb-1">Feasibility &amp; Adaptation Trade-offs</h5>
            <p className="font-sans text-[13px] leading-relaxed text-[#9AA5B4]">
              Current global sliders: +{canopy}% canopy and +{albedo}% roof albedo; simulations are limited by each city&apos;s reported physical caps. {feasibilitySummary(scenarioA)} {feasibilitySummary(scenarioB)}
            </p>
          </section>
        </div>
        <p className="font-sans text-[11.5px] text-[#8490A1] mt-4 pt-3 border-t border-white/[0.06]">
          All figures reflect CMIP6 ensemble projections (12-model NEX-GDDP-CMIP6 v2.0 offline cube; 7-model HighResMIP live fallback) calibrated against ERA5 historical baselines using reduced-form Gasparrini (2017) acute mortality (LOOCV S = ∞, AF_max = 0.65) and Burke (2018) / Dunne-Kjellstrom WBGT labor models.
        </p>
      </div>
    </div>
  );
}
