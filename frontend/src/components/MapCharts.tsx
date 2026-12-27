import React from 'react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  ReferenceLine,
  BarChart,
  Bar,
  LabelList,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
} from 'recharts';
import { fmtLoss } from './MapHelpers';
import type { Projection } from '@/context/ClimateDataContext';
import { computeAdaptationCooling, computeMitigatedImpacts } from '@/lib/adaptationPhysics';
import { buildCityBriefing } from '@/lib/cityBriefing';
import { formatEnsembleLabel } from '@/lib/ensembleLabel';
import type { UrbanProfileData } from '@/types/climate';

const HISTORICAL_P95_BASELINE_DAYS = 18.25; // Exact 5% of 365 days/yr

export const LoadingSpinner = () => (
  <div className="flex flex-col items-center justify-center w-full py-24 bg-[#07090D]">
    <div className="w-8 h-8 rounded-full border-2 border-white/[0.10] border-t-[#F3F6FA] animate-spin mb-4" />
    <span className="font-sans text-[13px] font-medium text-[#9AA5B4]">
      Computing spatial risk array…
    </span>
  </div>
);

export const AiCard = ({
  text,
  title,
  icon,
  severity,
}: {
  text: string;
  title: string;
  icon?: React.ReactNode;
  severity?: string;
}) => {
  if (!text) return null;
  const clean = (s: string) => s.replace(/\*\*.*?\*\*:?/g, '').replace(/^:\s*/, '').trim();
  const body = text.includes('**EFFECT:**') && text.includes('**SOLUTION:**')
    ? clean(text.split('**EFFECT:**')[0])
    : clean(text);

  const severityMeta =
    severity === 'CRITICAL'
      ? { color: '#E05252' }
      : severity === 'HIGH'
      ? { color: '#E89B3C' }
      : severity === 'STRONG'
      ? { color: '#34B37E' }
      : { color: '#9AA5B4' };

  return (
    <div className="border border-white/[0.08] bg-[#131922] p-4 rounded-xl h-full flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2 pb-2.5 border-b border-white/[0.06]">
        <div className="flex items-center gap-2 min-w-0">
          {icon && <div className="shrink-0">{icon}</div>}
          <p className="font-sans text-[13px] font-semibold text-[#F3F6FA] leading-tight">
            {title}
          </p>
        </div>
        {severity && (
          <span
            className="font-sans text-[10px] font-semibold uppercase tracking-[0.06em] shrink-0"
            style={{ color: severityMeta.color }}
          >
            {severity}
          </span>
        )}
      </div>
      <p className="font-sans text-[12.5px] leading-relaxed text-[#9AA5B4] flex-grow">
        {body}
      </p>
    </div>
  );
};

const HeatwaveTooltip = ({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value?: number }>;
  label?: string;
}) => {
  if (!active || !payload?.length) return null;
  const val = Number(payload[0]?.value ?? 0);
  const pctVsBase = Math.round(((val - HISTORICAL_P95_BASELINE_DAYS) / HISTORICAL_P95_BASELINE_DAYS) * 100);
  return (
    <div className="px-3.5 py-2.5 rounded-lg border border-white/[0.14] bg-[#0B0F17]/95 shadow-xl">
      <p className="font-sans tabular-nums text-[11px] font-medium text-[#8B95A5] mb-1">
        {label} · Projected
      </p>
      <p className="font-sans tabular-nums text-[15px] font-semibold text-[#E89B3C]">
        {Math.round(val)} days / yr
      </p>
      <p className="font-sans tabular-nums text-[11px] text-[#CBD5E1] mt-0.5">
        {pctVsBase >= 0 ? `+${pctVsBase}%` : `${pctVsBase}%`} vs expected (P95) ({HISTORICAL_P95_BASELINE_DAYS.toFixed(2)}d)
      </p>
    </div>
  );
};

export function AnalystSummaryCards({
  aiAnalysis,
  canopy = 0,
  coolRoof = 0,
  canopyMax = 1.2,
  albedoMax = 0.8,
  targetYear = 2050,
  className = 'mb-6',
  projection = null,
}: {
  aiAnalysis: Record<string, string>;
  canopy?: number;
  coolRoof?: number;
  canopyMax?: number;
  albedoMax?: number;
  targetYear?: number | string;
  className?: string;
  projection?: Projection | null;
}) {
  const isAdapting = canopy > 0 || coolRoof > 0;
  return (
    <div className={`grid grid-cols-1 md:grid-cols-2 gap-3.5 ${className}`}>
      {[
        {
          label: 'Executive Thesis',
          tag: 'RISK PROFILE',
          tagColor: '#E89B3C',
          body: aiAnalysis.executive_thesis || aiAnalysis.mortality,
        },
        {
          label: 'Causal Chain',
          tag: 'MECHANISM',
          tagColor: '#4B9CD3',
          body: aiAnalysis.causal_chain || aiAnalysis.economic,
        },
        {
          label: 'Constrained Adaptation',
          tag: 'TRADE-OFFS',
          tagColor: '#34B37E',
          body: (() => {
            let text =
              aiAnalysis.constrained_adaptation ||
              aiAnalysis.infrastructure ||
              'Adjust adaptation sliders to evaluate city-constrained mitigation impact.';
            if (isAdapting) {
              text = text.replace(
                /\(active canopy slider \+\d+%(\s*;)/i,
                `(active canopy slider +${canopy}%$1`,
              );
              const cEst = (canopy / 100) * canopyMax;
              const aEst = (coolRoof / 100) * albedoMax;
              const linearNote = `City-scale cooling scales linearly with slider share of the biome ceiling: +${canopy}% of ${canopyMax.toFixed(2)}°C ≈ ${cEst.toFixed(2)}°C canopy + +${coolRoof}% of ${albedoMax.toFixed(2)}°C ≈ ${aEst.toFixed(2)}°C albedo.`;
              if (!text.includes('scales linearly with slider share')) {
                text = `${text.trim()} ${linearNote}`;
              }
            }
            return text;
          })(),
        },
        {
          label: 'Scope & Caveats',
          tag: 'PROVENANCE',
          tagColor: '#9AA5B4',
          body: (() => {
            const lineageLine =
              'Data lineage: ERA5, ERA5-HEAT, Open-Meteo, GHS-UCDB R2024A, WRI Aqueduct, OSM, UN WPP 2022, WHO, World Bank.';
            let text =
              aiAnalysis.scope_and_caveats ||
              aiAnalysis.mitigation ||
              `${formatEnsembleLabel(projection)} projections calibrated against ERA5 historical baselines.`;
            text = text.replace(/CMIP6 2-model mean/gi, formatEnsembleLabel(projection));
            if (isAdapting) {
              const updatedLead = `Baseline figures above represent unmitigated ${targetYear} forcing; active mitigation sliders (+${canopy}% canopy, +${coolRoof}% roof albedo) are reflected in the impact cards below.`;
              text = text.replace(
                /Figures represent the unmitigated baseline \(0% canopy, 0% roof albedo\)[^;.]*[;.]/i,
                updatedLead,
              );
              if (!text.includes('active mitigation sliders')) {
                text = `${updatedLead} ${text.trim()}`;
              }
            }
            if (!text.includes('ERA5-HEAT') || !text.includes('UN WPP 2022')) {
              text = `${text.trim()} ${lineageLine}`;
            }
            return text;
          })(),
        },
      ].map((sec) => (
        <div
          key={sec.label}
          className="border border-white/[0.08] bg-[#131922] p-4 rounded-xl h-full flex flex-col gap-2.5"
        >
          <div className="flex items-start justify-between gap-2 pb-2 border-b border-white/[0.06]">
            <p className="font-sans text-[13px] font-semibold text-[#F3F6FA]">
              {sec.label}
            </p>
            <span
              className="font-sans text-[10px] font-semibold uppercase tracking-[0.06em]"
              style={{ color: sec.tagColor }}
            >
              {sec.tag}
            </span>
          </div>
          <p className="font-sans text-[12.5px] leading-relaxed text-[#CBD5E1] flex-grow">
            {sec.body}
          </p>
        </div>
      ))}
    </div>
  );
}

const EconomicTooltip = ({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ value?: number }>;
  label?: string;
}) => {
  if (!active || !payload?.length) return null;
  const valMillions = Number(payload[0]?.value ?? 0);
  const usd = valMillions * 1_000_000;
  return (
    <div className="px-3.5 py-2.5 rounded-lg border border-white/[0.14] bg-[#0B0F17]/95 shadow-xl">
      <p className="font-sans tabular-nums text-[11px] font-medium text-[#8B95A5] mb-1">
        {label} · Unmitigated Loss
      </p>
      <p className="font-sans tabular-nums text-[15px] font-semibold text-[#E86D52]">
        {fmtLoss(usd)} / yr
      </p>
      <p className="font-sans tabular-nums text-[11px] text-[#CBD5E1] mt-0.5">
        Ensemble sensitivity: {fmtLoss(usd * 0.92)} – {fmtLoss(usd * 1.08)}
      </p>
    </div>
  );
};

const SegmentedBar = ({ pct, color }: { pct: number; color: string }) => {
  const segments = 10;
  const filledSegments = Math.round((Math.min(100, Math.max(0, pct)) / 100) * segments);
  return (
    <div className="grid grid-cols-10 gap-1 w-full">
      {Array.from({ length: segments }).map((_, idx) => {
        const active = idx < filledSegments;
        return (
          <div
            key={idx}
            className="h-2 rounded-sm transition-colors duration-300"
            style={{
              backgroundColor: active ? color : 'rgba(255,255,255,0.06)',
              opacity: active ? 0.65 + (idx / segments) * 0.35 : 1,
            }}
          />
        );
      })}
    </div>
  );
};

const AdaptationImpactSummary = ({
  reductionPct,
  mitigatedData,
  projection,
  canopy,
  albedo,
  canopyMax = 1.2,
  albedoMax = 0.8,
  lat = 0,
  koppen,
}: {
  reductionPct: number;
  mitigatedData: any;
  projection: Projection | null;
  canopy: number;
  albedo: number;
  canopyMax?: number;
  albedoMax?: number;
  lat?: number;
  koppen?: string;
}) => {
  const safePct = Number.isNaN(reductionPct) ? 0 : Math.min(Math.max(reductionPct, 0), 100);
  const { canopyCool, albedoCool, totalCooling } = computeAdaptationCooling({
    canopy,
    albedo,
    canopyMax,
    albedoMax,
    lat,
    koppen,
  });
  const isActive = canopy > 0 || albedo > 0;
  const canopyBarPct = Math.min(100, Math.round((canopy / 50) * 100));
  const albedoBarPct = Math.min(100, Math.round((albedo / 100) * 100));

  return (
    <div className="border border-white/[0.08] bg-[#131922] p-5 rounded-xl h-full flex flex-col justify-between gap-4">
      <div>
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA]">
            Adaptation Impact
          </h3>
          <span
            className={`font-sans tabular-nums text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
              isActive
                ? 'bg-[#34B37E]/10 border-[#34B37E]/30 text-[#34B37E]'
                : 'bg-white/[0.04] border-white/[0.10] text-[#9AA5B4]'
            }`}
          >
            {isActive ? `Active · −${safePct}% risk` : 'Baseline'}
          </span>
        </div>
        <div className="flex items-baseline justify-between mt-2">
          <p className="font-sans text-[12px] text-[#8B95A5]">
            Combined peak cooling
          </p>
          <p className="font-sans tabular-nums text-[20px] font-semibold text-[#F3F6FA]">
            {totalCooling > 0 ? `−${totalCooling.toFixed(1)}°C` : '0.0°C'}
          </p>
        </div>
      </div>

      <div className="space-y-3">
        <div>
          <div className="flex justify-between text-[12px] mb-1.5 font-sans tabular-nums">
            <span className="text-[#CBD5E1]">Urban Canopy (+{canopy}%)</span>
            <span className={canopy > 0 ? 'text-[#34B37E] font-medium' : 'text-[#8490A1]'}>
              −{canopyCool.toFixed(1)}°C
            </span>
          </div>
          <SegmentedBar pct={canopyBarPct} color="#34B37E" />
        </div>

        <div>
          <div className="flex justify-between text-[12px] mb-1.5 font-sans tabular-nums">
            <span className="text-[#CBD5E1]">Albedo Roofs (+{albedo}%)</span>
            <span className={albedo > 0 ? 'text-[#4B9CD3] font-medium' : 'text-[#8490A1]'}>
              −{albedoCool.toFixed(1)}°C
            </span>
          </div>
          <SegmentedBar pct={albedoBarPct} color="#4B9CD3" />
        </div>
      </div>

      {!isActive ? (
        <p className="font-sans text-[11.5px] leading-relaxed text-[#8B95A5] rounded-lg border border-white/[0.06] bg-[#0D1117] px-3 py-2.5">
          Adjust <span className="text-[#CBD5E1] font-medium">Canopy</span> or{' '}
          <span className="text-[#CBD5E1] font-medium">Albedo Roofs</span> sliders in Projection Controls to model peak cooling and avoided losses.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-3 pt-1">
          <div className="rounded-lg border border-white/[0.06] bg-[#0D1117] px-3 py-2">
            <p className="font-sans text-[11px] text-[#8B95A5]">Lives protected / yr</p>
            <p className="font-sans tabular-nums text-[16px] font-semibold text-[#F3F6FA] mt-0.5">
              {mitigatedData?.savedDeaths || '0'}
            </p>
          </div>
          <div className="rounded-lg border border-white/[0.06] bg-[#0D1117] px-3 py-2">
            <p className="font-sans text-[11px] text-[#8B95A5]">GDP protected / yr</p>
            <p className="font-sans tabular-nums text-[16px] font-semibold text-[#F3F6FA] mt-0.5">
              {mitigatedData?.savedLoss || (projection ? '$0' : '—')}
            </p>
          </div>
        </div>
      )}
    </div>
  );
};

/* ─── Shared chart axis/grid styles ─── */
const axisProps = {
  stroke: 'rgba(255,255,255,0.08)',
  tickLine: false,
  axisLine: false,
  tick: {
    fill: '#8B95A5',
    fontSize: 11,
    fontFamily: 'var(--font-sans), system-ui, sans-serif',
  },
};
const gridProps = {
  strokeDasharray: '2 4',
  stroke: 'rgba(255,255,255,0.06)',
  vertical: false,
};

function computeNiceEconAxis(maxVal: number): { topTick: number; ticks: number[] } {
  if (!Number.isFinite(maxVal) || maxVal <= 0) {
    return { topTick: 1, ticks: [0, 0.25, 0.5, 0.75, 1] };
  }
  const targetMax = maxVal * 1.08;
  const roughStep = targetMax / 4;
  const mag = Math.pow(10, Math.floor(Math.log10(roughStep)));
  const norm = roughStep / mag;
  const niceFactor = [1, 1.5, 2, 2.5, 5, 10].find((f) => f >= norm) ?? 10;
  const niceStep = Number((niceFactor * mag).toPrecision(10));
  const stepCount = Math.max(1, Math.ceil(targetMax / niceStep));
  const topTick = Number((stepCount * niceStep).toPrecision(10));
  const ticks: number[] = [];
  for (let i = 0; i <= stepCount; i += 1) {
    ticks.push(Number((i * niceStep).toPrecision(10)));
  }
  return { topTick, ticks };
}

export const AnalyticsSection = React.memo(function AnalyticsSection({
  isLoading,
  isInitialized,
  chartData,
  aiAnalysis,
  selectedCity,
  mitigatedData,
  projection,
  baseDeathsNum,
  canopy = 0,
  coolRoof = 0,
  ssp = 'SSP2-4.5',
  biomeCoolingParams,
  onOpenDeepDive,
  briefingMeta,
}: {
  isLoading: boolean;
  isInitialized: boolean;
  chartData: { heatwave: any[]; economic: any[] };
  aiAnalysis: any;
  selectedCity: any;
  mitigatedData: any;
  projection: Projection | null;
  baseDeathsNum: number;
  canopy?: number;
  coolRoof?: number;
  ssp?: string;
  biomeCoolingParams?: { canopyMax: number; albedoMax: number; koppen?: string; wbtEff?: number };
  onOpenDeepDive?: () => void;
  briefingMeta?: {
    maxCanopyCap: number;
    maxRoofCap: number;
    baseP95?: number;
    rhP95?: number;
    gdpUsd?: number | null;
    population?: number | null;
    urbanProfile?: UrbanProfileData | null;
  };
}) {
  const overallReduction = (() => {
    if (!mitigatedData || !baseDeathsNum || isNaN(baseDeathsNum) || baseDeathsNum === 0) return 0;
    const saved = parseFloat(mitigatedData.savedDeathsNum) || 0;
    return Math.round((saved / baseDeathsNum) * 100);
  })();

  const isAdapting = canopy > 0 || coolRoof > 0;
  const { totalCooling: chartCooling } = computeAdaptationCooling({
    canopy,
    albedo: coolRoof,
    canopyMax: biomeCoolingParams?.canopyMax ?? 1.2,
    albedoMax: biomeCoolingParams?.albedoMax ?? 0.8,
    lat: selectedCity?.lat ?? selectedCity?.latitude ?? 0,
    koppen: biomeCoolingParams?.koppen,
  });

  const rawHeatwave = chartData?.heatwave;
  const normalizedHeatwave = React.useMemo(() => {
    if (!rawHeatwave || rawHeatwave.length === 0) return [];
    const list: Array<{ year: string | number; val: number; adaptVal?: number; [k: string]: unknown }> =
      rawHeatwave.map((d: { year?: string | number; val?: number; [k: string]: unknown }) => {
        const val = Math.round(Number(d.val ?? 0));
        return {
          ...d,
          year: d.year ?? '',
          val,
          ...(isAdapting ? { adaptVal: Math.max(0, Math.round(val - chartCooling * 3.5)) } : {}),
        };
      });
    const has2050 = list.some((d) => String(d.year) === '2050');
    if (!has2050) {
      const p2050 = projection && projection.year === 2050 ? Math.round(projection.heatwave_days) : null;
      const last = list[list.length - 1];
      const prev = list.length >= 2 ? list[list.length - 2] : last;
      const growth = last && prev ? Math.max(3, Math.round(last.val - prev.val)) : 10;
      const val2050 = p2050 ?? (last ? last.val + growth : 50);
      const val = Math.max(last?.val ?? 0, val2050);
      list.push({
        year: '2050',
        val,
        ...(isAdapting ? { adaptVal: Math.max(0, Math.round(val - chartCooling * 3.5)) } : {}),
      });
    }
    return list;
  }, [rawHeatwave, projection, isAdapting, chartCooling]);

  const rawEconomic = chartData?.economic;
  const economicChartData = React.useMemo(() => {
    if (!rawEconomic) return [];
    const econRatio =
      isAdapting && projection && projection.economic_decay_usd > 0 && mitigatedData?.lossNum != null
        ? Math.max(0, Math.min(1, mitigatedData.lossNum / projection.economic_decay_usd))
        : null;
    return rawEconomic.map((d: Record<string, unknown>) => {
      const noAction = Number(d.noAction ?? 0);
      if (!isAdapting) return { ...d, adapt: null };
      if (econRatio != null) {
        return { ...d, adapt: Number((noAction * econRatio).toFixed(1)) };
      }
      const hwMatch = normalizedHeatwave.find((h: any) => String(h.year) === String(d.year));
      const baseHw = Number(hwMatch?.val ?? projection?.heatwave_days ?? 30);
      const imp = computeMitigatedImpacts({
        canopy,
        albedo: coolRoof,
        canopyMax: biomeCoolingParams?.canopyMax ?? 1.2,
        albedoMax: biomeCoolingParams?.albedoMax ?? 0.8,
        lat: selectedCity?.lat ?? selectedCity?.latitude ?? 0,
        koppen: biomeCoolingParams?.koppen,
        baseTxx: projection?.peak_txx_c ?? projection?.peak_tx5d_c ?? 35,
        baseTx5d: projection?.peak_tx5d_c ?? 34,
        baseTmean: projection?.mean_temp_c ?? 20,
        baseHwDays: baseHw,
        baseWbt: projection?.wbt_max_c ?? 24,
        baseDeaths: baseDeathsNum,
        baseLossUsd: noAction * 1_000_000,
      });
      return { ...d, adapt: Number((imp.mitLossUsd / 1_000_000).toFixed(1)) };
    });
  }, [chartData?.economic, normalizedHeatwave, projection, mitigatedData?.lossNum, isAdapting, canopy, coolRoof, biomeCoolingParams, selectedCity, baseDeathsNum]);

  if (isLoading) return <LoadingSpinner />;
  if (!isInitialized) return null;

  const renderDeaths = projection ? Math.round(projection.attributable_deaths).toLocaleString() : '--';
  const renderLoss = projection ? fmtLoss(projection.economic_decay_usd) : '--';
  const renderTemp = projection ? (projection.peak_txx_c ?? projection.peak_tx5d_c).toFixed(1) : '--';
  const renderHeatwave = projection ? Math.round(projection.heatwave_days).toString() : '--';

  const hw2050 =
    normalizedHeatwave.find((d: any) => String(d.year) === '2050')?.val ??
    normalizedHeatwave[normalizedHeatwave.length - 1]?.val ??
    0;
  const hwDeltaPct = Math.round(((hw2050 - HISTORICAL_P95_BASELINE_DAYS) / HISTORICAL_P95_BASELINE_DAYS) * 100);
  const hwMaxVal = Math.max(
    HISTORICAL_P95_BASELINE_DAYS,
    ...normalizedHeatwave.map((d: any) => Number(d.val ?? 0)),
  );
  const hwTickStep = hwMaxVal <= 30 ? 10 : hwMaxVal <= 60 ? 20 : hwMaxVal <= 120 ? 25 : 50;
  const hwTopTick = Math.max(30, Math.ceil((hwMaxVal + 4) / hwTickStep) * hwTickStep);
  const hwTicks: number[] = [];
  for (let t = 0; t <= hwTopTick; t += hwTickStep) hwTicks.push(t);

  const econ2050Millions =
    chartData.economic?.find((d: any) => String(d.year) === '2050')?.noAction ??
    chartData.economic?.[chartData.economic.length - 1]?.noAction ??
    0;

  const econMaxVal = Math.max(
    0,
    ...(chartData.economic ?? []).map((d: any) => Number(d.noAction ?? 0)),
  );
  const econAxis = computeNiceEconAxis(econMaxVal);

  return (
    <div className="w-full space-y-0 bg-[#0D1117]">
      {/* ── CHARTS AREA ── */}
      {(chartData?.heatwave?.length > 0 || chartData?.economic?.length > 0) && (
        <section className="px-5 md:px-7 py-7 w-full border-b border-white/[0.08]">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
            <h2 className="font-sans text-[16px] font-semibold text-[#F3F6FA]">
              Projected Trajectory &amp; Mitigation
            </h2>
            <span className="font-sans tabular-nums text-[12px] font-medium px-2.5 py-1 rounded-md border border-white/[0.08] bg-[#131922] text-[#9AA5B4]">
              {ssp} · 2030–2050
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {/* HEATWAVE AREA-SPLINE CHART */}
            {chartData.heatwave.length > 0 && (
              <div className="p-5 rounded-xl border border-white/[0.08] bg-[#131922] flex flex-col">
                <div className="flex items-start justify-between gap-3 mb-3">
                  <div>
                    <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA]">
                      Heatwave Frequency
                    </h3>
                    <p className="font-sans text-[12px] text-[#8B95A5] mt-0.5">
                      Annual days above P95
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="font-sans tabular-nums text-[18px] font-semibold text-[#E89B3C] leading-none">
                      {hw2050}d
                    </p>
                    <p className="font-sans tabular-nums text-[11px] text-[#9AA5B4] mt-1">
                      {hwDeltaPct >= 0 ? `+${hwDeltaPct}%` : `${hwDeltaPct}%`} vs expected (P95)
                    </p>
                  </div>
                </div>

                <div className="w-full relative pt-3 border-t border-white/[0.06]" style={{ height: 'clamp(190px, 28vw, 236px)' }}>
                  <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={190} initialDimension={{ width: 420, height: 224 }}>
                    <AreaChart data={normalizedHeatwave} margin={{ top: 14, right: 18, bottom: 5, left: -12 }}>
                      <defs>
                        <linearGradient id="hwAreaFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#E89B3C" stopOpacity={0.28} />
                          <stop offset="100%" stopColor="#E89B3C" stopOpacity={0.0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid {...gridProps} />
                      <XAxis dataKey="year" {...axisProps} interval={0} />
                      <YAxis
                        {...axisProps}
                        width={42}
                        domain={[0, hwTopTick]}
                        ticks={hwTicks}
                        tickFormatter={(v) => `${v}d`}
                      />
                      <ReferenceLine
                        y={HISTORICAL_P95_BASELINE_DAYS}
                        stroke="rgba(148,163,184,0.35)"
                        strokeDasharray="4 4"
                        label={{
                          value: 'Expected (P95) · 18.3d',
                          position: 'insideTopRight',
                          fill: '#8B95A5',
                          fontSize: 10,
                          fontFamily: 'var(--font-sans), system-ui, sans-serif',
                        }}
                      />
                      <RechartsTooltip content={<HeatwaveTooltip />} />
                      <Area
                        type="monotone"
                        dataKey="val"
                        stroke="#E89B3C"
                        strokeWidth={2.5}
                        fill="url(#hwAreaFill)"
                        dot={{ r: 4, fill: '#0D1117', strokeWidth: 2, stroke: '#E89B3C' }}
                        activeDot={{ r: 6, fill: '#E89B3C', stroke: '#F3F6FA', strokeWidth: 2 }}
                        connectNulls
                      />
                      {isAdapting && (
                        <Area
                          type="monotone"
                          dataKey="adaptVal"
                          stroke="#34B37E"
                          strokeWidth={2}
                          strokeDasharray="4 3"
                          fill="none"
                          dot={{ r: 4, fill: '#34B37E', stroke: '#0D1117', strokeWidth: 1.5 }}
                          activeDot={{ r: 6, fill: '#34B37E', stroke: '#F3F6FA', strokeWidth: 2 }}
                          connectNulls
                        />
                      )}
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* ECONOMIC RISK GRADIENT BAR CHART */}
            {chartData.economic.length > 0 && (
              <div className="p-5 rounded-xl border border-white/[0.08] bg-[#131922] flex flex-col">
                <div className="flex items-start justify-between gap-3 mb-2">
                  <div>
                    <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA]">
                      Economic Risk
                    </h3>
                    <p className="font-sans text-[12px] text-[#8B95A5] mt-0.5">
                      Annual labor &amp; macro loss
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="font-sans tabular-nums text-[18px] font-semibold text-[#E86D52] leading-none">
                      {fmtLoss(Number(econ2050Millions) * 1_000_000)}
                    </p>
                    <p className="font-sans tabular-nums text-[11px] text-[#9AA5B4] mt-1">
                      2050 unmitigated
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-3 text-[11px] font-sans text-[#9AA5B4] mb-2">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-sm bg-[#D95B43]" aria-hidden="true" />
                    Unmitigated
                  </span>
                  {isAdapting && (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-[#34B37E]" aria-hidden="true" />
                      Mitigated
                    </span>
                  )}
                </div>

                <div className="w-full relative pt-3 border-t border-white/[0.06]" style={{ height: 'clamp(190px, 28vw, 236px)' }}>
                  <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={190} initialDimension={{ width: 420, height: 224 }}>
                    <BarChart
                      data={economicChartData}
                      margin={{ top: 24, right: 16, bottom: 5, left: 0 }}
                    >
                      <defs>
                        <linearGradient id="econBarGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#D95B43" />
                          <stop offset="100%" stopColor="#8C2D23" />
                        </linearGradient>
                      </defs>
                      <CartesianGrid {...gridProps} />
                      <XAxis dataKey="year" {...axisProps} interval={0} />
                      <YAxis
                        {...axisProps}
                        width={60}
                        domain={[0, econAxis.topTick]}
                        ticks={econAxis.ticks}
                        tickFormatter={(v) => {
                          const usd = Number(v) * 1_000_000;
                          if (usd === 0) return '$0';
                          return fmtLoss(usd);
                        }}
                      />
                      <RechartsTooltip content={<EconomicTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                      <Bar
                        dataKey="noAction"
                        name="Unmitigated (No Action)"
                        fill="url(#econBarGrad)"
                        radius={[6, 6, 0, 0]}
                        maxBarSize={56}
                      >
                        <LabelList
                          dataKey="noAction"
                          position="top"
                          formatter={(v: any) => fmtLoss(Number(v) * 1_000_000)}
                          style={{
                            fill: '#CBD5E1',
                            fontSize: 11,
                            fontWeight: 500,
                            fontFamily: 'var(--font-sans), system-ui, sans-serif',
                          }}
                        />
                      </Bar>
                      {isAdapting && (
                        <Bar
                          dataKey="adapt"
                          name="With Adaptation"
                          fill="#34B37E"
                          radius={[6, 6, 0, 0]}
                          maxBarSize={56}
                        >
                          <LabelList
                            dataKey="adapt"
                            position="top"
                            formatter={(v: any) => (v == null ? '' : fmtLoss(Number(v) * 1_000_000))}
                            style={{
                              fill: '#34B37E',
                              fontSize: 10,
                              fontWeight: 500,
                              fontFamily: 'var(--font-sans), system-ui, sans-serif',
                            }}
                          />
                        </Bar>
                      )}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* ADAPTATION IMPACT PANEL */}
            {mitigatedData && (
              <AdaptationImpactSummary
                reductionPct={overallReduction}
                mitigatedData={mitigatedData}
                projection={projection}
                canopy={canopy}
                albedo={coolRoof}
                canopyMax={biomeCoolingParams?.canopyMax ?? 1.2}
                albedoMax={biomeCoolingParams?.albedoMax ?? 0.8}
                lat={selectedCity?.lat ?? selectedCity?.latitude ?? 0}
                koppen={biomeCoolingParams?.koppen}
              />
            )}
          </div>
        </section>
      )}

      {/* ── ANALYST SUMMARY AREA ── */}
      {aiAnalysis && (
        <section className="px-5 md:px-7 py-8 w-full">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 mb-5">
            <div>
              <h2 className="font-sans text-[15px] font-semibold text-[#F3F6FA]">
                Analyst Summary
              </h2>
              {selectedCity && (
                <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-0.5">
                  Climate risk profile · {selectedCity.name}
                </p>
              )}
            </div>
            <span className="font-sans tabular-nums text-[11.5px] px-2.5 py-1 rounded-md border border-white/[0.08] bg-[#131922] text-[#9AA5B4] w-fit">
              {formatEnsembleLabel(projection)} · computed projection
            </span>
          </div>

          {(() => {
            const liveBrief = projection
              ? buildCityBriefing({
                  cityName: selectedCity?.name || selectedCity?.locationQuery || 'Selected City',
                  year: projection.year ?? 2050,
                  ssp,
                  canopy,
                  albedo: coolRoof,
                  maxCanopyCap: briefingMeta?.maxCanopyCap ?? 50,
                  maxRoofCap: briefingMeta?.maxRoofCap ?? 100,
                  canopyMax: biomeCoolingParams?.canopyMax ?? 1.2,
                  albedoMax: biomeCoolingParams?.albedoMax ?? 0.8,
                  lat: selectedCity?.lat ?? selectedCity?.latitude ?? 0,
                  koppen: biomeCoolingParams?.koppen,
                  rhP95: briefingMeta?.rhP95,
                  baseWbtEff: biomeCoolingParams?.wbtEff,
                  baseTxx: projection.peak_txx_c ?? projection.peak_tx5d_c,
                  baseTx5d: projection.peak_tx5d_c,
                  baseTmean: projection.mean_temp_c,
                  baseP95: briefingMeta?.baseP95,
                  baseHwDays: projection.heatwave_days,
                  baseWbt: projection.wbt_max_c ?? 0,
                  baseDeaths: projection.attributable_deaths,
                  baseLossUsd: projection.economic_decay_usd,
                  baseUhi: projection.uhi_intensity_c,
                  gdpUsd: briefingMeta?.gdpUsd,
                  population: briefingMeta?.population,
                  urbanProfile: briefingMeta?.urbanProfile,
                  aiAnalysis,
                })
              : null;
            if (!liveBrief) return null;
            return (
              <div className="mb-5 w-full rounded-xl border border-white/[0.08] bg-[#131922] px-4 py-3.5 sm:px-5 sm:py-4">
                <p className="w-full font-sans text-[13.5px] leading-relaxed text-[#CBD5E1]">
                  {liveBrief.executiveSummary}
                  {onOpenDeepDive && (
                    <button
                      type="button"
                      onClick={onOpenDeepDive}
                      className="inline-flex items-center gap-1 ml-1.5 text-sky-400 hover:text-sky-300 font-medium underline-offset-4 hover:underline transition-colors cursor-pointer"
                    >
                      Read full briefing in Deep Dive →
                    </button>
                  )}
                </p>
              </div>
            );
          })()}

          {mitigatedData && (
            <div className="border border-white/[0.08] bg-[#131922] rounded-xl overflow-hidden">
              <div className="flex items-center justify-between px-5 py-3.5 border-b border-white/[0.08]">
                <h3 className="font-sans text-[13px] font-semibold text-[#F3F6FA]">
                  Unmitigated vs Mitigation Impact
                </h3>
                <span className="font-sans text-[11.5px] font-medium text-[#34B37E]">
                  Live physics calculation
                </span>
              </div>

              <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08]">
                {[
                  {
                    label: 'Attributable Deaths',
                    baseline: renderDeaths,
                    mitigated: mitigatedData.deaths || renderDeaths,
                    saved: `${mitigatedData.savedDeaths || '0'} lives`,
                    baseColor: '#E05252',
                  },
                  {
                    label: 'Economic Loss',
                    baseline: renderLoss,
                    mitigated: mitigatedData.loss || renderLoss,
                    saved: mitigatedData.savedLoss || '$0',
                    baseColor: '#E89B3C',
                  },
                  {
                    label: 'Peak daily max (TXx)',
                    baseline: `${renderTemp}°C`,
                    mitigated: `${mitigatedData.temp || renderTemp}°C`,
                    saved: `${mitigatedData.tempDelta || '0.0'}°C`,
                    baseColor: '#D97724',
                  },
                  {
                    label: 'Heatwave Days',
                    baseline: `${renderHeatwave}d`,
                    mitigated: `${mitigatedData.heatwave || renderHeatwave}d`,
                    saved: `${mitigatedData.hwDelta || '0'}d`,
                    baseColor: '#E89B3C',
                  },
                ].map((item) => (
                  <div key={item.label} className="flex flex-col p-4 md:p-5 gap-3">
                    <p className="font-sans text-[12px] font-medium text-[#9AA5B4]">
                      {item.label}
                    </p>
                    <div>
                      <p className="font-sans text-[11px] text-[#8490A1]">Without mitigation</p>
                      <p className="text-[20px] font-sans font-semibold tabular-nums mt-0.5" style={{ color: item.baseColor }}>
                        {item.baseline}
                      </p>
                    </div>
                    <div>
                      <p className="font-sans text-[11px] text-[#8490A1]">With mitigation</p>
                      <p className="text-[20px] font-sans font-semibold tabular-nums text-[#F3F6FA] mt-0.5">
                        {item.mitigated}
                      </p>
                    </div>
                    <div className="flex items-center justify-between rounded-md bg-[#0D1117] border border-white/[0.06] px-3 py-1.5 mt-auto">
                      <span className="font-sans text-[11px] text-[#9AA5B4]">Saved</span>
                      <span className="font-sans text-[12px] text-[#34B37E] font-semibold tabular-nums">
                        ↓ {item.saved}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
});
