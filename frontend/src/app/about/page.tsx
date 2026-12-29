import Link from 'next/link';

export default function AboutPage() {
  return (
    <div className="flex flex-col w-full min-h-screen font-sans bg-[#07090D] selection:bg-white/10">

      <div className="flex-grow w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 md:py-16 flex flex-col gap-10">

        {/* HERO INTRO */}
        <div className="w-full border-b border-white/[0.08] pb-8">
          <h1 className="font-serif text-3xl md:text-5xl font-medium text-[#F3F6FA] tracking-tight mb-3">
            About OpenPlanet
          </h1>
          <p className="font-sans text-base md:text-lg font-medium text-[#CBD5E1] mb-3">
            Translating planetary atmospheric physics into city-scale heat risk intelligence.
          </p>
          <p className="text-[14.5px] text-[#9AA5B4] max-w-2xl leading-relaxed">
            OpenPlanet v2.4 bridges Copernicus ERA5 (2011–2020), the 12-model NASA NEX-GDDP-CMIP6 v2.0 offline cube (native SSP2-4.5/5-8.5; 7-model HighResMIP live fallback), and peer-reviewed epidemiology across 11,117 offline EC JRC GHS-UCDB R2024A urban footprints with ESA WorldCover 10 m water masking, optional NASA/USGS Landsat 8 &amp; 9 (100 m LST), and 12-page auditable PDF dossiers.
          </p>
        </div>

        {/* 2x2 INSTITUTIONAL GRID */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 w-full">

          {/* CARD 1: The Core Problem */}
          <div className="lg:col-span-6 bg-[#0e1116] border border-[#1f2630] p-7 md:p-9 rounded-[4px] flex flex-col">
            <h3 className="text-xs font-sans font-semibold text-[#8b95a5] uppercase tracking-wider mb-3">The Core Problem</h3>
            <h4 className="font-serif text-2xl font-medium text-[#eef2f6] mb-5">The Spatial Data Gap</h4>
            <div className="text-sm text-slate-300 leading-relaxed space-y-4">
              <p>
                In 2021 and 2022, unprecedented Heat Domes across North America and Europe claimed tens of thousands of lives. In these tragedies, a systemic failure was exposed: the disaster was not a failure of weather forecasting; it was a failure of spatial data translation.
              </p>
              <p>
                National meteorological agencies accurately forecasted extreme temperatures days in advance. Yet, local governments and emergency responders were caught blind because they lacked localized data pinpointing which neighborhoods and dense urban heat islands would cross lethal physiological thresholds.
              </p>
              <p>
                OpenPlanet was engineered to ensure local decision-makers, educators, and planners have transparent neighborhood-scale risk telemetry.
              </p>
            </div>
          </div>

          {/* CARD 2: Our Philosophy */}
          <div className="lg:col-span-6 bg-[#0e1116] border border-[#1f2630] p-7 md:p-9 rounded-[4px] flex flex-col">
            <h3 className="text-xs font-sans font-semibold text-[#8b95a5] uppercase tracking-wider mb-3">Our Philosophy</h3>
            <h4 className="font-serif text-2xl font-medium text-[#eef2f6] mb-5">Thermal Risk & Survival</h4>
            <div className="text-sm text-slate-300 leading-relaxed space-y-4">
              <p>
                Honesty in engineering is our core principle. OpenPlanet does not model floods, sea-level rise, or hurricanes. We focus specifically on the deadliest, most under-reported climate threat: extreme heat and thermal vulnerability.
              </p>
              <p>
                While much climate analytics focuses on insuring structural real-estate assets, OpenPlanet prioritizes people over property.
              </p>
              <p>
                We center human survival, physiological wet-bulb thresholds, and labor-exposed heat stress with auditable open methodologies.
              </p>
            </div>
          </div>

          {/* CARD 3: The Architecture */}
          <div className="lg:col-span-6 bg-[#0e1116] border border-[#1f2630] p-7 md:p-9 rounded-[4px] flex flex-col">
            <h3 className="text-xs font-sans font-semibold text-[#8b95a5] uppercase tracking-wider mb-3">The Architecture</h3>
            <h4 className="font-serif text-2xl font-medium text-[#eef2f6] mb-5">Auditable & Transparent</h4>
            <p className="text-sm text-slate-300 leading-relaxed mb-6">
              Planetary climate models are traditionally heavy and opaque. We built a clean, inspectable pipeline:
            </p>
            <div className="space-y-5">
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Raw Atmospheric Reanalysis &amp; EO</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Copernicus ERA5 (2011–2020) and 12-model NEX-GDDP-CMIP6 v2.0 projections (7-model HighResMIP fallback) paired with ESA WorldCover 10 m water masking and an optional live NASA/USGS Landsat 8 &amp; 9 (100 m LST) diagnostic toggle.</span>
              </div>
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Hexagonal Spatial Normalization</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Adaptive Uber H3 hex grids (r7–r9) over 11,117 offline EC JRC GHS-UCDB R2024A urban footprints reveal intra-city heat gradients across every climate zone.</span>
              </div>
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Full Formula Auditability &amp; PDF Dossiers</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Every mortality, economic loss, and wet-bulb figure exposes live variables and peer-reviewed equations—exportable as Excel workbooks or 12-page auditable PDF dossiers.</span>
              </div>
            </div>
          </div>

          {/* CARD 4: The Genesis */}
          <div className="lg:col-span-6 bg-[#0e1116] border border-[#1f2630] p-7 md:p-9 rounded-[4px] flex flex-col">
            <h3 className="text-xs font-sans font-semibold text-[#8b95a5] uppercase tracking-wider mb-3">The Genesis</h3>
            <h4 className="font-serif text-2xl font-medium text-[#eef2f6] mb-5">Democratizing Survival Data</h4>
            <p className="text-sm text-slate-300 leading-relaxed mb-6">
              OpenPlanet was built to make city-scale heat-risk intelligence accessible to municipalities everywhere:
            </p>
            <div className="space-y-5">
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Solving Compute Asymmetry</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Equal precision for cities across the Global South and North without commercial licensing barriers.</span>
              </div>
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Dynamic Simulation</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Test localized canopy and reflective roof interventions against Köppen-calibrated biome models.</span>
              </div>
              <div className="border-l-2 border-[#2d3748] pl-4">
                <span className="text-sm font-semibold text-[#eef2f6] block mb-1">Actionable Adaptation</span>
                <span className="text-xs text-[#8b95a5] leading-relaxed">Transform CMIP6 climate projections into concrete evidence for heat action planning and public health preparedness.</span>
              </div>
            </div>
          </div>

        </div>

        {/* INSTITUTIONAL DIRECTORY & MAINTAINER */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 pt-2">
          <div className="lg:col-span-7 bg-[#0D1117] border border-white/[0.08] p-7 rounded-lg flex flex-col justify-between gap-5">
            <div>
              <h3 className="font-sans text-[12px] font-semibold uppercase tracking-wider text-[#9AA5B4] mb-2">
                Open Scientific Listings &amp; Publications
              </h3>
              <p className="font-sans text-[14px] text-[#CBD5E1] leading-relaxed">
                Methodological documentation and source repositories are archived openly for peer verification and municipal reuse.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <a
                href="https://doi.org/10.5281/zenodo.19341384"
                target="_blank"
                rel="noopener noreferrer"
                className="px-4 py-2 rounded-md border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] font-sans text-[13px] font-medium text-[#F3F6FA] transition-colors"
              >
                Zenodo Publication ↗
              </a>
              <a
                href="https://www.preventionweb.net/organization/openplanet-risk-intelligence"
                target="_blank"
                rel="noopener noreferrer"
                className="px-4 py-2 rounded-md border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] font-sans text-[13px] font-medium text-[#F3F6FA] transition-colors"
              >
                UNDRR PreventionWeb ↗
              </a>
              <a
                href="https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence"
                target="_blank"
                rel="noopener noreferrer"
                className="px-4 py-2 rounded-md border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] font-sans text-[13px] font-medium text-[#F3F6FA] transition-colors"
              >
                GitHub Source ↗
              </a>
            </div>
          </div>

          <div className="lg:col-span-5 bg-[#0D1117] border border-white/[0.08] p-7 rounded-lg flex flex-col justify-between gap-4">
            <div>
              <span className="font-sans text-[12px] font-semibold uppercase tracking-wider text-[#9AA5B4] block mb-2">
                Accountable Owner &amp; Steward
              </span>
              <h4 className="font-sans text-xl font-semibold text-[#F3F6FA]">Aakash Goswami</h4>
              <p className="font-sans text-[13px] text-[#9AA5B4] mt-0.5">
                Founder &amp; Maintainer · OpenPlanet Risk Intelligence
              </p>
              <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-2">
                Contact:{' '}
                <a href="mailto:aakash@openplanetrisk.com" className="text-[#4B9CD3] hover:underline">
                  aakash@openplanetrisk.com
                </a>{' '}
                · Code: MIT License · Outputs &amp; Docs: CC-BY-4.0
              </p>
            </div>

            <a
              href="https://in.linkedin.com/in/aakash-goswami-18b83531b"
              target="_blank"
              rel="noopener noreferrer"
              className="w-fit px-4 py-2.5 bg-[#F8FAFC] hover:bg-white text-[#07090D] rounded-md inline-flex items-center gap-2.5 font-sans text-[13px] font-semibold transition-colors"
            >
              <svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                <path d="M19 0h-14c-2.761 0-5 2.239-5 5v14c0 2.761 2.239 5 5 5h14c2.762 0 5-2.239 5-5v-14c0-2.761-2.238-5-5-5zm-11 19h-3v-11h3v11zm-1.5-12.268c-.966 0-1.75-.79-1.75-1.764s.784-1.764 1.75-1.764 1.75.79 1.75 1.764-.783 1.764-1.75 1.764zm13.5 12.268h-3v-5.604c0-3.368-4-3.113-4 0v5.604h-3v-11h3v1.765c1.396-2.586 7-2.777 7 2.476v6.759z" />
              </svg>
              Connect on LinkedIn
            </a>
          </div>
        </div>

        {/* UN SDG ALIGNMENT & RESPONSIBLE USE */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 bg-[#0D1117] border border-white/[0.08] p-7 rounded-lg space-y-3">
            <h3 className="font-sans text-[12px] font-semibold uppercase tracking-wider text-[#9AA5B4]">
              UN Sustainable Development Goals Alignment
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[13px] text-[#CBD5E1] leading-relaxed">
              <div className="p-3 rounded-md bg-[#111620] border border-white/[0.06]">
                <strong className="text-[#F3F6FA]">SDG 13.1 &amp; 13.3:</strong> Adaptive capacity, extreme heat screening, and open climate education through transparent, auditable formulas.
              </div>
              <div className="p-3 rounded-md bg-[#111620] border border-white/[0.06]">
                <strong className="text-[#F3F6FA]">SDG 11.b &amp; 3.d:</strong> Resilient municipal adaptation planning and public health early-risk awareness without vendor lock-in.
              </div>
            </div>
          </div>

          <div className="lg:col-span-5 bg-[#0D1117] border border-white/[0.08] p-7 rounded-lg space-y-2.5">
            <h3 className="font-sans text-[12px] font-semibold uppercase tracking-wider text-[#E89B3C]">
              Responsible Use &amp; Limitations
            </h3>
            <p className="font-sans text-[13px] text-[#CBD5E1] leading-relaxed">
              OpenPlanet v2.4 is an open research and macro-screening instrument—not a clinical alert system or certified insurance underwriting opinion. Validated on a 20-event all-cause LOOCV mortality backtest (54.3% MAPE / 54.0% MdAPE, S = ∞, AF_max = 0.65, 9/20 within 2×; short &lt;10-day shocks underestimate acute spikes).
            </p>
          </div>
        </div>

      </div>

    </div>
  );
}