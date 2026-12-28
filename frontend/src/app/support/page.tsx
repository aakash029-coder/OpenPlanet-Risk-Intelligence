'use client';

import React, { useState } from 'react';

const FAQS = [
  {
    q: 'What does OpenPlanet actually do?',
    a: 'OpenPlanet is a climate risk intelligence platform that provides high-resolution heat projections for any city on Earth. It estimates heat-related mortality, economic losses, and heatwave exposure using peer-reviewed epidemiological models, then lets you model the impact of interventions like urban tree cover and cool roofs.',
  },
  {
    q: 'Where does OpenPlanet get its climate data?',
    a: 'The engine uses ERA5 reanalysis data for baseline climatology and P95 thresholds (2011–2020 analytical delta baseline; three-decade trend cards span 1995–2024), and the offline 12-model NASA NEX-GDDP-CMIP6 v2.0 cube (native SSP2-4.5 / SSP5-8.5, 0.25° / ~25–28 km, CC0-1.0) for all 11,117 urban centres through 2050. Out-of-cube coordinates (>25 km), year >2050, or SSP1-2.6 fall back to the live 7-model CMIP6 HighResMIP ensemble via Open-Meteo (≥5/7 quorum). Socioeconomic attributes combine verified World Bank WDI / ILOSTAT / ICP PPP records, IEA / Pavanello (2021) AC anchors, and GHS-UCDB R2024A urban centres.',
  },
  {
    q: 'Are the projections deterministic predictions of the future?',
    a: 'No. They are research-grade statistical estimates under SSP2-4.5 and SSP5-8.5 pathways. Primary ranges propagate the 12-model NEX-GDDP-CMIP6 v2.0 P10–P90 inter-model climate forcing (7-model HighResMIP live fallback)—directional guidance for urban planning, not deterministic forecasts or financial advice.',
  },
  {
    q: 'Who is OpenPlanet designed for?',
    a: 'Municipal resilience planners, public health researchers, infrastructure analysts, and educators who need transparent, reproducible city-scale heat exposure data.',
  },
  {
    q: 'How accurate are the climate risk models?',
    a: 'Mortality follows Gasparrini et al. (2017, Lancet Planetary Health, β = 0.0801, LOOCV-calibrated S = ∞, AF_max = 0.65). Direct labor & macro economic loss follows Burke et al. (2018, Nature) combined with Dunne (2013)/Kjellstrom (2018)/Parsons (2021) WBGT labor productivity loss. Wet-bulb temperature uses co-occurring ERA5 daily-max WBT + CMIP6 delta (Stull 2011) with ≥31°C uncompensable limit (Vecellio et al. 2022) and 35°C survivability cap (Sherwood & Huber 2010; Raymond et al. 2020). Across the 20-event all-cause LOOCV mortality backtest, calibrated v2.4 achieves 54.3% MAPE / 54.0% MdAPE (9/20 within 2×), while short <10-day events undershoot acute spikes.',
  },
  {
    q: 'Can I export or audit the calculations?',
    a: 'Yes. Every city view exposes interactive formula derivations alongside Excel workbook exports and 12-page auditable PDF dossiers (plus an optional live NASA/USGS Landsat 8 & 9 100 m LST diagnostic toggle).',
  },
];

export default function SupportPage() {
  const [status, setStatus] = useState<'idle' | 'submitting' | 'success' | 'error'>('idle');
  const [errorMessage, setErrorMessage] = useState<string>('');
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setStatus('submitting');
    setErrorMessage('');
    const form = e.currentTarget;
    const formData = new FormData(form);

    const payload = {
      name: formData.get('name')?.toString() || '',
      email: formData.get('email')?.toString() || '',
      organization: formData.get('organization')?.toString() || '',
      category: formData.get('category')?.toString() || '',
      message: formData.get('message')?.toString() || '',
    };

    const configuredEndpoint = process.env.NEXT_PUBLIC_CONTACT_ENDPOINT?.trim();
    let endpoint = '/api/contact';
    if (configuredEndpoint) {
      if (configuredEndpoint.startsWith('/')) {
        endpoint = configuredEndpoint;
      } else if (typeof window !== 'undefined' && configuredEndpoint.startsWith(window.location.origin)) {
        endpoint = configuredEndpoint;
      }
    }

    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });

      const data = await response.json().catch(() => null);

      if (response.ok) {
        setStatus('success');
        form.reset();
      } else {
        setStatus('error');
        setErrorMessage(data?.error || 'Message failed to send. Please try again.');
      }
    } catch {
      setStatus('error');
      setErrorMessage('Network error connecting to contact service.');
    }
  };

  return (
    <div className="min-h-screen bg-[#07090D] text-[#F3F6FA] font-sans">
      <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-12 md:py-16 space-y-10">
        {/* Header */}
        <header className="border-b border-white/[0.08] pb-7">
          <h1
            className="font-serif font-medium tracking-[-0.015em] text-[#F3F6FA]"
            style={{ fontSize: 'clamp(1.9rem, 3.2vw, 2.75rem)' }}
          >
            Support &amp; Frequently Asked Questions
          </h1>
          <p className="font-sans text-[14.5px] text-[#9AA5B4] mt-2 max-w-2xl">
            Technical reference on data provenance, model scope, privacy requests, and direct maintainer support.
          </p>
        </header>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12">
          {/* Left: FAQ */}
          <div className="lg:col-span-7 space-y-5">
            <h2 className="font-sans text-[15px] font-semibold text-[#F3F6FA]">
              Frequently Asked Questions
            </h2>

            <div className="space-y-3">
              {FAQS.map((faq, idx) => (
                <div
                  key={idx}
                  className={`border rounded-lg transition-colors overflow-hidden ${
                    openFaq === idx
                      ? 'border-white/[0.16] bg-[#0D1117]'
                      : 'border-white/[0.08] bg-[#0D1117]/60 hover:border-white/[0.14]'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                    className="w-full text-left px-5 py-4 flex justify-between items-center gap-4 focus:outline-none"
                  >
                    <span className="font-sans text-[14px] font-medium text-[#F3F6FA]">
                      {faq.q}
                    </span>
                    <span
                      className={`text-lg text-[#9AA5B4] transition-transform duration-200 shrink-0 ${
                        openFaq === idx ? 'rotate-45 text-[#F3F6FA]' : ''
                      }`}
                    >
                      +
                    </span>
                  </button>

                  {openFaq === idx && (
                    <div className="px-5 pb-5 pt-3 border-t border-white/[0.06] font-sans text-[13.5px] leading-relaxed text-[#9AA5B4]">
                      {faq.a}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Right: Contact Form */}
          <div className="lg:col-span-5">
            <div className="rounded-lg border border-white/[0.08] bg-[#0D1117] p-6 md:p-7">
              <h2 className="font-sans text-[15px] font-semibold text-[#F3F6FA] mb-1">
                Contact Maintainers
              </h2>
              <p className="font-sans text-[12.5px] text-[#9AA5B4] mb-6">
                Submit bug reports, research inquiries, or privacy requests.
              </p>

              {status === 'success' ? (
                <div className="text-center py-10 space-y-4">
                  <div className="w-12 h-12 rounded-full bg-[#34B37E]/15 border border-[#34B37E]/30 flex items-center justify-center mx-auto text-[#34B37E]">
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5 13l4 4L19 7" />
                    </svg>
                  </div>
                  <h3 className="font-sans text-[16px] font-semibold text-[#F3F6FA]">Message sent</h3>
                  <p className="font-sans text-[13px] text-[#9AA5B4]">
                    Thank you for reaching out. We will respond as soon as possible.
                  </p>
                  <button
                    type="button"
                    onClick={() => setStatus('idle')}
                    className="px-5 py-2.5 rounded-md border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] text-[13px] font-sans font-medium text-[#F3F6FA] transition-colors"
                  >
                    Send Another Message
                  </button>
                </div>
              ) : (
                <form onSubmit={handleSubmit} className="space-y-4">
                  <div className="space-y-1.5">
                    <label htmlFor="support-name" className="block font-sans text-[12px] font-medium text-[#CBD5E1]">
                      Name *
                    </label>
                    <input
                      id="support-name"
                      type="text"
                      name="name"
                      required
                      placeholder="Jane Doe"
                      className="w-full h-10 px-3.5 rounded-md bg-[#131922] border border-white/[0.12] focus:border-white/[0.35] font-sans text-[13.5px] text-[#F3F6FA] placeholder-[#8490A1] outline-none transition-colors"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label htmlFor="support-email" className="block font-sans text-[12px] font-medium text-[#CBD5E1]">
                      Email *
                    </label>
                    <input
                      id="support-email"
                      type="email"
                      name="email"
                      required
                      placeholder="jane@institution.org"
                      className="w-full h-10 px-3.5 rounded-md bg-[#131922] border border-white/[0.12] focus:border-white/[0.35] font-sans text-[13.5px] text-[#F3F6FA] placeholder-[#8490A1] outline-none transition-colors"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label htmlFor="support-org" className="block font-sans text-[12px] font-medium text-[#CBD5E1]">
                      Organization (Optional)
                    </label>
                    <input
                      id="support-org"
                      type="text"
                      name="organization"
                      placeholder="University, Municipality, or Research Lab"
                      className="w-full h-10 px-3.5 rounded-md bg-[#131922] border border-white/[0.12] focus:border-white/[0.35] font-sans text-[13.5px] text-[#F3F6FA] placeholder-[#8490A1] outline-none transition-colors"
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label htmlFor="support-cat" className="block font-sans text-[12px] font-medium text-[#CBD5E1]">
                      Category *
                    </label>
                    <select
                      id="support-cat"
                      name="category"
                      required
                      defaultValue=""
                      className="w-full h-10 px-3.5 rounded-md bg-[#131922] border border-white/[0.12] focus:border-white/[0.35] font-sans text-[13.5px] text-[#F3F6FA] outline-none transition-colors cursor-pointer"
                    >
                      <option value="" disabled>Select an option…</option>
                      <option value="Feedback / Suggestion">Feedback / Suggestion</option>
                      <option value="Bug Report">Bug Report</option>
                      <option value="Data Question">Data Question</option>
                      <option value="Partnership / Collaboration">Partnership / Collaboration</option>
                      <option value="Privacy Request">Privacy Request (Data / Deletion)</option>
                      <option value="Other">Other</option>
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <label htmlFor="support-msg" className="block font-sans text-[12px] font-medium text-[#CBD5E1]">
                      Message *
                    </label>
                    <textarea
                      id="support-msg"
                      name="message"
                      required
                      rows={4}
                      placeholder="How can we help?"
                      className="w-full p-3.5 rounded-md bg-[#131922] border border-white/[0.12] focus:border-white/[0.35] font-sans text-[13.5px] text-[#F3F6FA] placeholder-[#8490A1] outline-none transition-colors resize-none leading-relaxed"
                    />
                  </div>

                  <p className="font-sans text-[12px] text-[#9AA5B4] leading-relaxed">
                    Privacy &amp; data requests: Select &ldquo;Privacy Request&rdquo; above or email{' '}
                    <a href="mailto:aakash@openplanetrisk.com" className="text-[#4B9CD3] hover:underline">
                      aakash@openplanetrisk.com
                    </a>
                    . Do not post personal details in public GitHub issues.
                  </p>

                  {status === 'error' && (
                    <div className="rounded-md bg-[#E05252]/10 border border-[#E05252]/30 px-3.5 py-2.5">
                      <p className="font-sans text-[12.5px] text-[#E05252]">
                        {errorMessage || 'Message failed to send. Please try again.'}
                      </p>
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={status === 'submitting'}
                    className="w-full h-11 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold disabled:opacity-50 transition-colors cursor-pointer"
                  >
                    {status === 'submitting' ? 'Sending Message…' : 'Send Message'}
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
