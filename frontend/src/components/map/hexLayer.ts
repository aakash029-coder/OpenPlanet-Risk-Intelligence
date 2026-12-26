/**
 * map/hexLayer.ts — Native MapLibre H3 GeoJSON builder & single-source-of-truth thermal color scale.
 *
 * Scientific high-contrast thermal ramp interpolated across each city's active
 * hex temperature range (minimum 1.5°C span to avoid exaggerating noise):
 *   - 0.00 (coolest / coastal / vegetated): #2DD4BF (Teal)
 *   - 0.35 (moderate urban warmth):         #FACC15 (Warm Gold)
 *   - 0.70 (elevated UHI hotspot):          #FB7185 (Bright Coral)
 *   - 1.00 (peak thermal core):             #E11D48 (Crisp Crimson)
 *
 * Drives BOTH the H3 fill colors AND the MapCanvas temperature legend bar/ticks
 * from the exact same interpolation function.
 */

import { cellToBoundary } from 'h3-js';

export type H3Datum = {
  hex: string;
  risk: number;
  temp_c: number;
  uhi_delta?: number;
  built_pct?: number | null;
  tree_pct?: number | null;
  veg_pct?: number | null;
  bare_pct?: number | null;
  water_pct?: number | null;
  water_edge?: boolean;
  elev_m?: number | null;
  lc_source?: string | null;
  local_uhi_delta_c?: number | null;
};

type Rgb = [number, number, number];

export const THERMAL_STOPS: ReadonlyArray<{ t: number; hex: string; rgb: Rgb }> = [
  { t: 0.0, hex: '#2DD4BF', rgb: [45, 212, 191] },  // Teal
  { t: 0.35, hex: '#FACC15', rgb: [250, 204, 21] }, // Warm Gold
  { t: 0.7, hex: '#FB7185', rgb: [251, 113, 133] }, // Bright Coral
  { t: 1.0, hex: '#E11D48', rgb: [225, 29, 72] },   // Crisp Crimson
];

export const THERMAL_GRADIENT_CSS =
  'linear-gradient(90deg, #2DD4BF 0%, #FACC15 35%, #FB7185 70%, #E11D48 100%)';

const MIN_SPAN_C = 1.5;

const lerpRgb = (a: Rgb, b: Rgb, t: number): Rgb => {
  const k = Math.max(0, Math.min(1, t));
  return [
    Math.round(a[0] + (b[0] - a[0]) * k),
    Math.round(a[1] + (b[1] - a[1]) * k),
    Math.round(a[2] + (b[2] - a[2]) * k),
  ];
};

function normalizedToRgb(t: number): Rgb {
  if (!Number.isFinite(t)) return THERMAL_STOPS[0].rgb;
  const k = Math.max(0, Math.min(1, t));
  for (let i = 1; i < THERMAL_STOPS.length; i++) {
    const prev = THERMAL_STOPS[i - 1];
    const curr = THERMAL_STOPS[i];
    if (k <= curr.t) {
      const local = (k - prev.t) / (curr.t - prev.t);
      return lerpRgb(prev.rgb, curr.rgb, local);
    }
  }
  return THERMAL_STOPS[THERMAL_STOPS.length - 1].rgb;
}

/**
 * Compute the active city's [minTemp, maxTemp] thermal domain from actual hex
 * °C values, enforcing a minimum span of 1.5°C so flat coastal/mild cities do
 * not exaggerate sub-degree noise while intra-city UHI gradients stay vivid.
 */
export function computeColorScaleDomain(
  temps: number[],
  fallbackDomain?: [number, number] | null,
): [number, number] {
  const finite = temps.filter((t) => Number.isFinite(t)).sort((a, b) => a - b);
  if (finite.length === 0) {
    if (
      fallbackDomain &&
      fallbackDomain.length === 2 &&
      Number.isFinite(fallbackDomain[0]) &&
      Number.isFinite(fallbackDomain[1])
    ) {
      const fMin = fallbackDomain[0];
      const fMax = fallbackDomain[1];
      if (fMax - fMin >= MIN_SPAN_C) {
        return [Number(fMin.toFixed(1)), Number(fMax.toFixed(1))];
      }
      const mid = (fMin + fMax) / 2;
      return [Number((mid - MIN_SPAN_C / 2).toFixed(1)), Number((mid + MIN_SPAN_C / 2).toFixed(1))];
    }
    return [24.0, 28.0];
  }
  // Core-aware P5 clipping excludes distant rural exclave outliers while keeping peak anchored
  const lowIdx = finite.length >= 40 ? Math.min(finite.length - 1, Math.floor(finite.length * 0.05)) : 0;
  const rawMin = finite[lowIdx];
  const rawMax = finite[finite.length - 1];
  const rawSpan = rawMax - rawMin;
  if (rawSpan >= MIN_SPAN_C) {
    return [Number(rawMin.toFixed(1)), Number(rawMax.toFixed(1))];
  }
  const mid = (rawMin + rawMax) / 2;
  return [Number((mid - MIN_SPAN_C / 2).toFixed(1)), Number((mid + MIN_SPAN_C / 2).toFixed(1))];
}

/**
 * Interpolate temperature onto the 4-stop scientific thermal ramp across `domain`.
 */
export function tempToRgba(
  tempC: number,
  domain: [number, number],
  alphaOverride?: number,
): [number, number, number, number] {
  const [dMin, dMax] = domain;
  const span = Math.max(MIN_SPAN_C, dMax - dMin);
  const rel = Number.isFinite(tempC) ? Math.max(0, Math.min(1, (tempC - dMin) / span)) : 0;
  const [r, g, b] = normalizedToRgb(rel);
  const a = alphaOverride ?? Math.round((0.58 + rel * 0.07) * 255);
  return [r, g, b, a];
}

export function tempToCssColor(tempC: number, domain: [number, number]): string {
  const [r, g, b] = tempToRgba(tempC, domain, 255);
  return `rgb(${r}, ${g}, ${b})`;
}

/**
 * Shift a thermal color-scale domain by an active adaptation cooling offset (°C).
 */
export function shiftColorScaleDomain(
  domain: [number, number],
  coolingOffsetC = 0,
): [number, number] {
  const c = Number.isFinite(coolingOffsetC) && coolingOffsetC > 0 ? coolingOffsetC : 0;
  return [Number((domain[0] - c).toFixed(1)), Number((domain[1] - c).toFixed(1))];
}

/**
 * Generate 5 evenly spaced °C legend ticks matching the active `domain` and
 * colored by the exact `tempToCssColor` function used for hex fills.
 */
export function getLegendStops(
  domain: [number, number],
): Array<{ temp: number; label: string; color: string }> {
  const [dMin, dMax] = domain;
  const span = Math.max(MIN_SPAN_C, dMax - dMin);
  const stops: Array<{ temp: number; label: string; color: string }> = [];
  for (let i = 0; i < 5; i++) {
    const val = dMin + (span * i) / 4;
    const rounded = Number(val.toFixed(1));
    stops.push({
      temp: rounded,
      label: `${rounded.toFixed(1)}°`,
      color: tempToCssColor(rounded, [dMin, dMin + span]),
    });
  }
  return stops;
}

export interface HexFeatureProperties {
  h3: string;
  temp_c: number;
  fillColor: string;
  built_pct?: number | null;
  tree_pct?: number | null;
  veg_pct?: number | null;
  bare_pct?: number | null;
  water_pct?: number | null;
  water_edge?: boolean;
  elev_m?: number | null;
  lc_source?: string | null;
  local_uhi_delta_c?: number | null;
}

export interface HexGeoJsonFeature {
  type: 'Feature';
  properties: HexFeatureProperties;
  geometry: {
    type: 'Polygon';
    coordinates: [Array<[number, number]>];
  };
}

export interface HexGeoJsonCollection {
  type: 'FeatureCollection';
  features: HexGeoJsonFeature[];
}

export interface HexGeometryEntry {
  h3: string;
  baseTempC: number;
  ring: Array<[number, number]>;
  built_pct?: number | null;
  tree_pct?: number | null;
  veg_pct?: number | null;
  bare_pct?: number | null;
  water_pct?: number | null;
  water_edge?: boolean;
  elev_m?: number | null;
  lc_source?: string | null;
  local_uhi_delta_c?: number | null;
}

export interface RawHexInput {
  hex_id: string;
  temp_c?: number;
  built_pct?: number | null;
  tree_pct?: number | null;
  veg_pct?: number | null;
  bare_pct?: number | null;
  water_pct?: number | null;
  water_edge?: boolean;
  elev_m?: number | null;
  lc_source?: string | null;
  local_uhi_delta_c?: number | null;
}

/**
 * Compute H3 cell boundary polygon rings ONCE per city so adaptation slider drags
 * only recolor existing geometries in <5ms instead of re-running h3.cellToBoundary.
 */
export function buildHexGeometryBase(
  hexes: RawHexInput[],
  fallbackTempC: number,
): HexGeometryEntry[] {
  const entries: HexGeometryEntry[] = [];
  for (const d of hexes) {
    if (!d.hex_id) continue;
    try {
      const boundary = cellToBoundary(d.hex_id, true) as Array<[number, number]>;
      if (!boundary || boundary.length < 3) continue;
      const first = boundary[0];
      const last = boundary[boundary.length - 1];
      const ring =
        first[0] === last[0] && first[1] === last[1] ? boundary : [...boundary, first];
      entries.push({
        h3: d.hex_id,
        baseTempC: typeof d.temp_c === 'number' && Number.isFinite(d.temp_c) ? d.temp_c : fallbackTempC,
        ring,
        built_pct: d.built_pct ?? null,
        tree_pct: d.tree_pct ?? null,
        veg_pct: d.veg_pct ?? null,
        bare_pct: d.bare_pct ?? null,
        water_pct: d.water_pct ?? null,
        water_edge: Boolean(d.water_edge),
        elev_m: typeof d.elev_m === 'number' && Number.isFinite(d.elev_m) ? Math.round(d.elev_m) : null,
        lc_source: d.lc_source ?? null,
        local_uhi_delta_c:
          typeof d.local_uhi_delta_c === 'number' && Number.isFinite(d.local_uhi_delta_c)
            ? d.local_uhi_delta_c
            : null,
      });
    } catch {
      // Skip malformed cell IDs safely
    }
  }
  return entries;
}

/**
 * Fast O(N) in-place color/temperature update for precomputed H3 polygon geometries.
 * Never mutates observed 2021 satellite land-cover %, elevation, or intra-city delta.
 */
export function recolorHexGeoJson(
  entries: HexGeometryEntry[],
  domain: [number, number],
  coolingOffsetC = 0,
): HexGeoJsonCollection {
  const cool = Number.isFinite(coolingOffsetC) && coolingOffsetC > 0 ? coolingOffsetC : 0;
  const features: HexGeoJsonFeature[] = entries.map((entry) => {
    const effTemp = Math.max(-50, entry.baseTempC - cool);
    return {
      type: 'Feature',
      properties: {
        h3: entry.h3,
        temp_c: Number(effTemp.toFixed(2)),
        fillColor: tempToCssColor(effTemp, domain),
        built_pct: entry.built_pct ?? null,
        tree_pct: entry.tree_pct ?? null,
        veg_pct: entry.veg_pct ?? null,
        bare_pct: entry.bare_pct ?? null,
        water_pct: entry.water_pct ?? null,
        water_edge: Boolean(entry.water_edge),
        elev_m: entry.elev_m ?? null,
        lc_source: entry.lc_source ?? null,
        local_uhi_delta_c: entry.local_uhi_delta_c ?? null,
      },
      geometry: {
        type: 'Polygon',
        coordinates: [entry.ring],
      },
    };
  });
  return {
    type: 'FeatureCollection',
    features,
  };
}

/**
 * Convert H3 cells into a GeoJSON FeatureCollection for native MapLibre GL
 * rendering in the exact same projection/DPR pass as the basemap.
 */
export function buildHexGeoJson(
  hexes: H3Datum[],
  domain: [number, number],
  coolingOffsetC = 0,
): HexGeoJsonCollection {
  const features: HexGeoJsonFeature[] = [];
  for (const d of hexes) {
    if (!d.hex) continue;
    try {
      const boundary = cellToBoundary(d.hex, true) as Array<[number, number]>;
      if (!boundary || boundary.length < 3) continue;
      const first = boundary[0];
      const last = boundary[boundary.length - 1];
      const ring =
        first[0] === last[0] && first[1] === last[1] ? boundary : [...boundary, first];
      const effTemp = Math.max(-50, d.temp_c - coolingOffsetC);
      features.push({
        type: 'Feature',
        properties: {
          h3: d.hex,
          temp_c: Number(effTemp.toFixed(2)),
          fillColor: tempToCssColor(effTemp, domain),
        },
        geometry: {
          type: 'Polygon',
          coordinates: [ring],
        },
      });
    } catch {
      // Skip malformed cell IDs safely
    }
  }
  return {
    type: 'FeatureCollection',
    features,
  };
}
