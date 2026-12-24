/**
 * components/pdf/mapCapture.ts — Reliable 2× DPI MapLibre H3 canvas capture.
 *
 * Avoids black/blank WebGL frames by triggering a repaint and awaiting
 * `map.once('render', ...)` synchronously inside the draw loop (with a clean
 * timeout fallback and non-blank pixel sampling check).
 */

export interface CapturableMapLibre {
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
      const r = data[i];
      const g = data[i + 1];
      const b = data[i + 2];
      const a = data[i + 3];
      if (a > 0) nonZeroAlpha++;
      if (r + g + b > 24) brightPixels++;
    }
    return nonZeroAlpha > sampleSize && brightPixels > 2;
  } catch {
    return true;
  }
}

function toHighDpiPng(canvas: HTMLCanvasElement, targetWidth = 1400): string | null {
  try {
    if (!canvas.width || !canvas.height) return null;
    if (!isCanvasNonBlank(canvas)) return null;
    const ratio = canvas.width > 0 ? Math.min(2, Math.max(1, targetWidth / canvas.width)) : 1;
    if (ratio <= 1.05) {
      const raw = canvas.toDataURL('image/png');
      return raw && raw.length > 5000 ? raw : null;
    }
    const out = document.createElement('canvas');
    out.width = Math.round(canvas.width * ratio);
    out.height = Math.round(canvas.height * ratio);
    const ctx = out.getContext('2d');
    if (!ctx) {
      const raw = canvas.toDataURL('image/png');
      return raw && raw.length > 5000 ? raw : null;
    }
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(canvas, 0, 0, out.width, out.height);
    const dataUrl = out.toDataURL('image/png');
    return dataUrl && dataUrl.length > 5000 ? dataUrl : null;
  } catch {
    return null;
  }
}

export async function captureMapLibrePng(
  mlMap: CapturableMapLibre | null | undefined,
  timeoutMs = 1500,
): Promise<string | null> {
  if (!mlMap || typeof mlMap.getCanvas !== 'function') return null;

  return new Promise<string | null>((resolve) => {
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const finish = () => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (mlMap.off) {
        try {
          mlMap.off('render', onRender);
        } catch {
          // ignore listener cleanup errors
        }
      }
      const canvas = mlMap.getCanvas?.() ?? null;
      resolve(canvas ? toHighDpiPng(canvas) : null);
    };

    const onRender = () => {
      finish();
    };

    if (typeof mlMap.once === 'function') {
      try {
        mlMap.once('render', onRender);
      } catch {
        // fall through to timeout / direct capture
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
