/**
 * styles/tokens.ts — Single typed source of truth for the OpenPlanet design system.
 *
 * Why this file exists:
 *   The codebase had two divergent color stories — the CSS custom properties in
 *   globals.css (`var(--canvas)` …, used at runtime by most components) and the
 *   Tailwind `colors` map (used by `bg-*` / `text-*` utilities). They disagreed
 *   (e.g. canvas #050608 vs #08080A; muted #8C8C96 vs #52525B, the latter failing
 *   WCAG AA). This module codifies the CANONICAL values — the ones actually
 *   rendered via the CSS variables — so new code references one place.
 *
 * Usage:
 *   - Prefer the existing CSS variables in JSX (`style={{ color: 'var(--text)' }}`
 *     or Tailwind arbitrary `text-[color:var(--text)]`) for surfaces/text.
 *   - Import these tokens in TS where you need the literal value (charts, map
 *     layers, canvas, PDF) so MapLibre/Recharts/react-pdf share the palette.
 *
 * The palette, type roles, and motion intent are preserved from the current
 * design — this only systematizes them; it does not introduce a new look.
 */

/** Canonical surface + text + accent colors (mirror of globals.css `:root`). */
export const color = {
  // Background scale — cohesive NASA/institutional dark surfaces
  canvas: "#07090D",
  panel: "#0D1117",
  raised: "#131922",
  raisedHover: "#19212D",

  // Rules / borders
  hairline: "rgba(255, 255, 255, 0.08)",
  hairlineStrong: "rgba(255, 255, 255, 0.16)",

  // Text scale
  text: "#F3F6FA",
  textSecondary: "#9AA5B4",
  muted: "#6B7686",

  // Semantic accents
  copper: "#E89B3C",
  reference: "#4B9CD3",
  positive: "#34B37E",
} as const;

/**
 * Heat / risk ramp — perceptually ordered (low → critical). Used for the map
 * legend and any risk-encoded value. Index 1..5 matches `--heat-1..5`.
 */
export const heat = {
  1: "#4B9CD3", // cool / oceanic
  2: "#E89B3C", // thermal amber
  3: "#D97724", // high heat
  4: "#E05252", // heat critical
  5: "#9E2A2B", // extreme oxide
} as const;

/**
 * Confidence tokens — color AND a label, so meaning is never encoded by color
 * alone (WCAG 1.4.1). Pair the dot with `.label` text in the UI.
 */
export const confidence = {
  high: { color: color.positive, label: "HIGH CONFIDENCE" },
  medium: { color: heat[2], label: "MEDIUM CONFIDENCE" },
  low: { color: heat[4], label: "LOW CONFIDENCE" },
} as const;

export type ConfidenceLevel = keyof typeof confidence;

/** Map risk-weight [0..1] → heat ramp color. Mirrors MapHelpers thresholds. */
export function riskColor(weight: number): string {
  if (!Number.isFinite(weight)) return heat[1];
  if (weight >= 0.75) return heat[4];
  if (weight >= 0.5) return heat[3];
  if (weight >= 0.3) return heat[2];
  return heat[1];
}

/** Typeface roles — IBM Plex Sans, IBM Plex Mono, Newsreader. */
export const font = {
  display: "var(--font-serif)",
  reading: "var(--font-serif)",
  sans: "var(--font-sans)",
  mono: "var(--font-mono)",
} as const;

/** Type scale (rem) with the line-height/tracking baked into Tailwind config. */
export const fontSize = {
  eye: "0.6875rem", // uppercase tracked mono labels
  prov: "0.6875rem", // provenance / captions
  data: "0.8125rem", // tabular data
  bodyUi: "0.875rem", // UI text
  bodyS: "1.0625rem", // reading prose
  h2: "1.5rem",
  h1: "2.25rem",
  metric: "clamp(1.75rem, 3vw, 2.5rem)",
  display: "clamp(2.75rem, 6vw, 4.5rem)",
} as const;

/** 4px base spacing scale. */
export const space = {
  0: "0px",
  1: "4px",
  2: "8px",
  3: "12px",
  4: "16px",
  5: "20px",
  6: "24px",
  8: "32px",
  10: "40px",
  12: "48px",
  16: "64px",
} as const;

/** Radii, borders, blur — restrained, terminal-flat. */
export const radius = { none: "0px", sm: "2px", md: "4px", lg: "8px", full: "9999px" } as const;
export const border = { hairline: "1px", strong: "1px" } as const;
export const blur = { card: "20px", panel: "32px", nav: "32px" } as const;

/** Reading measure caps so content never sprawls on wide screens (§4). */
export const measure = {
  prose: "72ch",
  panel: "420px",
  content: "1440px",
} as const;

/** Motion — one easing, three durations. Respect prefers-reduced-motion. */
export const motion = {
  easing: "cubic-bezier(0.16, 1, 0.3, 1)",
  duration: { fast: "120ms", base: "200ms", slow: "320ms" },
} as const;

/** Layout breakpoints (px) — sm mobile, md tablet, lg laptop, xl desktop. */
export const breakpoint = { sm: 360, md: 640, lg: 1024, xl: 1440 } as const;

const tokens = {
  color,
  heat,
  confidence,
  font,
  fontSize,
  space,
  radius,
  border,
  blur,
  measure,
  motion,
  breakpoint,
} as const;

export default tokens;
