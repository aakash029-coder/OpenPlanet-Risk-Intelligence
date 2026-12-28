'use client';

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { useSession } from 'next-auth/react';
import dynamic from "next/dynamic";

const CompareModule = dynamic(() => import("@/components/CompareModule"), { ssr: false });
const ResearchModule = dynamic(() => import("@/components/ResearchModule"), { ssr: false });
const MethodologyModule = dynamic(() => import("@/components/MethodologyModule"), { ssr: false });
import { ClimateDataProvider } from "@/context/ClimateDataContext";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { SourcesSheet } from "@/components/SourcesSheet";
import {
  buildExportCsv,
  buildExportFilename,
  buildExportGeoJson,
  buildExportJson,
  triggerFileDownload,
  type ExportOpenDataPayload,
} from "@/lib/exportOpenData";
import {
  DASHBOARD_TABS,
  mergeDashboardUrlInPlace,
  parseDashboardUrlState,
  type DashboardTab,
} from "@/lib/urlState";

const MapModule = dynamic(() => import("@/components/MapModule"), {
  ssr: false,
  loading: () => (
    <div className="w-full flex flex-col items-center justify-center min-h-[480px] md:min-h-[600px]"
         style={{ background: 'var(--canvas)' }}>
      <div className="relative w-8 h-8">
        <div className="absolute inset-0 rounded-full border border-white/[0.06] border-t-white/30 animate-spin" />
        <div className="absolute inset-1.5 rounded-full border border-white/[0.04] border-t-white/20 animate-spin"
             style={{ animationDirection: 'reverse', animationDuration: '0.7s' }} />
      </div>
      <span className="mt-5 font-sans text-[12px] font-medium text-[#8B95A5]">
        Loading map…
      </span>
    </div>
  )
});

type Tab = DashboardTab;
const TABS: readonly Tab[] = DASHBOARD_TABS;
const NEXT_TAB_MAP: Record<Tab, Tab | null> = {
  'Dashboard':   'Deep Dive',
  'Deep Dive':   'Compare',
  'Compare':     'Methodology',
  'Methodology': null,
};

function CopyLinkLabel({ copied, iconSize = 12 }: { copied: boolean; iconSize?: number }) {
  return copied ? (
    <>
      <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M20 6L9 17l-5-5" />
      </svg>
      Copied
    </>
  ) : (
    <>
      <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
        <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
      </svg>
      Copy link
    </>
  );
}

function ExportDataMenu({
  payload,
  onDownloadPdf,
  fullWidth = false,
}: {
  payload: ExportOpenDataPayload | null;
  onDownloadPdf?: (() => Promise<void>) | null;
  fullWidth?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [exportedFmt, setExportedFmt] = useState<string | null>(null);
  const [pdfGenerating, setPdfGenerating] = useState(false);
  const [pdfElapsedSec, setPdfElapsedSec] = useState(0);
  const [menuCoords, setMenuCoords] = useState<{ top: number; bottom: number; left: number; right: number; width: number } | null>(null);

  useEffect(() => {
    if (!pdfGenerating) {
      setPdfElapsedSec(0);
      return;
    }
    const id = window.setInterval(() => {
      setPdfElapsedSec((s) => s + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [pdfGenerating]);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const portalMenuRef = useRef<HTMLDivElement | null>(null);

  const updateCoords = useCallback(() => {
    if (!buttonRef.current) return;
    const r = buttonRef.current.getBoundingClientRect();
    setMenuCoords({ top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width });
  }, []);

  useEffect(() => {
    if (!open) return;
    updateCoords();
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        buttonRef.current && !buttonRef.current.contains(target) &&
        portalMenuRef.current && !portalMenuRef.current.contains(target)
      ) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', updateCoords);
    window.addEventListener('scroll', updateCoords, true);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', updateCoords);
      window.removeEventListener('scroll', updateCoords, true);
    };
  }, [open, updateCoords]);

  if (!payload) return null;

  const handleExport = (fmt: 'json' | 'csv' | 'geojson') => {
    const filename = buildExportFilename(payload.city, payload.year, payload.ssp, fmt, {
      iso3: payload.iso3,
      ucdb_id: payload.ucdb_id,
      export_slug: payload.export_slug,
    });
    if (fmt === 'json') {
      triggerFileDownload(buildExportJson(payload), filename, 'application/json;charset=utf-8');
    } else if (fmt === 'csv') {
      triggerFileDownload(buildExportCsv(payload), filename, 'text/csv;charset=utf-8');
    } else {
      triggerFileDownload(buildExportGeoJson(payload), filename, 'application/geo+json;charset=utf-8');
    }
    setExportedFmt(fmt.toUpperCase());
    setOpen(false);
    window.setTimeout(() => setExportedFmt(null), 2000);
  };

  const handlePdfExport = async () => {
    if (!onDownloadPdf || pdfGenerating) return;
    setPdfGenerating(true);
    setOpen(false);
    try {
      await onDownloadPdf();
      setExportedFmt('PDF');
      window.setTimeout(() => setExportedFmt(null), 2000);
    } finally {
      setPdfGenerating(false);
    }
  };

  const menuContent =
    open && menuCoords && typeof document !== 'undefined'
      ? createPortal(
          <div
            ref={portalMenuRef}
            role="menu"
            aria-label="Open data export formats"
            className="fixed z-[9999] rounded-lg border border-white/[0.12] bg-[#0D1117] shadow-2xl py-1"
            style={
              fullWidth
                ? {
                    left: menuCoords.left,
                    width: menuCoords.width,
                    bottom: window.innerHeight - menuCoords.top + 6,
                  }
                : {
                    top: menuCoords.bottom + 6,
                    right: Math.max(8, window.innerWidth - menuCoords.right),
                    width: 212,
                  }
            }
          >
            {onDownloadPdf && (
              <button
                type="button"
                role="menuitem"
                onClick={() => void handlePdfExport()}
                disabled={pdfGenerating}
                className="w-full text-left px-3.5 py-2 text-xs font-sans text-[#5EEAD4] font-medium hover:bg-white/[0.06] disabled:opacity-60 disabled:cursor-not-allowed border-b border-white/[0.08]"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5">
                    {pdfGenerating && (
                      <span className="w-3 h-3 border border-[#5EEAD4]/30 border-t-[#5EEAD4] rounded-full animate-spin shrink-0" />
                    )}
                    <span>
                      {pdfGenerating
                        ? `Generating PDF… ${pdfElapsedSec}s (typically 40–50s)`
                        : 'Export PDF'}
                    </span>
                  </span>
                  {!pdfGenerating && <span className="text-[11px] text-[#5EEAD4]/80">.pdf</span>}
                </div>
                <p className="mt-0.5 text-[11px] font-normal text-slate-400">
                  12-page scientific report · ~40–50 sec
                </p>
              </button>
            )}
            <button
              type="button"
              role="menuitem"
              onClick={() => handleExport('json')}
              className="w-full text-left px-3.5 py-2 text-xs font-sans text-[#eef2f6] hover:bg-white/[0.06] flex items-center justify-between"
            >
              <span>JSON Data</span>
              <span className="text-[11px] text-[#8b95a5]">.json</span>
            </button>
            <button
              type="button"
              role="menuitem"
              onClick={() => handleExport('csv')}
              className="w-full text-left px-3.5 py-2 text-xs font-sans text-[#eef2f6] hover:bg-white/[0.06] flex items-center justify-between"
            >
              <span>CSV Spreadsheet</span>
              <span className="text-[11px] text-[#8b95a5]">.csv</span>
            </button>
            <button
              type="button"
              role="menuitem"
              onClick={() => handleExport('geojson')}
              className="w-full text-left px-3.5 py-2 text-xs font-sans text-[#eef2f6] hover:bg-white/[0.06] flex items-center justify-between"
            >
              <span>H3 GeoJSON Polygons</span>
              <span className="text-[11px] text-[#8b95a5]">.geojson</span>
            </button>
          </div>,
          document.body,
        )
      : null;

  return (
    <div className={`relative ${fullWidth ? 'w-full' : ''}`}>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => {
          if (!open) updateCoords();
          setOpen((v) => !v);
        }}
        aria-label={exportedFmt ? `Exported ${exportedFmt}` : 'Export data'}
        aria-haspopup="menu"
        aria-expanded={open}
        className={
          fullWidth
            ? "w-full min-h-[44px] rounded-md text-[13px] font-sans font-medium transition-colors duration-150 hover:text-white hover:border-white/[0.20] flex items-center justify-center gap-2"
            : "flex items-center gap-1.5 px-2.5 py-1 rounded-[4px] font-sans text-xs font-medium transition-colors duration-150 hover:text-white"
        }
        style={{
          color: exportedFmt ? 'var(--positive)' : fullWidth ? 'var(--text-2)' : 'var(--muted)',
          border: '1px solid var(--hairline)',
          background: 'var(--raised)',
        }}
      >
        <svg width={fullWidth ? 13 : 11} height={fullWidth ? 13 : 11} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
          <polyline points="7 10 12 15 17 10" />
          <line x1="12" y1="15" x2="12" y2="3" />
        </svg>
        {pdfGenerating ? (
          <span className="inline-flex items-center gap-1.5 tabular-nums">
            <span className="w-3 h-3 border border-[#5EEAD4]/30 border-t-[#5EEAD4] rounded-full animate-spin shrink-0" />
            <span>{`Generating PDF… ${pdfElapsedSec}s (typically 40–50s)`}</span>
          </span>
        ) : exportedFmt ? (
          `Exported ${exportedFmt}`
        ) : (
          'Export data'
        )}
        <svg width={10} height={10} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>

      {menuContent}
    </div>
  );
}

function DashboardPageInner() {
  const { data: session }         = useSession();
  const [activeTab, setActiveTab]     = useState<Tab>('Dashboard');
  const [targetCity, setTargetCity]   = useState<string | null>(null);
  const [loadingCityState, setLoadingCityState] = useState<{ isLoading: boolean; cityName: string | null }>({ isLoading: false, cityName: null });
  const [exportPayload, setExportPayload] = useState<ExportOpenDataPayload | null>(null);
  const [pdfExporter, setPdfExporter] = useState<(() => Promise<void>) | null>(null);
  const handleRegisterPdfExporter = useCallback((fn: (() => Promise<void>) | null) => {
    setPdfExporter(() => fn);
  }, []);
  const [visitedTabs, setVisitedTabs] = useState<Set<Tab>>(() => new Set(['Dashboard']));
  const pendingUrlTabRef = useRef<Tab | null>(null);
  const [showWarningModal, setShowWarningModal] = useState(false);
  const [linkCopied, setLinkCopied] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const resizeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Restore ?tab= after hydration so SSR and initial client render match 1:1
  useEffect(() => {
    const parsed = parseDashboardUrlState(window.location.search);
    if (!parsed.tab || parsed.tab === 'Dashboard') return;
    if (parsed.tab === 'Methodology' || parsed.city) {
      pendingUrlTabRef.current = parsed.city && parsed.tab !== 'Methodology' ? parsed.tab : null;
      if (parsed.tab === 'Methodology') {
        setActiveTab('Methodology');
        setVisitedTabs(prev => new Set([...prev, 'Methodology']));
      }
    }
  }, []);

  const handleCopyLink = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setLinkCopied(true);
      setTimeout(() => setLinkCopied(false), 2000);
    } catch { /* clipboard unavailable */ }
  }, []);

  useEffect(() => {
    const check = () => {
      if (sessionStorage.getItem('hasSeenDesktopWarning')) return;
      if (window.innerWidth < 768) setShowWarningModal(true);
    };
    check();
    const onResize = () => {
      if (resizeTimerRef.current) clearTimeout(resizeTimerRef.current);
      resizeTimerRef.current = setTimeout(check, 100);
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      if (resizeTimerRef.current) clearTimeout(resizeTimerRef.current);
    };
  }, []);

  const dismissWarning = () => {
    sessionStorage.setItem('hasSeenDesktopWarning', 'true');
    setShowWarningModal(false);
  };

  const handleTabSelect = useCallback((tab: Tab) => {
    setActiveTab(tab);
    setVisitedTabs(prev => {
      if (prev.has(tab)) return prev;
      const next = new Set(prev);
      next.add(tab);
      return next;
    });
    mergeDashboardUrlInPlace({ tab });
  }, []);

  const handleTargetLocked = useCallback((city: string) => {
    setTargetCity(city);
    if (pendingUrlTabRef.current) {
      const target = pendingUrlTabRef.current;
      pendingUrlTabRef.current = null;
      setActiveTab(target);
      setVisitedTabs(prev => {
        const next = new Set(prev);
        next.add(target);
        return next;
      });
    }
  }, []);

  // Snap viewport to top on every tab transition
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'instant' });
    const container = document.getElementById('dashboard-scroll-container')
      || document.querySelector('.dashboard-viewport-gate') as HTMLElement | null;
    if (container) container.scrollTop = 0;
  }, [activeTab]);

  const handleReset = () => {
    setTargetCity(null);
    setExportPayload(null);
    setActiveTab('Dashboard');
    setVisitedTabs(new Set(['Dashboard']));
  };

  return (
    <div className="relative font-sans flex flex-col w-full flex-1 min-h-[calc(100vh-56px)]"
         style={{ background: 'var(--canvas)', color: 'var(--text)' }}>

      {/* Mobile warning modal */}
      {showWarningModal && (
        <div className="fixed inset-0 z-[9100] flex items-center justify-center bg-[#05070A]/92 p-4">
          <div className="relative w-full max-w-sm overflow-hidden animate-fadeSlideUp"
               style={{ background: 'var(--panel)', border: '1px solid var(--hairline)' }}>
            <div className="h-px w-full" style={{ background: 'linear-gradient(90deg, transparent, rgba(255,255,255,0.10), transparent)' }} />
            <div className="p-8">
              <button onClick={dismissWarning}
                      type="button"
                      aria-label="Close mobile notice"
                      className="absolute top-4 right-4 w-9 h-9 flex items-center justify-center transition-colors hover:text-white"
                      style={{ color: 'var(--muted)' }}>
                <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
              <div className="text-center space-y-5">
                <div className="w-12 h-12 glass flex items-center justify-center mx-auto"
                     style={{ border: '1px solid var(--hairline)' }}>
                  <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor"
                       style={{ color: 'var(--text-2)' }}>
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                          d="M9.75 17L9 20l-1 1h8l-1-1-.75-3M3 13h18M5 17h14a2 2 0 002-2V5a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
                  </svg>
                </div>
                <div>
                  <h3 className="text-sm font-sans font-semibold tracking-tight mb-2" style={{ color: 'var(--text)' }}>
                    Desktop Recommended
                  </h3>
                  <p className="text-[11px] leading-relaxed font-sans" style={{ color: 'var(--muted)' }}>
                    OpenPlanet&apos;s high-resolution maps and data models are optimised for desktop.
                    The full experience may be limited on mobile.
                  </p>
                </div>
                <button
                  onClick={dismissWarning}
                  className="w-full min-h-[48px] bg-white text-black font-sans font-semibold text-xs uppercase tracking-wider transition-colors hover:bg-zinc-100 btn-primary"
                >
                  Continue Anyway
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Dashboard tab nav */}
      <nav aria-label="Dashboard sections"
           className="w-full h-11 shrink-0 sticky top-14 z-50 border-b border-white/[0.08] bg-[#07090D]"
           style={{ touchAction: 'pan-y' }}>
        <div className="flex items-center justify-between h-full px-2 sm:px-4 md:px-10 lg:px-16 w-full">
          <div role="tablist" aria-label="Analysis views" className="flex items-center justify-between md:justify-start w-full md:w-auto h-full">
            {TABS.map((tab) => {
              const isLocked = !targetCity && tab !== 'Dashboard' && tab !== 'Methodology';
              const isActive = activeTab === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  disabled={isLocked}
                  aria-current={isActive ? 'page' : undefined}
                  onClick={() => handleTabSelect(tab)}
                  className={`relative whitespace-nowrap transition-colors duration-150 px-2 sm:px-3 md:px-4 font-sans text-[12px] sm:text-[13px] font-medium flex items-center justify-center h-full
                    ${isActive      ? 'text-[#eef2f6]' : ''}
                    ${isLocked      ? 'cursor-not-allowed text-[#8b95a5]/60' : 'text-[#8b95a5] hover:text-[#eef2f6]'}
                  `}
                >
                  {tab}
                  {/* Active indicator */}
                  <span
                    className="absolute bottom-0 left-0 right-0 h-[2px] transition-opacity duration-150 bg-[#eef2f6]"
                    style={{ opacity: isActive ? 1 : 0 }}
                  />
                  {/* Lock indicator */}
                  {isLocked && (
                    <svg className="ml-1 sm:ml-1.5 w-2.5 h-2.5 sm:w-3 sm:h-3 text-[#8b95a5]/70 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2}
                            d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
                    </svg>
                  )}
                </button>
              );
            })}
          </div>

          {(targetCity || loadingCityState.isLoading) && (
            <div className="hidden md:flex ml-4 items-center gap-2 shrink-0">
              <div className="flex items-center gap-1.5 px-3 py-1 rounded-[4px]"
                   style={{ border: '1px solid var(--hairline)', background: 'var(--raised)' }}>
                {loadingCityState.isLoading && (
                  <span className="w-1.5 h-1.5 rounded-full bg-[#5EEAD4] animate-pulse shrink-0" aria-hidden="true" />
                )}
                <span className="font-sans text-xs font-medium" style={{ color: loadingCityState.isLoading ? 'var(--text-2)' : 'var(--text)' }}>
                  {loadingCityState.isLoading
                    ? `Loading ${loadingCityState.cityName || 'city'}…`
                    : targetCity}
                </span>
              </div>
              {targetCity && (
                <>
                  <button
                    type="button"
                    onClick={() => setSourcesOpen(true)}
                    className="flex items-center px-2.5 py-1 rounded-[2px] font-sans text-xs font-medium transition-colors duration-150 hover:text-white cursor-pointer"
                    style={{ color: 'var(--muted)', border: '1px solid #272c35', background: 'var(--raised)' }}
                  >
                    Sources
                  </button>
                  <button
                    onClick={handleCopyLink}
                    aria-label={linkCopied ? 'Copied' : 'Copy link'}
                    className="flex items-center gap-1.5 px-2.5 py-1 rounded-[4px] font-sans text-xs font-medium transition-colors duration-150 hover:text-white"
                    style={{ color: linkCopied ? 'var(--positive)' : 'var(--muted)', border: '1px solid var(--hairline)', background: 'var(--raised)' }}
                  >
                    <CopyLinkLabel copied={linkCopied} iconSize={11} />
                  </button>
                  <ExportDataMenu payload={exportPayload} onDownloadPdf={pdfExporter} />
                </>
              )}
            </div>
          )}
        </div>
      </nav>

      {/* Content */}
      <div className="w-full h-full flex flex-col flex-grow">
        <div className={activeTab === "Dashboard" ? "block w-full" : "hidden"}>
          <ErrorBoundary>
            <MapModule
              onTargetLocked={handleTargetLocked}
              onLoadingCityChange={setLoadingCityState}
              onExportDataReady={setExportPayload}
              onRegisterPdfExporter={handleRegisterPdfExporter}
              onOpenDeepDive={() => handleTabSelect('Deep Dive')}
              isVisible={activeTab === 'Dashboard'}
            />
          </ErrorBoundary>
        </div>

        <div className={(activeTab === "Deep Dive" || activeTab === "Compare") ? "max-w-[1680px] w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 md:py-8" : "hidden"}>
          {visitedTabs.has('Deep Dive') && targetCity && (
            <div className={activeTab === "Deep Dive" ? "block" : "hidden"}>
              <ErrorBoundary>
                <ResearchModule baseTarget={targetCity} />
              </ErrorBoundary>
            </div>
          )}
          {visitedTabs.has('Compare') && targetCity && (
            <div className={activeTab === "Compare" ? "block" : "hidden"}>
              <ErrorBoundary>
                <CompareModule baseTarget={targetCity} />
              </ErrorBoundary>
            </div>
          )}
        </div>

        {visitedTabs.has('Methodology') && (
          <div className={activeTab === "Methodology" ? "block w-full" : "hidden"}>
            <MethodologyModule />
          </div>
        )}

        {targetCity && (
          <div className="max-w-sm w-full mx-auto px-5 pt-4 pb-6 space-y-2.5">
            {NEXT_TAB_MAP[activeTab] ? (
              <button
                onClick={() => handleTabSelect(NEXT_TAB_MAP[activeTab]!)}
                className="w-full min-h-[44px] rounded-md text-[13px] font-sans font-medium transition-colors duration-150 hover:text-white hover:border-white/[0.20] flex items-center justify-center gap-2"
                style={{ border: '1px solid var(--hairline)', color: 'var(--text-2)', background: 'var(--raised)' }}
              >
                Continue to {NEXT_TAB_MAP[activeTab]} →
              </button>
            ) : (
              <button
                onClick={handleReset}
                className="w-full min-h-[44px] rounded-md text-[13px] font-sans font-medium transition-colors duration-150 hover:text-white hover:border-white/[0.20] flex items-center justify-center gap-2"
                style={{ border: '1px solid var(--hairline)', color: 'var(--text-2)', background: 'var(--raised)' }}
              >
                ↺ Start new analysis
              </button>
            )}

            <button
              onClick={handleCopyLink}
              aria-label={linkCopied ? 'Copied' : 'Copy link'}
              className="w-full min-h-[44px] rounded-md text-[13px] font-sans font-medium transition-colors duration-150 hover:text-white hover:border-white/[0.20] flex md:hidden items-center justify-center gap-2"
              style={{
                border: '1px solid var(--hairline)',
                color: linkCopied ? 'var(--positive)' : 'var(--text-2)',
                background: 'var(--raised)',
              }}
            >
              <CopyLinkLabel copied={linkCopied} iconSize={13} />
            </button>

            <div className="block md:hidden">
              <ExportDataMenu payload={exportPayload} onDownloadPdf={pdfExporter} fullWidth />
            </div>
          </div>
        )}
      </div>

      {/* Disclaimer */}
      <div className="flex flex-col items-center justify-center text-center gap-1 mt-2 pt-5 pb-7 relative z-20 border-t border-white/[0.08]">
        <p className="text-[11px] font-sans font-semibold text-[#9AA5B4]">
          Scientific Disclaimer
        </p>
        <p className="text-[12px] leading-relaxed max-w-4xl px-6 font-sans text-[#8490A1]">
          OpenPlanet is a computational estimation engine based on global meta-analyses (Gasparrini 2017, Burke 2018).
          Designed for directional risk visualization and strategic planning, not localized actuarial or medical forecasting.
          All outputs are model-driven estimates and do not constitute professional operational advice.
        </p>
      </div>

      <SourcesSheet
        open={sourcesOpen}
        onClose={() => setSourcesOpen(false)}
        targetCity={targetCity}
        onDownloadPdf={pdfExporter}
      />

    </div>
  );
}

export default function DashboardPage() {
  return (
    <ClimateDataProvider>
      <DashboardPageInner />
    </ClimateDataProvider>
  );
}
