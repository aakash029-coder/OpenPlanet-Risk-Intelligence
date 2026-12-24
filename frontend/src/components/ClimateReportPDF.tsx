/**
 * ClimateReportPDF.tsx
 * Client-side 12-page A4 OpenPlanet City Climate Risk Dossier built with
 * @react-pdf/renderer (vector charts + 2× MapLibre H3 thermal map capture +
 * vector QR code). Dynamically imported on click so @react-pdf stays out of the
 * initial Dashboard bundle.
 */

import type { DocumentProps } from '@react-pdf/renderer';
import { pdf } from '@react-pdf/renderer';
import type React from 'react';

import { type ReportModel } from '@/lib/reportData';
import { ClimateReport, type ReportExtras } from './pdf/Sections';

export type { ReportExtras };
export { ClimateReport };

export function buildReportFilename(m: ReportModel): string {
  const safeCity = m.shortCityName.replace(/[^a-z0-9]+/gi, '_').replace(/^_+|_+$/g, '') || 'City';
  const idTag = m.iso3 ? `${m.iso3}_` : m.ucdbId ? `UCDB${m.ucdbId}_` : '';
  const adaptTag = m.isAdapted
    ? `Adapted_C${m.activeCanopyPct}_A${m.activeAlbedoPct}`
    : 'Baseline';
  const sspTag = m.ssp.replace(/[^0-9A-Za-z.-]/g, '');
  return `OpenPlanet_Dossier_${idTag}${safeCity}_${sspTag}_${m.focusYear}_${adaptTag}.pdf`;
}

export async function downloadClimateReport(
  m: ReportModel,
  mapImage?: string | null,
  extras?: ReportExtras,
): Promise<void> {
  const doc = ClimateReport({ m, mapImage, extras }) as React.ReactElement<DocumentProps>;
  const blob = await pdf(doc).toBlob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = buildReportFilename(m);
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
