'use client';

import React, { useEffect } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import dynamic from 'next/dynamic';
import { ArrowRight } from 'lucide-react';

const BELOW_FOLD_STYLE: React.CSSProperties = {
  contentVisibility: 'auto',
  containIntrinsicSize: '600px',
};

const PlanetaryGlobe = dynamic(() => import('./PlanetaryGlobe'), {
  ssr: false,
  loading: () => (
    <div
      className="relative w-[300px] h-[300px] md:w-[330px] md:h-[330px] lg:w-[400px] lg:h-[400px] xl:w-[440px] xl:h-[440px] rounded-full mx-auto shrink-0 border border-sky-400/15 overflow-hidden"
      style={{
        background:
          'radial-gradient(circle at 38% 34%, rgba(56, 118, 189, 0.28) 0%, rgba(16, 28, 48, 0.85) 58%, rgba(7, 9, 13, 0.96) 100%)',
        boxShadow: 'inset -24px -18px 60px rgba(0, 0, 0, 0.65), 0 0 60px rgba(56, 128, 224, 0.14)',
      }}
      aria-hidden="true"
    />
  ),
});

const TELEMETRY_STRIP = [
  {
    value: '0.25° ERA5',
    detail: '2011–2020 Copernicus ERA5 baseline (1995–2024 decadal context)',
  },
  {
    value: '12-Model CMIP6 v2.0',
    detail: 'NEX-GDDP-CMIP6 v2.0 offline cube (native SSP2-4.5 / SSP5-8.5; 7-model fallback)',
  },
  {
    value: 'Adaptive H3 (r7–r9)',
    detail: '11,117 GHS-UCDB R2024A footprints + WorldCover 10 m water masking',
  },
  {
    value: '54.3% LOOCV MAPE',
    detail: '20-event all-cause mortality backtest (54.0% MdAPE · 9/20 within 2×)',
  },
] as const;

const PIPELINE_STEPS = [
  {
    num: '01',
    title: 'Reanalysis Baseline',
    body: 'Copernicus ERA5 (2011–2020) daily maximum temperature, dewpoint humidity, DEM elevation, and Köppen-Geiger climate classification anchored to each city coordinate.',
  },
  {
    num: '02',
    title: '12-Model Ensemble & Satellite EO',
    body: '12-model NASA NEX-GDDP-CMIP6 v2.0 offline cube (native SSP2-4.5/5-8.5, P10–P90 spread; 7-model HighResMIP live fallback for >25 km, >2050, or SSP1-2.6) mapped onto 11,117 offline EC JRC GHS-UCDB R2024A footprints with ESA WorldCover 10 m water masking, adaptive H3 grids (r7–r9), and an optional live NASA/USGS Landsat 8 & 9 (100 m LST) toggle.',
  },
  {
    num: '03',
    title: 'Auditable Impact Physics & PDF Dossiers',
    body: 'LOOCV-calibrated Gasparrini (2017) mortality (S = ∞, AF_max = 0.65), Burke (2018) / WBGT labor models, and Stull (2011) wet-bulb physics — exportable as Excel workbooks or 12-page auditable PDF dossiers.',
  },
] as const;

const MOBILE_STACK_LAYERS = [
  {
    tier: 'L4',
    title: 'Gasparrini 2017 · Burke & WBGT Impact Layer',
    accent: 'border-[#E05252]/45 text-[#E05252]',
  },
  {
    tier: 'L3',
    title: 'GHS-UCDB R2024A + WorldCover 10 m + H3 (r7–r9)',
    accent: 'border-[#E89B3C]/45 text-[#E89B3C]',
  },
  {
    tier: 'L2',
    title: '12-Model NEX-GDDP-CMIP6 v2.0 (7-Model Fallback)',
    accent: 'border-[#4B9CD3]/45 text-[#4B9CD3]',
  },
  {
    tier: 'L1',
    title: 'Copernicus ERA5 (2011–2020) + Landsat 8/9 LST',
    accent: 'border-white/[0.18] text-[#9AA5B4]',
  },
] as const;

const BACKTEST_EVENTS = [
  {
    event: 'Andhra Pradesh, India',
    year: '2015',
    duration: '12d sustained',
    observed: '4,620',
    modeled: '4,416',
    unsat: '5,075 (+9.8%)',
    error: '−4.4%',
    tone: 'positive' as const,
  },
  {
    event: 'England, UK',
    year: '2022',
    duration: '5d event',
    observed: '3,271',
    modeled: '2,591',
    unsat: '2,725 (−16.7%)',
    error: '−20.8%',
    tone: 'amber' as const,
  },
  {
    event: 'Moscow, Russia',
    year: '2010',
    duration: '44d blocking dome',
    observed: '11,300',
    modeled: '8,374',
    unsat: '8,104 (−28.3%)',
    error: '−25.9%',
    tone: 'critical' as const,
  },
  {
    event: 'Paris, France',
    year: '2003',
    duration: '9d acute shock',
    observed: '4,500',
    modeled: '1,123',
    unsat: '1,196 (−73.4%)',
    error: '−75.0%',
    tone: 'critical' as const,
  },
  {
    event: 'Chicago, USA',
    year: '1995',
    duration: '5d acute shock',
    observed: '739',
    modeled: '181',
    unsat: '184 (−75.1%)',
    error: '−75.5%',
    tone: 'critical' as const,
  },
];

export default function LandingPage() {
  // Non-blocking idle warm ping so navigating to /dashboard hits a warm backend
  useEffect(() => {
    const ping = () => {
      void fetch('/api/engine?endpoint=/health', { method: 'GET', cache: 'no-store' }).catch(() => {});
    };
    const idleWin = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    const id = idleWin.requestIdleCallback
      ? idleWin.requestIdleCallback(ping, { timeout: 1500 })
      : window.setTimeout(ping, 600);
    return () => {
      if (idleWin.cancelIdleCallback) idleWin.cancelIdleCallback(id);
      else window.clearTimeout(id);
    };
  }, []);
  // Fire-and-forget session-scoped warm-up ping so the climate engine wakes up before Analyze City
  useEffect(() => {
    try {
      if (sessionStorage.getItem('op_engine_warmed')) return;
      sessionStorage.setItem('op_engine_warmed', '1');
      void fetch('/api/engine?endpoint=/health', { method: 'GET' }).catch(() => {});
    } catch {
      /* sessionStorage unavailable */
    }
  }, []);

  return (
    <div className="w-full bg-[#07090D] text-[#F3F6FA]">
      {/* ── HERO SECTION (Calibrated satellite map strictly inside hero + multi-stop directional scrim) ── */}
      <section className="relative overflow-hidden border-b border-white/[0.08] bg-[#07090D]">
        <Image
          src="/satellite-map.jpeg"
          alt=""
          aria-hidden="true"
          fill
          priority
          quality={75}
          sizes="100vw"
          className="object-cover object-center opacity-[0.42] contrast-[1.15] brightness-[0.85] saturate-[1.05] pointer-events-none select-none"
        />
        {/* Left-side editorial reading protection scrim */}
        <div
          aria-hidden="true"
          className="absolute inset-0 pointer-events-none"
          style={{
            background:
              'linear-gradient(90deg, rgba(7,9,13,0.88) 0%, rgba(7,9,13,0.60) 48%, rgba(7,9,13,0.34) 100%)',
          }}
        />
        {/* Seamless bottom fade into #07090D sections below */}
        <div
          aria-hidden="true"
          className="absolute inset-0 pointer-events-none"
          style={{
            background:
              'linear-gradient(180deg, rgba(7,9,13,0.28) 0%, transparent 25%, transparent 72%, #07090D 100%)',
          }}
        />

        <div className="relative z-10 w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-16 md:py-14 lg:py-10 min-h-[420px] md:min-h-[540px] lg:min-h-[calc(100vh-56px)] flex flex-col justify-center">
          <div className="w-full grid grid-cols-1 md:grid-cols-12 items-center gap-5 sm:gap-7 md:gap-8 lg:gap-12">
            {/* Left column — Clean Editorial Narrative + Two CTAs */}
            <div className="md:col-span-7 flex flex-col gap-3.5 sm:gap-4 md:gap-5 order-1">
              <h1
                className="font-serif font-medium tracking-[-0.02em] leading-[1.06] text-[#F3F6FA]"
                style={{ fontSize: 'clamp(2rem, 4.8vw, 3.75rem)' }}
              >
                Auditable heat risk for 11,117 verified global urban centres.
              </h1>

              <p
                className="font-sans leading-[1.58] text-[#CBD5E1] max-w-xl"
                style={{ fontSize: 'clamp(0.9rem, 3.6vw, 1.03rem)' }}
              >
                OpenPlanet v2.4 combines Copernicus ERA5 (2011–2020), the 12-model
                NEX-GDDP-CMIP6 v2.0 offline cube (native SSP2-4.5/5-8.5; 7-model fallback), ESA WorldCover 10 m,
                and an optional NASA/USGS Landsat 8 &amp; 9 (100 m LST) overlay—plus
                12-page auditable PDF dossiers.
              </p>

              {/* Two clean CTAs side-by-side */}
              <div className="grid grid-cols-2 sm:inline-flex items-center gap-2.5 sm:gap-3 pt-0.5">
                <Link
                  href="/dashboard"
                  prefetch={true}
                  className="h-11 px-3 sm:px-6 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans font-semibold text-[13px] sm:text-sm inline-flex items-center justify-center gap-1.5 sm:gap-2 whitespace-nowrap transition-colors"
                >
                  <span>Analyze City</span>
                  <ArrowRight size={15} />
                </Link>
                <Link
                  href="/methodology"
                  className="h-11 px-3 sm:px-5 rounded-md border border-white/[0.16] bg-[#0D1117]/80 hover:bg-[#131922] hover:border-white/[0.28] text-[#F3F6FA] font-sans font-medium text-[13px] sm:text-sm inline-flex items-center justify-center whitespace-nowrap transition-colors"
                >
                  Read Methodology
                </Link>
              </div>
            </div>

            {/* Right column — Pure Auto-Rotating Astronomical 3D Earth Sphere (hidden on mobile screens) */}
            <div className="hidden md:flex md:col-span-5 order-2 items-center justify-center pointer-events-none select-none">
              <PlanetaryGlobe />
            </div>
          </div>
        </div>
      </section>

      {/* ── BAND 1: LIVE GLOBAL TELEMETRY STRIP (Solid #07090D / #0D1117 surface) ── */}
      <section
        aria-label="Global climate data telemetry"
        className="border-b border-white/[0.08] bg-[#0D1117]/60"
      >
        <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-2 lg:grid-cols-4">
          {TELEMETRY_STRIP.map((item, idx) => (
            <div
              key={item.value}
              className={[
                'py-5 lg:py-6 border-white/[0.08]',
                idx >= 2 ? 'border-t lg:border-t-0' : '',
                idx % 2 === 1 ? 'border-l pl-4 pr-1 sm:pl-5' : 'pr-3 sm:pr-4',
                idx > 0 ? 'lg:border-l lg:px-6' : 'lg:pl-0 lg:pr-6',
                idx === 3 ? 'lg:pr-0' : '',
              ].join(' ')}
            >
              <p
                className="font-sans tabular-nums font-semibold text-[#F3F6FA] tracking-tight"
                style={{ fontSize: 'clamp(1.08rem, 3.8vw, 1.35rem)' }}
              >
                {item.value}
              </p>
              <p className="font-sans text-[12px] sm:text-[12.5px] leading-snug text-[#9AA5B4] mt-1">
                {item.detail}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* ── BAND 2: HOW OPENPLANET WORKS + MULTI-LAYER RISK STACK DIAGRAM ── */}
      <section className="border-b border-white/[0.08] bg-[#07090D]" style={BELOW_FOLD_STYLE}>
        <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-14 md:py-20 grid grid-cols-1 lg:grid-cols-[1.05fr_0.95fr] items-center gap-8 sm:gap-10 lg:gap-14">
          <div>
            <h2
              className="font-serif font-medium tracking-[-0.015em] leading-[1.12] text-[#F3F6FA]"
              style={{ fontSize: 'clamp(1.6rem, 4.2vw, 2.45rem)' }}
            >
              From raw reanalysis grids to city-block heat exposure.
            </h2>

            <div className="mt-7 sm:mt-8 space-y-5 sm:space-y-6">
              {PIPELINE_STEPS.map((step) => (
                <div
                  key={step.num}
                  className="flex items-start gap-3.5 sm:gap-4 pb-5 border-b border-white/[0.06] last:border-b-0 last:pb-0"
                >
                  <span className="font-sans tabular-nums text-[13px] font-semibold text-[#E89B3C] pt-0.5 shrink-0">
                    {step.num}
                  </span>
                  <div>
                    <h3 className="font-sans text-[15px] font-semibold text-[#F3F6FA]">
                      {step.title}
                    </h3>
                    <p className="font-sans text-[13.5px] leading-relaxed text-[#9AA5B4] mt-1">
                      {step.body}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Multi-Layer Spatial Risk Stack Diagram */}
          <div className="rounded-lg border border-white/[0.08] bg-[#0D1117] p-4 sm:p-6">
            <div className="flex items-center justify-between gap-2 mb-4">
              <span className="font-sans text-[12px] font-semibold text-[#F3F6FA]">
                Multi-Layer Spatial Risk Stack
              </span>
              <span className="font-sans tabular-nums text-[11px] text-[#8490A1] shrink-0">
                WGS84 · EPSG:4326
              </span>
            </div>

            {/* Crisp stacked 4-tier architecture on mobile phones (< sm) */}
            <div className="block sm:hidden space-y-2.5" role="img" aria-label="Four-layer spatial risk stack from ERA5 reanalysis to epidemiological impacts">
              {MOBILE_STACK_LAYERS.map((layer) => (
                <div
                  key={layer.tier}
                  className={`rounded-md border bg-[#131922] px-3.5 py-2.5 flex items-center gap-3 ${layer.accent.split(' ')[0]}`}
                >
                  <span className={`font-sans tabular-nums text-[12px] font-semibold shrink-0 ${layer.accent.split(' ')[1]}`}>
                    {layer.tier}
                  </span>
                  <span className="font-sans text-[12.5px] font-medium text-[#F3F6FA] leading-snug">
                    {layer.title}
                  </span>
                </div>
              ))}
            </div>

            {/* Classic trapezoid SVG diagram on sm+ viewports */}
            <svg
              viewBox="0 0 460 310"
              className="hidden sm:block w-full h-auto"
              role="img"
              aria-label="Schematic of OpenPlanet climate layers from ERA5 reanalysis and CMIP6 downscaling to OpenStreetMap H3 hexagons and epidemiological impact models"
            >
              <defs>
                <linearGradient id="layerWarm" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0%" stopColor="#4B9CD3" stopOpacity="0.24" />
                  <stop offset="55%" stopColor="#E89B3C" stopOpacity="0.22" />
                  <stop offset="100%" stopColor="#E05252" stopOpacity="0.28" />
                </linearGradient>
              </defs>

              <line x1="36" y1="32" x2="36" y2="278" stroke="rgba(255,255,255,0.14)" strokeDasharray="3 3" />

              <polygon points="105,34 395,34 425,74 75,74" fill="#131922" stroke="rgba(224,82,82,0.55)" strokeWidth="1.2" />
              <text x="250" y="57" textAnchor="middle" fill="#F3F6FA" fontSize="12" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                Gasparrini 2017 · Burke &amp; ILO Impact Layer
              </text>
              <text x="16" y="58" fill="#E05252" fontSize="10" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                L4
              </text>

              <polygon points="105,104 395,104 425,144 75,144" fill="#131922" stroke="rgba(232,155,60,0.55)" strokeWidth="1.2" />
              <text x="250" y="127" textAnchor="middle" fill="#F3F6FA" fontSize="12" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                GHS-UCDB R2024A + Adaptive H3 UHI Hexagons
              </text>
              <text x="16" y="128" fill="#E89B3C" fontSize="10" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                L3
              </text>

              <polygon points="105,174 395,174 425,214 75,214" fill="url(#layerWarm)" stroke="rgba(75,156,211,0.55)" strokeWidth="1.2" />
              <text x="250" y="197" textAnchor="middle" fill="#F3F6FA" fontSize="12" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                CMIP6 SSP2-4.5 / SSP5-8.5 Quantile Deltas
              </text>
              <text x="16" y="198" fill="#4B9CD3" fontSize="10" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                L2
              </text>

              <polygon points="105,244 395,244 425,284 75,284" fill="#0B111A" stroke="rgba(255,255,255,0.22)" strokeWidth="1.2" />
              <text x="250" y="267" textAnchor="middle" fill="#CBD5E1" fontSize="12" fontFamily="IBM Plex Sans, sans-serif" fontWeight="500">
                Copernicus ERA5 (0.25°) + DEM Elevation
              </text>
              <text x="16" y="268" fill="#9AA5B4" fontSize="10" fontFamily="IBM Plex Sans, sans-serif" fontWeight="600">
                L1
              </text>

              <path d="M250 244V216 M250 174V146 M250 104V76" stroke="rgba(243,246,250,0.35)" strokeWidth="1.2" strokeDasharray="2 2" />
            </svg>

            <p className="font-sans text-[12px] leading-relaxed text-[#9AA5B4] mt-3 pt-3 border-t border-white/[0.06]">
              Every upstream reanalysis variable, downscaling factor, and boundary source renders inspectably via in-app derivation modals.
            </p>
          </div>
        </div>
      </section>

      {/* ── BAND 3: ABOUT OPENPLANET / GLOBAL MISSION + ORBITAL VISUAL ── */}
      <section className="border-b border-white/[0.08] bg-[#07090D]" style={BELOW_FOLD_STYLE}>
        <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-16 lg:py-24 grid grid-cols-1 lg:grid-cols-[0.95fr_1.05fr] items-center gap-8 sm:gap-10 lg:gap-14">
          {/* Left Column: Direct Edge-CDN WebP Orbital Visual (zero blur stall) */}
          <div className="rounded-xl border border-white/[0.08] overflow-hidden bg-[#0B0F15] shadow-2xl flex flex-col">
            <div className="relative overflow-hidden aspect-[4/3] w-full bg-[#0B0F15]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/earth-orbital-pipeline.webp"
                alt="Global Earth orbital observation coverage spanning climate biomes"
                width={960}
                height={720}
                loading="eager"
                decoding="async"
                fetchPriority="high"
                className="w-full h-full object-cover object-center scale-[1.06] block"
              />
            </div>
            <div className="px-4 py-3.5 border-t border-white/[0.08] bg-[#0D1117]">
              <p className="font-sans text-[12.5px] leading-snug text-[#9AA5B4]">
                Global orbital coverage — ERA5 (2011–2020) and 12-model NEX-GDDP-CMIP6 v2.0 (7-model HighResMIP fallback) downscaled onto 11,117 GHS-UCDB R2024A urban footprints with ESA WorldCover 10 m water masking.
              </p>
            </div>
          </div>

          {/* Right Column: Honest Editorial Copy About OpenPlanet */}
          <div className="flex flex-col gap-5">
            <div>
              <h2
                className="font-serif font-medium text-white leading-tight tracking-[-0.015em]"
                style={{ fontSize: 'clamp(1.6rem, 5.2vw, 2.4rem)' }}
              >
                Climate risk intelligence shouldn&apos;t live behind a paywall or a black box.
              </h2>
            </div>

            <div className="space-y-4 font-sans text-[14.5px] sm:text-[15px] leading-[1.72] text-slate-300">
              <p>
                OpenPlanet is an open-source, edge-computed physical climate risk engine built so urban planners, public health researchers, journalists, and citizens can inspect localized heat exposure across 11,117 verified global urban centres (EC JRC GHS-UCDB R2024A + World Bank WDI Nominal USD)—from dense mega-cities to small coastal municipalities—without institutional subscriptions or proprietary opaque scores.
              </p>
              <p>
                Every projection runs against the 12-model NASA NEX-GDDP-CMIP6 v2.0 offline cube anchored to Copernicus ERA5 (with live 7-model HighResMIP fallback for out-of-cube coordinates, &gt;2050, or SSP1-2.6), adapts dynamically to each city&apos;s latitude, elevation, and Köppen climate biome, and exposes its exact epidemiological and economic derivations right inside the interface.
              </p>
            </div>

            {/* Compact 3-item honest fact strip */}
            <div className="border-t border-white/[0.08] pt-5 grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <p className="font-sans tabular-nums text-[14px] font-semibold text-[#F3F6FA]">
                  100% Open Formulas
                </p>
                <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-0.5">
                  Every equation auditable in-app
                </p>
              </div>
              <div>
                <p className="font-sans tabular-nums text-[14px] font-semibold text-[#F3F6FA]">
                  Global Coverage
                </p>
                <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-0.5">
                  Any coordinate, all Köppen zones
                </p>
              </div>
              <div>
                <p className="font-sans tabular-nums text-[14px] font-semibold text-[#F3F6FA]">
                  Zero Accounts Required
                </p>
                <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-0.5">
                  Free public research access
                </p>
              </div>
            </div>

            {/* Subtle text links */}
            <div className="flex flex-wrap items-center gap-5 sm:gap-6 pt-1">
              <Link
                href="/discover"
                className="font-sans text-[13.5px] font-medium text-[#CBD5E1] hover:text-white inline-flex items-center gap-1.5 transition-colors"
              >
                <span>Explore Discover Directory</span>
                <span aria-hidden="true">→</span>
              </Link>
              <Link
                href="/about"
                className="font-sans text-[13.5px] font-medium text-[#9AA5B4] hover:text-white inline-flex items-center gap-1.5 transition-colors"
              >
                <span>About the Project</span>
                <span aria-hidden="true">→</span>
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* ── BAND 4: HONEST VALIDATION & SCIENTIFIC LIMITATIONS ── */}
      <section className="border-b border-white/[0.08] bg-[#0D1117]/40" style={BELOW_FOLD_STYLE}>
        <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-14 md:py-20">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 mb-8">
            <div className="max-w-2xl">
              <h2
                className="font-serif font-medium tracking-[-0.015em] leading-[1.12] text-[#F3F6FA]"
                style={{ fontSize: 'clamp(1.6rem, 4.2vw, 2.45rem)' }}
              >
                Validated on 20 historical heatwaves—limitations stated upfront.
              </h2>
              <p className="font-sans text-[14px] leading-relaxed text-[#9AA5B4] mt-2.5">
                Under the LOOCV-calibrated v2.4 production model (Gasparrini et al., 2017, β = 0.0801, S = ∞, AF_max = 0.65), the 20-event all-cause mortality backtest records out-of-sample <strong>54.3% MAPE / 54.0% MdAPE</strong> (9/20 within 2×; improving on the legacy S = 6°C / 35% cap at 60.4% MAPE). The cards below show a representative 5-event slice with honest residuals.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              <Link
                href="/methodology#backtests"
                className="px-4 py-2 rounded-md border border-white/[0.12] bg-[#0D1117] hover:bg-[#131922] font-sans text-[13px] font-medium text-[#F3F6FA] whitespace-nowrap transition-colors"
              >
                Inspect Backtests
              </Link>
              <a
                href="https://doi.org/10.5281/zenodo.19341384"
                target="_blank"
                rel="noopener noreferrer"
                className="px-4 py-2 rounded-md border border-white/[0.10] bg-transparent hover:bg-white/[0.04] font-sans tabular-nums text-[12px] text-[#CBD5E1] whitespace-nowrap transition-colors"
              >
                DOI 10.5281/zenodo.19341384
              </a>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
            {BACKTEST_EVENTS.map((ev) => (
              <div
                key={ev.event}
                className="rounded-md border border-white/[0.08] bg-[#0D1117] p-4 flex flex-col justify-between gap-3"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-sans tabular-nums text-[11px] text-[#8490A1]">
                      {ev.year}
                    </span>
                    <span
                      className={`font-sans tabular-nums text-[10.5px] font-medium px-1.5 py-0.5 rounded ${
                        ev.tone === 'positive'
                          ? 'bg-[#34B37E]/10 text-[#34B37E]'
                          : ev.tone === 'amber'
                          ? 'bg-[#E89B3C]/10 text-[#E89B3C]'
                          : 'bg-[#E05252]/10 text-[#E05252]'
                      }`}
                    >
                      {ev.error}
                    </span>
                  </div>
                  <h3 className="font-sans text-[14px] font-semibold text-[#F3F6FA] mt-2">
                    {ev.event}
                  </h3>
                  <p className="font-sans text-[12px] text-[#8490A1] mt-0.5">
                    {ev.duration}
                  </p>
                </div>

                <div className="pt-3 border-t border-white/[0.06] space-y-1 text-[12px]">
                  <div className="flex justify-between font-sans">
                    <span className="text-[#9AA5B4]">Observed</span>
                    <span className="font-sans tabular-nums font-medium text-[#F3F6FA]">
                      {ev.observed}
                    </span>
                  </div>
                  <div className="flex justify-between font-sans">
                    <span className="text-[#9AA5B4]">Production</span>
                    <span className="font-sans tabular-nums font-medium text-[#CBD5E1]">
                      {ev.modeled}
                    </span>
                  </div>
                  <div className="flex justify-between font-sans text-[11px]">
                    <span className="text-[#8490A1]">Unsat. acute</span>
                    <span className="font-sans tabular-nums text-[#8B95A5]">
                      {ev.unsat}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── BAND 5: INSTITUTIONAL OPEN ACCESS CTA STRIP ── */}
      <section className="bg-[#07090D]" style={BELOW_FOLD_STYLE}>
        <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 md:py-16 flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
          <div className="max-w-xl">
            <h2
              className="font-serif font-medium tracking-[-0.015em] text-[#F3F6FA]"
              style={{ fontSize: 'clamp(1.55rem, 4vw, 2rem)' }}
            >
              Open science for urban climate resilience.
            </h2>
            <p className="font-sans text-[14px] leading-relaxed text-[#9AA5B4] mt-1.5">
              Launch interactive projections for any global municipality, verify every coefficient in our methodology notes, or audit the full open-source physics engine.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-2.5 w-full lg:w-auto shrink-0">
            <Link
              href="/dashboard"
              prefetch={true}
              className="w-full sm:w-auto h-11 px-5 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans font-semibold text-[13px] inline-flex items-center justify-center gap-2 whitespace-nowrap transition-colors"
            >
              <span>Launch Dashboard</span>
              <ArrowRight size={14} />
            </Link>
            <Link
              href="/discover"
              className="w-full sm:w-auto h-11 px-4 rounded-md border border-white/[0.12] bg-[#0D1117] hover:bg-[#131922] font-sans font-medium text-[13px] text-[#F3F6FA] inline-flex items-center justify-center whitespace-nowrap transition-colors"
            >
              Explore Global Cities
            </Link>
            <a
              href="https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence"
              target="_blank"
              rel="noopener noreferrer"
              className="w-full sm:w-auto h-11 px-4 rounded-md border border-white/[0.08] font-sans font-medium text-[13px] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.16] inline-flex items-center justify-center whitespace-nowrap transition-colors"
            >
              Source Code
            </a>
          </div>
        </div>
      </section>
    </div>
  );
}
