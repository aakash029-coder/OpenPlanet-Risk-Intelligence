'use client';

import React, { useEffect } from 'react';
import Link from 'next/link';

export default function GlobalRouteError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error('[AppError]', error);
  }, [error]);

  return (
    <section
      role="alert"
      aria-labelledby="route-error-title"
      className="flex-1 w-full bg-[#07090D] text-[#F3F6FA] flex items-center justify-center px-6 py-20"
    >
      <div className="max-w-lg w-full text-center space-y-6 rounded-2xl border border-white/[0.08] bg-[#0D1117] p-8 sm:p-10">
        <p className="font-mono text-[12px] font-medium tracking-[0.18em] uppercase text-[#E05252]">
          Application Error
        </p>
        <div className="space-y-2.5">
          <h1
            id="route-error-title"
            className="font-serif text-3xl sm:text-4xl font-medium tracking-tight text-[#F3F6FA]"
          >
            Something went wrong
          </h1>
          <p className="font-sans text-[14.5px] leading-relaxed text-[#9AA5B4]">
            An unexpected rendering or data error interrupted this page. You can retry the view or navigate back to a safe route below.
          </p>
          {error?.digest && (
            <p className="font-mono tabular-nums text-[11.5px] text-[#8B95A5]">
              Reference ID: {error.digest}
            </p>
          )}
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-2.5 pt-1">
          <button
            type="button"
            onClick={() => reset()}
            className="min-h-[44px] px-5 py-2.5 rounded-lg bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold transition-colors"
          >
            Try Again
          </button>
          <Link
            href="/dashboard"
            className="min-h-[44px] px-5 py-2.5 rounded-lg border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] text-[#F3F6FA] font-sans text-[13px] font-medium inline-flex items-center justify-center transition-colors"
          >
            Open Dashboard
          </Link>
        </div>

        <nav
          aria-label="Fallback navigation"
          className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 pt-3 border-t border-white/[0.08] font-sans text-[13px] text-[#9AA5B4]"
        >
          <Link href="/" className="hover:text-[#F3F6FA] transition-colors">
            Home
          </Link>
          <Link href="/discover" className="hover:text-[#F3F6FA] transition-colors">
            Discover
          </Link>
          <Link href="/methodology" className="hover:text-[#F3F6FA] transition-colors">
            Methodology
          </Link>
        </nav>
      </div>
    </section>
  );
}
