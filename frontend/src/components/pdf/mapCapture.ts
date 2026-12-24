/**
 * components/pdf/mapCapture.ts — Dual light-mode cartographic capture for the
 * JMLR / UNEP academic PDF monograph.
 *
 * Key reliability fixes:
 * - Mounts the temporary MapLibre container INSIDE the viewport behind the UI
 *   (`top: 0; left: 0; opacity: 0.01; z-index: -9999`) so browsers never skip WebGL.
 * - Uses fast, 100% CORS-safe CARTO Positron @2x raster tiles inside a minimal
 *   MapLibre style JSON (zero vector-glyph/sprite failures, loads in <1s).
 * - From ONE loaded map instance, captures TWO distinct plates:
 *     1. `coverMapDataUrl`: clean light-mode study-area map WITHOUT hexes
 *        (thin charcoal boundary + subtle 6% fill + clear crimson centroid marker).
 *     2. `h3MapDataUrl`: identical framing WITH fixed global 5-tier ColorBrewer
 *        YlOrRd H3 hexagons (`fill-opacity: 0.78`, `0.3px` white cell borders).
 */

import { cellToBoundary, cellsToMultiPolygon, getResolution } from 'h3-js';
import type { H3Datum } from '@/components/map/hexLayer';

export function tempToGlobalYlOrRd(tempC: number): string {
  if (!Number.isFinite(tempC) || tempC < 28.0) return '#FEF0D9';
  if (tempC < 32.0) return '#FDCC8A';
  if (tempC < 36.0) return '#FC8D59';
  if (tempC < 40.0) return '#E34A33';
  return '#B30000';
}

export type MapBounds = [[number, number], [number, number]];

export function computeHexBounds(positions: ReadonlyArray<[number, number]>): MapBounds | null {
  let minLng = Infinity;
  let maxLng = -Infinity;
  let minLat = Infinity;
  let maxLat = -Infinity;
  for (const [lng, lat] of positions) {
    if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
    if (lng < minLng) minLng = lng;
    if (lng > maxLng) maxLng = lng;
    if (lat < minLat) minLat = lat;
    if (lat > maxLat) maxLat = lat;
  }
  if (!Number.isFinite(minLng) || !Number.isFinite(minLat)) return null;
  return [
    [minLng, minLat],
    [maxLng, maxLat],
  ];
}

export function detectH3Resolution(hexes: ReadonlyArray<H3Datum>): number | null {
  const sample = hexes[0]?.hex;
  if (!sample) return null;
  try {
    return getResolution(sample);
  } catch {
    return sample.length === 15 ? parseInt(sample[1], 16) : null;
  }
}

export interface DualPdfMaps {
  coverMapDataUrl: string | null;
  h3MapDataUrl: string | null;
}

const RASTER_LIGHT_STYLE: import('maplibre-gl').StyleSpecification = {
  version: 8,
  sources: {
    'carto-light': {
      type: 'raster',
      tiles: [
        'https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png',
        'https://b.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png',
        'https://c.basemaps.cartocdn.com/light_all/{z}/{x}/{y}@2x.png',
      ],
      tileSize: 256,
    },
  },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#F8F9FA' } },
    { id: 'carto-light-layer', type: 'raster', source: 'carto-light' },
  ],
};

function buildGeoJson(hexes: ReadonlyArray<H3Datum>) {
  const hexFeatures: Array<{
    type: 'Feature';
    properties: { fillColor: string; temp_c: number };
    geometry: { type: 'Polygon'; coordinates: [Array<[number, number]>] };
  }> = [];
  const allPts: Array<[number, number]> = [];
  const hexIds: string[] = [];

  for (const d of hexes) {
    if (!d.hex) continue;
    try {
      const boundary = cellToBoundary(d.hex, true) as Array<[number, number]>;
      if (!boundary || boundary.length < 3) continue;
      for (const pt of boundary) allPts.push(pt);
      const first = boundary[0];
      const last = boundary[boundary.length - 1];
      const ring = first[0] === last[0] && first[1] === last[1] ? boundary : [...boundary, first];
      hexIds.push(d.hex);
      hexFeatures.push({
        type: 'Feature',
        properties: { fillColor: tempToGlobalYlOrRd(d.temp_c), temp_c: d.temp_c },
        geometry: { type: 'Polygon', coordinates: [ring] },
      });
    } catch {
      // skip invalid cell
    }
  }

  let multiCoords: number[][][][] = [];
  if (hexIds.length > 0) {
    try {
      multiCoords = cellsToMultiPolygon(hexIds, true) as number[][][][];
    } catch {
      multiCoords = [];
    }
  }

  return {
    hexFeatures,
    bounds: computeHexBounds(allPts),
    boundaryFeatures: multiCoords.length
      ? [{ type: 'Feature' as const, properties: {}, geometry: { type: 'MultiPolygon' as const, coordinates: multiCoords } }]
      : [],
  };
}

function waitFrames(count = 2): Promise<void> {
  return new Promise((resolve) => {
    let left = count;
    const step = () => {
      if (--left <= 0) resolve();
      else requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}

function grabPng(map: import('maplibre-gl').Map): string | null {
  try {
    const url = map.getCanvas()?.toDataURL('image/png') ?? null;
    return url && url.length > 5000 ? url : null;
  } catch {
    return null;
  }
}

export async function captureDualLightModePdfMaps(
  hexes: ReadonlyArray<H3Datum>,
  centroid: { lat: number; lng: number },
  timeoutMs = 9000,
): Promise<DualPdfMaps> {
  if (typeof document === 'undefined') return { coverMapDataUrl: null, h3MapDataUrl: null };
  const { hexFeatures, bounds, boundaryFeatures } = buildGeoJson(hexes);

  const maplibregl = (await import('maplibre-gl')).default;

  // Mount INSIDE the viewport behind UI so Chromium/Safari never skip WebGL frames
  const container = document.createElement('div');
  container.style.position = 'fixed';
  container.style.top = '0';
  container.style.left = '0';
  container.style.width = '1200px';
  container.style.height = '750px';
  container.style.opacity = '0.01';
  container.style.pointerEvents = 'none';
  container.style.zIndex = '-9999';
  document.body.appendChild(container);

  let map: import('maplibre-gl').Map | undefined;
  const cleanup = () => {
    try {
      map?.remove();
    } catch {
      // ignore teardown errors
    }
    try {
      container.remove();
    } catch {
      // ignore
    }
  };

  return new Promise<DualPdfMaps>((resolve) => {
    let settled = false;
    const finish = (res: DualPdfMaps) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      cleanup();
      resolve(res);
    };
    const timer = window.setTimeout(() => finish({ coverMapDataUrl: null, h3MapDataUrl: null }), timeoutMs);

    try {
      map = new maplibregl.Map({
        container,
        style: RASTER_LIGHT_STYLE,
        interactive: false,
        attributionControl: false,
        pixelRatio: 2,
        fadeDuration: 0,
        canvasContextAttributes: { preserveDrawingBuffer: true },
        center: [centroid.lng, centroid.lat],
        zoom: 10.5,
      });
    } catch {
      finish({ coverMapDataUrl: null, h3MapDataUrl: null });
      return;
    }

    map.once('load', () => {
      if (!map || settled) return;
      try {
        // H3 layer (initially hidden for Cover plate!)
        if (hexFeatures.length > 0) {
          map.addSource('pdf-h3', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: hexFeatures },
          });
          map.addLayer({
            id: 'pdf-h3-fill',
            type: 'fill',
            source: 'pdf-h3',
            layout: { visibility: 'none' },
            paint: { 'fill-color': ['get', 'fillColor'], 'fill-opacity': 0.78 },
          });
          map.addLayer({
            id: 'pdf-h3-border',
            type: 'line',
            source: 'pdf-h3',
            layout: { visibility: 'none' },
            paint: { 'line-color': '#FFFFFF', 'line-width': 0.35, 'line-opacity': 0.9 },
          });
        }

        // Crisp charcoal boundary outline + subtle 6% neutral fill (for Cover)
        if (boundaryFeatures.length > 0) {
          map.addSource('pdf-boundary', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: boundaryFeatures },
          });
          map.addLayer({
            id: 'pdf-boundary-fill',
            type: 'fill',
            source: 'pdf-boundary',
            paint: { 'fill-color': '#1F2937', 'fill-opacity': 0.06 },
          });
          map.addLayer({
            id: 'pdf-boundary-line',
            type: 'line',
            source: 'pdf-boundary',
            paint: { 'line-color': '#1F2937', 'line-width': 1.8, 'line-opacity': 0.95 },
          });
        }

        // City centroid marker pin/ring (visible on Cover only)
        map.addSource('pdf-centroid', {
          type: 'geojson',
          data: {
            type: 'FeatureCollection',
            features: [{ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [centroid.lng, centroid.lat] } }],
          },
        });
        map.addLayer({
          id: 'pdf-centroid-halo',
          type: 'circle',
          source: 'pdf-centroid',
          paint: { 'circle-radius': 10, 'circle-color': '#B91C1C', 'circle-opacity': 0.18, 'circle-stroke-width': 1.2, 'circle-stroke-color': '#B91C1C' },
        });
        map.addLayer({
          id: 'pdf-centroid-dot',
          type: 'circle',
          source: 'pdf-centroid',
          paint: { 'circle-radius': 4, 'circle-color': '#B91C1C', 'circle-stroke-width': 1.5, 'circle-stroke-color': '#FFFFFF' },
        });

        if (bounds) {
          map.fitBounds(bounds, { padding: 40, maxZoom: 12.6, duration: 0, animate: false });
        }

        map.once('idle', async () => {
          if (!map || settled) return;
          map.triggerRepaint();
          await waitFrames(3);
          const coverMapDataUrl = grabPng(map);

          let h3MapDataUrl: string | null = null;
          if (hexFeatures.length > 0) {
            try {
              map.setLayoutProperty('pdf-h3-fill', 'visibility', 'visible');
              map.setLayoutProperty('pdf-h3-border', 'visibility', 'visible');
              if (map.getLayer('pdf-boundary-fill')) map.setLayoutProperty('pdf-boundary-fill', 'visibility', 'none');
              map.setLayoutProperty('pdf-centroid-halo', 'visibility', 'none');
              map.setLayoutProperty('pdf-centroid-dot', 'visibility', 'none');
              map.triggerRepaint();
              await waitFrames(3);
              h3MapDataUrl = grabPng(map);
            } catch {
              h3MapDataUrl = null;
            }
          }
          finish({ coverMapDataUrl, h3MapDataUrl });
        });
      } catch {
        finish({ coverMapDataUrl: null, h3MapDataUrl: null });
      }
    });
  });
}
