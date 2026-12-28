import React, { useState, useEffect, useRef } from 'react';
import { fmtLoss } from './MapHelpers';
import { useClimateData, formatDeathsRange, formatEconomicRange, getBiomeAdaptationNote } from '@/context/ClimateDataContext';
import type { UrbanProfileData } from '@/types/climate';
import { formatCoord } from '@/lib/format';
import { ASSUMED_BANDS } from '@/lib/assumedBands';
import { computeMitigatedImpacts } from '@/lib/adaptationPhysics';
import { formatEnsembleLabel, isCubeProjection } from '@/lib/ensembleLabel';
import { MapPin, X, Loader2, SlidersHorizontal } from 'lucide-react';
import {
  formatCityCountry,
  cleanCityName,
  searchLocalCities,
  fetchRemoteGeocodeCandidates,
  mergeSuggestions,
  getCachedSuggestions,
  setCachedSuggestions,
  type KoppenFilter,
  type RegionFilter,
} from '@/lib/citySearch';

export interface SuggestionCity {
  id: string | number;
  name: string;
  country: string;
  latitude: number;
  longitude: number;
  display_name?: string;
  state?: string;
  source?: string;
  koppenGroup?: 'A' | 'B' | 'C' | 'D' | 'E';
  climateTag?: string;
  region?: 'Asia' | 'Europe' | 'Americas' | 'Africa' | 'Oceania';
  hemisphere?: 'N' | 'S';
  areaKm2?: number;
  population?: number;
}

export interface PanelSelectedCity {
  locationQuery: string;
  name?: string;
  country?: string;
  lat?: number;
  lng?: number;
  latitude?: number;
  longitude?: number;
  areaKm2?: number;
  koppenGroup?: string;
  climateTag?: string;
}

export interface MitigatedData {
  temp: string;
  tempDelta: string;
  tempNum: number;
  wbt: string;
  wbtDelta: string;
  heatwave: string;
  hwDelta: string;
  heatwaveNum: number;
  deaths: string;
  savedDeaths: string;
  savedDeathsNum: number;
  deathsNum: number;
  loss: string;
  savedLoss: string;
  savedLossNum: number;
  lossNum: number;
}

interface LeftPanelProps {
  selectedCity: PanelSelectedCity | null;
  committedSearchLabel: string;
  onSelectCity: (city: PanelSelectedCity) => void;
  onClearCity: () => void;
  koppenFilter?: KoppenFilter;
  setKoppenFilter?: (v: KoppenFilter) => void;
  regionFilter?: RegionFilter;
  setRegionFilter?: (v: RegionFilter) => void;
  year: string;
  setYear: (v: string) => void;
  ssp: string;
  setSsp: (v: string) => void;
  handleInitialize: () => void;
  onCancelLoading?: () => void;
  isLoading: boolean;
  isInitialized: boolean;
  canGenerate: boolean;
  canopy: number;
  coolRoof: number;
  handleMitigationChange: (type: 'canopy' | 'coolRoof', value: number) => void;
  isSimulating: boolean;
  climateIntelligence?: Record<string, unknown> | null;
  urbanProfile?: UrbanProfileData | null;
}

/* ─── Shared sub-components ─── */
const MetricRow = ({
  label, value, sub, color,
  isSimulating, baseValue, unit = '',
}: {
  label: string; value: string; sub: string; color: string;
  isSimulating?: boolean; baseValue?: string; unit?: string;
}) => (
  <div className="space-y-1.5">
    <div className="flex items-center justify-between">
      <span className="text-[8px] font-mono text-slate-400 uppercase tracking-widest font-bold flex items-center">
        {label}
      </span>
    </div>
    {isSimulating && baseValue ? (
      <div className="space-y-0.5">
        <p className="text-[10px] font-mono text-slate-400 tabular-nums">{baseValue}{unit} <span className="text-slate-700">baseline</span></p>
        <p className={`text-[22px] font-mono font-bold leading-none tabular-nums text-emerald-400`}>
          ↓ {value}{unit}
        </p>
      </div>
    ) : (
      <p className={`text-[26px] font-mono font-bold leading-none tabular-nums ${color}`}>{value}{unit}</p>
    )}
    <p className="text-[8px] font-mono text-slate-400">{sub}</p>
  </div>
);

const SavedBadge = ({ value }: { value: string }) => (
  <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
    <span className="text-[11px] font-sans font-medium" style={{ color: 'var(--positive)' }}>
      Saved <span className="font-sans tabular-nums font-semibold">{value}</span>
    </span>
  </div>
);

const AuditButton = ({ label, onClick }: { label: string; onClick: () => void }) => (
  <button
    type="button"
    onClick={onClick}
    className="w-full flex items-center gap-1 pt-0.5 font-sans text-[11px] font-medium text-slate-300 hover:text-white transition-colors duration-150 text-left shrink-0 cursor-pointer"
  >
    {label}
  </button>
);

import { formatAdaptationReason, getCanopyCapCopy } from '@/lib/formatters';
export { formatAdaptationReason, getCanopyCapCopy };

function compactLossLabel(raw: string): string {
  const low = raw.toLowerCase();
  if (low.includes('outdoor') || low.includes('macro & labor productivity')) return 'Macro & labor productivity loss';
  if (low.includes('0.38')) return 'AC service loss (0.38×)';
  if (low.includes('heat-exposed') || low.includes('macro')) return 'Direct labor & macro loss only';
  return raw;
}

const KOPPEN_CHIPS: ReadonlyArray<{ id: KoppenFilter; label: string }> = [
  { id: 'ALL', label: 'All' },
  { id: 'A', label: 'Tropical' },
  { id: 'B', label: 'Arid' },
  { id: 'C', label: 'Temperate' },
  { id: 'D', label: 'Continental' },
  { id: 'E', label: 'Alpine' },
];

const REGION_CHIPS: ReadonlyArray<{ id: RegionFilter; label: string }> = [
  { id: 'GLOBAL', label: 'Global' },
  { id: 'Asia', label: 'Asia' },
  { id: 'Europe', label: 'Europe' },
  { id: 'Americas', label: 'Americas' },
  { id: 'Africa', label: 'Africa' },
  { id: 'Oceania', label: 'Oceania' },
];

/* ─── ISOLATED CITY SEARCH BOX (zero parent/map re-renders while typing) ─── */
const CitySearchBox = React.memo(function CitySearchBox({
  committedSearchLabel,
  selectedCity,
  onSelectCity,
  onClearCity,
  onEnterGenerate,
  canGenerate,
  isLoading,
  koppenFilter,
  regionFilter,
}: {
  committedSearchLabel: string;
  selectedCity: PanelSelectedCity | null;
  onSelectCity: (city: PanelSelectedCity, label: string) => void;
  onClearCity: () => void;
  onEnterGenerate: () => void;
  canGenerate: boolean;
  isLoading: boolean;
  koppenFilter: KoppenFilter;
  regionFilter: RegionFilter;
}) {
  const [inputValue, setInputValue] = useState(committedSearchLabel);
  const [suggestions, setSuggestions] = useState<SuggestionCity[]>([]);
  const [isSearchingRemote, setIsSearchingRemote] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const [isFocused, setIsFocused] = useState(false);
  const [hasEditedSinceLock, setHasEditedSinceLock] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const remoteAbortRef = useRef<AbortController | null>(null);
  const activeQueryRef = useRef<string>('');

  // Sync only when a new city is committed externally (URL restore / quick select / cancel / error rollback)
  useEffect(() => {
    setInputValue(committedSearchLabel);
    setHasEditedSinceLock(false);
    setSuggestions([]);
    setHighlightedIndex(-1);
  }, [committedSearchLabel]);

  // Dismiss dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setSuggestions([]);
        setHighlightedIndex(-1);
        setIsFocused(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    setHighlightedIndex(-1);
  }, [suggestions]);

  useEffect(() => {
    const q = inputValue.trim();
    activeQueryRef.current = q;
    const hasFilter = koppenFilter !== 'ALL' || regionFilter !== 'GLOBAL';
    const matchesCommitted = Boolean(
      selectedCity &&
      !hasEditedSinceLock &&
      (selectedCity.locationQuery?.trim() === q || selectedCity.name?.toLowerCase() === q.toLowerCase()),
    );

    if ((!q && !hasFilter) || (!hasFilter && matchesCommitted)) {
      setSuggestions([]);
      setIsSearchingRemote(false);
      if (remoteAbortRef.current) {
        remoteAbortRef.current.abort();
        remoteAbortRef.current = null;
      }
      return;
    }

    if (hasFilter) {
      setSuggestions(
        searchLocalCities(q, 12, { koppenGroup: koppenFilter, region: regionFilter }),
      );
      setIsSearchingRemote(false);
      return;
    }

    if (q.length < 2) {
      setSuggestions([]);
      setIsSearchingRemote(false);
      return;
    }

    const cached = getCachedSuggestions(q);
    if (cached) {
      setSuggestions(cached);
      setIsSearchingRemote(false);
      return;
    }

    const localMatches = searchLocalCities(q, 8);
    setSuggestions(localMatches);

    if (remoteAbortRef.current) {
      remoteAbortRef.current.abort();
    }
    const controller = new AbortController();
    remoteAbortRef.current = controller;

    const timer = setTimeout(async () => {
      setIsSearchingRemote(true);
      try {
        const remoteResults = await fetchRemoteGeocodeCandidates(q, controller.signal);
        if (activeQueryRef.current === q && !controller.signal.aborted) {
          const merged = mergeSuggestions(localMatches, remoteResults, 8);
          setSuggestions(merged);
          setCachedSuggestions(q, merged);
        }
      } catch {
        // Keep local matches intact on abort/error
      } finally {
        if (activeQueryRef.current === q) {
          setIsSearchingRemote(false);
        }
      }
    }, 250);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [inputValue, selectedCity, hasEditedSinceLock, koppenFilter, regionFilter]);

  const commitSuggestion = (city: SuggestionCity) => {
    const cleanName = cleanCityName(city.name);
    const label = formatCityCountry(cleanName, city.country);
    setInputValue(label);
    setHasEditedSinceLock(false);
    setSuggestions([]);
    setHighlightedIndex(-1);
    setIsFocused(false);
    onSelectCity(
      {
        locationQuery: label,
        name: cleanName,
        country: city.country,
        lat: city.latitude,
        lng: city.longitude,
        areaKm2: city.areaKm2,
        koppenGroup: city.koppenGroup,
        climateTag: city.climateTag,
      },
      label,
    );
  };

  const showDropdown = isFocused && hasEditedSinceLock && suggestions.length > 0;
  const showEmptyNotice =
    isFocused && hasEditedSinceLock && suggestions.length === 0 && inputValue.trim().length >= 2 && !isSearchingRemote;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between h-4">
        <label htmlFor="city-search-input" className="text-xs font-sans font-medium text-slate-300">
          Location
        </label>
        {isSearchingRemote && (
          <span className="flex items-center gap-1 text-[11px] font-sans text-[#8b95a5] leading-none">
            <Loader2 size={11} className="animate-spin" />
            <span>Searching…</span>
          </span>
        )}
      </div>
      <div className="relative" ref={containerRef}>
        <div className="absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none text-slate-400">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ color: 'var(--muted)' }}>
            <circle cx="11" cy="11" r="8" /><path d="M21 21l-4.35-4.35" />
          </svg>
        </div>
        <input
          id="city-search-input"
          ref={inputRef}
          type="text"
          autoComplete="off"
          placeholder="Search city (e.g. Cairo, Tokyo, Paris)..."
          value={inputValue}
          onFocus={() => setIsFocused(true)}
          onChange={(e) => {
            setInputValue(e.target.value);
            setHasEditedSinceLock(true);
            setIsFocused(true);
          }}
          onKeyDown={(e) => {
            if (!showDropdown) {
              if (e.key === 'Enter') {
                e.preventDefault();
                if (canGenerate && !hasEditedSinceLock) {
                  onEnterGenerate();
                } else if (suggestions.length > 0) {
                  commitSuggestion(suggestions[0]);
                }
              }
              return;
            }

            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setHighlightedIndex((prev) => (prev < suggestions.length - 1 ? prev + 1 : 0));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setHighlightedIndex((prev) => (prev > 0 ? prev - 1 : suggestions.length - 1));
            } else if (e.key === 'Enter') {
              e.preventDefault();
              const target = highlightedIndex >= 0 ? suggestions[highlightedIndex] : suggestions[0];
              if (target) {
                commitSuggestion(target);
              }
            } else if (e.key === 'Escape') {
              e.preventDefault();
              setSuggestions([]);
              setHighlightedIndex(-1);
              setIsFocused(false);
            }
          }}
          className="w-full pl-9 pr-8 text-[13px] font-sans outline-none transition-colors duration-150 placeholder:text-[#8490A1] rounded-[4px]"
          style={{
            background: 'var(--raised)',
            border: '1px solid var(--hairline)',
            color: 'var(--text)',
            height: '34px',
            padding: '0 30px 0 34px',
          }}
        />
        {inputValue && (
          <button
            type="button"
            onClick={() => {
              setInputValue('');
              setHasEditedSinceLock(true);
              setSuggestions([]);
              setHighlightedIndex(-1);
              setIsFocused(true);
              onClearCity();
              inputRef.current?.focus();
            }}
            className="absolute right-2 top-1/2 -translate-y-1/2 w-6 h-6 min-w-6 min-h-6 flex items-center justify-center rounded text-slate-400 hover:text-white transition-colors"
            aria-label="Clear location search"
          >
            <X size={12} />
          </button>
        )}

        {/* Suggestions dropdown — strictly floating overlay (zero sidebar shift) */}
        {showDropdown && (
          <div
            className="absolute top-full left-0 w-full mt-1 bg-[#0e1116] border border-[#1f2630] overflow-hidden z-50 shadow-2xl rounded-[4px] max-h-72 overflow-y-auto custom-scrollbar"
            role="listbox"
          >
            {suggestions.map((city, idx) => {
              const isHighlighted = highlightedIndex === idx;
              const cleanName = cleanCityName(city.name);
              const label = formatCityCountry(cleanName, city.country);
              return (
                <div
                  key={`${city.id}-${idx}`}
                  role="option"
                  aria-selected={isHighlighted}
                  onMouseEnter={() => setHighlightedIndex(idx)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => commitSuggestion(city)}
                  className={`flex items-center justify-between gap-2 px-3 py-2 cursor-pointer border-b border-[#1f2630] last:border-0 transition-colors duration-100 ${isHighlighted
                    ? 'bg-[#1a212c] text-[#eef2f6]'
                    : 'text-slate-200 hover:bg-[#141922]'
                    }`}
                >
                  <div className="flex items-center gap-2 min-w-0 flex-1">
                    <MapPin size={12} className="text-[#8b95a5] shrink-0" />
                    <div className="flex flex-col min-w-0">
                      <span className="font-sans font-medium text-[#eef2f6] truncate text-xs leading-tight">
                        {label}
                      </span>
                      <span className="font-sans tabular-nums text-[10px] text-[#8b95a5] truncate">
                        {Math.abs(city.latitude).toFixed(2)}°{city.latitude >= 0 ? 'N' : 'S'}, {Math.abs(city.longitude).toFixed(2)}°{city.longitude >= 0 ? 'E' : 'W'}
                      </span>
                    </div>
                  </div>
                  {city.population != null && city.population > 0 ? (
                    <span className="shrink-0 font-sans tabular-nums text-[10px] font-medium px-1.5 py-0.5 rounded-[2px] bg-[#141922] border border-[#1f2630] text-slate-300">
                      {city.population >= 1e6
                        ? `${(city.population / 1e6).toFixed(1)}M`
                        : `${Math.round(city.population / 1e3)}k`}
                    </span>
                  ) : city.koppenGroup ? (
                    <span className="shrink-0 font-sans tabular-nums text-[10px] font-medium px-1.5 py-0.5 rounded-[2px] bg-[#141922] border border-[#1f2630] text-slate-300">
                      {city.koppenGroup}
                    </span>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}

        {showEmptyNotice && (
          <div
            className="absolute top-full left-0 w-full mt-1 bg-[#0e1116] border border-amber-500/30 p-2.5 z-50 shadow-2xl rounded-[4px]"
          >
            <p className="text-xs font-sans text-amber-300">
              No verified city match (11,117 global urban centres)
            </p>
          </div>
        )}
      </div>
      {/* Fixed single-line slot so typing/editing NEVER changes sidebar height or bounces the map */}
      <div className="h-[18px] flex items-center pl-0.5 overflow-hidden">
        {selectedCity && !hasEditedSinceLock ? (
          <p className="text-[11px] font-sans tabular-nums text-[#9AA5B4] truncate" data-coord-readout="true">
            {formatCoord(selectedCity.lat ?? null, selectedCity.lng ?? null)}
          </p>
        ) : hasEditedSinceLock && inputValue.trim().length >= 2 && !isLoading ? (
          <p className="text-[10.5px] font-sans text-amber-300/90 truncate">
            Select a city from the dropdown to update.
          </p>
        ) : null}
      </div>
    </div>
  );
});

/* ─── LEFT PANEL ─── */
export const LeftPanel = React.memo(function LeftPanel({
  selectedCity, committedSearchLabel, onSelectCity, onClearCity,
  koppenFilter = 'ALL', setKoppenFilter, regionFilter = 'GLOBAL', setRegionFilter,
  year, setYear, ssp, setSsp, handleInitialize, onCancelLoading, isLoading, isInitialized, canGenerate,
  canopy, coolRoof, handleMitigationChange, climateIntelligence, urbanProfile,
}: LeftPanelProps) {
  const { primaryData } = useClimateData();
  const maxCanopyCap =
    urbanProfile?.max_feasible_canopy_increase_pct != null
      ? Math.max(0, Math.round(urbanProfile.max_feasible_canopy_increase_pct))
      : 50;
  const maxRoofCap =
    urbanProfile?.paintable_roof_fraction_cap != null
      ? Math.max(
        0,
        Math.round(
          urbanProfile.paintable_roof_fraction_cap <= 1
            ? urbanProfile.paintable_roof_fraction_cap * 100
            : urbanProfile.paintable_roof_fraction_cap,
        ),
      )
      : 100;
  const [slowLoad, setSlowLoad] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const filtersRef = useRef<HTMLDivElement>(null);

  const hasActiveFilter = koppenFilter !== 'ALL' || regionFilter !== 'GLOBAL';
  const filteredDrawerCities = filtersOpen
    ? searchLocalCities('', 10, {
      koppenGroup: koppenFilter,
      region: regionFilter,
    })
    : [];

  useEffect(() => {
    if (!isLoading) { setSlowLoad(false); return; }
    const t = setTimeout(() => setSlowLoad(true), 8000);
    return () => clearTimeout(t);
  }, [isLoading]);

  const handleSelectSuggestion = (city: SuggestionCity) => {
    const cleanName = cleanCityName(city.name);
    const label = formatCityCountry(cleanName, city.country);
    onSelectCity({
      locationQuery: label,
      name: cleanName,
      country: city.country,
      lat: city.latitude,
      lng: city.longitude,
      areaKm2: city.areaKm2,
      koppenGroup: city.koppenGroup,
      climateTag: city.climateTag,
    });
    setFiltersOpen(false);
  };

  return (
    /* Natural height across all breakpoints — zero nested scrollbar, zero clipping. */
    <div
      className="order-2 lg:order-1 relative w-full lg:w-[310px] lg:min-w-[310px] lg:max-w-[310px] shrink-0 h-auto flex flex-col overflow-visible pb-3 pointer-events-auto border-t lg:border-t-0 lg:border-r border-white/[0.08]"
      style={{ background: 'var(--panel)' }}
    >
      {/* Panel header */}
      <div className="flex items-center justify-between gap-2 px-4 py-3 shrink-0 border-b border-white/[0.08]">
        <span className="font-sans text-xs font-semibold tracking-normal text-[#F3F6FA]">
          Projection Controls
        </span>
        {setKoppenFilter && setRegionFilter && (
          <button
            type="button"
            onClick={() => setFiltersOpen((o) => !o)}
            aria-expanded={filtersOpen}
            aria-controls="left-filters-drawer"
            className={`inline-flex items-center gap-1.5 px-2 py-1 rounded border font-sans text-[11px] font-medium transition-colors ${filtersOpen || hasActiveFilter
              ? 'border-white/[0.25] bg-[#19212D] text-[#F3F6FA]'
              : 'border-white/[0.10] bg-[#131922] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.18]'
              }`}
          >
            <SlidersHorizontal size={11} />
            <span>Filters</span>
            {hasActiveFilter && <span className="w-1.5 h-1.5 rounded-full bg-[#4B9CD3]" />}
          </button>
        )}
      </div>

      {/* Zero-vertical-footprint Filter Popover Drawer */}
      {filtersOpen && setKoppenFilter && setRegionFilter && (
        <div
          id="left-filters-drawer"
          ref={filtersRef}
          className="absolute left-3 right-3 top-11 z-50 rounded-md border border-white/[0.14] bg-[#0D1117] shadow-2xl p-3 space-y-3"
        >
          <div className="flex items-center justify-between">
            <span className="font-sans text-[11px] font-semibold text-[#F3F6FA]">
              Global Climate &amp; Region Filters
            </span>
            <div className="flex items-center gap-2">
              {hasActiveFilter && (
                <button
                  type="button"
                  onClick={() => {
                    setKoppenFilter('ALL');
                    setRegionFilter('GLOBAL');
                  }}
                  className="font-sans text-[11px] text-[#9AA5B4] hover:text-[#F3F6FA]"
                >
                  Reset
                </button>
              )}
              <button
                type="button"
                onClick={() => setFiltersOpen(false)}
                aria-label="Close filters drawer"
                className="p-0.5 text-[#9AA5B4] hover:text-[#F3F6FA]"
              >
                <X size={13} />
              </button>
            </div>
          </div>

          <div className="space-y-1.5">
            <p className="font-sans text-[10.5px] font-medium text-[#8490A1]">Climate (Köppen)</p>
            <div className="flex flex-wrap gap-1.5">
              {KOPPEN_CHIPS.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setKoppenFilter(c.id)}
                  className={`px-2 py-1 rounded text-[11px] font-sans font-medium border transition-colors ${koppenFilter === c.id
                    ? 'bg-[#F8FAFC] text-[#07090D] border-[#F8FAFC]'
                    : 'bg-[#131922] text-[#9AA5B4] border-white/[0.08] hover:text-[#F3F6FA]'
                    }`}
                >
                  {c.label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <p className="font-sans text-[10.5px] font-medium text-[#8490A1]">Region</p>
            <div className="flex flex-wrap gap-1.5">
              {REGION_CHIPS.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setRegionFilter(r.id)}
                  className={`px-2 py-1 rounded text-[11px] font-sans font-medium border transition-colors ${regionFilter === r.id
                    ? 'bg-[#F8FAFC] text-[#07090D] border-[#F8FAFC]'
                    : 'bg-[#131922] text-[#9AA5B4] border-white/[0.08] hover:text-[#F3F6FA]'
                    }`}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>

          <div className="border-t border-white/[0.08] pt-2">
            <p className="font-sans text-[10.5px] text-[#8490A1] mb-1.5">
              Matching Cities ({filteredDrawerCities.length})
            </p>
            <div className="max-h-40 overflow-y-auto divide-y divide-white/[0.06] custom-scrollbar">
              {filteredDrawerCities.length === 0 ? (
                <p className="font-sans text-[11px] text-[#9AA5B4] py-2">
                  No matching cities in index.
                </p>
              ) : (
                filteredDrawerCities.map((city, idx) => (
                  <button
                    key={`${city.id}-${idx}`}
                    type="button"
                    onClick={() => handleSelectSuggestion(city)}
                    className="w-full py-1.5 px-1.5 flex items-center justify-between text-left hover:bg-[#19212D] rounded transition-colors"
                  >
                    <span className="font-sans text-[12px] text-[#F3F6FA] truncate pr-2">
                      {formatCityCountry(cleanCityName(city.name), city.country)}
                    </span>
                    <span className="font-sans tabular-nums text-[10px] text-[#9AA5B4] shrink-0">
                      {city.koppenGroup ?? '—'}
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Non-scrolling Search Header so floating autocomplete dropdown is never clipped */}
      <div className="px-3.5 pt-2.5 pb-1 shrink-0 relative z-30 overflow-visible">
        <CitySearchBox
          committedSearchLabel={committedSearchLabel}
          selectedCity={selectedCity}
          onSelectCity={(city) => {
            onSelectCity(city);
            setFiltersOpen(false);
          }}
          onClearCity={onClearCity}
          onEnterGenerate={handleInitialize}
          canGenerate={canGenerate}
          isLoading={isLoading}
          koppenFilter={koppenFilter}
          regionFilter={regionFilter}
        />
      </div>

      <div className="flex flex-col gap-2.5 h-auto overflow-visible pb-2">
        {/* Primary Control Form — tightly stacked in natural visual flow */}
        <div className="px-3.5">
          {/* SELECTS */}
          <div className="mt-3 space-y-3">
            <div className="space-y-1">
              <label htmlFor="target-year-select" className="text-[11.5px] font-sans font-medium text-[#9AA5B4] block">
                Target Year
              </label>
              <select
                id="target-year-select"
                value={year}
                onChange={(e) => setYear(e.target.value)}
                className="w-full px-3 text-[13px] font-sans tabular-nums cursor-pointer outline-none transition-colors duration-150 appearance-none rounded-[4px]"
                style={{
                  background: 'var(--raised)',
                  border: '1px solid var(--hairline)',
                  color: 'var(--text)',
                  height: '34px',
                  backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%238b95a5' stroke-width='2'%3E%3Cpolyline points='6 9 12 15 18 9'%3E%3C/polyline%3E%3C/svg%3E")`,
                  backgroundRepeat: 'no-repeat',
                  backgroundPosition: 'right 12px center',
                }}
              >
                <option value="2030">2030 – Near-term</option>
                <option value="2050">2050 – Mid-century</option>
                <option value="2070" disabled className="text-slate-400">2070 – Extended horizon (premium)</option>
                <option value="2100" disabled className="text-slate-400">2100 – Extended horizon (premium)</option>
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="emission-ssp-select" className="text-[11.5px] font-sans font-medium text-[#9AA5B4] block">
                Emission Scenario
              </label>
              <select
                id="emission-ssp-select"
                value={ssp}
                onChange={(e) => setSsp(e.target.value)}
                className="w-full px-3 text-[13px] font-sans tabular-nums cursor-pointer outline-none transition-colors duration-150 appearance-none rounded-[4px]"
                style={{
                  background: 'var(--raised)',
                  border: '1px solid var(--hairline)',
                  color: 'var(--text)',
                  height: '34px',
                  backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%238b95a5' stroke-width='2'%3E%3Cpolyline points='6 9 12 15 18 9'%3E%3C/polyline%3E%3C/svg%3E")`,
                  backgroundRepeat: 'no-repeat',
                  backgroundPosition: 'right 12px center',
                }}
              >
                <option value="SSP2-4.5">SSP2-4.5 – Moderate</option>
                <option value="SSP5-8.5">SSP5-8.5 – High</option>
              </select>
              <p className="text-[11px] font-sans text-[#8490A1] leading-snug mt-1">
                {isCubeProjection(primaryData?.projections?.find(p => String(p.year) === String(year)) ?? primaryData?.projections?.[0])
                  ? 'Native SSP2-4.5 / SSP5-8.5 deltas · NEX-GDDP-CMIP6 v2.0'
                  : 'SSP2-4.5 delta pattern-scaled from HighResMIP (~SSP5-8.5)'}
              </p>
            </div>
          </div>

          {/* GENERATE BUTTON */}
          <div className="mt-3.5 flex items-center gap-2">
            <button
              onClick={handleInitialize}
              disabled={!canGenerate || isLoading}
              className="relative flex-1 py-2 px-4 rounded-[4px] bg-[#F8FAFC] hover:bg-white text-[#07090D] text-[13px] font-sans font-semibold transition-colors duration-150 disabled:opacity-30 disabled:cursor-not-allowed"
              style={{ minHeight: '36px', touchAction: 'manipulation' }}
            >
              {isLoading ? (
                <span className="flex items-center justify-center gap-2">
                  <div className="w-3.5 h-3.5 border border-[#090b0f]/30 border-t-[#090b0f] rounded-full animate-spin" />
                  Analyzing...
                </span>
              ) : (
                <span className="flex items-center justify-center gap-1.5">
                  Run projection
                  <span aria-hidden="true">→</span>
                </span>
              )}
            </button>
            {isLoading && onCancelLoading && (
              <button
                type="button"
                onClick={onCancelLoading}
                className="shrink-0 px-3 rounded-[4px] border border-white/[0.14] bg-white/[0.04] hover:bg-white/[0.09] text-[12px] font-sans font-medium text-slate-200 hover:text-white transition-colors cursor-pointer"
                style={{ minHeight: '36px', touchAction: 'manipulation' }}
              >
                Cancel
              </button>
            )}
          </div>

          {/* Cold-start notice — shown after 8 s of loading */}
          {isLoading && slowLoad && (
            <div className="px-3 py-2 border rounded-[4px] mt-2 animate-fadeIn"
              style={{ background: 'rgba(176,141,87,0.06)', borderColor: 'rgba(176,141,87,0.25)' }}>
              <p className="font-sans text-[11px] leading-snug text-[#d4b37a]">
                Taking longer than usual — loading ERA5 and CMIP6 data.
              </p>
            </div>
          )}
        </div>

        {/* Lower Context Stack directly below Run projection */}
        {isInitialized && (
          <div className="border-t border-slate-800/80 px-4 pt-3 pb-2.5 space-y-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-[11.5px] font-sans font-semibold text-[#F3F6FA]">
                Adaptation Scenario
              </span>
              <span className="text-[10px] font-sans text-[#8490A1]">
                Directional
              </span>
            </div>

            <div className="flex flex-col gap-2 p-2.5 border border-white/[0.08] rounded-[4px]" style={{ background: 'var(--raised)' }}>
              {urbanProfile?.mitigation_primary_action && (
                <div className="pb-1.5 mb-0.5 border-b border-white/[0.06]">
                  <p className="text-[11px] font-sans font-semibold text-[#F3F6FA] leading-snug">
                    {urbanProfile.mitigation_primary_action}
                  </p>
                  {(() => {
                    const cleanReason = formatAdaptationReason(
                      urbanProfile.mitigation_reason,
                      urbanProfile.water_stress_score,
                      urbanProfile.water_stress_status,
                    );
                    return cleanReason ? (
                      <p className="text-[10.5px] font-sans text-[#9AA5B4] leading-snug mt-0.5">
                        {cleanReason}
                      </p>
                    ) : null;
                  })()}
                </div>
              )}
              {/* 1-Click Adaptation Presets */}
              <div className="grid grid-cols-3 gap-1 pb-1">
                {(() => {
                  const partialCanopy = maxCanopyCap > 0 ? Math.max(1, Math.round(maxCanopyCap * 0.5)) : 0;
                  const partialRoof = maxRoofCap > 0 ? Math.max(1, Math.round(maxRoofCap * 0.5)) : 0;
                  return [
                    { label: 'Baseline', sub: '0/0%', c: 0, a: 0 },
                    {
                      label: 'Partial',
                      sub: `+${partialCanopy}/+${partialRoof}%`,
                      c: partialCanopy,
                      a: partialRoof,
                    },
                    {
                      label: 'Max Feasible',
                      sub: `+${maxCanopyCap}/+${maxRoofCap}%`,
                      c: maxCanopyCap,
                      a: maxRoofCap,
                    },
                  ];
                })().map((preset) => {
                  const active = canopy === preset.c && coolRoof === preset.a;
                  return (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => {
                        handleMitigationChange('canopy', preset.c);
                        handleMitigationChange('coolRoof', preset.a);
                      }}
                      title={`${preset.label} (${preset.sub})`}
                      className={`px-1.5 py-1 rounded-[3px] text-[10px] font-sans font-medium leading-tight border transition-colors ${active
                        ? 'border-white/[0.26] bg-white/[0.09] text-[#F3F6FA]'
                        : 'border-white/[0.08] bg-[#0D1117] text-[#9AA5B4] hover:text-[#F3F6FA] hover:border-white/[0.16]'
                        }`}
                    >
                      <span className="block truncate">{preset.label}</span>
                      <span className="block text-[9px] tabular-nums text-[#8B95A5]">{preset.sub}</span>
                    </button>
                  );
                })}
              </div>
              {/* Canopy */}
              {(() => {
                const canopyCopy = getCanopyCapCopy(maxCanopyCap, urbanProfile);
                return (
                  <div className="space-y-1">
                    <div className="flex justify-between items-center">
                      <label htmlFor="panel-canopy-slider" className="text-[11.5px] font-sans font-medium text-[#CBD5E1]">
                        Canopy <span className="text-[10px] text-[#8490A1]">(cap {maxCanopyCap}%{canopyCopy.badgeSuffix})</span>
                      </label>
                      <span className="text-[11.5px] font-sans font-medium tabular-nums text-[#F3F6FA]">+{Math.min(canopy, maxCanopyCap)}%</span>
                    </div>
                    <div className="relative flex items-center">
                      <input
                        id="panel-canopy-slider"
                        type="range" min="0" max={maxCanopyCap} value={Math.min(canopy, maxCanopyCap)}
                        aria-label="Urban canopy expansion percentage"
                        onChange={(e) => handleMitigationChange('canopy', Number(e.target.value))}
                        className="op-slider"
                        style={{ touchAction: 'pan-y' }}
                      />
                      {canopy > 0 && (
                        <div
                          className="absolute left-0 h-1 rounded-l-[2px] pointer-events-none"
                          style={{ width: `${(Math.min(canopy, maxCanopyCap) / maxCanopyCap) * 100}%`, background: '#34B37E' }}
                        />
                      )}
                    </div>
                    {canopyCopy.helperText && (
                      <p
                        className={`text-[10px] font-sans leading-snug ${canopyCopy.helperTone === 'warn' ? 'text-amber-300/90' : 'text-[#9AA5B4]'
                          }`}
                      >
                        {canopyCopy.helperText}
                      </p>
                    )}
                  </div>
                );
              })()}
              {/* Albedo */}
              <div className="space-y-1">
                <div className="flex justify-between items-center">
                  <label htmlFor="panel-albedo-slider" className="text-[11.5px] font-sans font-medium text-[#CBD5E1]">
                    Albedo Roofs <span className="text-[10px] text-[#8490A1]">(cap {maxRoofCap}%)</span>
                  </label>
                  <span className="text-[11.5px] font-sans font-medium tabular-nums text-[#F3F6FA]">+{Math.min(coolRoof, maxRoofCap)}%</span>
                </div>
                <div className="relative flex items-center">
                  <input
                    id="panel-albedo-slider"
                    type="range" min="0" max={maxRoofCap} value={Math.min(coolRoof, maxRoofCap)}
                    aria-label="Albedo cool roofs percentage"
                    onChange={(e) => handleMitigationChange('coolRoof', Number(e.target.value))}
                    className="op-slider"
                    style={{ touchAction: 'pan-y' }}
                  />
                  {coolRoof > 0 && (
                    <div
                      className="absolute left-0 h-1 rounded-l-[2px] pointer-events-none"
                      style={{ width: `${(Math.min(coolRoof, maxRoofCap) / maxRoofCap) * 100}%`, background: '#4B9CD3' }}
                    />
                  )}
                </div>
              </div>
            </div>

            {/* Compact Adaptation Ceiling Explainer Box */}
            {(() => {
              const presetMax = primaryData?.adaptation_presets?.max_feasible;
              const ciParams = (climateIntelligence?.adaptation_params as { canopy_max_c?: number; albedo_max_c?: number; wbt_efficiency?: number } | undefined);
              const cMax = ciParams?.canopy_max_c ?? 1.2;
              const aMax = ciParams?.albedo_max_c ?? 0.8;
              const refProj = primaryData?.projections?.find((p) => p.year === Number(year)) ?? primaryData?.projections?.[primaryData.projections.length - 1];
              const usePreset = presetMax != null && refProj != null && refProj.year === 2050 && presetMax.canopy_pct === maxCanopyCap && presetMax.albedo_pct === maxRoofCap;
              let maxCoolStr = '—';
              let mortPctStr = '';
              if (usePreset && presetMax) {
                maxCoolStr = `−${presetMax.cooling_c.toFixed(2)} °C`;
                if (presetMax.deaths_avoided_pct > 0) {
                  mortPctStr = `~${presetMax.deaths_avoided_pct.toFixed(1)}%`;
                }
              } else if (refProj) {
                const maxImp = computeMitigatedImpacts({
                  canopy: maxCanopyCap,
                  albedo: maxRoofCap,
                  canopyMax: cMax,
                  albedoMax: aMax,
                  lat: selectedCity?.lat ?? selectedCity?.latitude ?? 0,
                  koppen: typeof climateIntelligence?.koppen_class === 'string' ? climateIntelligence.koppen_class : undefined,
                  rhP95: primaryData?.era5_humidity_p95,
                  baseWbtEff: ciParams?.wbt_efficiency ?? 0.75,
                  baseTxx: refProj.peak_txx_c ?? refProj.peak_tx5d_c,
                  baseTx5d: refProj.peak_tx5d_c,
                  baseTmean: refProj.mean_temp_c,
                  baseP95: primaryData?.threshold_c,
                  baseHwDays: refProj.heatwave_days,
                  heatwave_days_exact: refProj.heatwave_days_exact,
                  baseWbt: refProj.wbt_max_c,
                  baseDeaths: refProj.attributable_deaths,
                  baseLossUsd: refProj.economic_decay_usd,
                  baseUhi: refProj.uhi_intensity_c,
                  gdpUsd: primaryData?.gdp_usd,
                  population: primaryData?.population,
                  builtUpPct: urbanProfile?.built_pct ?? null,
                });
                maxCoolStr = `−${maxImp.cooling.toFixed(2)} °C`;
                if (refProj.attributable_deaths > 0 && maxImp.savedDeaths > 0) {
                  mortPctStr = `~${((maxImp.savedDeaths / refProj.attributable_deaths) * 100).toFixed(1)}%`;
                }
              }
              const remainingRiskNote =
                primaryData?.display_contract?.ceiling_remaining_risk_note ??
                'global decarbonization, indoor cooling, and heat-action alerts';
              return (
                <div className="p-2.5 border border-white/[0.08] rounded-[4px] bg-[#101620]">
                  <p className="text-[11px] font-sans font-semibold text-[#F3F6FA] mb-1">
                    Adaptation Ceiling
                  </p>
                  <p className="text-[11px] font-sans leading-relaxed text-[#9AA5B4]">
                    Max feasible cooling ({maxCoolStr})
                    {mortPctStr ? ` offsets ${mortPctStr} of heatwave mortality` : ''} under canopy ({maxCanopyCap}%) and roof ({maxRoofCap}%) caps. Remaining risk requires {remainingRiskNote}.
                  </p>
                </div>
              );
            })()}
          </div>
        )}
      </div>
    </div>
  );
});

/* ─── DATA LINEAGE BADGE ─── */
const LineageBadge = ({ metadata }: { metadata: { data_lineage: 'empirical_api' | 'statistical_fallback' } | undefined }) => {
  if (!metadata) return null;
  const isEmpirical = metadata.data_lineage === 'empirical_api';
  return (
    <div className={`px-4 py-2 border-t flex items-center justify-between ${isEmpirical ? 'bg-[#0e1116] border-[#1f2630]' : 'bg-amber-950/20 border-amber-900/35'}`}>
      <span className={`text-[11px] font-sans font-medium truncate ${isEmpirical ? 'text-[#5E8C6A]' : 'text-amber-300'}`}>
        {isEmpirical ? 'ERA5 + CMIP6 · Calibrated' : 'Statistical fallback active'}
      </span>
    </div>
  );
};

/* ─── RIGHT PANEL ─── */
export const RightPanel = React.memo(function RightPanel({ isInitialized, isLoading = false, selectedCity, pendingCityName, year, isSimulating, mitigatedData, openAudit, lossLabel, confidence, climateIntelligence }: {
  isInitialized: boolean;
  isLoading?: boolean;
  selectedCity?: PanelSelectedCity | null;
  pendingCityName?: string | null;
  year: number;
  isSimulating: boolean;
  mitigatedData: MitigatedData | null;
  openAudit: (k: 'mortality' | 'economics' | 'wetbulb') => void;
  lossLabel?: string;
  confidence?: { tier?: string; label?: string; uncertainty_note?: string } | null;
  climateIntelligence?: Record<string, unknown> | null;
}) {
  const { primaryData, primaryLoading } = useClimateData();

  const isResolving = isLoading || primaryLoading;
  // Never stay stuck in shimmer after an error finishes — only shimmer while actively fetching
  const showLoading = isResolving;

  // Always read from the single source of truth — same data as DeepDive and Compare
  const projection = (!showLoading && primaryData?.projections?.length)
    ? (primaryData.projections.find(p => p.year === year) ??
      primaryData.projections.reduce((c, p) => Math.abs(p.year - year) < Math.abs(c.year - year) ? p : c))
    : null;

  const deaths = projection ? Math.round(projection.attributable_deaths).toLocaleString() : '--';
  const loss = projection ? fmtLoss(projection.economic_decay_usd) : '--';
  const heatwave = projection ? Math.round(projection.heatwave_days).toString() : '--';
  const peakTxxVal = projection ? (projection.peak_txx_c ?? projection.peak_tx5d_c) : null;
  const temp = peakTxxVal != null ? peakTxxVal.toFixed(1) : '--';
  const resolvedLossLabel = compactLossLabel(projection?.loss_label ?? lossLabel ?? 'Direct labor & macro loss only');

  const isReady = isInitialized && !showLoading && projection != null;
  const deathsChanged = isSimulating && Boolean(mitigatedData) && mitigatedData!.deaths !== deaths && mitigatedData!.savedDeathsNum > 0;
  const lossChanged = isSimulating && Boolean(mitigatedData) && mitigatedData!.loss !== loss && mitigatedData!.savedLossNum > 0;
  const hwChanged = isSimulating && Boolean(mitigatedData) && mitigatedData!.heatwave !== heatwave;
  const tempChanged = isSimulating && Boolean(mitigatedData) && mitigatedData!.temp !== temp;

  const effDeathsVal = projection
    ? (deathsChanged && mitigatedData ? mitigatedData.deathsNum : projection.attributable_deaths)
    : 0;
  const effLossVal = projection
    ? (lossChanged && mitigatedData ? mitigatedData.lossNum : projection.economic_decay_usd)
    : 0;
  const effHwVal = projection
    ? (hwChanged && mitigatedData ? mitigatedData.heatwaveNum : projection.heatwave_days)
    : 0;
  const txxShift = peakTxxVal != null && tempChanged && mitigatedData
    ? mitigatedData.tempNum - peakTxxVal
    : 0;
  const confTier = confidence?.tier ?? (primaryData?.metadata?.data_lineage === 'statistical_fallback' ? 'LOW_PROXY' : 'MODERATE');
  const confBadge =
    confTier === 'HIGH'
      ? {
        text: 'Calibrated · ERA5 + CMIP6',
        cls: 'text-[#82C093] border-[#82C093]/35 bg-[#82C093]/10',
      }
      : confTier === 'LOW_PROXY'
        ? {
          text: 'Low confidence · Proxy baseline',
          cls: 'text-amber-300 border-amber-500/30 bg-amber-500/10',
        }
        : {
          text: 'Moderate · Model screening',
          cls: 'text-slate-300 border-white/[0.12] bg-white/[0.04]',
        };

  return (
    <div className="order-3 w-full lg:w-[320px] lg:min-w-[320px] lg:max-w-[320px] shrink-0 h-auto flex flex-col pointer-events-auto overflow-visible border-t lg:border-t-0 lg:border-l border-[#1f2630]"
      style={{ background: 'var(--panel)' }}>
      {/* Header */}
      <div className="flex items-center justify-between gap-2 px-4 py-2.5 shrink-0 border-b border-[#1f2630]">
        <span className="text-xs font-sans font-semibold tracking-normal text-[#eef2f6]">
          Projected Indicators
        </span>
        {isReady && (
          <span
            className={`font-sans text-[10px] font-medium px-2 py-0.5 rounded border whitespace-nowrap ${confBadge.cls}`}
            title={confidence?.uncertainty_note}
          >
            {confBadge.text}
          </span>
        )}
        {!isInitialized && !showLoading && (
          <span className="font-sans text-[10px] font-medium px-2 py-0.5 rounded border whitespace-nowrap text-[#9AA5B4] border-white/[0.10] bg-white/[0.03]">
            Ready · 11,117 cities
          </span>
        )}
        {showLoading && (
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="text-[11px] font-sans text-[#8b95a5] truncate max-w-[140px]">
              Loading {pendingCityName || selectedCity?.name || 'city'}…
            </span>
            <div className="w-3 h-3 border border-white/25 border-t-[#5EEAD4] rounded-full animate-spin shrink-0" />
          </div>
        )}
      </div>

      {!isInitialized && !showLoading ? (
        <div className="grid grid-cols-1 divide-y divide-[#1f2630] sm:grid-cols-2 sm:divide-y-0 lg:flex lg:flex-col lg:divide-y lg:divide-[#1f2630] h-auto overflow-visible">
          {[
            { label: 'Attributable Deaths', sub: 'Gasparrini (2017) · LOOCV S=∞, AF≤0.65' },
            { label: 'Economic Impact', sub: 'Burke (2018) + WBGT labor blend' },
            { label: 'Heatwave Days', sub: 'Exceedance days > ERA5 P95 · CMIP6' },
            { label: 'Peak TXx', sub: 'Annual max TXx · P50 (P10–P90)' },
          ].map((card, idx) => (
            <div
              key={card.label}
              className={`relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5 ${idx < 2 ? 'sm:border-b' : ''
                } ${idx % 2 === 0 ? 'sm:border-r lg:border-r-0' : ''} lg:border-b-0 border-[#1f2630]`}
            >
              <span className="text-[11px] font-sans font-medium text-[#8b95a5]">{card.label}</span>
              <p className="text-2xl leading-tight font-sans font-semibold tabular-nums text-[#475569]">—</p>
              <p className="text-[10.5px] font-sans text-[#64748b] leading-snug">{card.sub}</p>
            </div>
          ))}
        </div>
      ) : !isInitialized && showLoading ? (
        <div
          aria-live="polite"
          aria-busy="true"
          className="grid grid-cols-1 divide-y divide-[#1f2630] sm:grid-cols-2 sm:divide-y-0 lg:flex lg:flex-col lg:divide-y lg:divide-[#1f2630] h-auto overflow-visible"
        >
          {['Attributable Deaths', 'Economic Impact', 'Heatwave Days', 'Peak TXx'].map((lbl, idx) => (
            <div
              key={lbl}
              className={`relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5 ${idx < 2 ? 'sm:border-b' : ''
                } ${idx % 2 === 0 ? 'sm:border-r lg:border-r-0' : ''} lg:border-b-0 border-[#1f2630]`}
            >
              <span className="text-[11px] font-sans font-medium text-[#8b95a5]">{lbl}</span>
              <div className="h-7 w-24 bg-white/[0.07] animate-pulse rounded" />
              <div className="h-3 w-32 bg-white/[0.04] animate-pulse rounded" />
              <div className="h-2.5 w-28 bg-white/[0.03] animate-pulse rounded" />
            </div>
          ))}
        </div>
      ) : (
        <div
          aria-live="polite"
          className="grid grid-cols-1 divide-y divide-[#1f2630] sm:grid-cols-2 sm:divide-y-0 lg:flex lg:flex-col lg:divide-y lg:divide-[#1f2630] h-auto overflow-visible animate-fadeIn"
        >

          {/* ── 1. ATTRIBUTABLE DEATHS ── */}
          <div className="relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5 sm:border-b sm:border-r lg:border-b-0 lg:border-r-0 border-[#1f2630]">
            <span className="text-[11px] font-sans font-medium text-[#8b95a5]">
              Attributable Deaths
            </span>
            {showLoading ? (
              <div className="flex flex-col gap-1.5 py-0.5">
                <div className="h-7 w-24 bg-white/[0.06] animate-pulse rounded" />
                <div className="h-3 w-20 bg-white/[0.03] animate-pulse rounded" />
              </div>
            ) : deathsChanged && mitigatedData ? (
              <div className="flex flex-col gap-0.5">
                <p className="text-[11px] font-sans tabular-nums text-[#8b95a5] leading-snug">{deaths} <span className="text-[10px]">unmitigated</span></p>
                <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" style={{ color: 'var(--positive)' }}>↓ {mitigatedData.deaths}</p>
              </div>
            ) : (
              <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" data-metric-value="deaths" style={{ color: 'var(--heat-4)' }}>{deaths}</p>
            )}
            {!showLoading && projection && (
              <p className="font-sans text-[11px] text-[#8b95a5] tabular-nums leading-snug">
                {typeof projection.deaths_low === 'number' && typeof projection.deaths_high === 'number' && projection.attributable_deaths > 0
                  ? (() => {
                    const scale = deathsChanged && mitigatedData ? mitigatedData.deathsNum / projection.attributable_deaths : 1;
                    return `P10–P90 · ${Math.round(projection.deaths_low * scale).toLocaleString()}–${Math.round(projection.deaths_high * scale).toLocaleString()} est/yr`;
                  })()
                  : `${formatDeathsRange(effDeathsVal)} est/yr`}
              </p>
            )}
            <p className="text-[10.5px] font-sans text-[#8b95a5] leading-snug">
              Acute heat-only proxy · Gasparrini 2017
            </p>
            {deathsChanged && mitigatedData ? (
              <SavedBadge value={mitigatedData.savedDeaths} />
            ) : isSimulating && !showLoading ? (
              <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                <span className="text-[11px] font-sans font-medium text-[#8B95A5]">No shift</span>
              </div>
            ) : null}
            <AuditButton label="Show derivation" onClick={() => openAudit('mortality')} />
          </div>

          {/* ── 2. ECONOMIC IMPACT ── */}
          <div className="relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5 sm:border-b lg:border-b-0 border-[#1f2630]">
            <span className="text-[11px] font-sans font-medium text-[#8b95a5]">
              Economic Impact
            </span>
            {showLoading ? (
              <div className="flex flex-col gap-1.5 py-0.5">
                <div className="h-7 w-24 bg-white/[0.06] animate-pulse rounded" />
                <div className="h-3 w-16 bg-white/[0.03] animate-pulse rounded" />
              </div>
            ) : lossChanged && mitigatedData ? (
              <div className="flex flex-col gap-0.5">
                <p className="text-[11px] font-sans tabular-nums text-[#8b95a5] leading-snug">{loss}/yr <span className="text-[10px]">unmitigated</span></p>
                <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" style={{ color: 'var(--positive)' }}>↓ {mitigatedData.loss}/yr</p>
              </div>
            ) : (
              <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" data-metric-value="loss" style={{ color: 'var(--heat-2)' }}>{loss}/yr</p>
            )}
            {!showLoading && projection && (
              <p className="font-sans text-[11px] text-[#8b95a5] tabular-nums leading-snug">
                {typeof projection.econ_loss_low === 'number' && typeof projection.econ_loss_high === 'number' && projection.economic_decay_usd > 0
                  ? (() => {
                    const scale = lossChanged && mitigatedData ? mitigatedData.lossNum / projection.economic_decay_usd : 1;
                    return `P10–P90 · ${fmtLoss(projection.econ_loss_low * scale)} – ${fmtLoss(projection.econ_loss_high * scale)}`;
                  })()
                  : `Assumed ±8% band · ${formatEconomicRange(effLossVal)}`}
              </p>
            )}
            <p className="text-[10.5px] font-sans text-[#8b95a5] leading-snug">
              {primaryData?.display_contract?.economic_scope_short
                ?? `${resolvedLossLabel} (incl. reduced-form infra stress; excl. insured assets/health)`}
            </p>
            {lossChanged && mitigatedData ? (
              <SavedBadge value={`${mitigatedData.savedLoss}/yr`} />
            ) : isSimulating && !showLoading ? (
              <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                <span className="text-[11px] font-sans font-medium text-[#8B95A5]">No shift</span>
              </div>
            ) : null}
            <AuditButton label="Show derivation" onClick={() => openAudit('economics')} />
          </div>

          {/* ── 3. HEATWAVE DAYS ── */}
          <div className="relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5 sm:border-r lg:border-r-0 border-[#1f2630]">
            <span className="text-[11px] font-sans font-medium text-[#8b95a5]">
              Heatwave Days
            </span>
            {showLoading ? (
              <div className="flex flex-col gap-1.5 py-0.5">
                <div className="h-7 w-20 bg-white/[0.06] animate-pulse rounded" />
              </div>
            ) : hwChanged && mitigatedData ? (
              <div className="flex flex-col gap-0.5">
                <p className="text-[11px] font-sans tabular-nums text-[#8b95a5] leading-snug">{heatwave}d <span className="text-[10px]">unmitigated</span></p>
                <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" style={{ color: 'var(--positive)' }}>↓ {mitigatedData.heatwave}d</p>
              </div>
            ) : (
              <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" data-metric-value="heatwave" style={{ color: 'var(--heat-3)' }}>{heatwave}d</p>
            )}
            {!showLoading && projection && (() => {
              const hwShiftVal = effHwVal - projection.heatwave_days;
              const lo = projection.hw_days_low != null
                ? Math.max(0, Math.round(projection.hw_days_low + hwShiftVal))
                : Math.round(effHwVal * (1 - ASSUMED_BANDS.heatwave_days_display_band_pct / 100));
              const hi = projection.hw_days_high != null
                ? Math.max(lo, Math.round(projection.hw_days_high + hwShiftVal))
                : Math.round(effHwVal * (1 + ASSUMED_BANDS.heatwave_days_display_band_pct / 100));
              return (
                <p
                  className="font-sans text-[11px] text-[#8b95a5] tabular-nums leading-snug"
                  title={projection.hw_days_low != null ? 'Ensemble P10–P90 range' : 'Assumed display band'}
                >
                  {lo}–{hi} d/yr
                </p>
              );
            })()}
            <p
              className="text-[10.5px] font-sans text-[#8b95a5] leading-snug"
              title="Individual days per year exceeding the local 2011–2020 95th-percentile daily max temperature (not consecutive multi-day heatwave spells)."
            >
              Exceedance days &gt; P95 · {formatEnsembleLabel(projection, { short: true })}
            </p>
            {hwChanged && mitigatedData ? (() => {
              const hwDeltaVal = Math.max(0, Math.round(Number(heatwave) - mitigatedData.heatwaveNum));
              return (
                <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                  <span className="text-[11px] font-sans font-medium tabular-nums" style={{ color: 'var(--positive)' }}>
                    −{hwDeltaVal} {hwDeltaVal === 1 ? 'day/yr' : 'days/yr'}
                  </span>
                </div>
              );
            })() : isSimulating && !showLoading ? (
              <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                <span className="text-[11px] font-sans font-medium text-[#8B95A5]">No shift</span>
              </div>
            ) : null}
          </div>

          {/* ── 4. PEAK TXx ── */}
          <div className="relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3.5">
            <span className="text-[11px] font-sans font-medium text-[#8b95a5]">
              Peak TXx
            </span>
            {showLoading ? (
              <div className="flex flex-col gap-1.5 py-0.5">
                <div className="h-7 w-20 bg-white/[0.06] animate-pulse rounded" />
              </div>
            ) : tempChanged && mitigatedData ? (
              <div className="flex flex-col gap-0.5">
                <p className="text-[11px] font-sans tabular-nums text-[#8b95a5] leading-snug">{temp}°C <span className="text-[10px]">unmitigated</span></p>
                <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" style={{ color: 'var(--positive)' }}>↓ {mitigatedData.temp}°C</p>
              </div>
            ) : (
              <p className="text-2xl leading-tight font-sans font-semibold tabular-nums" data-metric-value="temp" style={{ color: 'var(--heat-2)' }}>{temp}°C</p>
            )}
            {!showLoading && peakTxxVal != null && (() => {
              const hasRealBand = projection?.txx_low != null && projection?.txx_high != null;
              const lo = hasRealBand
                ? projection!.txx_low! + txxShift
                : peakTxxVal + txxShift - ASSUMED_BANDS.peak_txx_display_band_c;
              const hi = hasRealBand
                ? projection!.txx_high! + txxShift
                : peakTxxVal + txxShift + ASSUMED_BANDS.peak_txx_display_band_c;
              return (
                <p
                  className="font-sans text-[11px] text-[#8b95a5] tabular-nums leading-snug"
                  title={hasRealBand ? 'Ensemble P10–P90 asymmetric range' : 'Assumed display band'}
                >
                  {lo.toFixed(1)}–{hi.toFixed(1)}°C
                </p>
              );
            })()}
            <p className="text-[10.5px] font-sans text-[#8b95a5] leading-snug">
              Annual max TXx · {formatEnsembleLabel(projection, { short: true })}
            </p>
            {tempChanged && mitigatedData ? (() => {
              const txxDelta = Math.max(0, Number(temp) - Number(mitigatedData.temp));
              return (
                <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                  <span className="text-[11px] font-sans font-medium tabular-nums" style={{ color: 'var(--positive)' }}>
                    {txxDelta < 0.05 ? '0.0°C' : `−${txxDelta.toFixed(1)}°C`}
                  </span>
                </div>
              );
            })() : isSimulating && !showLoading ? (
              <div className="inline-flex items-center self-start px-2 py-0.5 rounded-[4px] bg-[var(--raised)] shrink-0" style={{ border: '1px solid var(--hairline)' }}>
                <span className="text-[11px] font-sans font-medium text-[#8B95A5]">No shift</span>
              </div>
            ) : null}
          </div>
        </div>
      )}

      {isInitialized && !primaryLoading && (
        <div className="relative h-auto shrink-0 flex flex-col">
          {(() => {
            const ci = climateIntelligence ?? primaryData?.climateIntelligence;
            const koppenCode = typeof ci?.koppen_class === 'string' ? ci.koppen_class.trim() : '';
            const normalizedIntel = koppenCode ? { ...ci, koppen_class: koppenCode } : ci;
            return (
              <div className="relative h-auto shrink-0 flex flex-col gap-1.5 px-4 py-3 border-t border-[#1f2630]" style={{ background: 'var(--raised)' }}>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[11px] font-sans font-semibold text-[#F3F6FA]">
                    Scientific Note
                  </p>
                  {koppenCode && (
                    <span className="text-[10.5px] font-sans tabular-nums px-1.5 py-0.5 rounded-[2px] text-[#CBD5E1] border border-white/[0.08] bg-[#0D1117]">
                      {koppenCode}
                    </span>
                  )}
                </div>
                <p className="text-[11px] font-sans leading-relaxed text-[#9AA5B4]">
                  {getBiomeAdaptationNote(normalizedIntel)}
                </p>
              </div>
            );
          })()}
          <LineageBadge metadata={primaryData?.metadata} />
        </div>
      )}
    </div>
  );
});