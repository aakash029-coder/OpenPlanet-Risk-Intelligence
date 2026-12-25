'use client';

import React, { useEffect, useRef, useState } from 'react';
import createGlobe from 'cobe';
import { usePrefersReducedMotion } from '@/hooks/usePrefersReducedMotion';

// Center initial globe view over Eurasia (~62°E, 22°N): phi = 270° - 62° = 208° (3.63 rad)
const INITIAL_PHI = (208 * Math.PI) / 180;
const INITIAL_THETA = 0.34;
const LOW_END_FRAME_INTERVAL_MS = 40; // ~25 FPS cap on constrained laptops

function detectLowEndHardware(): boolean {
  if (typeof navigator === 'undefined') return false;
  const cores = navigator.hardwareConcurrency ?? 8;
  const mem = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 8;
  return cores <= 4 || mem <= 4;
}

function isSoftwareWebGL(): boolean {
  if (typeof document === 'undefined') return false;
  try {
    const probe = document.createElement('canvas');
    const gl = (probe.getContext('webgl') || probe.getContext('experimental-webgl')) as WebGLRenderingContext | null;
    if (!gl) return true;
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    if (ext) {
      const renderer = String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || '');
      if (/swiftshader|llvmpipe|microsoft basic render driver|software/i.test(renderer)) {
        return true;
      }
    }
    return false;
  } catch {
    return true;
  }
}

export default function PlanetaryGlobe() {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const phiRef = useRef(INITIAL_PHI);
  const [isTabletOrDesktop, setIsTabletOrDesktop] = useState(false);
  const [fallbackStatic, setFallbackStatic] = useState(false);

  useEffect(() => {
    const mql = window.matchMedia('(min-width: 768px)');
    const sync = () => setIsTabletOrDesktop(mql.matches);
    sync();
    mql.addEventListener('change', sync);
    return () => mql.removeEventListener('change', sync);
  }, []);

  useEffect(() => {
    if (!isTabletOrDesktop) return;
    const wrapper = wrapperRef.current;
    const host = hostRef.current;
    if (!wrapper || !host) return;

    const softwareGl = isSoftwareWebGL();
    if (softwareGl) {
      setFallbackStatic(true);
      return;
    }

    const lowEnd = detectLowEndHardware();
    let cancelled = false;
    let inView = true;
    let tabVisible = document.visibilityState !== 'hidden';
    let rafId = 0;
    let lastFrameTs = 0;
    let ro: ResizeObserver | null = null;
    let io: IntersectionObserver | null = null;
    let globe: ReturnType<typeof createGlobe> | null = null;

    const stopLoop = () => {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const startLoop = (sizeRef: () => number) => {
      if (cancelled || reducedMotion || !inView || !tabVisible || !globe || rafId) return;
      const animate = (ts: number) => {
        if (cancelled || !globe || !inView || !tabVisible) {
          rafId = 0;
          return;
        }
        if (!lowEnd || ts - lastFrameTs >= LOW_END_FRAME_INTERVAL_MS) {
          lastFrameTs = ts;
          phiRef.current += lowEnd ? 0.0038 : 0.0022;
          const sz = sizeRef();
          globe.update({
            phi: phiRef.current,
            theta: INITIAL_THETA,
            width: sz,
            height: sz,
          });
        }
        rafId = requestAnimationFrame(animate);
      };
      rafId = requestAnimationFrame(animate);
    };

    const onVisibility = () => {
      tabVisible = document.visibilityState !== 'hidden';
      if (!tabVisible) stopLoop();
      else startLoop(() => size);
    };

    let size = 320;

    const initGlobe = () => {
      if (cancelled) return;
      const rect = wrapper.getBoundingClientRect();
      if (rect.width <= 0) return;

      host.innerHTML = '';
      const canvas = document.createElement('canvas');
      canvas.setAttribute('aria-label', 'Auto-rotating 3D Earth globe');
      canvas.style.width = '100%';
      canvas.style.height = '100%';
      canvas.style.display = 'block';
      canvas.style.pointerEvents = 'none';
      host.appendChild(canvas);

      const getSize = () => {
        const r = wrapper.getBoundingClientRect();
        return Math.max(200, Math.round(Math.min(r.width, r.height || r.width)));
      };

      size = getSize();
      const dpr = lowEnd ? 1 : Math.min(window.devicePixelRatio || 1, 1.75);

      try {
        globe = createGlobe(canvas, {
          devicePixelRatio: dpr,
          width: size,
          height: size,
          phi: phiRef.current,
          theta: INITIAL_THETA,
          dark: 1,
          diffuse: 1.6,
          mapSamples: lowEnd ? 10000 : 20000,
          mapBrightness: 5.5,
          baseColor: [0.14, 0.21, 0.32],
          markerColor: [0.38, 0.65, 0.98],
          glowColor: [0.18, 0.35, 0.56],
          markers: [],
        });
      } catch {
        setFallbackStatic(true);
        return;
      }

      ro = new ResizeObserver(() => {
        const next = getSize();
        if (next !== size && globe) {
          size = next;
          globe.update({ width: size, height: size, phi: phiRef.current, theta: INITIAL_THETA });
        }
      });
      ro.observe(wrapper);

      if (typeof IntersectionObserver !== 'undefined') {
        io = new IntersectionObserver(
          (entries) => {
            inView = entries[0]?.isIntersecting ?? true;
            if (!inView) stopLoop();
            else startLoop(() => size);
          },
          { threshold: 0.05 },
        );
        io.observe(wrapper);
      }

      document.addEventListener('visibilitychange', onVisibility);
      startLoop(() => size);
    };

    const idleWin = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    const idleId = idleWin.requestIdleCallback
      ? idleWin.requestIdleCallback(initGlobe, { timeout: 300 })
      : window.setTimeout(initGlobe, 80);

    return () => {
      cancelled = true;
      if (idleWin.cancelIdleCallback) idleWin.cancelIdleCallback(idleId);
      else window.clearTimeout(idleId);
      stopLoop();
      document.removeEventListener('visibilitychange', onVisibility);
      io?.disconnect();
      ro?.disconnect();
      globe?.destroy();
      host.innerHTML = '';
    };
  }, [reducedMotion, isTabletOrDesktop]);

  return (
    <div
      ref={wrapperRef}
      className="relative w-[300px] h-[300px] md:w-[330px] md:h-[330px] lg:w-[400px] lg:h-[400px] xl:w-[440px] xl:h-[440px] aspect-square mx-auto shrink-0 pointer-events-none select-none"
    >
      {fallbackStatic ? (
        <div
          aria-label="Global Earth orbital illustration"
          className="w-full h-full rounded-full overflow-hidden border border-white/[0.10] bg-[#0B111C]"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/earth-orbital-pipeline.webp"
            alt="Orbital Earth view"
            width={960}
            height={720}
            decoding="async"
            className="w-full h-full object-cover object-center opacity-90"
          />
        </div>
      ) : (
        <div
          ref={hostRef}
          className="relative z-10 w-full h-full pointer-events-none select-none"
          style={{
            WebkitMaskImage: 'radial-gradient(circle, #000 79.2%, transparent 80.2%)',
            maskImage: 'radial-gradient(circle, #000 79.2%, transparent 80.2%)',
          }}
        />
      )}
    </div>
  );
}
