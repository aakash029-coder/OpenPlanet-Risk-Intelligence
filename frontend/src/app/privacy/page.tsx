'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  getAnalyticsConsent,
  setAnalyticsConsent,
  withdrawAnalyticsConsent,
} from '@/components/AnalyticsConsent';

const PRIVACY_SECTIONS = [
  { id: 'sec-1', num: '1.0', title: 'Core Climate Risk Analysis & Location Processing' },
  { id: 'sec-2', num: '2.0', title: 'Optional Authentication & Token Handling' },
  { id: 'sec-3', num: '3.0', title: 'Analytics, Cookies & Persistent Consent' },
  { id: 'sec-4', num: '4.0', title: 'Server-Side Caching (Memory & Disk)' },
  { id: 'sec-5', num: '5.0', title: 'Third-Party Service Inventory' },
  { id: 'sec-6', num: '6.0', title: 'Application Logging, Redaction & Retention' },
  { id: 'sec-7', num: '7.0', title: 'Contact Form & Privacy Requests' },
  { id: 'sec-8', num: '8.0', title: 'Browser Storage Inventory' },
  { id: 'sec-9', num: '9.0', title: 'Data Retention, Deletion & Rights' },
  { id: 'sec-10', num: '10.0', title: 'Security Architecture' },
  { id: 'sec-11', num: '11.0', title: 'Regulatory Considerations & Limitations' },
] as const;

export default function PrivacyPage() {
  const [consentState, setConsentState] = useState<boolean | null>(null);
  const [feedback, setFeedback] = useState<string>('');

  useEffect(() => {
    const syncState = () => {
      setConsentState(getAnalyticsConsent());
    };
    const t = setTimeout(syncState, 0);
    window.addEventListener('op_consent_change', syncState);
    return () => {
      clearTimeout(t);
      window.removeEventListener('op_consent_change', syncState);
    };
  }, []);

  const handleGrant = () => {
    setAnalyticsConsent(true);
    setFeedback('Analytics consent granted. Preferences saved.');
    setTimeout(() => setFeedback(''), 4000);
  };

  const handleWithdraw = () => {
    withdrawAnalyticsConsent();
    setFeedback('Analytics consent withdrawn and tracking cookies cleared.');
    setTimeout(() => setFeedback(''), 4000);
  };

  return (
    <div className="min-h-screen font-sans bg-[#07090D] text-[#F3F6FA]">
      <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 lg:py-16">
        {/* Full-Width Document Header */}
        <header className="border-b border-white/[0.08] pb-8 mb-10">
          <h1 className="font-serif text-3xl lg:text-5xl font-medium tracking-tight text-[#F3F6FA] mb-4">
            Privacy Policy &amp; Data-Flow Architecture
          </h1>
          <p className="font-sans text-[15px] leading-relaxed text-slate-300 max-w-3xl">
            OpenPlanet is an open-source physical climate risk intelligence platform. The core climate engine can be accessed completely without an account. This specification documents our data handling, server-side caching, external providers, and user privacy controls.
          </p>
          <p className="font-sans text-[12.5px] text-[#8490A1] mt-3">
            Owner &amp; Accountable Steward: Aakash Goswami (aakash@openplanetrisk.com) · Document Ref OP-PRV-02 · Verified December 2026
          </p>
        </header>

        {/* Responsive 2-Column Editorial Documentation Layout */}
        <div className="grid grid-cols-1 lg:grid-cols-[240px_minmax(0,1fr)] gap-10 lg:gap-16 items-start">
          {/* Left Sticky Sidebar */}
          <aside className="hidden lg:block sticky top-24 self-start space-y-6">
            <div>
              <p className="font-sans text-[11px] font-semibold uppercase tracking-[0.12em] text-[#8490A1] mb-3">
                On This Page
              </p>
              <nav aria-label="Privacy Policy Table of Contents" className="space-y-1.5 border-l border-white/[0.08] pl-3">
                {PRIVACY_SECTIONS.map((s) => (
                  <a
                    key={s.id}
                    href={`#${s.id}`}
                    className="block py-1 font-sans text-[12.5px] text-[#9AA5B4] hover:text-[#F3F6FA] transition-colors leading-snug"
                  >
                    <span className="font-mono text-[11px] text-[#8490A1] mr-1.5">{s.num}</span>
                    {s.title}
                  </a>
                ))}
              </nav>
            </div>

            <div className="pt-4 border-t border-white/[0.08] space-y-2">
              <p className="font-sans text-[11px] font-semibold uppercase tracking-[0.12em] text-[#8490A1]">
                Quick Links
              </p>
              <Link href="/support" className="block font-sans text-[13px] text-[#CBD5E1] hover:text-white">
                Contact &amp; Privacy Support →
              </Link>
              <Link href="/methodology" className="block font-sans text-[13px] text-[#CBD5E1] hover:text-white">
                Scientific Methodology →
              </Link>
            </div>
          </aside>

          {/* Right Spacious Content Column */}
          <div className="min-w-0 max-w-none space-y-10 font-sans text-[15px] leading-[1.75] text-slate-300">
            {/* Interactive Analytics Consent Control */}
            <section
              aria-label="Analytics consent preferences"
              className="bg-[#0D1117] border border-white/[0.08] rounded-lg p-6 space-y-4"
            >
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                <div>
                  <h2 className="font-sans text-[16px] font-semibold text-white mb-1">
                    Analytics Consent Settings
                  </h2>
                  <p className="font-sans text-[13.5px] text-[#9AA5B4]">
                    Current status:{' '}
                    <span className="font-medium text-white">
                      {consentState === true
                        ? 'Granted (Google Analytics active if configured)'
                        : consentState === false
                        ? 'Declined (Analytics disabled, tracking cookies cleared)'
                        : 'Not set (Analytics disabled by default)'}
                    </span>
                  </p>
                </div>
                <div className="flex items-center gap-2.5 shrink-0">
                  <button
                    type="button"
                    onClick={handleGrant}
                    className="px-4 py-2 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold transition-colors cursor-pointer"
                  >
                    Accept Analytics
                  </button>
                  <button
                    type="button"
                    onClick={handleWithdraw}
                    className="px-4 py-2 rounded-md border border-white/[0.14] bg-transparent hover:bg-white/[0.06] text-[#CBD5E1] hover:text-white font-sans text-[13px] font-medium transition-colors cursor-pointer"
                  >
                    Decline
                  </button>
                </div>
              </div>

              {feedback && (
                <p className="font-sans text-[13px] font-medium text-[#34B37E]">
                  {feedback}
                </p>
              )}

              <p className="font-sans text-[12.5px] leading-relaxed text-[#9AA5B4] border-t border-white/[0.06] pt-3">
                Declining consent immediately disables Google Analytics tracking in memory and expires local cookies (<code className="font-mono text-slate-300">_ga</code>, <code className="font-mono text-slate-300">_gid</code>).
              </p>
            </section>

            <section id="sec-1" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">1.0</span>
                Core Climate Risk Analysis &amp; Location Processing
              </h2>
              <p className="mb-3">
                OpenPlanet allows anyone to explore physical climate risk projections, heat stress metrics, adaptation scenarios, and download open-format exports (<code className="font-mono text-slate-200">JSON</code>, <code className="font-mono text-slate-200">CSV</code>, and <code className="font-mono text-slate-200">RFC 7946 GeoJSON</code>) completely without registration, authentication, or personal data collection.
              </p>
              <p className="mb-3">
                To produce location-specific results, the engine accepts geographic coordinates (latitude and longitude) or city query strings. These coordinates are processed on demand to query meteorological reanalysis grids and CMIP6 climate model projections.
              </p>
              <p>
                <strong className="text-white">Identity Disassociation &amp; Zero Child/UGC Data:</strong> Coordinates and location inputs are never linked to personal identities, user profiles, or authenticated accounts by application code. OpenPlanet contains no user-generated content (UGC) social feeds, public user directories, or features collecting data from minors.
              </p>
            </section>

            <section id="sec-2" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">2.0</span>
                Optional Authentication &amp; Token Handling
              </h2>
              <p className="mb-3">
                User sign-in is completely optional and only active if an operator explicitly configures OAuth or OIDC credentials (Google OAuth, Keycloak, Authentik, or generic OIDC).
              </p>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li>Sessions are managed via NextAuth.js using an encrypted JSON Web Token (JWT) session cookie.</li>
                <li>No custom user database is created or maintained in this repository.</li>
                <li><strong className="text-white">Data Minimization:</strong> Upstream OAuth provider access tokens are deliberately excluded from JWT session payloads.</li>
                <li>Authentication is strictly prohibited from gating public climate risk analysis.</li>
              </ul>
            </section>

            <section id="sec-3" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">3.0</span>
                Analytics, Cookies &amp; Persistent Consent
              </h2>
              <p className="mb-3">
                Google Analytics may optionally be enabled via <code className="font-mono text-slate-200">NEXT_PUBLIC_GA_ID</code> or <code className="font-mono text-slate-200">NEXT_PUBLIC_GA_MEASUREMENT_ID</code>.
              </p>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li><strong className="text-white">Disabled by Default:</strong> No analytics scripts load unless explicit opt-in consent is recorded.</li>
                <li><strong className="text-white">Persistent Choice:</strong> User consent is stored in browser <code className="font-mono text-slate-200">localStorage</code> (<code className="font-mono text-slate-200">op_consent_analytics</code>).</li>
                <li><strong className="text-white">Withdrawal at Any Time:</strong> Users may reopen controls via the panel above or the footer &ldquo;Cookie Settings&rdquo; link to withdraw immediately.</li>
                <li><strong className="text-white">Cookie Cleanup:</strong> Withdrawal disables tracking flags in memory and expires <code className="font-mono text-slate-200">_ga</code> / <code className="font-mono text-slate-200">_gid</code> cookies.</li>
              </ul>
            </section>

            <section id="sec-4" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">4.0</span>
                Server-Side Caching (Memory &amp; Disk)
              </h2>
              <p className="mb-4">
                To comply with upstream meteorological rate limits and ensure fast response latencies, OpenPlanet caches climate computations by geographic coordinate grid:
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-[13.5px]">
                <div className="p-4 rounded-lg bg-[#0D1117] border border-white/[0.08]">
                  <h3 className="font-sans text-[14px] font-semibold text-white mb-2">Transient In-Memory Caches</h3>
                  <ul className="list-disc pl-4 space-y-1.5 text-[#9AA5B4]">
                    <li><strong className="text-slate-200">ERA5 Relative Humidity:</strong> Rounded coordinates (~1.1 km), 24h TTL.</li>
                    <li><strong className="text-slate-200">Historical Eras:</strong> Thread-safe LRU cache (max 10,000 cells, 7d TTL).</li>
                    <li><strong className="text-slate-200">City Socioeconomics:</strong> LRU cache (max 1,000 cities, 7d TTL).</li>
                    <li><strong className="text-slate-200">Country Indicators:</strong> LRU cache (max 300 ISO3 entries, 30d TTL).</li>
                  </ul>
                </div>
                <div className="p-4 rounded-lg bg-[#0D1117] border border-white/[0.08]">
                  <h3 className="font-sans text-[14px] font-semibold text-white mb-2">Persistent Disk Cache</h3>
                  <ul className="list-disc pl-4 space-y-1.5 text-[#9AA5B4]">
                    <li><strong className="text-slate-200">ERA5 Daily Bundles:</strong> 30d TTL keyed by SHA-1 of rounded coords.</li>
                    <li><strong className="text-slate-200">CMIP6 Projections:</strong> 30d TTL keyed by model, scenario, coords.</li>
                    <li><strong className="text-slate-200">World Bank CCKP Deltas:</strong> 30d TTL keyed by ISO3 &amp; scenario.</li>
                    <li><strong className="text-slate-200">Copernicus DEM Elevation:</strong> 90d TTL keyed by coordinate pair.</li>
                  </ul>
                </div>
              </div>
              <p className="mt-3 text-[13.5px] text-[#9AA5B4]">
                Disk and memory caches store strictly meteorological and demographic indicators—never personal identities, emails, or credentials.
              </p>
            </section>

            <section id="sec-5" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">5.0</span>
                Third-Party Service Inventory
              </h2>
              <div className="space-y-4 text-[14px]">
                <div className="p-4 rounded-lg bg-[#0D1117] border border-white/[0.08]">
                  <h3 className="font-sans text-[14px] font-semibold text-[#4B9CD3] mb-2">Active Core Services</h3>
                  <ul className="list-disc pl-5 space-y-1.5 text-slate-300">
                    <li><strong className="text-white">Open-Meteo:</strong> ERA5 reanalysis, CMIP6 climate projections, DEM elevation, and geocoding.</li>
                    <li><strong className="text-white">NASA POWER:</strong> Meteorological reanalysis high-availability fallback.</li>
                    <li><strong className="text-white">EC JRC GHS-UCDB R2024A &amp; ESA WorldCover 10 m:</strong> Offline urban-centre footprints (11,117 cities) and permanent-water masking.</li>
                    <li><strong className="text-white">Microsoft Planetary Computer STAC (Optional):</strong> NASA/USGS Landsat 8 &amp; 9 (100 m LST) diagnostic surface-temperature overlay.</li>
                    <li><strong className="text-white">Photon / OpenStreetMap:</strong> City autocomplete and fallback geocoding for non-UCDB coordinates.</li>
                    <li><strong className="text-white">OpenTopoData:</strong> SRTM 30m elevation fallback.</li>
                    <li><strong className="text-white">UN Population Division &amp; World Bank:</strong> Baseline mortality and macroeconomic statistics.</li>
                    <li><strong className="text-white">CARTO / MapLibre:</strong> Vector/raster map styling tiles.</li>
                  </ul>
                </div>
                <div className="p-4 rounded-lg bg-[#0D1117] border border-white/[0.08]">
                  <h3 className="font-sans text-[14px] font-semibold text-white mb-2">Hosting Infrastructure</h3>
                  <p className="text-[#9AA5B4] leading-relaxed">
                    The Python FastAPI science engine runs via <code className="font-mono text-slate-200">ENGINE_URL</code> (Hugging Face Spaces in hosted deployments or <code className="font-mono text-slate-200">localhost:7860</code> locally); the Next.js frontend is hosted on Vercel or equivalent Node infrastructure.
                  </p>
                </div>
              </div>
            </section>

            <section id="sec-6" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">6.0</span>
                Application Logging, Redaction &amp; Retention
              </h2>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li><strong className="text-white">Coordinate Coarsening:</strong> Logged coordinates are rounded to 2 decimal places (~1.1 km).</li>
                <li><strong className="text-white">Zero Credential Logging:</strong> API keys, tokens, and secrets are completely excluded from logs.</li>
                <li><strong className="text-white">Public Error Masking:</strong> Production errors reference trace IDs without exposing stack traces.</li>
              </ul>
            </section>

            <section id="sec-7" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">7.0</span>
                Contact Form &amp; Privacy Requests
              </h2>
              <p className="mb-3">
                Users may submit feedback, inquiries, or privacy requests via <Link href="/support" className="text-[#4B9CD3] hover:underline">/support</Link>. Submissions enforce strict input limits (64KB ceiling, 5 requests per 10-minute window) and are never written to a local database.
              </p>
              <p>
                Privacy inquiries can also be sent directly to{' '}
                <a href="mailto:aakash@openplanetrisk.com" className="text-[#4B9CD3] hover:underline">
                  aakash@openplanetrisk.com
                </a>. Do not post personal emails or coordinates in public GitHub issues.
              </p>
            </section>

            <section id="sec-8" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">8.0</span>
                Browser Storage Inventory
              </h2>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li><strong className="text-white">localStorage:</strong> <code className="font-mono text-slate-200">op_consent_analytics</code>, <code className="font-mono text-slate-200">op_cookies_v1</code>, and <code className="font-mono text-slate-200">op_sync_state</code> (non-PII scenario UI preferences).</li>
                <li><strong className="text-white">sessionStorage:</strong> <code className="font-mono text-slate-200">hasSeenDesktopWarning</code>.</li>
                <li><strong className="text-white">Cookies:</strong> Optional NextAuth session cookie; <code className="font-mono text-slate-200">_ga</code> / <code className="font-mono text-slate-200">_gid</code> only upon explicit opt-in.</li>
              </ul>
            </section>

            <section id="sec-9" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">9.0</span>
                Data Retention, Deletion &amp; Rights
              </h2>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li><strong className="text-white">Browser storage:</strong> Clearable immediately by clearing browser cookies and localStorage.</li>
                <li><strong className="text-white">Server caches:</strong> Coordinate-keyed climate data expires via bounded TTL (24h–90d) and is unlinked from users.</li>
                <li><strong className="text-white">Account records:</strong> No user profile tables or registration databases exist in this repository.</li>
              </ul>
            </section>

            <section id="sec-10" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">10.0</span>
                Security Architecture
              </h2>
              <ul className="list-disc pl-5 space-y-2 text-[14.5px] text-slate-300">
                <li>Strict-Transport-Security (HSTS), X-Content-Type-Options, X-Frame-Options, Referrer-Policy, and Permissions-Policy headers.</li>
                <li>Rate limiting via SlowAPI on engine endpoints and IP throttling on <code className="font-mono text-slate-200">/api/contact</code>.</li>
                <li>Pydantic v2 schema validation across backend routes.</li>
              </ul>
            </section>

            <section id="sec-11" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">11.0</span>
                Regulatory Considerations &amp; Limitations
              </h2>
              <p className="mb-4">
                OpenPlanet follows privacy-by-design data minimization referencing EU GDPR and India&apos;s Digital Personal Data Protection Act, 2023 (DPDP Act). Privacy, data deletion, and stewardship inquiries may be directed to{' '}
                <a href="mailto:aakash@openplanetrisk.com" className="text-[#4B9CD3] hover:underline">
                  aakash@openplanetrisk.com
                </a>{' '}
                or via the <Link href="/support" className="text-[#4B9CD3] hover:underline">Support page</Link>.
              </p>
              <div className="p-4 rounded-lg bg-[#E89B3C]/10 border border-[#E89B3C]/25 text-[13.5px] text-[#F3F6FA] leading-relaxed">
                <strong>Compliance Disclaimer:</strong> Publishing this open-source policy does not constitute statutory legal certification. Final legal compliance rests with each deployment operator and their hosting configuration.
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
