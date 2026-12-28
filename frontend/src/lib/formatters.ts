/**
 * lib/formatters.ts — Pure, DOM-free formatting & adaptation copy helpers shared
 * by Dashboard, Deep Dive, Compare, and the 12-page PDF Risk Dossier.
 */

/**
 * Format economic loss with assumed sensitivity band (±8%).
 * Uses 2 decimals for $B and $M so bands like $2.12M ±8% render "$1.95M – $2.29M"
 * instead of collapsing to "$2M – $2M", and guards $K bands against identical strings.
 */
export function formatEconomicRange(usd: number): string {
  const low = usd * 0.92;
  const high = usd * 1.08;
  const fmt = (v: number, kDecimals = 0) => {
    if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
    if (v >= 1e6) return `$${(v / 1e6).toFixed(2)}M`;
    if (v >= 1e3) return `$${(v / 1e3).toFixed(kDecimals)}K`;
    if (v > 0) return `$${Math.round(v).toLocaleString('en-US')}`;
    return '$0';
  };
  let loStr = fmt(low, 0);
  let hiStr = fmt(high, 0);
  if (usd > 0 && loStr === hiStr && high < 1e6) {
    loStr = fmt(low, 1);
    hiStr = fmt(high, 1);
    if (loStr === hiStr) {
      loStr = `$${Math.round(low).toLocaleString('en-US')}`;
      hiStr = `$${Math.round(high).toLocaleString('en-US')}`;
    }
  }
  return `${loStr} – ${hiStr}`;
}

export function formatAdaptationReason(
  reason?: string | null,
  waterStressScore?: number | null,
  waterStressStatus?: string | null,
): string | null {
  if (!reason) return null;
  const isUnknownWs = waterStressStatus === 'unknown' || waterStressScore == null;
  if (!isUnknownWs) {
    if (waterStressScore >= 4.0) {
      return reason.replace(/\b(water stress is)\s+high\s*(\()/gi, '$1 extremely high $2');
    }
    return reason;
  }
  // Defensively remove any legacy "1.5/5" placeholder text coming from older cached parquet rows
  // and emit clean natural prose when Aqueduct 4.0 coverage is unavailable.
  return reason
    .replace(
      /Tree canopy\s*\(([^)]+)\)\s*and\s*(?:baseline\s+)?(?:manageable\s+)?(?:water stress|Aqueduct 4\.0 water-stress coverage).*?\bare\s+relatively\s+balanced\./gi,
      'Tree canopy is $1 (Aqueduct 4.0 water-stress coverage unavailable).',
    )
    .replace(
      /\b(?:while|and)\s+(?:baseline\s+)?(?:manageable\s+)?water stress\s+is\s+(?:manageable\s+)?\(?\s*1\.5\/5\s*\)?/gi,
      '; Aqueduct 4.0 water-stress coverage is unavailable for this area',
    )
    .replace(
      /\b(?:with|and)\s+manageable water stress\s*\(\s*1\.5\/5\s*\)/gi,
      '— Aqueduct 4.0 water-stress coverage is unavailable for this area',
    )
    .replace(
      /\bwater stress\s*\(\s*1\.5\/5\s*\)/gi,
      'Aqueduct 4.0 water-stress coverage (unavailable)',
    )
    .replace(/\s*\(\s*1\.5\/5\s*\)/g, '')
    .replace(/\s+([,.;])/g, '$1')
    .replace(/;\s*;/g, ';')
    .trim();
}

export function getCanopyCapCopy(
  maxCanopyCap: number,
  urbanProfile?: {
    water_stress_status?: string | null;
    water_stress_score?: number | null;
    canopy_water_warning?: boolean | null;
  } | null,
): {
  badgeSuffix: string;
  helperText: string | null;
  helperTone: 'warn' | 'muted' | null;
} {
  const isClassDefault = [10, 15, 30].includes(maxCanopyCap);
  const badgeSuffix = isClassDefault ? ' · class default' : ' · open land';
  if (urbanProfile?.canopy_water_warning) {
    return {
      badgeSuffix,
      helperText: 'Water-stress constraint: high-irrigation canopy expansion limited.',
      helperTone: 'warn',
    };
  }
  const isUnknownWs =
    Boolean(urbanProfile) &&
    (urbanProfile?.water_stress_status === 'unknown' || urbanProfile?.water_stress_score == null);
  if (isUnknownWs) {
    return {
      badgeSuffix,
      helperText: isClassDefault
        ? 'Unknown / No Aqueduct Coverage — using climate-class canopy default.'
        : 'Unknown / No Aqueduct Coverage — canopy cap reflects open land only.',
      helperTone: 'muted',
    };
  }
  return { badgeSuffix, helperText: null, helperTone: null };
}
