'use client';

import React, { useEffect } from 'react';
import { useClimateData } from '@/context/ClimateDataContext';
import { isCubeProjection } from '@/lib/ensembleLabel';

interface SourcesSheetProps {
  open: boolean;
  onClose: () => void;
  targetCity: string | null;
  onDownloadPdf?: (() => void) | null;
}

export function SourcesSheet({ open, onClose, targetCity, onDownloadPdf }: SourcesSheetProps) {
  const { primaryData } = useClimateData();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const proj = primaryData?.projections?.find((p) => p.year === 2050) ?? primaryData?.projections?.[0] ?? null;
  const isCube = isCubeProjection(proj);
  const nModels = proj?.ensemble_size ?? proj?.n_models ?? (isCube ? 12 : 7);
  const ensTotal = proj?.ensemble_total ?? nModels;
  const baseLineage = String(primaryData?.metadata?.data_lineage ?? '');
  const baseIsFallback = baseLineage.includes('nasa') || baseLineage.includes('fallback');
  const ssp = primaryData?.ssp ?? 'SSP2-4.5';
  const ucdbId = (primaryData as { urban_profile?: { ucdb_id?: string | number } } | null)?.urban_profile?.ucdb_id;
  const coords =
    primaryData?.lat != null && primaryData?.lng != null
      ? `${primaryData.lat.toFixed(4)}, ${primaryData.lng.toFixed(4)}`
      : '—';

  const elevSourceRaw = String(
    (primaryData as { resolvedLocation?: { elevation_source?: string } } | null)?.resolvedLocation?.elevation_source ?? '',
  ).toLowerCase();
  const elevIsFallback = elevSourceRaw.includes('opentopodata') || elevSourceRaw.includes('srtm');
  const elevLabel = elevIsFallback
    ? 'SRTM30m (via OpenTopoData fallback)'
    : elevSourceRaw.includes('open_meteo') || elevSourceRaw.includes('copernicus') || elevSourceRaw.includes('dem')
      ? 'Copernicus DEM GLO-90 (via Open-Meteo)'
      : 'Copernicus DEM GLO-90 (via Open-Meteo)';
  const elevRes = elevIsFallback ? '30 m' : '90 m';

  const rows = [
    {
      layer: 'Baseline climate',
      source: baseIsFallback
        ? 'NASA POWER MERRA-2'
        : 'ERA5 reanalysis (2011–2020 baseline; 1995–2024 decades)',
      resolution: baseIsFallback ? '0.5° × 0.625°' : '0.25° (~25–28 km)',
      mode: baseIsFallback ? 'Fallback' : isCube ? 'Offline cube' : 'Live API',
    },
    {
      layer: 'Projections',
      source: isCube
        ? `NEX-GDDP-CMIP6 v2.0 (${nModels}/${ensTotal} models, native ${ssp}; 9-yr windows)`
        : `CMIP6 HighResMIP (${nModels}/${ensTotal} models; live fallback)`,
      resolution: '0.25° (~25–28 km)',
      mode: isCube ? 'Offline cube' : 'Fallback',
    },
    {
      layer: 'Elevation',
      source: elevLabel,
      resolution: elevRes,
      mode: elevIsFallback ? 'Fallback' : 'Cached DEM',
    },
    {
      layer: 'Land cover / LST',
      source: 'GHS-UCDB R2024A + ESA WorldCover 2021 v200; optional Landsat 8/9 C2 L2',
      resolution: '10 m / 100 m (H3 r7–r9)',
      mode: 'Offline + R2',
    },
    {
      layer: 'Socioeconomics',
      source: 'GHS-UCDB R2024A, World Bank WDI / ILOSTAT / ICP PPP, IEA / Pavanello (2021)',
      resolution: 'Urban / National',
      mode: 'Offline vault',
    },
    {
      layer: 'Narrative brief',
      source: 'Gemini / Groq / Rule-based (bound to compute payload)',
      resolution: 'City synthesis',
      mode: 'Cached / Det.',
    },
  ];

  return (
    <div
      className="fixed inset-0 z-[120] flex justify-end bg-black/50"
      role="dialog"
      aria-modal="true"
      aria-label="Model basis and data provenance"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[540px] h-full bg-[#0D1117] border-l border-[#272c35] overflow-y-auto flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-[#272c35] flex items-start justify-between gap-3">
          <div>
            <h2 className="font-serif text-[16px] font-semibold text-[#F3F6FA] leading-tight">
              Model basis and data provenance
            </h2>
            <p className="font-mono tabular-nums text-[11px] text-[#8B95A5] mt-1">
              {ucdbId != null ? `UCDB ${ucdbId}` : 'Off-grid'} · {targetCity ?? '—'} · {coords} · {ssp} ·{' '}
              {isCube ? 'Cube v2.0' : 'HighResMIP'} · {nModels}/{ensTotal} models
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close sources sheet"
            className="px-2 py-1 text-[11px] font-mono text-[#9AA5B4] hover:text-white border border-[#272c35] rounded-[2px] cursor-pointer"
          >
            Esc
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-[#272c35] bg-[#11161E]">
                <th className="px-4 py-2 font-mono text-[10px] font-medium uppercase tracking-wider text-[#8B95A5]">
                  Layer
                </th>
                <th className="px-4 py-2 font-mono text-[10px] font-medium uppercase tracking-wider text-[#8B95A5]">
                  Source used in this run
                </th>
                <th className="px-4 py-2 font-mono text-[10px] font-medium uppercase tracking-wider text-[#8B95A5]">
                  Resolution
                </th>
                <th className="px-4 py-2 font-mono text-[10px] font-medium uppercase tracking-wider text-[#8B95A5]">
                  Mode
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1f2630]">
              {rows.map((r) => (
                <tr key={r.layer}>
                  <td className="px-4 py-2.5 text-[12px] text-[#E2E8F0] align-top whitespace-nowrap">
                    {r.layer}
                  </td>
                  <td className="px-4 py-2.5 text-[12px] text-[#9AA5B4] align-top leading-snug">
                    {r.source}
                  </td>
                  <td className="px-4 py-2.5 font-mono tabular-nums text-[11px] text-[#CBD5E1] align-top whitespace-nowrap">
                    {r.resolution}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px] text-[#9AA5B4] align-top whitespace-nowrap">
                    {r.mode}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="px-5 py-3.5 border-t border-[#272c35] text-[12px] text-[#9AA5B4] leading-relaxed">
          <span className="font-semibold text-[#CBD5E1]">Not covered in this assessment:</span>{' '}
          Coastal storm surge, flood-depth inundation modelling (Rx1day shown as rainfall context only),
          indoor cooling and AC adoption dynamics, insured physical asset losses and bankable capex
          underwriting (Table 11 is illustrative only), and climate forcing finer than ~25 km.
        </div>

        <div className="mt-auto px-5 py-3.5 border-t border-[#272c35] bg-[#090D12] flex items-center justify-between gap-3">
          <span className="font-mono tabular-nums text-[10.5px] text-[#64748B]">
            {isCube
              ? 'NEX-GDDP-CMIP6 v2.0 (CC0-1.0 · 11,117 cities) · 9-year windows: 2026–2034, 2036–2044, 2046–2054'
              : 'CMIP6 HighResMIP live fallback (Open-Meteo NC tier)'}
          </span>
          {onDownloadPdf && (
            <button
              type="button"
              onClick={() => {
                onClose();
                onDownloadPdf();
              }}
              className="px-2.5 py-1 text-[11px] font-mono text-[#E2E8F0] hover:text-white border border-[#272c35] rounded-[2px] whitespace-nowrap cursor-pointer"
            >
              Export PDF
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
