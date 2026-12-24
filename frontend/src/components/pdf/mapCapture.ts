/**
 * components/pdf/mapCapture.ts — Dedicated hidden offscreen light-mode cartographic
 * MapLibre capture for the academic PDF dossier.
 *
 * - NEVER touches, moves, or flickers the user's live dark dashboard map.
 * - Uses CARTO Positron (with OpenFreeMap Positron fallback), styled for crisp
 *   academic print cartography: off-white land (#F8F9FA), pale blue water (#CFE2F3),
 *   thin light-grey roads (#E2E8F0), dark-grey labels (#374151) with white halo,
 *   and a thin charcoal city boundary (#1F2937, 1.4px).
 * - Colors H3 hexagons with one FIXED GLOBAL 5-tier ColorBrewer YlOrRd scale
 *   so risk intensity is directly comparable across all 11,117 cities.
 */

import { cellToBoundary, cellsToMultiPolygon, getResolution } from 'h3-js';
import type { H3Datum } from '@/components/map/hexLayer';

export const GLOBAL_H3_TIERS = [
  { maxC: 28.0, color: '#FEF0D9', label: 'Low' },
  { maxC: 32.0, color: '#FDCC8A', label: 'Moderate' },
  { maxC: 36.0, color: '#FC8D59', label: 'High' },
  { maxC: 40.0, color: '#E34A33', label: 'Very High' },
  { maxC: Infinity, color: '#B30000', label: 'Extreme' },
] as const;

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
  let maxLat = Infinity;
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

interface PdfHexFeature {
  type: 'Feature';
  properties: { fillColor: string; temp_c: number };
  geometry: { type: 'Polygon'; coordinates: [Array<[number, number]>] };
}

function buildGlobalH3GeoJson(hexes: ReadonlyArray<H3Datum>): {
  features: PdfHexFeature[];
  bounds: MapBounds | null;
  boundaryGeoJson: { type: 'FeatureCollection'; features: Array<{ type: 'Feature'; properties: Record<string, never>; geometry: { type: 'MultiPolygon'; coordinates: number[][][][] } }> };
} {
  const features: PdfHexFeature[] = [];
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
      features.push({
        type: 'Feature',
        properties: {
          fillColor: tempToGlobalYlOrRd(d.temp_c),
          temp_c: d.temp_c,
        },
        geometry: { type: 'Polygon', coordinates: [ring] },
      });
    } catch {
      // skip malformed cell ID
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
    features,
    bounds: computeHexBounds(allPts),
    boundaryGeoJson: {
      type: 'FeatureCollection',
      features: multiCoords.length
        ? [{ type: 'Feature', properties: {}, geometry: { type: 'MultiPolygon', coordinates: multiCoords } }]
        : [],
    },
  };
}

const LIGHT_BASEMAP_STYLES = [
  'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
  'https://tiles.openfreemap.org/styles/positron',
];

function applyPrintCartography(map: import('maplibre-gl').Map): string | undefined {
  const style = map.getStyle();
  const layers = style?.layers ?? [];
  let firstSymbolId: string | undefined;

  for (const layer of layers) {
    const id = layer.id.toLowerCase();
    try {
      if (layer.type === 'symbol' && !firstSymbolId) {
        firstSymbolId = layer.id;
      }
      if (layer.type === 'background') {
        map.setPaintProperty(layer.id, 'background-color', '#F8F9FA');
      } else if (layer.type === 'fill' && (id.includes('water') || id.includes('ocean') || id.includes('river'))) {
        map.setPaintProperty(layer.id, 'fill-color', '#CFE2F3');
      } else if (layer.type === 'fill' && (id.includes('land') || id.includes('park') || id.includes('earth'))) {
        map.setPaintProperty(layer.id, 'fill-color', id.includes('park') ? '#EDF2EE' : '#F8F9FA');
      } else if (layer.type === 'line' && (id.includes('road') || id.includes('street') || id.includes('highway') || id.includes('transport'))) {
        map.setPaintProperty(layer.id, 'line-color', '#E2E8F0');
      } else if (layer.type === 'line' && (id.includes('waterway') || id.includes('river'))) {
        map.setPaintProperty(layer.id, 'line-color', '#CFE2F3');
      } else if (layer.type === 'symbol') {
        map.setPaintProperty(layer.id, 'text-color', '#374151');
        map.setPaintProperty(layer.id, 'text-halo-color', '#FFFFFF');
        map.setPaintProperty(layer.id, 'text-halo-width', 1.2);
      }
    } catch {
      // ignore style-specific layers without matching paint property
    }
  }
  return firstSymbolId;
}

/**
 * Render an isolated offscreen 1400×900 (2× DPI) light-mode cartographic PNG
 * for the PDF dossier without touching the user's visible dark map.
 */
export async function captureLightModePdfMap(
  hexes: ReadonlyArray<H3Datum>,
  timeoutMs = 12000,
): Promise<string | null> {
  if (typeof document === 'undefined' || !hexes.length) return null;

  const { features, bounds, boundaryGeoJson } = buildGlobalH3GeoJson(hexes);
  if (!features.length || !bounds) return null;

  const maplibregl = (await import('maplibre-gl')).default;

  const container = document.createElement('div');
  container.style.position = 'fixed';
  container.style.left = '-9999px';
  container.style.top = '0';
  container.style.width = '1400px';
  container.style.height = '900px';
  container.style.pointerEvents = 'none';
  container.style.visibility = 'hidden';
  document.body.appendChild(container);

  const cleanup = (map?: import('maplibre-gl').Map) => {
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

  const renderWithStyle = (styleUrl: string): Promise<string | null> =>
    new Promise<string | null>((resolve) => {
      let settled = false;
      let map: import('maplibre-gl').Map | undefined;
      const timer = window.setTimeout(() => done(null), timeoutMs);

      const done = (png: string | null) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        cleanup(map);
        resolve(png);
      };

      try {
        map = new maplibregl.Map({
          container,
          style: styleUrl,
          interactive: false,
          attributionControl: false,
          pixelRatio: 2,
          fadeDuration: 0,
          canvasContextAttributes: { preserveDrawingBuffer: true },
          bounds,
          fitBoundsOptions: { padding: 36, maxZoom: 12.8 },
        });
      } catch {
        done(null);
        return;
      }

      map.on('error', () => {
        // Ignore single tile errors; style load failure falls back cleanly via timeout or empty load
      });

      map.once('load', () => {
        if (!map || settled) return;
        try {
          const beforeSymbol = applyPrintCartography(map);

          map.addSource('pdf-h3', {
            type: 'geojson',
            data: { type: 'FeatureCollection', features },
          });
          map.addLayer(
            {
              id: 'pdf-h3-fill',
              type: 'fill',
              source: 'pdf-h3',
              paint: {
                'fill-color': ['get', 'fillColor'],
                'fill-opacity': 0.78,
              },
            },
            beforeSymbol,
          );
          map.addLayer(
            {
              id: 'pdf-h3-border',
              type: 'line',
              source: 'pdf-h3',
              paint: {
                'line-color': '#FFFFFF',
                'line-width': 0.35,
                'line-opacity': 0.9,
              },
            },
            beforeSymbol,
          );

          if (boundaryGeoJson.features.length > 0) {
            map.addSource('pdf-city-boundary', {
              type: 'geojson',
              data: boundaryGeoJson,
            });
            map.addLayer({
              id: 'pdf-city-boundary-line',
              type: 'line',
              source: 'pdf-city-boundary',
              paint: {
                'line-color': '#1F2937',
                'line-width': 1.4,
                'line-opacity': 0.95,
              },
            });
          }

          map.fitBounds(bounds, { padding: 36, maxZoom: 12.8, duration: 0, animate: false });

          const capture = () => {
            if (!map || settled) return;
            try {
              const canvas = map.getCanvas();
              const png = canvas?.toDataURL('image/png') ?? null;
              done(png && png.length > 8000 ? png : null);
            } catch {
              done(null);
            }
          };

          map.once('idle', () => {
            map?.triggerRepaint();
            window.setTimeout(capture, 180);
          });
        } catch {
          done(null);
        }
      });
    });

  // Try CARTO Positron first, fall back to OpenFreeMap Positron if unreachable
  for (const styleUrl of LIGHT_BASEMAP_STYLES) {
    const result = await renderWithStyle(styleUrl);
    if (result) return result;
    // Recreate detached container if retrying fallback style
    if (!container.isConnected) {
      document.body.appendChild(container);
    }
  }
  cleanup();
  return null;
}
