import type { Metadata } from 'next';
import { IBM_Plex_Sans, Noto_Sans_Mono } from 'next/font/google';
import localFont from 'next/font/local';
import './globals.css';
import 'katex/dist/katex.min.css';
import Navbar from '@/components/Navbar';
import SiteFooter from '@/components/SiteFooter';
import { Providers } from '@/components/Providers';
import { CookieBanner } from '@/components/CookieBanner';
import AnalyticsConsent from '@/components/AnalyticsConsent';

// ── Human-designed institutional font system ─────────────────────────────────
const ibmPlexSans = IBM_Plex_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-sans',
  display: 'swap',
});

const notoSansMono = Noto_Sans_Mono({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-mono',
  display: 'swap',
});

// Self-hosted to avoid Next.js 16 Turbopack + Vercel Google Font module-not-found regression
const newsreader = localFont({
  src: [
    { path: '../fonts/newsreader-latin-normal.woff2', weight: '400 600', style: 'normal' },
    { path: '../fonts/newsreader-latin-italic.woff2', weight: '400 600', style: 'italic' },
  ],
  variable: '--font-serif',
  display: 'swap',
});

export const metadata: Metadata = {
  metadataBase: new URL('https://www.openplanetrisk.com'),
  title: 'OpenPlanet | Climate Risk Intelligence',
  description: 'Research-grade heat risk projections for any city. Peer-reviewed methodology: Gasparrini 2017, Burke 2018, CMIP6. UNDRR PreventionWeb · Climatebase.',
  verification: { google: 'AteFZ_PNhw-ABwNOcaDMqNI6VD4Somp4TQ9xk7Eqmy8' },
  openGraph: {
    title: 'OpenPlanet | Climate Risk Intelligence',
    description: 'Research-grade heat risk projections for any city.',
    url: 'https://www.openplanetrisk.com',
    siteName: 'OpenPlanet',
    locale: 'en_US',
    type: 'website',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'OpenPlanet | Climate Risk Intelligence',
    description: 'Research-grade heat risk projections for any city.',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      className={`${ibmPlexSans.variable} ${notoSansMono.variable} ${newsreader.variable}`}
    >
      <head>
        <link rel="preconnect" href="https://basemaps.cartocdn.com" crossOrigin="anonymous" />
        <link rel="dns-prefetch" href="https://basemaps.cartocdn.com" />
      </head>
      <body className="font-sans antialiased min-h-screen overflow-x-hidden selection:bg-white/[0.10]"
            style={{ color: 'var(--text)', background: 'var(--canvas)' }}>

        <Providers>
          <div className="flex flex-col min-h-screen relative z-10 bg-[#07090D]">
            <Navbar />

            <main className="flex-1 min-h-0 flex flex-col">
              {children}
            </main>

            <SiteFooter />
          </div>
          <CookieBanner />
        </Providers>
        <AnalyticsConsent />
      </body>
    </html>
  );
}
