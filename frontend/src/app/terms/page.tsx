import Link from 'next/link';

export const metadata = {
  title: 'Terms of Service — OpenPlanet',
  description: 'Terms governing use of OpenPlanet Climate Risk Intelligence Platform.',
};

const TERMS_SECTIONS = [
  { id: 'sec-1', num: '1.0', title: 'Nature of the Service — Educational Risk Intelligence' },
  { id: 'sec-2', num: '2.0', title: 'Limitation of Liability' },
  { id: 'sec-3', num: '3.0', title: 'Scientific Uncertainty & Data Provenance' },
  { id: 'sec-4', num: '4.0', title: 'Open-Source Licence & Acceptable Use' },
  { id: 'sec-5', num: '5.0', title: 'Analyst Summary Methodology' },
] as const;

export default function TermsPage() {
  return (
    <div className="min-h-screen font-sans bg-[#07090D] text-[#F3F6FA]">
      <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 lg:py-16">
        {/* Full-Width Document Header */}
        <header className="border-b border-white/[0.08] pb-8 mb-10">
          <h1 className="font-serif text-3xl lg:text-5xl font-medium tracking-tight text-[#F3F6FA] mb-4">
            Terms of Service
          </h1>
          <p className="font-sans text-[15px] leading-relaxed text-slate-300 max-w-3xl">
            OpenPlanet is an open-source research instrument providing directional climate risk intelligence derived from Copernicus ERA5 reanalysis archives, CMIP6 ensembles, and peer-reviewed epidemiology. By using this platform you agree to the terms below.
          </p>
          <p className="font-sans text-[12.5px] text-[#8490A1] mt-3">
            Document Ref OP-TOS-01 · Effective March 2026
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
              <nav aria-label="Terms of Service Table of Contents" className="space-y-1.5 border-l border-white/[0.08] pl-3">
                {TERMS_SECTIONS.map((s) => (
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
                Related Documents
              </p>
              <Link href="/privacy" className="block font-sans text-[13px] text-[#CBD5E1] hover:text-white">
                Privacy Policy →
              </Link>
              <Link href="/methodology" className="block font-sans text-[13px] text-[#CBD5E1] hover:text-white">
                Scientific Methodology →
              </Link>
              <Link href="/support" className="block font-sans text-[13px] text-[#CBD5E1] hover:text-white">
                Support &amp; Contact →
              </Link>
            </div>
          </aside>

          {/* Right Spacious Content Column */}
          <div className="min-w-0 max-w-none space-y-10 font-sans text-[15px] leading-[1.75] text-slate-300">
            <section id="sec-1" className="scroll-mt-24">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">1.0</span>
                Nature of the Service — Educational Risk Intelligence
              </h2>
              <p className="mb-3">
                OpenPlanet is a computational estimation engine, not a licensed financial, actuarial, or medical advisory service. Outputs serve as research-grade directional indicators for planning and education. All projections are:
              </p>
              <ul className="space-y-2 pl-5 border-l border-white/[0.10] text-[14.5px]">
                <li>Derived from published peer-reviewed models (Gasparrini 2017, Burke 2018, Stull 2011, Sherwood &amp; Huber 2010) with formulas exposed transparently.</li>
                <li>Sourced from public-domain archives including Copernicus C3S ERA5 reanalysis and CMIP6 ensembles.</li>
                <li>Evaluated through 2050, matching the validated CMIP6 projection horizon.</li>
                <li>Probabilistic estimates propagating 7-model CMIP6 HighResMIP P10–P90 climate forcing (with assumed fallback screening bands ±15% / ±8% only where spread is unavailable), not deterministic point forecasts.</li>
              </ul>
            </section>

            <section id="sec-2" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">2.0</span>
                Limitation of Liability
              </h2>
              <p className="mb-3">
                All outputs are provided strictly for informational, academic, and strategic planning purposes:
              </p>
              <ul className="space-y-2.5 pl-5 border-l border-white/[0.10] text-[14.5px]">
                <li>
                  <strong className="text-white">No financial advice:</strong> Projections do not constitute investment, insurance underwriting, or legal advice.
                </li>
                <li>
                  <strong className="text-white">No emergency reliance:</strong> OpenPlanet is not a real-time meteorological warning service and must never substitute for official civil-defense life-safety alerts.
                </li>
                <li>
                  <strong className="text-white">No warranty:</strong> The maintainers do not warrant absolute precision of upstream third-party datasets or external APIs.
                </li>
                <li>
                  <strong className="text-white">Liability cap:</strong> Neither contributors nor maintainers shall be liable for direct, indirect, or consequential damages arising from reliance on platform estimates.
                </li>
              </ul>
            </section>

            <section id="sec-3" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">3.0</span>
                Scientific Uncertainty &amp; Data Provenance
              </h2>
              <p>
                Primary data attributions include ERA5 reanalysis (Copernicus C3S / ECMWF, Hersbach et al. 2020), CMIP6 multi-model outputs (WCRP), and socioeconomic baselines (UN Population Division, World Bank, OpenStreetMap). Macro-environmental coefficients reflect inherent uncertainty from ensemble spread, spatial grid resolution, and future urban adaptation trajectories.
              </p>
            </section>

            <section id="sec-4" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">4.0</span>
                Open-Source Licence &amp; Acceptable Use
              </h2>
              <p className="mb-3">
                OpenPlanet software code is licensed under the <strong className="text-white">MIT License</strong> (Copyright &copy; 2026 Aakash Goswami); documentation and derived analytical outputs are shared under <strong className="text-white">CC-BY-4.0 (non-commercial / research tier)</strong> with attribution to underlying scientific data providers. Upstream constraints apply: <strong className="text-white">Open-Meteo</strong>&apos;s free API is non-commercial (commercial use requires a paid Open-Meteo license or self-hosted server); <strong className="text-white">WHO GHO</strong> schedules carry <strong className="text-white">CC BY-NC-SA 3.0 IGO</strong> (requiring swap to UN WPP CC BY 3.0 IGO prior to commercial monetization); redistributed <strong className="text-white">OpenStreetMap</strong> boundary/spatial exports carry <strong className="text-white">&copy; OpenStreetMap contributors, ODbL 1.0</strong>.
              </p>
              <p>
                Automated scraping designed to degrade service availability, bypass rate limits, or disrupt upstream geospatial APIs is prohibited. For maintainer or licensing inquiries, contact{' '}
                <a href="mailto:aakash@openplanetrisk.com" className="text-[#4B9CD3] hover:underline">
                  aakash@openplanetrisk.com
                </a>.
              </p>
            </section>

            <section id="sec-5" className="scroll-mt-24 border-t border-white/[0.08] pt-8">
              <h2 className="font-sans text-xl font-semibold text-white mb-3 flex items-baseline gap-2.5">
                <span className="font-mono text-[13px] text-[#4B9CD3]">5.0</span>
                Analyst Summary Methodology
              </h2>
              <p>
                Narrative summaries synthesize peer-reviewed geoscientific context anchored to the quantitative metrics computed for the queried coordinate. Always interpret narrative commentary alongside the tabulated confidence intervals and audit formulas.
              </p>
            </section>

            <footer className="pt-8 border-t border-white/[0.08] text-[12.5px] text-[#8490A1]">
              OpenPlanet Risk Intelligence · Copyright &copy; 2026 Aakash Goswami (aakash@openplanetrisk.com) · MIT License &amp; CC-BY-4.0 · Copernicus C3S (ECMWF), WCRP CMIP6, and OpenStreetMap contributors.
            </footer>
          </div>
        </div>
      </div>
    </div>
  );
}
