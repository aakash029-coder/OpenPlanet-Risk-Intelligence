'use client';

import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { fmtLoss } from '@/components/MapHelpers';

export type DerivationKind = 'mortality' | 'economics' | 'wetbulb';

export interface DerivationSectionData {
  formula?: string;
  source?: string;
  scope?: string;
  scope_label?: string;
  zone_adjustment?: string;
  variables?: Record<string, unknown>;
  adjustment_notes?: unknown[];
  computation?: string;
  result?: number | string;
  [key: string]: unknown;
}

export interface DerivationModalProps {
  open: boolean;
  onClose: () => void;
  kind: DerivationKind;
  data: DerivationSectionData | Record<string, unknown> | null;
  cityName?: string | null;
  year?: number | string | null;
  ssp?: string | null;
  computedValue?: number | null;
  scopeOverride?: string | null;
  disclaimer?: string | null;
}

const MODAL_TITLES: Record<DerivationKind, string> = {
  mortality: 'Mortality Model Derivation',
  economics: 'Economic Impact Derivation',
  wetbulb: 'Wet-Bulb Temperature Derivation',
};

const DEFAULT_SCOPES: Record<DerivationKind, string> = {
  mortality: 'Acute Heatwave-Attributable Deaths (>P95 days, reduced-form proxy)',
  economics: 'WBGT labor productivity loss (Dunne 2013 + Kjellstrom 2018) + Reduced-form Burke macro proxy',
  wetbulb: 'ERA5 co-occurring daily-max WBT (Stull 2011) + CMIP6 warming delta · 35°C cap',
};

function formatCompactUsd(usd: number): string {
  if (!Number.isFinite(usd)) return '—';
  const abs = Math.abs(usd);
  if (abs >= 1e12) return `$${(usd / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(usd / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(usd / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `$${Math.round(usd / 1e3)}K`;
  return `$${Math.round(usd).toLocaleString('en-US')}`;
}

export function formatFormulaText(raw: string): string {
  return raw
    .replace(/\s*\*\s*/g, ' × ')
    .replace(/\s*\/\s*/g, ' ÷ ')
    .replace(/\s*-\s*/g, ' − ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function formatVariableEntry(key: string, value: unknown): { label: string; formatted: string } {
  const num = typeof value === 'number' ? value : typeof value === 'string' && value.trim() !== '' && !Number.isNaN(Number(value)) ? Number(value) : null;

  switch (key) {
    case 'Pop':
      return {
        label: 'Exposed Population',
        formatted: num != null ? Math.round(num).toLocaleString('en-US') : String(value ?? '—'),
      };
    case 'DR':
      return {
        label: 'Baseline Crude Death Rate',
        formatted: num != null ? `${num.toFixed(2)} per 1,000` : String(value ?? '—'),
      };
    case 'HW':
    case 'HW_days':
      return {
        label: 'Projected Heatwave Days',
        formatted: num != null ? `${num.toFixed(1)} days/yr` : String(value ?? '—'),
      };
    case 'AF':
      return {
        label: 'Attributable Fraction',
        formatted: num != null ? `${(num <= 1 ? num * 100 : num).toFixed(2)}%` : String(value ?? '—'),
      };
    case 'AF_cap':
      return {
        label: 'Asymptotic AF Cap',
        formatted: num != null ? `${Math.round(num <= 1 ? num * 100 : num)}%` : String(value ?? '—'),
      };
    case 'V':
      return {
        label: 'Vulnerability Multiplier',
        formatted: num != null ? `${num.toFixed(3)}×` : String(value ?? '—'),
      };
    case 'V_components': {
      const vc = (value && typeof value === 'object') ? (value as Record<string, unknown>) : {};
      const ac = vc.gdp_ac_factor != null ? `${Number(vc.gdp_ac_factor).toFixed(2)}×` : '—';
      const age = vc.demographic_elderly_factor != null ? `${Number(vc.demographic_elderly_factor).toFixed(2)}×` : '—';
      const hlth = vc.healthcare_capacity_factor != null ? `${Number(vc.healthcare_capacity_factor).toFixed(2)}×` : '—';
      const baseV =
        vc.gdp_ac_factor != null && vc.demographic_elderly_factor != null && vc.healthcare_capacity_factor != null
          ? ` → (AC × Age × Health)^(1/3) = ${Math.pow(
              Number(vc.gdp_ac_factor) * Number(vc.demographic_elderly_factor) * Number(vc.healthcare_capacity_factor),
              1 / 3,
            ).toFixed(3)}×`
          : '';
      return {
        label: 'V Sub-Factors (AC · Age · Health)',
        formatted: `AC ${ac} · Age ${age} · Health ${hlth}${baseV}`,
      };
    }
    case 'V_formula':
      return {
        label: 'Vulnerability Multiplier Formula',
        formatted: String(value ?? 'V = (AC × Age × Health)^(1/3) × Regime × HDI'),
      };
    case 'regime_acclim_mult':
      return {
        label: 'Regime Acclimatization Multiplier',
        formatted: num != null ? `${num.toFixed(3)}×` : '—',
      };
    case 'hdi_capacity_mult':
      return {
        label: 'HDI Composite Capacity Modifier',
        formatted: num != null ? `${num.toFixed(3)}×` : '—',
      };
    case 'beta':
      return {
        label: 'Exposure Slope (β)',
        formatted: num != null ? num.toFixed(4) : String(value ?? '—'),
      };
    case 'RR':
      return {
        label: 'Relative Risk (RR)',
        formatted: num != null ? num.toFixed(4) : String(value ?? '—'),
      };
    case 'temp_excess_c':
      return {
        label: 'Raw Temperature Excess',
        formatted: num != null ? `${num >= 0 ? '+' : ''}${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'temp_excess_effective_c':
      return {
        label: 'Effective Excess (ΔT)',
        formatted: num != null ? `${num >= 0 ? '+' : ''}${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'GDP':
      return {
        label: 'Metropolitan GDP',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'T_mean':
      return {
        label: 'Annual Mean Temperature',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'Tx5d':
      return {
        label: '5-Day Peak Mean (Tx5d)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'TXx':
      return {
        label: 'Annual Peak Daily Max (TXx)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'T_adapt':
      return {
        label: 'Acclimatization Threshold (T_adapt)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'baseline_loss_usd':
      return {
        label: 'Reduced-form Burke macro proxy',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'raw_l_macro_usd':
      return {
        label: 'Raw Burke Macro Loss (L_macro)',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'raw_l_acute_usd':
      return {
        label: 'Raw WBGT/Acute Shock (L_acute)',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'blend_weight':
      return {
        label: 'Blend Weight (calibrated assumption)',
        formatted: num != null ? num.toFixed(2) : String(value ?? '—'),
      };
    case 'blend_residual_usd':
      return {
        label: 'Blend Residual Above L_macro',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'shock_loss_usd':
      return {
        label: 'Blend Residual Above L_macro',
        formatted: num != null ? formatCompactUsd(num) : String(value ?? '—'),
      };
    case 'wbgt_shade_c':
      return {
        label: 'Shaded WBGT (Dunne 2013)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'heavy_loss_pct':
      return {
        label: 'Heavy Labor Loss (400W)',
        formatted: num != null ? `${num.toFixed(2)}%` : String(value ?? '—'),
      };
    case 'moderate_loss_pct':
      return {
        label: 'Moderate Labor Loss (300W)',
        formatted: num != null ? `${num.toFixed(2)}%` : String(value ?? '—'),
      };
    case 'light_loss_pct':
      return {
        label: 'Light / Service Loss (200W)',
        formatted: num != null ? `${num.toFixed(2)}%` : String(value ?? '—'),
      };
    case 'baseline_pct_gdp':
      return {
        label: 'Chronic Baseline Share',
        formatted: num != null ? `${num.toFixed(2)}% GDP` : String(value ?? '—'),
      };
    case 'shock_pct_gdp':
      return {
        label: 'Heatwave Shock Share',
        formatted: num != null ? `${num.toFixed(2)}% GDP` : String(value ?? '—'),
      };
    case 'branch': {
      const branchLabels: Record<string, string> = {
        science_v2_hybrid: 'Hybrid Chronic–Acute (Science v2)',
        temperate_acute_shock: 'Acute Shock (Infrastructure Exceedance)',
        burke_ilo_hybrid: 'Burke + ILO Hybrid',
        cool_anomaly_floor: 'Cool-Climate P95 Floor',
        tropical_ac_service: 'AC-Damped Tropical Service',
      };
      const raw = String(value ?? '');
      return {
        label: 'Model Regime Branch',
        formatted: branchLabels[raw] ?? raw,
      };
    }
    case 'wbt_baseline_p95_c':
      return {
        label: 'ERA5 P95 Co-Occurring WBT',
        formatted: num != null ? `${num.toFixed(2)}°C` : '—',
      };
    case 'wbt_warming_delta_c':
      return {
        label: 'CMIP6 Wet-Bulb Delta',
        formatted: num != null ? `${num >= 0 ? '+' : ''}${num.toFixed(2)}°C` : '—',
      };
    case 'tx5d_c':
      return {
        label: '5-Day Peak Mean (Tx5d)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'rh_p95_context_pct':
      return {
        label: 'ERA5 P95 RH (context)',
        formatted: num != null ? `${num.toFixed(1)}%` : String(value ?? '—'),
      };
    case 'T':
      return {
        label: 'Dry-Bulb Peak (Tx5d)',
        formatted: num != null ? `${num.toFixed(2)}°C` : String(value ?? '—'),
      };
    case 'RH':
      return {
        label: 'Relative Humidity (P95)',
        formatted: num != null ? `${num.toFixed(1)}%` : String(value ?? '—'),
      };
    case 'survivability_cap':
      return {
        label: 'Physiological Cap',
        formatted: String(value ?? '35.0°C'),
      };
    default: {
      const label = key
        .replace(/_/g, ' ')
        .replace(/\b\w/g, (c) => c.toUpperCase());
      return {
        label,
        formatted: num != null ? num.toLocaleString('en-US', { maximumFractionDigits: 4 }) : String(value ?? '—'),
      };
    }
  }
}

export default function DerivationModal({
  open,
  onClose,
  kind,
  data,
  cityName,
  year,
  ssp,
  computedValue,
  scopeOverride,
  disclaimer,
}: DerivationModalProps) {
  const [mounted, setMounted] = useState(false);
  const [showRaw, setShowRaw] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!open) {
      setShowRaw(false);
      setCopied(false);
      return;
    }
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open, onClose]);

  if (!mounted || !open || !data) return null;

  const section = (typeof data === 'string'
    ? { computation: data }
    : data) as DerivationSectionData;

  const rawResult =
    typeof computedValue === 'number' && Number.isFinite(computedValue)
      ? computedValue
      : typeof section.result === 'number' && Number.isFinite(section.result)
      ? section.result
      : null;

  const formattedOutput = (() => {
    if (rawResult == null) return '—';
    if (kind === 'mortality') return `${Math.round(rawResult).toLocaleString('en-US')} est/yr`;
    if (kind === 'economics') return `${fmtLoss(rawResult)} / yr`;
    return `${rawResult.toFixed(1)}°C`;
  })();

  const scopeText =
    scopeOverride ||
    (typeof section.scope === 'string' && section.scope) ||
    DEFAULT_SCOPES[kind];

  const subtitleParts = [
    cityName ? cityName.trim() : null,
    year != null ? String(year) : null,
    ssp ? ssp.trim() : null,
  ].filter(Boolean);

  const variables =
    section.variables && typeof section.variables === 'object'
      ? Object.entries(section.variables)
      : [];

  const adjustmentNotes = Array.isArray(section.adjustment_notes)
    ? section.adjustment_notes.map((n) => String(n)).filter(Boolean)
    : [];

  const rawJsonString =
    typeof data === 'string' ? data : JSON.stringify(data, null, 2);

  const handleCopyJson = async () => {
    try {
      await navigator.clipboard.writeText(rawJsonString);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* Clipboard unavailable */
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[70] bg-black/82 flex items-center justify-center py-16 sm:py-20 px-4 sm:px-6 overflow-y-auto"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="derivation-modal-title"
    >
      <div
        className="w-full max-w-2xl max-h-[85vh] flex flex-col bg-[#0D1117] border border-white/[0.12] rounded-2xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Sticky Header */}
        <div className="shrink-0 px-5 sm:px-6 py-4 border-b border-white/[0.08] flex items-center justify-between gap-4 bg-[#0D1117]">
          <div className="min-w-0">
            <h2
              id="derivation-modal-title"
              className="font-sans text-[16px] sm:text-[17px] font-semibold text-[#F3F6FA] leading-snug truncate"
            >
              {MODAL_TITLES[kind]}
            </h2>
            {subtitleParts.length > 0 && (
              <p className="font-sans tabular-nums text-[12px] sm:text-[13px] text-[#9AA5B4] mt-0.5 truncate">
                {subtitleParts.join(' · ')}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close derivation modal"
            className="w-9 h-9 shrink-0 rounded-lg border border-white/[0.10] bg-[#131922] hover:bg-white/[0.08] text-slate-300 hover:text-white transition-colors flex items-center justify-center"
            style={{ touchAction: 'manipulation' }}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-6 py-5 space-y-5 custom-scrollbar">
          {/* Section A — Final Output & Model Scope Banner */}
          <div className="bg-[#111620] border border-white/[0.08] rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <p className="font-sans text-[11px] font-medium text-[#8B95A5]">
                Computed Output
              </p>
              <p className="font-sans tabular-nums text-[22px] sm:text-[24px] font-semibold text-[#F3F6FA] leading-tight mt-0.5">
                {formattedOutput}
              </p>
            </div>
            <p className="font-sans text-[12.5px] leading-relaxed text-[#9AA5B4] sm:text-right sm:max-w-xs">
              {scopeText}
            </p>
          </div>

          {/* Section B — Governing Equation */}
          {typeof section.formula === 'string' && section.formula.trim().length > 0 && (
            <div>
              <p className="font-sans text-[12px] font-medium text-[#9AA5B4] mb-2">
                Governing Equation
              </p>
              <div className="bg-[#07090D] border border-white/[0.08] rounded-xl px-4 py-3.5 text-[14px] sm:text-[15px] font-sans tabular-nums font-medium text-[#F3F6FA] leading-relaxed break-words whitespace-normal overflow-x-auto">
                {formatFormulaText(section.formula)}
              </div>
            </div>
          )}

          {/* Section C — Input Variables Table */}
          {variables.length > 0 && (
            <div>
              <p className="font-sans text-[12px] font-medium text-[#9AA5B4] mb-2">
                Input Variables
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {variables.map(([k, v]) => {
                  const { label, formatted } = formatVariableEntry(k, v);
                  return (
                    <div
                      key={k}
                      className="bg-[#07090D] border border-white/[0.08] rounded-lg px-3.5 py-2.5 flex items-start justify-between gap-3"
                    >
                      <span className="font-sans text-[12px] text-[#9AA5B4] break-words whitespace-normal min-w-0 leading-snug">
                        {label}
                      </span>
                      <span className="font-sans tabular-nums text-[13px] font-medium text-[#F3F6FA] text-right break-words whitespace-normal max-w-[58%] leading-snug">
                        {formatted}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Section D — Step-by-Step Computation & Adjustments */}
          {(section.computation || adjustmentNotes.length > 0) && (
            <div className="bg-[#07090D] border border-white/[0.08] rounded-xl p-4 space-y-3">
              {typeof section.computation === 'string' && section.computation.trim().length > 0 && (
                <div>
                  <p className="font-sans text-[12px] font-medium text-[#9AA5B4] mb-1.5">
                    Step-by-Step Computation
                  </p>
                  <p className="font-sans tabular-nums text-[13px] sm:text-[14px] text-[#F3F6FA] leading-relaxed break-words">
                    {section.computation}
                  </p>
                </div>
              )}

              {adjustmentNotes.length > 0 && (
                <div className={section.computation ? 'pt-3 border-t border-white/[0.06]' : ''}>
                  <p className="font-sans text-[12px] font-medium text-[#9AA5B4] mb-2">
                    Model Adjustments &amp; Boundaries
                  </p>
                  <ul className="space-y-1.5 list-disc pl-4">
                    {adjustmentNotes.map((note, idx) => (
                      <li key={idx} className="font-sans text-[12.5px] text-[#9AA5B4] leading-relaxed">
                        {note}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {/* Section E — Citation Footer + Collapsible Raw JSON */}
          <div className="pt-2 border-t border-white/[0.08] space-y-3">
            {typeof section.source === 'string' && section.source.trim().length > 0 && (
              <p className="font-sans text-[12px] text-[#8B95A5] leading-relaxed">
                <span className="text-[#CBD5E1] font-medium">Source:</span> {section.source}
              </p>
            )}
            {disclaimer && (
              <p className="font-sans text-[11.5px] text-[#8490A1] leading-relaxed">
                {disclaimer}
              </p>
            )}

            <div>
              <button
                type="button"
                onClick={() => setShowRaw((s) => !s)}
                aria-expanded={showRaw}
                className="inline-flex items-center gap-1.5 font-sans text-[12px] font-medium text-[#8B95A5] hover:text-[#F3F6FA] transition-colors py-1"
              >
                <svg
                  width="12"
                  height="12"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  className={`transition-transform duration-150 ${showRaw ? 'rotate-90' : ''}`}
                >
                  <path d="M9 18l6-6-6-6" />
                </svg>
                <span>View raw audit JSON</span>
              </button>

              {showRaw && (
                <div className="mt-2.5 rounded-xl border border-white/[0.08] bg-[#07090D] overflow-hidden">
                  <div className="flex items-center justify-between px-3.5 py-2 border-b border-white/[0.08] bg-[#111620]">
                    <span className="font-sans text-[11px] font-medium text-[#8B95A5]">
                      Audit Payload
                    </span>
                    <button
                      type="button"
                      onClick={handleCopyJson}
                      className="px-2.5 py-1 rounded-md border border-white/[0.10] bg-[#0D1117] font-sans text-[11px] font-medium text-[#CBD5E1] hover:text-white hover:border-white/[0.20] transition-colors"
                    >
                      {copied ? 'Copied' : 'Copy JSON'}
                    </button>
                  </div>
                  <pre className="p-3.5 font-mono text-[11.5px] text-[#CBD5E1] whitespace-pre-wrap break-words max-h-60 overflow-y-auto custom-scrollbar leading-relaxed">
                    {rawJsonString}
                  </pre>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
