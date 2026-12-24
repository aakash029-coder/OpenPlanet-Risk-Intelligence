'use client';

/**
 * ClimateDataContext.tsx
 * Single Source of Truth for all climate data across Dashboard, Deep Dive, and Compare.
 *
 * Architecture:
 * - ONE API call per city → data stored in context
 * - All screens read from context → zero data inconsistency
 * - Cache: city data persists for session (no redundant API calls)
 *
 * Interfaces live in src/types/climate.ts and are re-exported here for backward compat.
 */

import React, { createContext, useContext, useState, useCallback, useRef } from "react";

// Re-export all types so existing importers continue to work unchanged
export type {
  Projection,
  AuditTrail,
  ClimateBaseline,
  ResponseMetadata,
  CityClimateData,
  FetchParams,
} from "@/types/climate";

import type {
  CityClimateData,
  FetchParams,
} from "@/types/climate";

// ── Cache ─────────────────────────────────────────────────────────────────────

// Session-level cache: city_ssp_canopy_albedo → data
// Prevents redundant API calls when switching between tabs
const CACHE_TTL_MS = 30 * 60 * 1000; // 30 minutes

interface CacheEntry {
  data: CityClimateData;
  timestamp: number;
}

const _cache = new Map<string, CacheEntry>();

function getCacheKey(
  city: string,
  lat: number,
  lng: number,
  ssp: string,
  canopy: number,
  albedo: number
): string {
  const latKey = Number.isFinite(lat) ? lat.toFixed(2) : '0.00';
  const lngKey = Number.isFinite(lng) ? lng.toFixed(2) : '0.00';
  return `${city.toLowerCase().trim()}_${latKey}_${lngKey}_${ssp}_${canopy}_${albedo}`;
}

function getCached(key: string): CityClimateData | null {
  const entry = _cache.get(key);
  if (!entry) return null;
  if (Date.now() - entry.timestamp > CACHE_TTL_MS) {
    _cache.delete(key);
    return null;
  }
  return entry.data;
}

function setCache(key: string, data: CityClimateData): void {
  _cache.set(key, { data, timestamp: Date.now() });
}

// ── Context Definition ────────────────────────────────────────────────────────

interface ClimateDataContextType {
  // Primary city (Dashboard + Deep Dive)
  primaryData:    CityClimateData | null;
  primaryLoading: boolean;
  primaryError:   string | null;

  // Compare city A
  compareA:        CityClimateData | null;
  compareALoading: boolean;
  compareAError:   string | null;

  // Compare city B
  compareB:        CityClimateData | null;
  compareBLoading: boolean;
  compareBError:   string | null;

  // Adaptation slider state — single source of truth shared across all tabs
  canopy:      number;
  setCanopy:   React.Dispatch<React.SetStateAction<number>>;
  coolRoof:    number;
  setCoolRoof: React.Dispatch<React.SetStateAction<number>>;

  // Shared 4-section Analyst Summary from /api/predict (reused by Dashboard & Deep Dive)
  primaryAiAnalysis:    Record<string, string> | null;
  setPrimaryAiAnalysis: React.Dispatch<React.SetStateAction<Record<string, string> | null>>;

  // Actions
  fetchPrimaryCity:   (params: FetchParams) => Promise<void>;
  hydratePrimaryData: (data: CityClimateData) => void;
  fetchCompareCity:   (slot: "A" | "B", params: FetchParams) => Promise<void>;
  clearCompare:       () => void;
}

// ── Context ───────────────────────────────────────────────────────────────────

const ClimateDataContext = createContext<ClimateDataContextType | null>(null);

// ── Provider ──────────────────────────────────────────────────────────────────

export function ClimateDataProvider({ children }: { children: React.ReactNode }) {

  const [primaryData,    setPrimaryData]    = useState<CityClimateData | null>(null);
  const [primaryLoading, setPrimaryLoading] = useState(false);
  const [primaryError,   setPrimaryError]   = useState<string | null>(null);

  const [compareA,        setCompareA]        = useState<CityClimateData | null>(null);
  const [compareALoading, setCompareALoading] = useState(false);
  const [compareAError,   setCompareAError]   = useState<string | null>(null);

  const [compareB,        setCompareB]        = useState<CityClimateData | null>(null);
  const [compareBLoading, setCompareBLoading] = useState(false);
  const [compareBError,   setCompareBError]   = useState<string | null>(null);

  const [canopy, setCanopy] = useState(0);
  const [coolRoof, setCoolRoof] = useState(0);
  const [primaryAiAnalysis, setPrimaryAiAnalysis] = useState<Record<string, string> | null>(null);

  // In-flight request guards & cancellation controllers
  const inFlight = useRef(new Set<string>());
  const primaryAbortRef = useRef<AbortController | null>(null);
  const compareAbortRefs = useRef<{ A: AbortController | null; B: AbortController | null }>({ A: null, B: null });

  // ── Fetch climate-risk data for a city ────────────────────────────────────

  const fetchCityData = useCallback(async (params: FetchParams, signal?: AbortSignal): Promise<CityClimateData | null> => {
    const key = getCacheKey(
      params.city_name,
      params.lat,
      params.lng,
      params.ssp,
      params.canopy_offset_pct,
      params.albedo_offset_pct,
    );

    // Return cached data if valid
    const cached = getCached(key);
    if (cached) return cached;

    // Prevent duplicate in-flight requests
    if (inFlight.current.has(key)) return null;
    inFlight.current.add(key);

    const t0 = Date.now();

    try {
      const resp = await fetch("/api/engine", {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        signal,
        body: JSON.stringify({
          endpoint: "/api/compute",
          payload: {
            city:     params.city_name,
            lat:      params.lat,
            lng:      params.lng,
            ssp:      params.ssp,
            year:     "2050",
            canopy:   Math.round(params.canopy_offset_pct),
            coolRoof: Math.round(params.albedo_offset_pct),
          },
        }),
      });

      if (!resp.ok) {
        if (resp.status === 503) {
          throw new Error("Data unavailable for this city — upstream scientific data could not be retrieved.");
        }
        throw new Error(`Engine returned ${resp.status}`);
      }
      const raw = await resp.json();

      if (raw.error) throw new Error(raw.error);

      const data: CityClimateData = {
        city_name:          params.city_name,
        lat:                params.lat,
        lng:                params.lng,
        ssp:                params.ssp,
        canopy_offset_pct:  params.canopy_offset_pct,
        albedo_offset_pct:  params.albedo_offset_pct,
        threshold_c:        raw.threshold_c,
        tx5d_baseline_c:    raw.tx5d_baseline_c,
        txx_baseline_c:     raw.txx_baseline_c,
        cooling_offset_c:   raw.cooling_offset_c,
        gdp_usd:            raw.gdp_usd,
        population:         raw.population,
        death_rate:         typeof raw.death_rate === "number" && Number.isFinite(raw.death_rate) ? raw.death_rate : null,
        projections:        raw.projections ?? [],
        baseline:           raw.baseline,
        era5_humidity_p95:    raw.era5_humidity_p95 ?? 70.0,
        climateIntelligence:  raw.climateIntelligence ?? null,
        urban_profile:        raw.urban_profile ?? null,
        elevation:            params.elevation ?? 0,
        metadata:             raw.metadata ?? undefined,
        fetched_at:         Date.now(),
        fetch_duration_ms:  Date.now() - t0,
      };

      setCache(key, data);
      return data;

    } finally {
      inFlight.current.delete(key);
    }
  }, []);

  // ── Public actions ────────────────────────────────────────────────────────

  const hydratePrimaryData = useCallback((data: CityClimateData) => {
    const key = getCacheKey(
      data.city_name,
      data.lat,
      data.lng,
      data.ssp,
      data.canopy_offset_pct,
      data.albedo_offset_pct,
    );
    setCache(key, data);
    setPrimaryError(null);
    setPrimaryLoading(false);
    setPrimaryData(data);
  }, []);

  const fetchPrimaryCity = useCallback(async (params: FetchParams) => {
    if (primaryAbortRef.current) {
      primaryAbortRef.current.abort();
    }
    const controller = new AbortController();
    primaryAbortRef.current = controller;

    setPrimaryLoading(true);
    setPrimaryError(null);
    try {
      const data = await fetchCityData(params, controller.signal);
      if (data && !controller.signal.aborted) setPrimaryData(data);
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      const msg = e instanceof Error ? e.message : "Unknown error";
      setPrimaryError(msg);
    } finally {
      if (primaryAbortRef.current === controller) {
        setPrimaryLoading(false);
      }
    }
  }, [fetchCityData]);

  const fetchCompareCity = useCallback(async (slot: "A" | "B", params: FetchParams) => {
    if (compareAbortRefs.current[slot]) {
      compareAbortRefs.current[slot]!.abort();
    }
    const controller = new AbortController();
    compareAbortRefs.current[slot] = controller;

    if (slot === "A") {
      setCompareALoading(true);
      setCompareAError(null);
    } else {
      setCompareBLoading(true);
      setCompareBError(null);
    }

    try {
      const data = await fetchCityData(params, controller.signal);
      if (data && !controller.signal.aborted) {
        if (slot === "A") setCompareA(data);
        else              setCompareB(data);
      }
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      const msg = e instanceof Error ? e.message : "Unknown error";
      if (slot === "A") setCompareAError(msg);
      else              setCompareBError(msg);
    } finally {
      if (compareAbortRefs.current[slot] === controller) {
        if (slot === "A") setCompareALoading(false);
        else              setCompareBLoading(false);
      }
    }
  }, [fetchCityData]);

  const clearCompare = useCallback(() => {
    setCompareA(null);
    setCompareB(null);
    setCompareAError(null);
    setCompareBError(null);
  }, []);

  return (
    <ClimateDataContext.Provider value={{
      primaryData,    primaryLoading,  primaryError,
      compareA,       compareALoading, compareAError,
      compareB,       compareBLoading, compareBError,
      canopy, setCanopy, coolRoof, setCoolRoof,
      primaryAiAnalysis, setPrimaryAiAnalysis,
      fetchPrimaryCity,
      hydratePrimaryData,
      fetchCompareCity,
      clearCompare,
    }}>
      {children}
    </ClimateDataContext.Provider>
  );
}

// ── Hook ──────────────────────────────────────────────────────────────────────

export function useClimateData(): ClimateDataContextType {
  const ctx = useContext(ClimateDataContext);
  if (!ctx) throw new Error("useClimateData must be used inside ClimateDataProvider");
  return ctx;
}

// ── Utility helpers ───────────────────────────────────────────────────────────

/**
 * Format WBT with scientific cap per Sherwood & Huber (2010)
 * Never display raw model output above 35°C
 */
export function formatWBT(wbt: number): string {
  if (wbt >= 35.0) return "> 35°C (Critical Physiological Limit)";
  return `${wbt.toFixed(1)}°C`;
}

/**
 * Format economic loss with assumed sensitivity band (±8%).
 * Uses 2 decimals for $B and $M so bands like $2.12M ±8% render "$1.95M – $2.29M"
 * instead of collapsing to "$2M – $2M", and guards $K bands against identical strings.
 */
export function formatEconomicRange(usd: number): string {
  const low = usd * 0.92;
  const high = usd * 1.08;
  const fmt = (v: number, kDecimals = 0) => {
    if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
    if (v >= 1e6) return `$${(v / 1e6).toFixed(2)}M`;
    if (v >= 1e3) return `$${(v / 1e3).toFixed(kDecimals)}K`;
    if (v > 0) return `$${Math.round(v).toLocaleString('en-US')}`;
    return '$0';
  };
  let loStr = fmt(low, 0);
  let hiStr = fmt(high, 0);
  if (usd > 0 && loStr === hiStr && high < 1e6) {
    loStr = fmt(low, 1);
    hiStr = fmt(high, 1);
    if (loStr === hiStr) {
      loStr = `$${Math.round(low).toLocaleString('en-US')}`;
      hiStr = `$${Math.round(high).toLocaleString('en-US')}`;
    }
  }
  return `${loStr} – ${hiStr}`;
}

/**
 * Format deaths with model variance sensitivity bounds (±15% scaling constant)
 */
export function formatDeathsRange(deaths: number): string {
  const low  = Math.floor(deaths * 0.85);
  const high = Math.ceil(deaths * 1.15);
  return `${low.toLocaleString()} – ${high.toLocaleString()}`;
}

/**
 * Format coordinates correctly
 * 34.1477, -118.1442 → "34.1477° N, 118.1442° W"
 */
export function formatCoordinates(lat: number, lng: number): string {
  const latDir = lat >= 0 ? "N" : "S";
  const lngDir = lng >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(4)}° ${latDir}, ${Math.abs(lng).toFixed(4)}° ${lngDir}`;
}

/**
 * Get projection for a specific year from city data
 */
export function getProjection(data: CityClimateData, year: number) {
  return data.projections.find(p => p.year === year) ?? null;
}

/**
 * Get source label for display
 */
export function getSourceLabel(source: string): string {
  if (source.includes("cmip6_ensemble")) return "CMIP6 Ensemble (IPCC AR6)";
  if (source.includes("ipcc_ar6"))       return "IPCC AR6 WG1 Delta Method";
  if (source.includes("extrapolation"))  return "IPCC AR6 Extrapolation";
  return "Open-Meteo ERA5";
}

/**
 * Biome-specific adaptation guidance fallback by Köppen-Geiger class.
 * Ensures zero single-city hardcoding when climateIntelligence metadata is loading.
 */
export function getBiomeAdaptationNote(
  climateIntelligence?: Record<string, unknown> | null,
): string {
  const backendNote = climateIntelligence?.biome_adaptation_note;
  if (typeof backendNote === "string" && backendNote.trim().length > 0) {
    return backendNote.trim();
  }
  const code = String(climateIntelligence?.koppen_class ?? "").trim();
  const grp = code[0] ?? "";
  if (code === "Af" || code === "Am") {
    return "In persistently humid equatorial biomes, dense tree canopy delivers radiative shade cooling while evapotranspirative moisture slightly dampens wet-bulb gains; pair ventilated green corridors with high-albedo roofs.";
  }
  if (grp === "A") {
    return "In monsoon and savanna biomes, pre-monsoon dry heat peaks respond strongly to reflective cool roofs and shaded streetscapes, while humid months require ventilated shade corridors.";
  }
  if (code === "BSh" || code === "BSk" || code === "BWh" || code === "BWk" || grp === "B") {
    return "In arid and semi-arid biomes, high-albedo surfaces and cool roofs produce the largest peak temperature reductions by reflecting solar load, while shaded corridors and water-wise urban greening cut street-level heat stress.";
  }
  if (code.startsWith("Cs")) {
    return "In dry-summer Mediterranean climates, reflective roofing and drought-resilient urban tree cover blunt prolonged summer heat domes and moderate nocturnal heat islands.";
  }
  if (code === "Cwa" || code === "Cfa") {
    return "In humid subtropical climates with hot summers and seasonal moisture surges, expanded tree canopy shade and high-albedo roofs lower peak sensible heat load, reduce building cooling demand, and curb urban heat-island amplification.";
  }
  if (code.startsWith("Cf") || code.startsWith("Cw")) {
    return "In temperate oceanic, mild coastal, and tropical highland biomes with lower air-conditioning penetration, street-level tree canopy and reflective roofs attenuate acute summer heat spikes and indoor overheating.";
  }
  if (code === "Dfc" || code === "Dfd" || grp === "E") {
    return "In subarctic, boreal, and high-altitude biomes, summer heat extremes are brief while winter cold dominates; targeted heat-health early warning and shaded civic spaces outperform heavy year-round reflectivity.";
  }
  if (grp === "D") {
    return "In continental climates with large seasonal swings, deciduous urban canopy provides summer shade while permitting winter solar gain, complemented by cool and vegetated roof assemblies.";
  }
  return "Select a city to view Köppen-Geiger biome-calibrated cooling efficiency and urban adaptation guidance.";
}
