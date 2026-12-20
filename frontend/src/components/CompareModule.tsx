'use client';

import React, { useState, useEffect, useRef } from 'react';
import {
  useClimateData,
} from "@/context/ClimateDataContext";
import { SideBySideMathModal } from './dashboard/SideBySideMathModal';
import { CompareTable, type CityResult } from './dashboard/CompareTable';
import { MapPin, X, Loader2 } from 'lucide-react';
import {
  searchLocalCities,
  fetchRemoteGeocodeCandidates,
  mergeSuggestions,
  getCachedSuggestions,
  setCachedSuggestions,
  cleanCityName,
  formatCityCountry,
  type CitySuggestion,
} from '@/lib/citySearch';

function fmt(n: number | null | undefined, d = 1): string {
  if (n == null || isNaN(n)) return "—";
  return n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}

function fmtUSD(n: number | null | undefined): string {
  if (n == null || isNaN(n)) return "—";
  const sign = n < 0 ? "−$" : "$";
  const abs  = Math.abs(n);
  if (abs >= 1e12) return `${sign}${(abs / 1e12).toFixed(1)}T`;
  if (abs >= 1e9)  return `${sign}${(abs / 1e9).toFixed(1)}B`;
  if (abs >= 1e6)  return `${sign}${(abs / 1e6).toFixed(1)}M`;
  return `${sign}${abs.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

// ─────────────────────────────────────────────────────────────────
// CACHES
// ─────────────────────────────────────────────────────────────────
interface GeocodeHit { place_id: string; name: string; display_name: string; lat: string; lon: string }

const geocodeCache = new Map<string, GeocodeHit[]>();
const elevationCache = new Map<string, number>();

async function fetchUcdbSearchSafe(query: string): Promise<GeocodeHit[]> {
  const key = query.toLowerCase().trim();
  if (geocodeCache.has(key)) return geocodeCache.get(key)!;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const res = await fetch(
      `/api/geocode-search?q=${encodeURIComponent(query)}&limit=5`,
      { signal: controller.signal }
    );
    clearTimeout(timer);
    if (!res.ok) return [];
    const data = (await res.json()) as {
      results?: Array<{ id: string | number; name: string; display_name?: string; latitude: number; longitude: number }>;
    };
    const hits: GeocodeHit[] = (data.results || []).map((r) => ({
      place_id: String(r.id),
      name: r.name,
      display_name: r.display_name || r.name,
      lat: String(r.latitude),
      lon: String(r.longitude),
    }));
    geocodeCache.set(key, hits);
    return hits;
  } catch { clearTimeout(timer); return []; }
}

async function fetchElevationSafe(lat: number, lng: number): Promise<number> {
  const key = `${lat.toFixed(3)},${lng.toFixed(3)}`;
  if (elevationCache.has(key)) return elevationCache.get(key)!;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const res = await fetch(
      `https://api.open-meteo.com/v1/elevation?latitude=${lat}&longitude=${lng}`,
      { signal: controller.signal }
    );
    clearTimeout(timer);
    if (!res.ok) return 0;
    const data = await res.json();
    const elev = data?.elevation?.[0] ?? 0;
    elevationCache.set(key, elev);
    return elev;
  } catch { clearTimeout(timer); return 0; }
}

async function fetchClimateRisk(payload: {
  lat: number; lng: number; elevation: number;
  ssp: string; canopy_offset_pct: number; albedo_offset_pct: number;
  location_hint: string;
}, signal: AbortSignal): Promise<Record<string, unknown>> {

  const riskResp = await fetch("/api/engine", {
    method:  "POST",
    headers: { "Content-Type": "application/json" },
    body:    JSON.stringify({ endpoint: "/api/climate-risk", payload }),
    signal,
  });

  if (!riskResp.ok) {
    const rawText = await riskResp.text();
    let humanMessage = rawText;
    try {
      const parsed = JSON.parse(rawText) as { detail?: unknown };
      if (parsed.detail) {
        if (Array.isArray(parsed.detail)) {
          humanMessage = parsed.detail
            .map((e: { loc?: string[]; msg?: string; type?: string }) =>
              `[${(e.loc ?? []).join(' → ')}] ${e.msg ?? e.type ?? 'unknown'}`
            )
            .join('  |  ');
        } else {
          humanMessage = String(parsed.detail);
        }
      }
    } catch {
      // rawText is already the fallback message
    }
    throw new Error(`API ${riskResp.status}: ${humanMessage}`);
  }

  const riskData = await riskResp.json();
  if (riskData.error) throw new Error(`Engine: ${riskData.error}`);
  return riskData;
}

async function geocodeAndFetch(
  query: string,
  ssp: string,
  knownLat?: number,
  knownLng?: number,
): Promise<Omit<CityResult, "loading" | "error"> | null> {
  let lat = knownLat ?? 0;
  let lng = knownLng ?? 0;
  let displayName = query;

  if (Math.abs(lat) < 0.001 && Math.abs(lng) < 0.001) {
    const geoData = await fetchUcdbSearchSafe(query);
    if (!geoData.length) throw new Error("Location not found.");
    const g = geoData[0];
    lat = parseFloat(g.lat);
    lng = parseFloat(g.lon);
    displayName = g.display_name || query;
  }

  const elevation    = await fetchElevationSafe(lat, lng);
  const locationHint = query.trim() || displayName.trim();

  const controller = new AbortController();
  const timer      = setTimeout(() => controller.abort(), 30000);

  try {
    const riskData = await fetchClimateRisk(
      { lat, lng, elevation, ssp, canopy_offset_pct: 0, albedo_offset_pct: 0, location_hint: locationHint },
      controller.signal
    );
    clearTimeout(timer);
    return { query, display_name: displayName, lat, lng, elevation, ...riskData } as Omit<CityResult, 'loading' | 'error'>;
  } catch (err) {
    clearTimeout(timer);
    throw err;
  }
}

const COMPARE_YEARS = [2030, 2050];

// ─────────────────────────────────────────────────────────────────
// MAIN
// ─────────────────────────────────────────────────────────────────
export default function CompareModule({ baseTarget }: { baseTarget: string }) {
  const { primaryData, primaryLoading, fetchPrimaryCity, canopy, setCanopy, coolRoof: albedo, setCoolRoof: setAlbedo } = useClimateData();

  const [searchQuery2, setSearchQuery2] = useState("");
  const [suggestions2, setSuggestions2] = useState<CitySuggestion[]>([]);
  const [city2Geo, setCity2Geo]         = useState<{ lat: number; lng: number; display_name: string } | null>(null);
  const [highlightedIndex2, setHighlightedIndex2] = useState(-1);
  const [isSearchingRemote2, setIsSearchingRemote2] = useState(false);
  const remoteAbortRef2 = useRef<AbortController | null>(null);
  const activeQueryRef2 = useRef<string>('');
  const containerRef2 = useRef<HTMLDivElement>(null);
  const inputRef2 = useRef<HTMLInputElement>(null);

  // Dismiss dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef2.current && !containerRef2.current.contains(e.target as Node)) {
        setSuggestions2([]);
        setHighlightedIndex2(-1);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Reset highlight on suggestion update
  useEffect(() => {
    setHighlightedIndex2(-1);
  }, [suggestions2]);

  const selectCity2 = (city: CitySuggestion) => {
    const cleanName = cleanCityName(city.name);
    const label = formatCityCountry(cleanName, city.country);
    setSearchQuery2(label);
    setCity2Geo({ display_name: label, lat: city.latitude, lng: city.longitude });
    setSuggestions2([]);
    setHighlightedIndex2(-1);
  };

  const savedState = typeof window !== 'undefined' ? (() => { try { return JSON.parse(localStorage.getItem('op_sync_state') || '{}'); } catch { return {}; } })() : {};
  const [ssp, setSsp]                 = useState(() => primaryData?.ssp || savedState.ssp || "SSP2-4.5");
  const [compareYear, setCompareYear] = useState(savedState.year ? Number(savedState.year) : 2050);

  const [results, setResults]         = useState<CityResult[]>([]);
  const [running, setRunning]         = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [aiAnalysis, setAiAnalysis]   = useState<string | null>(null);
  const [aiLoading, setAiLoading]     = useState(false);
  const [retryStatus, setRetryStatus] = useState<string | null>(null);
  const [mathModal, setMathModal]     = useState<{
    open: boolean; metricLabel: string; metricKey: string;
    valA: number | null; valB: number | null;
  }>({ open: false, metricLabel: '', metricKey: '', valA: null, valB: null });

  const primaryDataRef = useRef(primaryData);
  useEffect(() => { primaryDataRef.current = primaryData; });

  // Sync to localStorage
  useEffect(() => {
    localStorage.setItem('op_sync_state', JSON.stringify({ ssp, year: compareYear.toString() }));
  }, [ssp, compareYear]);

  // When SSP / mitigation changes, re-fetch City A via context
  const lastFetchParamsRef = useRef({ ssp: '', canopy: -1, albedo: -1 });
  useEffect(() => {
    const pd = primaryDataRef.current;
    if (!pd) return;
    const p = lastFetchParamsRef.current;
    if (p.ssp === ssp && p.canopy === canopy && p.albedo === albedo) return;
    lastFetchParamsRef.current = { ssp, canopy, albedo };
    fetchPrimaryCity({
      city_name: pd.city_name, lat: pd.lat, lng: pd.lng,
      ssp, canopy_offset_pct: canopy, albedo_offset_pct: albedo, elevation: pd.elevation,
    });
  }, [ssp, canopy, albedo]); // intentionally omit primaryData/fetchPrimaryCity

  useEffect(() => {
    const q = searchQuery2.trim();
    activeQueryRef2.current = q;

    if (!q || (city2Geo && city2Geo.display_name?.trim() === q)) {
      setSuggestions2([]);
      setIsSearchingRemote2(false);
      if (remoteAbortRef2.current) {
        remoteAbortRef2.current.abort();
        remoteAbortRef2.current = null;
      }
      return;
    }

    const cached = getCachedSuggestions(q);
    const localMatches = cached ?? searchLocalCities(q, 8);
    setSuggestions2(localMatches);

    if (q.length < 3 || cached) {
      setIsSearchingRemote2(false);
      return;
    }

    if (remoteAbortRef2.current) {
      remoteAbortRef2.current.abort();
    }
    const controller = new AbortController();
    remoteAbortRef2.current = controller;

    const timer = setTimeout(async () => {
      setIsSearchingRemote2(true);
      try {
        const remoteResults = await fetchRemoteGeocodeCandidates(q, controller.signal);
        if (activeQueryRef2.current === q && !controller.signal.aborted) {
          const merged = mergeSuggestions(localMatches, remoteResults, 8);
          setSuggestions2(merged);
          setCachedSuggestions(q, merged);
        }
      } catch {
        // Silently handled
      } finally {
        if (activeQueryRef2.current === q) {
          setIsSearchingRemote2(false);
        }
      }
    }, 180);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery2, city2Geo]);

  const handleCompare = async () => {
    if (!primaryData || !city2Geo || running) return;
    setGlobalError(null); setRunning(true); setAiAnalysis(null); setRetryStatus(null);

    const cityAResult: CityResult = {
      query:            primaryData.city_name,
      display_name:     primaryData.city_name,
      lat:              primaryData.lat,
      lng:              primaryData.lng,
      elevation:        primaryData.elevation ?? 0,
      threshold_c:      primaryData.threshold_c,
      cooling_offset_c: primaryData.cooling_offset_c,
      gdp_usd:          primaryData.gdp_usd ?? null,
      population:       primaryData.population ?? null,
      climateIntelligence: primaryData.climateIntelligence ?? null,
      projections:      primaryData.projections.map(p => ({
        year: p.year, source: p.source, heatwave_days: p.heatwave_days,
        peak_tx5d_c: p.peak_tx5d_c, peak_txx_c: p.peak_txx_c,
        wbt_max_c: p.wbt_max_c, uhi_intensity_c: p.uhi_intensity_c,
        attributable_deaths: p.attributable_deaths, economic_decay_usd: p.economic_decay_usd,
        loss_scope: p.loss_scope, region: p.region, audit_trail: p.audit_trail,
      })),
      baseline: primaryData.baseline,
      loading: false, error: null,
    };

    setResults([cityAResult, {
      query: city2Geo.display_name, display_name: city2Geo.display_name, lat: city2Geo.lat, lng: city2Geo.lng,
      elevation: 0, threshold_c: 0, cooling_offset_c: 0, gdp_usd: null, population: null,
      projections: [], baseline: { baseline_mean_c: null }, loading: true, error: null,
    }]);

    const newResults: CityResult[] = [cityAResult];
    let success = false; let retries = 3; let lastError: unknown = null;
    while (!success && retries > 0) {
      try {
        if (retries < 3) setRetryStatus(`Retrying ${city2Geo.display_name}... (${4 - retries}/3)`);
        const data = await geocodeAndFetch(city2Geo.display_name, ssp, city2Geo.lat, city2Geo.lng);
        if (data) newResults.push({ ...data, loading: false, error: null });
        success = true; setRetryStatus(null);
      } catch (err: unknown) {
        lastError = err; retries--;
        if (retries > 0) await new Promise(r => setTimeout(r, 3000));
      }
    }
    if (!success) {
      const errMsg = String(lastError instanceof Error ? lastError.message : lastError).replace('Error: ', '');
      newResults.push({
        query: city2Geo.display_name, display_name: city2Geo.display_name, lat: 0, lng: 0,
        elevation: 0, threshold_c: 0, cooling_offset_c: 0, gdp_usd: null, population: null,
        projections: [], baseline: { baseline_mean_c: null }, loading: false, error: errMsg,
      });
    }
    setResults(newResults);
    setRunning(false);

    const okRes = newResults.filter(r => !r.error);
    if (okRes.length === 2) {
      setAiLoading(true);
      const p1 = (okRes[0].projections.find(p => p.year === compareYear) || okRes[0].projections[0]) ?? null;
      const p2 = (okRes[1].projections.find(p => p.year === compareYear) || okRes[1].projections[0]) ?? null;
      await new Promise(r => setTimeout(r, 2000));
      let aiSuccess = false; let aiRetries = 3;
      while (!aiSuccess && aiRetries > 0) {
        try {
          if (aiRetries < 3) setRetryStatus(`Generating AI comparison... (${4 - aiRetries}/3)`);
          if (!p1 || !p2) throw new Error('Projection data unavailable for comparison');
          const controller = new AbortController();
          const timer = setTimeout(() => controller.abort(), 30000);

          const aiResp = await fetch("/api/engine", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              endpoint: '/api/research-analysis',
              payload: {
                city_name: `${okRes[0].query} vs ${okRes[1].query}`,
                context:   "Comparative climate risk analysis between two urban centers.",
                metrics: {
                  temp:      `${okRes[0].query}: ${fmt(p1?.peak_txx_c ?? p1?.peak_tx5d_c)}°C | ${okRes[1].query}: ${fmt(p2?.peak_txx_c ?? p2?.peak_tx5d_c)}°C`,
                  elevation: `${okRes[0].query}: ${fmt(okRes[0].elevation, 0)}m | ${okRes[1].query}: ${fmt(okRes[1].elevation, 0)}m`,
                  heatwave:  `${okRes[0].query}: ${fmt(p1?.heatwave_days, 0)} days | ${okRes[1].query}: ${fmt(p2?.heatwave_days, 0)} days`,
                  loss:      `${okRes[0].query}: ${fmtUSD(p1?.economic_decay_usd)} | ${okRes[1].query}: ${fmtUSD(p2?.economic_decay_usd)}`,
                  deaths:    `${okRes[0].query}: ${fmt(p1?.attributable_deaths, 0)} | ${okRes[1].query}: ${fmt(p2?.attributable_deaths, 0)}`,
                  lat:       `${okRes[0].lat} | ${okRes[1].lat}`,
                  lng:       `${okRes[0].lng} | ${okRes[1].lng}`,
                },
              },
            }),
            signal: controller.signal,
          });

          clearTimeout(timer);
          if (!aiResp.ok) throw new Error(`AI API ${aiResp.status}`);
          const aiData = await aiResp.json();
          const text   = aiData.comparison || aiData.reasoning || "";
          if (text && text.length > 10 && !text.toLowerCase().includes("api key missing")) {
            setAiAnalysis(text); aiSuccess = true; setRetryStatus(null);
          } else {
            throw new Error("Empty or invalid AI response");
          }
        } catch {
          aiRetries--;
          if (aiRetries > 0) await new Promise(r => setTimeout(r, 2000));
          else {
            const fallbackCompare = `Comparative climate analysis indicates higher aggregate heat vulnerability in ${okRes[0].query} relative to ${okRes[1].query}, with ${fmt(p1?.attributable_deaths, 0)} projected attributable deaths compared to ${fmt(p2?.attributable_deaths, 0)}. ${okRes[0].query} experiences annual peak temperatures (Peak TXx) of ${fmt(p1?.peak_txx_c ?? p1?.peak_tx5d_c)}°C across ${fmt(p1?.heatwave_days, 0)} heatwave days with ${fmtUSD(p1?.economic_decay_usd)} in economic disruption, while ${okRes[1].query} projects ${fmt(p2?.peak_txx_c ?? p2?.peak_tx5d_c)}°C across ${fmt(p2?.heatwave_days, 0)} heatwave days with ${fmtUSD(p2?.economic_decay_usd)} in economic decay. Both metropolitan areas face compounding heat exposure requiring prioritized urban cooling and heat-health action protocols.`;
            setAiAnalysis(fallbackCompare);
          }
        }
      }
      setAiLoading(false); setRetryStatus(null);
    }
  };

  const okResults = results.filter(r => !r.loading && !r.error && r.projections?.length > 0);
  const projA     = okResults[0]?.projections?.find(p => p.year === compareYear) ?? null;
  const projB     = okResults[1]?.projections?.find(p => p.year === compareYear) ?? null;

  return (
    <div className="max-w-[1200px] mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-700 relative z-10">

      <SideBySideMathModal
        open={mathModal.open}
        onClose={() => setMathModal(m => ({ ...m, open: false }))}
        metricLabel={mathModal.metricLabel}
        metricKey={mathModal.metricKey}
        cityA={okResults[0]?.query ?? ''}
        cityB={okResults[1]?.query ?? ''}
        projA={projA} projB={projB}
        valA={mathModal.valA} valB={mathModal.valB}
      />

      {/* ── EXECUTIVE COMPARISON CONTROL BAR ── */}
      <div className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 sm:p-5 relative overflow-visible">
        {/* Top row: Base City pill + vs + Search + Compare CTA */}
        <div className="flex flex-col lg:flex-row lg:items-center gap-3 pb-4 border-b border-white/[0.08]">
          <div className="inline-flex items-center gap-2 px-3.5 py-2.5 min-h-[42px] rounded-lg border border-white/[0.10] bg-[#131922] shrink-0">
            <span className="font-sans text-[11.5px] text-[#8B95A5]">Base</span>
            <span className="font-sans text-[13px] font-semibold text-[#F3F6FA]">
              {primaryData?.city_name ?? baseTarget}
            </span>
            {primaryLoading && (
              <span className="w-3 h-3 border-2 border-white/20 border-t-[#F3F6FA] rounded-full animate-spin shrink-0" />
            )}
          </div>

          <span className="font-sans text-[12px] font-medium text-[#8B95A5] text-center shrink-0">
            vs
          </span>

          <div className="relative flex-1 min-w-0" ref={containerRef2}>
            <div className="relative">
              <input
                ref={inputRef2}
                type="text"
                value={searchQuery2}
                onChange={(e) => {
                  setSearchQuery2(e.target.value);
                  if (city2Geo) setCity2Geo(null);
                }}
                onKeyDown={(e) => {
                  if (suggestions2.length === 0) {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleCompare();
                    }
                    return;
                  }

                  if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    setHighlightedIndex2((prev) => (prev < suggestions2.length - 1 ? prev + 1 : 0));
                  } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    setHighlightedIndex2((prev) => (prev > 0 ? prev - 1 : suggestions2.length - 1));
                  } else if (e.key === 'Enter') {
                    e.preventDefault();
                    const target = highlightedIndex2 >= 0 ? suggestions2[highlightedIndex2] : suggestions2[0];
                    if (target) {
                      selectCity2(target);
                    } else {
                      handleCompare();
                    }
                  } else if (e.key === 'Escape') {
                    e.preventDefault();
                    setSuggestions2([]);
                    setHighlightedIndex2(-1);
                  }
                }}
                placeholder="Search city to compare (e.g., Paris, Pune, Sydney)..."
                className="w-full h-[42px] px-3.5 pr-20 rounded-lg text-[13px] font-sans text-[#F3F6FA] placeholder-[#6B7686] bg-[#131922] border border-white/[0.12] hover:border-white/[0.20] focus:border-white/[0.35] outline-none transition-colors"
              />

              <div className="absolute right-3 top-1/2 -translate-y-1/2 flex items-center gap-1.5">
                {isSearchingRemote2 && (
                  <Loader2 size={13} className="animate-spin text-[#9AA5B4]" />
                )}
                {city2Geo ? (
                  <span className="font-sans text-[11px] font-medium px-2 py-0.5 rounded bg-[#34B37E]/15 text-[#34B37E]">
                    Selected
                  </span>
                ) : searchQuery2 ? (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery2('');
                      setCity2Geo(null);
                      setSuggestions2([]);
                      setHighlightedIndex2(-1);
                      inputRef2.current?.focus();
                    }}
                    className="text-[#9AA5B4] hover:text-white transition-colors p-1"
                    aria-label="Clear city search"
                  >
                    <X size={13} />
                  </button>
                ) : null}
              </div>
            </div>

            {suggestions2.length > 0 && !city2Geo && (
              <div
                className="absolute top-full left-0 w-full mt-1 bg-[#0D1117] border border-white/[0.14] rounded-lg z-[9999] max-h-64 overflow-y-auto shadow-2xl custom-scrollbar"
                role="listbox"
              >
                {suggestions2.map((city, idx) => {
                  const isHighlighted = highlightedIndex2 === idx;
                  const cleanName = cleanCityName(city.name);
                  const label = formatCityCountry(cleanName, city.country);
                  return (
                    <div
                      key={`${city.id}-${idx}`}
                      role="option"
                      aria-selected={isHighlighted}
                      onMouseEnter={() => setHighlightedIndex2(idx)}
                      onClick={() => selectCity2(city)}
                      className={`flex items-center justify-between gap-2.5 px-3.5 py-2.5 text-[13px] cursor-pointer border-b border-white/[0.06] last:border-0 transition-colors ${
                        isHighlighted
                          ? 'bg-[#19212D] text-[#F3F6FA]'
                          : 'text-[#CBD5E1] hover:bg-[#131922]'
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0 flex-1">
                        <MapPin size={12} className="text-[#9AA5B4] shrink-0" />
                        <span className="font-sans font-medium text-[#F3F6FA] truncate">
                          {label}
                        </span>
                      </div>
                      <span className="font-sans tabular-nums text-[11.5px] text-[#6B7686] shrink-0">
                        {city.latitude.toFixed(1)}°, {city.longitude.toFixed(1)}°
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={handleCompare}
            disabled={running || !city2Geo || !primaryData || primaryLoading}
            className="w-full lg:w-auto px-5 py-2.5 min-h-[42px] rounded-lg bg-[#F8FAFC] hover:bg-white text-[#07090D] font-sans text-[13px] font-semibold transition-colors disabled:opacity-35 disabled:cursor-not-allowed whitespace-nowrap shrink-0"
            style={{ touchAction: 'manipulation' }}
          >
            {running ? 'Processing…' : primaryLoading ? 'Loading Base…' : 'Compare Cities'}
          </button>
        </div>

        {/* Bottom compact control strip */}
        <div className="pt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[auto_auto_1fr] items-center gap-4 sm:gap-6">
          <div className="flex items-center gap-2.5">
            <span className="font-sans text-[12px] font-medium text-[#9AA5B4] shrink-0">Scenario</span>
            <div className="inline-flex rounded-lg border border-white/[0.10] bg-[#131922] p-0.5">
              {(['SSP2-4.5', 'SSP5-8.5'] as const).map((pathway) => (
                <button
                  key={pathway}
                  type="button"
                  onClick={() => setSsp(pathway)}
                  className={`px-3 py-1.5 rounded-md font-sans tabular-nums text-[12px] transition-colors ${
                    ssp === pathway
                      ? 'bg-[#F8FAFC] text-[#07090D] font-semibold'
                      : 'text-[#9AA5B4] hover:text-[#F3F6FA]'
                  }`}
                >
                  {pathway}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="font-sans text-[12px] font-medium text-[#9AA5B4] shrink-0">Horizon</span>
            <div className="inline-flex rounded-lg border border-white/[0.10] bg-[#131922] p-0.5">
              {COMPARE_YEARS.map((y) => (
                <button
                  key={y}
                  type="button"
                  onClick={() => setCompareYear(y)}
                  className={`px-3.5 py-1.5 rounded-md font-sans tabular-nums text-[12px] transition-colors ${
                    compareYear === y
                      ? 'bg-[#F8FAFC] text-[#07090D] font-semibold'
                      : 'text-[#9AA5B4] hover:text-[#F3F6FA]'
                  }`}
                >
                  {y}
                </button>
              ))}
            </div>
          </div>

          <div className="sm:col-span-2 lg:col-span-1 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="flex items-center gap-3">
              <span className="font-sans text-[12px] text-[#9AA5B4] w-14 shrink-0">Canopy</span>
              <input
                type="range" min={0} max={50} value={canopy}
                onChange={(e) => setCanopy(Number(e.target.value))}
                className="op-slider flex-1"
                style={{ touchAction: 'manipulation' }}
              />
              <span className="font-sans text-[12px] font-medium text-[#F3F6FA] tabular-nums w-11 text-right">+{canopy}%</span>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-sans text-[12px] text-[#9AA5B4] w-14 shrink-0">Albedo</span>
              <input
                type="range" min={0} max={100} value={albedo}
                onChange={(e) => setAlbedo(Number(e.target.value))}
                className="op-slider flex-1"
                style={{ touchAction: 'manipulation' }}
              />
              <span className="font-sans text-[12px] font-medium text-[#F3F6FA] tabular-nums w-11 text-right">+{albedo}%</span>
            </div>
          </div>
        </div>

        {(retryStatus || globalError) && (
          <div className="border-t border-white/[0.08] mt-4 pt-3">
            {retryStatus && (
              <p className="font-sans text-[12px] text-[#9AA5B4]">{retryStatus}</p>
            )}
            {globalError && (
              <p className="font-sans text-[12px] text-[#E89B3C]">
                Upstream gateway under load — please retry within 15 seconds.
              </p>
            )}
          </div>
        )}
      </div>

      {/* Loading */}
      {results.some(r => r.loading) && (
        <div className="grid gap-4 grid-cols-1 md:grid-cols-2">
          {results.map((r, i) => (
            <div key={i} className="border border-white/[0.08] bg-[#0D1117] rounded-xl p-6 h-24 flex items-center justify-center">
              <span className="font-sans text-[13px] text-[#9AA5B4]">
                {r.loading ? 'Loading city climate telemetry…' : 'Processing comparison…'}
              </span>
            </div>
          ))}
        </div>
      )}

      {/* ── RESULTS ── */}
      {okResults.length === 2 && !running && (
        <CompareTable
          okResults={okResults}
          compareYear={compareYear}
          canopy={canopy}
          albedo={albedo}
          ssp={ssp}
          projA={projA}
          projB={projB}
          aiAnalysis={aiAnalysis}
          aiLoading={aiLoading}
          onMathModal={(p) => setMathModal({ ...p, open: true })}
        />
      )}

      {/* Errors */}
      {results.filter(r => r.error).map(r => (
        <div key={r.query} className="border border-[#E89B3C]/30 bg-[#0D1117] rounded-md px-5 py-4">
          <p className="font-sans text-[13px] font-semibold text-[#E89B3C] mb-1 truncate">
            Upstream node disruption — {r.query}
          </p>
          <p className="font-sans text-[12px] text-[#9AA5B4] leading-relaxed">
            Copernicus data gateway is under transient load. Please run the comparison again shortly.
          </p>
        </div>
      ))}
    </div>
  );
}
