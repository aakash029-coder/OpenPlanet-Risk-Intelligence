'use client';

import React from 'react';
import Link from 'next/link';
import BrandLogo from './BrandLogo';
import { openConsentSettings } from './AnalyticsConsent';

const NAV_COLS = [
  {
    heading: 'Product',
    links: [
      { label: 'Dashboard', href: '/dashboard' },
      { label: 'Methodology', href: '/methodology' },
      { label: 'About', href: '/about' },
    ],
  },
  {
    heading: 'Research',
    links: [
      {
        label: 'Zenodo Publication',
        href: 'https://doi.org/10.5281/zenodo.19341384',
        external: true,
      },
      {
        label: 'Source Code',
        href: 'https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence',
        external: true,
      },
      {
        label: 'UNDRR PreventionWeb',
        href: 'https://www.preventionweb.net/organization/openplanet-risk-intelligence',
        external: true,
      },
    ],
  },
  {
    heading: 'Legal',
    links: [
      { label: 'Privacy', href: '/privacy' },
      { label: 'Terms', href: '/terms' },
      { label: 'Support', href: '/support' },
    ],
  },
] as const;

export default function SiteFooter() {
  return (
    <footer className="mt-auto relative z-30 border-t border-white/[0.08] bg-[#06080B]">
      {/* Main 4-column institutional grid */}
      <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 pt-10 sm:pt-12 pb-8 sm:pb-10 grid grid-cols-1 lg:grid-cols-[1.5fr_2.5fr] gap-8 lg:gap-12">
        {/* Brand column */}
        <div className="flex flex-col gap-4">
          <Link href="/" className="w-fit" aria-label="OpenPlanet Risk Intelligence">
            <BrandLogo size="sm" />
          </Link>

          <p className="font-sans text-[13px] leading-relaxed text-[#9AA5B4] max-w-[300px]">
            OpenPlanet v2.4 — heat risk across 11,117 GHS-UCDB R2024A urban footprints. ERA5 (2011–2020) + 12-model NEX-GDDP-CMIP6 v2.0 (7-model HighResMIP fallback), WorldCover 10 m, optional Landsat 8/9 LST, and 12-page auditable PDF dossiers.
          </p>

          <div className="flex items-center gap-2.5 pt-1">
            <a
              href="https://www.linkedin.com/company/openplanet-climate/"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="OpenPlanet LinkedIn"
              className="flex items-center justify-center w-9 h-9 sm:w-8 sm:h-8 rounded-md border border-white/[0.08] bg-[#0D1117] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.18] transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24">
                <path
                  fillRule="evenodd"
                  d="M19 0h-14c-2.761 0-5 2.239-5 5v14c0 2.761 2.239 5 5 5h14c2.762 0 5-2.239 5-5v-14c0-2.761-2.238-5-5-5zm-11 19h-3v-11h3v11zm-1.5-12.268c-.966 0-1.75-.79-1.75-1.764s.784-1.764 1.75-1.764 1.75.79 1.75 1.764-.783 1.764-1.75 1.764zm13.5 12.268h-3v-5.604c0-3.368-4-3.113-4 0v5.604h-3v-11h3v1.765c1.396-2.586 7-2.777 7 2.476v6.759z"
                  clipRule="evenodd"
                />
              </svg>
            </a>
            <a
              href="https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="OpenPlanet GitHub"
              className="flex items-center justify-center w-9 h-9 sm:w-8 sm:h-8 rounded-md border border-white/[0.08] bg-[#0D1117] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.18] transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="currentColor" viewBox="0 0 24 24">
                <path d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0024 12c0-6.63-5.37-12-12-12z" />
              </svg>
            </a>
          </div>
        </div>

        {/* Link columns — compact 2-col on mobile, 3-col on tablet+ */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-8">
          {NAV_COLS.map((col) => (
            <div key={col.heading} className="flex flex-col gap-3">
              <p className="font-sans text-[12px] font-semibold uppercase tracking-[0.08em] text-[#8490A1]">
                {col.heading}
              </p>
              <ul className="flex flex-col gap-2.5">
                {col.links.map((link) => (
                  <li key={link.label}>
                    {'external' in link && link.external ? (
                      <a
                        href={link.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-sans text-[13px] text-[#9AA5B4] hover:text-[#F3F6FA] transition-colors inline-flex items-center gap-1.5 group"
                      >
                        {link.label}
                        <svg
                          className="w-3 h-3 opacity-40 group-hover:opacity-80 transition-opacity shrink-0"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.6"
                          viewBox="0 0 24 24"
                        >
                          <path
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            d="M4.5 19.5l15-15m0 0H8.25m11.25 0v11.25"
                          />
                        </svg>
                      </a>
                    ) : (
                      <Link
                        href={link.href}
                        className="font-sans text-[13px] text-[#9AA5B4] hover:text-[#F3F6FA] transition-colors"
                      >
                        {link.label}
                      </Link>
                    )}
                  </li>
                ))}
                {col.heading === 'Legal' && (
                  <li>
                    <button
                      type="button"
                      onClick={openConsentSettings}
                      className="font-sans text-[13px] text-left text-[#9AA5B4] hover:text-[#F3F6FA] transition-colors cursor-pointer"
                    >
                      Cookie Settings
                    </button>
                  </li>
                )}
              </ul>
            </div>
          ))}
        </div>
      </div>

      {/* Bottom attribution line */}
      <div className="w-full max-w-[1440px] mx-auto px-4 sm:px-6 lg:px-8 py-5 border-t border-white/[0.08] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 sm:gap-3">
        <p className="font-sans text-[12px] text-[#8490A1]">
          MIT (code) · CC0-1.0 (NEX-GDDP-CMIP6 v2.0) · Copernicus ERA5 · CC-BY-4.0 (GHS-UCDB/WDI/Aqueduct/WorldCover) · Open-Meteo NC tier fallback-only · © OpenStreetMap contributors (ODbL 1.0)
        </p>
        <p className="font-sans tabular-nums text-[11px] text-[#8490A1] shrink-0">
          Gasparrini 2017 · Burke 2018 · Stull 2011
        </p>
      </div>
    </footer>
  );
}
