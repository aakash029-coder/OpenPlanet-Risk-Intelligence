'use client';

import React from 'react';
import katex from 'katex';
import { ExcelExportFullButton, type ExcelExportData } from '@/components/ExcelExport';
import { useClimateData } from '@/context/ClimateDataContext';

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
}: {
  id: string;
  authors: string;
  year: number;
  title: string;
  journal: string;
  doi?: string;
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
      </div>
    </div>
  );
}

const TOC_ITEMS = [
  { id: 'sources', num: '01', label: 'Climate Data Sources' },
  { id: 'mortality', num: '02', label: 'Heat-Attributable Mortality' },
  { id: 'economics', num: '03', label: 'Economic Loss Model' },
  { id: 'wetbulb', num: '04', label: 'Wet-Bulb Thermodynamics' },
  { id: 'uhi-h3', num: '05', label: 'Urban Heat Island & H3' },
  { id: 'backtests', num: '06', label: 'Historical Backtests' },
  { id: 'standards', num: '07', label: 'Open Standards & Limitations' },
  { id: 'references', num: '08', label: 'References' },
] as const;

const BACKTESTS = [
  { event: 'Andhra Pradesh, India', year: '2015', duration: '12 days', residual: 9.8 },
  { event: 'England, United Kingdom', year: '2022', duration: '5 days', residual: -16.7 },
  { event: 'Moscow, Russia', year: '2010', duration: '44 days', residual: -28.3 },
  { event: 'Paris, France', year: '2003', duration: '9 days', residual: -73.4 },
  { event: 'Chicago, United States', year: '1995', duration: '5 days', residual: -75.1 },
] as const;

function backtestValidationStatus(residual: number): string {
  if (Math.abs(residual) <= 30) return 'Within ±30%';
  if (residual >= -50 && residual <= 100) return 'Within 2×';
  if (residual < -50) return 'Documented undershoot (acute shock)';
  return 'Outside stated thresholds';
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
  death_rate: 0,
  vulnerability: 0,
  canopy_pct: 0,
  albedo_pct: 0,
  attributable_deaths: 0,
  economic_decay_usd: 0,
  wbt_c: 0,
  cmip6_source: 'not_populated',
};

export default function MethodologyModule() {
  const { primaryData } = useClimateData();

  const proj =
    primaryData?.projections?.find((p) => p.year === 2050) ??
    primaryData?.projections?.[primaryData.projections.length - 1] ??
    null;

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
          heatwave_days: proj.heatwave_days,
          mean_temp_c: proj.peak_tx5d_c - 8,
          population: primaryData.population ?? 0,
          gdp_usd: primaryData.gdp_usd ?? 0,
          death_rate: 7.7,
          vulnerability: Number(proj.audit_trail?.mortality?.variables?.V ?? 1.0),
          canopy_pct: primaryData.canopy_offset_pct,
          albedo_pct: primaryData.albedo_offset_pct,
          attributable_deaths: proj.attributable_deaths,
          economic_decay_usd: proj.economic_decay_usd,
          wbt_c: proj.wbt_max_c ?? 0,
          cmip6_source: proj.source,
        }
      : DEMO_EXCEL;

  return (
    <article className="w-full max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-10 py-8 sm:py-12 lg:py-16 text-left">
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
                <span className="font-sans tabular-nums text-[11px] font-semibold text-[#6B7686]">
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
            Historical temperature baselines are derived from the Copernicus ERA5 reanalysis published by ECMWF (<Cite>Hersbach et al. 2020</Cite>), accessed via the Open-Meteo Historical Weather API. The 30-year Historical Climate Record tracks three non-overlapping observed decades (1995–2004, 2005–2014, and 2015–2024), while P95 heatwave exceedance thresholds anchor to the 1991–2020 WMO climatological reference period.
          </Prose>
          <Prose>
            Future climate forcing for SSP2-4.5 (moderate) and SSP5-8.5 (high emissions) is derived from two Open-Meteo CMIP6/HighResMIP models (<Cite>MRI-AGCM3-2-S</Cite> and <Cite>MPI-ESM1-2-XR</Cite>), with hemisphere-aware warm-season windows locked to latitude through 2050. Because only two models are paired, inter-model spread represents a dual-model delta rather than a full multi-model CMIP6 ensemble distribution.
          </Prose>
          <Prose>
            Urban footprints, morphology, built-area fractions, and population use the <Cite>EC JRC GHS-UCDB R2024A</Cite> dataset (11,117 urban centres). Baseline water stress and flood exposure are sourced from <Cite>WRI Aqueduct 4.0</Cite>.
          </Prose>
          <Prose>
            The engine tracks both the <Cite>annual peak daily maximum temperature (Peak TXx)</Cite> for acute heat-extremes and the <Cite>5-day consecutive daily maximum temperature mean (Tx5d)</Cite> at 0.25° spatial resolution for sustained multi-day stress, alongside co-occurring relative humidity (<Cite>relative_humidity_2m_mean</Cite>).
          </Prose>
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 sm:p-5 mt-5">
            <p className="font-sans text-[13px] font-semibold text-[#F3F6FA] mb-1.5">
              Ensemble Scope &amp; Architecture
            </p>
            <p className="font-sans text-[13.5px] leading-relaxed text-[#9AA5B4]">
              OpenPlanet runs a paired high-resolution CMIP6 core optimized for low-latency city bias correction and quantile delta mapping against ERA5 reanalysis grids. All elevation metadata and coarse coastal grid biases are normalized prior to downstream health and economic computation.
            </p>
          </div>

          {/* 02 Heat-Attributable Mortality */}
          <SectionHead id="mortality" num="02" title="Heat-Attributable Mortality" />
          <Prose>
            Heat-attributable mortality follows the multi-country epidemiological dose-response framework of <Cite>Gasparrini et al. (2017, The Lancet Planetary Health)</Cite>, pooling 451 locations across 23 countries to quantify heat-related excess risk above the local Minimum Mortality Temperature and P95 threshold.
          </Prose>
          <Prose>
            Relative risk <Eq math="RR" /> scales exponentially across the saturating effective temperature excess <Eq math="\Delta T_{\text{eff}}" /> above the local historical P95 threshold:
          </Prose>
          <Eq display math="RR = e^{\,\beta \cdot \Delta T_{\text{eff}}}, \qquad \beta = 0.0801" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="\beta" desc="Pooled/calibrated effective heat dose-response slope parameterized from Gasparrini et al. (2017) (not a single universal constant)" />
            <Def sym="\Delta T_{\text{eff}}" desc="Saturating excess above local P95 threshold (6°C asymptote — calibrated model assumption, °C)" />
            <Def sym="RR" desc="Relative mortality risk per unit effective temperature excess" />
          </div>
          <Prose>
            The attributable fraction (<Cite>AF</Cite>) during exposed heatwave days is bounded cleanly below a calibrated asymptotic cap (<Cite>AF_cap = 35%</Cite>, calibrated model assumption):
          </Prose>
          <Eq display math="AF = \min\!\left(\frac{RR - 1}{RR},\; 0.35\right)" />
          <Prose>
            Total annual heat-attributable deaths combine urban exposed population, World Bank / UN WPP 2022 crude mortality rate, annual projected heatwave days, attributable fraction, and socioeconomic vulnerability:
          </Prose>
          <Eq display math="D = P \cdot \frac{r}{1000} \cdot \frac{h}{365} \cdot AF \cdot V" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="P" desc="Metropolitan urban agglomeration population (EC JRC GHS-UCDB R2024A)" />
            <Def sym="r" desc="Baseline crude death rate per 1,000 inhabitants (World Bank / UN WPP 2022)" />
            <Def sym="h" desc="Projected annual days exceeding historical P95 (CMIP6)" />
            <Def sym="AF" desc="Saturating heat attributable fraction (Gasparrini 2017)" />
            <Def sym="V" desc="Calibrated vulnerability multiplier: geometric mean (AC × Age × Health)^(1/3) × regime acclimatization × healthcare capacity (WHO / HDI)" />
          </div>
          <Prose>
            Uncertainty: mortality estimates carry a <Cite>±15% assumed uncertainty band</Cite>. The seasonal exposure slope captures multi-week heatwaves (12–44 days) accurately and systematically undershoots unacclimatized urban acute heat shocks ≤9 days (such as Paris 2003 and Chicago 1995), though England 2022 (5d) fell within −16.7%.
          </Prose>

          {/* 03 Economic Loss Model */}
          <SectionHead id="economics" num="03" title="Economic Loss Model" />
          <Prose>
            The live hybrid engine pairs <Cite>Burke et al. (2018)</Cite> annual GDP growth-rate impacts—mapped here as a reduced-form single-year level loss proxy—with acute labor-productivity losses estimated from shaded WBGT (<Cite>Dunne et al. 2013</Cite>; <Cite>Kjellstrom et al. 2018</Cite>; <Cite>Parsons et al. 2021</Cite>). Potential overlap between macroeconomic drag and labor-productivity loss is mitigated via the anti-double-counting blend <Eq math="\max(L_{\text{macro}}, L_{\text{acute}}) + 0.35\min(L_{\text{macro}}, L_{\text{acute}})" />.
          </Prose>
          <Eq display math="\frac{\Delta y}{y} = \hat{\beta}_1\,(T - T^*) + \hat{\beta}_2\,(T - T^*)^2" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="T^*" desc="Global macroeconomic optimum mean temperature ≈ 13°C (Burke et al. 2018)" />
            <Def sym="\hat\beta_1,\;\hat\beta_2" desc="Panel regression temperature-productivity coefficients (Burke et al. 2018)" />
          </div>
          <Prose>
            Income-linked air-conditioning shielding (<Cite>ac_max_shield</Cite>, <Cite>ac_midpoint_gdp</Cite>, and <Cite>0.65× / 0.50×</Cite> attenuation weights — calibrated model assumptions) attenuates both chronic macro and acute labor losses, while high-altitude cold hubs receive a bounded P95 heatwave disruption floor. Estimates carry a <Cite>±8% assumed uncertainty band</Cite>.
          </Prose>

          {/* 04 Wet-Bulb Thermodynamics */}
          <SectionHead id="wetbulb" num="04" title="Wet-Bulb Thermodynamics" />
          <Prose>
            Wet-bulb temperature (<Cite>WBT</Cite>) measures combined dry-bulb heat and atmospheric humidity stress using the empirical formulation of <Cite>Stull (2011, Journal of Applied Meteorology and Climatology)</Cite>:
          </Prose>
          <Eq display math="T_{WB} = T\arctan\!\bigl[0.151977\,(RH + 8.313659)^{1/2}\bigr] + \arctan(T + RH) - \arctan(RH - 1.676331) + 0.00391838\,RH^{\,3/2}\arctan(0.023101\,RH) - 4.686035" />
          <div className="my-4 bg-[#0D1117] border border-white/[0.08] rounded-xl px-4 py-2">
            <Def sym="T" desc="Projected daily peak dry-bulb temperature (°C)" />
            <Def sym="RH" desc="Climate-zone calibrated relative humidity (%)" />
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
            The event-level benchmark uses an unsaturated Gasparrini β + <Cite>OP-CVI</Cite> (OpenPlanet Climate Vulnerability Index, combining AC/wealth, age structure, and healthcare capacity factors) formula, distinct from the production seasonal mortality calculation. Three of five events meet the stated validation bands (all within ±30%, including England 2022 at −16.7%); the other two (Paris 2003 and Chicago 1995) are documented unacclimatized urban acute-shock undershoots (≤9 days) below −50%, outside the 2× band.
          </Prose>
          <div className="overflow-x-auto border border-white/[0.08] rounded-xl bg-[#0D1117] my-5">
            <table className="w-full text-left border-collapse min-w-[540px]">
              <thead>
                <tr className="border-b border-white/[0.08] bg-[#111620]">
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Historical Event</th>
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Year</th>
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Duration</th>
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Model Residual</th>
                  <th className="py-3 px-4 font-sans text-[12px] font-semibold text-[#9AA5B4]">Validation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {BACKTESTS.map((row) => (
                  <tr key={row.event} className="hover:bg-white/[0.02]">
                    <td className="py-3 px-4 font-sans text-[13.5px] font-medium text-[#F3F6FA]">{row.event}</td>
                    <td className="py-3 px-4 font-sans tabular-nums text-[13px] text-[#9AA5B4]">{row.year}</td>
                    <td className="py-3 px-4 font-sans tabular-nums text-[13px] text-[#9AA5B4]">{row.duration}</td>
                    <td className="py-3 px-4 font-sans tabular-nums text-[13px] font-medium text-[#CBD5E1]">
                      {row.residual < 0 ? '−' : '+'}{Math.abs(row.residual).toFixed(1)}%
                    </td>
                    <td className={`py-3 px-4 font-sans text-[13px] font-medium ${
                      row.residual < -50 ? 'text-[#E89B3C]' : 'text-[#34B37E]'
                    }`}>
                      {backtestValidationStatus(row.residual)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Prose>
            All outputs remain research-grade scenario projections under SSP2-4.5 or SSP5-8.5 forcing—intended for transparent urban risk assessment and comparative planning rather than site-specific engineering or actuarial underwriting.
          </Prose>

          {/* 07 Open Standards & Responsible Use */}
          <SectionHead id="standards" num="07" title="Open Standards &amp; Responsible Use" />
          <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-5 mb-5 grid grid-cols-1 sm:grid-cols-2 gap-4 text-[13.5px] leading-relaxed text-[#CBD5E1]">
            <div>
              <h3 className="font-sans text-[13px] font-semibold text-white mb-1.5">
                Interoperability &amp; Open Standards
              </h3>
              <ul className="space-y-1 text-[#9AA5B4] text-[13px]">
                <li>• <strong className="text-slate-200">Geospatial:</strong> WGS84 (EPSG:4326), RFC 7946 GeoJSON, Uber H3 (r7/r8/r9 adaptive)</li>
                <li>• <strong className="text-slate-200">Open Data Exports:</strong> CC-BY-4.0 JSON, RFC 4180 CSV, GeoJSON</li>
                <li>• <strong className="text-slate-200">Climate &amp; API:</strong> IPCC AR6 SSPs, CMIP6, ERA5, OpenAPI 3.0</li>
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
              authors="ILO"
              year={2019}
              title="Working on a Warmer Planet: The Impact of Heat Stress on Labour Productivity and Decent Work"
              journal="International Labour Organization"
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
              journal="Energy and Buildings"
              doi="10.1016/j.enbuild.2014.11.027"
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
              journal="Quarterly Journal of the Royal Meteorological Society"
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
              authors="Parsons, L.A. et al."
              year={2021}
              title="Increased labor losses and economic adaptation constraints under future humid heat extremes"
              journal="Earth's Future"
              doi="10.1029/2020EF001872"
            />
            <Ref
              id="14"
              authors="C40 Cities Climate Leadership Group"
              year={2021}
              title="Urban Cooling & Cool Roofs Implementation Guide"
              journal="C40 Cities Technical Report"
            />
            <Ref
              id="15"
              authors="Levinson, R. (Lawrence Berkeley National Laboratory)"
              year={2018}
              title="Cool Roofs and Urban Heat Island Mitigation Potential"
              journal="LBNL Heat Island Group"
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
              title="Open-Meteo.com Weather & Climate API (ERA5 Historical & CMIP6 HighResMIP Feeds)"
              journal="Open-Meteo"
            />
          </div>
        </div>
      </div>
    </article>
  );
}
