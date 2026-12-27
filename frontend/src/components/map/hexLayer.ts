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
  cooling_delta_c?: number;
  lst_c?: number | null;
  lst_anomaly_c?: number | null;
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

export type HexMapMode = 'txx' | 'cooling' | 'lst';

type Rgb = [number, number, number];

export const THERMAL_STOPS: ReadonlyArray<{ t: number; hex: string; rgb: Rgb }> = [
  { t: 0.0, hex: '#2DD4BF', rgb: [45, 212, 191] },  // Teal
  { t: 0.35, hex: '#FACC15', rgb: [250, 204, 21] }, // Warm Gold
  { t: 0.7, hex: '#FB7185', rgb: [251, 113, 133] }, // Bright Coral
  { t: 1.0, hex: '#E11D48', rgb: [225, 29, 72] },   // Crisp Crimson
];

export const THERMAL_GRADIENT_CSS =
  'linear-gradient(90deg, #2DD4BF 0%, #FACC15 35%, #FB7185 70%, #E11D48 100%)';

export const COOLING_STOPS: ReadonlyArray<{ t: number; hex: string; rgb: Rgb }> = [
  { t: 0.0, hex: '#1E293B', rgb: [30, 41, 59] },    // Minimal cooling
  { t: 0.35, hex: '#38BDF8', rgb: [56, 189, 248] }, // Light cool blue
  { t: 0.7, hex: '#2DD4BF', rgb: [45, 212, 191] },  // Teal
  { t: 1.0, hex: '#10B981', rgb: [16, 185, 129] },  // Emerald peak cooling
];

export const COOLING_GRADIENT_CSS =
  'linear-gradient(90deg, #1E293B 0%, #38BDF8 35%, #2DD4BF 70%, #10B981 100%)';

export const LST_MASKED_FILL_COLOR = 'rgba(71, 85, 105, 0.30)'; // effective ~0.22 muted translucent slate under top-level zoom fill-opacity
export const LST_MASKED_OUTLINE_COLOR = 'rgba(148, 163, 184, 0.85)';

const MIN_SPAN_C = 1.5;
const MIN_LST_SPAN_C = 0.5;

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

export interface LstDomainResult {
  domain: [number, number];
  rawMin: number;
  rawMax: number;
  median: number;
  hasLowOutliers: boolean;
  hasHighOutliers: boolean;
}

/**
 * Linear interpolation percentile (0–100) over an already-sorted numeric array.
 */
export function linearPercentile(sorted: number[], p: number): number {
  if (sorted.length === 0) return Number.NaN;
  if (sorted.length === 1) return sorted[0];
  const clamped = Math.max(0, Math.min(100, p));
  const idx = (sorted.length - 1) * (clamped / 100);
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

/**
 * Global outlier-proof P5–P95 Landsat LST color domain across valid observed cells:
 *   - >= 5 valid cells and (p95 - p5 >= 1.5°C): use [p5, p95] so industrial roofs
 *     or asphalt outliers do not compress the urban core into yellow.
 *   - Otherwise fall back to [min, max].
 *   - Uniform/flat scene (span < 0.5°C): pad symmetrically [median - 1.0, median + 1.0]
 *     so normalization never divides by zero or produces NaN.
 */
export function computeLstColorScaleDomain(values: number[]): LstDomainResult | null {
  const sorted = values.filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
  if (sorted.length === 0) return null;

  const rawMin = sorted[0];
  const rawMax = sorted[sorted.length - 1];
  const median = linearPercentile(sorted, 50);

  let dMin = rawMin;
  let dMax = rawMax;
  if (sorted.length >= 5) {
    const p5 = linearPercentile(sorted, 5);
    const p95 = linearPercentile(sorted, 95);
    if (p95 - p5 >= MIN_SPAN_C) {
      dMin = p5;
      dMax = p95;
    }
  }
  if (dMax - dMin < MIN_LST_SPAN_C) {
    dMin = median - 1.0;
    dMax = median + 1.0;
  }

  const domain: [number, number] = [Number(dMin.toFixed(1)), Number(dMax.toFixed(1))];
  return {
    domain,
    rawMin,
    rawMax,
    median,
    hasLowOutliers: rawMin < domain[0] - 0.5,
    hasHighOutliers: rawMax > domain[1] + 0.5,
  };
}

/**
 * Clamped 4-stop thermal color mapping for Landsat LST (never divides by zero;
 * values beyond [dMin, dMax] pin cleanly to the outer teal/crimson stops).
 */
export function lstTempToCssColor(tempC: number, domain: [number, number]): string {
  const [dMin, dMax] = domain;
  const span = Math.max(MIN_LST_SPAN_C, dMax - dMin);
  const rel = Number.isFinite(tempC) ? Math.max(0, Math.min(1, (tempC - dMin) / span)) : 0;
  const [r, g, b] = normalizedToRgb(rel);
  return `rgb(${r}, ${g}, ${b})`;
}

/**
 * Generate 5 evenly spaced LST legend ticks with optional <= / >= outlier markers.
 */
export function getLstLegendStops(
  domain: [number, number],
  outliers?: { hasLowOutliers?: boolean; hasHighOutliers?: boolean },
): Array<{ temp: number; label: string; color: string }> {
  const [dMin, dMax] = domain;
  const span = Math.max(MIN_LST_SPAN_C, dMax - dMin);
  const stops: Array<{ temp: number; label: string; color: string }> = [];
  for (let i = 0; i < 5; i++) {
    const val = dMin + (span * i) / 4;
    const rounded = Number(val.toFixed(1));
    let prefix = '';
    if (i === 0 && outliers?.hasLowOutliers) prefix = '≤';
    else if (i === 4 && outliers?.hasHighOutliers) prefix = '≥';
    stops.push({
      temp: rounded,
      label: `${prefix}${rounded.toFixed(1)}°`,
      color: lstTempToCssColor(rounded, [dMin, dMin + span]),
    });
  }
  return stops;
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

export function coolingToCssColor(deltaC: number, maxDeltaC: number): string {
  const cap = Math.max(0.2, maxDeltaC);
  const rel = Number.isFinite(deltaC) ? Math.max(0, Math.min(1, deltaC / cap)) : 0;
  let rgb: Rgb = COOLING_STOPS[0].rgb;
  for (let i = 1; i < COOLING_STOPS.length; i++) {
    const prev = COOLING_STOPS[i - 1];
    const curr = COOLING_STOPS[i];
    if (rel <= curr.t) {
      rgb = lerpRgb(prev.rgb, curr.rgb, (rel - prev.t) / (curr.t - prev.t));
      break;
    }
  }
  return `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
}

export function getCoolingLegendStops(
  maxDeltaC: number,
): Array<{ delta: number; label: string; color: string }> {
  const cap = Math.max(0.2, maxDeltaC);
  const stops: Array<{ delta: number; label: string; color: string }> = [];
  for (let i = 0; i < 5; i++) {
    const val = (cap * i) / 4;
    stops.push({
      delta: Number(val.toFixed(2)),
      label: i === 0 ? '0.0°' : `−${val.toFixed(1)}°`,
      color: coolingToCssColor(val, cap),
    });
  }
  return stops;
}

/**
 * Weight city-scale dry-bulb cooling (°C) across each H3 cell using real ESA
 * WorldCover 10 m fractions when available:
 *   - Cool-roof albedo cooling concentrates on built-up surfaces (Class 50)
 *   - Tree canopy cooling concentrates on open/bare/sparse/low-veg ground
 * Returns exact 0 when baseCoolingC <= 0; falls back to uniform cooling if
 * satellite land-cover % is absent (offline fallback).
 */
export function computeHexCoolingDeltaC(
  entry: Pick<HexGeometryEntry, 'built_pct' | 'tree_pct' | 'veg_pct' | 'bare_pct' | 'water_pct'>,
  baseCoolingC: number,
  canopyPct = 0,
  albedoPct = 0,
): number {
  if (!Number.isFinite(baseCoolingC) || baseCoolingC <= 0) return 0;
  if (typeof entry.built_pct !== 'number' || typeof entry.tree_pct !== 'number') {
    return baseCoolingC;
  }
  const built = Math.max(0, Math.min(1, entry.built_pct / 100));
  const tree = Math.max(0, Math.min(1, entry.tree_pct / 100));
  const veg = Math.max(0, Math.min(1, (entry.veg_pct ?? 0) / 100));
  const bare = Math.max(0, Math.min(1, (entry.bare_pct ?? 0) / 100));
  const water = Math.max(0, Math.min(1, (entry.water_pct ?? 0) / 100));

  const totalAction = Math.max(0, canopyPct) + Math.max(0, albedoPct);
  const albedoShare = totalAction > 0 ? Math.max(0, albedoPct) / totalAction : 0.5;
  const canopyShare = 1 - albedoShare;

  const albedoFactor = 0.25 + 1.15 * built;
  const canopyOpportunity = Math.max(0.05, 1 - tree - water * 0.8);
  const canopyFactor = 0.25 + 1.05 * (canopyOpportunity * (0.55 + 0.45 * (veg + bare)));

  const combined = Math.max(0.15, Math.min(1.65, albedoShare * albedoFactor + canopyShare * canopyFactor));
  return Number((baseCoolingC * combined).toFixed(3));
}

export interface HexFeatureProperties {
  h3: string;
  temp_c: number;
  cooling_delta_c: number;
  lst_c?: number | null;
  lst_anomaly_c?: number | null;
  isMasked?: boolean;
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
  options?: {
    mode?: HexMapMode;
    canopyPct?: number;
    albedoPct?: number;
    coolingMaxC?: number;
    lstCells?: Record<string, { lst_c: number; anomaly_c: number }> | null;
    lstDomain?: [number, number] | null;
  },
): HexGeoJsonCollection {
  const cool = Number.isFinite(coolingOffsetC) && coolingOffsetC > 0 ? coolingOffsetC : 0;
  const lstCells = options?.lstCells ?? null;
  const lstDomain = options?.lstDomain ?? null;
  const mode: HexMapMode =
    options?.mode === 'lst' && lstCells && lstDomain
      ? 'lst'
      : cool > 0 && options?.mode === 'cooling'
        ? 'cooling'
        : 'txx';
  const canopyPct = options?.canopyPct ?? 0;
  const albedoPct = options?.albedoPct ?? 0;

  const deltas = entries.map((entry) =>
    cool > 0 ? computeHexCoolingDeltaC(entry, cool, canopyPct, albedoPct) : 0,
  );
  const maxLocalDelta =
    options?.coolingMaxC && options.coolingMaxC > 0
      ? options.coolingMaxC
      : Math.max(0.2, ...deltas);

  const features: HexGeoJsonFeature[] = entries.map((entry, idx) => {
    const localCool = deltas[idx];
    const effTemp = Math.max(-50, entry.baseTempC - localCool);
    const lstEntry = lstCells ? lstCells[entry.h3] : undefined;
    const lstC = lstEntry && Number.isFinite(lstEntry.lst_c) ? Number(lstEntry.lst_c.toFixed(2)) : null;
    const lstAnom =
      lstEntry && Number.isFinite(lstEntry.anomaly_c) ? Number(lstEntry.anomaly_c.toFixed(2)) : null;
    let fillColor: string;
    let isMasked = false;
    if (mode === 'lst' && lstDomain) {
      if (lstC !== null) {
        fillColor = lstTempToCssColor(lstC, lstDomain);
      } else {
        fillColor = LST_MASKED_FILL_COLOR;
        isMasked = true;
      }
    } else if (mode === 'cooling') {
      fillColor = coolingToCssColor(localCool, maxLocalDelta);
    } else {
      fillColor = tempToCssColor(effTemp, domain);
    }
    return {
      type: 'Feature',
      properties: {
        h3: entry.h3,
        temp_c: Number(effTemp.toFixed(2)),
        cooling_delta_c: Number(localCool.toFixed(2)),
        lst_c: lstC,
        lst_anomaly_c: lstAnom,
        isMasked,
        fillColor,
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
          cooling_delta_c: Number(coolingOffsetC > 0 ? coolingOffsetC.toFixed(2) : '0'),
          fillColor: tempToCssColor(effTemp, domain),
          built_pct: d.built_pct ?? null,
          tree_pct: d.tree_pct ?? null,
          veg_pct: d.veg_pct ?? null,
          bare_pct: d.bare_pct ?? null,
          water_pct: d.water_pct ?? null,
          water_edge: Boolean(d.water_edge),
          elev_m: d.elev_m ?? null,
          lc_source: d.lc_source ?? null,
          local_uhi_delta_c: d.local_uhi_delta_c ?? null,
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
