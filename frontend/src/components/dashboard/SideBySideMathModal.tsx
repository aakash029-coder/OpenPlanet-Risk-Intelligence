'use client';

import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import type { AuditTrail } from '@/types/climate';
import { formatFormulaText, formatVariableEntry } from '@/components/ui/DerivationModal';

export interface Projection {
  year: number;
  source: string;
  heatwave_days: number;
  heatwave_days_exact?: number;
  peak_tx5d_c: number;
  peak_txx_c?: number;
  mean_temp_c?: number;
  wbt_max_c?: number;
  uhi_intensity_c?: number;
  attributable_deaths: number;
  economic_decay_usd: number;
  econ_loss_low?: number;
  econ_loss_high?: number;
  economic_branch?: string;
  loss_scope?: string;
  climate_zone?: string;
  region?: string;
  audit_trail?: AuditTrail;
}

interface AuditSection {
  formula?: string;
  source?: string;
  variables?: Record<string, unknown>;
  computation?: string;
}

function fmt(n: number | null | undefined, d = 1): string {
  if (n == null || isNaN(n)) return '—';
  return n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
}

function fmtUSD(n: number | null | undefined): string {
  if (n == null || isNaN(n)) return '—';
  if (n >= 1e12) return `$${(n / 1e12).toFixed(2)}T`;
  if (n >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `$${Math.round(n / 1e3)}K`;
  return `$${Math.round(n).toLocaleString('en-US')}`;
}

export interface SideBySideMathModalProps {
  open: boolean;
  onClose: () => void;
  metricLabel: string;
  metricKey: string;
  cityA: string;
  cityB: string;
  projA: Projection | null;
  projB: Projection | null;
  valA: number | null;
  valB: number | null;
}

export function SideBySideMathModal({
  open,
  onClose,
  metricLabel,
  metricKey,
  cityA,
  cityB,
  projA,
  projB,
  valA,
  valB,
}: SideBySideMathModalProps) {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!open) return;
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

  if (!mounted || !open || !projA || !projB) return null;

  const getSection = (audit: AuditTrail | undefined): AuditSection | null => {
    if (!audit) return null;
    if (metricKey === 'attributable_deaths') return audit.mortality as AuditSection;
    if (metricKey === 'economic_decay_usd') return audit.economics as AuditSection;
    return null;
  };

  const secA = getSection(projA.audit_trail);
  const secB = getSection(projB.audit_trail);

  const formatVal = (val: number | null) => {
    if (val == null) return '—';
    if (metricKey === 'economic_decay_usd') return fmtUSD(val);
    if (metricKey === 'attributable_deaths') return Math.round(val).toLocaleString();
    return `${fmt(val)}°C`;
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[120] bg-black/82 flex items-center justify-center p-4 sm:p-6"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="side-by-side-math-title"
    >
      <div
        className="w-full max-w-3xl max-h-[calc(100vh-3rem)] flex flex-col bg-[#0D1117] border border-white/[0.12] rounded-2xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="shrink-0 px-5 sm:px-6 py-4 border-b border-white/[0.08] flex items-center justify-between gap-4 bg-[#0D1117]">
          <div className="min-w-0">
            <h3
              id="side-by-side-math-title"
              className="font-sans text-[16px] sm:text-[17px] text-[#F3F6FA] font-semibold truncate"
            >
              Side-by-Side Calculation Audit
            </h3>
            <p className="font-sans text-[12.5px] text-[#9AA5B4] mt-0.5 truncate">
              {metricLabel} — identical model formulation applied to both cities
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close comparison audit modal"
            className="w-9 h-9 shrink-0 rounded-lg border border-white/[0.10] bg-[#131922] hover:bg-white/[0.08] text-slate-300 hover:text-white transition-colors flex items-center justify-center"
            style={{ touchAction: 'manipulation' }}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-6 py-5 space-y-5 custom-scrollbar">
          {secA && secB ? (
            <>
              <div className="border border-white/[0.08] bg-[#07090D] rounded-xl p-4">
                <p className="text-[12px] font-sans font-medium text-[#9AA5B4] mb-1.5">
                  Governing Equation
                </p>
                <p className="text-[#F3F6FA] font-sans tabular-nums text-[14px] sm:text-[15px] font-medium overflow-x-auto whitespace-nowrap">
                  {secA.formula ? formatFormulaText(secA.formula) : '—'}
                </p>
                {secA.source && (
                  <p className="mt-2 font-sans text-[12px] text-[#8B95A5]">
                    Source: {secA.source}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {([
                  { city: cityA, sec: secA, val: valA },
                  { city: cityB, sec: secB, val: valB },
                ] as const).map(({ city, sec, val }) => (
                  <div key={city} className="border border-white/[0.08] bg-[#131922] rounded-xl p-4 flex flex-col">
                    <div className="flex items-center justify-between gap-2 pb-3 mb-3 border-b border-white/[0.06]">
                      <p className="text-[14px] font-sans text-[#F3F6FA] font-semibold truncate">
                        {city}
                      </p>
                      <span className="text-[14px] font-sans tabular-nums text-[#F3F6FA] font-semibold shrink-0">
                        {formatVal(val)}
                      </span>
                    </div>
                    {sec.variables && (
                      <div className="space-y-1.5 mb-3">
                        {Object.entries(sec.variables).map(([k, v]) => {
                          const { label, formatted } = formatVariableEntry(k, v);
                          return (
                            <div key={k} className="flex justify-between gap-2 text-[12px] font-sans">
                              <span className="text-[#9AA5B4] truncate">{label}</span>
                              <span className="tabular-nums font-medium text-[#F3F6FA] shrink-0">{formatted}</span>
                            </div>
                          );
                        })}
                      </div>
                    )}
                    {sec.computation && (
                      <div className="bg-[#07090D] p-3 mt-auto rounded-lg border border-white/[0.06]">
                        <p className="text-[12px] font-sans tabular-nums text-[#CBD5E1] leading-relaxed break-words">
                          {sec.computation}
                        </p>
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {valA != null && valB != null && (
                <div className="p-4 bg-[#111620] border border-white/[0.08] rounded-xl">
                  <p className="text-[13px] font-sans text-[#9AA5B4]">
                    Higher exposure:{' '}
                    <span className="font-semibold text-[#F3F6FA]">
                      {valA > valB ? cityA : valA < valB ? cityB : 'Equal'}
                    </span>
                    {valA !== valB && (
                      <span className="font-sans tabular-nums text-[#CBD5E1] ml-2">
                        (difference: {formatVal(Math.abs(valA - valB))})
                      </span>
                    )}
                  </p>
                </div>
              )}
            </>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {([
                { city: cityA, val: valA },
                { city: cityB, val: valB },
              ] as const).map(({ city, val }) => (
                <div key={city} className="border border-white/[0.08] rounded-xl p-4 bg-[#131922]">
                  <p className="text-[13px] font-sans text-[#9AA5B4] font-medium mb-1.5 truncate">
                    {city}
                  </p>
                  <p className="text-2xl font-sans tabular-nums text-[#F3F6FA] font-semibold">
                    {formatVal(val)}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
