'use client';

import React, { useState } from 'react';

/**
 * ExcelExport.tsx — OpenPlanet World-Tier Audit Model
 * Pure `xlsx` library — no styling dependency
 * 4 Sheets: README | Control Panel | Core Engine | Constants & Provenance
 *
 * Sheet builders are in ./export/:
 *   summarySheet.ts    → README sheet
 *   projectionSheet.ts → Control Panel sheet
 *   methodologySheet.ts → Core Engine sheet
 *   rawDataSheet.ts    → Constants & Provenance sheet
 *
 * Shared helpers (F, N, FMT, calibrateMetric, derive) are in ./export/sheetHelpers.ts
 */

import * as XLSX from 'xlsx';
import { derive } from './export/sheetHelpers';
import { buildReadme } from './export/summarySheet';
import { buildControlPanel } from './export/projectionSheet';
import { buildCoreEngine } from './export/methodologySheet';
import { buildProvenance } from './export/rawDataSheet';

// ── Types ─────────────────────────────────────────────────────────────
export interface ExcelExportData {
  city_name:           string;
  iso3?:               string | null;
  ucdb_id?:            number | string | null;
  export_slug?:        string | null;
  lat:                 number;
  lng:                 number;
  ssp:                 string;
  target_year:         number;
  era5_baseline_c:     number;
  era5_p95_c:          number;
  era5_humidity_p95:   number;
  peak_tx5d_c:         number;
  peak_txx_c?:         number;
  heatwave_days:       number;
  heatwave_days_exact?: number;
  mean_temp_c:         number;
  population:          number;
  gdp_usd:             number;
  death_rate:          number | null;
  vulnerability:       number;
  canopy_pct:          number;
  albedo_pct:          number;
  attributable_deaths: number;
  economic_decay_usd:  number;
  deaths_low?:         number | null;
  deaths_high?:        number | null;
  econ_loss_low?:      number | null;
  econ_loss_high?:     number | null;
  wbt_c:               number;
  mitigated_deaths?:   number;
  mitigated_loss_usd?: number;
  mitigated_temp_c?:   number;
  mitigated_hw_days?:  number;
  mitigated_wbt_c?:    number;
  cooling_c?:          number;
  loss_label?:         string;
  loss_scope?:         string;
  economic_branch?:    string;
  koppen_class?:       string;
  canopy_max_c?:       number;
  albedo_max_c?:       number;
  wbt_efficiency?:     number;
  built_up_pct?:       number | null;
  data_lineage?:       string;
  cmip6_source:        string;
}

// ── Main export function ──────────────────────────────────────────────
export function downloadExcelAuditModel(data: ExcelExportData): void {
  const wb   = XLSX.utils.book_new();
  const calc = derive(data);

  // Sheet 0: README
  const ws0 = XLSX.utils.aoa_to_sheet(buildReadme(data, calc));
  ws0['!cols'] = [{ wch: 80 }, { wch: 50 }];
  XLSX.utils.book_append_sheet(wb, ws0, "README");

  // Sheet 1: Control Panel
  const ws1 = XLSX.utils.aoa_to_sheet(buildControlPanel(data, calc));
  ws1['!cols'] = [{ wch: 30 }, { wch: 20 }, { wch: 12 }, { wch: 45 }, { wch: 40 }];
  XLSX.utils.book_append_sheet(wb, ws1, "Control Panel");

  // Sheet 2: Core Engine
  const ws2 = XLSX.utils.aoa_to_sheet(buildCoreEngine(data, calc));
  ws2['!cols'] = [{ wch: 30 }, { wch: 18 }, { wch: 10 }, { wch: 55 }, { wch: 40 }];
  XLSX.utils.book_append_sheet(wb, ws2, "Core Engine");

  // Sheet 3: Provenance
  const ws3 = XLSX.utils.aoa_to_sheet(buildProvenance(data));
  ws3['!cols'] = [{ wch: 30 }, { wch: 40 }, { wch: 45 }, { wch: 65 }];
  XLSX.utils.book_append_sheet(wb, ws3, "Constants & Provenance");

  const baseSlug = data.export_slug
    ? data.export_slug.replace(/[^a-zA-Z0-9-]/g, '_').replace(/_+/g, '_')
    : (() => {
        const namePart = (data.city_name || 'Unknown')
          .replace(/FORMULA TEMPLATE.*/, 'TEMPLATE')
          .replace(/[^a-zA-Z0-9]/g, '_')
          .replace(/_+/g, '_')
          .replace(/^_|_$/g, '')
          .substring(0, 40) || 'location';
        const parts = [namePart];
        if (data.iso3) parts.push(String(data.iso3).replace(/[^a-zA-Z0-9]/g, ''));
        if (data.ucdb_id != null && String(data.ucdb_id).trim() !== '') {
          parts.push(String(data.ucdb_id).replace(/[^a-zA-Z0-9]/g, ''));
        }
        return parts.join('_');
      })();
  const filename = `OpenPlanet_${baseSlug}_${data.target_year}_${data.ssp}.xlsx`;
  XLSX.writeFile(wb, filename);
}

function WorkbookIcon({ className = 'w-[15px] h-[15px] shrink-0' }: { className?: string }) {
  return (
    <svg
      className={className}
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <path d="M12 12v6" />
      <path d="m9.5 15.5 2.5 2.5 2.5-2.5" />
    </svg>
  );
}

// ── Button components ─────────────────────────────────────────────────
export function ExcelExportIconButton({
  data,
  disabled = false,
}: {
  data: ExcelExportData | null;
  disabled?: boolean;
}) {
  const [exporting, setExporting] = useState(false);
  if (!data) return null;

  const handleExport = () => {
    if (exporting || disabled) return;
    setExporting(true);
    setTimeout(() => {
      try {
        downloadExcelAuditModel(data);
      } finally {
        setTimeout(() => setExporting(false), 350);
      }
    }, 16);
  };

  return (
    <button
      type="button"
      onClick={handleExport}
      disabled={disabled || exporting}
      title="Export Financial Audit Model (.xlsx)"
      className="inline-flex items-center justify-center gap-2 px-3.5 py-2 min-h-[40px] sm:min-h-[36px] rounded-lg bg-[#141B26] border border-white/[0.14] text-slate-100 hover:bg-[#1C2534] hover:border-white/[0.24] text-[13px] font-sans font-medium transition-colors whitespace-nowrap disabled:opacity-40 disabled:cursor-not-allowed"
      style={{ touchAction: 'manipulation' }}
    >
      {exporting ? (
        <span className="w-[15px] h-[15px] rounded-full border-2 border-white/25 border-t-white animate-spin shrink-0" />
      ) : (
        <WorkbookIcon />
      )}
      <span>{exporting ? 'Generating workbook…' : 'Export Excel (.xlsx)'}</span>
    </button>
  );
}

export function ExcelExportFullButton({
  data,
  disabled = false,
}: {
  data: ExcelExportData | null;
  disabled?: boolean;
}) {
  const [exporting, setExporting] = useState(false);
  if (!data) return null;

  const handleExport = () => {
    if (exporting || disabled) return;
    setExporting(true);
    setTimeout(() => {
      try {
        downloadExcelAuditModel(data);
      } finally {
        setTimeout(() => setExporting(false), 350);
      }
    }, 16);
  };

  return (
    <div className="w-full bg-[#0D1117] border border-white/[0.10] rounded-xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div className="min-w-0">
        <p className="font-sans text-[14.5px] sm:text-[15px] font-semibold text-[#F3F6FA]">
          Complete Mathematical Model Workbook
        </p>
        <p className="font-sans text-[13px] text-[#9AA5B4] mt-1 leading-relaxed">
          4-sheet .xlsx with live auditable formulas (Gasparrini · Burke · Stull) — compatible with Excel &amp; Google Sheets
        </p>
      </div>
      <button
        type="button"
        onClick={handleExport}
        disabled={disabled || exporting}
        className="inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[42px] rounded-lg bg-[#F3F6FA] text-[#07090D] hover:bg-white text-[13px] font-sans font-semibold transition-colors shadow-sm shrink-0 w-full sm:w-auto whitespace-nowrap disabled:opacity-40 disabled:cursor-not-allowed"
        style={{ touchAction: 'manipulation' }}
      >
        {exporting ? (
          <span className="w-[15px] h-[15px] rounded-full border-2 border-[#07090D]/25 border-t-[#07090D] animate-spin shrink-0" />
        ) : (
          <WorkbookIcon />
        )}
        <span>{exporting ? 'Generating workbook…' : 'Export Model (.xlsx)'}</span>
      </button>
    </div>
  );
}
