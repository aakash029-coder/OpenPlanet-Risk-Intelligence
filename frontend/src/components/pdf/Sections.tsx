/**
 * pdf/Sections.tsx — Publication-grade 13-page A4 OpenPlanet City Climate Risk Dossier.
 *
 * Page breakdown:
 *   1  Cover (full-bleed dark navy #0B1220, H3 thermal map hero, active badges)
 *   2  Executive Summary, KPI Snapshot, Confidence Split & Contents
 *   3  City Profile & Evidence Coverage Matrix
 *   4  Historical Climate Fingerprint (1995–2024 & ERA5-HEAT UTCI)
 *   5  Future Projections & Dual-Scenario Pathway (SSP2-4.5 vs SSP5-8.5)
 *   6  Spatial Heat Risk Surface (2× H3 map capture + synced thermal legend)
 *   7  Extreme Heat, Wet-Bulb & 4-Tier Survivability Ladder
 *   8  Mortality Impact & Full-Precision Epidemiological Audit
 *   9  Economic Exposure & Labor Productivity Audit
 *  10  Adaptation Scenarios & 30-Year ROI Decision Brief (0%/3%/5%)
 *  11  Canonical Methodology (§01–§04)
 *  12  Canonical Methodology (§05–§06), Backtests & Parameters
 *  13  Upstream Datasets, Peer-Reviewed References & QR Reproducibility
 */

import type { ReactNode } from 'react';
import { Document, Page, View, Text, Image } from '@react-pdf/renderer';
import {
  s,
  COVER_BG,
  COVER_CARD,
  COVER_BORDER,
  NAVY,
  INK,
  BODY,
  MUTED,
  RULE,
  RULE_DARK,
  FILL,
  CRIMSON,
  AMBER,
  AMBER_SOFT,
  AMBER_BORDER,
  TEAL,
  TEAL_SOFT,
  TEAL_BORDER,
  SKY,
  SKY_SOFT,
  SKY_BORDER,
  CONTENT_W,
} from './styles';
import {
  BarChart,
  HistoricalErasChart,
  DualSspLineChart,
  WbtThresholdChart,
  EconomicBreakdownChart,
  ThermalLegendSvg,
  QrCodeSvg,
} from './Charts';
import {
  type ReportModel,
  type EvidenceTag,
  fmtInt,
  fmtTemp,
  fmtUsd,
  fmtUsdExact,
  fmtWbt,
  fmtCoord,
  sourceLabel,
} from '@/lib/reportData';
import {
  CANONICAL_METHODOLOGY_SECTIONS,
  MODEL_PARAMETERS,
  BACKTESTS,
  WBT_THRESHOLD_LADDER,
  UPSTREAM_DATASETS,
  PEER_REVIEWED_REFERENCES,
} from '@/lib/methodologyContent';

export interface ReportExtras {
  aiAnalysis?: Record<string, string> | null;
  historicalEras?: Record<
    string,
    { label?: string; peak_temp?: string; avg_mean_temp?: string }
  > | null;
}

const TOTAL_PAGES = 13;

// ── Shared chrome & small primitives ──────────────────────────────────────────

function PageHeader({ m, section }: { m: ReportModel; section: string }) {
  return (
    <View style={s.runHeader} fixed>
      <Text style={{ fontFamily: 'Helvetica-Bold', color: NAVY, letterSpacing: 0.5 }}>
        OPENPLANET · {m.shortCityName.toUpperCase()} ({m.ssp} · {m.focusYear})
      </Text>
      <Text style={{ color: MUTED }}>{section}</Text>
    </View>
  );
}

function PageFooter({ m, date }: { m: ReportModel; date: string }) {
  return (
    <View style={s.runFooter} fixed>
      <Text>
        {m.reportId} · {m.versions.engine} · Screening proxy only — not certified forecast or underwriting advice.
      </Text>
      <Text render={({ pageNumber, totalPages }) => `${date}  ·  Page ${pageNumber} of ${totalPages}`} />
    </View>
  );
}

function PageHeading({ eyebrow, title, lead }: { eyebrow: string; title: string; lead?: string }) {
  return (
    <View>
      <Text style={s.eyebrow}>{eyebrow}</Text>
      <Text style={s.pageTitle}>{title}</Text>
      {lead && <Text style={s.pageLead}>{lead}</Text>}
      <View style={s.hr} />
    </View>
  );
}

function KVRow({ k, v, mono, alt }: { k: string; v: string; mono?: boolean; alt?: boolean }) {
  return (
    <View style={alt ? s.tRowAlt : s.tRow}>
      <Text style={[s.td, { width: '43%', color: MUTED, fontFamily: 'Helvetica-Bold', fontSize: 7.1 }]}>{k}</Text>
      <Text style={[mono ? s.tdMono : s.td, { width: '57%' }]}>{v}</Text>
    </View>
  );
}

function tagPalette(tag: EvidenceTag): { bg: string; fg: string; bd: string } {
  switch (tag) {
    case 'City-Specific':
      return { bg: TEAL_SOFT, fg: TEAL, bd: TEAL_BORDER };
    case 'Modelled':
      return { bg: SKY_SOFT, fg: SKY, bd: SKY_BORDER };
    case 'National Proxy':
      return { bg: AMBER_SOFT, fg: AMBER, bd: AMBER_BORDER };
    default:
      return { bg: '#F1F5F9', fg: MUTED, bd: RULE_DARK };
  }
}

function fmtPct(v: number): string {
  if (!Number.isFinite(v)) return '0.0%';
  return `${v > 0 ? '+' : ''}${v.toFixed(1)}%`;
}

function titleCase(k: string): string {
  return k.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim();
}

// ── Main Document ─────────────────────────────────────────────────────────────

export function ClimateReport({
  m,
  mapImage,
  extras,
}: {
  m: ReportModel;
  mapImage?: string | null;
  extras?: ReportExtras;
}): ReactNode {
  const date = new Date(m.generatedAtISO).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
  const base = m.baselineScenario;
  const active = m.activeScenario;
  const maxF = m.maxFeasibleScenario;
  const dispScenario = active ?? base;

  const eraOrder = ['era1', 'era2', 'era3'];
  const eras = eraOrder
    .map((k) => extras?.historicalEras?.[k])
    .filter((e): e is NonNullable<typeof e> => Boolean(e && (e.peak_temp || e.avg_mean_temp)))
    .map((e, i) => {
      const pNum = e.peak_temp != null ? Number(e.peak_temp) : NaN;
      const mNum = e.avg_mean_temp != null ? Number(e.avg_mean_temp) : NaN;
      return {
        label: e.label ?? `Era ${i + 1}`,
        peak: Number.isFinite(pNum) ? pNum : null,
        mean: Number.isFinite(mNum) ? mNum : null,
      };
    });

  const aiEntries = extras?.aiAnalysis
    ? Object.entries(extras.aiAnalysis).filter(([, v]) => typeof v === 'string' && v.trim().length > 0)
    : [];

  const allYears = m.projections.map((p) => p.year);
  const compSspLabel = m.comparisonSsp ?? (m.ssp.includes('5-8.5') ? 'SSP2-4.5' : 'SSP5-8.5');
  const compMap = new Map(m.comparisonProjections.map((p) => [p.year, p]));
  const deepLink =
    m.deepLinkUrl ??
    `https://openplanetrisk.com/dashboard?city=${encodeURIComponent(m.cityName)}&lat=${m.lat.toFixed(4)}&lng=${m.lng.toFixed(4)}&year=${m.focusYear}&ssp=${encodeURIComponent(m.ssp)}&canopy=${m.activeCanopyPct}&albedo=${m.activeAlbedoPct}`;

  const confBg = m.confidence.tier === 'LOW_PROXY' ? AMBER_SOFT : SKY_SOFT;
  const confFg = m.confidence.tier === 'LOW_PROXY' ? AMBER : SKY;
  const confBd = m.confidence.tier === 'LOW_PROXY' ? AMBER_BORDER : SKY_BORDER;

  const methFirst = CANONICAL_METHODOLOGY_SECTIONS.slice(0, 4);
  const methSecond = CANONICAL_METHODOLOGY_SECTIONS.slice(4);

  return (
    <Document
      title={`OpenPlanet City Climate Risk Dossier — ${m.shortCityName} (${m.focusYear}, ${m.ssp})`}
      author="OpenPlanet Risk Intelligence"
      subject={`Physical climate risk dossier for ${m.cityName} under ${m.ssp} (${m.focusYear})`}
      creator="OpenPlanet Climate Engine"
    >
      {/* ══════════════════ PAGE 1: FULL-BLEED DARK COVER ══════════════════ */}
      <Page size="A4" style={s.coverPage}>
        <View style={s.coverInner}>
          <View>
            <View style={s.coverTopRow}>
              <View>
                <Text style={s.coverBrand}>OpenPlanet Risk Intelligence</Text>
                <Text style={s.coverBrandSub}>City Climate Risk Dossier · {TOTAL_PAGES}-Page Institutional Edition</Text>
              </View>
              <View style={{ alignItems: 'flex-end' }}>
                <Text style={{ fontFamily: 'Courier', fontSize: 7.4, color: '#94A3B8' }}>{m.reportId}</Text>
                <Text style={{ fontSize: 7, color: '#64748B', marginTop: 2 }}>Generated {date}</Text>
              </View>
            </View>

            <View style={s.coverBadgeRow}>
              <Text style={[s.coverPill, { backgroundColor: '#172554', borderColor: '#3B82F6', color: '#93C5FD' }]}>
                {m.ssp} · {m.focusYear}
              </Text>
              <Text
                style={[
                  s.coverPill,
                  m.isAdapted
                    ? { backgroundColor: '#042F2E', borderColor: '#14B8A6', color: '#5EEAD4' }
                    : { backgroundColor: '#1E293B', borderColor: '#475569', color: '#CBD5E1' },
                ]}
              >
                {m.isAdapted
                  ? `Adapted: +${m.activeCanopyPct}% Canopy · +${m.activeAlbedoPct}% Cool Roof (${m.presetName})`
                  : 'Unmitigated Baseline (0% / 0%)'}
              </Text>
              <Text style={[s.coverPill, { backgroundColor: '#1E293B', borderColor: '#475569', color: '#E2E8F0' }]}>
                Inputs: {m.confidence.inputDataQuality}
              </Text>
              <Text style={[s.coverPill, { backgroundColor: '#451A03', borderColor: '#D97706', color: '#FCD34D' }]}>
                Ensemble: {m.confidence.ensembleTier} ({m.confidence.nModels}-Model)
              </Text>
            </View>

            <Text style={{ fontSize: 7.6, letterSpacing: 1.6, color: '#2DD4BF', fontFamily: 'Helvetica-Bold', textTransform: 'uppercase', marginTop: 22 }}>
              Physical Climate Risk &amp; Urban Resilience Assessment
            </Text>
            <Text style={s.coverTitle}>{m.shortCityName}</Text>
            <Text style={s.coverCountry}>
              {m.countryName ?? 'Global Urban Centre'}
              {m.iso3 ? ` (${m.iso3})` : ''}  ·  {fmtCoord(m.lat, m.lng)}
              {m.koppenCode ? `  ·  Köppen ${m.koppenCode}` : ''}
            </Text>

            {/* Cover Hero: Captured H3 Thermal Map */}
            <View
              style={{
                marginTop: 20,
                backgroundColor: COVER_CARD,
                borderWidth: 0.75,
                borderColor: COVER_BORDER,
                borderRadius: 4,
                overflow: 'hidden',
                padding: 8,
              }}
            >
              {mapImage ? (
                <View>
                  {/* eslint-disable-next-line jsx-a11y/alt-text */}
                  <Image src={mapImage} style={{ width: '100%', height: 300, objectFit: 'cover', borderRadius: 2 }} />
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginTop: 6 }}>
                    <Text style={{ fontSize: 6.8, color: '#94A3B8' }}>
                      Active H3 thermal surface ({m.h3Resolution ? `r${m.h3Resolution}` : 'adaptive'} · {m.h3CellCount || 'grid'} cells · {m.colorScaleDomain[0].toFixed(1)}°C–{m.colorScaleDomain[1].toFixed(1)}°C)
                    </Text>
                    <Text style={{ fontSize: 6.8, color: '#5EEAD4', fontFamily: 'Helvetica-Bold' }}>
                      City-Scale Modelled Gradient (Not Street-Level LST)
                    </Text>
                  </View>
                </View>
              ) : (
                <View style={{ height: 260, justifyContent: 'center', alignItems: 'center', padding: 24 }}>
                  <Text style={{ fontSize: 10, color: '#CBD5E1', fontFamily: 'Helvetica-Bold' }}>
                    Spatial Map Capture Unavailable
                  </Text>
                  <Text style={{ fontSize: 7.8, color: '#64748B', marginTop: 4, textAlign: 'center' }}>
                    Interactive H3 thermal layer was not active in the WebGL buffer during PDF export.
                    All quantitative projections, dual-SSP charts, and audits are included verbatim.
                  </Text>
                </View>
              )}
            </View>

            {/* Cover KPI Strip */}
            <View style={{ flexDirection: 'row', gap: 8, marginTop: 14 }}>
              {[
                { label: `Peak TXx (${m.focusYear})`, val: fmtTemp(dispScenario?.peakTxx ?? null), sub: m.isAdapted && base ? `Base ${fmtTemp(base.peakTxx)}` : 'Annual daily max' },
                { label: 'Heatwave Days', val: `${fmtInt(dispScenario?.heatwaveDays ?? null)} d/yr`, sub: m.isAdapted && base ? `Base ${fmtInt(base.heatwaveDays)} d/yr` : '> ERA5 P95' },
                { label: 'Deaths / yr', val: fmtInt(dispScenario?.deaths ?? null), sub: m.isAdapted && active ? `Saved ${fmtInt(active.savedDeaths)}` : 'Assumed ±15% band' },
                { label: 'Direct Loss / yr', val: fmtUsd(dispScenario?.lossUsd ?? null), sub: m.isAdapted && active ? `Avoided ${fmtUsd(active.savedLossUsd)}` : 'Labor & macro only' },
              ].map((card) => (
                <View
                  key={card.label}
                  style={{
                    flex: 1,
                    backgroundColor: COVER_CARD,
                    borderWidth: 0.75,
                    borderColor: COVER_BORDER,
                    borderTopWidth: 2,
                    borderTopColor: m.isAdapted ? '#14B8A6' : '#E11D48',
                    borderRadius: 3,
                    padding: 8,
                  }}
                >
                  <Text style={{ fontSize: 6.2, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: 0.5, fontFamily: 'Helvetica-Bold' }}>
                    {card.label}
                  </Text>
                  <Text style={{ fontSize: 13.5, color: '#FFFFFF', fontFamily: 'Helvetica-Bold', marginTop: 3 }}>
                    {card.val}
                  </Text>
                  <Text style={{ fontSize: 6.3, color: '#64748B', marginTop: 2 }}>{card.sub}</Text>
                </View>
              ))}
            </View>
          </View>

          <View>
            <View style={s.coverMetaGrid}>
              <View style={s.coverMetaItem}>
                <Text style={s.coverMetaLabel}>Engine Version</Text>
                <Text style={s.coverMetaValue}>{m.versions.engine}</Text>
              </View>
              <View style={s.coverMetaItem}>
                <Text style={s.coverMetaLabel}>Dataset Baseline</Text>
                <Text style={s.coverMetaValue}>GHS-UCDB R2024A · ERA5</Text>
              </View>
              <View style={s.coverMetaItem}>
                <Text style={s.coverMetaLabel}>Climate Subset</Text>
                <Text style={s.coverMetaValue}>MRI-AGCM3-2-S / MPI-ESM1-2-XR</Text>
              </View>
              <View style={s.coverMetaItem}>
                <Text style={s.coverMetaLabel}>License Tier</Text>
                <Text style={s.coverMetaValue}>MIT / CC-BY-4.0 (NC API)</Text>
              </View>
            </View>
            <View style={{ backgroundColor: COVER_BG, marginTop: 8 }}>
              <Text style={{ fontSize: 6.4, color: '#64748B', lineHeight: 1.32 }}>
                OpenPlanet outputs are directional screening proxies derived from public climate reanalysis, paired CMIP6 HighResMIP projections, and peer-reviewed equations. They are not certified forecasts, engineering assessments, medical triage guidance, or insurance ratings.
              </Text>
            </View>
          </View>
        </View>
      </Page>

      {/* ══════════════════ PAGE 2: EXECUTIVE SUMMARY ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="01 · Executive Summary" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Executive Summary"
          title={`${m.shortCityName} — ${m.focusYear} Risk Snapshot`}
          lead={
            m.isAdapted
              ? `Active Dashboard adaptation: +${m.activeCanopyPct}% canopy and +${m.activeAlbedoPct}% cool roofs (${m.presetName} preset) delivering −${active?.coolingC.toFixed(2) ?? '0.00'}°C city-scale dry-bulb cooling.`
              : `Unmitigated baseline view (0% canopy, 0% cool roofs) under ${m.ssp} forcing relative to ERA5 2011–2020.`
          }
        />

        {/* Headline KPI Cards */}
        <View style={s.kpiRow}>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : CRIMSON }]}>
            <Text style={s.kpiLabel}>Peak TXx (Daily Max)</Text>
            <Text style={s.kpiValue}>{fmtTemp(dispScenario?.peakTxx ?? null)}</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && base ? `Base ${fmtTemp(base.peakTxx)} (Δ −${active?.coolingC.toFixed(1)}°C)` : `Tx5d mean: ${fmtTemp(base?.peakTx5d ?? null)}`}
            </Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : AMBER }]}>
            <Text style={s.kpiLabel}>Heatwave Days (&gt;P95)</Text>
            <Text style={s.kpiValue}>{fmtInt(dispScenario?.heatwaveDays ?? null)} d</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && base ? `Base ${fmtInt(base.heatwaveDays)} d · Assumed ±18%` : 'Assumed ±18% screening band'}
            </Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : CRIMSON }]}>
            <Text style={s.kpiLabel}>Attributable Deaths/yr</Text>
            <Text style={s.kpiValue}>{fmtInt(dispScenario?.deaths ?? null)}</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && active ? `Saved ${fmtInt(active.savedDeaths)} (${fmtPct(active.deathsPctChange)})` : `Assumed ±15%: ${base?.deathsRange ?? '—'}`}
            </Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : NAVY }]}>
            <Text style={s.kpiLabel}>Direct Labor &amp; Macro Loss</Text>
            <Text style={s.kpiValue}>{fmtUsd(dispScenario?.lossUsd ?? null)}</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && active ? `Avoided ${fmtUsd(active.savedLossUsd)} (${fmtPct(active.lossPctChange)})` : `Assumed ±8%: ${base?.econRange ?? '—'}`}
            </Text>
          </View>
        </View>

        {/* Separated Confidence Banner */}
        <View style={[s.callout, { backgroundColor: confBg, borderLeftColor: confFg, borderColor: confBd, borderWidth: 0.6 }]}>
          <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.4, color: confFg, textTransform: 'uppercase', letterSpacing: 0.4 }}>
            Two-Axis Confidence Disclosure · Not a Single &ldquo;HIGH&rdquo; Score
          </Text>
          <View style={{ flexDirection: 'row', gap: 12, marginTop: 4 }}>
            <View style={{ flex: 1 }}>
              <Text style={{ fontSize: 6.8, color: MUTED, fontFamily: 'Helvetica-Bold' }}>INPUT DATA QUALITY</Text>
              <Text style={{ fontSize: 8.6, color: NAVY, fontFamily: 'Helvetica-Bold', marginTop: 1 }}>
                {m.confidence.inputDataQuality}
              </Text>
              <Text style={{ fontSize: 6.6, color: BODY, marginTop: 1 }}>
                {m.urbanProfile ? 'GHS-UCDB R2024A + World Bank nominal GDP + ERA5' : 'Regional/proxy fallback inputs'}
              </Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={{ fontSize: 6.8, color: MUTED, fontFamily: 'Helvetica-Bold' }}>CLIMATE MODEL ENSEMBLE SPREAD</Text>
              <Text style={{ fontSize: 8.6, color: AMBER, fontFamily: 'Helvetica-Bold', marginTop: 1 }}>
                {m.confidence.ensembleLabel}
              </Text>
              <Text style={{ fontSize: 6.6, color: BODY, marginTop: 1 }}>
                Paired MRI-AGCM3-2-S &amp; MPI-ESM1-2-XR (pattern-scaled for SSP2-4.5)
              </Text>
            </View>
          </View>
        </View>

        {/* 3 Key Findings */}
        <Text style={s.sectionH}>Key Findings (Deterministic Engine Summary)</Text>
        <View style={s.table}>
          {m.headlineFindings.map((txt, i) => (
            <View key={i} style={[i % 2 === 1 ? s.tRowAlt : s.tRow, { paddingVertical: 5, paddingHorizontal: 7, alignItems: 'flex-start' }]}>
              <Text style={{ width: 18, fontFamily: 'Helvetica-Bold', fontSize: 7.5, color: TEAL }}>0{i + 1}</Text>
              <Text style={{ flex: 1, fontSize: 7.8, color: INK, lineHeight: 1.38 }}>{txt}</Text>
            </View>
          ))}
        </View>

        {aiEntries.length > 0 && (
          <View>
            <Text style={s.sectionH}>Executive Briefing Context (AI-Generated Commentary)</Text>
            <View style={[s.callout, { borderLeftColor: SKY }]}>
              <Text style={{ fontSize: 6.4, color: MUTED, marginBottom: 3 }}>
                AI narrative summarizes active metrics for orientation only; quantitative tables in Pages 2–10 are authoritative.
              </Text>
              {aiEntries.slice(0, 3).map(([k, v]) => (
                <Text key={k} style={[s.p, { marginBottom: 2.5, fontSize: 7.4 }]}>
                  <Text style={{ fontFamily: 'Helvetica-Bold', color: NAVY }}>{titleCase(k)}: </Text>
                  {v.length > 340 ? `${v.slice(0, 337)}…` : v}
                </Text>
              ))}
            </View>
          </View>
        )}

        {/* Dossier Contents */}
        <Text style={s.sectionH}>Dossier Contents</Text>
        <View style={[s.table, { flexDirection: 'row' }]}>
          {[
            [
              ['01', 'Cover & Active Snapshot', 'p. 1'],
              ['02', 'Executive Summary', 'p. 2'],
              ['03', 'City Profile & Evidence Coverage', 'p. 3'],
              ['04', 'Historical Climate Record (1995–2024)', 'p. 4'],
              ['05', 'Future Projections & Dual SSP', 'p. 5'],
              ['06', 'Spatial Heat Risk Surface (H3 Map)', 'p. 6'],
              ['07', 'Wet-Bulb & 4-Tier Survivability Ladder', 'p. 7'],
            ],
            [
              ['08', 'Mortality & Epidemiological Audit', 'p. 8'],
              ['09', 'Economic Exposure & Labor Audit', 'p. 9'],
              ['10', 'Adaptation Scenarios & 30-Yr ROI', 'p. 10'],
              ['11', 'Canonical Methodology (§01–§04)', 'p. 11'],
              ['12', 'Methodology (§05–§06), Backtests & Params', 'p. 12'],
              ['13', 'Datasets, References & QR Link', 'p. 13'],
            ],
          ].map((col, ci) => (
            <View key={ci} style={{ flex: 1, borderLeftWidth: ci === 1 ? 0.5 : 0, borderLeftColor: RULE }}>
              {col.map(([num, label, pg], ri) => (
                <View key={num} style={[ri % 2 === 1 ? s.tRowAlt : s.tRow, { justifyContent: 'space-between', paddingHorizontal: 7, paddingVertical: 3.3 }]}>
                  <Text style={{ fontSize: 7.2, color: INK }}>
                    <Text style={{ fontFamily: 'Courier', color: TEAL, fontSize: 6.8 }}>{num} </Text>
                    {label}
                  </Text>
                  <Text style={{ fontFamily: 'Courier', fontSize: 6.8, color: MUTED }}>{pg}</Text>
                </View>
              ))}
            </View>
          ))}
        </View>
      </Page>

      {/* ══════════════════ PAGE 3: CITY PROFILE & EVIDENCE ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="02 · City Profile & Evidence Coverage" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Urban Context & Data Provenance"
          title="City Profile & Evidence Coverage"
          lead="Every input driving this city's projection is explicitly tagged by spatial resolution: City-Specific, Modelled, National Proxy, or Unavailable."
        />

        <View style={s.twoCol}>
          <View style={s.col}>
            <Text style={s.sectionH}>Geographic &amp; Morphological Identity</Text>
            <View style={s.table}>
              <KVRow k="City / Country" v={`${m.shortCityName}, ${m.countryName ?? '—'}`} />
              <KVRow k="ISO3 / UCDB ID" v={`${m.iso3 ?? '—'} / ${m.ucdbId ?? '—'}`} mono alt />
              <KVRow k="Coordinate (WGS84)" v={fmtCoord(m.lat, m.lng)} mono />
              <KVRow k="Elevation" v={m.elevationM !== null ? `${Math.round(m.elevationM)} m` : '—'} mono alt />
              <KVRow k="Köppen-Geiger (Current)" v={m.koppenCode ? `${m.koppenCode} — ${m.koppenLabel ?? ''}` : '—'} />
              <KVRow
                k="Köppen 2070 Shift"
                v={
                  m.urbanProfile?.koppen_ssp245_2070 || m.urbanProfile?.koppen_ssp585_2070
                    ? `SSP2-4.5: ${m.urbanProfile.koppen_ssp245_2070 ?? '—'} · SSP5-8.5: ${m.urbanProfile.koppen_ssp585_2070 ?? '—'}`
                    : '—'
                }
                alt
              />
              <KVRow k="Local Climate Zone" v={m.urbanProfile?.lcz_label ?? '—'} />
              <KVRow k="Pop. Density / Global Rank" v={m.urbanProfile ? `${Math.round(m.urbanProfile.pop_density_per_km2).toLocaleString()} /km² · #${m.urbanProfile.global_pop_rank}` : '—'} mono alt />
            </View>
          </View>
          <View style={s.col}>
            <Text style={s.sectionH}>Climate &amp; Exposure Context</Text>
            <View style={s.table}>
              <KVRow k="Urban Population (2025)" v={fmtInt(m.population)} mono />
              <KVRow k="City-Allocated GDP" v={fmtUsd(m.gdpUsd)} mono alt />
              <KVRow k="GDP per Capita (est.)" v={fmtUsd(m.gdpPerCapitaUsd)} mono />
              <KVRow k="Surface UHI Intensity" v={m.uhiIntensityC !== null ? `+${m.uhiIntensityC.toFixed(1)} °C` : '—'} mono alt />
              <KVRow k="Built-Up Fraction" v={m.urbanProfile?.built_pct != null ? `${m.urbanProfile.built_pct.toFixed(1)}%` : '—'} mono />
              <KVRow k="Avg. Building Height" v={m.urbanProfile?.building_height_avg_m != null ? `${m.urbanProfile.building_height_avg_m.toFixed(1)} m` : '—'} mono alt />
              <KVRow k="Canopy / Surface Albedo" v={m.urbanProfile?.current_tree_canopy_pct != null ? `${m.urbanProfile.current_tree_canopy_pct.toFixed(1)}% / ${m.urbanProfile.current_surface_albedo?.toFixed(2) ?? '—'}` : '—'} mono />
              <KVRow k="Peak-Mean Seasonality" v={m.seasonalityC !== null ? fmtTemp(m.seasonalityC) : '—'} mono alt />
            </View>
          </View>
        </View>

        <Text style={s.sectionH}>Data Coverage &amp; Resolution Matrix</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '28%' }]}>Indicator</Text>
            <Text style={[s.th, { width: '26%' }]}>Active Value</Text>
            <Text style={[s.th, { width: '30%' }]}>Primary Source</Text>
            <Text style={[s.th, { width: '16%' }]}>Evidence Tag</Text>
          </View>
          {m.dataCoverageMatrix.map((row, idx) => {
            const p = tagPalette(row.tag);
            return (
              <View key={row.metric} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
                <Text style={[s.td, { width: '28%', fontFamily: 'Helvetica-Bold', fontSize: 7 }]}>{row.metric}</Text>
                <Text style={[s.tdMono, { width: '26%', fontSize: 6.7 }]}>{row.value}</Text>
                <Text style={[s.td, { width: '30%', color: BODY, fontSize: 6.8 }]}>{row.source}</Text>
                <View style={{ width: '16%', paddingHorizontal: 4, paddingVertical: 3 }}>
                  <Text style={[s.badge, { backgroundColor: p.bg, color: p.fg, borderWidth: 0.5, borderColor: p.bd, textAlign: 'center' }]}>
                    {row.tag}
                  </Text>
                </View>
              </View>
            );
          })}
        </View>

        <View style={[s.callout, { borderLeftColor: TEAL, marginTop: 8 }]}>
          <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.1, color: NAVY }}>Methodological Definitions</Text>
          <Text style={[s.small, { marginTop: 2 }]}>
            • <Text style={{ fontFamily: 'Helvetica-Bold', color: INK }}>City-Allocated GDP:</Text> GHS-UCDB R2024A 2020 PPP sum scaled to latest World Bank WDI nominal USD ÷ pop_2025 (growth-aligned).{'\n'}
            • <Text style={{ fontFamily: 'Helvetica-Bold', color: INK }}>Surface UHI:</Text> Morphological/satellite surface delta (Oke 1973, 1982) — not 2 m weather-station air temperature delta.{'\n'}
            • <Text style={{ fontFamily: 'Helvetica-Bold', color: INK }}>Missing Data Policy:</Text> When WRI Aqueduct 4.0 lacks grid coverage, OpenPlanet reports &ldquo;Unknown / No Aqueduct Coverage&rdquo; (never an imputed 1.5/5 placeholder).
          </Text>
        </View>
      </Page>

      {/* ══════════════════ PAGE 4: HISTORICAL CLIMATE RECORD ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="03 · Historical Climate Fingerprint" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Observed ERA5 Baseline & Decadal Record"
          title="Historical Climate Fingerprint"
          lead="Distinguishes the 2011–2020 analytical ERA5 baseline (used for all warming deltas) from the 3-decade 1995–2024 observational display cards."
        />

        <Text style={s.sectionH}>Analytical Reference Baseline (Copernicus ERA5, 2011–2020)</Text>
        <View style={s.kpiRow}>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>Baseline Mean Temp</Text>
            <Text style={s.kpiValue}>{fmtTemp(m.baselineMeanC)}</Text>
            <Text style={s.kpiSub}>2011–2020 annual mean</Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>ERA5 P95 Threshold</Text>
            <Text style={s.kpiValue}>{fmtTemp(m.era5P95C)}</Text>
            <Text style={s.kpiSub}>Heatwave onset reference</Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>Tx5d / TXx Baseline</Text>
            <Text style={s.kpiValue}>{fmtTemp(m.tx5dBaselineC)}</Text>
            <Text style={s.kpiSub}>Peak TXx: {fmtTemp(m.txxBaselineC)}</Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>ERA5 P95 RH (Context)</Text>
            <Text style={s.kpiValue}>{m.humidityP95 !== null ? `${Math.round(m.humidityP95)}%` : '—'}</Text>
            <Text style={s.kpiSub}>Context only — not paired w/ TXx</Text>
          </View>
        </View>

        <Text style={s.sectionH}>Three-Decade Observed Trend (1995–2024)</Text>
        {eras.length > 0 ? (
          <View>
            <View style={s.table}>
              <View style={s.tHead}>
                <Text style={[s.th, { width: '40%' }]}>Observed Decade</Text>
                <Text style={[s.th, { width: '30%' }]}>Peak 5-Day Tx5d (°C)</Text>
                <Text style={[s.th, { width: '30%' }]}>Decadal Mean Temp (°C)</Text>
              </View>
              {eras.map((e, i) => (
                <View key={i} style={i % 2 === 1 ? s.tRowAlt : s.tRow}>
                  <Text style={[s.td, { width: '40%', fontFamily: 'Helvetica-Bold' }]}>{e.label}</Text>
                  <Text style={[s.tdMono, { width: '30%' }]}>{fmtTemp(e.peak)}</Text>
                  <Text style={[s.tdMono, { width: '30%' }]}>{fmtTemp(e.mean)}</Text>
                </View>
              ))}
            </View>
            <View style={{ marginTop: 8, borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
              <HistoricalErasChart eras={eras} />
              <Text style={s.caption}>
                Decadal ERA5 temperature records. Short 10-year windows capture natural variability (ENSO, regional circulation) around forced radiative warming.
              </Text>
            </View>
          </View>
        ) : (
          <View style={[s.callout, { backgroundColor: AMBER_SOFT, borderLeftColor: AMBER }]}>
            <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.5, color: AMBER }}>
              Historical Decadal ERA5 Eras Unavailable
            </Text>
            <Text style={[s.small, { marginTop: 2 }]}>
              Three-decade historical cards were not returned for this coordinate. OpenPlanet never coerces missing ERA5 values to 0.0°C or fabricates artificial warming spikes.
            </Text>
          </View>
        )}

        <Text style={s.sectionH}>ERA5-HEAT Strong Heat-Stress Days (UTCI &gt; 32°C)</Text>
        {m.urbanProfile?.utci_hot_days_2020 != null ? (
          <View style={s.table}>
            <View style={s.tHead}>
              <Text style={[s.th, { width: '25%' }]}>1970</Text>
              <Text style={[s.th, { width: '25%' }]}>1990</Text>
              <Text style={[s.th, { width: '25%' }]}>2020</Text>
              <Text style={[s.th, { width: '25%' }]}>50-Year Change</Text>
            </View>
            <View style={s.tRow}>
              <Text style={[s.tdMono, { width: '25%' }]}>{m.urbanProfile.utci_hot_days_1970 != null ? `${Math.round(m.urbanProfile.utci_hot_days_1970)} d/yr` : '—'}</Text>
              <Text style={[s.tdMono, { width: '25%' }]}>{m.urbanProfile.utci_hot_days_1990 != null ? `${Math.round(m.urbanProfile.utci_hot_days_1990)} d/yr` : '—'}</Text>
              <Text style={[s.tdMono, { width: '25%' }]}>{Math.round(m.urbanProfile.utci_hot_days_2020)} d/yr</Text>
              <Text style={[s.tdMono, { width: '25%', color: (m.urbanProfile.utci_hot_days_delta_50yr ?? 0) > 0 ? CRIMSON : TEAL }]}>
                {m.urbanProfile.utci_hot_days_delta_50yr != null
                  ? `${m.urbanProfile.utci_hot_days_delta_50yr > 0 ? '+' : ''}${Math.round(m.urbanProfile.utci_hot_days_delta_50yr)} days`
                  : '—'}
              </Text>
            </View>
          </View>
        ) : (
          <Text style={s.small}>ERA5-HEAT UTCI history is unavailable for this coordinate.</Text>
        )}
        <Text style={s.caption}>
          Source: Copernicus ERA5-HEAT (Di Napoli et al. 2020, DOI: 10.24381/cds.553b7518). Independent thermal-comfort context alongside projected Tx5d/TXx.
        </Text>
      </Page>

      {/* ══════════════════ PAGE 5: FUTURE PROJECTIONS & DUAL SSP ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="04 · Future Projections & Dual SSP" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="2030 · 2040 · 2050 Climate Pathways"
          title="Future Projections & Dual-Scenario Comparison"
          lead="Unmitigated CMIP6 HighResMIP 2-model subset (MRI-AGCM3-2-S & MPI-ESM1-2-XR). SSP2-4.5 deltas are pattern-scaled relative to 2011–2020 from HighResMIP (~SSP5-8.5)."
        />

        <Text style={s.sectionH}>Primary Pathway Table ({m.ssp} · Unmitigated Baseline)</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '10%' }]}>Year</Text>
            <Text style={[s.th, { width: '13%' }]}>Peak TXx</Text>
            <Text style={[s.th, { width: '13%' }]}>Peak Tx5d</Text>
            <Text style={[s.th, { width: '11%' }]}>T_mean</Text>
            <Text style={[s.th, { width: '11%' }]}>HW Days</Text>
            <Text style={[s.th, { width: '11%' }]}>Wet-Bulb</Text>
            <Text style={[s.th, { width: '13%' }]}>Deaths/yr</Text>
            <Text style={[s.th, { width: '18%' }]}>Direct Loss/yr</Text>
          </View>
          {m.projections.map((p, i) => (
            <View key={p.year} style={i % 2 === 1 ? s.tRowAlt : s.tRow}>
              <Text style={[s.tdMono, { width: '10%', fontFamily: 'Courier', fontWeight: 'bold' }]}>{p.year}</Text>
              <Text style={[s.tdMono, { width: '13%' }]}>{fmtTemp(p.peakTxx)}</Text>
              <Text style={[s.tdMono, { width: '13%' }]}>{fmtTemp(p.peakTx5d)}</Text>
              <Text style={[s.tdMono, { width: '11%' }]}>{fmtTemp(p.meanTemp)}</Text>
              <Text style={[s.tdMono, { width: '11%' }]}>{fmtInt(p.heatwaveDays)}</Text>
              <Text style={[s.tdMono, { width: '11%' }]}>{fmtWbt(p.wbt)}</Text>
              <Text style={[s.tdMono, { width: '13%' }]}>{fmtInt(p.deaths)}</Text>
              <Text style={[s.tdMono, { width: '18%' }]}>{fmtUsd(p.lossUsd)}</Text>
            </View>
          ))}
        </View>

        <Text style={s.sectionH}>Dual-Scenario Pathway Comparison ({m.ssp} vs {compSspLabel})</Text>
        {m.comparisonProjections.length > 0 ? (
          <View>
            <View style={s.table}>
              <View style={s.tHead}>
                <Text style={[s.th, { width: '10%' }]}>Year</Text>
                <Text style={[s.th, { width: '15%' }]}>{m.ssp} TXx</Text>
                <Text style={[s.th, { width: '15%' }]}>{compSspLabel} TXx</Text>
                <Text style={[s.th, { width: '15%' }]}>{m.ssp} Deaths</Text>
                <Text style={[s.th, { width: '15%' }]}>{compSspLabel} Deaths</Text>
                <Text style={[s.th, { width: '15%' }]}>{m.ssp} Loss</Text>
                <Text style={[s.th, { width: '15%' }]}>{compSspLabel} Loss</Text>
              </View>
              {m.projections.map((p, i) => {
                const cp = compMap.get(p.year);
                return (
                  <View key={p.year} style={i % 2 === 1 ? s.tRowAlt : s.tRow}>
                    <Text style={[s.tdMono, { width: '10%' }]}>{p.year}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtTemp(p.peakTxx)}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtTemp(cp?.peakTxx ?? null)}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtInt(p.deaths)}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtInt(cp?.deaths ?? null)}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtUsd(p.lossUsd)}</Text>
                    <Text style={[s.tdMono, { width: '15%' }]}>{fmtUsd(cp?.lossUsd ?? null)}</Text>
                  </View>
                );
              })}
            </View>
            <View style={{ marginTop: 6, borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
              <DualSspLineChart
                years={allYears}
                unit="Peak Annual TXx (°C)"
                series={[
                  { name: `${m.ssp} (Active)`, color: SKY, points: m.projections.map((p) => p.peakTxx) },
                  { name: `${compSspLabel} (Comparison)`, color: CRIMSON, dashed: true, points: allYears.map((y) => compMap.get(y)?.peakTxx ?? null) },
                ]}
              />
            </View>
          </View>
        ) : (
          <View style={[s.callout, { borderLeftColor: MUTED }]}>
            <Text style={s.small}>
              {m.comparisonFailed
                ? `Counterpart scenario (${compSspLabel}) could not be fetched during export; primary ${m.ssp} values remain exact.`
                : `Counterpart scenario (${compSspLabel}) was not requested for this export.`}
            </Text>
          </View>
        )}

        <Text style={s.sectionH}>Heatwave Frequency ({m.isAdapted ? 'Unmitigated vs Active Mitigation' : 'Projected Days > P95'})</Text>
        <View style={{ borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
          <BarChart
            unit="Heatwave Days / yr (> ERA5 P95)"
            color={CRIMSON}
            secondaryColor={TEAL}
            primaryLabel={`Unmitigated ${m.ssp}`}
            secondaryLabel={`Active (+${m.activeCanopyPct}%/+${m.activeAlbedoPct}%)`}
            data={m.projections.map((p) => ({
              label: String(p.year),
              value: p.heatwaveDays,
              mitigated:
                m.isAdapted && p.year === m.focusYear && active?.heatwaveDays != null
                  ? Math.round(active.heatwaveDays)
                  : null,
            }))}
          />
          <Text style={s.caption}>
            Projection source: {sourceLabel(m.focus?.source ?? 'cmip6_ensemble')}. Projections are capped at 2050 — no post-2050 extrapolation.
          </Text>
        </View>
      </Page>

      {/* ══════════════════ PAGE 6: SPATIAL HEAT RISK SURFACE ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="05 · Spatial Heat Risk Surface" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Intra-City Thermal Gradient"
          title="Spatial Heat Risk Surface (Uber H3)"
          lead="High-DPI capture of the live MapLibre/H3 thermal gradient clipped to OpenStreetMap administrative boundaries."
        />

        <View style={{ borderWidth: 0.75, borderColor: RULE_DARK, borderRadius: 4, overflow: 'hidden', backgroundColor: '#0F172A', padding: 6 }}>
          {mapImage ? (
            /* eslint-disable-next-line jsx-a11y/alt-text */
            <Image src={mapImage} style={{ width: '100%', height: 420, objectFit: 'cover', borderRadius: 2 }} />
          ) : (
            <View style={{ height: 340, justifyContent: 'center', alignItems: 'center', padding: 24 }}>
              <Text style={{ fontSize: 10, color: '#E2E8F0', fontFamily: 'Helvetica-Bold' }}>
                Live Map Capture Unavailable
              </Text>
              <Text style={{ fontSize: 7.5, color: '#94A3B8', marginTop: 4, textAlign: 'center' }}>
                WebGL map canvas was empty or unavailable at export time. Open the live dashboard link on Page 13 to inspect the interactive H3 surface.
              </Text>
            </View>
          )}
        </View>

        <View style={{ marginTop: 8, borderWidth: 0.6, borderColor: RULE_DARK, borderRadius: 3, padding: 8, backgroundColor: FILL }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 }}>
            <Text style={{ fontSize: 7.2, fontFamily: 'Helvetica-Bold', color: NAVY }}>
              4-Stop Scientific Thermal Ramp ({m.isAdapted ? `Cooled Domain · −${active?.coolingC.toFixed(2)}°C` : 'Baseline Domain'})
            </Text>
            <Text style={{ fontSize: 6.8, fontFamily: 'Courier', color: TEAL }}>
              {m.colorScaleDomain[0].toFixed(1)}°C — {m.colorScaleDomain[1].toFixed(1)}°C
            </Text>
          </View>
          <ThermalLegendSvg stops={m.legendStops} width={CONTENT_W - 18} />
        </View>

        <View style={[s.table, { marginTop: 8 }]}>
          <KVRow k="H3 Resolution" v={m.h3Resolution ? `Resolution ${m.h3Resolution} (adaptive r7/r8/r9 by footprint)` : 'Adaptive r7/r8/r9'} mono />
          <KVRow k="Rendered Hex Cells" v={m.h3CellCount > 0 ? String(m.h3CellCount) : '—'} mono alt />
          <KVRow k="Coordinate Reference" v="WGS84 (EPSG:4326) · RFC 7946 GeoJSON" mono />
          <KVRow k="Surface UHI Intensity" v={m.uhiIntensityC !== null ? `+${m.uhiIntensityC.toFixed(1)} °C (morphological/satellite surface delta)` : '—'} alt />
          <KVRow k="Basemap & Boundaries" v="© OpenStreetMap contributors, ODbL 1.0 · Uber H3 (Apache-2.0)" />
        </View>

        <View style={[s.callout, { borderLeftColor: AMBER, backgroundColor: AMBER_SOFT, marginTop: 8 }]}>
          <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.2, color: AMBER }}>
            Important Spatial Disclaimer: City-Scale Modelled Gradient (Not Street-Level LST)
          </Text>
          <Text style={[s.small, { marginTop: 2, color: BODY }]}>
            Hex values distribute the city-scale projected Peak TXx across urban morphology using an Oke (1973, 1982) UHI decay gradient. They are not direct street-level land-surface temperature (LST) readings or micro-climate sensor measurements.
          </Text>
        </View>
      </Page>

      {/* ══════════════════ PAGE 7: WET-BULB & SURVIVABILITY LADDER ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="06 · Wet-Bulb & Survivability Ladder" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Humid Heat Thermodynamics"
          title="Extreme Heat, Wet-Bulb & Survivability Ladder"
          lead="Primary wet-bulb values pair co-occurring ERA5 daily-max WBT (P95) with CMIP6 ΔWBT — never non-co-occurring peak Tmax + peak RH."
        />

        <View style={s.kpiRow}>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.wbtTier?.color ?? SKY }]}>
            <Text style={s.kpiLabel}>Active Peak Wet-Bulb ({m.focusYear})</Text>
            <Text style={s.kpiValue}>{fmtWbt(dispScenario?.wbt ?? null)}</Text>
            <Text style={s.kpiSub}>{m.isAdapted && base ? `Baseline ${fmtWbt(base.wbt)} · Δ −${active?.wbtCoolingC.toFixed(2)}°C` : 'Co-occurring P95 + CMIP6 ΔWBT'}</Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.wbtTier?.color ?? NAVY }]}>
            <Text style={s.kpiLabel}>Operational Risk Tier</Text>
            <Text style={{ fontSize: 10.5, fontFamily: 'Helvetica-Bold', color: m.wbtTier?.color ?? NAVY, marginTop: 4 }}>
              {m.wbtTier?.tier ?? '—'}
            </Text>
            <Text style={s.kpiSub}>{m.wbtTier?.range ?? ''}</Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>Grid Cooling Load</Text>
            <Text style={s.kpiValue}>{m.gridStressFactor !== null ? `${Math.round(m.gridStressFactor)}` : '—'}</Text>
            <Text style={s.kpiSub}>Heatwave ΔCDD proxy (°C·days, base 18°C)</Text>
          </View>
        </View>

        <Text style={s.sectionH}>Wet-Bulb Trajectory vs Physiological Thresholds</Text>
        <View style={{ borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
          <WbtThresholdChart
            years={allYears}
            primaryWbt={m.projections.map((p) => p.wbt)}
            comparisonWbt={allYears.map((y) => compMap.get(y)?.wbt ?? null)}
            primaryLabel={`${m.ssp} WBT`}
            comparisonLabel={m.comparisonProjections.length ? `${compSspLabel} WBT` : undefined}
          />
        </View>

        <Text style={s.sectionH}>4-Tier Operational Wet-Bulb Threshold Ladder</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '18%' }]}>Range</Text>
            <Text style={[s.th, { width: '32%' }]}>Tier Label</Text>
            <Text style={[s.th, { width: '50%' }]}>Physiological &amp; Operational Meaning</Text>
          </View>
          {WBT_THRESHOLD_LADDER.map((tier, idx) => {
            const isActive = m.wbtTier?.tier === tier.tier;
            return (
              <View
                key={tier.tier}
                style={[
                  idx % 2 === 1 ? s.tRowAlt : s.tRow,
                  isActive ? { backgroundColor: '#FFF1F2', borderLeftWidth: 3, borderLeftColor: tier.color } : {},
                ]}
              >
                <Text style={[s.tdMono, { width: '18%', color: tier.color, fontFamily: 'Courier', fontSize: 6.9 }]}>{tier.range}</Text>
                <Text style={[s.td, { width: '32%', fontFamily: 'Helvetica-Bold', color: isActive ? NAVY : INK }]}>
                  {tier.tier}
                  {isActive ? '  ◀ ACTIVE' : ''}
                </Text>
                <Text style={[s.td, { width: '50%', fontSize: 6.9, color: BODY }]}>{tier.description}</Text>
              </View>
            );
          })}
        </View>

        <Text style={s.sectionH}>Wet-Bulb Calculation Audit (Stull 2011)</Text>
        <View style={s.table}>
          <KVRow k="Formula" v={m.wetbulbAudit.formula} mono />
          <KVRow k="ERA5 Baseline WBT (P95)" v={fmtTemp(m.wetbulbAudit.wbtBaselineP95C, 2)} mono alt />
          <KVRow k="CMIP6 ΔWBT Warming Delta" v={m.wetbulbAudit.wbtWarmingDeltaC !== null ? `+${m.wetbulbAudit.wbtWarmingDeltaC.toFixed(2)} °C` : '—'} mono />
          <KVRow k="Tx5d Reference (°C)" v={fmtTemp(m.wetbulbAudit.tx5dC, 2)} mono alt />
          <KVRow k="ERA5 P95 RH (Context Only)" v={m.wetbulbAudit.rhP95ContextPct !== null ? `${m.wetbulbAudit.rhP95ContextPct.toFixed(0)}% (not paired directly with Tx5d)` : '—'} />
          <KVRow k="Uncapped / Survivability Cap" v={`${fmtTemp(m.wetbulbAudit.uncappedWbtC, 2)} · Capped: ${m.wetbulbAudit.capped ? 'YES (35.0°C)' : 'NO'}`} mono alt />
          {m.wetbulbAudit.computation && <KVRow k="Audit Equation" v={m.wetbulbAudit.computation} mono />}
        </View>
      </Page>

      {/* ══════════════════ PAGE 8: MORTALITY IMPACT & AUDIT ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="07 · Mortality Impact & Audit" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Epidemiological Screening Audit"
          title="Heatwave-Attributable Mortality (>P95 Days)"
          lead="OpenPlanet reduced-form acute heatwave approximation (>P95 days, saturating ΔT asymptote 6°C, AF cap 0.35) parameterized from Gasparrini et al. (2017) — not a full DLNM epidemiological reproduction."
        />

        <View style={s.kpiRow}>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: CRIMSON }]}>
            <Text style={s.kpiLabel}>Baseline Deaths/yr</Text>
            <Text style={s.kpiValue}>{fmtInt(base?.deaths ?? null)}</Text>
            <Text style={s.kpiSub}>Assumed ±15%: {base?.deathsRange ?? '—'}</Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : NAVY }]}>
            <Text style={s.kpiLabel}>{m.isAdapted ? 'Active Mitigated Deaths/yr' : 'Max Feasible Deaths/yr'}</Text>
            <Text style={s.kpiValue}>{fmtInt((m.isAdapted ? active : maxF)?.deaths ?? null)}</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && active
                ? `Saved ${fmtInt(active.savedDeaths)}/yr (${fmtPct(active.deathsPctChange)})`
                : `Avoids ${fmtInt(maxF?.savedDeaths ?? null)}/yr`}
            </Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>Composite Vulnerability (V)</Text>
            <Text style={s.kpiValue}>{m.mortalityAudit.vulnerabilityV !== null ? m.mortalityAudit.vulnerabilityV.toFixed(3) : '—'}</Text>
            <Text style={s.kpiSub}>Regime: {m.mortalityAudit.regime ?? '—'}</Text>
          </View>
        </View>

        <View style={s.eqBox}>
          <Text>{m.mortalityAudit.formula}</Text>
        </View>

        <Text style={s.sectionH}>Full-Precision Mortality Audit Variables (Unmitigated {m.focusYear})</Text>
        <View style={s.table}>
          <KVRow k="Population (P)" v={fmtInt(m.population)} mono />
          <KVRow k="Crude Death Rate (DR, /1,000)" v={m.mortalityAudit.drPer1000 !== null ? m.mortalityAudit.drPer1000.toFixed(3) : '—'} mono alt />
          <KVRow k="Heatwave Days (HW exact)" v={m.mortalityAudit.hwExact !== null ? `${m.mortalityAudit.hwExact.toFixed(4)} d/yr` : '—'} mono />
          <KVRow k="Raw Excess ΔT / Saturated ΔT_eff" v={`${m.mortalityAudit.dtRawC !== null ? `${m.mortalityAudit.dtRawC.toFixed(3)} °C` : '—'} / ${m.mortalityAudit.dtEffC !== null ? `${m.mortalityAudit.dtEffC.toFixed(3)} °C` : '—'}`} mono alt />
          <KVRow k="Relative Risk (RR)" v={m.mortalityAudit.rr !== null ? m.mortalityAudit.rr.toFixed(5) : '—'} mono />
          <KVRow k="Attributable Fraction (AF)" v={m.mortalityAudit.af !== null ? `${m.mortalityAudit.af.toFixed(5)} (${(m.mortalityAudit.af * 100).toFixed(2)}%)` : '—'} mono alt />
          <KVRow k="Composite Vulnerability (V)" v={m.mortalityAudit.vulnerabilityV !== null ? m.mortalityAudit.vulnerabilityV.toFixed(5) : '—'} mono />
          <KVRow k="Regime Acclim. / HDI Modifier" v={`${m.mortalityAudit.acclimMultiplier !== null ? m.mortalityAudit.acclimMultiplier.toFixed(3) : '—'} / ${m.mortalityAudit.hdiModifier !== null ? m.mortalityAudit.hdiModifier.toFixed(3) : '—'}`} mono alt />
          <KVRow k="Elderly Share (pct_over65)" v={m.mortalityAudit.pctOver65 !== null ? `${m.mortalityAudit.pctOver65.toFixed(1)}% (${m.mortalityAudit.pctOver65Source ?? 'source unspecified'})` : '—'} mono />
          <KVRow k="Unrounded Engine Deaths" v={m.mortalityAudit.deathsUnrounded !== null ? m.mortalityAudit.deathsUnrounded.toFixed(2) : '—'} mono alt />
        </View>
        <Text style={s.caption}>
          Headline figures are computed from unrounded engine floats; intermediate table values are rounded for readability.
        </Text>

        {m.mortalityAudit.ageDecomposition.length > 0 && (
          <View>
            <Text style={s.sectionH}>Age-Specific Attributable Burden (WHO/UN WPP Baseline Weighted)</Text>
            <View style={s.table}>
              <View style={s.tHead}>
                <Text style={[s.th, { width: '38%' }]}>Age Cohort</Text>
                <Text style={[s.th, { width: '22%' }]}>Share (%)</Text>
                <Text style={[s.th, { width: '20%' }]}>Est. Deaths/yr</Text>
                <Text style={[s.th, { width: '20%' }]}>M₀ (/1,000)</Text>
              </View>
              {m.mortalityAudit.ageDecomposition.map((row, idx) => (
                <View key={row.group} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
                  <Text style={[s.td, { width: '38%', fontFamily: 'Helvetica-Bold' }]}>{row.group}</Text>
                  <Text style={[s.tdMono, { width: '22%' }]}>{row.sharePct.toFixed(1)}%</Text>
                  <Text style={[s.tdMono, { width: '20%' }]}>{fmtInt(row.deaths)}</Text>
                  <Text style={[s.tdMono, { width: '20%' }]}>{row.ratePer1000 !== null ? row.ratePer1000.toFixed(2) : '—'}</Text>
                </View>
              ))}
            </View>
          </View>
        )}

        <View style={[s.callout, { borderLeftColor: AMBER, backgroundColor: AMBER_SOFT, marginTop: 8 }]}>
          <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.2, color: AMBER }}>
            Acute-Event Backtest Transparency (5 Historical Heatwaves)
          </Text>
          <Text style={[s.small, { marginTop: 2, color: BODY }]}>
            Across 5 documented events (Andhra Pradesh 2015, England 2022, Moscow 2010, Paris 2003, Chicago 1995), the production saturated model achieves MAPE = 58.3% (bias −58.3%, 2/5 within 2×; Science v2 MAPE = 60.6%) vs unsaturated acute β MAPE = 40.7% (3/5 within 2×). Short acute events (&lt;10 days) are systematically undershot. Full event table on Page 12.
          </Text>
        </View>
      </Page>

      {/* ══════════════════ PAGE 9: ECONOMIC EXPOSURE & AUDIT ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="08 · Economic Exposure & Labor Audit" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Direct Labor & Reduced-Form Macro Loss"
          title="Economic Exposure & WBGT Labor Productivity"
          lead="Combines Burke et al. (2018) macro proxy (T* = 13°C) with shaded-WBGT Dunne (2013) / Kjellstrom (2018) / Parsons (2021) erf labor loss via w = 0.35 anti-double-counting blend."
        />

        <View style={s.kpiRow}>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: CRIMSON }]}>
            <Text style={s.kpiLabel}>Baseline Loss/yr</Text>
            <Text style={s.kpiValue}>{fmtUsd(base?.lossUsd ?? null)}</Text>
            <Text style={s.kpiSub}>Assumed ±8%: {base?.econRange ?? '—'}</Text>
          </View>
          <View style={[s.kpiCard, { borderTopWidth: 2.2, borderTopColor: m.isAdapted ? TEAL : NAVY }]}>
            <Text style={s.kpiLabel}>{m.isAdapted ? 'Active Mitigated Loss/yr' : 'Max Feasible Loss/yr'}</Text>
            <Text style={s.kpiValue}>{fmtUsd((m.isAdapted ? active : maxF)?.lossUsd ?? null)}</Text>
            <Text style={s.kpiSub}>
              {m.isAdapted && active
                ? `Avoided ${fmtUsd(active.savedLossUsd)} (${fmtPct(active.lossPctChange)})`
                : `Avoids ${fmtUsd(maxF?.savedLossUsd ?? null)}/yr`}
            </Text>
          </View>
          <View style={s.kpiCard}>
            <Text style={s.kpiLabel}>Share of City GDP</Text>
            <Text style={s.kpiValue}>
              {m.economicsAudit.pctOfGdp !== null ? `${m.economicsAudit.pctOfGdp.toFixed(2)}%` : '—'}
            </Text>
            <Text style={s.kpiSub}>City GDP: {fmtUsd(m.gdpUsd)}</Text>
          </View>
        </View>

        <View style={s.eqBox}>
          <Text>{m.economicsAudit.formula}</Text>
        </View>

        <Text style={s.sectionH}>Macro vs Acute Channel Decomposition</Text>
        <View style={{ borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
          <EconomicBreakdownChart
            macroUsd={m.economicsAudit.rawLMacroUsd}
            acuteUsd={m.economicsAudit.rawLAcuteUsd}
            blendedUsd={m.economicsAudit.blendedTotalUsd}
          />
        </View>

        <Text style={s.sectionH}>Full-Precision Economics Audit (Unmitigated {m.focusYear})</Text>
        <View style={s.table}>
          <KVRow k="Active Economic Branch" v={m.economicsAudit.branchLabel} />
          <KVRow k="Raw L_macro (Exact USD)" v={fmtUsdExact(m.economicsAudit.rawLMacroUsd)} mono alt />
          <KVRow k="Raw L_acute (Exact USD)" v={fmtUsdExact(m.economicsAudit.rawLAcuteUsd)} mono />
          <KVRow k="Labor / Infra Shock Sub-terms" v={`${fmtUsdExact(m.economicsAudit.rawLLaborUsd)} / ${fmtUsdExact(m.economicsAudit.infraShockUsd)}`} mono alt />
          <KVRow k="Anti-Double-Counting Weight (w)" v={`${m.economicsAudit.blendWeight.toFixed(2)} (calibrated assumption)`} mono />
          <KVRow k="Blended Engine Total (Exact USD)" v={fmtUsdExact(m.economicsAudit.blendedTotalUsd)} mono alt />
          <KVRow k="Shaded WBGT (0.7·Tw + 0.3·Ta)" v={fmtTemp(m.economicsAudit.wbgtShadeC, 2)} mono />
          <KVRow
            k="Kjellstrom Loss (H / M / L)"
            v={
              m.economicsAudit.heavyLossPct !== null
                ? `${m.economicsAudit.heavyLossPct.toFixed(1)}% / ${m.economicsAudit.moderateLossPct?.toFixed(1) ?? '—'}% / ${m.economicsAudit.lightLossPct?.toFixed(1) ?? '—'}%`
                : '—'
            }
            mono
            alt
          />
          <KVRow k="AC Shield / Outdoor Share" v={`${m.economicsAudit.acShield !== null ? `${(m.economicsAudit.acShield * 100).toFixed(1)}%` : '—'} / ${m.economicsAudit.sOutdoor !== null ? `${(m.economicsAudit.sOutdoor * 100).toFixed(1)}%` : '—'}`} mono />
          <KVRow k="GDP per Capita Basis" v={fmtUsdExact(m.economicsAudit.gdpPerCapitaUsd)} mono alt />
        </View>
        <Text style={s.caption}>
          Headline figures are computed from unrounded engine floats; intermediate table values are rounded for readability. Scope excludes insured infrastructure damage, supply-chain cascades, and public healthcare expenditures.
        </Text>
      </Page>

      {/* ══════════════════ PAGE 10: ADAPTATION & 30-YEAR ROI ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="09 · Adaptation Scenarios & ROI Brief" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Decision-Support Planning"
          title="Adaptation Scenarios & 30-Year ROI Brief"
          lead="All scenarios apply dry-bulb cooling directly to temperature inputs and humidity-dampened cooling to wet-bulb, then re-evaluate mortality and economics."
        />

        <View style={[s.callout, { borderLeftColor: TEAL, backgroundColor: TEAL_SOFT }]}>
          <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.4, color: TEAL, textTransform: 'uppercase' }}>
            Recommended Priority Strategy
          </Text>
          <Text style={{ fontSize: 8.8, fontFamily: 'Helvetica-Bold', color: NAVY, marginTop: 2 }}>
            {m.urbanProfile?.mitigation_primary_action ?? 'Urban Tree Canopy + High-Albedo Reflective Roofs'}
            {m.urbanProfile?.mitigation_secondary_action ? `  +  ${m.urbanProfile.mitigation_secondary_action}` : ''}
          </Text>
          {m.adaptationReason && <Text style={[s.small, { color: BODY, marginTop: 2 }]}>{m.adaptationReason}</Text>}
          {m.canopyCapCopy.helperText && (
            <Text style={{ fontSize: 6.7, color: m.canopyCapCopy.helperTone === 'warn' ? AMBER : MUTED, marginTop: 2 }}>
              Constraint note: {m.canopyCapCopy.helperText} (Feasible caps: +{m.maxCanopyCap}% canopy{m.canopyCapCopy.badgeSuffix}, +{m.maxRoofCap}% cool roofs.)
            </Text>
          )}
        </View>

        <Text style={s.sectionH}>Scenario Comparison Table ({m.ssp} · {m.focusYear})</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '24%' }]}>Scenario</Text>
            <Text style={[s.th, { width: '10%' }]}>ΔT Dry</Text>
            <Text style={[s.th, { width: '11%' }]}>Peak TXx</Text>
            <Text style={[s.th, { width: '10%' }]}>WBT</Text>
            <Text style={[s.th, { width: '9%' }]}>HW d</Text>
            <Text style={[s.th, { width: '17%' }]}>Deaths (Δ%)</Text>
            <Text style={[s.th, { width: '19%' }]}>Loss (Δ%)</Text>
          </View>
          {[m.baselineScenario, m.activeScenario, m.partialScenario, m.maxFeasibleScenario]
            .filter((r): r is NonNullable<typeof r> => r !== null)
            .filter((r, i, arr) => i === 0 || arr.findIndex((x) => x.label === r.label) === i)
            .map((row, idx) => (
              <View key={row.label} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
                <Text style={[s.td, { width: '24%', fontFamily: 'Helvetica-Bold', fontSize: 7 }]}>{row.label}</Text>
                <Text style={[s.tdMono, { width: '10%', color: row.coolingC > 0 ? TEAL : MUTED }]}>{row.coolingC > 0 ? `−${row.coolingC.toFixed(2)}°` : '0.00°'}</Text>
                <Text style={[s.tdMono, { width: '11%' }]}>{fmtTemp(row.peakTxx)}</Text>
                <Text style={[s.tdMono, { width: '10%' }]}>{fmtWbt(row.wbt)}</Text>
                <Text style={[s.tdMono, { width: '9%' }]}>{fmtInt(row.heatwaveDays)}</Text>
                <Text style={[s.tdMono, { width: '17%', fontSize: 6.6 }]}>
                  {fmtInt(row.deaths)} {row.savedDeaths > 0 ? `(${fmtPct(row.deathsPctChange)})` : ''}
                </Text>
                <Text style={[s.tdMono, { width: '19%', fontSize: 6.6 }]}>
                  {fmtUsd(row.lossUsd)} {row.savedLossUsd > 0 ? `(${fmtPct(row.lossPctChange)})` : ''}
                </Text>
              </View>
            ))}
        </View>

        <Text style={s.sectionH}>Avoided Annual Economic Loss Comparison</Text>
        <View style={{ borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 3, padding: 8 }}>
          <BarChart
            unit="Annual Direct Loss (USD)"
            color={CRIMSON}
            height={118}
            formatVal={(v) => fmtUsd(v)}
            data={[
              { label: 'Baseline', value: m.baselineScenario?.lossUsd ?? 0 },
              ...(m.isAdapted ? [{ label: `Active (${m.presetName})`, value: m.activeScenario?.lossUsd ?? 0 }] : []),
              { label: 'Partial', value: m.partialScenario?.lossUsd ?? 0 },
              { label: 'Max Feasible', value: m.maxFeasibleScenario?.lossUsd ?? 0 },
            ]}
          />
        </View>

        <Text style={s.sectionH}>
          30-Year Adaptation ROI Sensitivity ({m.isAdapted ? `Active +${m.activeCanopyPct}%/+${m.activeAlbedoPct}%` : `Max Feasible +${m.maxCanopyCap}%/+${m.maxRoofCap}%`})
        </Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '13%' }]}>Discount</Text>
            <Text style={[s.th, { width: '10%' }]}>PVF</Text>
            <Text style={[s.th, { width: '17%' }]}>Est. Capex</Text>
            <Text style={[s.th, { width: '17%' }]}>PV Avoided</Text>
            <Text style={[s.th, { width: '16%' }]}>Net Benefit</Text>
            <Text style={[s.th, { width: '11%' }]}>ROI %</Text>
            <Text style={[s.th, { width: '16%' }]}>Cost / Life (30y)</Text>
          </View>
          {m.roiRows.map((row, idx) => (
            <View key={row.discountRatePct} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
              <Text style={[s.tdMono, { width: '13%', fontFamily: 'Courier' }]}>{row.discountRatePct}%{row.discountRatePct === m.selectedDiscountRatePct ? ' ★' : ''}</Text>
              <Text style={[s.tdMono, { width: '10%' }]}>{row.pvf.toFixed(2)}×</Text>
              <Text style={[s.tdMono, { width: '17%' }]}>{fmtUsd(row.capexUsd)}</Text>
              <Text style={[s.tdMono, { width: '17%' }]}>{fmtUsd(row.pvAvoidedUsd)}</Text>
              <Text style={[s.tdMono, { width: '16%', color: row.netBenefitUsd >= 0 ? TEAL : CRIMSON }]}>{fmtUsd(row.netBenefitUsd)}</Text>
              <Text style={[s.tdMono, { width: '11%' }]}>{row.roiPct !== null ? `${row.roiPct.toFixed(0)}%` : '—'}</Text>
              <Text style={[s.tdMono, { width: '16%' }]}>{row.costPerLifeUsd !== null ? fmtUsd(row.costPerLifeUsd) : '—'}</Text>
            </View>
          ))}
        </View>
        <Text style={s.caption}>
          Order-of-magnitude planning costs: canopy ~$2.50/person × 0.50 scaling (assumed) per 1%; reflective roofs ~0.08% GDP × 0.30 scaling (assumed) per 1% roof area (C40 Cities 2021; Levinson LBNL 2018). Excludes canopy maturation ramp and O&amp;M.
        </Text>
      </Page>

      {/* ══════════════════ PAGE 11: CANONICAL METHODOLOGY (§01–§04) ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="10 · Canonical Methodology (§01–§04)" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Canonical Methodology · Shared With Web App"
          title="Scientific Methodology (§01–§04)"
          lead="Generated from the exact same canonical module (methodologyContent.ts) powering the live OpenPlanet Methodology page."
        />

        {methFirst.map((sec) => (
          <View key={sec.num} style={{ marginBottom: 9 }} wrap={false}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 3, borderBottomWidth: 0.6, borderBottomColor: RULE_DARK, paddingBottom: 2 }}>
              <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.4, color: TEAL }}>
                §{sec.num}
              </Text>
              <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 9.2, color: NAVY }}>
                {sec.title}
              </Text>
            </View>
            {sec.paragraphs.map((para, pi) => (
              <Text key={pi} style={[s.p, { fontSize: 7.7, lineHeight: 1.38 }]}>
                {para}
              </Text>
            ))}
            {sec.equation && (
              <View style={s.eqBox}>
                <Text>{sec.equation}</Text>
              </View>
            )}
          </View>
        ))}
      </Page>

      {/* ══════════════════ PAGE 12: METHODOLOGY (§05–§06) & VALIDATION ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="11 · Methodology (§05–§06), Backtests & Parameters" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Canonical Methodology · Validation & Parameters"
          title="Urban Physics, Backtests & Parameters"
          lead="Sections 05–06, historical 5-event backtest residuals, and complete active parameter registry with assumed TODO(science) status tags."
        />

        {methSecond.map((sec) => (
          <View key={sec.num} style={{ marginBottom: 6 }} wrap={false}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 2.5, borderBottomWidth: 0.6, borderBottomColor: RULE_DARK, paddingBottom: 2 }}>
              <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 7.4, color: TEAL }}>§{sec.num}</Text>
              <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 9, color: NAVY }}>{sec.title}</Text>
            </View>
            {sec.paragraphs.map((para, pi) => (
              <Text key={pi} style={[s.p, { fontSize: 7.4, lineHeight: 1.35, marginBottom: 2.5 }]}>
                {para}
              </Text>
            ))}
          </View>
        ))}

        <Text style={[s.sectionH, { marginTop: 6 }]}>5-Event Historical Mortality Backtests (Honest Residuals)</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '28%' }]}>Historical Event</Text>
            <Text style={[s.th, { width: '11%' }]}>Duration</Text>
            <Text style={[s.th, { width: '12%' }]}>Observed</Text>
            <Text style={[s.th, { width: '16%' }]}>Unsat. Acute</Text>
            <Text style={[s.th, { width: '16%' }]}>Prod. Saturated</Text>
            <Text style={[s.th, { width: '17%' }]}>Science v2</Text>
          </View>
          {BACKTESTS.map((row, idx) => (
            <View key={row.event} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
              <Text style={[s.td, { width: '28%', fontSize: 6.8, fontFamily: 'Helvetica-Bold' }]}>{row.event} ({row.year})</Text>
              <Text style={[s.tdMono, { width: '11%', fontSize: 6.5 }]}>{row.duration}</Text>
              <Text style={[s.tdMono, { width: '12%', fontSize: 6.5 }]}>{row.observed}</Text>
              <Text style={[s.tdMono, { width: '16%', fontSize: 6.4 }]}>{row.unsat} ({row.unsatErr > 0 ? '+' : ''}{row.unsatErr}%)</Text>
              <Text style={[s.tdMono, { width: '16%', fontSize: 6.4, color: row.prodErr < -50 ? AMBER : TEAL }]}>{row.prod} ({row.prodErr}%)</Text>
              <Text style={[s.tdMono, { width: '17%', fontSize: 6.4 }]}>{row.sciV2} ({row.sciV2Err}%)</Text>
            </View>
          ))}
        </View>

        <Text style={[s.sectionH, { marginTop: 6 }]}>Model Parameters &amp; Assumption Registry</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '30%' }]}>Parameter</Text>
            <Text style={[s.th, { width: '18%' }]}>Value</Text>
            <Text style={[s.th, { width: '34%' }]}>Status / Source</Text>
            <Text style={[s.th, { width: '18%' }]}>Scope</Text>
          </View>
          {MODEL_PARAMETERS.map((row, idx) => (
            <View key={row.param} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
              <Text style={[s.td, { width: '30%', fontSize: 6.3, paddingVertical: 2.3 }]}>{row.param}</Text>
              <Text style={[s.tdMono, { width: '18%', fontSize: 6.1, paddingVertical: 2.3 }]}>{row.value}</Text>
              <Text style={[s.td, { width: '34%', fontSize: 6.0, color: BODY, paddingVertical: 2.3 }]}>{row.status}</Text>
              <Text style={[s.td, { width: '18%', fontSize: 6.0, color: MUTED, paddingVertical: 2.3 }]}>{row.scope}</Text>
            </View>
          ))}
        </View>
      </Page>

      {/* ══════════════════ PAGE 13: DATASETS, REFERENCES & QR ══════════════════ */}
      <Page size="A4" style={s.page}>
        <PageHeader m={m} section="12 · Upstream Datasets, References & Reproducibility" />
        <PageFooter m={m} date={date} />

        <PageHeading
          eyebrow="Attribution, Licensing & Reproducibility"
          title="Upstream Datasets, References & Live Link"
          lead="Complete open-data licensing ledger, peer-reviewed bibliography, and scannable link to reproduce this exact active Dashboard state."
        />

        <Text style={s.sectionH}>Upstream Datasets &amp; Licensing Ledger</Text>
        <View style={s.table}>
          <View style={s.tHead}>
            <Text style={[s.th, { width: '25%' }]}>Dataset</Text>
            <Text style={[s.th, { width: '27%' }]}>Version / Models</Text>
            <Text style={[s.th, { width: '24%' }]}>Coverage</Text>
            <Text style={[s.th, { width: '24%' }]}>License</Text>
          </View>
          {UPSTREAM_DATASETS.map((ds, idx) => (
            <View key={ds.dataset} style={idx % 2 === 1 ? s.tRowAlt : s.tRow}>
              <Text style={[s.td, { width: '25%', fontSize: 6.5, fontFamily: 'Helvetica-Bold', paddingVertical: 2.6 }]}>{ds.dataset}</Text>
              <Text style={[s.td, { width: '27%', fontSize: 5.9, color: BODY, paddingVertical: 1.5 }]}>{ds.version}</Text>
              <Text style={[s.td, { width: '24%', fontSize: 5.9, color: BODY, paddingVertical: 1.5 }]}>{ds.scope}</Text>
              <Text style={[s.td, { width: '24%', fontSize: 5.9, color: MUTED, paddingVertical: 1.5 }]}>{ds.license}</Text>
            </View>
          ))}
        </View>

        <Text style={[s.sectionH, { marginTop: 5 }]}>Peer-Reviewed References</Text>
        <View style={{ borderWidth: 0.5, borderColor: RULE_DARK, borderRadius: 2, paddingVertical: 3.5, paddingHorizontal: 7 }}>
          {PEER_REVIEWED_REFERENCES.map((ref, i) => (
            <View key={i} style={{ flexDirection: 'row', marginBottom: 1.3 }}>
              <Text style={{ width: 16, fontSize: 5.7, fontFamily: 'Helvetica-Bold', color: NAVY }}>[{i + 1}]</Text>
              <Text style={{ flex: 1, fontSize: 5.7, color: BODY, lineHeight: 1.2 }}>{ref}</Text>
            </View>
          ))}
        </View>

        {/* Reproducibility & QR Box */}
        <View
          style={{
            marginTop: 6,
            borderWidth: 0.75,
            borderColor: NAVY,
            borderRadius: 4,
            padding: 7,
            backgroundColor: FILL,
            flexDirection: 'row',
            gap: 10,
            alignItems: 'center',
          }}
        >
          <View>
            <QrCodeSvg value={deepLink} size={68} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={{ fontFamily: 'Helvetica-Bold', fontSize: 8.5, color: NAVY }}>
              Reproduce This Exact Active Assessment
            </Text>
            <Text style={[s.small, { marginTop: 2, color: BODY }]}>
              Scan the QR code to reopen {m.shortCityName} directly on OpenPlanet with identical coordinates, horizon ({m.focusYear}), scenario ({m.ssp}), and active mitigation sliders (+{m.activeCanopyPct}% canopy, +{m.activeAlbedoPct}% cool roofs).
            </Text>
            <Text style={{ fontFamily: 'Courier', fontSize: 6.2, color: SKY, marginTop: 4 }}>
              {deepLink.length > 108 ? `${deepLink.slice(0, 108)}…` : deepLink}
            </Text>
            <Text style={{ fontFamily: 'Courier', fontSize: 6.3, color: MUTED, marginTop: 4 }}>
              Report ID: {m.reportId}  ·  Engine: {m.versions.engine}  ·  Template: {m.versions.template}
            </Text>
          </View>
        </View>

        <Text style={[s.caption, { marginTop: 5, textAlign: 'center' }]}>
          OpenPlanet software is open-source (MIT). NEX-GDDP-CMIP6 v2.0 is CC0-1.0; Copernicus ERA5; GHS-UCDB/WDI/Aqueduct/WorldCover are CC-BY-4.0; Open-Meteo free API is fallback-only.
          © OpenStreetMap contributors, ODbL 1.0.
        </Text>
      </Page>
    </Document>
  );
}
