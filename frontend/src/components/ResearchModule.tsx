'use client';

import React, { useState, useEffect, useRef } from "react";
import {
  formatEconomicRange,
  useClimateData,
} from "@/context/ClimateDataContext";
import { formatCoord, formatWetBulb } from "@/lib/format";
import { computeMitigatedImpacts, resolveCityMitigationCaps } from "@/lib/adaptationPhysics";
import { getInfrastructureStatus } from "@/lib/statusThresholds";
import { ExcelExportIconButton, type ExcelExportData } from "@/components/ExcelExport";
import { buildCityBriefing } from "@/lib/cityBriefing";

import {
  fmt, fmtUSD, getWBTStatus,
  CalcModal, AdaptationROI, MortalityDecomposition, SourceLine, CalcBtn
} from "./ResearchComponents";
import CityUrbanProfile from "@/components/CityUrbanProfile";
import { mergeDashboardUrlInPlace, parseDashboardUrlState } from "@/lib/urlState";

// ─────────────────────────────────────────────────────────────────
// MOBILE COLLAPSIBLE SECTION
// ─────────────────────────────────────────────────────────────────
function MobileSection({ title, defaultOpen = true, children }: {
  title: string; defaultOpen?: boolean; children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen(o => !o)}
        className="md:hidden w-full flex items-center justify-between px-4 py-3 min-h-[44px] mb-2 rounded-xl border border-white/[0.08] bg-[#0D1117]"
        style={{ touchAction: 'manipulation' }}
      >
        <span className="text-[13px] font-sans font-semibold text-[#F3F6FA]">{title}</span>
        <span className="font-sans text-[#9AA5B4] text-base leading-none">{open ? '−' : '+'}</span>
      </button>
      <div className={open ? 'block' : 'hidden md:block'}>{children}</div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────
// MAIN COMPONENT
// ─────────────────────────────────────────────────────────────────
export default function ResearchModule({ baseTarget }: { baseTarget: string }) {
  const { primaryData, primaryLoading, primaryError, fetchPrimaryCity, canopy, setCanopy, coolRoof: albedo, setCoolRoof: setAlbedo, primaryAiAnalysis } = useClimateData();

  // SSP / mitigation state — hydrate from URL/localStorage after mount to prevent hydration drift
  const [ssp, setSsp] = useState(() => primaryData?.ssp || "SSP2-4.5");
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const urlSyncTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const parsed = parseDashboardUrlState(window.location.search);
    let stored: { ssp?: string; year?: string } = {};
    try { stored = JSON.parse(localStorage.getItem('op_sync_state') || '{}'); } catch { /* ignore */ }
    if (parsed.ssp) setSsp(parsed.ssp);
    else if (stored.ssp === 'SSP2-4.5' || stored.ssp === 'SSP5-8.5') setSsp(stored.ssp);
    if (parsed.year) setSelectedYear(Number(parsed.year));
    else if (stored.year && ['2030', '2040', '2050'].includes(stored.year)) setSelectedYear(Number(stored.year));
  }, []);

  const [calcModal, setCalcModal] = useState<{ open: boolean; key: "mortality" | "economics" }>({
    open: false, key: "mortality",
  });

  // Keep a ref to primaryData to avoid stale closures in effects
  const primaryDataRef = useRef(primaryData);
  useEffect(() => { primaryDataRef.current = primaryData; });

  // Sync to localStorage & debounced URL whenever controls change
  useEffect(() => {
    try {
      localStorage.setItem('op_sync_state', JSON.stringify({
        ssp,
        year: selectedYear?.toString() || '2050',
      }));
    } catch { /* ignore */ }
    if (urlSyncTimerRef.current) clearTimeout(urlSyncTimerRef.current);
    urlSyncTimerRef.current = setTimeout(() => {
      mergeDashboardUrlInPlace({
        ssp,
        year: selectedYear ?? undefined,
        canopy,
        albedo,
      });
    }, 200);
    return () => {
      if (urlSyncTimerRef.current) clearTimeout(urlSyncTimerRef.current);
    };
  }, [ssp, selectedYear, canopy, albedo]);

  // Set initial year from projections once data arrives
  useEffect(() => {
    if (primaryData?.projections?.length && !selectedYear) {
      const parsed = typeof window !== 'undefined' ? parseDashboardUrlState(window.location.search) : {};
      let fromStorage: number | null = null;
      if (typeof window !== 'undefined') {
        try {
          const s = JSON.parse(localStorage.getItem('op_sync_state') || '{}');
          if (s.year) fromStorage = Number(s.year);
        } catch { /* ignore */ }
      }
      const target = parsed.year ? Number(parsed.year) : fromStorage;
      const matchYear = target
        ? primaryData.projections.find(p => p.year === target)?.year
        : null;
      setSelectedYear(matchYear ?? primaryData.projections[0].year);
    }
  }, [primaryData, selectedYear]);

  // Only re-fetch baseline when SSP changes; adaptation sliders apply client-side without double-counting
  const lastFetchSspRef = useRef('');
  useEffect(() => {
    const pd = primaryDataRef.current;
    if (!pd) return;
    if (lastFetchSspRef.current === ssp) return;
    lastFetchSspRef.current = ssp;
    fetchPrimaryCity({
      city_name:         pd.city_name,
      lat:               pd.lat,
      lng:               pd.lng,
      ssp,
      canopy_offset_pct: 0,
      albedo_offset_pct: 0,
      elevation:         pd.elevation,
    });
  }, [ssp]); // intentionally omit primaryData/fetchPrimaryCity

  // ─── Derived values ────────────────────────────────────────────
  const result      = primaryData;   // alias for readability
  const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(result?.urban_profile);
  const effectiveCanopy = Math.min(canopy, maxCanopyCap);
  const effectiveAlbedo = Math.min(albedo, maxRoofCap);
  const selectedProj = result?.projections?.find(p => p.year === selectedYear) ?? null;

  const ci = result?.climateIntelligence as { koppen_class?: string; adaptation_params?: { canopy_max_c?: number; albedo_max_c?: number } } | null | undefined;
  const cityKoppen = typeof ci?.koppen_class === "string" ? ci.koppen_class : undefined;
  const canopyMax = ci?.adaptation_params?.canopy_max_c ?? 1.2;
  const albedoMax = ci?.adaptation_params?.albedo_max_c ?? 0.8;

  const getMitigatedData = () => {
    if (!result || !selectedProj) return null;
    const ap = (result.climateIntelligence as { adaptation_params?: { wbt_efficiency?: number } } | null | undefined)?.adaptation_params;
    const imp = computeMitigatedImpacts({
      canopy: effectiveCanopy,
      albedo: effectiveAlbedo,
      canopyMax,
      albedoMax,
      lat: result.lat ?? 0,
      koppen: cityKoppen,
      rhP95: result.era5_humidity_p95,
      baseWbtEff: ap?.wbt_efficiency,
      baseTxx: selectedProj.peak_txx_c ?? selectedProj.peak_tx5d_c,
      baseTx5d: selectedProj.peak_tx5d_c,
      baseTmean: selectedProj.mean_temp_c,
      baseP95: result.threshold_c,
      baseHwDays: selectedProj.heatwave_days,
      heatwave_days_exact: selectedProj.heatwave_days_exact,
      baseWbt: selectedProj.wbt_max_c,
      baseDeaths: selectedProj.attributable_deaths,
      baseLossUsd: selectedProj.economic_decay_usd,
      baseUhi: selectedProj.uhi_intensity_c ?? 2.1,
      gdpUsd: result.gdp_usd,
      population: result.population,
      builtUpPct: result.urban_profile?.built_pct ?? null,
    });
    const baseCdd = selectedProj.grid_stress_factor ?? ((selectedProj.peak_tx5d_c - 18) * selectedProj.heatwave_days);
    const hwR = selectedProj.heatwave_days > 0 ? imp.mitHwDays / selectedProj.heatwave_days : 1;
    return {
      wbt:           imp.mitWbt,
      uhi:           imp.mitUhi,
      cdd:           Math.max(0, baseCdd * hwR),
      peakTemp:      imp.mitTx5d,
      loss:          imp.mitLossUsd,
      deaths:        imp.mitDeaths,
      savedDeaths:   imp.savedDeaths,
      savedLoss:     imp.savedLossUsd,
      combinedRatio: imp.econRatio,
      hwDays:        Math.round(imp.mitHwDays),
      cooling:       imp.cooling,
    };
  };

  const dynamicData    = getMitigatedData();
  const wbtStatus      = dynamicData ? getWBTStatus(dynamicData.wbt) : getWBTStatus(0);
  const hasMitigation  = effectiveCanopy > 0 || effectiveAlbedo > 0;
  const trajectoryPoints = (result?.projections ?? []).map(({ year, economic_decay_usd }) => ({
    year,
    economic_decay_usd,
  }));
  const trajectoryLosses = trajectoryPoints.map((point) => ({
    ...point,
    baseLoss: point.economic_decay_usd,
    mitLoss: point.economic_decay_usd * (
      hasMitigation ? (dynamicData?.combinedRatio ?? 1) : 1
    ),
  }));
  const trajectoryMaxLoss = Math.max(...trajectoryLosses.map((point) => point.baseLoss), 1);
  const mortalityAudit = selectedProj?.audit_trail?.mortality ?? null;
  const economicsAudit = selectedProj?.audit_trail?.economics ?? null;

  const excelData: ExcelExportData | null = (result && selectedProj)
    ? {
        city_name:           result.city_name,
        iso3:                result.urban_profile?.iso3 ?? null,
        ucdb_id:             result.urban_profile?.ucdb_id ?? null,
        export_slug:         result.urban_profile?.export_slug ?? null,
        lat:                 result.lat,
        lng:                 result.lng,
        ssp,
        target_year:         selectedYear ?? 2050,
        era5_baseline_c:     result.baseline?.baseline_mean_c ?? 0,
        era5_p95_c:          result.threshold_c,
        era5_humidity_p95:   result.era5_humidity_p95 ?? 70,
        peak_tx5d_c:         selectedProj.peak_tx5d_c,
        peak_txx_c:          selectedProj.peak_txx_c ?? selectedProj.peak_tx5d_c,
        heatwave_days:       selectedProj.heatwave_days,
        heatwave_days_exact: selectedProj.heatwave_days_exact,
        mean_temp_c:         selectedProj.mean_temp_c,
        population:          result.population ?? 0,
        gdp_usd:             result.gdp_usd ?? 0,
        death_rate:          result.death_rate ?? (selectedProj?.audit_trail?.mortality?.variables?.DR != null ? Number(selectedProj.audit_trail.mortality.variables.DR) : null),
        vulnerability:       Number(selectedProj?.audit_trail?.mortality?.variables?.V ?? 1.0),
        canopy_pct:          effectiveCanopy,
        albedo_pct:          effectiveAlbedo,
        attributable_deaths: selectedProj.attributable_deaths,
        economic_decay_usd:  selectedProj.economic_decay_usd,
        wbt_c:               selectedProj.wbt_max_c ?? 0,
        mitigated_deaths:    dynamicData?.deaths,
        mitigated_loss_usd:  dynamicData?.loss,
        mitigated_temp_c:    dynamicData?.peakTemp,
        mitigated_hw_days:   dynamicData?.hwDays,
        mitigated_wbt_c:     dynamicData?.wbt,
        cooling_c:           dynamicData?.cooling,
        loss_label:          selectedProj.loss_label,
        loss_scope:          selectedProj.loss_scope,
        economic_branch:     selectedProj.economic_branch,
        koppen_class:        cityKoppen,
        canopy_max_c:        canopyMax,
        albedo_max_c:        albedoMax,
        wbt_efficiency:      (result.climateIntelligence as { adaptation_params?: { wbt_efficiency?: number } } | null | undefined)?.adaptation_params?.wbt_efficiency,
        built_up_pct:        result.urban_profile?.built_pct ?? null,
        data_lineage:        result.metadata?.data_lineage,
        cmip6_source:        selectedProj.source,
      }
    : null;

  // ─── Render ────────────────────────────────────────────────────
  return (
    <div className="space-y-5 animate-in fade-in duration-700">

      {/* Calc Modals */}
      <CalcModal
        open={calcModal.open && calcModal.key === "mortality"}
        onClose={() => setCalcModal(m => ({ ...m, open: false }))}
        kind="mortality"
        auditSection={mortalityAudit}
        title="Mortality"
        cityName={result?.city_name || baseTarget}
        year={selectedYear}
        ssp={ssp}
        computedValue={selectedProj?.attributable_deaths ?? null}
        disclaimer="Gasparrini et al. (2017) — directional epidemiological projection for research planning."
      />
      <CalcModal
        open={calcModal.open && calcModal.key === "economics"}
        onClose={() => setCalcModal(m => ({ ...m, open: false }))}
        kind="economics"
        auditSection={economicsAudit}
        title="Economics"
        cityName={result?.city_name || baseTarget}
        year={selectedYear}
        ssp={ssp}
        computedValue={selectedProj?.economic_decay_usd ?? null}
        scopeOverride={selectedProj?.loss_scope ?? null}
        disclaimer="Burke et al. (2018) + Dunne (2013) / Kjellstrom (2018) / Parsons (2021) — directional macroeconomic and WBGT labor-loss projection."
      />

      {/* ── HEADER ── */}
      <div className="flex flex-col sm:flex-row sm:justify-between sm:items-end border-b border-white/[0.08] pb-4 gap-3">
        <div className="min-w-0">
          <h1 className="font-serif text-[clamp(1.75rem,3vw,2.45rem)] leading-[1.12] font-normal text-[#F3F6FA] tracking-[-0.02em] truncate max-w-2xl">
            {baseTarget.split(",")[0]}
          </h1>
          {result && (
            <p className="text-[13px] font-sans tabular-nums text-[#9AA5B4] mt-1.5">
              {formatCoord(result.lat, result.lng)}
              {result.elevation ? ` · ${result.elevation}m elevation` : ''}
            </p>
          )}
        </div>
        <div className="text-left sm:text-right shrink-0">
          <p className="text-[11.5px] font-sans text-[#8B95A5]">Physics Engine</p>
          <p className="text-[13px] font-sans font-medium tabular-nums text-[#CBD5E1]">ERA5 · 7-model CMIP6 ensemble</p>
        </div>
      </div>

      {/* ── CONTROLS ── */}
      <div className="border border-white/[0.08] bg-[#0D1117] rounded-xl p-4 sm:p-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 mb-3">
          <div>
            <label htmlFor="research-ssp-select" className="block text-[12.5px] font-sans font-medium text-[#CBD5E1] mb-2">SSP Scenario</label>
            <select
              id="research-ssp-select"
              value={ssp}
              onChange={e => setSsp(e.target.value)}
              disabled={primaryLoading}
              aria-label="Emission scenario"
              className="w-full bg-[#131922] border border-white/[0.12] rounded-lg px-3 py-2.5 min-h-[42px] text-[13px] font-sans text-[#F3F6FA] outline-none disabled:opacity-50"
            >
              <option value="SSP2-4.5">SSP2-4.5 (Moderate)</option>
              <option value="SSP5-8.5">SSP5-8.5 (High Risk)</option>
            </select>
            <p className="text-[11px] font-sans text-[#8490A1] leading-snug mt-1.5">
              SSP2-4.5 delta pattern-scaled from HighResMIP (~SSP5-8.5)
            </p>
          </div>
          <div className="space-y-2">
            <div className="flex justify-between">
              <label htmlFor="research-canopy-slider" className="text-[12.5px] font-sans font-medium text-[#CBD5E1]">Urban Canopy</label>
              <span className="text-[12.5px] font-sans font-semibold tabular-nums text-[#34B37E]">+{effectiveCanopy}%</span>
            </div>
            <input
              id="research-canopy-slider"
              type="range" min={0} max={maxCanopyCap} value={effectiveCanopy}
              aria-label="Urban canopy expansion percentage"
              onChange={e => setCanopy(Number(e.target.value))}
              className="op-slider"
              style={{ touchAction: "manipulation" }}
            />
          </div>
          <div className="space-y-2">
            <div className="flex justify-between">
              <label htmlFor="research-albedo-slider" className="text-[12.5px] font-sans font-medium text-[#CBD5E1]">Albedo Roofs (% roof area)</label>
              <span className="text-[12.5px] font-sans font-semibold tabular-nums text-[#4B9CD3]">+{effectiveAlbedo}% roof area</span>
            </div>
            <input
              id="research-albedo-slider"
              type="range" min={0} max={maxRoofCap} value={effectiveAlbedo}
              aria-label="Albedo cool roofs area percentage"
              onChange={e => setAlbedo(Number(e.target.value))}
              className="op-slider"
              style={{ touchAction: "manipulation" }}
            />
          </div>
          <div className="flex flex-col justify-end">
            {primaryLoading ? (
              <div className="w-full min-h-[42px] rounded-lg bg-[#131922] border border-white/[0.12] text-[#CBD5E1] py-2 text-[12.5px] font-sans font-medium flex items-center justify-center gap-2">
                <div className="w-3.5 h-3.5 border-2 border-white/25 border-t-[#F3F6FA] rounded-full animate-spin" />
                Fetching…
              </div>
            ) : primaryError ? (
              <div className="w-full min-h-[42px] rounded-lg bg-[#E05252]/10 border border-[#E05252]/30 text-[#E05252] py-2 text-[12.5px] font-sans font-medium flex items-center justify-center">
                Engine error
              </div>
            ) : (
              <div className="w-full min-h-[42px] rounded-lg bg-[#131922] border border-white/[0.10] text-[#34B37E] py-2 text-[12.5px] font-sans font-medium flex items-center justify-center">
                Engine synced
              </div>
            )}
          </div>
        </div>
        <div className="font-sans tabular-nums text-[12px] text-[#8B95A5] border border-white/[0.06] bg-[#07090D] rounded-lg px-3.5 py-2 mt-3">
          7-model CMIP6 HighResMIP ensemble · P50 median &amp; P10–P90 spread vs ERA5 2011–2020
        </div>
      </div>

      {/* ── YEAR SELECTOR ── */}
      {result && result.projections.length > 0 && (
        <div className="sticky top-[100px] z-20 -mx-4 sm:-mx-5 px-4 sm:px-5 py-2.5 bg-[#07090D]/95 border-b border-white/[0.06]">
          <div className="flex gap-2 flex-wrap">
            {result.projections.map(p => (
              <button
                key={p.year}
                type="button"
                onClick={() => setSelectedYear(p.year)}
                className={`px-4 py-2 min-h-[40px] sm:min-h-[36px] rounded-lg text-[13px] font-sans tabular-nums border transition-colors ${
                  selectedYear === p.year
                    ? "border-[#F8FAFC] bg-[#F8FAFC] text-[#07090D] font-semibold"
                    : "border-white/[0.10] bg-[#0D1117] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.20]"
                }`}
                style={{ touchAction: 'manipulation' }}
              >
                {p.year}
                <span className={`ml-2 text-[11px] font-medium ${selectedYear === p.year ? "text-[#07090D]/70" : "text-[#8B95A5]"}`}>
                  {p.source.includes("cmip6") ? "CMIP6" : "AR6"}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Loading state */}
      {primaryLoading && !result && (
        <div className="w-full h-64 flex flex-col items-center justify-center border border-white/[0.08] rounded-xl bg-[#0D1117]">
          <div className="w-8 h-8 border-2 border-white/[0.12] border-t-[#F3F6FA] rounded-full animate-spin mb-4" />
          <span className="font-sans text-[13px] font-medium text-[#9AA5B4]">
            Running Climate Risk Engine…
          </span>
        </div>
      )}

      {/* Error state */}
      {primaryError && (
        <div className="border border-amber-500/25 rounded-xl p-5 bg-amber-950/15">
          <p className="font-sans text-[13px] font-semibold text-[#E89B3C] mb-1.5">
            Upstream Data Gateway Delay
          </p>
          <p className="font-sans text-[13px] leading-relaxed text-[#9AA5B4]">
            The climate data gateway is experiencing high load. Retry the projection shortly.
          </p>
        </div>
      )}

      {!primaryLoading && result && dynamicData && selectedProj && (
        <>
          {/* ── BASELINE vs MITIGATION ── */}
          {hasMitigation && (
            <div className="border border-white/[0.10] rounded-xl p-5 bg-[#0D1117]">
              <p className="font-sans text-[13px] font-semibold text-[#F3F6FA] mb-4">
                Unmitigated vs Mitigated · <span className="tabular-nums text-[#9AA5B4] font-normal">{selectedYear} · +{effectiveCanopy}% canopy · +{effectiveAlbedo}% albedo</span>
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                {[
                  { label: "Attributable Deaths", baseline: selectedProj.attributable_deaths.toLocaleString(), mitigated: dynamicData.deaths.toLocaleString(), saved: `${dynamicData.savedDeaths.toLocaleString()} lives`, baseColor: "text-[#E05252]" },
                  { label: "Economic Loss", baseline: fmtUSD(selectedProj.economic_decay_usd), mitigated: fmtUSD(dynamicData.loss), saved: `${fmtUSD(dynamicData.savedLoss)}`, baseColor: "text-[#E89B3C]" },
                  {
                    label: "5-day peak (Tx5d)",
                    baseline: `${fmt(selectedProj.peak_tx5d_c)}°C`,
                    mitigated: `${fmt(dynamicData.peakTemp)}°C`,
                    saved: `${Math.abs(selectedProj.peak_tx5d_c - dynamicData.peakTemp) < 0.05 ? '0.0' : fmt(selectedProj.peak_tx5d_c - dynamicData.peakTemp)}°C`,
                    baseColor: "text-[#E89B3C]",
                  },
                  { label: "Heatwave Days", baseline: `${selectedProj.heatwave_days}d`, mitigated: `${dynamicData.hwDays}d`, saved: `${Math.max(0, Math.round(selectedProj.heatwave_days - dynamicData.hwDays))}d`, baseColor: "text-[#CBD5E1]" },
                ].map(item => (
                  <div key={item.label} className="bg-[#131922] border border-white/[0.08] rounded-xl p-4 space-y-2.5">
                    <p className="text-[12px] font-sans font-medium text-[#9AA5B4]">{item.label}</p>
                    <div className="flex items-baseline justify-between">
                      <span className="text-[11.5px] font-sans text-[#8B95A5]">Unmitigated</span>
                      <span className={`text-[14px] font-sans font-semibold tabular-nums ${item.baseColor}`}>{item.baseline}</span>
                    </div>
                    <div className="flex items-baseline justify-between">
                      <span className="text-[11.5px] font-sans text-[#8B95A5]">Mitigated</span>
                      <span className="text-[14px] font-sans font-semibold tabular-nums text-[#F3F6FA]">{item.mitigated}</span>
                    </div>
                    <div className="flex items-center justify-between bg-[#0D1117] px-3 py-1.5 rounded-lg border border-white/[0.06]">
                      <span className="text-[11.5px] font-sans text-[#9AA5B4]">Saved</span>
                      <span className="text-[12px] font-sans tabular-nums text-[#34B37E] font-semibold">{item.saved}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ── WBT + UHI + INFRASTRUCTURE ── */}
          <MobileSection title="Physiological & Infrastructure">
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* WBT */}
            <div className="border border-white/[0.08] bg-[#0D1117] rounded-xl p-5 flex flex-col">
              <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA] mb-4">Physiological Limit Monitor</h3>
              <div className={`flex flex-col items-center justify-center py-8 border border-white/[0.06] rounded-xl my-2 flex-grow ${wbtStatus.bg}`}>
                <span className={`text-4xl font-sans font-semibold tabular-nums ${wbtStatus.color}`}>{formatWetBulb(dynamicData.wbt)}</span>
                <span className="text-[12px] font-sans text-[#9AA5B4] mt-2">Wet-Bulb Temperature</span>
                <div className={`mt-3 px-3.5 py-1 rounded-full border ${wbtStatus.border} ${wbtStatus.color} ${wbtStatus.bg} text-[11.5px] font-sans font-semibold`}>
                  {wbtStatus.label}
                </div>
                {hasMitigation && (
                  <p className="text-[12px] font-sans tabular-nums text-[#8B95A5] mt-3">
                    Unmitigated: {selectedProj.wbt_max_c != null ? formatWetBulb(selectedProj.wbt_max_c) : '—'}
                  </p>
                )}
              </div>
              <p className="text-[12px] font-sans text-[#9AA5B4] leading-relaxed mt-3">
                ≥28°C Danger (assumed) · ≥31°C Critical · 35°C Survivability Cap (Sherwood &amp; Huber 2010).
              </p>
              {result.baseline?.baseline_mean_c && (
                <p className="text-[12px] font-sans tabular-nums text-[#8B95A5] mt-2">
                  ERA5 historical mean: {fmt(result.baseline.baseline_mean_c)}°C (2011–2020)
                </p>
              )}
              <SourceLine source="Stull (2011) · ERA5 P95 Humidity" />
            </div>

            {/* UHI */}
            <div className="border border-white/[0.08] bg-[#0D1117] rounded-xl p-5 flex flex-col">
              <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA] mb-4">Heat Attribution (UHI)</h3>
              <div className="space-y-5 flex-grow">
                {[
                  {
                    label: "ERA5 Historical Mean",
                    val: `${fmt(result.baseline?.baseline_mean_c)}°C`,
                    color: "text-[#CBD5E1]",
                    barColor: "#4B9CD3",
                    w: `${Math.min(100, Math.max(0, ((result.baseline?.baseline_mean_c ?? 0) / 40) * 100))}%`,
                    source: "ERA5 2011–2020 · scale 0–40°C",
                  },
                  {
                    label: "Urban Heat Island",
                    val: `+${fmt(dynamicData.uhi)}°C`,
                    color: "text-[#E89B3C]",
                    barColor: "#E89B3C",
                    w: `${Math.min(100, Math.max(0, (dynamicData.uhi / 8) * 100))}%`,
                    source: "Oke (1973) · scale 0–8°C ΔT",
                  },
                  {
                    label: "Albedo / Canopy Offset",
                    val: Math.abs(dynamicData.cooling ?? 0) < 0.05 ? "0.0°C" : `−${fmt(dynamicData.cooling ?? 0, 1)}°C`,
                    color: "text-[#34B37E]",
                    barColor: "#34B37E",
                    w: `${Math.min(100, Math.max(0, ((dynamicData.cooling ?? 0) / 8) * 100))}%`,
                    source: "Bowler (2010) · Santamouris (2015) · scale 0–8°C ΔT",
                  },
                ].map((item, i) => (
                  <div key={i}>
                    <div className="flex justify-between text-[12.5px] font-sans mb-1.5">
                      <span className="text-[#CBD5E1]">{item.label}</span>
                      <span className={`font-semibold tabular-nums ${item.color}`}>{item.val}</span>
                    </div>
                    <div className="w-full bg-[#07090D] border border-white/[0.06] rounded-full h-2 overflow-hidden">
                      <div className="h-full rounded-full transition-all duration-500" style={{ width: item.w, backgroundColor: item.barColor }} />
                    </div>
                    <SourceLine source={item.source} />
                  </div>
                ))}
              </div>
            </div>

            {/* Infrastructure */}
            <div className="border border-white/[0.08] bg-[#0D1117] rounded-xl p-4 sm:p-5 flex flex-col justify-start gap-3">
              <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA]">Infrastructure Fragility</h3>
              <div className="grid grid-cols-2 gap-3 content-start">
                <div className="p-3.5 rounded-xl bg-[#131922] border border-white/[0.08] flex flex-col justify-center">
                  <span className="text-[11.5px] font-sans text-[#9AA5B4] block mb-1">Grid Stress</span>
                  <span className="text-2xl font-sans text-[#4B9CD3] font-semibold tabular-nums">{fmt(dynamicData.cdd, 0)} <span className="text-[12px] font-normal text-[#8B95A5]">°C·days</span></span>
                  <span className="text-[11px] font-sans text-[#8B95A5] block mt-0.5">Annual CDD, base 18°C</span>
                </div>
                <div className="p-3.5 rounded-xl bg-[#131922] border border-white/[0.08] flex flex-col justify-center">
                  <span className="text-[11.5px] font-sans text-[#9AA5B4] block mb-1">Surface Stress</span>
                  <span className={`text-2xl font-sans font-semibold ${dynamicData.peakTemp > 38 ? "text-[#E89B3C]" : "text-[#34B37E]"}`}>
                    {dynamicData.peakTemp > 38 ? "High" : "Low"}
                  </span>
                  <span className="text-[11px] font-sans text-[#8B95A5] block mt-0.5">Dry-bulb &gt;38°C (vs WBT limit)</span>
                </div>
              </div>
              {(() => {
                const infra = getInfrastructureStatus(dynamicData.wbt, dynamicData.cdd);
                return (
                  <div className="space-y-2">
                    <div className="flex items-center gap-2.5 text-[12.5px] font-sans text-[#CBD5E1]">
                      <span className={`w-2 h-2 rounded-full shrink-0 ${infra.thermalOverloadDot}`} />
                      <span>Thermal Overload: {infra.thermalOverloadLabel}</span>
                    </div>
                    <div className="flex items-center gap-2.5 text-[12.5px] font-sans text-[#CBD5E1]">
                      <span className={`w-2 h-2 rounded-full shrink-0 ${infra.survivabilityMarginDot}`} />
                      <span>Survivability Margin: {infra.survivabilityMarginLabel}</span>
                    </div>
                  </div>
                );
              })()}
              <SourceLine source="7-model CMIP6 ensemble · ERA5 P95" />
            </div>
          </div>
          </MobileSection>

          {/* ── ECONOMIC CARD ── */}
          <MobileSection title="Economic Value At Risk">
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 sm:p-5">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 mb-3.5">
              <h3 className="font-sans text-[15px] sm:text-[16px] font-semibold text-[#F3F6FA]">
                Economic Value At Risk <span className="font-normal text-[#9AA5B4] tabular-nums">({selectedYear})</span>
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                {economicsAudit && <CalcBtn onClick={() => setCalcModal({ open: true, key: "economics" })} />}
                <ExcelExportIconButton data={excelData} />
              </div>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5 items-start">
              <div>
                <p className="text-[12px] font-sans font-medium text-[#9AA5B4] mb-1">Unmitigated (no adaptation)</p>
                <p className="text-3xl sm:text-4xl font-sans text-[#F3F6FA] font-semibold tabular-nums leading-tight">
                  {fmtUSD(selectedProj.economic_decay_usd)}
                </p>
                <p className="text-[12.5px] font-sans tabular-nums text-[#8B95A5] mt-1">
                  {typeof selectedProj.econ_loss_low === 'number' && typeof selectedProj.econ_loss_high === 'number'
                    ? `CMIP6 P10–P90 · ${fmtUSD(selectedProj.econ_loss_low)} – ${fmtUSD(selectedProj.econ_loss_high)}`
                    : `Assumed ±8% band · ${formatEconomicRange(selectedProj.economic_decay_usd)}`}
                </p>
                {hasMitigation && (
                  <div className="pt-3 mt-3 border-t border-white/[0.08]">
                    <p className="text-[12px] font-sans font-medium text-[#34B37E] mb-1">
                      With +{effectiveCanopy}% canopy · +{effectiveAlbedo}% albedo
                    </p>
                    <div className="flex items-baseline justify-between gap-3">
                      <p className="text-2xl font-sans text-[#34B37E] font-semibold tabular-nums">↓ {fmtUSD(dynamicData.loss)}</p>
                      <p className="text-[13px] font-sans text-[#9AA5B4] font-medium tabular-nums">Saved {fmtUSD(dynamicData.savedLoss)}</p>
                    </div>
                  </div>
                )}
                <div className="mt-3.5 grid grid-cols-2 gap-3">
                  <div className="bg-[#131922] border border-white/[0.08] rounded-xl px-3.5 py-2.5">
                    <span className="text-[11.5px] font-sans text-[#8B95A5] block">City GDP</span>
                    <span className="text-[16px] font-sans font-semibold tabular-nums text-[#F3F6FA] mt-0.5 block">
                      {fmtUSD(result.gdp_usd)}
                    </span>
                  </div>
                  <div className="bg-[#131922] border border-white/[0.08] rounded-xl px-3.5 py-2.5">
                    <span className="text-[11.5px] font-sans text-[#8B95A5] block">Population</span>
                    <span className="text-[16px] font-sans font-semibold tabular-nums text-[#F3F6FA] mt-0.5 block">
                      {result.population ? (result.population / 1e6).toFixed(1) + "M" : "—"}
                    </span>
                  </div>
                </div>
                <SourceLine source="Burke et al. (2018) · Dunne (2013) · Kjellstrom (2018) · Parsons (2021) · World Bank" />
              </div>

              <div className="bg-[#131922] border border-white/[0.08] rounded-xl p-4 sm:p-5">
                <div className="flex items-center justify-between gap-2 mb-2">
                  <p className="text-[13px] font-sans font-semibold text-[#F3F6FA]">Projected Loss Trajectory</p>
                  <span className="text-[11px] font-sans text-[#8B95A5]">
                    Zero-based linear scale
                  </span>
                </div>
                <div className="flex items-center gap-3 text-[11px] font-sans text-[#9AA5B4] mb-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-sm bg-[#D95B43]" aria-hidden="true" />
                    Unmitigated
                  </span>
                  {hasMitigation && (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm bg-[#34B37E]" aria-hidden="true" />
                      Mitigated
                    </span>
                  )}
                </div>
                <div className="flex items-end gap-4 w-full" style={{ height: '148px' }}>
                  {trajectoryLosses.map((p) => {
                    const basePx = p.baseLoss > 0 ? Math.max(2, Math.round((p.baseLoss / trajectoryMaxLoss) * 116)) : 0;
                    const mitPx = p.mitLoss > 0 ? Math.max(2, Math.round((p.mitLoss / trajectoryMaxLoss) * 116)) : 0;
                    const isSelected = p.year === selectedYear;
                    return (
                      <button
                        key={p.year}
                        type="button"
                        aria-label={`Inspect ${p.year} projection`}
                        onClick={() => setSelectedYear(p.year)}
                        className="flex-1 h-full flex flex-col justify-end items-center group cursor-pointer focus-visible:ring-2 focus-visible:ring-[#4B9CD3] focus-visible:ring-offset-2 focus-visible:ring-offset-[#131922]"
                        style={{ touchAction: 'manipulation' }}
                      >
                        <div className="w-full flex items-end justify-center gap-1.5">
                          <div className="flex-1 flex flex-col items-center justify-end">
                            <span className={`font-sans tabular-nums text-[10.5px] font-medium mb-1 whitespace-nowrap ${
                              isSelected ? 'text-[#F3F6FA]' : 'text-[#9AA5B4] group-hover:text-[#F3F6FA]'
                            }`}>
                              {fmtUSD(p.baseLoss)}
                            </span>
                            <div
                              className={`w-full rounded-t-md transition-all duration-500 ${
                                isSelected ? 'ring-1 ring-white/40' : 'opacity-85 group-hover:opacity-100'
                              }`}
                              style={{
                                height: `${basePx}px`,
                                background: isSelected
                                  ? 'linear-gradient(180deg, #E86D52 0%, #9E2A2B 100%)'
                                  : 'linear-gradient(180deg, rgba(217,91,67,0.80) 0%, rgba(140,45,35,0.70) 100%)',
                              }}
                            />
                          </div>
                          {hasMitigation && (
                            <div className="flex-1 flex flex-col items-center justify-end">
                              <span className="font-sans tabular-nums text-[10px] font-medium text-[#34B37E] mb-1 whitespace-nowrap">
                                {fmtUSD(p.mitLoss)}
                              </span>
                              <div
                                className="w-full rounded-t-md transition-all duration-500 bg-[#34B37E]"
                                style={{ height: `${mitPx}px` }}
                              />
                            </div>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
                <div className="flex gap-3 border-t border-white/[0.08] pt-2 mt-1">
                  {trajectoryLosses.map((p) => (
                    <span
                      key={p.year}
                      className={`flex-1 text-center font-sans tabular-nums text-[12px] ${
                        p.year === selectedYear ? 'text-[#F3F6FA] font-semibold' : 'text-[#8B95A5]'
                      }`}
                    >
                      {p.year}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
          </MobileSection>

          {/* ── GHS-UCDB URBAN PROFILE ── */}
          <CityUrbanProfile profile={result.urban_profile} />

          {/* ── ADAPTATION ROI + MORTALITY ── */}
          <AdaptationROI
            selectedProj={selectedProj}
            gdp_usd={result.gdp_usd} population={result.population}
            canopy={effectiveCanopy} albedo={effectiveAlbedo}
            setCanopy={setCanopy} setAlbedo={setAlbedo}
            lat={result.lat ?? 0}
            koppen={cityKoppen}
            canopyMax={canopyMax}
            albedoMax={albedoMax}
            maxCanopyCap={maxCanopyCap}
            maxRoofCap={maxRoofCap}
            rhP95={result.era5_humidity_p95}
            baseP95={result.threshold_c}
            baseWbtEff={(result.climateIntelligence as { adaptation_params?: { wbt_efficiency?: number } } | null | undefined)?.adaptation_params?.wbt_efficiency}
            builtUpPct={result.urban_profile?.built_pct ?? null}
            pppPriceLevelRatio={result.ppp_price_level_ratio ?? result.country_vault?.ppp_price_level_ratio ?? 1.0}
            pppYear={result.country_vault?.ppp_year ?? null}
          />

          <MortalityDecomposition
            selectedProj={selectedProj}
            population={result.population}
            gdpUsd={result.gdp_usd}
            mitigatedDeaths={hasMitigation ? dynamicData.deaths : undefined}
            mitigatedWbt={hasMitigation ? dynamicData.wbt : undefined}
            onCalcClick={() => setCalcModal({ open: true, key: "mortality" })}
          />

          {/* ── UNIFIED ANALYST SUMMARY (matches main Dashboard) ── */}
          {(() => {
            const ap = (result.climateIntelligence as { adaptation_params?: { wbt_efficiency?: number } } | null | undefined)?.adaptation_params;
            const brief = buildCityBriefing({
              cityName: result.city_name || baseTarget,
              year: selectedYear ?? selectedProj.year,
              ssp,
              canopy: effectiveCanopy,
              albedo: effectiveAlbedo,
              maxCanopyCap,
              maxRoofCap,
              canopyMax,
              albedoMax,
              lat: result.lat ?? 0,
              koppen: cityKoppen ?? result.urban_profile?.koppen_code ?? undefined,
              koppenLabel: result.urban_profile?.koppen_label ?? undefined,
              rhP95: result.era5_humidity_p95,
              baseWbtEff: ap?.wbt_efficiency,
              baseTxx: selectedProj.peak_txx_c ?? selectedProj.peak_tx5d_c,
              baseTx5d: selectedProj.peak_tx5d_c,
              baseTmean: selectedProj.mean_temp_c,
              baseP95: result.threshold_c,
              baseHwDays: selectedProj.heatwave_days,
              heatwave_days_exact: selectedProj.heatwave_days_exact,
              baseWbt: selectedProj.wbt_max_c ?? 0,
              baseDeaths: selectedProj.attributable_deaths,
              baseLossUsd: selectedProj.economic_decay_usd,
              baseUhi: selectedProj.uhi_intensity_c,
              gdpUsd: result.gdp_usd,
              population: result.population,
              urbanProfile: result.urban_profile,
              aiAnalysis: primaryAiAnalysis,
            });
            const shortCity = (result.city_name || baseTarget).split(',')[0]?.trim() || baseTarget;
            const memoYear = selectedYear ?? selectedProj.year;
            const up = result.urban_profile;
            const koppenCodeClean = (cityKoppen ?? up?.koppen_code ?? '').trim();
            const lczClean = up?.lcz_label && up.lcz_label !== 'Unclassified' ? up.lcz_label : '';
            const regimeVal = [koppenCodeClean ? `Köppen ${koppenCodeClean}` : '', lczClean].filter(Boolean).join(' · ') || '—';
            const urbanFormVal = [
              up?.built_pct != null ? `${up.built_pct.toFixed(1)}% built` : '',
              up?.building_height_avg_m != null ? `${up.building_height_avg_m.toFixed(1)} m avg height` : '',
            ].filter(Boolean).join(' · ') || '—';
            const surfaceCoverVal = [
              up?.current_tree_canopy_pct != null ? `${up.current_tree_canopy_pct.toFixed(1)}% canopy` : '',
              up?.current_surface_albedo != null ? `${up.current_surface_albedo.toFixed(3)} albedo` : '',
            ].filter(Boolean).join(' · ') || '—';
            const waterStressVal =
              up?.water_stress_score != null && up.water_stress_status !== 'unknown'
                ? `${up.water_stress_score.toFixed(2)}/5${up.water_stress_label ? ` (${up.water_stress_label.replace(/[()]/g, '').trim()})` : ''}`
                : 'Unknown (no Aqueduct)';
            const lossUsdVal = brief.liveMetrics.lossUsd;
            const lossCompact =
              Math.abs(lossUsdVal) >= 1e12
                ? `$${(lossUsdVal / 1e12).toFixed(2)}T`
                : Math.abs(lossUsdVal) >= 1e9
                  ? `$${(lossUsdVal / 1e9).toFixed(2)}B`
                  : Math.abs(lossUsdVal) >= 1e6
                    ? `$${(lossUsdVal / 1e6).toFixed(2)}M`
                    : Math.abs(lossUsdVal) >= 1e3
                      ? `$${Math.round(lossUsdVal / 1e3)}K`
                      : `$${Math.round(lossUsdVal).toLocaleString('en-US')}`;
            const specRows: Array<{ label: string; value: string }> = [
              { label: 'Climate Regime', value: regimeVal },
              { label: 'Urban Form', value: urbanFormVal },
              { label: 'Surface Cover', value: surfaceCoverVal },
              { label: 'Water Stress', value: waterStressVal },
              { label: 'Climate Forcing', value: 'ERA5 2011–20 + CMIP6 HighResMIP (7 GCMs)' },
              { label: 'Impact Engines', value: 'Gasparrini 2017 · Burke 2018 · WBGT' },
              { label: 'Spatial Footprint', value: 'EC JRC GHS-UCDB R2024A' },
            ];
            return (
              <MobileSection title="Physical Risk Memo">
                <article className="w-full border border-slate-800/90 bg-[#0D1117] rounded-xl p-5 sm:p-6">
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pb-4 mb-5 border-b border-slate-800/80">
                    <div>
                      <h4 className="font-sans text-[15px] font-semibold text-slate-100">
                        Physical Risk Memo
                      </h4>
                      <p className="font-mono text-xs text-slate-400 mt-0.5 tabular-nums">
                        {shortCity} · {ssp} · {memoYear} Horizon
                      </p>
                    </div>
                    <span className="inline-flex items-center gap-2 bg-slate-800/80 border border-slate-700/80 text-slate-300 text-xs font-mono tabular-nums px-2.5 py-1 rounded-md w-fit">
                      <span
                        className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                          brief.isMitigating ? 'bg-emerald-400/80' : 'bg-slate-400/70'
                        }`}
                        aria-hidden="true"
                      />
                      <span>{brief.sliderPill}</span>
                    </span>
                  </div>

                  <div className="w-full grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
                    {/* Left Column — Analyst Memo */}
                    <div className="lg:col-span-7 min-w-0">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 border-y border-slate-800 py-3 mb-5">
                        <div>
                          <p className="font-sans text-[11px] text-slate-400">Peak TXx</p>
                          <p className="font-mono tabular-nums text-[14px] font-semibold text-slate-100 mt-0.5">
                            {brief.liveMetrics.txxC.toFixed(1)} °C
                          </p>
                        </div>
                        <div>
                          <p className="font-sans text-[11px] text-slate-400">Attributable Deaths</p>
                          <p className="font-mono tabular-nums text-[14px] font-semibold text-slate-100 mt-0.5">
                            {Math.round(brief.liveMetrics.deaths).toLocaleString('en-US')}/yr
                          </p>
                        </div>
                        <div>
                          <p className="font-sans text-[11px] text-slate-400">Direct Loss</p>
                          <p className="font-mono tabular-nums text-[14px] font-semibold text-slate-100 mt-0.5">
                            {lossCompact}/yr
                          </p>
                        </div>
                        <div>
                          <p className="font-sans text-[11px] text-slate-400">Active Cooling (ΔT)</p>
                          <p className="font-mono tabular-nums text-[14px] font-semibold text-slate-100 mt-0.5">
                            {brief.liveMetrics.coolingC > 0
                              ? `−${brief.liveMetrics.coolingC.toFixed(2)} °C`
                              : '0.00 °C'}
                          </p>
                        </div>
                      </div>

                      <section className="space-y-2">
                        <h5 className="font-sans text-xs uppercase tracking-wider text-slate-400 font-medium mb-2">
                          Exposure &amp; Impact
                        </h5>
                        <p className="font-sans text-[13.5px] sm:text-[14px] leading-relaxed text-slate-300">
                          {brief.overviewParagraph}
                        </p>
                      </section>

                      <section className="space-y-2 border-t border-slate-800/80 pt-4 mt-5">
                        <h5 className="font-sans text-xs uppercase tracking-wider text-slate-400 font-medium mb-2">
                          Adaptation &amp; Headroom
                        </h5>
                        <p className="font-sans text-[13.5px] sm:text-[14px] leading-relaxed text-slate-300">
                          {brief.adaptationParagraph}
                        </p>
                      </section>
                    </div>

                    {/* Right Column — Model & Morphology Spec Sheet */}
                    <aside className="lg:col-span-5 min-w-0 bg-slate-950/50 border border-slate-800/90 rounded-md p-4">
                      <h5 className="font-sans text-xs uppercase tracking-wider text-slate-400 font-medium mb-3">
                        Urban Morphology &amp; Model Basis
                      </h5>
                      <dl className="divide-y divide-slate-800/60">
                        {specRows.map((row) => (
                          <div
                            key={row.label}
                            className="flex justify-between items-baseline gap-4 py-1.5 text-xs"
                          >
                            <dt className="text-slate-400 shrink-0">{row.label}</dt>
                            <dd className="text-slate-200 font-mono tabular-nums text-right leading-snug">
                              {row.value}
                            </dd>
                          </div>
                        ))}
                      </dl>
                      {brief.forcingNote && (
                        <p className="mt-3 pt-2.5 border-t border-slate-800/60 font-sans text-[11.5px] leading-relaxed text-slate-400 line-clamp-2">
                          {brief.forcingNote}
                        </p>
                      )}
                    </aside>
                  </div>
                </article>
              </MobileSection>
            );
          })()}
        </>
      )}
    </div>
  );
}
