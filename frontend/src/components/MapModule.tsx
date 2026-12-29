'use client';
import React, { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import dynamic from 'next/dynamic';
import { useClimateData, type CityClimateData } from '@/context/ClimateDataContext';
import { type MapRef } from 'react-map-gl/maplibre';
import { fmtLoss } from './MapHelpers';
import { LeftPanel, RightPanel, type PanelSelectedCity, type MitigatedData } from './MapPanels';
import { AnalyticsSection } from './MapCharts';
import { detectH3Resolution } from './pdf/mapCapture';
import MapCanvas from './map/MapCanvas';
import HistoricalErasPanel from './map/HistoricalErasPanel';
import CityUrbanProfile from './CityUrbanProfile';
import type { UrbanProfileData } from '@/types/climate';
import type { DerivationSectionData } from './ui/DerivationModal';

const DerivationModal = dynamic(() => import('./ui/DerivationModal'), { ssr: false });

const INITIAL_MAP_VIEW_STATE = { longitude: 0, latitude: 20, zoom: 1.8, pitch: 0, bearing: 0 };
import {
  buildHexGeometryBase,
  computeColorScaleDomain,
  computeHexCoolingDeltaC,
  computeLstColorScaleDomain,
  recolorHexGeoJson,
  type H3Datum,
  type HexMapMode,
  type LstDomainResult,
  type RawHexInput,
} from './map/hexLayer';
import type { ExportOpenDataPayload } from '@/lib/exportOpenData';
import { mergeDashboardUrlInPlace, parseDashboardUrlState } from '@/lib/urlState';
import { computeMitigatedImpacts, resolveCityMitigationCaps } from '@/lib/adaptationPhysics';
import { fetchEngineComputeWithFallback } from '@/lib/clientClimateFallback';
import { formatEnsembleLabel } from '@/lib/ensembleLabel';
import {
  searchLocalCities,
  type KoppenFilter,
  type RegionFilter,
} from '@/lib/citySearch';

const FRIENDLY_RATE_LIMIT_MSG =
  'Climate data server is momentarily busy for uncached cities. Retry in ~45 seconds, or explore one of our 25 instant pre-loaded cities.';

function sanitizeErrorForUi(status: number, raw: string): string {
  if (status === 429 || /rate[- ]?limit|too many requests|429/i.test(raw)) {
    return FRIENDLY_RATE_LIMIT_MSG;
  }
  const stripped = raw.replace(/^Engine\s+\d+\s*(\([^)]*\))?:\s*/i, '').trim();
  if (/https?:\/\//i.test(stripped) || stripped.startsWith('{') || stripped.includes('"detail"')) {
    if (status === 503) {
      return 'Climate data is temporarily unavailable for this city. Please retry shortly or pick a pre-loaded city.';
    }
    return `Unable to load projection right now (HTTP ${status || 500}). Please retry.`;
  }
  if (/location not found/i.test(stripped)) {
    return 'Location not found—please select from dropdown.';
  }
  return stripped || 'Unable to load projection right now. Please retry.';
}

type SelectedCity = PanelSelectedCity;
type ViewState = { longitude: number; latitude: number; zoom: number; pitch: number; bearing: number };

const PREDICT_CACHE = new Map<string, Record<string, unknown>>();
const MAX_PREDICT_CACHE = 40;

const MapModule = React.memo(function MapModule({
  onTargetLocked,
  onLoadingCityChange,
  onExportDataReady,
  onRegisterPdfExporter,
  onOpenDeepDive,
  isVisible = true,
}: {
  onTargetLocked?: (city: string) => void;
  onLoadingCityChange?: (state: { isLoading: boolean; cityName: string | null }) => void;
  onExportDataReady?: (payload: ExportOpenDataPayload | null) => void;
  onRegisterPdfExporter?: (fn: (() => Promise<void>) | null) => void;
  onOpenDeepDive?: () => void;
  isVisible?: boolean;
}) {
  const { hydratePrimaryData, primaryData, canopy, setCanopy, coolRoof, setCoolRoof, setPrimaryAiAnalysis, comparePeers } = useClimateData();

  const [isInitialized, setIsInitialized] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [pendingCityName, setPendingCityName] = useState<string | null>(null);
  const [hexMapMode, setHexMapMode] = useState<HexMapMode>('txx');
  const [thermalLayerMode, setThermalLayerMode] = useState<'air' | 'lst'>('air');
  const [lstLoading, setLstLoading] = useState(false);
  const [lstError, setLstError] = useState<string | null>(null);
  const [lstData, setLstData] = useState<{
    available: boolean;
    scene_dates?: string[];
    min_lst_c?: number;
    max_lst_c?: number;
    city_median_lst_c?: number;
    coverage_pct?: number;
    cells: Record<string, { lst_c: number; anomaly_c: number }>;
  } | null>(null);
  const lstCacheRef = useRef<Map<string, {
    available: boolean;
    scene_dates?: string[];
    min_lst_c?: number;
    max_lst_c?: number;
    city_median_lst_c?: number;
    coverage_pct?: number;
    cells: Record<string, { lst_c: number; anomaly_c: number }>;
  }>>(new Map());
  const lstAbortRef = useRef<AbortController | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [committedSearchLabel, setCommittedSearchLabel] = useState('');
  const [koppenFilter, setKoppenFilter] = useState<KoppenFilter>('ALL');
  const [regionFilter, setRegionFilter] = useState<RegionFilter>('GLOBAL');
  const [selectedCity, setSelectedCity] = useState<SelectedCity | null>(null);
  const predictAbortRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);
  const lastFailedCityRef = useRef<SelectedCity | null>(null);
  const previousSnapshotRef = useRef<{
    selectedCity: SelectedCity;
    committedSearchLabel: string;
    hexData: Array<RawHexInput & { position: [number, number]; risk_weight?: number }>;
    backendDomain: [number, number] | null;
    auditTrail: Record<string, unknown> | null;
    aiAnalysis: Record<string, string> | null;
    historicalEras: Record<string, { label: string; peak_temp: string; avg_mean_temp: string }> | null;
    predictClimateIntel: Record<string, unknown> | null;
    predictUrbanProfile: UrbanProfileData | null;
    predictLossMeta: { label?: string; scope?: string } | null;
    predictConfidence: { tier?: string; label?: string; uncertainty_note?: string; historical_data_available?: boolean } | null;
    chartData: { heatwave: Array<{ year: string; val: number }>; economic: Array<{ year: string; noAction: number; adapt: number }> };
    canopy: number;
    coolRoof: number;
    primaryData: CityClimateData | null;
  } | null>(null);

  const [ssp, setSsp] = useState('SSP2-4.5');
  const [year, setYear] = useState('2050');
  const didAutoRun = useRef(false);
  const urlSyncTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingUrlMitigationRef = useRef<{ canopy: number; albedo: number } | null>(null);

  // Hydrate ssp/year from URL or localStorage after mount to avoid hydration mismatches
  useEffect(() => {
    const parsed = parseDashboardUrlState(window.location.search);
    let stored: { ssp?: string; year?: string } = {};
    try { stored = JSON.parse(localStorage.getItem('op_sync_state') || '{}'); } catch { /* ignore */ }
    if (parsed.ssp) setSsp(parsed.ssp);
    else if (stored.ssp === 'SSP2-4.5' || stored.ssp === 'SSP5-8.5') setSsp(stored.ssp);
    if (parsed.year) setYear(String(parsed.year));
    else if (stored.year && ['2030', '2040', '2050'].includes(stored.year)) setYear(stored.year);
  }, []);

  const [isMobile, setIsMobile] = useState(false);
  const [mapInteractive, setMapInteractive] = useState(false);
  const mapLockTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const overlayLastTapRef = useRef<number>(0);
  const overlayTouchStartRef = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => { localStorage.setItem('op_sync_state', JSON.stringify({ ssp, year })); }, [ssp, year]);

  useEffect(() => {
    const check = () => setIsMobile(window.innerWidth < 768);
    check();
    window.addEventListener('resize', check, { passive: true });
    return () => window.removeEventListener('resize', check);
  }, []);

  useEffect(() => () => { if (mapLockTimerRef.current) clearTimeout(mapLockTimerRef.current); }, []);

  const writeShareUrl = useCallback((cityName: string, lat: number, lng: number) => {
    mergeDashboardUrlInPlace({
      city: cityName,
      lat,
      lng,
      year,
      ssp,
      canopy,
      albedo: coolRoof,
    });
  }, [year, ssp, canopy, coolRoof]);

  const unlockMap = useCallback(() => {
    setMapInteractive(true);
    if (mapLockTimerRef.current) clearTimeout(mapLockTimerRef.current);
    mapLockTimerRef.current = setTimeout(() => setMapInteractive(false), 8000);
  }, []);

  const lockMap = useCallback(() => {
    setMapInteractive(false);
    if (mapLockTimerRef.current) clearTimeout(mapLockTimerRef.current);
  }, []);

  const handleOverlayTouchStart = useCallback((e: React.TouchEvent) => {
    overlayTouchStartRef.current = { x: e.touches[0].clientX, y: e.touches[0].clientY };
  }, []);

  const handleOverlayTouchEnd = useCallback((e: React.TouchEvent) => {
    if (!overlayTouchStartRef.current) return;
    const dx = Math.abs(e.changedTouches[0].clientX - overlayTouchStartRef.current.x);
    const dy = Math.abs(e.changedTouches[0].clientY - overlayTouchStartRef.current.y);
    overlayTouchStartRef.current = null;
    if (dx > 8 || dy > 8) return;
    const now = Date.now();
    if (now - overlayLastTapRef.current < 300) unlockMap();
    overlayLastTapRef.current = now;
  }, [unlockMap]);

  const lastFittedKeyRef = useRef<string>('');
  const [loadedHexMeta, setLoadedHexMeta] = useState<{ city: string; lat: number; lng: number } | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const legendRef = useRef<HTMLDivElement | null>(null);
  const [hexData, setHexData] = useState<Array<RawHexInput & { position: [number, number]; risk_weight?: number }>>([]);
  const [backendDomain, setBackendDomain] = useState<[number, number] | null>(null);
  const [hoveredHex, setHoveredHex] = useState<{ object: H3Datum; x: number; y: number } | null>(null);
  const [predictClimateIntel, setPredictClimateIntel] = useState<Record<string, unknown> | null>(null);
  const [predictUrbanProfile, setPredictUrbanProfile] = useState<UrbanProfileData | null>(null);
  const [predictLossMeta, setPredictLossMeta] = useState<{ label?: string; scope?: string } | null>(null);
  const [predictConfidence, setPredictConfidence] = useState<{ tier?: string; label?: string; uncertainty_note?: string; historical_data_available?: boolean } | null>(null);
  const [auditTrail, setAuditTrail] = useState<Record<string, unknown> | null>(null);
  const [aiAnalysis, setAiAnalysis] = useState<Record<string, string> | null>(null);
  const [chartData, setChartData] = useState<{ heatwave: Array<{ year: string; val: number }>; economic: Array<{ year: string; noAction: number; adapt: number }> }>({ heatwave: [], economic: [] });
  const [historicalEras, setHistoricalEras] = useState<Record<string, { label: string; peak_temp: string; avg_mean_temp: string }> | null>(null);
  const [auditOpen, setAuditOpen] = useState(false);
  const [auditKey, setAuditKey] = useState<'mortality' | 'economics' | 'wetbulb'>('mortality');

  const isSimulating = canopy > 0 || coolRoof > 0;
  const openAudit = useCallback((k: 'mortality' | 'economics' | 'wetbulb') => { setAuditKey(k); setAuditOpen(true); }, []);
  const handleZoomIn = useCallback(() => { mapRef.current?.zoomIn(); }, []);
  const handleZoomOut = useCallback(() => { mapRef.current?.zoomOut(); }, []);
  const handleMitigationChange = useCallback(
    (t: 'canopy' | 'coolRoof', v: number) => (t === 'canopy' ? setCanopy(v) : setCoolRoof(v)),
    [setCanopy, setCoolRoof],
  );
  const mapRef = useRef<MapRef | null>(null);
  const handleDownloadPdfRef = useRef<(() => Promise<void>) | null>(null);

  const handleDownloadPdf = useCallback(async () => {
    await handleDownloadPdfRef.current?.();
  }, []);
  void handleDownloadPdf;

  const hasValidCoords = Boolean(
    selectedCity &&
    Number.isFinite(selectedCity.lat ?? selectedCity.latitude) &&
    Number.isFinite(selectedCity.lng ?? selectedCity.longitude) &&
    (Math.abs((selectedCity.lat ?? selectedCity.latitude)!) >= 0.001 ||
     Math.abs((selectedCity.lng ?? selectedCity.longitude)!) >= 0.001)
  );

  const canGenerate = hasValidCoords && !isLoading;

  // Auto-clear stale location error as soon as valid coordinates are present
  useEffect(() => {
    if (hasValidCoords && apiError?.includes("Location not found")) {
      setApiError(null);
    }
  }, [hasValidCoords, apiError]);

  const currentProjection = useMemo(() => {
    if (!primaryData?.projections?.length) return null;
    const y = Number(year);
    return primaryData.projections.find(p => p.year === y) ??
      primaryData.projections.reduce((closest, p) => Math.abs(p.year - y) < Math.abs(closest.year - y) ? p : closest);
  }, [primaryData, year]);

  const biomeCoolingParams = useMemo(() => {
    const ci = primaryData?.climateIntelligence ?? predictClimateIntel;
    const ap = (ci?.adaptation_params as { canopy_max_c?: number; albedo_max_c?: number; wbt_efficiency?: number } | undefined);
    const koppen = typeof ci?.koppen_class === 'string' ? ci.koppen_class : undefined;
    return {
      canopyMax: ap?.canopy_max_c ?? 1.2,
      albedoMax: ap?.albedo_max_c ?? 0.8,
      wbtEff: ap?.wbt_efficiency ?? 0.75,
      koppen,
    };
  }, [primaryData?.climateIntelligence, predictClimateIntel]);

  const activeAdaptationLat = selectedCity?.lat ?? selectedCity?.latitude ?? 0;

  const mitigatedData = useMemo((): MitigatedData | null => {
    if (!isInitialized || !currentProjection) return null;
    const baseT = currentProjection.peak_txx_c ?? currentProjection.peak_tx5d_c;
    const baseTx5d = currentProjection.peak_tx5d_c;
    const baseTmean = currentProjection.mean_temp_c;
    const baseH = currentProjection.heatwave_days;
    const baseW = currentProjection.wbt_max_c;
    const baseD = currentProjection.attributable_deaths;
    const baseL = currentProjection.economic_decay_usd;
    const activeProfile = primaryData?.urban_profile ?? predictUrbanProfile;
    const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(activeProfile);
    const effCanopy = Math.min(canopy, maxCanopyCap);
    const effAlbedo = Math.min(coolRoof, maxRoofCap);

    const imp = computeMitigatedImpacts({
      canopy: effCanopy,
      albedo: effAlbedo,
      canopyMax: biomeCoolingParams.canopyMax,
      albedoMax: biomeCoolingParams.albedoMax,
      lat: activeAdaptationLat,
      koppen: biomeCoolingParams.koppen,
      rhP95: primaryData?.era5_humidity_p95,
      baseWbtEff: biomeCoolingParams.wbtEff,
      baseTxx: baseT,
      baseTx5d,
      baseTmean,
      baseEra5Mean: primaryData?.baseline?.baseline_mean_c ?? undefined,
      baseP95: primaryData?.threshold_c,
      baseHwDays: baseH,
      heatwave_days_exact: currentProjection.heatwave_days_exact,
      baseWbt: baseW,
      baseDeaths: baseD,
      baseLossUsd: baseL,
      baseUhi: currentProjection.uhi_intensity_c,
      gdpUsd: primaryData?.gdp_usd,
      population: primaryData?.population,
      builtUpPct: activeProfile?.built_pct ?? null,
    });
    const mitHW = Math.round(imp.mitHwDays);
    return {
      temp: imp.mitTxx.toFixed(1),
      tempDelta: Math.max(0, baseT - imp.mitTxx).toFixed(1),
      tempNum: imp.mitTxx,
      wbt: imp.mitWbt.toFixed(1),
      wbtDelta: Math.max(0, baseW - imp.mitWbt).toFixed(1),
      heatwave: mitHW.toString(),
      hwDelta: Math.max(0, Math.round(baseH) - mitHW).toString(),
      heatwaveNum: mitHW,
      deaths: imp.mitDeaths.toLocaleString(),
      savedDeaths: imp.savedDeaths.toLocaleString(),
      savedDeathsNum: imp.savedDeaths,
      deathsNum: imp.mitDeaths,
      loss: fmtLoss(imp.mitLossUsd),
      savedLoss: fmtLoss(imp.savedLossUsd),
      savedLossNum: imp.savedLossUsd,
      lossNum: imp.mitLossUsd,
    };
  }, [isInitialized, currentProjection, canopy, coolRoof, biomeCoolingParams, activeAdaptationLat, primaryData, predictUrbanProfile]);

  const baseDeathsNum = currentProjection?.attributable_deaths ?? 0;

  const handleInitialize = useCallback(async (passedCity?: SelectedCity | unknown) => {
    // Guard against React synthetic mouse/form event being treated as a SelectedCity
    const validPassedCity: SelectedCity | null =
      passedCity && typeof passedCity === 'object' && !('nativeEvent' in passedCity) && ('lat' in passedCity || 'lng' in passedCity || 'locationQuery' in passedCity)
        ? (passedCity as SelectedCity)
        : null;

    const locationQuery = (validPassedCity?.locationQuery || selectedCity?.locationQuery || committedSearchLabel).trim();
    if (!locationQuery) return;

    let cityToLoad: SelectedCity = validPassedCity || selectedCity || { locationQuery };
    let requestLat = cityToLoad.lat ?? cityToLoad.latitude ?? 0;
    let requestLng = cityToLoad.lng ?? cityToLoad.longitude ?? 0;

    // If coordinates are 0, try Tier 1 local search fallback before failing
    if (Math.abs(requestLat) < 0.001 && Math.abs(requestLng) < 0.001) {
      const localMatches = searchLocalCities(locationQuery, 1);
      if (localMatches.length > 0 && (Math.abs(localMatches[0].latitude) >= 0.001 || Math.abs(localMatches[0].longitude) >= 0.001)) {
        requestLat = localMatches[0].latitude;
        requestLng = localMatches[0].longitude;
        cityToLoad = {
          ...cityToLoad,
          lat: requestLat,
          lng: requestLng,
          name: cityToLoad.name || localMatches[0].name,
          country: cityToLoad.country || localMatches[0].country,
        };
      }
    }

    // Hard Guardrail: Never allow lat = 0, lon = 0 to proceed to CMIP6/ERA5 model
    if (Math.abs(requestLat) < 0.001 && Math.abs(requestLng) < 0.001) {
      setApiError("Location not found—please select from dropdown.");
      setIsLoading(false);
      return;
    }

    if (predictAbortRef.current) {
      predictAbortRef.current.abort();
    }
    const controller = new AbortController();
    predictAbortRef.current = controller;
    const reqId = ++requestIdRef.current;

    // Snapshot last loaded city so Cancel or Error rolls back cleanly with zero flash/mismatch
    if (isInitialized && selectedCity) {
      previousSnapshotRef.current = {
        selectedCity,
        committedSearchLabel,
        hexData,
        backendDomain,
        auditTrail,
        aiAnalysis,
        historicalEras,
        predictClimateIntel,
        predictUrbanProfile,
        predictLossMeta,
        predictConfidence,
        chartData,
        canopy,
        coolRoof,
        primaryData,
      };
    }

    const cleanName = cityToLoad.name && cityToLoad.country
      ? `${cityToLoad.name}, ${cityToLoad.country}`
      : locationQuery.split(',').slice(0, 2).map(s => s.trim()).join(', ') || locationQuery;
    const pendingLabel = cityToLoad.name || cleanName.split(',')[0]?.trim() || cleanName;
    const pendingMit = pendingUrlMitigationRef.current;
    pendingUrlMitigationRef.current = null;
    setPendingCityName(pendingLabel);
    onLoadingCityChange?.({ isLoading: true, cityName: pendingLabel });
    setIsLoading(true); setApiError(null); setHoveredHex(null);
    setCanopy(pendingMit ? pendingMit.canopy : 0);
    setCoolRoof(pendingMit ? pendingMit.albedo : 0);
    setHexMapMode('txx');
    if (lstAbortRef.current) {
      lstAbortRef.current.abort();
      lstAbortRef.current = null;
    }
    setThermalLayerMode('air');
    setLstLoading(false);
    setLstError(null);
    setLstData(null);
    const cacheKey = `${cleanName.toLowerCase()}_${requestLat.toFixed(2)}_${requestLng.toFixed(2)}_${year}_${ssp}_0_0`;
    try {
      let data = PREDICT_CACHE.get(cacheKey);
      if (!data) {
        const res = await fetchEngineComputeWithFallback(
          { city: locationQuery, lat: requestLat, lng: requestLng, ssp, year, canopy: 0, coolRoof: 0 },
          controller.signal,
        );
        if (!res.ok) {
          let errorDetail = '';
          try {
            const errData = await res.json();
            if (typeof errData.error === 'string') errorDetail = errData.error;
            else if (typeof errData.detail === 'string') errorDetail = errData.detail;
          } catch { /* fallback to status code */ }
          throw new Error(sanitizeErrorForUi(res.status, errorDetail));
        }
        data = await res.json();
        if (!data) throw new Error('Empty engine response');
        if (data.error) {
          throw new Error(sanitizeErrorForUi(500, String(data.error)));
        }
        if (PREDICT_CACHE.size >= MAX_PREDICT_CACHE) {
          const oldestKey = PREDICT_CACHE.keys().next().value;
          if (oldestKey) PREDICT_CACHE.delete(oldestKey);
        }
        PREDICT_CACHE.set(cacheKey, data);
      }
      if (controller.signal.aborted || requestIdRef.current !== reqId) return;

      lastFailedCityRef.current = null;
      const resolved = data.resolvedLocation as { lat?: number; latitude?: number; lng?: number; longitude?: number; elevation?: number } | undefined;
      const resolvedLat = typeof (resolved?.lat ?? resolved?.latitude) === 'number' ? (resolved?.lat ?? resolved?.latitude)! : requestLat;
      const resolvedLng = typeof (resolved?.lng ?? resolved?.longitude) === 'number' ? (resolved?.lng ?? resolved?.longitude)! : requestLng;
      const lockedCity: SelectedCity = { ...cityToLoad, locationQuery: cleanName, lat: resolvedLat, lng: resolvedLng, name: cityToLoad.name || cleanName.split(',')[0]?.trim() || cleanName };
      setSelectedCity(lockedCity); setCommittedSearchLabel(cleanName); writeShareUrl(cleanName, resolvedLat, resolvedLng);
      const hexList = (data.hexGrid as Array<RawHexInput & { position: [number, number]; risk_weight?: number }>) || [];
      if (hexList.length === 0 && resolvedLat !== 0 && resolvedLng !== 0) {
        mapRef.current?.flyTo({ center: [resolvedLng, resolvedLat], zoom: 11.7, duration: 580, essential: true });
      }
      const aiPayload = (data.aiAnalysis as Record<string, string>) ?? null;
      setLoadedHexMeta({ city: cleanName, lat: resolvedLat, lng: resolvedLng });
      setHexData(hexList); setAuditTrail((data.auditTrail as Record<string, unknown>) ?? null); setAiAnalysis(aiPayload); setPrimaryAiAnalysis(aiPayload);
      setHistoricalEras((data.historicalEras as Record<string, { label: string; peak_temp: string; avg_mean_temp: string }>) ?? null);
      const ciIntel = (data.climateIntelligence as Record<string, unknown>) ?? null;
      setPredictClimateIntel(ciIntel);
      setPredictUrbanProfile((data.urban_profile as UrbanProfileData | null) ?? null);
      const metricsObj = (data.metrics as Record<string, unknown>) ?? {};
      setPredictLossMeta({
        label: typeof metricsObj.loss_label === 'string' ? metricsObj.loss_label : undefined,
        scope: typeof metricsObj.loss_scope === 'string' ? metricsObj.loss_scope : undefined,
      });
      const elevVal = typeof resolved?.elevation === 'number' ? resolved.elevation : null;

      const metaObj = (data.metadata as { color_scale_domain?: unknown[]; historical_data_available?: boolean }) ?? {};
      const confObj = (data.confidence as { tier?: string; label?: string; uncertainty_note?: string; historical_data_available?: boolean } | undefined) ?? null;
      setPredictConfidence(
        confObj
          ? {
              ...confObj,
              historical_data_available:
                confObj.historical_data_available ?? metaObj.historical_data_available,
            }
          : metaObj.historical_data_available !== undefined
          ? { historical_data_available: metaObj.historical_data_available }
          : null,
      );
      const dom = metaObj.color_scale_domain;
      setBackendDomain(Array.isArray(dom) && dom.length === 2 ? [Number(dom[0]), Number(dom[1])] : null);
      const chartsObj = (data.charts as { heatwave?: Array<{ year: string; val: number }>; economic?: Array<{ year: string; noAction: number; adapt: number }> }) ?? {};
      if (data.charts) {
        let hw = chartsObj.heatwave || [];
        if (hw.length > 0 && !hw.some(d => String(d.year) === '2050')) {
          const last = hw[hw.length - 1];
          const prev = hw.length >= 2 ? hw[hw.length - 2] : last;
          const growth = last && prev ? Math.max(3, Math.round(last.val - prev.val)) : 10;
          hw = [...hw, { year: '2050', val: Math.max(last.val, last.val + growth) }];
        }
        setChartData({ heatwave: hw, economic: chartsObj.economic || [] });
      }
      setIsInitialized(true);
      const hydrated: CityClimateData = {
        city_name: cleanName,
        lat: resolvedLat,
        lng: resolvedLng,
        ssp,
        canopy_offset_pct: 0,
        albedo_offset_pct: 0,
        threshold_c: Number(data.threshold_c ?? 0),
        tx5d_baseline_c: Number(data.tx5d_baseline_c ?? 0),
        txx_baseline_c: typeof data.txx_baseline_c === 'number' ? data.txx_baseline_c : undefined,
        cooling_offset_c: Number(data.cooling_offset_c ?? 0),
        gdp_usd: Number(data.gdp_usd ?? 0),
        population: Number(data.population ?? 0),
        death_rate: typeof data.death_rate === 'number' && Number.isFinite(data.death_rate) ? data.death_rate : null,
        projections: Array.isArray(data.projections) ? (data.projections as CityClimateData['projections']) : [],
        baseline: (data.baseline as CityClimateData['baseline']) ?? { baseline_mean_c: 0 },
        era5_humidity_p95: typeof data.era5_humidity_p95 === 'number' ? data.era5_humidity_p95 : 70.0,
        climateIntelligence: ciIntel,
        urban_profile: (data.urban_profile as UrbanProfileData | null) ?? null,
        country_vault: (data.country_vault as CityClimateData['country_vault']) ?? null,
        ppp_price_level_ratio:
          typeof data.ppp_price_level_ratio === 'number' && Number.isFinite(data.ppp_price_level_ratio)
            ? data.ppp_price_level_ratio
            : ((data.country_vault as CityClimateData['country_vault'])?.ppp_price_level_ratio ?? null),
        ppp_year:
          typeof data.ppp_year === 'number' && Number.isFinite(data.ppp_year)
            ? data.ppp_year
            : ((data.country_vault as CityClimateData['country_vault'])?.ppp_year ?? null),
        adaptation_presets: (data.adaptation_presets as CityClimateData['adaptation_presets']) ?? null,
        display_contract: (data.display_contract as CityClimateData['display_contract']) ?? null,
        elevation: elevVal ?? 0,
        metadata: (data.metadata as CityClimateData['metadata']) ?? undefined,
        fetched_at: Date.now(),
        fetch_duration_ms: 0,
      };
      hydratePrimaryData(hydrated);
      if (!aiPayload && data.brief_payload) {
        const brief = data.brief_payload as Record<string, unknown>;
        const metricsObj2 = (data.metrics as Record<string, unknown>) ?? {};
        const targetProj = Array.isArray(data.projections)
          ? (data.projections as Array<{ year?: number; economic_decay_usd?: number }>).find((p) => Number(p.year) === Number(year))
          : null;
        void fetch('/api/engine', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: controller.signal,
          body: JSON.stringify({
            endpoint: '/api/analyst-summary',
            payload: {
              city: cleanName,
              ssp,
              year,
              canopy: 0,
              coolRoof: 0,
              peak_txx_c: Number(metricsObj2.peak_txx ?? metricsObj2.temp ?? 0),
              heatwave_days: Number(metricsObj2.heatwave ?? 0),
              attributable_deaths: Number(String(metricsObj2.deaths ?? '0').replace(/,/g, '')) || 0,
              total_loss_usd: Number(targetProj?.economic_decay_usd ?? 0),
              brief_payload: brief,
            },
          }),
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((j) => {
            if (!controller.signal.aborted && j?.aiAnalysis) {
              setAiAnalysis(j.aiAnalysis as Record<string, string>);
              setPrimaryAiAnalysis(j.aiAnalysis as Record<string, string>);
            }
          })
          .catch(() => { /* non-fatal async narrative */ });
      }
      if (onTargetLocked) onTargetLocked(cleanName);
    } catch (err: unknown) {
      if ((err instanceof DOMException && err.name === 'AbortError') || controller.signal.aborted || requestIdRef.current !== reqId) return;
      lastFailedCityRef.current = cityToLoad;
      const rawMsg = err instanceof Error ? err.message : 'Unable to load projection right now. Please retry.';
      setApiError(sanitizeErrorForUi(0, rawMsg));
      // Restore previous city cleanly so KPIs, header pill, and map never desync or shimmer forever
      const snap = previousSnapshotRef.current;
      if (snap) {
        setSelectedCity(snap.selectedCity);
        setCommittedSearchLabel(snap.committedSearchLabel);
        setHexData(snap.hexData);
        setBackendDomain(snap.backendDomain);
        setAuditTrail(snap.auditTrail);
        setAiAnalysis(snap.aiAnalysis);
        setPrimaryAiAnalysis(snap.aiAnalysis);
        setHistoricalEras(snap.historicalEras);
        setPredictClimateIntel(snap.predictClimateIntel);
        setPredictUrbanProfile(snap.predictUrbanProfile);
        setPredictLossMeta(snap.predictLossMeta);
        setPredictConfidence(snap.predictConfidence);
        setChartData(snap.chartData);
        setCanopy(snap.canopy);
        setCoolRoof(snap.coolRoof);
        if (snap.primaryData) hydratePrimaryData(snap.primaryData);
        setIsInitialized(true);
      } else {
        setIsInitialized(false);
      }
    } finally {
      if (requestIdRef.current === reqId) {
        predictAbortRef.current = null;
        setIsLoading(false);
        setPendingCityName(null);
        onLoadingCityChange?.({ isLoading: false, cityName: null });
      }
    }
  }, [
    selectedCity, committedSearchLabel, ssp, year, onTargetLocked, onLoadingCityChange, hydratePrimaryData,
    writeShareUrl, setCanopy, setCoolRoof, setPrimaryAiAnalysis, isInitialized, hexData,
    backendDomain, auditTrail, aiAnalysis, historicalEras, predictClimateIntel,
    predictUrbanProfile, predictLossMeta, predictConfidence, chartData, canopy, coolRoof, primaryData,
  ]);

  const handleCancelLoading = useCallback(() => {
    if (predictAbortRef.current) {
      const active = predictAbortRef.current;
      predictAbortRef.current = null;
      requestIdRef.current += 1;
      active.abort();
    }
    const snap = previousSnapshotRef.current;
    setIsLoading(false);
    setPendingCityName(null);
    setApiError(null);
    lastFailedCityRef.current = null;
    onLoadingCityChange?.({ isLoading: false, cityName: null });

    if (snap) {
      setSelectedCity(snap.selectedCity);
      setCommittedSearchLabel(snap.committedSearchLabel);
      setHexData(snap.hexData);
      setBackendDomain(snap.backendDomain);
      setAuditTrail(snap.auditTrail);
      setAiAnalysis(snap.aiAnalysis);
      setPrimaryAiAnalysis(snap.aiAnalysis);
      setHistoricalEras(snap.historicalEras);
      setPredictClimateIntel(snap.predictClimateIntel);
      setPredictUrbanProfile(snap.predictUrbanProfile);
      setPredictLossMeta(snap.predictLossMeta);
      setPredictConfidence(snap.predictConfidence);
      setChartData(snap.chartData);
      setCanopy(snap.canopy);
      setCoolRoof(snap.coolRoof);
      if (snap.primaryData) hydratePrimaryData(snap.primaryData);
      setIsInitialized(true);
      const rLat = snap.selectedCity.lat ?? snap.selectedCity.latitude ?? 0;
      const rLng = snap.selectedCity.lng ?? snap.selectedCity.longitude ?? 0;
      mergeDashboardUrlInPlace({
        city: snap.selectedCity.locationQuery || snap.selectedCity.name || '',
        lat: rLat,
        lng: rLng,
        year,
        ssp,
        canopy: snap.canopy,
        albedo: snap.coolRoof,
      });
    } else {
      setIsInitialized(false);
    }
  }, [onLoadingCityChange, setPrimaryAiAnalysis, setCanopy, setCoolRoof, hydratePrimaryData, year, ssp]);

  // Debounce URL history updates for rapid adaptation slider drags while keeping UI at 0ms
  useEffect(() => {
    if (!isInitialized || !selectedCity) return;
    const lat = selectedCity.lat ?? selectedCity.latitude ?? 0;
    const lng = selectedCity.lng ?? selectedCity.longitude ?? 0;
    if (urlSyncTimerRef.current) clearTimeout(urlSyncTimerRef.current);
    urlSyncTimerRef.current = setTimeout(() => {
      writeShareUrl(selectedCity.locationQuery || selectedCity.name || '', lat, lng);
    }, 200);
    return () => {
      if (urlSyncTimerRef.current) clearTimeout(urlSyncTimerRef.current);
    };
  }, [year, ssp, canopy, coolRoof, isInitialized, selectedCity, writeShareUrl]);

  useEffect(() => {
    if (didAutoRun.current) return;
    const parsed = parseDashboardUrlState(window.location.search);
    if (!parsed.city) return;
    didAutoRun.current = true;
    const restoredCanopy = parsed.canopy ?? 0;
    const restoredAlbedo = parsed.albedo ?? 0;
    pendingUrlMitigationRef.current = { canopy: restoredCanopy, albedo: restoredAlbedo };
    if (restoredCanopy > 0) setCanopy(restoredCanopy);
    if (restoredAlbedo > 0) setCoolRoof(restoredAlbedo);
    let lat = parsed.lat ?? NaN;
    let lng = parsed.lng ?? NaN;
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      const match = searchLocalCities(parsed.city, 1);
      if (match.length > 0) {
        lat = match[0].latitude;
        lng = match[0].longitude;
      }
    }
    const seeded: SelectedCity = {
      locationQuery: parsed.city,
      name: parsed.city.split(',')[0]?.trim() || parsed.city,
      ...(Number.isFinite(lat) ? { lat, latitude: lat } : {}),
      ...(Number.isFinite(lng) ? { lng, longitude: lng } : {}),
    };
    setCommittedSearchLabel(parsed.city); setSelectedCity(seeded); handleInitialize(seeded);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const activeCoolingOffset = useMemo(() => {
    if (!isInitialized || !currentProjection) return 0;
    const activeProfile = primaryData?.urban_profile ?? predictUrbanProfile;
    const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(activeProfile);
    const effCanopy = Math.min(canopy, maxCanopyCap);
    const effAlbedo = Math.min(coolRoof, maxRoofCap);
    return computeMitigatedImpacts({
      canopy: effCanopy,
      albedo: effAlbedo,
      canopyMax: biomeCoolingParams.canopyMax,
      albedoMax: biomeCoolingParams.albedoMax,
      lat: activeAdaptationLat,
      koppen: biomeCoolingParams.koppen,
      rhP95: primaryData?.era5_humidity_p95,
      baseWbtEff: biomeCoolingParams.wbtEff,
      baseTxx: currentProjection.peak_txx_c ?? currentProjection.peak_tx5d_c ?? 25,
      baseTx5d: currentProjection.peak_tx5d_c ?? 25,
      baseTmean: currentProjection.mean_temp_c ?? 20,
      baseEra5Mean: primaryData?.baseline?.baseline_mean_c ?? undefined,
      baseP95: primaryData?.threshold_c,
      baseHwDays: currentProjection.heatwave_days ?? 0,
      heatwave_days_exact: currentProjection.heatwave_days_exact,
      baseWbt: currentProjection.wbt_max_c ?? 22,
      baseDeaths: currentProjection.attributable_deaths ?? 0,
      baseLossUsd: currentProjection.economic_decay_usd ?? 0,
      baseUhi: currentProjection.uhi_intensity_c,
      gdpUsd: primaryData?.gdp_usd,
      population: primaryData?.population,
      builtUpPct: activeProfile?.built_pct ?? null,
    }).cooling;
  }, [isInitialized, canopy, coolRoof, biomeCoolingParams, activeAdaptationLat, currentProjection, primaryData, predictUrbanProfile]);

  const h3Data = useMemo((): H3Datum[] => {
    if (!hexData || hexData.length === 0) return [];
    const cooling = activeCoolingOffset;
    const riskReductionMultiplier = Math.max(0.1, 1 - cooling * 0.08);
    const fallbackTxx = currentProjection?.peak_txx_c ?? currentProjection?.peak_tx5d_c ?? 25.0;
    return hexData.map((d) => ({
      hex: d.hex_id,
      risk: (d.risk_weight || 0) * riskReductionMultiplier,
      temp_c: Math.max(-50, (typeof d.temp_c === 'number' ? d.temp_c : fallbackTxx) - cooling),
      built_pct: d.built_pct ?? null,
      tree_pct: d.tree_pct ?? null,
      veg_pct: d.veg_pct ?? null,
      bare_pct: d.bare_pct ?? null,
      water_pct: d.water_pct ?? null,
      water_edge: Boolean(d.water_edge),
      elev_m: d.elev_m ?? null,
      lc_source: d.lc_source ?? null,
      local_uhi_delta_c: d.local_uhi_delta_c ?? null,
    }));
  }, [hexData, activeCoolingOffset, currentProjection]);

  // Compute H3 polygon rings ONCE per city; slider drags recolor in-place in <5ms
  const hexGeomBase = useMemo(() => {
    const fallbackTxx = currentProjection?.peak_txx_c ?? currentProjection?.peak_tx5d_c ?? 25.0;
    return buildHexGeometryBase(hexData, fallbackTxx);
  }, [hexData, currentProjection?.peak_txx_c, currentProjection?.peak_tx5d_c]);

  useEffect(() => {
    if (!hexData || hexData.length === 0 || !loadedHexMeta) return;
    const firstHex = hexData[0]?.hex_id ?? '';
    const fitKey = `${loadedHexMeta.city}|${loadedHexMeta.lat.toFixed(4)}|${loadedHexMeta.lng.toFixed(4)}|${hexData.length}|${firstHex}`;
    if (lastFittedKeyRef.current === fitKey) return;
    lastFittedKeyRef.current = fitKey;

    let minLng = Infinity;
    let maxLng = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;

    if (hexGeomBase.length > 0) {
      for (const entry of hexGeomBase) {
        for (const pt of entry.ring) {
          const lng = pt[0], lat = pt[1];
          if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
          if (lng < minLng) minLng = lng;
          if (lng > maxLng) maxLng = lng;
          if (lat < minLat) minLat = lat;
          if (lat > maxLat) maxLat = lat;
        }
      }
    } else {
      for (const h of hexData) {
        const lng = h.position[0], lat = h.position[1];
        if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
        if (lng < minLng) minLng = lng;
        if (lng > maxLng) maxLng = lng;
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
      }
    }
    if (!Number.isFinite(minLng) || !Number.isFinite(maxLng) || !Number.isFinite(minLat) || !Number.isFinite(maxLat)) {
      return;
    }

    const raf = requestAnimationFrame(() => {
      try {
        const mlMap = mapRef.current?.getMap?.();
        const container = mlMap?.getContainer?.();
        const w = container?.clientWidth || (isMobile ? 390 : 960);
        const h = container?.clientHeight || (isMobile ? 420 : 640);
        const padding = w >= 768
          ? {
              top: Math.max(72, Math.round(h * 0.10)),
              bottom: Math.max(132, Math.round(h * 0.18)),
              left: Math.max(40, Math.round(w * 0.06)),
              right: Math.max(56, Math.round(w * 0.08)),
            }
          : { top: 64, bottom: 120, left: 24, right: 24 };
        const bounds: [[number, number], [number, number]] = [[minLng, minLat], [maxLng, maxLat]];
        if (mlMap && typeof mlMap.fitBounds === 'function') {
          mlMap.fitBounds(bounds, {
            padding,
            maxZoom: 12.8,
            duration: 500,
          });
        } else {
          mapRef.current?.fitBounds(bounds, {
            padding,
            maxZoom: 12.8,
            duration: 500,
          });
        }
      } catch { /* fitBounds failed */ }
    });
    return () => {
      cancelAnimationFrame(raf);
    };
  }, [hexData, hexGeomBase, loadedHexMeta, isMobile]);

  // Lock Peak TXx color-scale domain to the UNMITIGATED baseline so dragging
  // Canopy / Cool-Roof sliders visibly cools urban hexes on the map.
  const colorScaleDomain = useMemo(() => {
    const fallbackTxx = currentProjection?.peak_txx_c ?? currentProjection?.peak_tx5d_c ?? 25.0;
    const baseTemps = hexData.map((d) => (typeof d.temp_c === 'number' ? d.temp_c : fallbackTxx));
    return computeColorScaleDomain(baseTemps, backendDomain);
  }, [hexData, backendDomain, currentProjection?.peak_txx_c, currentProjection?.peak_tx5d_c]);

  const activeProfileForMap = primaryData?.urban_profile ?? predictUrbanProfile;
  const mapCaps = useMemo(() => resolveCityMitigationCaps(activeProfileForMap), [activeProfileForMap]);
  const effCanopyMap = Math.min(canopy, mapCaps.maxCanopyCap);
  const effAlbedoMap = Math.min(coolRoof, mapCaps.maxRoofCap);

  const maxCoolingDelta = useMemo(() => {
    if (activeCoolingOffset <= 0) return 0;
    let maxD = 0;
    for (const entry of hexGeomBase) {
      const d = computeHexCoolingDeltaC(entry, activeCoolingOffset, effCanopyMap, effAlbedoMap);
      if (d > maxD) maxD = d;
    }
    return Math.max(0.2, Number(maxD.toFixed(2)));
  }, [hexGeomBase, activeCoolingOffset, effCanopyMap, effAlbedoMap]);

  useEffect(() => {
    if (activeCoolingOffset <= 0 && hexMapMode !== 'txx') {
      setHexMapMode('txx');
    }
  }, [activeCoolingOffset, hexMapMode]);

  const lstDomainInfo = useMemo<LstDomainResult | null>(() => {
    if (!lstData?.available || !lstData.cells) return null;
    const vals: number[] = [];
    for (const entry of Object.values(lstData.cells)) {
      if (entry && typeof entry.lst_c === 'number' && Number.isFinite(entry.lst_c)) {
        vals.push(entry.lst_c);
      }
    }
    return computeLstColorScaleDomain(vals);
  }, [lstData]);

  const lstDateLabel = useMemo(() => {
    const dates = lstData?.scene_dates;
    if (!dates || dates.length === 0) return null;
    return dates[0];
  }, [lstData]);

  const handleThermalLayerModeChange = useCallback(async (mode: 'air' | 'lst') => {
    if (mode === 'air') {
      setThermalLayerMode('air');
      setLstError(null);
      return;
    }
    setThermalLayerMode('lst');
    setLstError(null);
    const activeCityName = (selectedCity?.locationQuery || selectedCity?.name || primaryData?.city_name || '').trim();
    const activeLat = selectedCity?.lat ?? selectedCity?.latitude ?? primaryData?.lat;
    const activeLng = selectedCity?.lng ?? selectedCity?.longitude ?? primaryData?.lng;
    if (!activeCityName || typeof activeLat !== 'number' || typeof activeLng !== 'number') {
      setLstError('Cloud-free Landsat scene unavailable');
      return;
    }
    const activeRes =
      hexGeomBase.length > 0
        ? detectH3Resolution([{ hex: hexGeomBase[0].h3, risk: 0, temp_c: 0 }]) || 8
        : 8;
    const key = `${activeCityName.toLowerCase()}:${activeLat.toFixed(3)}:${activeLng.toFixed(3)}:r${activeRes}`;
    const cached = lstCacheRef.current.get(key);
    if (cached) {
      setLstData(cached);
      if (!cached.available) setLstError('Cloud-free Landsat scene unavailable');
      return;
    }
    if (lstAbortRef.current) {
      lstAbortRef.current.abort();
    }
    const ctrl = new AbortController();
    lstAbortRef.current = ctrl;
    setLstLoading(true);
    try {
      const qs = new URLSearchParams({
        endpoint: '/api/thermal-lst',
        city: activeCityName,
        lat: activeLat.toFixed(4),
        lng: activeLng.toFixed(4),
        res: String(activeRes),
      });
      const resp = await fetch(`/api/engine?${qs.toString()}`, {
        method: 'GET',
        signal: ctrl.signal,
      });
      if (ctrl.signal.aborted) return;
      if (!resp.ok) {
        setLstData(null);
        setLstError('Cloud-free Landsat scene unavailable');
        return;
      }
      const data = await resp.json();
      if (ctrl.signal.aborted) return;
      if (data && data.available && data.cells && Object.keys(data.cells).length > 0) {
        lstCacheRef.current.set(key, data);
        setLstData(data);
        setLstError(null);
      } else {
        lstCacheRef.current.set(key, { available: false, cells: {} });
        setLstData(null);
        setLstError('Cloud-free Landsat scene unavailable');
      }
    } catch (err) {
      if ((err as { name?: string })?.name === 'AbortError') return;
      setLstData(null);
      setLstError('Cloud-free Landsat scene unavailable');
    } finally {
      if (lstAbortRef.current === ctrl) {
        lstAbortRef.current = null;
      }
      if (!ctrl.signal.aborted) {
        setLstLoading(false);
      }
    }
  }, [selectedCity, primaryData?.city_name, primaryData?.lat, primaryData?.lng, hexGeomBase]);

  const hexGeoJson = useMemo(
    () =>
      recolorHexGeoJson(hexGeomBase, colorScaleDomain, activeCoolingOffset, {
        mode: thermalLayerMode === 'lst' && lstDomainInfo ? 'lst' : hexMapMode,
        canopyPct: effCanopyMap,
        albedoPct: effAlbedoMap,
        coolingMaxC: maxCoolingDelta,
        lstCells: thermalLayerMode === 'lst' && lstData?.available ? lstData.cells : null,
        lstDomain: thermalLayerMode === 'lst' && lstDomainInfo ? lstDomainInfo.domain : null,
      }),
    [hexGeomBase, colorScaleDomain, activeCoolingOffset, hexMapMode, thermalLayerMode, lstData, lstDomainInfo, effCanopyMap, effAlbedoMap, maxCoolingDelta],
  );

  // Server-side WeasyPrint A4 City Climate Risk Dossier exporter (Dashboard === Excel === PDF)
  handleDownloadPdfRef.current = async () => {
    if (pdfBusy || !primaryData || !currentProjection) return;
    setPdfBusy(true);
    try {
      const lat = selectedCity?.lat ?? selectedCity?.latitude ?? primaryData.lat;
      const lng = selectedCity?.lng ?? selectedCity?.longitude ?? primaryData.lng;
      const activeProfile = primaryData.urban_profile ?? predictUrbanProfile;
      const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(activeProfile);
      const effCanopy = Math.min(canopy, maxCanopyCap);
      const effAlbedo = Math.min(coolRoof, maxRoofCap);

      const params = new URLSearchParams({
        city: primaryData.city_name,
        lat: lat.toFixed(4),
        lng: lng.toFixed(4),
        year: String(year),
        ssp,
        canopy: String(effCanopy),
        albedo: String(effAlbedo),
      });
      const origin = typeof window !== 'undefined' ? window.location.origin : 'https://openplanetrisk.com';
      const shareUrl = `${origin}/dashboard?${params.toString()}`;

      // Collect active compared peer cities (deduplicated against primary, max 4 peers)
      const normName = (s: string) => s.split(',')[0].trim().toLowerCase();
      const primNorm = normName(primaryData.city_name);
      const rawPeers: Array<{ city: string; lat: number; lng: number }> = [...(comparePeers || [])];
      if (rawPeers.length === 0 && typeof window !== 'undefined') {
        const urlCompare = new URLSearchParams(window.location.search).get('compare')?.trim();
        if (urlCompare) {
          const hit = searchLocalCities(urlCompare, 1)[0];
          if (hit) {
            rawPeers.push({ city: `${hit.name}, ${hit.country}`, lat: hit.latitude, lng: hit.longitude });
          }
        }
      }
      const compareCities = rawPeers
        .filter((p) => {
          if (!p.city || !Number.isFinite(p.lat) || !Number.isFinite(p.lng)) return false;
          if (normName(p.city) === primNorm) return false;
          if (Math.abs(p.lat - lat) < 0.02 && Math.abs(p.lng - lng) < 0.02) return false;
          return true;
        })
        .slice(0, 4);

      const h3Resolution = detectH3Resolution(h3Data);

      // Fire immediately (<50ms) — backend renders OpenTopoMap + 4-stop H3 plates in parallel with compute
      const res = await fetch('/api/export/pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          city: primaryData.city_name,
          lat,
          lng,
          year: Number(year),
          ssp,
          canopy_pct: effCanopy,
          cool_roof_pct: effAlbedo,
          discount_rate: 0,
          share_url: shareUrl,
          h3_resolution: h3Resolution,
          h3_cell_count: h3Data.length,
          ...(compareCities.length > 0 ? { compare_cities: compareCities } : {}),
        }),
      });
      if (!res.ok) {
        throw new Error(`PDF export failed (${res.status})`);
      }

      const blob = await res.blob();
      const cd = res.headers.get('content-disposition') ?? '';
      const fnameMatch = cd.match(/filename="?([^";]+)"?/i);
      const fallbackName = `OpenPlanet_${primaryData.city_name.replace(/[^a-z0-9]+/gi, '_')}_${ssp}_${year}.pdf`;
      const filename = fnameMatch?.[1] || fallbackName;
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(() => URL.revokeObjectURL(objUrl), 1500);
    } finally {
      setPdfBusy(false);
    }
  };

  useEffect(() => {
    if (!onRegisterPdfExporter) return;
    if (isInitialized && primaryData && currentProjection) {
      onRegisterPdfExporter(() => handleDownloadPdfRef.current?.() ?? Promise.resolve());
    } else {
      onRegisterPdfExporter(null);
    }
    return () => {
      onRegisterPdfExporter(null);
    };
  }, [onRegisterPdfExporter, isInitialized, primaryData, currentProjection]);

  useEffect(() => {
    if (!onExportDataReady) return;
    if (!isInitialized || !selectedCity || !currentProjection) {
      onExportDataReady(null);
      return;
    }
    const lat = selectedCity.lat ?? selectedCity.latitude ?? 0;
    const lng = selectedCity.lng ?? selectedCity.longitude ?? 0;
    const activeExportProfile = primaryData?.urban_profile ?? predictUrbanProfile;
    const { maxCanopyCap, maxRoofCap } = resolveCityMitigationCaps(activeExportProfile);
    const imp = computeMitigatedImpacts({
      canopy: Math.min(canopy, maxCanopyCap),
      albedo: Math.min(coolRoof, maxRoofCap),
      canopyMax: biomeCoolingParams.canopyMax,
      albedoMax: biomeCoolingParams.albedoMax,
      lat,
      koppen: biomeCoolingParams.koppen,
      rhP95: primaryData?.era5_humidity_p95,
      baseWbtEff: biomeCoolingParams.wbtEff,
      baseTxx: currentProjection.peak_txx_c ?? currentProjection.peak_tx5d_c,
      baseTx5d: currentProjection.peak_tx5d_c,
      baseTmean: currentProjection.mean_temp_c,
      baseEra5Mean: primaryData?.baseline?.baseline_mean_c ?? undefined,
      baseP95: primaryData?.threshold_c,
      baseHwDays: currentProjection.heatwave_days,
      heatwave_days_exact: currentProjection.heatwave_days_exact,
      baseWbt: currentProjection.wbt_max_c,
      baseDeaths: currentProjection.attributable_deaths,
      baseLossUsd: currentProjection.economic_decay_usd,
      baseUhi: currentProjection.uhi_intensity_c,
      gdpUsd: primaryData?.gdp_usd,
      population: primaryData?.population,
      builtUpPct: activeExportProfile?.built_pct ?? null,
    });
    const baseT = currentProjection.peak_txx_c ?? currentProjection.peak_tx5d_c;
    const baseH = currentProjection.heatwave_days;
    const baseW = currentProjection.wbt_max_c;
    const baseD = currentProjection.attributable_deaths;
    const baseL = currentProjection.economic_decay_usd;

    const effCanopyExport = Math.min(canopy, maxCanopyCap);
    const effAlbedoExport = Math.min(coolRoof, maxRoofCap);
    const dScale = baseD > 0 && isSimulating ? imp.mitDeaths / baseD : 1;
    const lScale = baseL > 0 && isSimulating ? imp.mitLossUsd / baseL : 1;
    const tShift = isSimulating ? imp.mitTxx - baseT : 0;
    onExportDataReady({
      city: selectedCity.locationQuery || selectedCity.name || 'Location',
      iso3: activeExportProfile?.iso3 ?? null,
      ucdb_id: activeExportProfile?.ucdb_id ?? null,
      export_slug: activeExportProfile?.export_slug ?? null,
      cmip6_source: currentProjection.source ?? null,
      ensemble_size: currentProjection.ensemble_size ?? currentProjection.n_models ?? null,
      lat,
      lng,
      year: Number(year),
      ssp,
      adaptation: { canopy_pct: effCanopyExport, cool_roof_pct: effAlbedoExport },
      metrics: {
        peak_txx_c: Number(imp.mitTxx.toFixed(2)),
        heatwave_days: isSimulating ? Math.round(imp.mitHwDays) : baseH,
        wbt_max_c: Number(imp.mitWbt.toFixed(2)),
        attributable_deaths: isSimulating ? imp.mitDeaths : baseD,
        economic_decay_usd: Math.round(isSimulating ? imp.mitLossUsd : baseL),
        deaths_low:
          typeof currentProjection.deaths_low === 'number'
            ? Math.round(currentProjection.deaths_low * dScale)
            : null,
        deaths_high:
          typeof currentProjection.deaths_high === 'number'
            ? Math.round(currentProjection.deaths_high * dScale)
            : null,
        econ_loss_low:
          typeof currentProjection.econ_loss_low === 'number'
            ? Math.round(currentProjection.econ_loss_low * lScale)
            : null,
        econ_loss_high:
          typeof currentProjection.econ_loss_high === 'number'
            ? Math.round(currentProjection.econ_loss_high * lScale)
            : null,
        txx_low:
          typeof currentProjection.txx_low === 'number'
            ? Number((currentProjection.txx_low + tShift).toFixed(2))
            : null,
        txx_high:
          typeof currentProjection.txx_high === 'number'
            ? Number((currentProjection.txx_high + tShift).toFixed(2))
            : null,
        loss_label: primaryData?.display_contract?.economic_scope_short ?? currentProjection.loss_label ?? predictLossMeta?.label ?? null,
        loss_scope: primaryData?.display_contract?.economic_scope_long ?? currentProjection.loss_scope ?? predictLossMeta?.scope ?? null,
        baseline: {
          peak_txx_c: baseT,
          heatwave_days: Math.round(baseH),
          wbt_max_c: baseW,
          attributable_deaths: Math.round(baseD),
          economic_decay_usd: Math.round(baseL),
        },
        mitigated: {
          cooling_c: Number(imp.cooling.toFixed(3)),
          peak_txx_c: Number(imp.mitTxx.toFixed(2)),
          heatwave_days: Math.round(imp.mitHwDays),
          wbt_max_c: Number(imp.mitWbt.toFixed(2)),
          attributable_deaths: imp.mitDeaths,
          saved_deaths: imp.savedDeaths,
          economic_decay_usd: Math.round(imp.mitLossUsd),
          saved_loss_usd: Math.round(imp.savedLossUsd),
        },
      },
      historicalEras,
      climateIntelligence: primaryData?.climateIntelligence ?? predictClimateIntel,
      confidence: predictConfidence,
      auditTrail: (currentProjection.audit_trail ?? auditTrail) as Record<string, unknown> | null,
      hexes: h3Data,
    });
  }, [
    onExportDataReady,
    isInitialized,
    selectedCity,
    currentProjection,
    year,
    ssp,
    canopy,
    coolRoof,
    biomeCoolingParams,
    isSimulating,
    h3Data,
    historicalEras,
    primaryData,
    predictUrbanProfile,
    predictClimateIntel,
    predictConfidence,
    predictLossMeta,
    auditTrail,
  ]);

  const activeUrbanProfile = primaryData?.urban_profile ?? predictUrbanProfile;
  const rawClimateIntel = primaryData?.climateIntelligence ?? predictClimateIntel;
  const scientificNoteClimateIntel = useMemo(() => {
    if (!rawClimateIntel && !activeUrbanProfile?.koppen_code) return null;
    const base = rawClimateIntel ? { ...rawClimateIntel } : {};
    const ucdbCode = activeUrbanProfile?.koppen_code?.trim();
    if (ucdbCode) {
      const prevCode = typeof base.koppen_class === 'string' ? base.koppen_class.trim() : '';
      if (prevCode !== ucdbCode) {
        delete base.biome_adaptation_note;
      }
      base.koppen_class = ucdbCode;
      base.koppen_main_group = ucdbCode[0] || '';
    }
    return base;
  }, [rawClimateIntel, activeUrbanProfile?.koppen_code]);

  const handleInitializeClick = useCallback(() => { handleInitialize(); }, [handleInitialize]);
  const handleQuickSelectCity = useCallback(
    (preset: { name: string; country: string; lat: number; lng: number }) => {
      const label = `${preset.name}, ${preset.country}`;
      const seeded: SelectedCity = {
        locationQuery: label,
        name: preset.name,
        country: preset.country,
        lat: preset.lat,
        lng: preset.lng,
        latitude: preset.lat,
        longitude: preset.lng,
      };
      setCommittedSearchLabel(label);
      setSelectedCity(seeded);
      void handleInitialize(seeded);
    },
    [handleInitialize],
  );

  const handleSelectCityFromPanel = useCallback((city: SelectedCity) => {
    setSelectedCity(city);
    setCommittedSearchLabel(city.locationQuery || city.name || '');
    setApiError(null);
  }, []);

  const handleClearCityFromPanel = useCallback(() => {
    setSelectedCity(null);
    setCommittedSearchLabel('');
  }, []);

  const handleRetryError = useCallback(() => {
    const retryTarget = lastFailedCityRef.current ?? selectedCity;
    if (!retryTarget) return;
    setApiError(null);
    void handleInitialize(retryTarget);
  }, [selectedCity, handleInitialize]);

  const handleDismissError = useCallback(() => {
    setApiError(null);
  }, []);

  return (
    <div className="w-full flex flex-col items-center px-2 sm:px-3 py-2 bg-[var(--canvas)] h-auto gap-2">
      <div className="w-full max-w-[1680px] grid grid-cols-1 lg:grid-cols-[310px_minmax(0,1fr)_320px] items-stretch h-auto min-h-[640px] gap-0 relative z-10 overflow-visible border border-white/[0.08]">
        <LeftPanel
          selectedCity={selectedCity}
          committedSearchLabel={committedSearchLabel}
          onSelectCity={handleSelectCityFromPanel}
          onClearCity={handleClearCityFromPanel}
          koppenFilter={koppenFilter} setKoppenFilter={setKoppenFilter}
          regionFilter={regionFilter} setRegionFilter={setRegionFilter}
          year={year} setYear={setYear} ssp={ssp} setSsp={setSsp}
          handleInitialize={handleInitializeClick} onCancelLoading={handleCancelLoading} isLoading={isLoading} isInitialized={isInitialized}
          canGenerate={canGenerate} canopy={canopy} coolRoof={coolRoof}
          handleMitigationChange={handleMitigationChange}
          isSimulating={isSimulating}
          climateIntelligence={scientificNoteClimateIntel}
          urbanProfile={activeUrbanProfile}
        />
        <div className="order-1 lg:order-2 relative min-w-0 w-full h-[52vh] min-h-[360px] lg:h-auto lg:min-h-[640px] self-stretch">
          <div className="lg:absolute lg:inset-0 flex flex-col w-full h-full min-h-[360px]">
          <MapCanvas
            mapRef={mapRef} legendRef={legendRef} initialViewState={INITIAL_MAP_VIEW_STATE}
            isVisible={isVisible}
            isLoading={isLoading} isInitialized={isInitialized} isMobile={isMobile}
            mapInteractive={mapInteractive} hexGeoJson={hexGeoJson} onHexHover={setHoveredHex} selectedCity={selectedCity}
            year={year} ssp={ssp} apiError={apiError}
            onRetryError={handleRetryError}
            onDismissError={handleDismissError}
            colorScaleDomain={colorScaleDomain}
            hoveredHex={hoveredHex}
            pendingCityName={pendingCityName}
            onCancelLoading={handleCancelLoading}
            onQuickSelectCity={handleQuickSelectCity}
            activeCoolingOffset={activeCoolingOffset}
            maxCoolingDelta={maxCoolingDelta}
            hexMapMode={hexMapMode}
            onHexMapModeChange={setHexMapMode}
            thermalLayerMode={thermalLayerMode}
            onThermalLayerModeChange={handleThermalLayerModeChange}
            lstLoading={lstLoading}
            lstError={lstError}
            lstDomainInfo={lstDomainInfo}
            lstDateLabel={lstDateLabel}
            lstCoveragePct={typeof lstData?.coverage_pct === 'number' ? lstData.coverage_pct : null}
            onZoomIn={handleZoomIn} onZoomOut={handleZoomOut}
            onLockMap={lockMap} handleOverlayTouchStart={handleOverlayTouchStart}
            handleOverlayTouchEnd={handleOverlayTouchEnd}
          />
          </div>
        </div>
        <RightPanel
          isInitialized={isInitialized}
          isLoading={isLoading}
          selectedCity={selectedCity}
          pendingCityName={pendingCityName}
          year={Number(year)}
          isSimulating={isSimulating}
          mitigatedData={mitigatedData}
          openAudit={openAudit}
          lossLabel={predictLossMeta?.label}
          confidence={predictConfidence}
          climateIntelligence={scientificNoteClimateIntel}
        />
      </div>

      {isInitialized && activeUrbanProfile && (
        <div className="w-full max-w-[1680px]">
          <CityUrbanProfile profile={activeUrbanProfile} />
        </div>
      )}

      {isInitialized && (
        <HistoricalErasPanel
          historicalEras={historicalEras ?? {}}
          historicalDataAvailable={predictConfidence?.historical_data_available}
          projectedPeakTemp={currentProjection ? (currentProjection.peak_txx_c ?? currentProjection.peak_tx5d_c) : null}
          projectedTx5d={currentProjection ? (currentProjection.peak_tx5d_c ?? currentProjection.peak_txx_c) : null}
          targetYear={year}
          isSimulating={isSimulating}
        />
      )}

      {isInitialized && (
        <details className="w-full max-w-[1680px] rounded-xl border border-white/[0.08] bg-[#0D1117]">
          <summary className="cursor-pointer select-none px-4 py-3 text-[12px] font-sans font-semibold text-[#F3F6FA] flex items-center justify-between">
            <span>Technical &amp; Methodology (H3 Metadata, Decadal Masking &amp; GHG Scenario Notes)</span>
            <span className="text-[11px] font-normal text-[#9AA5B4]">Expand / Collapse</span>
          </summary>
          <div className="px-4 pb-4 space-y-2 border-t border-white/[0.06] pt-3 text-[11px] font-sans text-[#8B95A5] leading-relaxed">
            <p>
              <strong className="text-[#CBD5E1]">H3 &amp; Coordinate Metadata:</strong> Coordinates {selectedCity?.lat?.toFixed(4) ?? '—'}, {selectedCity?.lng?.toFixed(4) ?? '—'} · Modelled UHI weighted by ESA WorldCover 10 m land cover &amp; DEM elevation (permanent water masked; not direct satellite LST) on dynamic H3 lattice (r7/r8/r9 by city footprint), calibrated to Copernicus ERA5 (0.25°) &amp; {formatEnsembleLabel(primaryData?.projections?.find(p => String(p.year) === String(year)) ?? primaryData?.projections?.[0])}.
            </p>
            <p>
              <strong className="text-[#CBD5E1]">Decadal Masking Note:</strong> 10-year ERA5 daytime maxima can exhibit short-term regional variability (aerosols, irrigation, ENSO/NAO) before forced radiative warming accelerates post-2030.
            </p>
            <p>
              <strong className="text-[#CBD5E1]">GHG Scenario Footnote:</strong> Active forcing at target horizon {year} — {formatEnsembleLabel(primaryData?.projections?.find(p => String(p.year) === String(year)) ?? primaryData?.projections?.[0])} (P50 median, P10–P90 spread) — {ssp === 'SSP5-8.5' ? 'SSP5-8.5 (High Emissions)' : 'SSP2-4.5 (Moderate Emissions)'}.
            </p>
          </div>
        </details>
      )}

      <div className="w-full max-w-[1680px] z-0 mt-3 overflow-hidden rounded-xl" style={{ border: '1px solid var(--hairline)', background: 'var(--panel)' }}>
        <AnalyticsSection
          isLoading={isLoading}
          isInitialized={isInitialized}
          chartData={chartData}
          aiAnalysis={aiAnalysis}
          mitigatedData={mitigatedData}
          projection={currentProjection}
          baseDeathsNum={baseDeathsNum}
          selectedCity={selectedCity}
          canopy={canopy}
          coolRoof={coolRoof}
          ssp={ssp}
          biomeCoolingParams={biomeCoolingParams}
          onOpenDeepDive={onOpenDeepDive}
          briefingMeta={(() => {
            const caps = resolveCityMitigationCaps(activeUrbanProfile);
            return {
              maxCanopyCap: caps.maxCanopyCap,
              maxRoofCap: caps.maxRoofCap,
              baseP95: primaryData?.threshold_c,
              rhP95: primaryData?.era5_humidity_p95,
              gdpUsd: primaryData?.gdp_usd,
              population: primaryData?.population,
              urbanProfile: activeUrbanProfile,
            };
          })()}
        />
      </div>

      {auditOpen && Boolean(currentProjection?.audit_trail?.[auditKey] ?? auditTrail?.[auditKey]) && (
        <DerivationModal
          open={true}
          onClose={() => setAuditOpen(false)}
          kind={auditKey}
          data={(currentProjection?.audit_trail?.[auditKey] ?? auditTrail?.[auditKey] ?? null) as DerivationSectionData | null}
          cityName={selectedCity?.locationQuery || selectedCity?.name}
          year={year}
          ssp={ssp}
          computedValue={
            auditKey === 'mortality'
              ? currentProjection?.attributable_deaths
              : auditKey === 'economics'
              ? currentProjection?.economic_decay_usd
              : currentProjection?.wbt_max_c
          }
          scopeOverride={auditKey === 'economics' ? (currentProjection?.loss_scope ?? predictLossMeta?.scope ?? null) : null}
        />
      )}
    </div>
  );
});

export default MapModule;
