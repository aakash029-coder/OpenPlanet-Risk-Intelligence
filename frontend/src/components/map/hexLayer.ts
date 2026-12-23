/**
 * map/hexLayer.ts — Native MapLibre H3 GeoJSON builder & single-source-of-truth thermal color scale.
 *
 * Uses fixed absolute temperature anchors (zero blue/cool stops on hot cities):
 *   - < 28°C:  #64748B -> #CA8A04 (soft slate-gold for mild cities like Dublin)
 *   - 28-34°C: #D97706 -> #EA580C (warm amber-orange)
 *   - 34-40°C: #EA580C -> #DC2626 (vivid orange-red)
 *   - 40°C+:   #B91C1C -> #FF2E2E (deep crimson hot core)
 *
 * Drives BOTH the H3 fill colors AND the MapCanvas temperature legend ticks
 * from the exact same interpolation function.
 */

import { cellToBoundary } from 'h3-js';

export type H3Datum = {
  hex: string;
  risk: number;
  temp_c: number;
  uhi_delta?: number;
};

type Rgb = [number, number, number];

const lerpRgb = (a: Rgb, b: Rgb, t: number): Rgb => {
  const k = Math.max(0, Math.min(1, t));
  return [
    Math.round(a[0] + (b[0] - a[0]) * k),
    Math.round(a[1] + (b[1] - a[1]) * k),
    Math.round(a[2] + (b[2] - a[2]) * k),
  ];
};

const BAND_SLATE_LOW: Rgb = [100, 116, 139];   // #64748B
const BAND_GOLD_28: Rgb = [202, 138, 4];       // #CA8A04
const BAND_AMBER_28: Rgb = [217, 119, 6];      // #D97706
const BAND_ORANGE_34: Rgb = [234, 88, 12];     // #EA580C
const BAND_RED_40: Rgb = [220, 38, 38];        // #DC2626
const BAND_CRIMSON_40: Rgb = [185, 28, 28];    // #B91C1C
const BAND_CORE_HOT: Rgb = [255, 46, 46];      // #FF2E2E

function absoluteTempToRgb(tempC: number): Rgb {
  if (!Number.isFinite(tempC)) return BAND_SLATE_LOW;
  if (tempC < 28) {
    return lerpRgb(BAND_SLATE_LOW, BAND_GOLD_28, (tempC - 18) / 10);
  }
  if (tempC < 34) {
    return lerpRgb(BAND_AMBER_28, BAND_ORANGE_34, (tempC - 28) / 6);
  }
  if (tempC < 40) {
    return lerpRgb(BAND_ORANGE_34, BAND_RED_40, (tempC - 34) / 6);
  }
  return lerpRgb(BAND_CRIMSON_40, BAND_CORE_HOT, (tempC - 40) / 6);
}

/**
 * Compute a clean integer [minTemp, maxTemp] domain bracketing actual unmitigated
 * hex °C values whose span is evenly divisible by 4, so the 5-stop map legend
 * always displays evenly spaced integer ticks (e.g. 38° / 40° / 42° / 44° / 46°).
 */
export function computeColorScaleDomain(
  temps: number[],
  fallbackDomain?: [number, number] | null,
): [number, number] {
  const finite = temps.filter((t) => Number.isFinite(t));
  if (finite.length === 0) {
    if (
      fallbackDomain &&
      fallbackDomain.length === 2 &&
      Number.isFinite(fallbackDomain[0]) &&
      Number.isFinite(fallbackDomain[1])
    ) {
      const fMin = Math.floor(fallbackDomain[0]);
      const fSpan = Math.max(4, Math.ceil(fallbackDomain[1]) - fMin);
      const step = Math.max(1, Math.ceil(fSpan / 4));
      return [fMin, fMin + step * 4];
    }
    return [18, 26];
  }
  const tMin = Math.floor(Math.min(...finite));
  const rawMax = Math.ceil(Math.max(...finite));
  const span = Math.max(4, rawMax - tMin);
  const step = Math.max(1, Math.ceil(span / 4));
  const tMax = tMin + step * 4;
  return [tMin, tMax];
}

/**
 * Fixed absolute thermal color mapping (no blue/cool shifts on hot cities).
 * `domain` is retained for signature compatibility and alpha modulation only.
 */
export function tempToRgba(
  tempC: number,
  domain: [number, number],
  alphaOverride?: number,
): [number, number, number, number] {
  const [r, g, b] = absoluteTempToRgb(tempC);
  const [dMin, dMax] = domain;
  const span = Math.max(1, dMax - dMin);
  const rel = Math.max(0, Math.min(1, (tempC - dMin) / span));
  const a = alphaOverride ?? Math.round(150 + rel * 70);
  return [r, g, b, a];
}

export function tempToCssColor(tempC: number, domain: [number, number]): string {
  const [r, g, b] = tempToRgba(tempC, domain, 255);
  return `rgb(${r}, ${g}, ${b})`;
}

/**
 * Generate 5 evenly spaced rounded °C legend stops driven strictly by `domain`
 * and colored by the exact `tempToCssColor` function used for hex fills.
 */
export function getLegendStops(
  domain: [number, number],
): Array<{ temp: number; label: string; color: string }> {
  const [dMin, dMax] = domain;
  const span = Math.max(4, dMax - dMin);
  const step = Math.max(1, Math.ceil(span / 4));
  const start = Math.floor(dMin);
  const stops: Array<{ temp: number; label: string; color: string }> = [];
  for (let i = 0; i < 5; i++) {
    const val = start + step * i;
    stops.push({
      temp: val,
      label: `${val}°`,
      color: tempToCssColor(val, domain),
    });
  }
  return stops;
}

export interface HexFeatureProperties {
  h3: string;
  temp_c: number;
  fillColor: string;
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
