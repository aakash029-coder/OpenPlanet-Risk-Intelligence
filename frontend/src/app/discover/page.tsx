'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { Search, ArrowUpRight, MapPin } from 'lucide-react';
import {
  browseGlobalCities,
  searchLocalCities,
  cleanCityName,
  formatCityCountry,
  type KoppenFilter,
  type RegionFilter,
} from '@/lib/citySearch';

const CLIMATE_FILTERS: ReadonlyArray<{ id: KoppenFilter; label: string }> = [
  { id: 'ALL', label: 'All Climates' },
  { id: 'A', label: 'Tropical (A)' },
  { id: 'B', label: 'Arid (B)' },
  { id: 'C', label: 'Temperate (C)' },
  { id: 'D', label: 'Continental (D)' },
  { id: 'E', label: 'Polar / Alpine (E)' },
];

const REGION_FILTERS: ReadonlyArray<{ id: RegionFilter; label: string }> = [
  { id: 'GLOBAL', label: 'Global' },
  { id: 'Asia', label: 'Asia' },
  { id: 'Europe', label: 'Europe' },
  { id: 'Americas', label: 'Americas' },
  { id: 'Africa', label: 'Africa' },
  { id: 'Oceania', label: 'Oceania' },
];

export default function DiscoverPage() {
  const [query, setQuery] = useState('');
  const [koppenFilter, setKoppenFilter] = useState<KoppenFilter>('ALL');
  const [regionFilter, setRegionFilter] = useState<RegionFilter>('GLOBAL');

  const cities = useMemo(() => {
    const trimmed = query.trim();
    const filters = { koppenGroup: koppenFilter, region: regionFilter };
    if (!trimmed) {
      return browseGlobalCities(36, filters);
    }
    return searchLocalCities(trimmed, 36, filters);
  }, [query, koppenFilter, regionFilter]);

  const fallbackSuggestions = useMemo(
    () => (cities.length === 0 ? browseGlobalCities(6) : []),
    [cities.length],
  );

  const liveSearchQuery = query.trim();
  const liveDashboardHref = liveSearchQuery
    ? `/dashboard?${new URLSearchParams({ city: liveSearchQuery, year: '2050', ssp: 'SSP2-4.5' }).toString()}`
    : '/dashboard';

  return (
    <div className="w-full min-h-screen bg-[#07090D] text-[#F3F6FA]">
      <div className="w-full max-w-[1680px] mx-auto px-4 sm:px-6 lg:px-8 py-10 md:py-14 space-y-8">
        {/* Header */}
        <header className="border-b border-white/[0.08] pb-7 flex flex-col lg:flex-row lg:items-end justify-between gap-6">
          <div className="max-w-2xl">
            <h1
              className="font-serif font-medium tracking-[-0.015em] text-[#F3F6FA]"
              style={{ fontSize: 'clamp(1.9rem, 3.2vw, 2.75rem)' }}
            >
              Global City Explorer
            </h1>
            <p className="font-sans text-[14.5px] leading-relaxed text-[#9AA5B4] mt-2">
              Browse 11,117 offline EC JRC GHS-UCDB R2024A urban footprints across climate zones and hemispheres. Launch ERA5 (2011–2020) and 12-model NEX-GDDP-CMIP6 v2.0 projections (7-model HighResMIP fallback), adaptive H3 grids (r7–r9), optional NASA/USGS Landsat 8 &amp; 9 (100 m LST), and 12-page auditable PDF dossiers in one click.
            </p>
          </div>

          <Link
            href="/dashboard"
            className="px-4 py-2.5 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold inline-flex items-center gap-2 shrink-0 transition-colors w-fit"
          >
            <span>Open Dashboard</span>
            <ArrowUpRight size={14} />
          </Link>
        </header>

        {/* Controls: Search + Climate + Region Filters */}
        <section className="rounded-lg border border-white/[0.08] bg-[#0D1117] p-5 space-y-4">
          <div className="flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search
                size={15}
                className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#8490A1] pointer-events-none"
              />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                aria-label="Filter cities by name or country"
                placeholder="Search city or country (e.g., New Delhi, Sydney, Dublin)..."
                className="w-full h-10 pl-10 pr-4 rounded-md bg-[#131922] border border-white/[0.12] hover:border-white/[0.20] focus:border-white/[0.35] font-sans text-[13px] text-[#F3F6FA] placeholder-[#8490A1] outline-none transition-colors"
              />
            </div>

            <div className="font-sans tabular-nums text-[12.5px] text-[#9AA5B4]">
              Showing <span className="text-[#F3F6FA] font-semibold">{cities.length}</span> indexed cities
            </div>
          </div>

          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pt-3 border-t border-white/[0.06]">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-sans text-[12px] text-[#8490A1] mr-1.5">Climate:</span>
              {CLIMATE_FILTERS.map((cf) => (
                <button
                  key={cf.id}
                  type="button"
                  onClick={() => setKoppenFilter(cf.id)}
                  className={`px-2.5 py-1 rounded text-[12px] font-sans font-medium border transition-colors ${
                    koppenFilter === cf.id
                      ? 'bg-[#F8FAFC] text-[#07090D] border-[#F8FAFC]'
                      : 'bg-[#131922] text-[#9AA5B4] border-white/[0.08] hover:text-[#F3F6FA]'
                  }`}
                >
                  {cf.label}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-sans text-[12px] text-[#8490A1] mr-1.5">Region:</span>
              {REGION_FILTERS.map((rf) => (
                <button
                  key={rf.id}
                  type="button"
                  onClick={() => setRegionFilter(rf.id)}
                  className={`px-2.5 py-1 rounded text-[12px] font-sans font-medium border transition-colors ${
                    regionFilter === rf.id
                      ? 'bg-[#F8FAFC] text-[#07090D] border-[#F8FAFC]'
                      : 'bg-[#131922] text-[#9AA5B4] border-white/[0.08] hover:text-[#F3F6FA]'
                  }`}
                >
                  {rf.label}
                </button>
              ))}
            </div>
          </div>
        </section>

        {/* City Cards Grid OR helpful live-geocoding CTA + suggestions */}
        {cities.length === 0 ? (
          <div className="space-y-6">
            <div className="rounded-lg border border-white/[0.12] bg-[#0D1117] p-6 md:p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="font-sans text-[16px] font-semibold text-[#F3F6FA]">
                  {liveSearchQuery
                    ? `“${liveSearchQuery}” is outside the quick index`
                    : 'No indexed cities match that narrow filter pair'}
                </h2>
                <p className="font-sans text-[13px] text-[#9AA5B4] mt-1">
                  OpenPlanet geocodes any town, district, or municipality globally via Open-Meteo &amp; OpenStreetMap directly inside the Dashboard.
                </p>
              </div>
              <div className="flex items-center gap-2.5 shrink-0">
                {liveSearchQuery && (
                  <Link
                    href={liveDashboardHref}
                    className="px-4 py-2.5 rounded-md bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold inline-flex items-center gap-2 transition-colors"
                  >
                    <span>Analyze &ldquo;{liveSearchQuery}&rdquo; live in Dashboard</span>
                    <ArrowUpRight size={14} />
                  </Link>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setQuery('');
                    setKoppenFilter('ALL');
                    setRegionFilter('GLOBAL');
                  }}
                  className="px-4 py-2.5 rounded-md border border-white/[0.12] bg-[#131922] text-[13px] font-sans font-medium text-[#F3F6FA] hover:bg-[#19212D] transition-colors"
                >
                  Show All Global Cities
                </button>
              </div>
            </div>

            {fallbackSuggestions.length > 0 && (
              <div>
                <p className="font-sans text-[13px] font-medium text-[#9AA5B4] mb-3">
                  Suggested global hubs
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                  {fallbackSuggestions.map((city) => {
                    const displayName = formatCityCountry(cleanCityName(city.name), city.country);
                    const href = `/dashboard?${new URLSearchParams({
                      city: displayName,
                      lat: String(city.latitude),
                      lng: String(city.longitude),
                      year: '2050',
                      ssp: 'SSP2-4.5',
                    }).toString()}`;
                    return (
                      <Link
                        key={city.id}
                        href={href}
                        className="group rounded-lg border border-white/[0.08] bg-[#0D1117] hover:border-white/[0.20] hover:bg-[#131922] p-5 flex flex-col justify-between gap-4 transition-colors"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 text-[#9AA5B4] mb-1">
                              <MapPin size={12} className="shrink-0" />
                              <span className="font-sans text-[11.5px] truncate">
                                {city.region ?? 'Global'} · {city.hemisphere === 'S' ? 'Southern' : 'Northern'} Hemisphere
                              </span>
                            </div>
                            <h3 className="font-sans text-[16px] font-semibold text-[#F3F6FA] group-hover:text-white truncate">
                              {displayName}
                            </h3>
                          </div>
                          {city.koppenGroup && (
                            <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded border border-white/[0.10] bg-[#07090D] text-[#CBD5E1] shrink-0">
                              {city.koppenGroup}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center justify-between pt-3 border-t border-white/[0.06]">
                          <p className="font-mono tabular-nums text-[11px] text-[#8490A1]">
                            {Math.abs(city.latitude).toFixed(2)}°{city.latitude >= 0 ? 'N' : 'S'},{' '}
                            {Math.abs(city.longitude).toFixed(2)}°{city.longitude >= 0 ? 'E' : 'W'}
                          </p>
                          <span className="font-sans text-[12px] font-medium text-[#CBD5E1] group-hover:text-white inline-flex items-center gap-1 shrink-0">
                            Analyze <ArrowUpRight size={13} />
                          </span>
                        </div>
                      </Link>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {cities.map((city) => {
              const displayName = formatCityCountry(cleanCityName(city.name), city.country);
              const href = `/dashboard?${new URLSearchParams({
                city: displayName,
                lat: String(city.latitude),
                lng: String(city.longitude),
                year: '2050',
                ssp: 'SSP2-4.5',
              }).toString()}`;

              return (
                <Link
                  key={city.id}
                  href={href}
                  className="group rounded-lg border border-white/[0.08] bg-[#0D1117] hover:border-white/[0.20] hover:bg-[#131922] p-5 flex flex-col justify-between gap-4 transition-colors"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-[#9AA5B4] mb-1">
                        <MapPin size={12} className="shrink-0" />
                        <span className="font-sans text-[11.5px] truncate">
                          {city.region ?? 'Global'} · {city.hemisphere === 'S' ? 'Southern' : 'Northern'} Hemisphere
                        </span>
                      </div>
                      <h2 className="font-sans text-[16px] font-semibold text-[#F3F6FA] group-hover:text-white truncate">
                        {displayName}
                      </h2>
                    </div>
                    {city.koppenGroup && (
                      <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded border border-white/[0.10] bg-[#07090D] text-[#CBD5E1] shrink-0">
                        {city.koppenGroup}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center justify-between pt-3 border-t border-white/[0.06]">
                    <div>
                      <p className="font-sans text-[12px] text-[#9AA5B4]">
                        {city.climateTag || 'Climate telemetry indexed'}
                      </p>
                      <p className="font-mono tabular-nums text-[11px] text-[#8490A1] mt-0.5">
                        {Math.abs(city.latitude).toFixed(2)}°{city.latitude >= 0 ? 'N' : 'S'},{' '}
                        {Math.abs(city.longitude).toFixed(2)}°{city.longitude >= 0 ? 'E' : 'W'}
                      </p>
                    </div>
                    <span className="font-sans text-[12px] font-medium text-[#CBD5E1] group-hover:text-white inline-flex items-center gap-1 shrink-0">
                      Analyze
                      <ArrowUpRight size={13} />
                    </span>
                  </div>
                </Link>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
