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
import type { Projection } from './SideBySideMathModal';
import { useProgressiveText } from '@/hooks/useProgressiveText';
import { computeAdaptationCooling } from '@/lib/adaptationPhysics';

// ── Types ──────────────────────────────────────────────────────────────────────

export interface CityResult {
  query: string;
  display_name: string;
  lat: number;
  lng: number;
  elevation: number;
  threshold_c: number;
  cooling_offset_c: number;
  gdp_usd: number | null;
  population: number | null;
  projections: Projection[];
  baseline: { baseline_mean_c: number | null };
  climateIntelligence?: Record<string, unknown> | null;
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
  aiAnalysis: string | null;
  aiLoading: boolean;
  onMathModal: (p: { metricLabel: string; metricKey: string; valA: number | null; valB: number | null }) => void;
}

const fmt = (n: number | null | undefined, d = 1): string => formatNumber(n, d);
const fmtUSD = (n: number | null | undefined): string => formatCurrency(n);

function shortCityName(query: string): string {
  return query.split(',')[0]?.trim() || query;
}

function cleanAiText(text: string | null): string {
  if (!text) return '';
  return text.replace(/\*/g, '').replace(/([a-z])([.?!])([A-Z])/g, '$1$2 $3');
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
): number | null {
  if (baseValue == null) return null;
  const { totalCooling: cooling } = computeAdaptationCooling({
    canopy,
    albedo,
    canopyMax,
    albedoMax,
    lat,
    koppen,
  });
  if (['peak_txx_c', 'peak_tx5d_c', 'uhi_intensity_c'].includes(metricKey)) {
    return Math.max(0, baseValue - cooling);
  }
  if (metricKey === 'wbt_max_c') return Math.min(35.0, Math.max(0, baseValue - cooling));
  if (metricKey === 'heatwave_days') return Math.max(0, Math.round(baseValue - cooling * 3.5));
  if (metricKey === 'attributable_deaths') {
    const effHW = Math.max(0, baseHW - cooling * 3.5);
    const hwR = baseHW > 0 ? effHW / baseHW : 1;
    return Math.round(baseValue * hwR * Math.max(0, 1 - cooling * 0.08));
  }
  if (metricKey === 'economic_decay_usd') {
    const effHW = Math.max(0, baseHW - cooling * 3.5);
    const hwR = baseHW > 0 ? effHW / baseHW : 1;
    return baseValue * hwR * Math.max(0, 1 - cooling * 0.08);
  }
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
    subLabel: 'Days > P95 baseline · CMIP6 Ensemble',
    unit: 'd/yr',
    fmt: (v) => `${Math.round(v)}d`,
    fmtDelta: (d) => `+${Math.round(d)}d/yr`,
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
    subLabel: 'Core-to-rural differential · Oke (1982)',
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
  const ci = city.climateIntelligence as { koppen_class?: unknown; zone_label?: unknown } | undefined;
  if (typeof ci?.koppen_class === 'string' && ci.koppen_class.trim()) {
    return ci.koppen_class.trim();
  }
  if (typeof proj?.climate_zone === 'string' && proj.climate_zone.trim()) {
    return proj.climate_zone.replace(/_/g, ' ');
  }
  return 'Global Grid';
}

export function CompareTable({
  okResults,
  compareYear,
  canopy,
  albedo,
  ssp,
  projA,
  projB,
  aiAnalysis,
  aiLoading,
  onMathModal,
}: CompareTableProps) {
  const hasMitigation = canopy > 0 || albedo > 0;
  const cleanedAi = aiAnalysis ? cleanAiText(aiAnalysis) : null;
  const progressiveAi = useProgressiveText(cleanedAi);

  const cityA = okResults[0];
  const cityB = okResults[1];
  const nameA = shortCityName(cityA.query);
  const nameB = shortCityName(cityB.query);

  const getMit = (v: number | null | undefined, k: string, hw = 0, city?: CityResult) => {
    const ci = city?.climateIntelligence as { koppen_class?: string; adaptation_params?: { canopy_max_c?: number; albedo_max_c?: number } } | undefined;
    return getMitigatedValue(
      v,
      k,
      hw,
      canopy,
      albedo,
      city?.lat ?? 0,
      typeof ci?.koppen_class === 'string' ? ci.koppen_class : undefined,
      ci?.adaptation_params?.canopy_max_c ?? 1.2,
      ci?.adaptation_params?.albedo_max_c ?? 0.8,
    );
  };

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
    const maxVal = Math.max(vA ?? 0, vB ?? 0);
    const diff = vA != null && vB != null ? Math.abs(vA - vB) : null;
    const leaderName =
      vA != null && vB != null
        ? Math.abs(vA - vB) < 0.05
          ? 'Even'
          : vA > vB
          ? nameA
          : nameB
        : null;
    const barRatio =
      maxVal > 0 && diff != null ? Math.min(100, Math.max(8, Math.round((diff / maxVal) * 100))) : 0;

    return { m, baseVals, mitigatedVals, displayVals, maxVal, diff, leaderName, barRatio };
  });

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
        {([
          { city: cityA, proj: projA },
          { city: cityB, proj: projB },
        ] as const).map(({ city, proj }, idx) => {
          const baseTxx = proj ? extractBaseMetric(proj, city, 'peak_txx_c') : null;
          const baseDeaths = proj?.attributable_deaths ?? null;
          const baseEcon = proj?.economic_decay_usd ?? null;
          const hw = proj?.heatwave_days ?? 0;

          const txx = hasMitigation ? getMit(baseTxx, 'peak_txx_c', hw) : baseTxx;
          const deaths = hasMitigation ? getMit(baseDeaths, 'attributable_deaths', hw) : baseDeaths;
          const econ = hasMitigation ? getMit(baseEcon, 'economic_decay_usd', hw) : baseEcon;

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
                    <span className="text-slate-600" aria-hidden="true">·</span>
                    <span className="font-sans tabular-nums text-[11.5px] text-[#9AA5B4]">
                      {popLabel}
                    </span>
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
                    {deaths != null ? Math.round(deaths).toLocaleString('en-US') : '—'}
                  </p>
                </div>
                <div className="bg-[#131922] border border-white/[0.06] rounded-lg px-3 py-2.5">
                  <p className="font-sans text-[11px] text-[#8B95A5]">Economic</p>
                  <p className="font-sans tabular-nums text-[16px] sm:text-[17px] font-semibold text-[#F3F6FA] mt-0.5">
                    {econ != null ? fmtUSD(econ) : '—'}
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
            {rows.map(({ m, baseVals, mitigatedVals, displayVals, maxVal, diff, leaderName, barRatio }) => (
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
                          Base {m.fmt(baseV)}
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
                          CI: {formatDeathsRange(dispV)}
                        </p>
                      )}
                      {dispV != null && m.key === 'economic_decay_usd' && (
                        <p className="text-xs font-sans tabular-nums text-slate-400 mt-1">
                          {formatEconomicRange(dispV)}
                        </p>
                      )}
                      {hasMitigation && baseV != null && mitV != null && baseV - mitV > 0.05 && (
                        <p className="text-[11px] font-sans tabular-nums text-[#34B37E] mt-1">
                          {m.key === 'economic_decay_usd'
                            ? `Saved ${fmtUSD(baseV - mitV)}`
                            : m.key === 'attributable_deaths'
                            ? `Saved ${Math.round(baseV - mitV).toLocaleString('en-US')}`
                            : `−${fmt(baseV - mitV)}`}
                        </p>
                      )}
                    </td>
                  );
                })}

                <td className="py-3.5 px-4 text-right align-top">
                  {diff != null && leaderName ? (
                    <div className="flex flex-col items-end gap-1.5">
                      <span className="font-sans tabular-nums text-[12px] font-medium px-2 py-0.5 rounded-md border border-white/[0.08] bg-[#131922] text-[#CBD5E1]">
                        {leaderName === 'Even' ? 'Even' : `${leaderName} ${m.fmtDelta(diff)}`}
                      </span>
                      <div className="w-full max-w-[140px] h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-[#E89B3C]/80 transition-all duration-300 ml-auto"
                          style={{ width: `${barRatio}%` }}
                        />
                      </div>
                    </div>
                  ) : (
                    <span className="font-sans text-[12px] text-[#6B7686]">—</span>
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
      </div>

      {/* ── Comparative Analyst Summary & Footnote ── */}
      <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 sm:p-6">
        <h4 className="font-sans text-[14px] font-semibold text-[#F3F6FA] mb-3">
          Comparative Analyst Summary
        </h4>
        {aiLoading ? (
          <div className="space-y-2 py-2">
            <div className="animate-pulse bg-white/[0.05] h-3 w-full rounded" />
            <div className="animate-pulse bg-white/[0.05] h-3 w-[90%] rounded" />
            <div className="animate-pulse bg-white/[0.05] h-3 w-3/4 rounded" />
            <p className="font-sans text-[12px] text-[#9AA5B4] pt-2">
              Generating comparative analysis…
            </p>
          </div>
        ) : cleanedAi ? (
          <p className="font-sans text-[14px] leading-relaxed text-[#CBD5E1]">
            {progressiveAi}
            {progressiveAi !== cleanedAi && <span className="animate-pulse font-sans">▋</span>}
          </p>
        ) : (
          <p className="text-[13px] font-sans text-[#9AA5B4]">
            Comparative narrative unavailable. Interpret quantitative exposure metrics in the matrix above.
          </p>
        )}
        <p className="font-sans text-[11.5px] text-[#6B7686] mt-4 pt-3 border-t border-white/[0.06]">
          All figures reflect CMIP6 ensemble projections calibrated against ERA5 historical baselines using reduced-form Gasparrini (2017) acute mortality and Burke (2018) / Dunne-Kjellstrom WBGT labor models.
        </p>
      </div>
    </div>
  );
}
