'use client';

import React, { useState } from 'react';
import type { AuditTrail, AuditTrailMortality, AuditTrailEconomics } from '@/types/climate';
import { formatNumber, formatCurrency } from '@/lib/format';
import { computeAdaptationCapexUsd, computeMitigatedImpacts } from '@/lib/adaptationPhysics';
import { getWetBulbStatus } from '@/lib/statusThresholds';
import DerivationModal, { type DerivationKind, type DerivationSectionData } from '@/components/ui/DerivationModal';

export type CalcAuditSection = AuditTrailMortality | AuditTrailEconomics;

export interface Projection {
  year: number;
  source: string;
  heatwave_days: number;
  heatwave_days_exact?: number;
  peak_tx5d_c: number;
  peak_txx_c?: number;
  mean_temp_c?: number;
  attributable_deaths: number;
  economic_decay_usd: number;
  wbt_max_c?: number;
  uhi_intensity_c?: number;
  grid_stress_factor?: number;
  region?: string;
  audit_trail?: AuditTrail;
}

export interface RiskResult {
  threshold_c: number;
  cooling_offset_c: number;
  gdp_usd: number | null;
  population: number | null;
  projections: Projection[];
  baseline: { baseline_mean_c: number | null };
  era5_humidity_p95?: number;
}

// Route all numeric/monetary output through lib/format.ts SoT
export const fmt = (n: number | null | undefined, d = 1): string => formatNumber(n, d);
export const fmtUSD = (n: number | null | undefined): string => formatCurrency(n);

export function getWBTStatus(wbt: number) {
  return getWetBulbStatus(wbt);
}

export function cleanResearchText(t: string | null): string {
  if (!t) return '';
  return t
    .replace(/\*/g, '')
    .replace(/([a-z])([.?!])([A-Z])/g, '$1$2 $3')
    .replace(/\beuros?\b/gi, 'USD')
    .replace(/€/g, '$');
}

export const SourceLine = ({ source }: { source: string }) => (
  <p className="mt-2 font-sans text-[12px] text-[#8B95A5]">{source}</p>
);

export const EstimateDisclaimer = ({ text }: { text: string }) => (
  <div className="bg-amber-950/20 border border-amber-500/20 rounded-xl px-4 py-3 mt-4">
    <p className="font-sans text-[12px] text-amber-200/80 leading-relaxed">{text}</p>
  </div>
);

export const CalcBtn = ({ onClick }: { onClick: () => void }) => (
  <button
    type="button"
    onClick={onClick}
    className="inline-flex items-center justify-center gap-2 px-3.5 py-2 min-h-[40px] sm:min-h-[36px] rounded-lg border border-white/[0.12] bg-[#131922] text-[13px] font-sans font-medium text-[#CBD5E1] hover:text-white hover:border-white/[0.24] hover:bg-[#19212D] transition-colors whitespace-nowrap"
    style={{ touchAction: 'manipulation' }}
  >
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="4" y="2" width="16" height="20" rx="2" />
      <line x1="8" y1="6" x2="16" y2="6" />
      <line x1="8" y1="10" x2="16" y2="10" />
      <line x1="8" y1="14" x2="12" y2="14" />
      <line x1="8" y1="18" x2="12" y2="18" />
    </svg>
    <span>Calculation Details</span>
  </button>
);

// ─────────────────────────────────────────────────────────────────
// CALC MODAL (Routes directly to unified DerivationModal)
// ─────────────────────────────────────────────────────────────────
export const CalcModal = ({
  open,
  onClose,
  auditSection,
  title,
  disclaimer,
  kind,
  cityName,
  year,
  ssp,
  computedValue,
  scopeOverride,
}: {
  open: boolean;
  onClose: () => void;
  auditSection: CalcAuditSection | null;
  title: string;
  disclaimer: string;
  kind?: DerivationKind;
  cityName?: string | null;
  year?: number | string | null;
  ssp?: string | null;
  computedValue?: number | null;
  scopeOverride?: string | null;
}) => {
  const inferredKind: DerivationKind =
    kind ?? (title.toLowerCase().includes('econ') ? 'economics' : 'mortality');

  return (
    <DerivationModal
      open={open}
      onClose={onClose}
      kind={inferredKind}
      data={(auditSection as unknown as DerivationSectionData) ?? null}
      cityName={cityName}
      year={year}
      ssp={ssp}
      computedValue={computedValue}
      scopeOverride={scopeOverride}
      disclaimer={disclaimer}
    />
  );
};

// ═══════════════════════════════════════════════════════════════
// ADAPTATION ROI ENGINE
// ═══════════════════════════════════════════════════════════════
export const AdaptationROI = ({
  selectedProj,
  gdp_usd,
  population,
  canopy,
  albedo,
  setCanopy,
  setAlbedo,
  lat = 0,
  koppen,
  canopyMax = 1.2,
  albedoMax = 0.8,
  maxCanopyCap = 50,
  maxRoofCap = 100,
  rhP95,
  baseP95,
  baseWbtEff,
  builtUpPct = null,
  pppPriceLevelRatio = 1.0,
  pppYear = null,
}: {
  selectedProj: Projection;
  gdp_usd: number | null;
  population: number | null;
  canopy: number;
  albedo: number;
  setCanopy: (v: number) => void;
  setAlbedo: (v: number) => void;
  lat?: number;
  koppen?: string;
  canopyMax?: number;
  albedoMax?: number;
  maxCanopyCap?: number;
  maxRoofCap?: number;
  rhP95?: number;
  baseP95?: number;
  baseWbtEff?: number;
  builtUpPct?: number | null;
  pppPriceLevelRatio?: number | null;
  pppYear?: number | null;
}) => {
  const [discountRate, setDiscountRate] = useState<0 | 0.03 | 0.05>(0);
  const modeledCanopy = Math.min(canopy, maxCanopyCap);
  const modeledAlbedo = Math.min(albedo, maxRoofCap);
  // TODO(science): add canopy-maturation ramp and annual maintenance costs.
  // TODO(science): replace population/GDP proxy with area-based costs (km² canopy, m² roof × unit cost).
  // Capex scales by World Bank ICP PPP price level ratio (PA.NUS.PPP / PA.NUS.FCRF, US=1.00, clamped [0.22, 1.45]).
  const capex = computeAdaptationCapexUsd({
    canopyPct: modeledCanopy,
    albedoPct: modeledAlbedo,
    population: population ?? 5e6,
    gdpUsd: gdp_usd ?? 50e9,
    pppPriceLevelRatio,
  });
  const totalInvest = capex.totalCapexUsd;
  const pppTag = `× ${capex.pppMultiplier.toFixed(2)}× PPP${pppYear ? ` (${pppYear})` : ''}`;
  const pvFactor =
    discountRate === 0 ? 30 : (1 - Math.pow(1 + discountRate, -30)) / discountRate;
  const imp = computeMitigatedImpacts({
    canopy: modeledCanopy,
    albedo: modeledAlbedo,
    canopyMax,
    albedoMax,
    lat,
    koppen,
    rhP95,
    baseWbtEff,
    baseTxx: selectedProj.peak_txx_c ?? selectedProj.peak_tx5d_c,
    baseTx5d: selectedProj.peak_tx5d_c,
    baseTmean: selectedProj.mean_temp_c ?? 20,
    baseP95,
    baseHwDays: selectedProj.heatwave_days,
    heatwave_days_exact: selectedProj.heatwave_days_exact,
    baseWbt: selectedProj.wbt_max_c ?? 24,
    baseDeaths: selectedProj.attributable_deaths,
    baseLossUsd: selectedProj.economic_decay_usd,
    baseUhi: selectedProj.uhi_intensity_c,
    gdpUsd: gdp_usd,
    population,
    builtUpPct,
  });
  const savedDeaths = imp.savedDeaths;
  const savedLoss = imp.savedLossUsd;
  const pvBenefit = savedLoss * pvFactor;
  const roi = totalInvest > 0 ? ((pvBenefit - totalInvest) / totalInvest) * 100 : 0;
  const costPerLife = savedDeaths > 0 ? totalInvest / (savedDeaths * 30) : 0;
  const payback = totalInvest > 0 && savedLoss > 0 ? totalInvest / savedLoss : Infinity;
  const roiColor =
    roi > 200
      ? 'text-[#34B37E]'
      : roi > 50
      ? 'text-[#4B9CD3]'
      : roi > 0
      ? 'text-[#E89B3C]'
      : 'text-[#E05252]';

  const partialCanopy = Math.max(1, Math.round(maxCanopyCap * 0.5));
  const partialAlbedo = Math.max(1, Math.round(maxRoofCap * 0.5));
  const presets = [
    { label: 'Baseline', canopy: 0, albedo: 0, desc: 'Unmitigated (0 / 0%)' },
    {
      label: 'Partial',
      canopy: partialCanopy,
      albedo: partialAlbedo,
      desc: `+${partialCanopy} / +${partialAlbedo}%`,
    },
    {
      label: 'Max Feasible',
      canopy: maxCanopyCap,
      albedo: maxRoofCap,
      desc: `+${maxCanopyCap} / +${maxRoofCap}%`,
    },
  ];

  return (
    <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 sm:p-6">
      <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4 mb-6">
        <div>
          <h3 className="text-[15px] sm:text-[16px] font-sans text-[#F3F6FA] font-semibold">
            Adaptation ROI Engine
          </h3>
          <p className="text-[13px] font-sans text-[#9AA5B4] mt-1">
            Estimated deployment investment vs avoided loss over a 30-year horizon ·{' '}
            {discountRate === 0
              ? '0% discount rate (undiscounted nominal · 30.0× annual)'
              : `${(discountRate * 100).toFixed(0)}% social discount rate (PVF ${pvFactor.toFixed(2)}×)`}
          </p>
          <div className="inline-flex items-center gap-1 mt-2" role="group" aria-label="Social discount rate">
            {([0, 0.03, 0.05] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setDiscountRate(r)}
                className={`px-2 py-0.5 rounded text-[11px] font-sans border transition-colors ${
                  discountRate === r
                    ? 'border-[#4B9CD3]/60 bg-[#4B9CD3]/15 text-[#F3F6FA]'
                    : 'border-white/[0.08] bg-[#131922] text-[#9AA5B4] hover:text-white'
                }`}
              >
                {r === 0 ? '0% nominal' : `${(r * 100).toFixed(0)}% PV`}
              </button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 sm:flex sm:flex-wrap gap-2">
          {presets.map((p) => {
            const active = modeledCanopy === p.canopy && modeledAlbedo === p.albedo;
            return (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setCanopy(p.canopy);
                  setAlbedo(p.albedo);
                }}
                className={`px-3.5 py-2 min-h-[44px] rounded-lg text-left font-sans border transition-colors focus-visible:ring-2 focus-visible:ring-[#4B9CD3] focus-visible:ring-offset-2 focus-visible:ring-offset-[#0D1117] ${
                  active
                    ? 'border-[#34B37E]/50 bg-[#34B37E]/12 text-[#F3F6FA]'
                    : 'border-white/[0.08] bg-[#131922] text-[#CBD5E1] hover:border-white/[0.20] hover:text-white'
                }`}
                style={{ touchAction: 'manipulation' }}
              >
                <span className="block text-[12.5px] font-semibold leading-tight">{p.label}</span>
                <span className="block text-[11px] text-[#8B95A5] mt-0.5">{p.desc}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
        {[
          { label: 'Investment (est.)', val: fmtUSD(totalInvest), sub: '30-year deployment', color: 'text-[#E89B3C]' },
          { label: '30-Year ROI', val: totalInvest > 0 ? `${Math.round(roi)}%` : '—', sub: 'vs unmitigated losses', color: roiColor },
          { label: 'Cost per Life Saved', val: costPerLife > 0 ? fmtUSD(costPerLife) : '—', sub: 'USD estimate', color: 'text-[#4B9CD3]' },
          { label: 'Payback Period', val: isFinite(payback) ? `${payback.toFixed(1)}y` : '—', sub: 'Years to break even', color: 'text-[#F3F6FA]' },
        ].map((m) => (
          <div key={m.label} className="bg-[#131922] border border-white/[0.08] rounded-xl p-4">
            <p className="text-[12px] font-sans font-medium text-[#9AA5B4] mb-1.5 leading-snug">
              {m.label}
            </p>
            <p className={`text-[22px] sm:text-[24px] font-sans font-semibold tabular-nums leading-tight ${m.color}`}>
              {m.val}
            </p>
            <p className="text-[11.5px] font-sans text-[#8B95A5] mt-1">{m.sub}</p>
          </div>
        ))}
      </div>

      {totalInvest > 0 && (roi < 0 || payback > 30) && (
        <div className="bg-amber-950/20 border border-amber-500/25 rounded-xl px-4 py-3 mb-5">
          <p className="text-[12.5px] font-sans text-amber-200/90 leading-relaxed">
            At this configuration, modeled payback{isFinite(payback) ? ` (${fmt(payback, 1)} years)` : ''} exceeds the 30-year analysis horizon, resulting in a negative net benefit. Increase canopy or albedo levels, or select a preset above.
          </p>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-5">
        <div className="bg-[#131922] border border-white/[0.08] rounded-xl p-4 sm:p-5">
          <p className="text-[13px] font-sans font-semibold text-[#F3F6FA] mb-3.5">
            Investment Breakdown <span className="text-[12px] font-normal text-[#8B95A5]">(order-of-magnitude)</span>
          </p>
          <div className="space-y-4">
            {[
              {
                label: `Canopy Expansion (+${modeledCanopy}%)`,
                cost: capex.canopyCapexUsd,
                dotColor: '#34B37E',
                barColor: '#34B37E',
                note: `~$2.50/person × 0.50 scaling (assumed) ${pppTag} per 1% · World Bank ICP`,
              },
              {
                label: `Albedo Roofs (+${modeledAlbedo}% roof area)`,
                cost: capex.albedoCapexUsd,
                dotColor: '#4B9CD3',
                barColor: '#4B9CD3',
                note: `~0.08% GDP × 0.30 scaling (assumed) ${pppTag} per 1% · World Bank ICP`,
              },
            ].map((item) => (
              <div key={item.label}>
                <div className="flex justify-between items-center text-[12.5px] font-sans mb-1.5">
                  <span className="inline-flex items-center gap-2 text-[#CBD5E1]">
                    <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: item.dotColor }} />
                    {item.label}
                  </span>
                  <span className="font-sans tabular-nums font-medium text-[#F3F6FA]">
                    {fmtUSD(item.cost)}
                  </span>
                </div>
                <div className="h-2 bg-[#07090D] rounded-full overflow-hidden border border-white/[0.06]">
                  <div
                    className="h-full rounded-full transition-all duration-500"
                    style={{
                      width: totalInvest > 0 ? `${(item.cost / totalInvest) * 100}%` : '0%',
                      backgroundColor: item.barColor,
                    }}
                  />
                </div>
                <p className="text-[11.5px] font-sans text-[#8B95A5] mt-1">{item.note}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-[#131922] border border-white/[0.08] rounded-xl p-4 sm:p-5">
          <p className="text-[13px] font-sans font-semibold text-[#F3F6FA] mb-3.5">
            30-Year Benefit{' '}
            <span className="text-[11.5px] font-normal text-[#8B95A5]">
              ({discountRate === 0
                ? '0% discount rate · undiscounted nominal · annual × 30'
                : `${(discountRate * 100).toFixed(0)}% social discount rate · annual × ${pvFactor.toFixed(2)}`})
            </span>
          </p>
          <div className="space-y-3">
            {[
              { label: 'Economic loss prevented', val: fmtUSD(pvBenefit) },
              { label: 'Lives saved (cumulative)', val: (savedDeaths * 30).toLocaleString() },
              {
                label: 'Net benefit (prevented − cost)',
                val: fmtUSD(pvBenefit - totalInvest),
                highlight: pvBenefit - totalInvest > 0,
              },
            ].map((item) => (
              <div
                key={item.label}
                className="flex justify-between items-center gap-3 border-b border-white/[0.06] pb-2.5 last:border-0 last:pb-0"
              >
                <span className="text-[12.5px] font-sans text-[#9AA5B4]">{item.label}</span>
                <span
                  className={`text-[14px] font-sans font-semibold tabular-nums shrink-0 ${
                    'highlight' in item
                      ? item.highlight
                        ? 'text-[#4B9CD3]'
                        : 'text-[#E05252]'
                      : 'text-[#34B37E]'
                  }`}
                >
                  {item.val}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="bg-[#131922] border border-white/[0.08] rounded-xl p-4">
        <div className="flex items-center justify-between mb-2">
          <span className="text-[12px] font-sans font-medium text-[#9AA5B4]">
            ROI Gauge (30-year horizon)
          </span>
          <span className={`text-[13px] font-sans tabular-nums font-semibold ${roiColor}`}>
            {totalInvest > 0 ? `${Math.round(roi)}% return` : 'Set sliders above to calculate'}
          </span>
        </div>
        <div className="h-2.5 bg-[#07090D] border border-white/[0.06] rounded-full overflow-hidden">
          <div
            className="h-full rounded-full transition-all duration-700"
            style={{
              width: `${Math.min(100, Math.max(0, roi / 5))}%`,
              background: 'linear-gradient(90deg, #E89B3C 0%, #34B37E 65%, #4B9CD3 100%)',
            }}
          />
        </div>
        <div className="relative h-4 text-[11px] font-sans tabular-nums text-[#8B95A5] mt-1.5">
          <span className="absolute left-0">0%</span>
          <span className="absolute left-[20%] -translate-x-1/2">100%</span>
          <span className="absolute left-[40%] -translate-x-1/2">200%</span>
          <span className="absolute left-[60%] -translate-x-1/2">300%</span>
          <span className="absolute right-0">500%+</span>
        </div>
      </div>

      <SourceLine source="C40 Cities (2021) · Levinson LBNL (2018) · Burke et al. (2018)" />
      <EstimateDisclaimer text="Investment costs are order-of-magnitude estimates from published literature. Economic benefits use the active CMIP6 ensemble projections (12-model NEX-GDDP-CMIP6 v2.0 cube; 7-model HighResMIP fallback). For research scenario planning only — not investment advice." />
    </div>
  );
};

// ═══════════════════════════════════════════════════════════════
// HEAT MORTALITY AGE DECOMPOSITION
// ═══════════════════════════════════════════════════════════════
export const MortalityDecomposition = ({
  selectedProj,
  population,
  gdpUsd = null,
  onCalcClick,
  mitigatedDeaths,
  mitigatedWbt,
}: {
  selectedProj: Projection;
  population: number | null;
  gdpUsd?: number | null;
  onCalcClick: () => void;
  mitigatedDeaths?: number;
  mitigatedWbt?: number;
}) => {
  const isMitigatedView = mitigatedDeaths != null;
  const sourceDeaths = mitigatedDeaths != null ? mitigatedDeaths : selectedProj.attributable_deaths;
  const rawTotalDeaths = Number.isFinite(sourceDeaths)
    ? Math.round(sourceDeaths)
    : 0;
  const totalDeaths = rawTotalDeaths > 0 ? rawTotalDeaths : 0;
  const wbt = mitigatedWbt != null ? mitigatedWbt : (selectedProj.wbt_max_c ?? 28);
  const rawGdpPc =
    gdpUsd !== null &&
    gdpUsd !== undefined &&
    population !== null &&
    population !== undefined &&
    Number.isFinite(gdpUsd) &&
    Number.isFinite(population) &&
    population > 0 &&
    gdpUsd > 0
      ? gdpUsd / population
      : 6000.0;
  const gdpPerCapita = Number.isFinite(rawGdpPc) && rawGdpPc > 0 ? rawGdpPc : 6000.0;

  // Piecewise linear interpolation on x = log10(clamp(gdp_pc, 1000, 35000))
  // across 3 WHO / UN WPP anchor points ($1k, $6k, $35k).
  const clampedGdp = Math.min(35000, Math.max(1000, gdpPerCapita));
  const x = Math.log10(clampedGdp);
  const X_LOW = Math.log10(1000);   // 3.000
  const X_MID = Math.log10(6000);   // ~3.778
  const X_HIGH = Math.log10(35000); // ~4.544

  const interp3 = (low: number, mid: number, high: number): number => {
    if (x <= X_MID) {
      const t = (x - X_LOW) / (X_MID - X_LOW);
      return low + t * (mid - low);
    }
    const t = (x - X_MID) / (X_HIGH - X_MID);
    return mid + t * (high - mid);
  };

  const tier = {
    pop: {
      elderly: interp3(0.04, 0.07, 0.13),
      working: interp3(0.56, 0.68, 0.66),
      children: interp3(0.40, 0.25, 0.21),
    },
    m0: {
      elderly: Number(interp3(55.0, 48.0, 42.0).toFixed(2)),
      working: Number(interp3(5.5, 3.5, 2.4).toFixed(2)),
      children: Number(interp3(4.0, 1.8, 0.3).toFixed(2)),
    },
  };

  const cohorts = [
    {
      label: 'Elderly (65+)',
      share: tier.pop.elderly,
      baselineM0: tier.m0.elderly,
      vuln: 1.8,
      hexColor: '#E05252',
      textColor: 'text-[#E05252]',
      badgeStyle: 'border-[#E05252]/30 bg-[#E05252]/10 text-[#E05252]',
      risk: 'Very High',
      factors: [
        'Reduced thermoregulation capacity',
        'Cardiovascular comorbidities',
        'Limited indoor cooling access',
        'Social isolation risk',
      ],
      interventions: [
        'Cooling centers with accessible transit',
        'Door-to-door welfare checks during heatwaves',
        'Cooling utility subsidies for low-income seniors',
        'Clinical heat-health alert triggers',
      ],
    },
    {
      label: 'Working Age (15–64)',
      share: tier.pop.working,
      baselineM0: tier.m0.working,
      vuln: 1.0,
      hexColor: '#E89B3C',
      textColor: 'text-[#E89B3C]',
      badgeStyle: 'border-[#E89B3C]/30 bg-[#E89B3C]/10 text-[#E89B3C]',
      risk: 'High (Outdoor Exposure)',
      factors: [
        'Outdoor labor during peak heat',
        'Economic pressure to maintain shifts',
        'Dehydration from heavy exertion',
        'Heat exposure during daily transit',
      ],
      interventions: [
        'Mandatory work-rest schedules above 35°C dry-bulb (or 28°C WBT)',
        'Employer wet-bulb stress monitoring',
        'Shaded rest stations at outdoor sites',
        'Shifted work hours away from solar noon',
      ],
    },
    {
      label: 'Children (0–14)',
      share: tier.pop.children,
      baselineM0: tier.m0.children,
      vuln: 1.2,
      hexColor: '#4B9CD3',
      textColor: 'text-[#4B9CD3]',
      badgeStyle: 'border-[#4B9CD3]/30 bg-[#4B9CD3]/10 text-[#4B9CD3]',
      risk: 'Elevated',
      factors: [
        'Higher body surface area to mass ratio',
        'Developing thermoregulatory response',
        'School and outdoor recreation exposure',
        'Reliance on caregiver hydration cues',
      ],
      interventions: [
        'School heat protocols at WBT > 28°C',
        'Shaded playground & schoolyard zones',
        'Pediatric heat-health caregiver guidance',
        'Prepared pediatric clinic capacity',
      ],
    },
  ];

  const rawWeights = cohorts.map((c) => c.share * c.baselineM0 * c.vuln);
  const rawTotalWeight = rawWeights.reduce((s, w) => s + w, 0);
  const DEFAULT_MID_WEIGHTS = [0.07 * 48.0 * 1.8, 0.68 * 3.5 * 1.0, 0.25 * 1.8 * 1.2];
  const weights =
    Number.isFinite(rawTotalWeight) && rawTotalWeight > 0
      ? rawWeights
      : DEFAULT_MID_WEIGHTS;
  const totalWeight = weights.reduce((s, w) => s + w, 0);

  let maxIdx = 0;
  for (let i = 1; i < weights.length; i += 1) {
    if (weights[i] > weights[maxIdx]) maxIdx = i;
  }

  const rawDeaths =
    totalDeaths <= 0
      ? weights.map(() => 0)
      : weights.map((w) => Math.round((totalDeaths * w) / totalWeight));
  if (totalDeaths > 0 && rawDeaths.length > 0) {
    const residual = totalDeaths - rawDeaths.reduce((s, d) => s + d, 0);
    if (residual !== 0) rawDeaths[maxIdx] += residual;
  }

  const rawPcts = weights.map((w) => Math.round(((w / totalWeight) * 100) * 10) / 10);
  const pctResidual = Math.round((100.0 - rawPcts.reduce((s, p) => s + p, 0)) * 10) / 10;
  if (pctResidual !== 0 && rawPcts.length > 0) {
    rawPcts[maxIdx] = Math.round((rawPcts[maxIdx] + pctResidual) * 10) / 10;
  }

  const withDeaths = cohorts.map((c, i) => ({
    ...c,
    deaths: rawDeaths[i],
    popCount: Math.round((population ?? 5e6) * c.share),
    deathPct: rawPcts[i],
  }));
  const [tab, setTab] = useState<'deaths' | 'factors' | 'interventions'>('deaths');

  return (
    <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 sm:p-6">
      <div className="flex flex-col md:flex-row md:items-start md:justify-between gap-4 mb-6">
        <div>
          <h3 className="text-[15px] sm:text-[16px] font-sans text-[#F3F6FA] font-semibold">
            Heat Mortality Age Decomposition
          </h3>
          <p className="text-[12.5px] font-sans text-[#9AA5B4] mt-1">
            UN WPP demographic split · WHO baseline mortality (M₀) × heat vulnerability (RR)
          </p>
        </div>
        <div className="inline-flex bg-[#131922] rounded-lg p-1 border border-white/[0.08] shrink-0 self-start">
          {([
            { id: 'deaths', label: 'Burden' },
            { id: 'factors', label: 'Risk Factors' },
            { id: 'interventions', label: 'Interventions' },
          ] as const).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`px-3 py-1.5 min-h-[34px] rounded-md text-[12px] font-sans font-medium transition-colors ${
                tab === t.id
                  ? 'bg-[#F3F6FA] text-[#07090D]'
                  : 'text-[#9AA5B4] hover:text-[#F3F6FA]'
              }`}
              style={{ touchAction: 'manipulation' }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-5 mb-6 p-4 bg-[#131922] border border-white/[0.08] rounded-xl">
        <div>
          <p className="text-[11.5px] font-sans text-[#9AA5B4]">
            {isMitigatedView ? 'Total Deaths (Mitigated)' : `Total Deaths (Unmitigated ${selectedProj.year})`}
          </p>
          <p className="text-[28px] sm:text-[32px] font-sans font-semibold tabular-nums text-[#E05252] leading-tight">
            {totalDeaths.toLocaleString()}
          </p>
        </div>
        <div className="h-10 w-px bg-white/[0.08] hidden sm:block" />
        <div>
          <p className="text-[11.5px] font-sans text-[#9AA5B4]">Wet-Bulb Peak</p>
          <p className="text-[20px] sm:text-[22px] font-sans font-semibold tabular-nums text-[#E89B3C] leading-tight">
            {fmt(wbt)}°C
          </p>
        </div>
        <div className="flex-grow min-w-[200px]">
          <p className="text-[11.5px] font-sans text-[#9AA5B4] mb-1.5">
            Cohort Burden Distribution (est.)
          </p>
          <div className="h-3 flex rounded-full overflow-hidden bg-[#07090D]">
            {withDeaths.map((c) => (
              <div
                key={c.label}
                className="transition-all duration-700"
                style={{ width: `${c.deathPct}%`, backgroundColor: c.hexColor }}
                title={`${c.label}: ${c.deaths.toLocaleString()}`}
              />
            ))}
          </div>
          <div className="flex gap-4 mt-2 flex-wrap">
            {withDeaths.map((c) => (
              <div key={c.label} className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: c.hexColor }} />
                <span className="text-[11.5px] font-sans tabular-nums text-[#CBD5E1]">
                  {c.label}: {fmt(c.deathPct, 0)}%
                </span>
              </div>
            ))}
          </div>
        </div>
        <div className="w-full sm:w-auto sm:ml-auto">
          <CalcBtn onClick={onCalcClick} />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {withDeaths.map((c) => (
          <div
            key={c.label}
            className="bg-[#131922] border border-white/[0.08] rounded-xl p-4 sm:p-5 flex flex-col"
          >
            <div className="flex items-start justify-between gap-2 mb-4">
              <div>
                <p className="text-[14px] font-sans font-semibold text-[#F3F6FA]">{c.label}</p>
                <p className="text-[12px] font-sans tabular-nums text-[#8B95A5] mt-0.5">
                  {(c.popCount / 1e6).toFixed(1)}M residents (est.)
                </p>
              </div>
              <span className={`text-[11px] font-sans font-medium border px-2 py-0.5 rounded-full shrink-0 ${c.badgeStyle}`}>
                {c.risk}
              </span>
            </div>

            {tab === 'deaths' && (
              <>
                <p className="text-[11.5px] font-sans text-[#9AA5B4] mb-1">Estimated Deaths</p>
                <p className={`text-[26px] font-sans font-semibold tabular-nums leading-tight ${c.textColor} mb-1`}>
                  {c.deaths.toLocaleString()}
                </p>
                <p className="text-[12px] font-sans tabular-nums text-[#8B95A5] mb-4">
                  {fmt(c.deathPct, 1)}% of total · M₀ {c.baselineM0}/1k · {c.vuln}× RR
                </p>
                <div className="space-y-3 mt-auto">
                  <div>
                    <div className="flex justify-between text-[11.5px] font-sans tabular-nums text-[#9AA5B4] mb-1">
                      <span>Relative Heat Risk (RR)</span>
                      <span className="text-[#CBD5E1]">{c.vuln}×</span>
                    </div>
                    <div className="h-2 bg-[#07090D] rounded-full overflow-hidden border border-white/[0.06]">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${Math.min(100, (c.vuln / 2.0) * 100)}%`,
                          backgroundColor: c.hexColor,
                        }}
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between text-[11.5px] font-sans tabular-nums text-[#9AA5B4] mb-1">
                      <span>Share of burden</span>
                      <span className="text-[#CBD5E1]">{fmt(c.deathPct, 1)}%</span>
                    </div>
                    <div className="h-2 bg-[#07090D] rounded-full overflow-hidden border border-white/[0.06]">
                      <div
                        className="h-full rounded-full opacity-75"
                        style={{
                          width: `${c.deathPct}%`,
                          backgroundColor: c.hexColor,
                        }}
                      />
                    </div>
                  </div>
                </div>
              </>
            )}

            {tab === 'factors' && (
              <ul className="space-y-2.5">
                {c.factors.map((f, i) => (
                  <li key={i} className="flex items-start gap-2.5">
                    <span className="w-1.5 h-1.5 rounded-full mt-2 shrink-0" style={{ backgroundColor: c.hexColor }} />
                    <span className="text-[13px] font-sans text-[#CBD5E1] leading-relaxed">{f}</span>
                  </li>
                ))}
              </ul>
            )}

            {tab === 'interventions' && (
              <div className="space-y-2">
                {c.interventions.map((iv, i) => (
                  <div
                    key={i}
                    className="flex items-start gap-2.5 bg-[#0D1117] rounded-lg px-3 py-2 border border-white/[0.06]"
                  >
                    <span className="text-[12px] text-[#34B37E] mt-0.5 shrink-0">→</span>
                    <span className="text-[12.5px] font-sans text-[#CBD5E1] leading-relaxed">{iv}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      <SourceLine source="GBD 2019 age-specific mortality · UN World Urbanization Prospects (2022) · Gasparrini et al. (2017)" />
      <p className="mt-3 text-[12.5px] font-sans text-[#8B95A5] leading-relaxed bg-[#131922] border border-white/[0.06] rounded-xl px-4 py-3">
        <span className="text-[#CBD5E1] font-semibold">Methodology:</span> Total deaths ({totalDeaths.toLocaleString()}) match the Gasparrini (2017) empirical model. Cohort distribution weights UN WPP demographic shares by WHO age-specific all-cause baseline mortality rates (M₀,a per 1,000/yr) and physiological heat vulnerability multipliers (RR), normalized to the city total.
      </p>
      <EstimateDisclaimer text="Actual age-specific mortality varies by demographics, indoor cooling, and healthcare access." />
    </div>
  );
};
