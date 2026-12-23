'use client';

import React, { useEffect, useRef, useState } from 'react';
import createGlobe from 'cobe';
import { usePrefersReducedMotion } from '@/hooks/usePrefersReducedMotion';

// Center initial globe view over Eurasia (~62°E, 22°N): phi = 270° - 62° = 208° (3.63 rad)
const INITIAL_PHI = (208 * Math.PI) / 180;
const INITIAL_THETA = 0.34;

export default function PlanetaryGlobe() {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const hostRef = useRef<HTMLDivElement | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const phiRef = useRef(INITIAL_PHI);
  const [isTabletOrDesktop, setIsTabletOrDesktop] = useState(false);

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

    let cancelled = false;
    let rafId = 0;
    let ro: ResizeObserver | null = null;
    let globe: ReturnType<typeof createGlobe> | null = null;

    const initGlobe = () => {
      if (cancelled) return;
      const rect = wrapper.getBoundingClientRect();
      if (rect.width <= 0) return;

      // Mount canvas imperatively so cobe v2's internal wrapper never conflicts with React cleanup.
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

      let size = getSize();
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);

      globe = createGlobe(canvas, {
        devicePixelRatio: dpr,
        width: size,
        height: size,
        phi: phiRef.current,
        theta: INITIAL_THETA,
        dark: 1,
        diffuse: 1.6,
        mapSamples: 20000,
        mapBrightness: 5.5,
        baseColor: [0.14, 0.21, 0.32],
        markerColor: [0.38, 0.65, 0.98],
        glowColor: [0.18, 0.35, 0.56],
        markers: [],
      });

      ro = new ResizeObserver(() => {
        const next = getSize();
        if (next !== size && globe) {
          size = next;
          globe.update({ width: size, height: size, phi: phiRef.current, theta: INITIAL_THETA });
        }
      });
      ro.observe(wrapper);

      const animate = () => {
        if (cancelled || !globe) return;
        phiRef.current += 0.0022;
        globe.update({
          phi: phiRef.current,
          theta: INITIAL_THETA,
          width: size,
          height: size,
        });
        rafId = requestAnimationFrame(animate);
      };

      if (!reducedMotion) {
        rafId = requestAnimationFrame(animate);
      }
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
      cancelAnimationFrame(rafId);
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
      <div
        ref={hostRef}
        className="relative z-10 w-full h-full pointer-events-none select-none"
        style={{
          // Keep the atmospheric Fresnel rim glow inside the sphere (r <= 80%),
          // while hard-clipping outer spillover light outside the horizon limb.
          WebkitMaskImage: 'radial-gradient(circle, #000 79.2%, transparent 80.2%)',
          maskImage: 'radial-gradient(circle, #000 79.2%, transparent 80.2%)',
        }}
      />
    </div>
  );
}
