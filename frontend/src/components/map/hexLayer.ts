/**
 * map/hexLayer.ts — Native MapLibre H3 GeoJSON builder & single-source-of-truth thermal color scale.
 *
 * Drives BOTH the H3 fill colors AND the MapCanvas temperature legend ticks
 * from the exact same physical temperature domain & color interpolation function,
 * ensuring every hex's color matches its exact °C value on the legend.
 */

import { cellToBoundary } from 'h3-js';

export type H3Datum = {
  hex: string;
  risk: number;
  temp_c: number;
  uhi_delta?: number;
};

const PALETTE: Array<[number, number, number]> = [
  [44, 82, 112],    // #2C5270 — deep slate-blue (cool end)
  [61, 122, 138],   // #3D7A8A — muted steel-teal
  [201, 142, 58],   // #C98E3A — warm muted ochre/gold (mid)
  [217, 107, 39],   // #D96B27 — luminous burnt-amber
  [194, 59, 43],    // #C23B2B — deep terracotta-crimson (high end)
];

/**
 * Compute a clean integer [minTemp, maxTemp] domain bracketing actual hex °C values
 * whose span is evenly divisible by 4 (step of 1°C, 2°C, etc.), so the 5-stop map
 * legend never displays alternating uneven ticks (e.g. 37/39/40/42/43).
 */
export function computeColorScaleDomain(
  temps: number[],
  fallbackDomain?: [number, number] | null,
): [number, number] {
  const finite = temps.filter((t) => Number.isFinite(t));
  if (finite.length === 0) {
    if (fallbackDomain && fallbackDomain.length === 2 && Number.isFinite(fallbackDomain[0]) && Number.isFinite(fallbackDomain[1])) {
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
 * Dual-aware physical thermal mapping:
 * Blends absolute global temperature severity (12°C..46°C) with intra-city domain
 * position so cool cities stay in cool-to-warm tones while >38°C cities reach intense
 * burnt-amber/crimson, and within every city the UHI gradient is unmistakable.
 */
export function tempToRgba(
  tempC: number,
  domain: [number, number],
  alphaOverride?: number,
): [number, number, number, number] {
  const [dMin, dMax] = domain;
  const span = Math.max(1, dMax - dMin);
  const rel = Math.max(0, Math.min(1, (tempC - dMin) / span));
  const absNorm = Math.max(0, Math.min(1, (tempC - 12.0) / (46.0 - 12.0)));
  // Anchor tightly (65%) to the city's actual [min_hex_temp, max_hex_temp] range so
  // intra-city UHI gradients are unmistakably crisp, while 35% absolute tint keeps cool
  // cities calmer/bluer than extreme >40°C heat.
  const pos = Math.max(0, Math.min(1, 0.35 * absNorm + 0.65 * rel));

  const scaled = pos * (PALETTE.length - 1);
  const idx = Math.min(PALETTE.length - 2, Math.floor(scaled));
  const t = scaled - idx;
  const c1 = PALETTE[idx];
  const c2 = PALETTE[idx + 1];

  const r = Math.round(c1[0] + (c2[0] - c1[0]) * t);
  const g = Math.round(c1[1] + (c2[1] - c1[1]) * t);
  const b = Math.round(c1[2] + (c2[2] - c1[2]) * t);
  const a = alphaOverride ?? Math.round(145 + pos * 75);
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
