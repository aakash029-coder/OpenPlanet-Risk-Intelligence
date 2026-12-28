/**
 * lib/exportOpenData.ts — Non-proprietary open climate data formatters (JSON, CSV, RFC 7946 GeoJSON).
 *
 * Enables researchers, journalists, and municipal planners to extract raw and
 * adaptation-adjusted climate outputs without proprietary lock-in (DPGA Indicator 5).
 */

import { cellToBoundary, getResolution } from 'h3-js';
import type { H3Datum } from '@/components/map/hexLayer';

export interface ExportOpenDataPayload {
  city: string;
  iso3?: string | null;
  ucdb_id?: number | string | null;
  export_slug?: string | null;
  cmip6_source?: string | null;
  ensemble_size?: number | null;
  lat: number;
  lng: number;
  year: number;
  ssp: string;
  adaptation: {
    canopy_pct: number;
    cool_roof_pct: number;
  };
  metrics: {
    peak_txx_c: number | null;
    heatwave_days: number | null;
    wbt_max_c: number | null;
    attributable_deaths: number | null;
    economic_decay_usd: number | null;
    deaths_low?: number | null;
    deaths_high?: number | null;
    econ_loss_low?: number | null;
    econ_loss_high?: number | null;
    txx_low?: number | null;
    txx_high?: number | null;
    loss_label?: string | null;
    loss_scope?: string | null;
    baseline?: Record<string, unknown> | null;
    mitigated?: {
      cooling_c?: number;
      peak_txx_c?: number | null;
      heatwave_days?: number | null;
      wbt_max_c?: number | null;
      attributable_deaths?: number | null;
      saved_deaths?: number | null;
      economic_decay_usd?: number | null;
      saved_loss_usd?: number | null;
    } | null;
  };
  historicalEras?: Record<string, unknown> | null;
  climateIntelligence?: Record<string, unknown> | null;
  climate_intelligence?: Record<string, unknown> | null;
  confidence?: { tier?: string; label?: string; uncertainty_note?: string } | null;
  auditTrail?: Record<string, unknown> | null;
  hexes: H3Datum[];
}

export function sanitizeFilenameSlug(name: string): string {
  const slug = name
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return slug || 'location';
}

export function buildExportFilename(
  city: string,
  year: number,
  ssp: string,
  ext: 'json' | 'csv' | 'geojson',
  disambig?: { iso3?: string | null; ucdb_id?: number | string | null; export_slug?: string | null },
): string {
  const sspSlug = sanitizeFilenameSlug(ssp);
  if (disambig?.export_slug) {
    return `openplanet-${sanitizeFilenameSlug(disambig.export_slug)}-${year}-${sspSlug}.${ext}`;
  }
  const citySlug = sanitizeFilenameSlug(city);
  const parts = [citySlug];
  if (disambig?.iso3) parts.push(sanitizeFilenameSlug(disambig.iso3));
  if (disambig?.ucdb_id != null && String(disambig.ucdb_id).trim() !== '') {
    parts.push(sanitizeFilenameSlug(String(disambig.ucdb_id)));
  }
  return `openplanet-${parts.join('-')}-${year}-${sspSlug}.${ext}`;
}

function escapeCsvCell(value: unknown): string {
  if (value === null || value === undefined) return '';
  const str = String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

function closeRingIfNeeded(ring: number[][]): number[][] {
  if (ring.length === 0) return ring;
  const first = ring[0];
  const last = ring[ring.length - 1];
  if (first[0] === last[0] && first[1] === last[1]) return ring;
  return [...ring, [first[0], first[1]]];
}

const EXPORT_LICENSE_LABEL =
  'MIT (code) / Non-Commercial Research Only (upstream WHO GHO CC BY-NC-SA 3.0 IGO & Open-Meteo free tier; see DATA_LICENSE.md & /terms)';
const EXPORT_LICENSE_LABEL_CUBE =
  'MIT (code) / CC0-1.0 (NEX-GDDP-CMIP6 v2.0) / Non-Commercial Research Only (WHO GHO CC BY-NC-SA 3.0 IGO; Open-Meteo free tier fallback-only; see DATA_LICENSE.md & /terms)';

function safeCsvNumber(value: unknown): string | number {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : '';
  }
  return '';
}

function buildShareDeepLink(payload: ExportOpenDataPayload): string {
  const params = new URLSearchParams({
    city: payload.city,
    lat: payload.lat.toFixed(4),
    lng: payload.lng.toFixed(4),
    year: String(payload.year),
    ssp: payload.ssp,
    canopy: String(payload.adaptation.canopy_pct),
    albedo: String(payload.adaptation.cool_roof_pct),
  });
  return `https://openplanetrisk.com/dashboard?${params.toString()}`;
}

export function buildExportJson(payload: ExportOpenDataPayload): string {
  const isCube = String(payload.cmip6_source ?? '').startsWith('openplanet_cube_');
  const nModels = payload.ensemble_size ?? (isCube ? 12 : 7);
  const climateAttrib = isCube
    ? `${nModels}-model NEX-GDDP-CMIP6 v2.0 (CC0-1.0)`
    : '7-model CMIP6 HighResMIP ensemble';
  const licenseLabel = isCube ? EXPORT_LICENSE_LABEL_CUBE : EXPORT_LICENSE_LABEL;
  const doc = {
    schema: 'openplanet-climate-export/v1',
    license: licenseLabel,
    license_notes: isCube
      ? 'OpenPlanet code: MIT. NEX-GDDP-CMIP6 v2.0: CC0-1.0. Copernicus ERA5. GHS-UCDB/WDI/Aqueduct/WorldCover: CC BY 4.0. WHO GHO: CC BY-NC-SA 3.0 IGO. Open-Meteo free tier is fallback-only (>25 km, >2050, or SSP1-2.6). OpenStreetMap-derived boundaries: ODbL 1.0.'
      : 'OpenPlanet code: MIT. Exported outputs contain upstream data restricted to non-commercial research use (WHO GHO CC BY-NC-SA 3.0 IGO, Open-Meteo free tier). OpenStreetMap-derived boundaries: ODbL 1.0. Commercial use requires direct upstream commercial licensing.',
    attribution: `OpenPlanet Risk Intelligence (Copernicus ERA5, ${climateAttrib}, ESA WorldCover 10 m 2021 v200, OpenStreetMap ODbL, Uber H3)`,
    share_url: buildShareDeepLink(payload),
    coordinate_reference_system: 'WGS84 (EPSG:4326)',
    exported_at: new Date().toISOString(),
    location: {
      city: payload.city,
      lat: Number(payload.lat.toFixed(6)),
      lng: Number(payload.lng.toFixed(6)),
    },
    parameters: {
      target_year: payload.year,
      emission_scenario: payload.ssp,
      adaptation: {
        canopy_pct: payload.adaptation.canopy_pct,
        albedo_pct: payload.adaptation.cool_roof_pct,
        cool_roof_pct: payload.adaptation.cool_roof_pct,
      },
    },
    climateIntelligence: payload.climateIntelligence ?? null,
    confidence: payload.confidence ?? null,
    metrics: payload.metrics,
    historicalEras: payload.historicalEras ?? null,
    auditTrail: payload.auditTrail ?? null,
    hexCells: payload.hexes.map((h) => ({
      hex_id: h.hex,
      temp_c: Number(h.temp_c.toFixed(2)),
      risk_weight: Number(h.risk.toFixed(4)),
    })),
  };
  return JSON.stringify(doc, null, 2);
}

function resolveH3Resolution(hexId: string): number {
  try {
    return getResolution(hexId);
  } catch {
    if (hexId.length === 15) {
      const parsed = parseInt(hexId[1], 16);
      if (Number.isFinite(parsed)) return parsed;
    }
    return 9;
  }
}

function resolveKoppenCode(
  ci?: Record<string, unknown> | null,
  ciSnake?: Record<string, unknown> | null,
): string | null {
  const src = ci ?? ciSnake;
  if (!src) return null;
  if (typeof src.koppen_class === 'string' && src.koppen_class) return src.koppen_class;
  if (typeof src.koppen_code === 'string' && src.koppen_code) return src.koppen_code;
  return null;
}

export function buildExportCsv(payload: ExportOpenDataPayload): string {
  const koppen =
    resolveKoppenCode(payload.climateIntelligence, payload.climate_intelligence) ?? '';
  const headers = [
    'record_type',
    'city',
    'lat',
    'lng',
    'year',
    'ssp',
    'koppen_code',
    'canopy_pct',
    'cool_roof_pct',
    'hex_id',
    'metric_name',
    'value',
    'unit',
    'notes',
  ];

  const baseCols = [
    payload.city,
    payload.lat.toFixed(6),
    payload.lng.toFixed(6),
    payload.year,
    payload.ssp,
    koppen,
    payload.adaptation.canopy_pct,
    payload.adaptation.cool_roof_pct,
  ];

  const isCube = String(payload.cmip6_source ?? '').startsWith('openplanet_cube_');
  const nModels = payload.ensemble_size ?? (isCube ? 12 : 7);
  const climateCsvTag = isCube ? `${nModels}-model NEX-GDDP-CMIP6 v2.0 (CC0-1.0)` : '7-model CMIP6 HighResMIP';
  const spreadCsvTag = isCube ? `CMIP6 ${nModels}-model NEX-GDDP v2.0` : 'CMIP6 7-model';
  const licenseLabel = isCube ? EXPORT_LICENSE_LABEL_CUBE : EXPORT_LICENSE_LABEL;
  const confTier = payload.confidence?.tier ?? 'MODERATE';
  const rows: string[] = [
    headers.join(','),
    [
      'metadata',
      ...baseCols,
      '',
      'export_metadata',
      licenseLabel,
      'license',
      `license=${licenseLabel}; crs=WGS84; confidence_tier=${confTier}; share_url=${buildShareDeepLink(payload)}; sources=Copernicus ERA5, ${climateCsvTag}, ESA WorldCover 10 m, WHO GHO, GHS-UCDB R2024A, Uber H3, OpenStreetMap ODbL`,
    ]
      .map(escapeCsvCell)
      .join(','),
  ];
  const metricEntries: Array<[string, number | null | undefined, string, string]> = [
    ['peak_txx_c', payload.metrics.peak_txx_c, 'degC', 'Active annual maximum temperature projection'],
    ['txx_p10_c', payload.metrics.txx_low, 'degC', `${spreadCsvTag} P10 lower bound`],
    ['txx_p90_c', payload.metrics.txx_high, 'degC', `${spreadCsvTag} P90 upper bound`],
    ['heatwave_days', payload.metrics.heatwave_days, 'days/yr', 'Active projected extreme heat days'],
    ['wbt_max_c', payload.metrics.wbt_max_c, 'degC', 'Active maximum wet-bulb temperature'],
    ['attributable_deaths', payload.metrics.attributable_deaths, 'deaths/yr', 'Gasparrini (2017) LOOCV-calibrated exposure-response model'],
    ['deaths_p10', payload.metrics.deaths_low, 'deaths/yr', `${spreadCsvTag} P10 lower bound`],
    ['deaths_p90', payload.metrics.deaths_high, 'deaths/yr', `${spreadCsvTag} P90 upper bound`],
    ['economic_decay_usd', payload.metrics.economic_decay_usd, 'USD/yr', payload.metrics.loss_scope || payload.metrics.loss_label || 'Macroeconomic + labor heat impact'],
    ['econ_loss_p10_usd', payload.metrics.econ_loss_low, 'USD/yr', `${spreadCsvTag} P10 lower bound`],
    ['econ_loss_p90_usd', payload.metrics.econ_loss_high, 'USD/yr', `${spreadCsvTag} P90 upper bound`],
  ];

  if (payload.metrics.mitigated) {
    const m = payload.metrics.mitigated;
    metricEntries.push(
      ['cooling_c', m.cooling_c ?? null, 'degC', 'Active canopy + albedo dry-bulb cooling'],
      ['mitigated_deaths', m.attributable_deaths ?? null, 'deaths/yr', 'Mitigated heat-attributable deaths'],
      ['saved_deaths', m.saved_deaths ?? null, 'deaths/yr', 'Baseline minus mitigated deaths/yr'],
      ['mitigated_economic_loss_usd', m.economic_decay_usd ?? null, 'USD/yr', 'Mitigated direct labor & macro loss'],
      ['saved_economic_loss_usd', m.saved_loss_usd ?? null, 'USD/yr', 'Baseline minus mitigated direct loss/yr'],
    );
  }

  for (const [name, val, unit, notes] of metricEntries) {
    rows.push(
      ['summary', ...baseCols, '', name, safeCsvNumber(val), unit, notes]
        .map(escapeCsvCell)
        .join(','),
    );
  }

  for (const h of payload.hexes) {
    rows.push(
      [
        'hex_cell',
        ...baseCols,
        h.hex,
        'hex_peak_txx_c',
        safeCsvNumber(Number(h.temp_c.toFixed(2))),
        'degC',
        `risk_weight=${Number.isFinite(h.risk) ? Number(h.risk.toFixed(4)) : 0}`,
      ]
        .map(escapeCsvCell)
        .join(','),
    );
  }

  return `${rows.join('\n')}\n`;
}

export function buildExportGeoJson(payload: ExportOpenDataPayload): string {
  const koppen = resolveKoppenCode(payload.climateIntelligence, payload.climate_intelligence);

  const features = payload.hexes.flatMap((h) => {
    try {
      const boundary = cellToBoundary(h.hex, true);
      const ring = closeRingIfNeeded(boundary);
      return [
        {
          type: 'Feature' as const,
          id: h.hex,
          geometry: {
            type: 'Polygon' as const,
            coordinates: [ring],
          },
          properties: {
            hex_id: h.hex,
            h3_resolution: resolveH3Resolution(h.hex),
            temp_c: Number(h.temp_c.toFixed(2)),
            risk_weight: Number(h.risk.toFixed(4)),
            city: payload.city,
            year: payload.year,
            ssp: payload.ssp,
            koppen_code: koppen,
            canopy_pct: payload.adaptation.canopy_pct,
            cool_roof_pct: payload.adaptation.cool_roof_pct,
          },
        },
      ];
    } catch {
      return [];
    }
  });

  if (features.length === 0) {
    return JSON.stringify(
      {
        type: 'FeatureCollection',
        name: buildExportFilename(payload.city, payload.year, payload.ssp, 'geojson', {
          iso3: payload.iso3,
          ucdb_id: payload.ucdb_id,
          export_slug: payload.export_slug,
        }),
        features: [
          {
            type: 'Feature',
            id: sanitizeFilenameSlug(payload.city),
            geometry: {
              type: 'Point',
              coordinates: [Number(payload.lng.toFixed(6)), Number(payload.lat.toFixed(6))],
            },
            properties: {
              city: payload.city,
              year: payload.year,
              ssp: payload.ssp,
              koppen_code: koppen,
              peak_txx_c: payload.metrics.peak_txx_c,
              heatwave_days: payload.metrics.heatwave_days,
              attributable_deaths: payload.metrics.attributable_deaths,
              economic_decay_usd: payload.metrics.economic_decay_usd,
            },
          },
        ],
      },
      null,
      2,
    );
  }

  const isCube = String(payload.cmip6_source ?? '').startsWith('openplanet_cube_');
  const nModels = payload.ensemble_size ?? (isCube ? 12 : 7);
  const licenseLabel = isCube ? EXPORT_LICENSE_LABEL_CUBE : EXPORT_LICENSE_LABEL;
  const geoAttribution = isCube
    ? `OpenPlanet Risk Intelligence · Copernicus ERA5 · ${nModels}-model NEX-GDDP-CMIP6 v2.0 (CC0-1.0) · ESA WorldCover 10 m · WHO GHO (CC BY-NC-SA 3.0 IGO) · Open-Meteo free tier (fallback-only) · Uber H3 · OpenStreetMap ODbL`
    : 'OpenPlanet Risk Intelligence · Copernicus ERA5 · CMIP6 WCRP · WHO GHO (CC BY-NC-SA 3.0 IGO) · Open-Meteo free tier (non-commercial) · Uber H3 · OpenStreetMap ODbL';
  return JSON.stringify(
    {
      type: 'FeatureCollection',
      name: buildExportFilename(payload.city, payload.year, payload.ssp, 'geojson', {
        iso3: payload.iso3,
        ucdb_id: payload.ucdb_id,
        export_slug: payload.export_slug,
      }),
      metadata: {
        license: licenseLabel,
        crs: 'WGS84 (EPSG:4326)',
        confidence_tier: payload.confidence?.tier ?? 'MODERATE',
        attribution: geoAttribution,
      },
      features,
    },
    null,
    2,
  );
}

export function triggerFileDownload(content: string, filename: string, mimeType: string): void {
  if (typeof window === 'undefined' || typeof document === 'undefined') return;
  const finalContent =
    mimeType.includes('csv') && !content.startsWith('\uFEFF') ? `\uFEFF${content}` : content;
  const blob = new Blob([finalContent], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
