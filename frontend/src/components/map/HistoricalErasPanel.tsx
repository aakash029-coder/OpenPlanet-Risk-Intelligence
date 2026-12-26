'use client';
import React from 'react';

type EraData = {
  label?: string;
  peak_temp?: string | number | null;
  peak_txx?: string | number | null;
  avg_mean_temp?: string | number | null;
};

const fmtTemp1 = (val: string | number | undefined | null): string => {
  if (val === undefined || val === null || val === '') return '—';
  const n = Number(val);
  return Number.isFinite(n) ? `${n.toFixed(1)}°C` : '—';
};

const parseNullableNum = (val: string | number | undefined | null): number | null => {
  if (val === undefined || val === null || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) ? n : null;
};

export interface HistoricalErasPanelProps {
  historicalEras: Record<string, EraData>;
  historicalDataAvailable?: boolean;
  projectedPeakTemp?: number | null;
  projectedTx5d?: number | null;
  targetYear?: number | string;
  isSimulating?: boolean;
}

const round1 = (v: number): number => {
  const r = Math.round(v * 10) / 10;
  return Math.abs(r) < 0.05 ? 0 : r;
};

const fmtDelta = (v: number): string => {
  const r = round1(v);
  return r > 0 ? `+${r.toFixed(1)}°C` : `${r.toFixed(1)}°C`;
};

function getGlobalTrendNote(params: {
  e1: number;
  e2: number;
  e3: number;
  m1?: number | null;
  m3?: number | null;
  proj: number;
  targetYear?: string | number;
}): { label: string; text: string } | null {
  const { e1, e2, e3, m1, m3, proj, targetYear = "2050" } = params;
  if (![e1, e2, e3, proj].every((n) => typeof n === "number" && Number.isFinite(n))) return null;

  const r1 = round1(e1), r2 = round1(e2), r3 = round1(e3), rp = round1(proj);
  const netTx = round1(r3 - r1);
  const meanPart =
    typeof m1 === "number" && typeof m3 === "number" && Number.isFinite(m1) && Number.isFinite(m3)
      ? ` (${fmtDelta(m3 - m1)} annual mean)`
      : "";
  const futureClause =
    rp > r3
      ? `${targetYear} CMIP6 warming (${rp.toFixed(1)}°C) anchors forced radiative warming to the recent climatological baseline.`
      : `Selected ${targetYear} projection (${rp.toFixed(1)}°C) reflects 7-model CMIP6 HighResMIP ensemble averaging and any active adaptation cooling relative to the 2015–2024 peak.`;

  if (r3 < r1) {
    return {
      label: "DECADAL MASKING",
      text: `30-yr ERA5 delta: ${fmtDelta(netTx)} Tx5d${meanPart}. 10-yr 0.25° daytime maxima reflect regional variability (aerosols, irrigation, ENSO/NAO) and omit sub-grid urban concrete growth; ${futureClause}`,
    };
  }
  if (r2 < r1) {
    const midDelta = r2 - r1;
    const midPhrase =
      midDelta < -0.3
        ? `Mid-record dip reflects natural decadal variability (a quieter heatwave decade) rather than cooling; ${targetYear} CMIP6 warming (${rp.toFixed(1)}°C) anchors forced radiative warming to the recent climatological baseline.`
        : midDelta > 0.3
        ? `Mid-record spike reflects intense single-decade heatwave clusters inside a 10-yr window; ${targetYear} CMIP6 warming (${rp.toFixed(1)}°C) anchors forced radiative warming to the recent climatological baseline.`
        : `10-yr windows reflect natural climate variability (ENSO/regional circulation) around a warming trend; ${targetYear} CMIP6 warming (${rp.toFixed(1)}°C) anchors forced radiative warming to the recent climatological baseline.`;
    return {
      label: "EXTREME-EVENT VARIANCE",
      text: `30-yr net shift: ${fmtDelta(netTx)} Tx5d${meanPart}. ${midPhrase}`,
    };
  }
  if (r2 > r3) {
    return {
      label: "DECADAL OSCILLATION",
      text: `30-yr net shift: ${fmtDelta(netTx)} Tx5d${meanPart}. The 2005–2014 peak reflects concentrated extreme years in a short 10-yr sample; ${futureClause}`,
    };
  }
  if (rp < r3) {
    return { label: "RECENT PEAK VS PROJECTION", text: `30-yr net shift: ${fmtDelta(netTx)} Tx5d${meanPart}. ${futureClause}` };
  }
  if (netTx <= 0.2 && round1(rp - r3) >= 1.0) {
    return { label: "MASKED BASELINE", text: `30-yr ERA5 Tx5d stayed near-flat (${fmtDelta(netTx)}${meanPart}) due to short-term regional variability; ${futureClause}` };
  }
  return null;
}

function SustainedHeatLabel() {
  const [tipPos, setTipPos] = React.useState<{ top: number; left: number } | null>(null);
  const btnRef = React.useRef<HTMLSpanElement>(null);
  const showTip = () => {
    if (!btnRef.current) return;
    const r = btnRef.current.getBoundingClientRect();
    setTipPos({ top: r.top - 8, left: r.left + r.width / 2 });
  };
  return (
    <div className="flex items-center gap-1.5 mb-1">
      <p className="font-sans text-[12px] font-medium text-[#9AA5B4]">
        Sustained Heat Average (Tx5d)
      </p>
      <span
        ref={btnRef}
        className="flex items-center justify-center w-3.5 h-3.5 rounded-full border border-white/[0.16] text-[9px] font-sans text-[#9AA5B4] cursor-help"
        onMouseEnter={showTip}
        onMouseLeave={() => setTipPos(null)}
      >
        i
      </span>
      {tipPos && (
        <div
          className="fixed w-72 p-3 bg-[#0D1117] border border-white/[0.14] text-[#9AA5B4] font-sans text-[11.5px] leading-relaxed rounded-md shadow-xl z-[9999] -translate-x-1/2 -translate-y-full pointer-events-none"
          style={{ top: tipPos.top, left: tipPos.left }}
        >
          Decadal mean of each calendar year&apos;s maximum 5-day rolling Tmax (Tx5d), smoothing single-day spikes into a stable actuarial baseline.
        </div>
      )}
    </div>
  );
}

export default function HistoricalErasPanel({
  historicalEras,
  historicalDataAvailable,
  projectedPeakTemp,
  projectedTx5d,
  targetYear = 2050,
  isSimulating = false,
}: HistoricalErasPanelProps) {
  const baseTx5d = parseNullableNum(historicalEras.era1?.peak_temp);
  const era2Tx5d = parseNullableNum(historicalEras.era2?.peak_temp);
  const era3Tx5d = parseNullableNum(historicalEras.era3?.peak_temp);

  const eraMissing =
    historicalDataAvailable === false ||
    baseTx5d === null ||
    era2Tx5d === null ||
    era3Tx5d === null;

  const computeDelta = (eraVal: number | null, baseVal: number | null) => {
    if (eraMissing || eraVal === null || baseVal === null) {
      return { text: null as string | null, warming: false };
    }
    const delta = (eraVal - baseVal).toFixed(1);
    const deltaVal = parseFloat(delta);
    const icon = deltaVal < 0 ? '▼' : '▲';
    return {
      text: `${icon} ${deltaVal >= 0 ? `+${delta}` : delta}°C`,
      warming: deltaVal > 0.1,
    };
  };

  const d2 = computeDelta(era2Tx5d, baseTx5d);
  const d3 = computeDelta(era3Tx5d, baseTx5d);

  const projTx5d = projectedTx5d ?? projectedPeakTemp ?? null;
  const hasProjectedRef = Boolean(projTx5d !== null && Number.isFinite(projTx5d));
  const totalWarmingDelta =
    baseTx5d !== null
      ? Math.max(
          0.1,
          hasProjectedRef ? projTx5d! - baseTx5d : 0,
          era2Tx5d !== null ? era2Tx5d - baseTx5d : 0,
          era3Tx5d !== null ? era3Tx5d - baseTx5d : 0,
        )
      : 0.1;

  const m1Val = parseNullableNum(historicalEras.era1?.avg_mean_temp);
  const m3Val = parseNullableNum(historicalEras.era3?.avg_mean_temp);
  const trendNote =
    !eraMissing &&
    hasProjectedRef &&
    baseTx5d !== null &&
    era2Tx5d !== null &&
    era3Tx5d !== null
      ? getGlobalTrendNote({
          e1: baseTx5d,
          e2: era2Tx5d,
          e3: era3Tx5d,
          m1: m1Val,
          m3: m3Val,
          proj: projTx5d!,
          targetYear,
        })
      : null;

  const cards = [
    {
      title: 'Reference era',
      period: historicalEras.era1?.label || '1995–2004',
      peak: historicalEras.era1?.peak_temp,
      peakNum: baseTx5d,
      mean: historicalEras.era1?.avg_mean_temp,
      delta: null as string | null,
      deltaWarming: false,
    },
    {
      title: 'Mid-Record Era',
      period: historicalEras.era2?.label || '2005–2014',
      peak: historicalEras.era2?.peak_temp,
      peakNum: era2Tx5d,
      mean: historicalEras.era2?.avg_mean_temp,
      delta: d2.text,
      deltaWarming: d2.warming,
    },
    {
      title: 'Current Climate',
      period: historicalEras.era3?.label || '2015–2024',
      peak: historicalEras.era3?.peak_temp,
      peakNum: era3Tx5d,
      mean: historicalEras.era3?.avg_mean_temp,
      delta: d3.text,
      deltaWarming: d3.warming,
    },
  ];

  return (
    <div className="w-full max-w-[1680px] mt-3 relative overflow-visible animate-fadeIn">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 px-1 pb-3">
        <h2 className="font-sans text-[15px] font-semibold text-[#F3F6FA]">
          Historical Climate Record
        </h2>
        <span className="font-sans tabular-nums text-[12px] text-[#8B95A5]" title="10-year averages of ERA5 annual peaks can show natural decadal ENSO/NAO variability before warming accelerates post-2030.">
          ERA5 observed non-overlapping decades{hasProjectedRef ? ` · Tx5d vs ${targetYear} projected (${projTx5d!.toFixed(1)}°C)` : ''}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {cards.map((c, idx) => {
          const isReference = idx === 0;
          const deltaFromBase =
            baseTx5d !== null && c.peakNum !== null ? c.peakNum - baseTx5d : null;
          const positiveWarming = deltaFromBase !== null && deltaFromBase > 0 ? deltaFromBase : 0;
          const sharePct =
            !isReference && deltaFromBase !== null && totalWarmingDelta > 0
              ? Math.max(0, Math.min(100, (positiveWarming / totalWarmingDelta) * 100))
              : 0;
          const deltaText = isReference
            ? 'Reference · 0.0°C Δ'
            : deltaFromBase === null
            ? '—'
            : deltaFromBase > 0.05
            ? `+${deltaFromBase.toFixed(1)}°C / +${totalWarmingDelta.toFixed(1)}°C (${Math.round(sharePct)}%)`
            : deltaFromBase < -0.05
            ? `${deltaFromBase.toFixed(1)}°C vs ref`
            : '0.0°C vs ref';
          return (
            <div
              key={c.title}
              className="relative flex flex-col justify-between p-5 rounded-xl bg-[#0D1117] border border-white/[0.08] hover:border-white/[0.15] transition-colors overflow-visible"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-4">
                  <p className="font-sans text-[13px] font-semibold text-[#94A3B8]">
                    {c.title}
                  </p>
                  <div className="flex items-center gap-2">
                    <span className="font-sans tabular-nums text-[11px] font-medium px-2 py-0.5 rounded-md border border-white/[0.08] bg-[#131922] text-[#9AA5B4]">
                      {c.period}
                    </span>
                    {c.delta && (
                      <span
                        className="font-sans tabular-nums text-[11px] font-semibold px-2 py-0.5 rounded-md border"
                        style={{
                          color: c.deltaWarming ? '#F59E0B' : '#60A5FA',
                          borderColor: c.deltaWarming ? 'rgba(245,158,11,0.35)' : 'rgba(96,165,250,0.30)',
                          backgroundColor: c.deltaWarming ? 'rgba(245,158,11,0.12)' : 'rgba(96,165,250,0.10)',
                        }}
                      >
                        {c.delta}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-end justify-between gap-4">
                  <div>
                    <SustainedHeatLabel />
                    <p className="text-[32px] md:text-[34px] font-sans font-semibold leading-none tabular-nums tracking-[-0.02em] text-[#F1F5F9]">
                      {fmtTemp1(c.peak)}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-sans text-[11.5px] text-[#8B95A5] mb-0.5">
                      Mean Temp
                    </p>
                    <p className="text-[17px] font-sans font-medium tabular-nums text-[#F3F6FA]">
                      {fmtTemp1(c.mean)}
                    </p>
                  </div>
                </div>
              </div>

              <div className="mt-5 pt-3 border-t border-white/[0.06]">
                <div className="flex items-center justify-between text-[11px] font-sans tabular-nums text-[#8B95A5] mb-1.5">
                  <span>
                    {hasProjectedRef
                      ? isSimulating
                        ? `Share of warming (unmitigated ${targetYear})`
                        : `Share of warming to ${targetYear}`
                      : 'Delta vs 1995–2004 ref'}
                  </span>
                  <span>{deltaText}</span>
                </div>
                <div className="w-full h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      positiveWarming > 0.05 ? 'bg-[#E89B3C]' : 'bg-[#64748B]'
                    }`}
                    style={{ width: `${sharePct.toFixed(1)}%` }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {eraMissing && (
        <div className="mt-3 rounded-lg border border-amber-500/25 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200 leading-relaxed">
          Historical ERA5 baseline unavailable for this coordinate.
        </div>
      )}

      {trendNote && (
        <div className="mt-3 rounded-lg border border-slate-800 bg-slate-900/60 px-3.5 py-2.5 text-xs text-slate-300 leading-relaxed">
          <span className="mr-2 rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] tracking-wider text-slate-200">
            {trendNote.label}
          </span>
          {trendNote.text}
        </div>
      )}
    </div>
  );
}
