/**
 * lib/urlState.ts — Single shared URL query parameter serializer/deserializer
 * for Dashboard, Deep Dive, Compare, and Methodology.
 *
 * Keys: city, lat, lng, year, ssp, canopy, albedo, tab, compare
 */

export type DashboardTab = 'Dashboard' | 'Deep Dive' | 'Compare' | 'Methodology';

export const DASHBOARD_TABS: readonly DashboardTab[] = [
  'Dashboard',
  'Deep Dive',
  'Compare',
  'Methodology',
] as const;

export interface DashboardUrlState {
  city?: string | null;
  lat?: number | null;
  lng?: number | null;
  year?: string | number | null;
  ssp?: string | null;
  canopy?: number | null;
  albedo?: number | null;
  tab?: DashboardTab | null;
  compare?: string | null;
}

const VALID_SSPS = new Set(['SSP2-4.5', 'SSP5-8.5']);
const VALID_YEARS = new Set(['2030', '2040', '2050']);

export function normalizeTabParam(raw: string | null | undefined): DashboardTab | null {
  if (!raw) return null;
  const trimmed = raw.trim().toLowerCase();
  for (const tab of DASHBOARD_TABS) {
    if (tab.toLowerCase() === trimmed) return tab;
  }
  if (trimmed === 'deep-dive' || trimmed === 'research') return 'Deep Dive';
  return null;
}

export function parseDashboardUrlState(search: string | URLSearchParams): DashboardUrlState {
  const params =
    typeof search === 'string'
      ? new URLSearchParams(search.startsWith('?') ? search.slice(1) : search)
      : search;

  const cityRaw = params.get('city')?.trim() || null;
  const latRaw = params.get('lat');
  const lngRaw = params.get('lng');
  const latParsed = latRaw != null && latRaw !== '' ? Number(latRaw) : NaN;
  const lngParsed = lngRaw != null && lngRaw !== '' ? Number(lngRaw) : NaN;

  const yearRaw = params.get('year')?.trim() || null;
  const year = yearRaw && VALID_YEARS.has(yearRaw) ? yearRaw : null;

  const sspRaw = params.get('ssp')?.trim() || null;
  const ssp = sspRaw && VALID_SSPS.has(sspRaw) ? sspRaw : null;

  const canopyRaw = params.get('canopy');
  const canopyParsed = canopyRaw != null && canopyRaw !== '' ? Number.parseInt(canopyRaw, 10) : NaN;
  const canopy =
    Number.isFinite(canopyParsed) && canopyParsed >= 0
      ? Math.min(50, canopyParsed)
      : null;

  // Accept canonical `albedo` and legacy `coolRoof` from older exported PDFs/links
  const albedoRaw = params.get('albedo') ?? params.get('coolRoof');
  const albedoParsed = albedoRaw != null && albedoRaw !== '' ? Number.parseInt(albedoRaw, 10) : NaN;
  const albedo =
    Number.isFinite(albedoParsed) && albedoParsed >= 0
      ? Math.min(100, albedoParsed)
      : null;

  const tab = normalizeTabParam(params.get('tab'));
  const compare = params.get('compare')?.trim() || null;

  return {
    city: cityRaw,
    lat: Number.isFinite(latParsed) && Math.abs(latParsed) <= 90 ? latParsed : null,
    lng: Number.isFinite(lngParsed) && Math.abs(lngParsed) <= 180 ? lngParsed : null,
    year,
    ssp,
    canopy,
    albedo,
    tab,
    compare,
  };
}

export function serializeDashboardUrlParams(
  baseSearch: string | URLSearchParams,
  patch: DashboardUrlState,
): URLSearchParams {
  const params =
    typeof baseSearch === 'string'
      ? new URLSearchParams(baseSearch.startsWith('?') ? baseSearch.slice(1) : baseSearch)
      : new URLSearchParams(baseSearch.toString());

  if (patch.city !== undefined) {
    if (patch.city && patch.city.trim()) params.set('city', patch.city.trim());
    else params.delete('city');
  }

  if (patch.lat !== undefined) {
    if (typeof patch.lat === 'number' && Number.isFinite(patch.lat) && patch.lat !== 0) {
      params.set('lat', patch.lat.toFixed(4));
    } else if (patch.lat === null) {
      params.delete('lat');
    }
  }

  if (patch.lng !== undefined) {
    if (typeof patch.lng === 'number' && Number.isFinite(patch.lng) && patch.lng !== 0) {
      params.set('lng', patch.lng.toFixed(4));
    } else if (patch.lng === null) {
      params.delete('lng');
    }
  }

  if (patch.year !== undefined) {
    const yrStr = patch.year != null ? String(patch.year).trim() : '';
    if (yrStr && VALID_YEARS.has(yrStr)) params.set('year', yrStr);
    else if (patch.year === null) params.delete('year');
  }

  if (patch.ssp !== undefined) {
    if (patch.ssp && VALID_SSPS.has(patch.ssp)) params.set('ssp', patch.ssp);
    else if (patch.ssp === null) params.delete('ssp');
  }

  if (patch.canopy !== undefined) {
    if (typeof patch.canopy === 'number' && Number.isFinite(patch.canopy) && patch.canopy > 0) {
      params.set('canopy', String(Math.round(Math.min(50, patch.canopy))));
    } else {
      params.delete('canopy');
    }
  }

  if (patch.albedo !== undefined) {
    if (typeof patch.albedo === 'number' && Number.isFinite(patch.albedo) && patch.albedo > 0) {
      params.set('albedo', String(Math.round(Math.min(100, patch.albedo))));
    } else {
      params.delete('albedo');
    }
  }

  if (patch.tab !== undefined) {
    if (patch.tab && DASHBOARD_TABS.includes(patch.tab)) {
      params.set('tab', patch.tab);
    } else if (patch.tab === null) {
      params.delete('tab');
    }
  }

  if (patch.compare !== undefined) {
    if (patch.compare && patch.compare.trim()) params.set('compare', patch.compare.trim());
    else params.delete('compare');
  }

  return params;
}

export function mergeDashboardUrlInPlace(patch: DashboardUrlState): void {
  if (typeof window === 'undefined') return;
  const next = serializeDashboardUrlParams(window.location.search, patch);
  const qs = next.toString();
  window.history.replaceState(null, '', qs ? `${window.location.pathname}?${qs}` : window.location.pathname);
}
