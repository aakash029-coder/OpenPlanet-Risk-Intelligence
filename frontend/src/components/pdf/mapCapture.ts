/**
 * components/pdf/mapCapture.ts — Tightly framed 2× DPI 16:10 MapLibre H3 capture.
 *
 * Temporarily fits the camera symmetrically around the active H3 cluster bounds
 * (`padding: 20` on all 4 sides) so NO North/South city edge is clipped and no
 * wasted ocean surrounds the city, waits for `idle`/`render`, captures a crisp
 * 16:10 PNG data URL at 2× DPI (up to 1600×1000), and immediately restores the
 * user's exact previous camera (`center`, `zoom`, `bearing`, `pitch`).
 */

export type MapBounds = [[number, number], [number, number]];

export interface CapturableMapLibre {
  getCenter?: () => { lng: number; lat: number };
  getZoom?: () => number;
  getBearing?: () => number;
  getPitch?: () => number;
  fitBounds?: (bounds: MapBounds, opts?: Record<string, unknown>) => void;
  jumpTo?: (opts: Record<string, unknown>) => void;
  triggerRepaint?: () => void;
  redraw?: () => void;
  once?: (event: string, cb: () => void) => void;
  off?: (event: string, cb: () => void) => void;
  getCanvas?: () => HTMLCanvasElement | null;
}

function isCanvasNonBlank(canvas: HTMLCanvasElement): boolean {
  try {
    const sampleSize = 24;
    const probe = document.createElement('canvas');
    probe.width = sampleSize;
    probe.height = sampleSize;
    const ctx = probe.getContext('2d');
    if (!ctx) return true;
    ctx.drawImage(canvas, 0, 0, sampleSize, sampleSize);
    const data = ctx.getImageData(0, 0, sampleSize, sampleSize).data;
    let nonZeroAlpha = 0;
    let brightPixels = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] > 0) nonZeroAlpha++;
      if (data[i] + data[i + 1] + data[i + 2] > 24) brightPixels++;
    }
    return nonZeroAlpha > sampleSize && brightPixels > 2;
  } catch {
    return true;
  }
}

/**
 * Center-crop & scale the captured WebGL canvas to a crisp 16:10 landscape PNG
 * (1600×1000 max) matching the PDF cover hero frame cleanly.
 */
function toLandscape16x10Png(canvas: HTMLCanvasElement, targetWidth = 1600): string | null {
  try {
    const sw = canvas.width;
    const sh = canvas.height;
    if (!sw || !sh) return null;
    if (!isCanvasNonBlank(canvas)) return null;

    const targetAspect = 16 / 10;
    const srcAspect = sw / sh;
    let sx = 0;
    let sy = 0;
    let cropW = sw;
    let cropH = sh;
    if (srcAspect > targetAspect) {
      cropW = Math.round(sh * targetAspect);
      sx = Math.round((sw - cropW) / 2);
    } else if (srcAspect < targetAspect) {
      cropH = Math.round(sw / targetAspect);
      sy = Math.round((sh - cropH) / 2);
    }

    const outW = Math.min(targetWidth, Math.max(960, Math.round(cropW * 2)));
    const outH = Math.round(outW / targetAspect);
    const out = document.createElement('canvas');
    out.width = outW;
    out.height = outH;
    const ctx = out.getContext('2d');
    if (!ctx) {
      const raw = canvas.toDataURL('image/png');
      return raw && raw.length > 5000 ? raw : null;
    }
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(canvas, sx, sy, cropW, cropH, 0, 0, outW, outH);
    const dataUrl = out.toDataURL('image/png');
    return dataUrl && dataUrl.length > 5000 ? dataUrl : null;
  } catch {
    return null;
  }
}

export function computeHexBounds(positions: ReadonlyArray<[number, number]>): MapBounds | null {
  let minLng = Infinity;
  let maxLng = -Infinity;
  let minLat = Infinity;
  let maxLat = -Infinity;
  for (const [lng, lat] of positions) {
    if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
    if (lng < minLng) minLng = lng;
    if (lng > maxLng) maxLng = lng;
    if (lat < minLat) minLat = lat;
    if (lat > maxLat) maxLat = lat;
  }
  if (!Number.isFinite(minLng) || !Number.isFinite(minLat)) return null;
  return [
    [minLng, minLat],
    [maxLng, maxLat],
  ];
}

export async function captureMapLibrePng(
  mlMap: CapturableMapLibre | null | undefined,
  timeoutMs = 1800,
  bounds?: MapBounds | null,
): Promise<string | null> {
  if (!mlMap || typeof mlMap.getCanvas !== 'function') return null;

  const prevCamera =
    bounds && mlMap.getCenter && mlMap.getZoom && mlMap.jumpTo && mlMap.fitBounds
      ? {
          center: mlMap.getCenter(),
          zoom: mlMap.getZoom(),
          bearing: mlMap.getBearing?.() ?? 0,
          pitch: mlMap.getPitch?.() ?? 0,
        }
      : null;

  const restoreCamera = () => {
    if (prevCamera && mlMap.jumpTo) {
      try {
        mlMap.jumpTo({
          center: prevCamera.center,
          zoom: prevCamera.zoom,
          bearing: prevCamera.bearing,
          pitch: prevCamera.pitch,
          animate: false,
        });
      } catch {
        // ignore restore errors
      }
    }
  };

  if (bounds && mlMap.fitBounds) {
    try {
      mlMap.fitBounds(bounds, {
        padding: { top: 20, right: 20, bottom: 20, left: 20 },
        duration: 0,
        animate: false,
        bearing: 0,
        pitch: 0,
        maxZoom: 13.0,
      });
    } catch {
      // proceed with existing framing if fitBounds throws
    }
  }

  return new Promise<string | null>((resolve) => {
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const finish = () => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (mlMap.off) {
        try {
          mlMap.off('idle', finish);
          mlMap.off('render', onRender);
        } catch {
          // ignore cleanup errors
        }
      }
      const canvas = mlMap.getCanvas?.() ?? null;
      const png = canvas ? toLandscape16x10Png(canvas) : null;
      restoreCamera();
      resolve(png);
    };

    const onRender = () => {
      // Allow tiles one brief frame after initial fitBounds jump
      window.setTimeout(finish, 90);
    };

    if (typeof mlMap.once === 'function') {
      try {
        mlMap.once('idle', finish);
        mlMap.once('render', onRender);
      } catch {
        // fall through
      }
    }

    timer = setTimeout(finish, timeoutMs);

    try {
      mlMap.triggerRepaint?.();
      mlMap.redraw?.();
    } catch {
      finish();
    }

    if (typeof mlMap.once !== 'function') {
      finish();
    }
  });
}
