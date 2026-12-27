'use client';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { getResolution } from 'h3-js';
import Map, { type MapRef } from 'react-map-gl/maplibre';
import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { Info } from 'lucide-react';
import { cartoDarkStyle } from '../MapHelpers';
import {
  COOLING_GRADIENT_CSS,
  getCoolingLegendStops,
  getLegendStops,
  getLstLegendStops,
  THERMAL_GRADIENT_CSS,
  type H3Datum,
  type HexGeoJsonCollection,
  type HexMapMode,
  type LstDomainResult,
} from './hexLayer';

type ViewState = { longitude: number; latitude: number; zoom: number; pitch: number; bearing: number };

const HEX_SOURCE_ID = 'openplanet-hex-source';
const HEX_FILL_LAYER_ID = 'openplanet-hex-fill';
const HEX_OUTLINE_LAYER_ID = 'openplanet-hex-outline';
const HEX_HOVER_LAYER_ID = 'openplanet-hex-hover';

const EMPTY_FC: HexGeoJsonCollection = { type: 'FeatureCollection', features: [] };

export interface MapCanvasProps {
  mapRef: React.RefObject<MapRef | null>;
  legendRef?: React.RefObject<HTMLDivElement | null>;
  initialViewState: ViewState;
  isVisible?: boolean;
  isLoading: boolean;
  isInitialized: boolean;
  isMobile: boolean;
  mapInteractive: boolean;
  hexGeoJson: HexGeoJsonCollection;
  onHexHover: (info: { object: H3Datum; x: number; y: number } | null) => void;
  selectedCity: { name?: string; locationQuery?: string; lat?: number; lng?: number } | null;
  year: string;
  ssp: string;
  apiError: string | null;
  onRetryError?: () => void;
  onDismissError?: () => void;
  colorScaleDomain: [number, number];
  hoveredHex: { object: H3Datum; x: number; y: number } | null;
  pendingCityName?: string | null;
  onCancelLoading?: () => void;
  onQuickSelectCity?: (city: { name: string; country: string; lat: number; lng: number }) => void;
  activeCoolingOffset?: number;
  maxCoolingDelta?: number;
  hexMapMode?: HexMapMode;
  onHexMapModeChange?: (mode: HexMapMode) => void;
  thermalLayerMode?: 'air' | 'lst';
  onThermalLayerModeChange?: (mode: 'air' | 'lst') => void;
  lstLoading?: boolean;
  lstError?: string | null;
  lstDomainInfo?: LstDomainResult | null;
  lstDateLabel?: string | null;
  lstCoveragePct?: number | null;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onLockMap: () => void;
  handleOverlayTouchStart: (e: React.TouchEvent) => void;
  handleOverlayTouchEnd: (e: React.TouchEvent) => void;
}

const MapCanvas = React.memo(function MapCanvas({
  mapRef,
  legendRef,
  initialViewState,
  isVisible = true,
  isLoading,
  isInitialized,
  isMobile,
  mapInteractive,
  hexGeoJson,
  onHexHover,
  selectedCity,
  year,
  ssp,
  apiError,
  onRetryError,
  onDismissError,
  colorScaleDomain,
  hoveredHex,
  pendingCityName,
  onCancelLoading,
  onQuickSelectCity,
  activeCoolingOffset = 0,
  maxCoolingDelta = 0,
  hexMapMode = 'txx',
  onHexMapModeChange,
  thermalLayerMode = 'air',
  onThermalLayerModeChange,
  lstLoading = false,
  lstError = null,
  lstDomainInfo = null,
  lstDateLabel = null,
  lstCoveragePct = null,
  onZoomIn,
  onZoomOut,
  onLockMap,
  handleOverlayTouchStart,
  handleOverlayTouchEnd,
}: MapCanvasProps) {
  const [attribOpen, setAttribOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const tooltipRef = useRef<HTMLDivElement | null>(null);
  const hexGeoJsonRef = useRef<HexGeoJsonCollection>(hexGeoJson);
  const onHexHoverRef = useRef(onHexHover);
  const hoveredHexRef = useRef(hoveredHex);
  hoveredHexRef.current = hoveredHex;
  const wasHiddenRef = useRef(!isVisible);
  const lastSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 });
  const boundMapRef = useRef<MapLibreMap | null>(null);

  const positionTooltipEl = useCallback((x: number, y: number, hasLc: boolean) => {
    const el = tooltipRef.current;
    if (!el) return;
    const cw = containerRef.current?.clientWidth ?? 640;
    const ch = containerRef.current?.clientHeight ?? 520;
    const tipW = 248;
    const tipH = hasLc ? 172 : 104;
    const legendH = legendRef?.current?.offsetHeight ?? 68;
    const flipLeft = x + 16 + tipW > cw - 8;
    const left = flipLeft ? Math.max(8, x - tipW - 14) : Math.min(cw - tipW - 8, x + 14);
    const maxTop = Math.max(8, ch - tipH - (left < 280 ? legendH + 20 : 12));
    const top = Math.max(8, Math.min(maxTop, y - tipH / 2));
    el.style.transform = `translate3d(${Math.round(left)}px, ${Math.round(top)}px, 0)`;
  }, [legendRef]);

  hexGeoJsonRef.current = hexGeoJson;
  onHexHoverRef.current = onHexHover;

  const ensureHexLayers = useCallback((mlMap: MapLibreMap) => {
    if (!mlMap) return false;
    let styleLayers: ReturnType<MapLibreMap['getStyle']>['layers'] | undefined;
    try {
      styleLayers = mlMap.getStyle()?.layers;
    } catch {
      return false;
    }
    if (!Array.isArray(styleLayers) || styleLayers.length === 0) return false;

    const firstLabelLayerId = styleLayers.find(
      (layer) =>
        layer.type === 'symbol' ||
        /label|place|road.*label|water.*name|poi/i.test(layer.id),
    )?.id;

    // Sharpen place-label and street-name legibility above translucent H3 glass
    for (const layer of styleLayers) {
      if (layer.type === 'symbol' && layer.layout && 'text-field' in layer.layout) {
        try {
          mlMap.setPaintProperty(layer.id, 'text-halo-color', 'rgba(7, 9, 13, 0.92)');
          mlMap.setPaintProperty(layer.id, 'text-halo-width', 1.6);
        } catch {
          // Ignore unsupported/read-only layers
        }
      }
    }

    try {
      if (!mlMap.getSource(HEX_SOURCE_ID)) {
        mlMap.addSource(HEX_SOURCE_ID, {
          type: 'geojson',
          data: (hexGeoJsonRef.current || EMPTY_FC) as unknown as GeoJSON.FeatureCollection,
        });
      }

      if (!mlMap.getLayer(HEX_FILL_LAYER_ID)) {
        mlMap.addLayer(
          {
            id: HEX_FILL_LAYER_ID,
            type: 'fill',
            source: HEX_SOURCE_ID,
            paint: {
              'fill-color': ['get', 'fillColor'],
              // Top-level zoom interpolate (MapLibre forbids nesting ["zoom"] inside ["case", ...])
              'fill-opacity': [
                'interpolate',
                ['linear'],
                ['zoom'],
                9.5, 0.72,
                11.5, 0.48,
                13.5, 0.26,
                15.0, 0.15,
              ],
            },
          },
          firstLabelLayerId,
        );
      }

      if (!mlMap.getLayer(HEX_OUTLINE_LAYER_ID)) {
        mlMap.addLayer(
          {
            id: HEX_OUTLINE_LAYER_ID,
            type: 'line',
            source: HEX_SOURCE_ID,
            paint: {
              'line-color': ['case', ['boolean', ['get', 'isMasked'], false], 'rgba(148, 163, 184, 0.85)', '#FFFFFF'],
              // Top-level zoom interpolate (MapLibre forbids nesting ["zoom"] inside ["case", ...])
              'line-opacity': [
                'interpolate',
                ['linear'],
                ['zoom'],
                9.5, 0.16,
                11.5, 0.11,
                13.5, 0.06,
                15.0, 0.03,
              ],
              'line-width': ['interpolate', ['linear'], ['zoom'], 8, 0.45, 11, 0.55, 14, 0.65],
            },
          },
          firstLabelLayerId,
        );
      }

      if (!mlMap.getLayer(HEX_HOVER_LAYER_ID)) {
        mlMap.addLayer(
          {
            id: HEX_HOVER_LAYER_ID,
            type: 'line',
            source: HEX_SOURCE_ID,
            filter: ['==', ['get', 'h3'], ''],
            paint: {
              'line-color': 'rgba(248, 250, 252, 0.90)',
              'line-width': 1.8,
            },
          },
          firstLabelLayerId,
        );
      }
    } catch {
      return false;
    }

    return true;
  }, []);

  const syncHexData = useCallback(
    (mlMap: MapLibreMap | undefined) => {
      if (!mlMap) return;
      if (!ensureHexLayers(mlMap)) return;
      const src = mlMap.getSource(HEX_SOURCE_ID) as GeoJSONSource | undefined;
      if (src) {
        src.setData((hexGeoJsonRef.current || EMPTY_FC) as unknown as GeoJSON.FeatureCollection);
        mlMap.triggerRepaint?.();
      }
      if (containerRef.current) {
        const layers = mlMap.getStyle()?.layers ?? [];
        const fillIdx = layers.findIndex((l) => l.id === HEX_FILL_LAYER_ID);
        const symIdx = layers.findIndex((l) => l.type === 'symbol');
        containerRef.current.dataset.hexLayerIndex = String(fillIdx);
        containerRef.current.dataset.firstSymbolIndex = String(symIdx);
      }
    },
    [ensureHexLayers],
  );

  const attachMapListeners = useCallback(
    (mlMap: MapLibreMap) => {
      if (boundMapRef.current !== mlMap) {
        boundMapRef.current = mlMap;

        const onStyleReady = () => syncHexData(mlMap);
        let hoverRaf = 0;
        let pendingHover: { object: H3Datum; x: number; y: number } | null = null;
        let lastHoverHex = '';

        const flushHover = () => {
          hoverRaf = 0;
          onHexHoverRef.current(pendingHover);
        };

        const extractHexDatum = (props: Record<string, unknown>): H3Datum => {
          const toNumOrNull = (v: unknown): number | null => {
            if (v === null || v === undefined || v === '' || v === 'null') return null;
            const n = Number(v);
            return Number.isFinite(n) ? n : null;
          };
          return {
            hex: String(props.h3 ?? ''),
            risk: 0,
            temp_c: Number(props.temp_c ?? 0),
            cooling_delta_c: toNumOrNull(props.cooling_delta_c) ?? 0,
            lst_c: toNumOrNull(props.lst_c),
            lst_anomaly_c: toNumOrNull(props.lst_anomaly_c),
            built_pct: toNumOrNull(props.built_pct),
            tree_pct: toNumOrNull(props.tree_pct),
            veg_pct: toNumOrNull(props.veg_pct),
            bare_pct: toNumOrNull(props.bare_pct),
            water_pct: toNumOrNull(props.water_pct),
            water_edge: props.water_edge === true || props.water_edge === 'true',
            elev_m: toNumOrNull(props.elev_m),
            lc_source: typeof props.lc_source === 'string' && props.lc_source && props.lc_source !== 'null' ? props.lc_source : null,
            local_uhi_delta_c: toNumOrNull(props.local_uhi_delta_c),
          };
        };

        const onMouseMove = (e: MapLayerMouseEvent) => {
          const feat = e.features?.[0];
          if (!feat || !feat.properties) {
            if (lastHoverHex !== '') {
              lastHoverHex = '';
              pendingHover = null;
              if (!hoverRaf) hoverRaf = requestAnimationFrame(flushHover);
            }
            return;
          }
          const datum = extractHexDatum(feat.properties as Record<string, unknown>);
          if (datum.hex !== lastHoverHex) {
            lastHoverHex = datum.hex;
            mlMap.getCanvas().style.cursor = 'pointer';
            try {
              if (mlMap.getLayer(HEX_HOVER_LAYER_ID)) {
                mlMap.setFilter(HEX_HOVER_LAYER_ID, ['==', ['get', 'h3'], datum.hex]);
              }
            } catch {
              // Safe guard during style transitions
            }
            // Only trigger a React state update when the hovered H3 index actually changes
            pendingHover = {
              object: datum,
              x: e.point.x,
              y: e.point.y,
            };
            if (!hoverRaf) hoverRaf = requestAnimationFrame(flushHover);
          } else {
            // Same hexagon: update cursor tooltip position directly via DOM ref (zero React re-renders)
            positionTooltipEl(e.point.x, e.point.y, typeof datum.built_pct === 'number');
          }
        };

        const onHexClick = (e: MapLayerMouseEvent) => {
          const feat = e.features?.[0];
          if (!feat || !feat.properties) {
            onHexHoverRef.current(null);
            return;
          }
          const datum = extractHexDatum(feat.properties as Record<string, unknown>);
          try {
            if (mlMap.getLayer(HEX_HOVER_LAYER_ID)) {
              mlMap.setFilter(HEX_HOVER_LAYER_ID, ['==', ['get', 'h3'], datum.hex]);
            }
          } catch {
            // Safe guard
          }
          onHexHoverRef.current({ object: datum, x: e.point.x, y: e.point.y });
        };

        const onMapClickEmpty = (e: MapLayerMouseEvent) => {
          try {
            const feats = mlMap.queryRenderedFeatures(e.point, { layers: [HEX_FILL_LAYER_ID] });
            if (!feats || feats.length === 0) {
              onHexHoverRef.current(null);
              if (mlMap.getLayer(HEX_HOVER_LAYER_ID)) {
                mlMap.setFilter(HEX_HOVER_LAYER_ID, ['==', ['get', 'h3'], '']);
              }
            }
          } catch {
            // Safe guard
          }
        };

        const onMouseLeave = () => {
          lastHoverHex = '';
          pendingHover = null;
          mlMap.getCanvas().style.cursor = '';
          try {
            if (mlMap.getLayer(HEX_HOVER_LAYER_ID)) {
              mlMap.setFilter(HEX_HOVER_LAYER_ID, ['==', ['get', 'h3'], '']);
            }
          } catch {
            // Safe guard
          }
          if (!hoverRaf) hoverRaf = requestAnimationFrame(flushHover);
        };

        // Only yield scripted animations on wheel; never cancel normal drag gestures
        const onWheelInteract = () => {
          mlMap.stop();
        };

        mlMap.on('load', onStyleReady);
        mlMap.on('style.load', onStyleReady);
        mlMap.on('wheel', onWheelInteract);
        mlMap.on('mousemove', HEX_FILL_LAYER_ID, onMouseMove);
        mlMap.on('click', HEX_FILL_LAYER_ID, onHexClick);
        mlMap.on('click', onMapClickEmpty);
        mlMap.on('mouseleave', HEX_FILL_LAYER_ID, onMouseLeave);
      }
      syncHexData(mlMap);
    },
    [syncHexData, positionTooltipEl],
  );

  // Sync hex GeoJSON source whenever hexes, adaptation sliders, or scenario changes
  useEffect(() => {
    const mlMap = mapRef.current?.getMap?.();
    if (!mlMap) return;
    attachMapListeners(mlMap);
    syncHexData(mlMap);
  }, [mapRef, hexGeoJson, attachMapListeners, syncHexData]);

  // Bulletproof full-bleed Retina resize when returning to Dashboard from other tabs
  const resyncMapSize = useCallback(() => {
    let raf1 = 0;
    let raf2 = 0;
    raf1 = requestAnimationFrame(() => {
      raf2 = requestAnimationFrame(() => {
        const mlMap = mapRef.current?.getMap?.();
        const container = containerRef.current;
        if (!mlMap || !container) return;
        const rect = container.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return;

        mlMap.resize();
        mlMap.triggerRepaint?.();
      });
    });
    return () => {
      cancelAnimationFrame(raf1);
      cancelAnimationFrame(raf2);
    };
  }, [mapRef]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    let rafId = 0;
    let debounceId = 0;
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const w = Math.round(entry.contentRect.width);
      const h = Math.round(entry.contentRect.height);
      const prev = lastSizeRef.current;
      // Only resize when dimensions genuinely changed by >= 4px (prevents heartbeat/reflow loops)
      if (
        w > 0 &&
        h > 0 &&
        (prev.w === 0 || prev.h === 0 || Math.abs(w - prev.w) >= 4 || Math.abs(h - prev.h) >= 4)
      ) {
        lastSizeRef.current = { w, h };
        if (debounceId) window.clearTimeout(debounceId);
        debounceId = window.setTimeout(() => {
          debounceId = 0;
          if (rafId) cancelAnimationFrame(rafId);
          rafId = requestAnimationFrame(() => {
            rafId = 0;
            const mlMap = mapRef.current?.getMap?.();
            if (!mlMap) return;
            const rect = el.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0) return;
            mlMap.resize();
          });
        }, 100);
      }
    });
    ro.observe(el);
    return () => {
      if (debounceId) window.clearTimeout(debounceId);
      if (rafId) cancelAnimationFrame(rafId);
      ro.disconnect();
    };
  }, [mapRef]);

  useEffect(() => {
    if (!isVisible) {
      wasHiddenRef.current = true;
      return;
    }
    if (wasHiddenRef.current) {
      wasHiddenRef.current = false;
      return resyncMapSize();
    }
  }, [isVisible, resyncMapSize]);

  return (
    <div
      ref={containerRef}
      draggable={false}
      onDragStart={(e) => e.preventDefault()}
      onPointerDown={() => {
        window.getSelection()?.removeAllRanges();
        const mlMap = mapRef.current?.getMap?.();
        if (mlMap && typeof mlMap.isEasing === 'function' && mlMap.isEasing()) {
          mlMap.stop();
        }
      }}
      className="map-canvas-container overflow-hidden relative flex-1 w-full h-full min-h-[340px] select-none"
      style={{
        background: '#0E141D',
        border: '1px solid var(--hairline)',
        touchAction: 'none',
        WebkitUserDrag: 'none',
      } as React.CSSProperties}
    >
      {/* Loading / idle placeholder with 1-click flagship city pills */}
      {!isInitialized && !isLoading && (
        <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 px-4 text-center pointer-events-none">
          <div className="space-y-1">
            <p className="font-sans text-sm font-medium text-slate-200">
              Search a location to generate the risk exposure grid
            </p>
            <p className="font-sans tabular-nums text-[12px] text-[#8b95a5]">
              H3 hexagonal grid · 7-model CMIP6 ensemble · ERA5 baseline
            </p>
          </div>
          {onQuickSelectCity && (
            <div className="pointer-events-auto flex flex-wrap items-center justify-center gap-1.5 max-w-md">
              {[
                { name: 'Mumbai', country: 'India', lat: 19.076, lng: 72.8777 },
                { name: 'Ahmedabad', country: 'India', lat: 23.0225, lng: 72.5714 },
                { name: 'London', country: 'United Kingdom', lat: 51.5074, lng: -0.1278 },
                { name: 'Cairo', country: 'Egypt', lat: 30.0444, lng: 31.2357 },
                { name: 'Tokyo', country: 'Japan', lat: 35.6762, lng: 139.6503 },
                { name: 'New York', country: 'United States', lat: 40.7128, lng: -74.006 },
              ].map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  onClick={() => onQuickSelectCity(preset)}
                  className="px-2.5 py-1 rounded-full text-[11.5px] font-sans font-medium text-slate-200 bg-[#0D1117]/90 hover:bg-[#19212D] border border-white/[0.12] hover:border-white/[0.24] transition-colors cursor-pointer"
                >
                  {preset.name}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Single unified floating progress card */}
      {isLoading && (
        <div className="absolute inset-0 z-[50] flex items-center justify-center bg-[#090b0f]/55 backdrop-blur-[1px] px-4">
          <div
            role="status"
            aria-live="polite"
            className="flex flex-col items-center gap-2.5 px-5 py-4 rounded-lg bg-[#0D1117]/95 border border-white/[0.14] shadow-2xl max-w-xs w-full text-center"
          >
            <div className="w-6 h-6 border-2 border-white/20 border-t-[#5EEAD4] rounded-full animate-spin" />
            <div className="space-y-0.5">
              <p className="font-sans text-[13px] font-semibold text-[#F3F6FA]">
                Computing {pendingCityName || selectedCity?.name || 'city'}…
              </p>
              <p className="font-sans text-[11px] text-[#8b95a5]">
                Fetching ERA5 + 7-model CMIP6 &amp; WorldCover grid
              </p>
            </div>
            {onCancelLoading && (
              <button
                type="button"
                onClick={onCancelLoading}
                className="mt-1 px-3 py-1 rounded-[4px] border border-white/[0.14] bg-white/[0.04] hover:bg-white/[0.09] text-[11px] font-sans font-medium text-slate-200 hover:text-white transition-colors cursor-pointer"
              >
                Cancel
              </button>
            )}
          </div>
        </div>
      )}

      <Map
        ref={mapRef}
        mapStyle={cartoDarkStyle}
        attributionControl={false}
        canvasContextAttributes={{ preserveDrawingBuffer: true }}
        reuseMaps
        initialViewState={initialViewState}
        onLoad={(evt) => {
          attachMapListeners(evt.target as unknown as MapLibreMap);
        }}
        onClick={() => {
          if (attribOpen) setAttribOpen(false);
        }}
        scrollZoom={true}
        cooperativeGestures={true}
        doubleClickZoom={true}
        dragRotate={false}
        dragPan={!isMobile || mapInteractive}
        style={{ position: 'absolute', top: '0', left: '0', width: '100%', height: '100%' }}
      />

      {/* Mobile map interaction lock overlay */}
      {isMobile && !mapInteractive && !isLoading && (
        <div
          className="absolute inset-0 z-[25] flex items-center justify-center"
          style={{ touchAction: 'pan-y' }}
          onTouchStart={handleOverlayTouchStart}
          onTouchEnd={handleOverlayTouchEnd}
        >
          <div
            className="flex items-center gap-2 px-3 py-2 rounded"
            style={{ background: 'rgba(5,6,8,0.82)', border: '1px solid var(--hairline)' }}
          >
            <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" style={{ color: 'var(--muted)' }}>
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
            <span className="font-sans text-[11px] font-medium" style={{ color: 'var(--muted)' }}>
              Double-tap to interact
            </span>
          </div>
        </div>
      )}
      {isMobile && mapInteractive && (
        <button
          className="absolute bottom-4 left-1/2 -translate-x-1/2 z-[60] flex items-center gap-1.5 px-3 py-1.5 rounded"
          style={{ background: 'rgba(5,6,8,0.85)', border: '1px solid var(--hairline)', touchAction: 'manipulation' }}
          onClick={onLockMap}
          aria-label="Lock map interaction"
        >
          <svg width="9" height="9" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" style={{ color: 'var(--positive)' }}>
            <path d="M7 11V7a5 5 0 0 1 10 0v4" /><rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
          </svg>
          <span className="font-sans text-[11px] font-medium" style={{ color: 'var(--positive)' }}>
            Map active · tap to lock
          </span>
        </button>
      )}

      {/* Top-Left Editorial Thermal Layer Switcher (Bloomberg/Mapbox restraint) */}
      {isInitialized && onThermalLayerModeChange && (
        <div
          role="group"
          aria-label="Thermal data layer"
          draggable={false}
          onDragStart={(e) => e.preventDefault()}
          className="absolute top-3 left-3 z-[45] inline-flex items-center gap-0.5 bg-slate-950/85 backdrop-blur-sm border border-slate-700/70 rounded-md p-0.5 shadow-lg select-none"
        >
          <button
            type="button"
            onClick={() => onThermalLayerModeChange('air')}
            className={`px-2.5 py-1 rounded-[4px] font-sans text-[11px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
              thermalLayerMode === 'air'
                ? 'bg-slate-800 text-slate-100 border border-slate-600/80'
                : 'text-slate-400 hover:text-slate-200 border border-transparent'
            }`}
          >
            Projected Heat
          </button>
          <button
            type="button"
            onClick={() => onThermalLayerModeChange('lst')}
            disabled={lstLoading}
            title="Optional: NASA/USGS Landsat 8 & 9 observed surface temperature (100 m, cloud & water masked)"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[4px] font-sans text-[11px] font-medium whitespace-nowrap transition-colors cursor-pointer disabled:cursor-wait ${
              thermalLayerMode === 'lst'
                ? 'bg-slate-800 text-slate-100 border border-slate-600/80'
                : 'text-slate-400 hover:text-slate-200 border border-transparent'
            }`}
          >
            {lstLoading && (
              <span
                className="inline-block w-2.5 h-2.5 border border-slate-400/40 border-t-slate-200 rounded-full animate-spin"
                aria-hidden="true"
              />
            )}
            <span>Satellite Thermal</span>
          </button>
        </div>
      )}

      {/* Zoom controls */}
      <div
        draggable={false}
        onDragStart={(e) => e.preventDefault()}
        className="absolute top-6 right-3 z-[45] flex flex-col bg-[#0B0F17]/95 border border-white/[0.14] rounded-[4px] overflow-hidden shadow-lg select-none"
      >
        <button
          onClick={onZoomIn}
          className="w-9 h-9 flex items-center justify-center text-base font-sans tabular-nums text-slate-200 hover:text-white hover:bg-[#1a212c] transition-colors duration-150 border-b border-[#1f2630]"
          style={{ touchAction: 'manipulation' }}
          aria-label="Zoom in"
        >+</button>
        <button
          onClick={onZoomOut}
          className="w-9 h-9 flex items-center justify-center text-base font-sans tabular-nums text-slate-200 hover:text-white hover:bg-[#1a212c] transition-colors duration-150"
          style={{ touchAction: 'manipulation' }}
          aria-label="Zoom out"
        >−</button>
      </div>

      {/* Slim bottom-left Risk Legend (measured via legendRef for collision-safe fitBounds) */}
      {(isInitialized || (hexGeoJson?.features?.length ?? 0) > 0) && (
        <div
          ref={legendRef}
          draggable={false}
          onDragStart={(e) => e.preventDefault()}
          className="absolute bottom-3 left-3 z-[45] max-w-[312px] bg-[#0B1018]/90 backdrop-blur-sm px-2.5 py-1.5 rounded-[4px] origin-bottom-left border border-white/[0.12] shadow-lg select-none"
        >
          <div className="flex items-center justify-between gap-2 mb-1">
            <p className="font-sans font-medium tabular-nums text-[10.5px] text-slate-200 whitespace-nowrap truncate">
              {thermalLayerMode === 'lst' && lstDomainInfo
                ? `Observed LST (°C) · Landsat 8/9${lstDateLabel ? ` · ${lstDateLabel}` : ''}`
                : hexMapMode === 'cooling' && activeCoolingOffset > 0
                  ? 'Cooling ΔT (°C)'
                  : `Peak TXx (°C) · ${year} · ${ssp}`}
            </p>
            <div className="flex items-center gap-1.5 shrink-0">
              {thermalLayerMode === 'air' && activeCoolingOffset > 0 && onHexMapModeChange && (
                <div
                  role="group"
                  aria-label="Map layer mode"
                  className="inline-flex items-center rounded-[3px] border border-white/[0.12] bg-[#07090D] p-[1px]"
                >
                  <button
                    type="button"
                    onClick={() => onHexMapModeChange('txx')}
                    className={`px-1.5 py-[1px] text-[9.5px] font-sans font-medium rounded-[2px] transition-colors cursor-pointer ${
                      hexMapMode === 'txx' ? 'bg-white/[0.14] text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Peak TXx
                  </button>
                  <button
                    type="button"
                    onClick={() => onHexMapModeChange('cooling')}
                    className={`px-1.5 py-[1px] text-[9.5px] font-sans font-medium rounded-[2px] transition-colors cursor-pointer ${
                      hexMapMode === 'cooling' ? 'bg-emerald-500/25 text-emerald-300' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Cooling ΔT
                  </button>
                </div>
              )}
              {selectedCity && (thermalLayerMode === 'lst' || activeCoolingOffset <= 0) && (
                <span className="font-sans tabular-nums text-[10px] text-[#8b95a5] shrink-0">
                  H3 r{(() => {
                    const id = hexGeoJson?.features?.[0]?.properties?.h3;
                    if (typeof id !== 'string') return 9;
                    try {
                      return getResolution(id);
                    } catch {
                      return id.length === 15 ? parseInt(id[1], 16) || 9 : 9;
                    }
                  })()}
                </span>
              )}
            </div>
          </div>
          <div className="w-full min-w-[260px]">
            <div className="flex items-center justify-between mb-0.5 text-[9px] font-sans text-slate-400">
              <span>Cooler</span>
              <span>Hotter (within city)</span>
            </div>
            <div
              className="w-full h-2 rounded-full"
              style={{
                background:
                  thermalLayerMode === 'air' && hexMapMode === 'cooling' && activeCoolingOffset > 0
                    ? COOLING_GRADIENT_CSS
                    : THERMAL_GRADIENT_CSS,
              }}
              aria-hidden="true"
            />
            <div className="flex items-center justify-between mt-0.5">
              {(thermalLayerMode === 'lst' && lstDomainInfo
                ? getLstLegendStops(lstDomainInfo.domain, {
                    hasLowOutliers: lstDomainInfo.hasLowOutliers,
                    hasHighOutliers: lstDomainInfo.hasHighOutliers,
                  })
                : hexMapMode === 'cooling' && activeCoolingOffset > 0
                  ? getCoolingLegendStops(maxCoolingDelta || activeCoolingOffset)
                  : getLegendStops(colorScaleDomain)
              ).map(({ label }, idx) => (
                <span key={`${idx}-${label}`} className="font-sans tabular-nums text-[9.5px] text-slate-300">
                  {label}
                </span>
              ))}
            </div>
          </div>
          {thermalLayerMode === 'lst' && lstError ? (
            <p className="font-sans mt-1 text-[10px] text-slate-400 leading-snug">
              {lstError}
            </p>
          ) : (
            <p className="font-sans mt-1 text-[10px] text-slate-400 leading-snug">
              {thermalLayerMode === 'lst' && lstDomainInfo
                ? 'Observed ground & roof heat (100 m LST). Ranks relative hotspots on capture date—roofs/asphalt spike hotter than 2m air; diagnostic only.'
                : 'Relative 2050 2m air-heat intensity (ERA5 + CMIP6). Ranks cooler → hotter zones within this city; drives KPIs & sliders.'}
            </p>
          )}
          {thermalLayerMode === 'lst' && lstDomainInfo && typeof lstCoveragePct === 'number' && lstCoveragePct < 99 && (
            <div className="mt-1 flex items-center gap-1.5 text-[10px] font-sans text-slate-400">
              <span
                className="inline-block w-2.5 h-2.5 rounded-[2px] bg-slate-600/40 border border-slate-400/50 shrink-0"
                aria-hidden="true"
              />
              <span>Masked (cloud/swath) · {Math.round(lstCoveragePct)}% covered</span>
            </div>
          )}
        </div>
      )}

      {/* Clean Collapsed (i) Map Attribution Toggle — bottom-right */}
      <div className="absolute bottom-3 right-3 z-40 flex items-center gap-2">
        {attribOpen && (
          <div
            role="region"
            aria-label="Map attribution"
            className="bg-[#0B0F17]/95 border border-white/15 px-3 py-1.5 rounded-full whitespace-nowrap flex items-center gap-2 text-[11px] font-sans text-slate-300 shadow-lg select-none"
          >
            <a
              href="https://www.openstreetmap.org/copyright"
              target="_blank"
              rel="noopener noreferrer"
              className="hover:text-white underline-offset-2 hover:underline"
            >
              © OpenStreetMap contributors
            </a>
            <span className="text-slate-400" aria-hidden="true">·</span>
            <a
              href="https://carto.com/attributions"
              target="_blank"
              rel="noopener noreferrer"
              className="hover:text-white underline-offset-2 hover:underline"
            >
              © CARTO
            </a>
          </div>
        )}
        <button
          type="button"
          onClick={() => setAttribOpen((o) => !o)}
          aria-expanded={attribOpen}
          aria-label="Toggle map attribution"
          className="w-7 h-7 rounded-full bg-[#0B0F17]/90 border border-white/15 text-slate-300 hover:text-white flex items-center justify-center transition-colors shadow-md cursor-pointer"
        >
          <Info size={13} />
        </button>
      </div>

      {/* Scientifically Honest Per-Hex Local Cell Inspector */}
      {hoveredHex?.object && (() => {
        const d = hoveredHex.object;
        const cw = containerRef.current?.clientWidth ?? 640;
        const ch = containerRef.current?.clientHeight ?? 520;
        const tipW = 248;
        const tipH = d.built_pct != null ? 172 : 104;
        const legendH = legendRef?.current?.offsetHeight ?? 68;
        const flipLeft = hoveredHex.x + 16 + tipW > cw - 8;
        const left = flipLeft ? Math.max(8, hoveredHex.x - tipW - 14) : Math.min(cw - tipW - 8, hoveredHex.x + 14);
        const maxTop = Math.max(8, ch - tipH - (left < 280 ? legendH + 20 : 12));
        const top = Math.max(8, Math.min(maxTop, hoveredHex.y - tipH / 2));

        let res = 8;
        try {
          res = getResolution(d.hex);
        } catch {
          res = 8;
        }
        const areaKm2 = res === 7 ? '~5.16 km²' : res === 8 ? '~0.74 km²' : res === 9 ? '~0.11 km²' : '';
        const hasLc = typeof d.built_pct === 'number' && typeof d.tree_pct === 'number';
        const builtP = d.built_pct ?? 0;
        const treeP = d.tree_pct ?? 0;
        const vegP = d.veg_pct ?? 0;
        const bareP = d.bare_pct ?? 0;
        const waterP = d.water_pct ?? 0;

        return (
          <div
            ref={tooltipRef}
            className={`absolute top-0 left-0 z-[60] ${isMobile ? 'pointer-events-auto' : 'pointer-events-none'} select-none w-[248px] px-3 py-2.5 bg-[#0B1018]/95 backdrop-blur-sm rounded-[6px] font-sans shadow-2xl will-change-transform`}
            style={{
              transform: `translate3d(${Math.round(left)}px, ${Math.round(top)}px, 0)`,
              border: '1px solid var(--hairline-strong)',
            }}
          >
            {/* 1. Modelled Heat or Observed Landsat LST */}
            <div className="flex items-start justify-between gap-2 pb-1.5 border-b border-white/[0.08]">
              <div>
                <p className="text-[9.5px] uppercase tracking-wider text-[#8b95a5]">
                  {thermalLayerMode === 'lst' && lstDomainInfo
                    ? 'Observed · Landsat 8/9 LST'
                    : 'Modelled · Not Station Reading'}
                </p>
                {thermalLayerMode === 'lst' && lstDomainInfo ? (
                  typeof d.lst_c === 'number' ? (
                    <div className="flex items-baseline gap-2 mt-0.5">
                      <span className="text-[16px] font-semibold tabular-nums text-[#F3F6FA]">
                        {d.lst_c.toFixed(1)} °C
                      </span>
                      {typeof d.lst_anomaly_c === 'number' && (
                        <span
                          className={`text-[10.5px] font-medium tabular-nums ${
                            d.lst_anomaly_c >= 0 ? 'text-rose-300' : 'text-teal-300'
                          }`}
                        >
                          {d.lst_anomaly_c >= 0 ? '+' : '−'}
                          {Math.abs(d.lst_anomaly_c).toFixed(1)} °C ΔLST
                        </span>
                      )}
                    </div>
                  ) : (
                    <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                      Cloud/water masked in Landsat scene
                    </p>
                  )
                ) : (
                  <div className="flex items-baseline gap-2 mt-0.5">
                    <span className="text-[16px] font-semibold tabular-nums text-[#F3F6FA]">
                      {d.temp_c.toFixed(1)} °C
                    </span>
                    {typeof d.local_uhi_delta_c === 'number' && (
                      <span className="text-[11px] font-medium tabular-nums text-amber-300">
                        +{d.local_uhi_delta_c.toFixed(1)} °C UHI
                      </span>
                    )}
                    {typeof d.cooling_delta_c === 'number' && d.cooling_delta_c >= 0.05 && (
                      <span className="text-[10.5px] font-medium tabular-nums text-emerald-300">
                        −{d.cooling_delta_c.toFixed(2)} °C
                      </span>
                    )}
                  </div>
                )}
              </div>
              {isMobile && (
                <button
                  type="button"
                  onClick={() => onHexHover(null)}
                  aria-label="Close cell inspector"
                  className="text-slate-400 hover:text-white text-xs px-1 leading-none cursor-pointer"
                >
                  ×
                </button>
              )}
            </div>

            {/* 2. Observed Land Cover (ESA WorldCover 2021) — ONLY when real data exists */}
            {hasLc && (
              <div className="py-2 border-b border-white/[0.08] space-y-1.5">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[9.5px] uppercase tracking-wider text-[#9AA5B4]">
                    Observed · WorldCover 2021
                  </span>
                  {d.water_edge && (
                    <span className="text-[9px] font-medium px-1.5 py-0.5 rounded bg-teal-500/15 text-teal-300 border border-teal-400/25">
                      Waterfront cooling
                    </span>
                  )}
                </div>
                <div className="flex w-full h-2 rounded-full overflow-hidden bg-white/[0.06]" aria-hidden="true">
                  {builtP > 0 && <div style={{ width: `${builtP}%`, background: '#E11D48' }} />}
                  {treeP > 0 && <div style={{ width: `${treeP}%`, background: '#16A34A' }} />}
                  {vegP > 0 && <div style={{ width: `${vegP}%`, background: '#84CC16' }} />}
                  {bareP > 0 && <div style={{ width: `${bareP}%`, background: '#D4A373' }} />}
                  {waterP > 0 && <div style={{ width: `${waterP}%`, background: '#38BDF8' }} />}
                </div>
                <p className="text-[10px] tabular-nums text-slate-300 leading-snug">
                  Built {builtP}% · Tree {treeP}% · Veg {vegP}% · Bare {bareP}%{waterP > 0 ? ` · Water ${waterP}%` : ''}
                </p>
              </div>
            )}

            {/* 3. Elevation (Open-Meteo DEM) — ONLY when real DEM exists */}
            {typeof d.elev_m === 'number' && (
              <div className="flex items-center justify-between py-1.5 border-b border-white/[0.08] text-[10.5px]">
                <span className="text-[#9AA5B4]">Ground Elevation (DEM)</span>
                <span className="font-medium tabular-nums text-[#F3F6FA]">{Math.round(d.elev_m)} m</span>
              </div>
            )}

            {/* 4. Cell Metadata */}
            <div className="pt-1.5 flex items-center justify-between text-[9.5px] tabular-nums text-[#8b95a5]">
              <span>H3 {d.hex.slice(0, 10)}</span>
              <span>r{res}{areaKm2 ? ` · ${areaKm2}` : ''}</span>
            </div>
          </div>
        );
      })()}

      {/* Error Banner — floating overlay (zero layout shift, clean human-readable copy) */}
      {apiError && (
        <div
          role="alert"
          aria-live="assertive"
          className="absolute top-4 left-1/2 -translate-x-1/2 z-[55] w-[calc(100%-24px)] max-w-md px-3.5 py-2.5 flex items-start gap-2.5 rounded-md shadow-2xl select-none"
          style={{
            background: 'rgba(13,17,23,0.96)',
            border: '1px solid rgba(232,155,60,0.45)',
          }}
        >
          <span className="mt-0.5 w-2 h-2 rounded-full bg-[#E89B3C] shrink-0" aria-hidden="true" />
          <div className="flex-1 min-w-0 space-y-1.5">
            <p className="font-sans text-[12px] leading-snug text-[#F3F6FA]">
              {apiError}
            </p>
            {onRetryError && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onRetryError}
                  className="px-2.5 py-1 rounded-[4px] text-[11px] font-sans font-semibold bg-[#E89B3C]/15 hover:bg-[#E89B3C]/25 border border-[#E89B3C]/45 text-[#F6C47B] transition-colors cursor-pointer"
                >
                  Retry
                </button>
              </div>
            )}
          </div>
          {onDismissError && (
            <button
              type="button"
              onClick={onDismissError}
              aria-label="Dismiss error"
              className="text-slate-400 hover:text-white text-sm leading-none px-1 py-0.5 transition-colors cursor-pointer shrink-0"
            >
              ×
            </button>
          )}
        </div>
      )}
    </div>
  );
});

export default MapCanvas;
