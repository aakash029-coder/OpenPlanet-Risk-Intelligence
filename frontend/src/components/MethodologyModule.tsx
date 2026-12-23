'use client';

import React from 'react';
import katex from 'katex';
import { ExcelExportFullButton, type ExcelExportData } from '@/components/ExcelExport';
import { resolveCityMitigationCaps } from '@/lib/adaptationPhysics';
import { useClimateData } from '@/context/ClimateDataContext';
import { ASSUMED_BANDS } from '@/lib/assumedBands';

// ── KaTeX renderers ──────────────────────────────────────────────────────────
function Eq({ math, display = false }: { math: string; display?: boolean }) {
  const html = katex.renderToString(math, { throwOnError: false, displayMode: display });
  if (display) {
    return (
      <div
        className="my-5 py-4 px-4 sm:px-5 bg-[#0D1117] border border-white/[0.08] rounded-xl overflow-x-auto text-[#F3F6FA]"
        dangerouslySetInnerHTML={{ __html: html }}
      />
    );
  }
  return <span dangerouslySetInnerHTML={{ __html: html }} />;
}

// ── Section header (numbered badge, clean IBM Plex Sans) ─────────────────────
function SectionHead({ id, num, title }: { id: string; num: string; title: string }) {
  return (
    <div
      id={id}
      className="scroll-mt-28 flex items-center gap-3 pt-10 first:pt-0 mb-4 pb-3 border-b border-white/[0.08]"
    >
      <span className="font-sans tabular-nums text-[12px] font-semibold px-2 py-0.5 rounded-md border border-white/[0.10] bg-[#0D1117] text-[#9AA5B4] shrink-0">
        {num}
      </span>
      <h2 className="font-sans text-[20px] sm:text-[22px] font-semibold tracking-[-0.015em] text-[#F3F6FA]">
        {title}
      </h2>
    </div>
  );
}

function Prose({ children }: { children: React.ReactNode }) {
  return (
    <p className="font-sans text-[15px] leading-[1.75] text-[#CBD5E1] mb-4">
      {children}
    </p>
  );
}

function Cite({ children }: { children: React.ReactNode }) {
  return <span className="font-sans font-medium text-slate-100">{children}</span>;
}

function Def({ sym, desc }: { sym: string; desc: string }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-baseline gap-1.5 sm:gap-6 py-2.5 border-b border-white/[0.06] last:border-0">
      <span className="font-sans tabular-nums text-[14px] font-medium w-28 shrink-0 text-[#F3F6FA]">
        <Eq math={sym} />
      </span>
      <span className="font-sans text-[14px] leading-relaxed text-[#9AA5B4]">{desc}</span>
    </div>
  );
}

function Ref({
  id,
  authors,
  year,
  title,
  journal,
  doi,
  url,
}: {
  id: string;
  authors: string;
  year: number;
  title: string;
  journal: string;
  doi?: string;
  url?: string;
}) {
  return (
    <div className="flex gap-4 sm:gap-6 py-4 border-b border-white/[0.08] last:border-0">
      <span className="font-sans tabular-nums text-[12px] font-semibold text-[#8B95A5] w-10 shrink-0 pt-0.5">
        [{id}]
      </span>
      <div className="min-w-0">
        <p className="font-sans tabular-nums text-[14px] font-semibold text-[#F3F6FA]">
          {authors} ({year})
        </p>
        <p className="font-sans text-[14px] leading-relaxed text-[#9AA5B4] mt-0.5">
          {title}. <em className="text-[#CBD5E1]">{journal}</em>
        </p>
        {doi && (
          <a
            href={`https://doi.org/${doi}`}
            target="_blank"
            rel="noopener noreferrer"
            className="font-sans tabular-nums text-[12.5px] font-medium text-[#4B9CD3] hover:underline mt-1 inline-block break-all"
          >
            doi:{doi}
          </a>
        )}
        {!doi && url && (
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="font-sans tabular-nums text-[12.5px] font-medium text-[#4B9CD3] hover:underline mt-1 inline-block break-all"
          >
            {url}
          </a>
        )}
      </div>
    </div>
  );
}

const TOC_ITEMS = [
  { id: 'sources', num: '01', label: 'Climate Data Sources' },
  { id: 'mortality', num: '02', label: 'Heatwave Mortality (>P95)' },
  { id: 'economics', num: '03', label: 'Economic Loss Model' },
  { id: 'wetbulb', num: '04', label: 'Wet-Bulb Thermodynamics' },
  { id: 'uhi-h3', num: '05', label: 'Urban Heat Island & H3' },
  { id: 'backtests', num: '06', label: 'Historical Backtests' },
  { id: 'standards', num: '07', label: 'Open Standards & Licensing' },
  { id: 'references', num: '08', label: 'References' },
  { id: 'downstream', num: '09', label: 'Downstream Modules' },
] as const;

const MODEL_PARAMETERS = [
  { param: 'Dose-response slope (β)', value: '0.0801', status: 'Peer-Reviewed (Gasparrini 2017)', sensitivity: 'High (~40%/°C deaths)', scope: 'Mortality' },
  { param: 'Excess-heat asymptote (S)', value: `${ASSUMED_BANDS.mortality_dt_saturation_c.toFixed(1)} °C`, status: 'assumed · TODO(science)', sensitivity: 'High at >6°C ΔT', scope: 'Mortality' },
  { param: 'AF safety cap', value: `${ASSUMED_BANDS.mortality_af_cap.toFixed(2)} (${Math.round(ASSUMED_BANDS.mortality_af_cap * 100)}%)`, status: 'assumed · TODO(science)', sensitivity: 'Binds >13.6°C raw excess', scope: 'Mortality' },
  { param: 'Regime acclimatization', value: '0.85–1.15×', status: 'assumed · TODO(science)', sensitivity: 'Linear (±15%)', scope: 'Mortality (Arid–Temp)' },
  { param: 'HDI composite capacity modifier', value: '0.80–1.25×', status: 'assumed · TODO(science) collinearity w/ physicians/1k', sensitivity: 'Linear (1.25−0.45·HDI)', scope: 'Mortality' },
  { param: 'Macro/acute blend weight', value: `${ASSUMED_BANDS.economics_macro_acute_blend_weight.toFixed(2)}`, status: 'assumed · TODO(science)', sensitivity: 'Moderate (secondary term)', scope: 'Economics' },
  { param: 'AC shield ceiling by regime', value: '30%–72%', status: 'assumed · TODO(science)', sensitivity: 'High in wealthy hot cities', scope: 'Economics' },
  { param: 'AC shield GDP midpoint', value: '$18k–$40k', status: 'assumed · TODO(science)', sensitivity: 'Moderate (logistic inflection)', scope: 'Economics' },
  { param: 'Chronic / labor AC weights', value: '0.65× / 0.50×', status: 'assumed · TODO(science)', sensitivity: 'Moderate', scope: 'Economics' },
  { param: 'Acute infra threshold (T_adapt)', value: 'min(34, max(26, T_mean + 8°C))', status: 'assumed · TODO(science)', sensitivity: 'High near threshold', scope: 'Economics' },
  { param: 'HW reduction per °C cooling', value: `${ASSUMED_BANDS.hw_days_per_cooling_c.toFixed(1)} d/°C`, status: 'assumed · TODO(science)', sensitivity: 'Linear', scope: 'Mitigation' },
  { param: 'ROI canopy / albedo scaling', value: '0.50× / 0.30×', status: 'assumed · TODO(science)', sensitivity: 'Linear on capex', scope: 'ROI Engine' },
  { param: 'WBT Danger / Critical / Cap', value: `${ASSUMED_BANDS.wbt_danger_threshold_c.toFixed(0)} / ${ASSUMED_BANDS.wbt_critical_threshold_c.toFixed(0)} / ${ASSUMED_BANDS.wbt_survivability_cap_c.toFixed(0)} °C`, status: '28°C assumed buffer · ≥31°C Vecellio 2022 · 35°C Sherwood & Huber 2010 / Raymond 2020', sensitivity: 'Badge classification', scope: 'Wet-Bulb' },
  { param: 'Mortality display band', value: `±${ASSUMED_BANDS.mortality_display_band_pct}%`, status: 'assumed · TODO(science)', sensitivity: 'Flat band (~40%/°C unprop.)', scope: 'UI Display Band' },
  { param: 'Economic display band', value: `±${ASSUMED_BANDS.economic_display_band_pct}%`, status: 'assumed · TODO(science)', sensitivity: 'Flat band', scope: 'UI Display Band' },
  { param: 'Heatwave / TXx display bands', value: `±${ASSUMED_BANDS.heatwave_days_display_band_pct}% / ±${ASSUMED_BANDS.peak_txx_display_band_c.toFixed(1)}°C`, status: 'assumed · TODO(science)', sensitivity: 'Flat band', scope: 'UI Display Band' },
] as const;

const BACKTESTS = [
  { event: 'Andhra Pradesh, India', year: '2015', duration: '12 days', observed: '4,620', unsat: '5,075', unsatErr: 9.8, prod: '3,533', prodErr: -23.5 },
  { event: 'England, United Kingdom', year: '2022', duration: '5 days', observed: '3,271', unsat: '2,725', unsatErr: -16.7, prod: '1,788', prodErr: -45.3 },
  { event: 'Moscow, Russia', year: '2010', duration: '44 days', observed: '11,300', unsat: '8,104', unsatErr: -28.3, prod: '5,105', prodErr: -54.8 },
  { event: 'Paris, France', year: '2003', duration: '9 days', observed: '4,500', unsat: '1,196', unsatErr: -73.4, prod: '680', prodErr: -84.9 },
  { event: 'Chicago, United States', year: '1995', duration: '5 days', observed: '739', unsat: '184', unsatErr: -75.1, prod: '126', prodErr: -82.9 },
] as const;

function backtestValidationStatus(prodErr: number): string {
  if (Math.abs(prodErr) <= 30) return 'Within ±30%';
  if (prodErr >= -50 && prodErr <= 100) return 'Within 2×';
  return 'Undershoot (>50% below obs.)';
}

const DEMO_EXCEL: ExcelExportData = {
  city_name: 'TEMPLATE — run a city analysis to populate',
  lat: 0,
  lng: 0,
  ssp: 'SSP2-4.5',
  target_year: 2050,
  era5_baseline_c: 0,
  era5_p95_c: 0,
  era5_humidity_p95: 0,
  peak_tx5d_c: 0,
  heatwave_days: 0,
  mean_temp_c: 0,
  population: 0,
  gdp_usd: 0,
  death_rate: null,
  vulnerability: 0,
  canopy_pct: 0,
  albedo_pct: 0,
  attributable_deaths: 0,
  economic_decay_usd: 0,
  wbt_c: 0,
  cmip6_source: 'not_populated',
};

export default function MethodologyModule() {
  const { primaryData, canopy, coolRoof } = useClimateData();

  const proj =
    primaryData?.projections?.find((p) => p.year === 2050) ??
    primaryData?.projections?.[primaryData.projections.length - 1] ??
    null;

  const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(primaryData?.urban_profile);
  const effCanopy = Math.min(canopy, maxCanopyCap);
  const effAlbedo = Math.min(coolRoof, maxRoofCap);
  const ap = (
    primaryData?.climateIntelligence as
      | { adaptation_params?: { canopy_max_c?: number; albedo_max_c?: number; wbt_efficiency?: number } }
      | null
      | undefined
  )?.adaptation_params;
  const koppenClass =
    typeof (primaryData?.climateIntelligence as { koppen_class?: unknown } | null | undefined)?.koppen_class === 'string'
      ? ((primaryData?.climateIntelligence as { koppen_class: string }).koppen_class)
      : undefined;

  const excelData: ExcelExportData =
    proj && primaryData
      ? {
          city_name: primaryData.city_name,
          lat: primaryData.lat,
          lng: primaryData.lng,
          ssp: primaryData.ssp,
          target_year: proj.year,
          era5_baseline_c: primaryData.baseline?.baseline_mean_c ?? 0,
          era5_p95_c: primaryData.threshold_c,
          era5_humidity_p95: primaryData.era5_humidity_p95 ?? 70,
          peak_tx5d_c: proj.peak_tx5d_c,
          peak_txx_c: proj.peak_txx_c ?? proj.peak_tx5d_c,
          heatwave_days: proj.heatwave_days,
          heatwave_days_exact: (proj as { heatwave_days_exact?: number }).heatwave_days_exact,
          mean_temp_c: proj.mean_temp_c ?? primaryData.baseline?.baseline_mean_c ?? 0,
          population: primaryData.population ?? 0,
          gdp_usd: primaryData.gdp_usd ?? 0,
          death_rate:
            primaryData.death_rate ??
            (proj.audit_trail?.mortality?.variables?.DR != null
              ? Number(proj.audit_trail.mortality.variables.DR)
              : null),
          vulnerability: Number(proj.audit_trail?.mortality?.variables?.V ?? 1.0),
          canopy_pct: effCanopy,
          albedo_pct: effAlbedo,
          attributable_deaths: proj.attributable_deaths,
          economic_decay_usd: proj.economic_decay_usd,
          wbt_c: proj.wbt_max_c ?? 0,
          loss_label: proj.loss_label,
          loss_scope: proj.loss_scope,
          economic_branch: proj.economic_branch,
          koppen_class: koppenClass,
          canopy_max_c: ap?.canopy_max_c ?? 1.2,
          albedo_max_c: ap?.albedo_max_c ?? 0.8,
          wbt_efficiency: ap?.wbt_efficiency,
          built_up_pct: primaryData.urban_profile?.built_pct ?? null,
          data_lineage: primaryData.metadata?.data_lineage,
          cmip6_source: proj.source,
        }
      : DEMO_EXCEL;

  return (
    <article className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-12 lg:py-16 text-left">
      {/* ── Title & Editorial Workbook Bar ── */}
      <header className="border-b border-white/[0.08] pb-7 mb-8 lg:mb-10">
        <h1 className="font-serif text-[clamp(1.85rem,3.4vw,2.9rem)] leading-[1.12] font-normal text-[#F3F6FA] tracking-[-0.02em]">
          Scientific Methodology and Model Documentation
        </h1>
        <p className="font-sans text-[15px] sm:text-[16px] leading-relaxed text-slate-300 max-w-3xl mt-3">
          This document details the epidemiological, macroeconomic, and thermodynamic equations behind OpenPlanet city-level heat projections. Core dose-response and thermodynamic equations are grounded in peer-reviewed literature, with calibrated model assumptions explicitly documented below.
        </p>
        <div className="mt-6">
          <ExcelExportFullButton data={excelData} />
        </div>
      </header>

      {/* ── 2-Column Responsive Documentation Body ── */}
      <div className="grid grid-cols-1 lg:grid-cols-[230px_minmax(0,1fr)] gap-8 lg:gap-14">
        {/* Left Sticky Sidebar */}
        <aside className="hidden lg:block sticky top-28 self-start">
          <p className="font-sans text-[12px] font-semibold text-[#F3F6FA] mb-3">
            Contents
          </p>
          <nav aria-label="Methodology contents" className="space-y-1 border-l border-white/[0.08]">
            {TOC_ITEMS.map((item) => (
              <a
                key={item.id}
                href={`#${item.id}`}
                className="flex items-center gap-2.5 pl-3.5 py-1.5 font-sans text-[13px] text-[#9AA5B4] hover:text-[#F3F6FA] border-l-2 border-transparent hover:border-white/[0.35] -ml-px transition-colors"
              >
                <span className="font-sans tabular-nums text-[11px] font-semibold text-[#8490A1]">
                  {item.num}
                </span>
                <span className="truncate">{item.label}</span>
              </a>
            ))}
          </nav>
        </aside>

        {/* Right Content Column */}
        <div className="min-w-0">
          {/* 01 Climate Data Sources */}
          <SectionHead id="sources" num="01" title="Climate Data Sources" />
          <Prose>
            Historical temperature baselines are derived from the Copernicus ERA5 reanalysis published by ECMWF (<Cite>Hersbach et al. 2020</Cite>), accessed via the Open-Meteo Historical Weather API. Baseline climatology, P95 heatwave exceedance thresholds, and annual means anchor to the <Cite>2011–2020</Cite> ERA5 window (matching the CMIP6 delta baseline), while the Historical Climate Record display cards separately summarize three observed decades (<Cite>1995–2024</Cite>).
          </Prose>
          <Prose>
            Future climate forcing for SSP2-4.5 (moderate) and SSP5-8.5 (high emissions) is derived from two Open-Meteo CMIP6/HighResMIP models (<Cite>MRI-AGCM3-2-S</Cite> and <Cite>MPI-ESM1-2-XR</Cite>). Because HighResMIP runs near SSP5-8.5 forcing, OpenPlanet computes the dual-model delta relative to 2011–2020 and scales it by the target SSP-to-SSP5-8.5 global 2050 warming ratio (<Eq math="\Delta T_{\text{SSP}} / \Delta T_{\text{SSP5-8.5}}" />). Outputs therefore represent a <Cite>CMIP6 2-model mean</Cite> rather than a full multi-model ensemble distribution.
          </Prose>
          <Prose>
            Urban footprints, morphology, built-area fractions, and population use the <Cite>EC JRC GHS-UCDB R2024A</Cite> dataset (11,117 urban centres). Baseline water stress and flood exposure are sourced from <Cite>WRI Aqueduct 4.0</Cite>.
          </Prose>
          <Prose>
            The engine tracks both the <Cite>annual peak daily maximum temperature (Peak TXx)</Cite> for acute heat-extremes and the <Cite>5-day consecutive daily maximum temperature mean (Tx5d)</Cite> at 0.25° spatial resolution for sustained multi-day stress. Primary wet-bulb projections pair co-occurring ERA5 daily-max wet-bulb (P95) with CMIP6 ΔWBT; when unavailable, the Stull (2011) fallback uses ERA5 warm-season P95 daily mean relative humidity (<Cite>relative_humidity_2m_mean</Cite>).
          </Prose>
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 sm:p-5 mt-5">
            <p className="font-sans text-[13px] font-semibold text-[#F3F6FA] mb-1.5">
              2-Model Mean Scope &amp; Architecture
            </p>
            <p className="font-sans text-[13.5px] leading-relaxed text-[#9AA5B4]">
              OpenPlanet runs a paired high-resolution CMIP6 2-model mean optimized for low-latency city bias correction and quantile delta mapping against ERA5 reanalysis grids. All elevation metadata and coarse coastal grid biases are normalized prior to downstream health and economic computation.
            </p>
          </div>

          {/* 02 Heatwave-Attributable Mortality (>P95 Days) */}
          <SectionHead id="mortality" num="02" title="Heatwave-Attributable Mortality (>P95 days)" />
          <Prose>
            OpenPlanet reports <Cite>heatwave-attributable (&gt;P95 days)</Cite> mortality following the multi-country dose-response framework of <Cite>Gasparrini et al. (2017, The Lancet Planetary Health)</Cite>, which pools 451 locations across 23 countries. Because Gasparrini (2017) integrates excess risk across all days above the Minimum Mortality Temperature (MMT), restricting exposure strictly to &gt;P95 heatwave days yields a conservative acute-heatwave subset rather than all-summer heat mortality.
          </Prose>
          <Prose>
            Relative risk <Eq math="RR" /> scales exponentially across the saturating effective temperature excess <Eq math="\Delta T_{\text{eff}}" /> above the local historical P95 threshold:
          </Prose>
          <Eq display math="RR = e^{\,\beta \cdot \Delta T_{\text{eff}}}, \qquad \beta = 0.0801, \qquad \Delta T_{\text{eff}} = 6\bigl(1 - e^{-\Delta T / 6}\bigr)" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="\beta" desc="Pooled/calibrated effective heat dose-response slope parameterized from Gasparrini et al. (2017) (not a single universal constant)" />
            <Def sym="\Delta T_{\text{eff}}" desc="Saturating excess above local P95 threshold (6°C asymptote — calibrated model assumption, °C)" />
            <Def sym="RR" desc="Relative mortality risk per unit effective temperature excess" />
          </div>
          <Prose>
            The attributable fraction (<Cite>AF</Cite>) during exposed heatwave days is bounded below a 35% safety guardrail. Under the 6°C asymptote, the theoretical ceiling is <Eq math="1 - e^{-0.0801 \times 6} \approx 38.2\%" />, so the <Cite>35%</Cite> cap only binds above <Cite>~13.6°C</Cite> raw temperature excess and does not actively bind for typical urban projections:
          </Prose>
          <Eq display math="AF = \min\!\left(\frac{RR - 1}{RR},\; 0.35\right)" />
          <Prose>
            Total annual heatwave-attributable deaths combine urban exposed population, World Bank / UN WPP 2022 crude mortality rate, annual projected heatwave days, attributable fraction, and socioeconomic vulnerability:
          </Prose>
          <Eq display math="D = P \cdot \frac{r}{1000} \cdot \frac{h}{365} \cdot AF \cdot V" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="P" desc="Metropolitan urban agglomeration population (EC JRC GHS-UCDB R2024A)" />
            <Def sym="r" desc="Baseline crude death rate per 1,000 inhabitants (World Bank / UN WPP 2022)" />
            <Def sym="h" desc="Projected annual days exceeding historical P95 (CMIP6 2-model mean)" />
            <Def sym="AF" desc="Saturating heat attributable fraction (Gasparrini 2017)" />
            <Def sym="V" desc="Geometric mean of AC/wealth, age structure, and baseline health exposure (physicians/1k) × climate-regime acclimatization × HDI composite capacity modifier (clamp(1.25 − 0.45·HDI, 0.80, 1.25); OSM hospital counts are excluded). TODO(science): potential collinearity between physicians/1k and HDI life expectancy inside the HDI composite capacity modifier." />
          </div>
          <Prose>
            Uncertainty: mortality estimates carry an <Cite>assumed ±15% band</Cite>. The seasonal exposure slope captures multi-week heatwaves (12–44 days) within ±30%; see §06 for acute-event benchmark caveats.
          </Prose>

          {/* 03 Economic Loss Model */}
          <SectionHead id="economics" num="03" title="Economic Loss Model" />
          <Prose>
            The live hybrid engine (<code>economics.py</code>) pairs <Cite>Burke et al. (2018)</Cite> annual GDP growth-rate impacts—mapped here as a reduced-form single-year level loss proxy—with acute labor-productivity losses estimated from shaded WBGT (<Cite>Dunne et al. 2013</Cite>; <Cite>Kjellstrom et al. 2018</Cite>; <Cite>Parsons et al. 2021</Cite>). Both production code and the in-app derivation modal combine the macroeconomic and acute branches via the anti-double-counting blend <Eq math="L = \max(L_{\text{macro}}, L_{\text{acute}}) + 0.35\min(L_{\text{macro}}, L_{\text{acute}})" /> (where <Cite>0.35</Cite> is a calibrated assumption).
          </Prose>
          <Eq display math="\frac{\Delta y}{y} = \hat{\beta}_1 T + \hat{\beta}_2 T^2, \qquad T^* = -\frac{\hat{\beta}_1}{2\hat{\beta}_2} \approx 13^\circ\text{C}" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="T^*" desc="Global macroeconomic optimum annual mean temperature ≈ 13°C (Burke et al. 2018)" />
            <Def sym="\hat\beta_1,\;\hat\beta_2" desc="Panel regression temperature-productivity coefficients (Burke et al. 2018)" />
          </div>
          <Prose>
            Income-linked air-conditioning shielding is applied explicitly to urban exposure (note that Burke&apos;s empirical regression already embeds historical average adaptation, so AC shielding represents marginal urban protection above the global panel baseline). Urban GDP is derived from GHS-UCDB R2024A Kummu 2020 PPP scaled to latest World Bank WDI nominal USD ÷ <code className="text-[12.5px]">pop_2025</code>. Observed CMIP6 2-model climate spread (<Cite>MRI-AGCM3-2-S</Cite> vs <Cite>MPI-ESM1-2-XR</Cite>) is distinct from the <Cite>assumed ±8% economic screening band</Cite>. High-altitude cold hubs receive a bounded P95 heatwave disruption floor.
          </Prose>

          {/* Model Parameters & Assumptions Table */}
          <div className="overflow-x-auto border border-white/[0.08] rounded-xl bg-[#0D1117] my-5">
            <div className="px-4 py-3 border-b border-white/[0.08] bg-[#111620]">
              <p className="font-sans text-[12.5px] font-semibold text-[#F3F6FA]">
                Model Parameters &amp; Assumptions
              </p>
            </div>
            <table className="w-full text-left border-collapse min-w-[700px]">
              <thead>
                <tr className="border-b border-white/[0.08] bg-[#0D1117]">
                  <th className="py-2.5 px-4 font-sans text-[11.5px] font-semibold text-[#9AA5B4]">Parameter</th>
                  <th className="py-2.5 px-4 font-sans text-[11.5px] font-semibold text-[#9AA5B4]">Value</th>
                  <th className="py-2.5 px-4 font-sans text-[11.5px] font-semibold text-[#9AA5B4]">Status / Source</th>
                  <th className="py-2.5 px-4 font-sans text-[11.5px] font-semibold text-[#9AA5B4]">Sensitivity</th>
                  <th className="py-2.5 px-4 font-sans text-[11.5px] font-semibold text-[#9AA5B4]">Applies To</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {MODEL_PARAMETERS.map((row) => (
                  <tr key={row.param} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 px-4 font-sans text-[12.5px] font-medium text-[#F3F6FA]">{row.param}</td>
                    <td className="py-2.5 px-4 font-sans tabular-nums text-[12.5px] text-[#CBD5E1]">{row.value}</td>
                    <td className="py-2.5 px-4 font-sans text-[12px] text-[#9AA5B4]">{row.status}</td>
                    <td className="py-2.5 px-4 font-sans text-[12px] text-[#9AA5B4]">{row.sensitivity}</td>
                    <td className="py-2.5 px-4 font-sans text-[12px] text-[#9AA5B4]">{row.scope}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* 04 Wet-Bulb Thermodynamics */}
          <SectionHead id="wetbulb" num="04" title="Wet-Bulb Thermodynamics" />
          <Prose>
            Primary wet-bulb projections derive from co-occurring ERA5 daily-max wet-bulb (P95) plus the CMIP6 2-model mean warming delta (ΔWBT). When co-occurring profiles are unavailable, OpenPlanet falls back to the empirical formulation of <Cite>Stull (2011, Journal of Applied Meteorology and Climatology)</Cite> using warm-season P95 daily mean relative humidity (<Cite>relative_humidity_2m_mean</Cite>):
          </Prose>
          <Eq display math="T_{WB} = T\arctan\!\bigl[0.151977\,(RH + 8.313659)^{1/2}\bigr] + \arctan(T + RH) - \arctan(RH - 1.676331) + 0.00391838\,RH^{\,3/2}\arctan(0.023101\,RH) - 4.686035" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="T" desc="Projected daily peak dry-bulb temperature (°C)" />
            <Def sym="RH" desc="ERA5 warm-season P95 daily mean relative humidity (relative_humidity_2m_mean, %)" />
            <Def sym="T_{WB}" desc="Wet-bulb temperature capped at 35°C survivability threshold (Sherwood & Huber 2010)" />
          </div>

          {/* 05 Urban Heat Island & H3 */}
          <SectionHead id="uhi-h3" num="05" title="Urban Heat Island &amp; H3 Spatial Grid" />
          <Prose>
            Intra-city temperature heterogeneity is mapped across an adaptive <Cite>Uber H3</Cite> hexagonal lattice (dynamically scaled across r7/r8/r9 by city footprint) clipped directly to genuine OpenStreetMap (OSM) administrative boundaries (with land-mask protection for coastal and island municipalities). Each hexagon anchors to the city&apos;s projected <Cite>Peak TXx</Cite> and applies an urban heat island decay gradient following <Cite>Oke (1973)</Cite> for population-based UHI scaling and <Cite>Oke (1982)</Cite> for canyon geometry and energetic basis away from dense impervious cores.
          </Prose>
          <Prose>
            Canopy and cool-roof sliders are dynamically constrained by local <Cite>WRI Aqueduct 4.0</Cite> water-stress signals and <Cite>GHS-UCDB R2024A</Cite> built-area and paintable-roof fractions (<Cite>C40 Cities 2021</Cite>; <Cite>Levinson LBNL 2018</Cite>). Simulated cooling is biome-adjusted, city-scale area-averaged cooling—not street-level shade or land-surface temperature (LST); the response is calibrated by <Cite>Köppen-Geiger climate classification</Cite> (<Cite>Bowler et al. 2010</Cite>; <Cite>Santamouris 2015</Cite>).
          </Prose>

          {/* 06 Historical Backtests */}
          <SectionHead id="backtests" num="06" title="Historical Backtests" />
          <Prose>
            The table below reports <Cite>both</Cite> the unsaturated acute benchmark formula (Gasparrini β + OP-CVI without the 6°C saturation asymptote or 35% AF cap) and the <Cite>production saturated model</Cite> live in OpenPlanet (<code className="text-[12.5px]">scripts/backtest_production_model.py</code> → <code className="text-[12.5px]">docs/production_backtest_report.json</code>). Summary metrics across all 5 events: <Cite>Unsaturated acute</Cite> MAPE 40.7% / bias −36.7% / MAE 1,611.2 deaths (3/5 within 2×); <Cite>Production saturated</Cite> MAPE 58.3% / bias −58.3% / MAE 2,639.6 deaths (2/5 within 2×); <Cite>Science v2 (regime + HDI)</Cite> MAPE 60.6% / bias −60.6% / MAE 2,715.8 deaths (2/5 within 2×). The model should therefore be used strictly as a conservative relative screening tool, not a point predictor of acute heatwave mortality.
          </Prose>
          <div className="overflow-x-auto border border-white/[0.08] rounded-xl bg-[#0D1117] my-5">
            <table className="w-full text-left border-collapse min-w-[680px]">
              <thead>
                <tr className="border-b border-white/[0.08] bg-[#111620]">
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Historical Event</th>
                  <th className="py-3 px-3 font-sans text-[12px] font-semibold text-[#9AA5B4]">Duration</th>
                  <th className="py-3 px-3 font-sans text-[12px] font-semibold text-[#9AA5B4]">Observed</th>
                  <th className="py-3 px-3 font-sans text-[12px] font-semibold text-[#9AA5B4]">Unsaturated Acute</th>
                  <th className="py-3 px-3 font-sans text-[12px] font-semibold text-[#9AA5B4]">Production Saturated</th>
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Production Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {BACKTESTS.map((row) => (
                  <tr key={row.event} className="hover:bg-white/[0.02]">
                    <td className="py-3 px-4 font-sans text-[13.5px] font-medium text-[#F3F6FA]">
                      {row.event} <span className="text-[#8490A1] font-normal tabular-nums">({row.year})</span>
                    </td>
                    <td className="py-3 px-3 font-sans tabular-nums text-[13px] text-[#9AA5B4]">{row.duration}</td>
                    <td className="py-3 px-3 font-sans tabular-nums text-[13px] text-[#F3F6FA]">{row.observed}</td>
                    <td className="py-3 px-3 font-sans tabular-nums text-[13px] text-[#CBD5E1]">
                      {row.unsat}{' '}
                      <span className="text-[#8B95A5]">
                        ({row.unsatErr < 0 ? '−' : '+'}{Math.abs(row.unsatErr).toFixed(1)}%)
                      </span>
                    </td>
                    <td className="py-3 px-3 font-sans tabular-nums text-[13px] font-medium text-[#F3F6FA]">
                      {row.prod}{' '}
                      <span className={row.prodErr < -50 ? 'text-[#E89B3C]' : 'text-[#34B37E]'}>
                        ({row.prodErr < 0 ? '−' : '+'}{Math.abs(row.prodErr).toFixed(1)}%)
                      </span>
                    </td>
                    <td className={`py-3 px-4 font-sans text-[12.5px] font-medium ${
                      row.prodErr < -50 ? 'text-[#E89B3C]' : 'text-[#34B37E]'
                    }`}>
                      {backtestValidationStatus(row.prodErr)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Prose>
            All outputs remain research-grade scenario projections under SSP2-4.5 or SSP5-8.5 forcing—intended for transparent urban risk assessment and comparative planning rather than site-specific engineering or actuarial underwriting.
          </Prose>

          {/* 07 Open Standards & Licensing */}
          <SectionHead id="standards" num="07" title="Open Standards &amp; Licensing" />
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 mb-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-[13.5px] leading-relaxed text-[#CBD5E1]">
            <div>
              <h3 className="font-sans text-[13px] font-semibold text-white mb-1.5">
                Interoperability &amp; Data Licensing
              </h3>
              <ul className="space-y-1 text-[#9AA5B4] text-[13px]">
                <li>• <strong className="text-slate-200">Geospatial:</strong> WGS84 (EPSG:4326), RFC 7946 GeoJSON, Uber H3 (r7/r8/r9 adaptive)</li>
                <li>• <strong className="text-slate-200">Code &amp; Methodology:</strong> Open-source (MIT) / CC-BY-4.0 (non-commercial / research tier)</li>
                <li>• <strong className="text-slate-200">Upstream Data Terms:</strong> Open-Meteo free API is <strong className="text-slate-200">non-commercial</strong> (commercial use requires paid Open-Meteo API or self-hosted server); WHO GHO baseline schedules are <strong className="text-slate-200">CC BY-NC-SA 3.0 IGO</strong> (swap to UN WPP CC BY 3.0 IGO prior to commercial monetization); OpenStreetMap boundaries/exports are <strong className="text-slate-200">© OpenStreetMap contributors, ODbL 1.0</strong></li>
                <li>• <strong className="text-slate-200">Design &amp; Security:</strong> WCAG 2.1 AA contrast/keyboard, OWASP, Principles for Digital Development</li>
              </ul>
            </div>
            <div>
              <h3 className="font-sans text-[13px] font-semibold text-white mb-1.5">
                Responsible Use &amp; Scientific Boundaries
              </h3>
              <p className="text-[#9AA5B4] text-[13px] leading-relaxed">
                Designed for municipal planning, academic research, and climate journalism. Projections are scenario-conditional downscaled estimates (capped at 2050) and must not be used for real-time emergency dispatch, medical triage, or binding insurance underwriting.
              </p>
            </div>
          </div>

          {/* 08 References */}
          <SectionHead id="references" num="08" title="References" />
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 sm:px-6 divide-y divide-white/[0.08]">
            <Ref
              id="1"
              authors="Gasparrini, A. et al."
              year={2017}
              title="Projections of temperature-related excess mortality under climate change scenarios"
              journal="The Lancet Planetary Health"
              doi="10.1016/S2542-5196(17)30156-0"
            />
            <Ref
              id="2"
              authors="Burke, M., Davis, W.M., Diffenbaugh, N.S."
              year={2018}
              title="Large potential reduction in economic damages under UN mitigation targets"
              journal="Nature"
              doi="10.1038/s41586-018-0071-9"
            />
            <Ref
              id="3"
              authors="Dunne, J.P., Stouffer, R.J., John, J.G. (2013) · Kjellstrom, T. et al. (2018) · Parsons, L.A. et al. (2021)"
              year={2021}
              title="Shaded WBGT labor-capacity loss (0.7·Tw + 0.3·Ta) and sectoral cumulative normal work-capacity curves (Heavy/Moderate/Light)"
              journal="Nature Climate Change · Int. J. Biometeorology · Environ. Res. Lett."
            />
            <Ref
              id="4"
              authors="Stull, R."
              year={2011}
              title="Wet-Bulb Temperature from Relative Humidity and Air Temperature"
              journal="Journal of Applied Meteorology and Climatology"
              doi="10.1175/JAMC-D-11-0143.1"
            />
            <Ref
              id="5"
              authors="Sherwood, S.C., Huber, M."
              year={2010}
              title="An adaptability limit to climate change due to heat stress"
              journal="Proceedings of the National Academy of Sciences"
              doi="10.1073/pnas.0913352107"
            />
            <Ref
              id="6"
              authors="Bowler, D.E. et al."
              year={2010}
              title="Urban greening to cool towns and cities: A systematic review of the empirical evidence"
              journal="Landscape and Urban Planning"
              doi="10.1016/j.landurbplan.2010.05.006"
            />
            <Ref
              id="7"
              authors="Santamouris, M."
              year={2015}
              title="Regulating the damaged thermostat of cities — Status, impacts and mitigation challenges"
              journal="Energy and Buildings, Vol. 91, pp. 43–56"
              doi="10.1016/j.enbuild.2015.01.027"
            />
            <Ref
              id="8"
              authors="Hersbach, H. et al."
              year={2020}
              title="The ERA5 global reanalysis"
              journal="Quarterly Journal of the Royal Meteorological Society"
              doi="10.1002/qj.3803"
            />
            <Ref
              id="9"
              authors="Oke, T.R."
              year={1973}
              title="City size and the urban heat island"
              journal="Atmospheric Environment"
              doi="10.1016/0004-6981(73)90140-6"
            />
            <Ref
              id="10"
              authors="Oke, T.R."
              year={1982}
              title="The energetic basis of the urban heat island (canyon geometry & surface energy balance)"
              journal="Quarterly Journal of the Royal Meteorological Society, 108(455), 1–24"
              doi="10.1002/qj.49710845502"
            />
            <Ref
              id="11"
              authors="Dunne, J.P. et al."
              year={2013}
              title="Reductions in labour capacity from heat stress under climate warming"
              journal="Nature Climate Change"
              doi="10.1038/nclimate1827"
            />
            <Ref
              id="12"
              authors="Kjellstrom, T. et al."
              year={2018}
              title="Estimating population heat exposure and impacts on working people in conjunction with climate change"
              journal="International Journal of Biometeorology"
              doi="10.1007/s00484-017-1407-0"
            />
            <Ref
              id="13"
              authors="Parsons, L. A. et al."
              year={2021}
              title="Increased labor losses and decreased adaptation potential in a warmer world"
              journal="Nature Communications, 12(1), 7286"
              doi="10.1038/s41467-021-27328-y"
            />
            <Ref
              id="14"
              authors="C40 Cities Climate Leadership Group"
              year={2021}
              title="Urban Cooling & Cool Roofs Implementation Guide"
              journal="C40 Cities Technical Report (no DOI assigned)"
              url="https://www.c40knowledgehub.org/"
            />
            <Ref
              id="15"
              authors="Levinson, R. (Lawrence Berkeley National Laboratory)"
              year={2018}
              title="Cool Roofs and Urban Heat Island Mitigation Potential"
              journal="LBNL Heat Island Group Technical Report (no DOI assigned)"
              url="https://heatisland.lbl.gov/coolscience/cool-roofs"
            />
            <Ref
              id="16"
              authors="European Commission Joint Research Centre"
              year={2024}
              title="Global Human Settlement Layer Urban Centre Database (GHS-UCDB), R2024A"
              journal="EC JRC"
            />
            <Ref
              id="17"
              authors="Kuzma, S. et al."
              year={2023}
              title="Aqueduct 4.0: Updated decision-relevant global water risk indicators"
              journal="World Resources Institute"
            />
            <Ref
              id="18"
              authors="World Bank"
              year={2024}
              title="World Development Indicators (Nominal GDP, Crude Death Rate, Physicians per 1,000)"
              journal="World Bank Open Data"
            />
            <Ref
              id="19"
              authors="United Nations Department of Economic and Social Affairs"
              year={2022}
              title="World Population Prospects (UN WPP 2022)"
              journal="United Nations Population Division"
            />
            <Ref
              id="20"
              authors="World Health Organization"
              year={2023}
              title="Global Health Observatory: Healthcare Capacity & Baseline Mortality Schedules"
              journal="WHO"
            />
            <Ref
              id="21"
              authors="Zippenfenig, P."
              year={2023}
              title="Open-Meteo.com Weather API"
              journal="Zenodo (concept DOI; latest version 10.5281/zenodo.14582479)"
              doi="10.5281/zenodo.7970649"
            />
            <Ref
              id="22"
              authors="Vecellio, D.J. et al."
              year={2022}
              title="Evaluating the 35°C wet-bulb temperature adaptability threshold for young, healthy subjects (PSU HEAT Project)"
              journal="Journal of Applied Physiology, 132(2), 340–345"
              doi="10.1152/japplphysiol.00738.2021"
            />
            <Ref
              id="23"
              authors="Raymond, C., Matthews, T., Horton, R.M."
              year={2020}
              title="The emergence of heat and humidity too severe for human tolerance"
              journal="Science Advances, 6(19), eaaw1838"
              doi="10.1126/sciadv.aaw1838"
            />
          </div>

          {/* 09 Downstream Modules */}
          <SectionHead id="downstream" num="09" title="Downstream Modules" />
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 grid grid-cols-1 md:grid-cols-2 gap-4 text-[13px] leading-relaxed text-[#9AA5B4]">
            <div>
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                City GDP Downscaling (UCDB)
              </h3>
              <p>
                City-level GDP per capita derives from GHS-UCDB R2024A <code className="text-[#CBD5E1]">SC_GDP_SUM_2020</code> (PPP converted to nominal USD via World Bank ratios) divided by <code className="text-[#CBD5E1]">pop_2025</code>. Because the numerator reflects 2020 GDP and the denominator uses 2025 population, fast-growing cities may show modest downward per-capita dilution (<strong className="text-[#CBD5E1]">TODO(data)</strong>: align base years in v2.1 parquet rebuild).
              </p>
            </div>
            <div>
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                Adaptation ROI Engine
              </h3>
              <p>
                Evaluates a 30-year horizon defaulting to <strong className="text-[#CBD5E1]">0% discount rate (undiscounted nominal · annual × 30)</strong>, with optional <strong className="text-[#CBD5E1]">3% (PVF 19.60×)</strong> and <strong className="text-[#CBD5E1]">5% (PVF 15.37×)</strong> social discount rate toggles in the ROI Engine, against order-of-magnitude deployment costs: canopy at <strong className="text-[#CBD5E1]">~$2.50/person × 0.50 scaling (assumed)</strong> per 1% and reflective cool roofs at <strong className="text-[#CBD5E1]">~0.08% GDP × 0.30 scaling (assumed)</strong> per 1% roof area (C40 Cities 2021; Levinson LBNL 2018). Excludes canopy maturation ramp, maintenance costs, and area-based unit pricing (TODO(science)).
              </p>
            </div>
            <div>
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                Mortality Age Decomposition
              </h3>
              <p>
                Splits total heatwave-attributable deaths across Elderly (65+), Working Age (15–64), and Children (0–14) by weighting UN WPP population shares with log-GDP-interpolated WHO baseline mortality schedules (<Eq math="M_{0,a}" />) and physiological relative risk multipliers (<Eq math="RR" />: 1.8×, 1.0×, 1.2×), normalized to exact integer city totals.
              </p>
            </div>
            <div>
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                Grid Stress (ΔCDD)
              </h3>
              <p>
                Reports incremental cooling degree load relative to an 18°C comfort threshold (<Eq math="\max(0, T_{\text{mean}} - 18^\circ\text{C}) \times HW_{\text{days}}" />), expressed in °C·days as a heatwave-period proxy rather than full-year utility CDD totals.
              </p>
            </div>
            <div>
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                UTCI Heat-Stress Days (ERA5-HEAT)
              </h3>
              <p>
                Displays historical annual strong heat-stress days (<Eq math="\text{UTCI} > 32^\circ\text{C}" />) across 1970–2020 from Copernicus ERA5-HEAT (Di Napoli et al. 2020, DOI 10.24381/cds.553b7518) as independent thermal-comfort context alongside projected Tx5d/TXx.
              </p>
            </div>
            <div className="md:col-span-2 pt-2 border-t border-white/[0.06]">
              <h3 className="font-sans text-[13.5px] font-semibold text-[#F3F6FA] mb-1">
                Adaptation Caps (Physical Feasibility)
              </h3>
              <p>
                Canopy expansion and paintable cool-roof slider maximums are constrained per city using LCZ/built-fraction morphology and WRI Aqueduct 4.0 water-stress classes (canopy caps of <strong className="text-[#CBD5E1]">10% / 15% / 30%</strong> are UCDB class defaults, flagging high-irrigation canopy warnings where baseline water stress ≥ 3.0/5). Unconstrained cities fall back to default slider ranges (+50% canopy / +100% roof area).
              </p>
            </div>
          </div>
        </div>
      </div>
    </article>
  );
}
