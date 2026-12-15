'use client';
import React from 'react';

type EraData = {
  label?: string;
  peak_temp?: string;
  peak_txx?: string;
  avg_mean_temp?: string;
};

export interface HistoricalErasPanelProps {
  historicalEras: Record<string, EraData>;
  projectedPeakTemp?: number | null;
  targetYear?: number | string;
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
  projectedPeakTemp,
  targetYear = 2050,
}: HistoricalErasPanelProps) {
  const baseTx5d = parseFloat(historicalEras.era1?.peak_temp ?? '0');
  const era2Tx5d = parseFloat(historicalEras.era2?.peak_temp ?? '0');
  const era3Tx5d = parseFloat(historicalEras.era3?.peak_temp ?? '0');

  const baseTxx = parseFloat(historicalEras.era1?.peak_txx ?? historicalEras.era1?.peak_temp ?? '0');
  const era2Txx = parseFloat(historicalEras.era2?.peak_txx ?? historicalEras.era2?.peak_temp ?? '0');
  const era3Txx = parseFloat(historicalEras.era3?.peak_txx ?? historicalEras.era3?.peak_temp ?? '0');

  const delta2 = (era2Tx5d - baseTx5d).toFixed(1);
  const delta2Val = parseFloat(delta2);
  const delta2Icon = delta2Val < 0 ? '▼' : '▲';
  const delta2Text = `${delta2Icon} ${delta2Val >= 0 ? `+${delta2}` : delta2}°C`;

  const delta3 = (era3Tx5d - baseTx5d).toFixed(1);
  const delta3Val = parseFloat(delta3);
  const delta3Icon = delta3Val < 0 ? '▼' : '▲';
  const delta3Text = `${delta3Icon} ${delta3Val >= 0 ? `+${delta3}` : delta3}°C`;

  const referenceMax = Math.max(
    projectedPeakTemp && Number.isFinite(projectedPeakTemp) ? projectedPeakTemp : 0,
    baseTx5d,
    era2Tx5d,
    era3Tx5d,
    1,
  );
  const hasProjectedRef = Boolean(projectedPeakTemp && Number.isFinite(projectedPeakTemp));

  const cards = [
    {
      title: 'Baseline Era',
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
      delta: delta2Text,
      deltaWarming: delta2Val > 0.1,
    },
    {
      title: 'Current Climate',
      period: historicalEras.era3?.label || '2015–2024',
      peak: historicalEras.era3?.peak_temp,
      peakNum: era3Tx5d,
      mean: historicalEras.era3?.avg_mean_temp,
      delta: delta3Text,
      deltaWarming: delta3Val > 0.1,
    },
  ];

  return (
    <div className="w-full max-w-[1440px] mt-3 relative overflow-visible animate-fadeIn">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 px-1 pb-3">
        <h2 className="font-sans text-[15px] font-semibold text-[#F3F6FA]">
          Historical Climate Record
        </h2>
        <span className="font-sans tabular-nums text-[12px] text-[#8B95A5]" title="10-year averages of ERA5 annual peaks can show natural decadal ENSO/NAO variability before warming accelerates post-2030.">
          ERA5 observed non-overlapping decades{hasProjectedRef ? ` · Tx5d vs ${targetYear} projected (${projectedPeakTemp!.toFixed(1)}°C)` : ''}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {cards.map((c) => {
          const fillPct = Math.max(8, Math.min(100, (c.peakNum / referenceMax) * 100));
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
                      {c.peak}°C
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-sans text-[11.5px] text-[#8B95A5] mb-0.5">
                      Mean Temp
                    </p>
                    <p className="text-[17px] font-sans font-medium tabular-nums text-[#F3F6FA]">
                      {c.mean}°C
                    </p>
                  </div>
                </div>
              </div>

              <div className="mt-5 pt-3 border-t border-white/[0.06]">
                <div className="flex items-center justify-between text-[11px] font-sans tabular-nums text-[#8B95A5] mb-1.5">
                  <span>{hasProjectedRef ? `vs ${targetYear} Projected Tx5d` : 'Observed Tx5d'}</span>
                  <span>
                    {c.peakNum.toFixed(1)}°C{hasProjectedRef ? ` vs ${projectedPeakTemp!.toFixed(1)}°C` : ''}
                  </span>
                </div>
                <div className="w-full h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                  <div
                    className="h-full rounded-full transition-all duration-500 bg-[#64748B]"
                    style={{ width: `${fillPct.toFixed(1)}%` }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {era3Tx5d < baseTx5d && (
        <p className="mt-2.5 px-1 font-sans text-[11.5px] text-[#8B95A5]">
          Note: 0.25° ERA5 daytime maxima reflect regional decadal variability (aerosols, irrigation, ENSO); 2050 CMIP6 warming is anchored to the recent baseline.
        </p>
      )}
    </div>
  );
}
