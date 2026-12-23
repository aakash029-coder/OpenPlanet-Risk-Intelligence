'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useSession, signOut, signIn } from 'next-auth/react';
import { usePathname } from 'next/navigation';
import { AUTH_PROVIDER_ID } from '@/lib/auth';
import BrandLogo from './BrandLogo';

const NAV_LINKS = [
  { href: '/', label: 'Home' },
  { href: '/discover', label: 'Discover' },
  { href: '/about', label: 'About' },
] as const;

export default function Navbar() {
  const { data: session } = useSession();
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isActive = (path: string) => pathname === path;

  return (
    <>
      <nav
        className="sticky top-0 left-0 right-0 z-50 h-14 shrink-0 bg-[#07090D] border-b border-white/[0.08]"
      >
        <div className="relative w-full max-w-[1440px] mx-auto h-full px-4 sm:px-6 lg:px-8 flex items-center justify-between">
        {/* Brand */}
        <Link
          href="/"
          className="flex items-center group shrink-0"
          onClick={() => setMobileOpen(false)}
          aria-label="OpenPlanet Risk Intelligence Home"
        >
          <BrandLogo size="md" />
        </Link>

        {/* Center nav — desktop */}
        <div className="hidden md:flex items-center gap-9 absolute left-1/2 -translate-x-1/2">
          {NAV_LINKS.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              className={`relative font-sans text-[13px] font-medium transition-colors duration-150 ${
                isActive(href)
                  ? 'text-[#F3F6FA]'
                  : 'text-[#9AA5B4] hover:text-[#F3F6FA]'
              }`}
            >
              {label}
              <span
                className="absolute -bottom-[19px] left-0 right-0 h-[2px] transition-opacity duration-150"
                style={{
                  background: '#F3F6FA',
                  opacity: isActive(href) ? 1 : 0,
                }}
              />
            </Link>
          ))}
        </div>

        {/* Right: auth + hamburger */}
        <div className="flex items-center gap-2 shrink-0">
          {session ? (
            <div className="hidden md:flex items-center gap-3 px-3 py-1.5 rounded-md border border-white/[0.08] bg-[#0D1117]">
              <span className="text-[12px] font-sans font-medium text-[#9AA5B4]">
                {session.user?.name?.split(' ')[0] || 'Operator'}
              </span>
              <div className="w-px h-3 bg-white/[0.12]" />
              <button
                onClick={() => signOut({ callbackUrl: '/' })}
                className="text-[12px] font-sans font-medium text-[#9AA5B4] hover:text-[#F3F6FA] transition-colors duration-150"
              >
                Log out
              </button>
            </div>
          ) : (
            <button
              onClick={() => signIn(AUTH_PROVIDER_ID)}
              className="hidden md:flex items-center px-3.5 py-1.5 rounded-md text-[13px] font-sans font-medium text-[#F3F6FA] bg-[#0D1117] border border-white/[0.10] hover:border-white/[0.20] hover:bg-[#131922] transition-colors duration-150"
              style={{ touchAction: 'manipulation' }}
            >
              Sign in
            </button>
          )}

          {/* Hamburger — 44×44 touch target */}
          <button
            className="md:hidden flex flex-col justify-center items-center w-11 h-11 gap-[5px] rounded-md transition-colors duration-150 hover:bg-white/[0.05]"
            onClick={() => setMobileOpen((p) => !p)}
            aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
            aria-expanded={mobileOpen}
            aria-controls="mobile-nav-menu"
            style={{ touchAction: 'manipulation' }}
          >
            <span
              className={`block w-5 h-[1.5px] rounded-full bg-[#CBD5E1] transition-all duration-200 ${
                mobileOpen ? 'rotate-45 translate-y-[6.5px]' : ''
              }`}
            />
            <span
              className={`block w-5 h-[1.5px] rounded-full bg-[#CBD5E1] transition-all duration-200 ${
                mobileOpen ? 'opacity-0 scale-x-0' : ''
              }`}
            />
            <span
              className={`block w-5 h-[1.5px] rounded-full bg-[#CBD5E1] transition-all duration-200 ${
                mobileOpen ? '-rotate-45 -translate-y-[6.5px]' : ''
              }`}
            />
          </button>
        </div>
        </div>
      </nav>

      {/* Mobile menu */}
      {mobileOpen && (
        <>
          <div
            className="fixed inset-0 z-40 bg-black/75 md:hidden"
            onClick={() => setMobileOpen(false)}
          />
          <div
            id="mobile-nav-menu"
            className="fixed top-14 left-0 right-0 z-50 md:hidden bg-[#07090D] border-b border-white/[0.08] animate-fadeSlideDown"
          >
            <div className="flex flex-col">
              {NAV_LINKS.map(({ href, label }) => (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setMobileOpen(false)}
                  className={`flex items-center px-6 min-h-[50px] font-sans text-[14px] font-medium border-b border-white/[0.08] transition-colors ${
                    isActive(href) ? 'text-[#F3F6FA] bg-[#0D1117]' : 'text-[#9AA5B4] hover:text-[#F3F6FA]'
                  }`}
                >
                  {label}
                </Link>
              ))}

              <div className="px-6 py-4">
                {session ? (
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-sans font-medium text-[#CBD5E1]">
                      {session.user?.name?.split(' ')[0] || 'Operator'}
                    </span>
                    <button
                      onClick={() => {
                        signOut({ callbackUrl: '/' });
                        setMobileOpen(false);
                      }}
                      className="text-[13px] font-sans font-medium px-3 py-2 rounded-md border border-white/[0.10] text-[#9AA5B4] hover:text-[#F3F6FA]"
                    >
                      Log out
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => {
                      signIn(AUTH_PROVIDER_ID);
                      setMobileOpen(false);
                    }}
                    className="w-full flex items-center justify-center min-h-[44px] rounded-md text-[13px] font-sans font-medium border border-white/[0.12] bg-[#0D1117] text-[#F3F6FA] hover:bg-[#131922]"
                    style={{ touchAction: 'manipulation' }}
                  >
                    Sign in
                  </button>
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
