/**
 * components/pdf/mapCapture.ts — Dual zero-API-key light/physical cartographic
 * capture for the JMLR / UNEP academic PDF monograph.
 *
 * Uses 100% free, keyless OpenFreeMap vector styles (Cloudflare CDN):
 *   1. Figure 1 (Cover, NO H3 hexes): OpenFreeMap `liberty` — natural
 *      physical/geographic look (rivers, lakes, parks, forests, crisp labels)
 *      with thin charcoal urban boundary + crimson/charcoal centroid marker.
 *   2. Figure 4 (Section 5, WITH H3 hexes): OpenFreeMap `positron` — minimal
 *      light grey/blue base so fixed global 5-tier ColorBrewer YlOrRd H3
 *      hexagons pop cleanly with 0.35px white borders + charcoal boundary.
 *
 * Both captures run concurrently at 1100×680 (pixelRatio 1.5), encode compact
 * JPEG (0.90), and enforce a strict 4.0s timeout so PDF export stays fast.
 */

import { cellToBoundary, cellsToMultiPolygon, getResolution } from 'h3-js';
import type { H3Datum } from '@/components/map/hexLayer';

export const OPENFREEMAP_LIBERTY_STYLE = 'https://tiles.openfreemap.org/styles/liberty';
export const OPENFREEMAP_POSITRON_STYLE = 'https://tiles.openfreemap.org/styles/positron';

const CAPTURE_W = 1100;
const CAPTURE_H = 680;
const CAPTURE_PIXEL_RATIO = 1.5;
const CAPTURE_JPEG_QUALITY = 0.9;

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

type HexFeature = {
  type: 'Feature';
  properties: { temp_c: number; fillColor: string };
  geometry: { type: 'Polygon'; coordinates: [Array<[number, number]>] };
};

function readHexTemp(d: H3Datum): number {
  const rec = d as unknown as Record<string, unknown>;
  for (const key of ['temp_c', 'temperature', 'peak_temp', 'value']) {
    const v = rec[key];
    if (typeof v === 'number' && Number.isFinite(v)) return v;
  }
  return 0;
}

function buildGeoJson(hexes: ReadonlyArray<H3Datum>) {
  const hexFeatures: HexFeature[] = [];
  const allPts: Array<[number, number]> = [];
  const hexIds: string[] = [];

  for (const d of hexes) {
    const id = d.hex || (d as unknown as { hex_id?: string }).hex_id;
    if (!id) continue;
    try {
      const boundary = cellToBoundary(id, true) as Array<[number, number]>;
      if (!boundary || boundary.length < 3) continue;
      for (const pt of boundary) allPts.push(pt);
      const first = boundary[0];
      const last = boundary[boundary.length - 1];
      const ring = first[0] === last[0] && first[1] === last[1] ? boundary : [...boundary, first];
      const tempVal = readHexTemp(d);
      hexIds.push(id);
      hexFeatures.push({
        type: 'Feature',
        properties: { temp_c: tempVal, fillColor: tempToGlobalYlOrRd(tempVal) },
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

function grabJpeg(map: import('maplibre-gl').Map): string | null {
  try {
    const url = map.getCanvas()?.toDataURL('image/jpeg', CAPTURE_JPEG_QUALITY) ?? null;
    return url && url.length > 5000 ? url : null;
  } catch {
    return null;
  }
}

function createHiddenContainer(offsetLeft: number): HTMLDivElement {
  const container = document.createElement('div');
  container.style.position = 'fixed';
  container.style.top = '0';
  container.style.left = `${offsetLeft}px`;
  container.style.width = `${CAPTURE_W}px`;
  container.style.height = `${CAPTURE_H}px`;
  container.style.opacity = '0.01';
  container.style.pointerEvents = 'none';
  container.style.zIndex = '-9999';
  document.body.appendChild(container);
  return container;
}

type MapLibreCtor = typeof import('maplibre-gl').Map;

async function captureSinglePlate(params: {
  MapCtor: MapLibreCtor;
  styleUrl: string;
  centroid: { lat: number; lng: number };
  bounds: MapBounds | null;
  boundaryFeatures: Array<{
    type: 'Feature';
    properties: Record<string, never>;
    geometry: { type: 'MultiPolygon'; coordinates: number[][][][] };
  }>;
  hexFeatures?: HexFeature[];
  showCentroid?: boolean;
  timeoutMs: number;
  offsetLeft: number;
}): Promise<string | null> {
  const {
    MapCtor,
    styleUrl,
    centroid,
    bounds,
    boundaryFeatures,
    hexFeatures = [],
    showCentroid = false,
    timeoutMs,
    offsetLeft,
  } = params;

  const container = createHiddenContainer(offsetLeft);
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

  return new Promise<string | null>((resolve) => {
    let settled = false;
    const finish = (url: string | null) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      cleanup();
      resolve(url);
    };
    const timer = window.setTimeout(() => {
      // Attempt best-effort snapshot if style already loaded before timeout
      const url = map && map.loaded() ? grabJpeg(map) : null;
      finish(url);
    }, timeoutMs);

    try {
      const instance = new MapCtor({
        container,
        style: styleUrl,
        interactive: false,
        attributionControl: false,
        pixelRatio: CAPTURE_PIXEL_RATIO,
        fadeDuration: 0,
        canvasContextAttributes: { preserveDrawingBuffer: true },
        center: [centroid.lng, centroid.lat],
        zoom: 10.5,
      });
      map = instance;
    } catch {
      finish(null);
      return;
    }

    const mlMap = map;
    if (!mlMap) {
      finish(null);
      return;
    }

    mlMap.once('error', () => {
      if (!mlMap.isStyleLoaded()) finish(null);
    });

    mlMap.once('load', () => {
      if (!map || settled) return;
      try {
        // Figure 4: render H3 hexagons immediately on load (never deferred visibility:'none')
        if (hexFeatures.length > 0) {
          map.addSource('pdf-h3', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: hexFeatures },
          });
          map.addLayer({
            id: 'pdf-h3-fill',
            type: 'fill',
            source: 'pdf-h3',
            paint: {
              'fill-color': [
                'step',
                ['coalesce', ['get', 'temp_c'], ['get', 'temperature'], ['get', 'peak_temp'], ['get', 'value'], 0],
                '#FEF0D9',
                28.0, '#FDCC8A',
                32.0, '#FC8D59',
                36.0, '#E34A33',
                40.0, '#B30000',
              ],
              'fill-opacity': 0.78,
            },
          });
          map.addLayer({
            id: 'pdf-h3-border',
            type: 'line',
            source: 'pdf-h3',
            paint: {
              'line-color': '#FFFFFF',
              'line-width': 0.35,
              'line-opacity': 0.9,
            },
          });
        }

        // Crisp charcoal urban boundary outline (+ subtle 5% fill on cover plate only)
        if (boundaryFeatures.length > 0) {
          map.addSource('pdf-boundary', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features: boundaryFeatures },
          });
          if (showCentroid) {
            map.addLayer({
              id: 'pdf-boundary-fill',
              type: 'fill',
              source: 'pdf-boundary',
              paint: { 'fill-color': '#1F2937', 'fill-opacity': 0.05 },
            });
          }
          map.addLayer({
            id: 'pdf-boundary-line',
            type: 'line',
            source: 'pdf-boundary',
            paint: { 'line-color': '#1F2937', 'line-width': 1.8, 'line-opacity': 0.95 },
          });
        }

        // City centroid ring + marker (Figure 1 cover only)
        if (showCentroid) {
          map.addSource('pdf-centroid', {
            type: 'geojson',
            data: {
              type: 'FeatureCollection',
              features: [
                {
                  type: 'Feature',
                  properties: {},
                  geometry: { type: 'Point', coordinates: [centroid.lng, centroid.lat] },
                },
              ],
            },
          });
          map.addLayer({
            id: 'pdf-centroid-halo',
            type: 'circle',
            source: 'pdf-centroid',
            paint: {
              'circle-radius': 10,
              'circle-color': '#B91C1C',
              'circle-opacity': 0.18,
              'circle-stroke-width': 1.25,
              'circle-stroke-color': '#B91C1C',
            },
          });
          map.addLayer({
            id: 'pdf-centroid-dot',
            type: 'circle',
            source: 'pdf-centroid',
            paint: {
              'circle-radius': 4,
              'circle-color': '#B91C1C',
              'circle-stroke-width': 1.5,
              'circle-stroke-color': '#FFFFFF',
            },
          });
        }

        if (bounds) {
          map.fitBounds(bounds, { padding: 40, maxZoom: 12.6, duration: 0, animate: false });
        }

        map.once('idle', async () => {
          if (!map || settled) return;
          map.triggerRepaint();
          await waitFrames(2);
          finish(grabJpeg(map));
        });
      } catch {
        finish(null);
      }
    });
  });
}

export async function captureDualLightModePdfMaps(
  hexes: ReadonlyArray<H3Datum>,
  centroid: { lat: number; lng: number },
  timeoutMs = 4000,
): Promise<DualPdfMaps> {
  if (typeof document === 'undefined') return { coverMapDataUrl: null, h3MapDataUrl: null };
  const { hexFeatures, bounds, boundaryFeatures } = buildGeoJson(hexes);
  const mod = await import('maplibre-gl');
  const MapCtor = mod.Map ?? (mod as unknown as { default?: { Map: MapLibreCtor } }).default?.Map;
  if (!MapCtor) return { coverMapDataUrl: null, h3MapDataUrl: null };

  const [coverMapDataUrl, h3MapDataUrl] = await Promise.all([
    captureSinglePlate({
      MapCtor,
      styleUrl: OPENFREEMAP_LIBERTY_STYLE,
      centroid,
      bounds,
      boundaryFeatures,
      showCentroid: true,
      timeoutMs,
      offsetLeft: 0,
    }),
    hexFeatures.length > 0
      ? captureSinglePlate({
          MapCtor,
          styleUrl: OPENFREEMAP_POSITRON_STYLE,
          centroid,
          bounds,
          boundaryFeatures,
          hexFeatures,
          showCentroid: false,
          timeoutMs,
          offsetLeft: 0,
        })
      : Promise.resolve(null),
  ]);

  return { coverMapDataUrl, h3MapDataUrl };
}
