import Link from 'next/link';

export default function NotFound() {
  return (
    <section
      aria-labelledby="not-found-title"
      className="flex-1 w-full bg-[#07090D] text-[#F3F6FA] flex items-center justify-center px-6 py-20"
    >
      <div className="max-w-lg w-full text-center space-y-6 rounded-2xl border border-white/[0.08] bg-[#0D1117] p-8 sm:p-10">
        <p className="font-mono tabular-nums text-[12px] font-medium tracking-[0.18em] uppercase text-[#8B95A5]">
          HTTP 404
        </p>
        <div className="space-y-2.5">
          <h1
            id="not-found-title"
            className="font-serif text-3xl sm:text-4xl font-medium tracking-tight text-[#F3F6FA]"
          >
            Page not found
          </h1>
          <p className="font-sans text-[14.5px] leading-relaxed text-[#9AA5B4]">
            The coordinate, view, or document you requested doesn&apos;t exist on OpenPlanet. Choose one of the core sections below to continue your analysis.
          </p>
        </div>

        <nav
          aria-label="Recovery navigation"
          className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2"
        >
          <Link
            href="/"
            className="min-h-[44px] px-4 py-2.5 rounded-lg bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold inline-flex items-center justify-center transition-colors"
          >
            Home
          </Link>
          <Link
            href="/discover"
            className="min-h-[44px] px-4 py-2.5 rounded-lg border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] text-[#F3F6FA] font-sans text-[13px] font-medium inline-flex items-center justify-center transition-colors"
          >
            Discover Cities
          </Link>
          <Link
            href="/dashboard"
            className="min-h-[44px] px-4 py-2.5 rounded-lg border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] text-[#F3F6FA] font-sans text-[13px] font-medium inline-flex items-center justify-center transition-colors"
          >
            Dashboard
          </Link>
          <Link
            href="/methodology"
            className="min-h-[44px] px-4 py-2.5 rounded-lg border border-white/[0.12] bg-[#131922] hover:bg-[#19212D] text-[#F3F6FA] font-sans text-[13px] font-medium inline-flex items-center justify-center transition-colors"
          >
            Methodology
          </Link>
        </nav>
      </div>
    </section>
  );
}
