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
  const globeRef = useRef<ReturnType<typeof createGlobe> | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const [dragging, setDragging] = useState(false);

  const phiRef = useRef(INITIAL_PHI);
  const thetaRef = useRef(INITIAL_THETA);
  const velocityRef = useRef({ phi: 0, theta: 0 });
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({
    active: false,
    x: 0,
    y: 0,
  });

  useEffect(() => {
    const wrapper = wrapperRef.current;
    const host = hostRef.current;
    if (!wrapper || !host) return;

    // Mount canvas imperatively so cobe v2's internal wrapper never conflicts with React cleanup.
    host.innerHTML = '';
    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-label', 'Interactive geospatial 3D Earth globe');
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    canvas.style.touchAction = 'none';
    host.appendChild(canvas);

    const getSize = () => {
      const rect = wrapper.getBoundingClientRect();
      return Math.max(200, Math.round(Math.min(rect.width, rect.height || rect.width)));
    };

    let size = getSize();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const globe = createGlobe(canvas, {
      devicePixelRatio: dpr,
      width: size,
      height: size,
      phi: phiRef.current,
      theta: thetaRef.current,
      dark: 1,
      diffuse: 1.35,
      mapSamples: 22000,
      mapBrightness: 4.6,
      baseColor: [0.11, 0.16, 0.25],
      markerColor: [0.38, 0.65, 0.98],
      glowColor: [0.16, 0.32, 0.50],
      markers: [],
    });
    globeRef.current = globe;

    const ro = new ResizeObserver(() => {
      const next = getSize();
      if (next !== size) {
        size = next;
        globe.update({ width: size, height: size, phi: phiRef.current, theta: thetaRef.current });
      }
    });
    ro.observe(wrapper);

    let rafId = 0;
    const animate = () => {
      if (!dragRef.current.active) {
        phiRef.current += (reducedMotion ? 0 : 0.0025) + velocityRef.current.phi;
        thetaRef.current = Math.max(
          -0.65,
          Math.min(0.65, thetaRef.current + velocityRef.current.theta),
        );
        velocityRef.current.phi *= 0.92;
        velocityRef.current.theta *= 0.92;

        if (Math.abs(velocityRef.current.phi) < 1e-5) velocityRef.current.phi = 0;
        if (Math.abs(velocityRef.current.theta) < 1e-5) velocityRef.current.theta = 0;
      }

      globe.update({
        phi: phiRef.current,
        theta: thetaRef.current,
        width: size,
        height: size,
      });

      if (!reducedMotion || Math.abs(velocityRef.current.phi) > 0 || dragRef.current.active) {
        rafId = requestAnimationFrame(animate);
      }
    };

    if (!reducedMotion) {
      rafId = requestAnimationFrame(animate);
    }

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      globe.destroy();
      globeRef.current = null;
      host.innerHTML = '';
    };
  }, [reducedMotion]);

  return (
    <div
      ref={wrapperRef}
      className={`relative w-full aspect-square max-w-[260px] sm:max-w-[300px] md:max-w-[330px] lg:max-w-[420px] mx-auto select-none ${
        dragging ? 'cursor-grabbing' : 'cursor-grab'
      }`}
      onPointerDown={(e) => {
        dragRef.current = { active: true, x: e.clientX, y: e.clientY };
        velocityRef.current = { phi: 0, theta: 0 };
        setDragging(true);
        (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!dragRef.current.active) return;
        const dx = e.clientX - dragRef.current.x;
        const dy = e.clientY - dragRef.current.y;
        dragRef.current.x = e.clientX;
        dragRef.current.y = e.clientY;
        const dPhi = dx * 0.0065;
        const dTheta = dy * 0.0045;
        phiRef.current += dPhi;
        thetaRef.current = Math.max(-0.65, Math.min(0.65, thetaRef.current + dTheta));
        velocityRef.current = { phi: dPhi * 0.35, theta: dTheta * 0.25 };
        if (reducedMotion && globeRef.current) {
          globeRef.current.update({ phi: phiRef.current, theta: thetaRef.current });
        }
      }}
      onPointerUp={(e) => {
        dragRef.current.active = false;
        setDragging(false);
        (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
      }}
      onPointerCancel={() => {
        dragRef.current.active = false;
        setDragging(false);
      }}
    >
      <div
        ref={hostRef}
        className="relative z-10 w-full h-full"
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
