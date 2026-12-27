/**
 * Browser-direct Open-Meteo fallback for cache-miss HTTP 429 responses.
 *
 * Strictly gated to out-of-cube coordinates, unsupported SSPs, or
 * `CLIMATE_CUBE_ENABLED=0` — never invoked when the backend serves offline
 * 11,117-city cube responses (`openplanet_cube_*`). When a cache miss hits
 * HTTP 429 from Open-Meteo's free tier, the browser fetches the validated
 * URL(s) directly once and writes them through to `/api/compute`
 * (`client_climate_payload`), populating Cloudflare R2 for all future requests.
 */

export interface ClientFetchUrls {
  cmip6_url?: string;
  era5_url?: string;
}

export interface CompactOpenMeteoPayload {
  daily: Record<string, unknown>;
  elevation?: number;
}

export interface ClientClimatePayload {
  cmip6?: CompactOpenMeteoPayload;
  era5?: CompactOpenMeteoPayload;
}

const ALLOWED_TARGETS: ReadonlyArray<{ kind: 'cmip6_url' | 'era5_url'; origin: string; pathname: string }> = [
  { kind: 'cmip6_url', origin: 'https://climate-api.open-meteo.com', pathname: '/v1/climate' },
  { kind: 'era5_url', origin: 'https://archive-api.open-meteo.com', pathname: '/v1/archive' },
];

export function isAllowedOpenMeteoUrl(raw: unknown, kind: 'cmip6_url' | 'era5_url'): raw is string {
  if (typeof raw !== 'string') return false;
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return false;
  }
  const spec = ALLOWED_TARGETS.find((t) => t.kind === kind);
  if (!spec) return false;
  return (
    parsed.protocol === 'https:' &&
    parsed.origin === spec.origin &&
    parsed.pathname === spec.pathname &&
    parsed.username === '' &&
    parsed.password === '' &&
    parsed.port === ''
  );
}

export function extractClientFetchUrls(errData: unknown): ClientFetchUrls | null {
  if (!errData || typeof errData !== 'object') return null;
  const obj = errData as Record<string, unknown>;
  if (obj.code !== 'CLIENT_FETCH_REQUIRED') return null;
  const out: ClientFetchUrls = {};
  if (isAllowedOpenMeteoUrl(obj.cmip6_url, 'cmip6_url')) {
    out.cmip6_url = obj.cmip6_url;
  }
  if (isAllowedOpenMeteoUrl(obj.era5_url, 'era5_url')) {
    out.era5_url = obj.era5_url;
  }
  return out.cmip6_url || out.era5_url ? out : null;
}

function compactOpenMeteoResponse(raw: unknown): CompactOpenMeteoPayload | null {
  if (!raw || typeof raw !== 'object') return null;
  const obj = raw as Record<string, unknown>;
  const daily = obj.daily;
  if (!daily || typeof daily !== 'object') return null;
  const times = (daily as Record<string, unknown>).time;
  if (!Array.isArray(times) || times.length === 0) return null;
  const compacted: CompactOpenMeteoPayload = { daily: daily as Record<string, unknown> };
  if (typeof obj.elevation === 'number' && Number.isFinite(obj.elevation)) {
    compacted.elevation = obj.elevation;
  }
  return compacted;
}

function createFetchSignal(callerSignal?: AbortSignal, timeoutMs = 30000): { signal: AbortSignal; cleanup: () => void } {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new Error('Open-Meteo browser fallback timed out')), timeoutMs);
  const onCallerAbort = () => controller.abort(callerSignal?.reason);
  if (callerSignal) {
    if (callerSignal.aborted) {
      controller.abort(callerSignal.reason);
    } else {
      callerSignal.addEventListener('abort', onCallerAbort, { once: true });
    }
  }
  return {
    signal: controller.signal,
    cleanup: () => {
      clearTimeout(timer);
      callerSignal?.removeEventListener('abort', onCallerAbort);
    },
  };
}

export async function fetchClientClimateFallback(
  urls: ClientFetchUrls,
  callerSignal?: AbortSignal,
  fetchImpl: typeof fetch = fetch,
): Promise<ClientClimatePayload> {
  const tasks: Array<Promise<[keyof ClientClimatePayload, CompactOpenMeteoPayload]>> = [];
  const { signal, cleanup } = createFetchSignal(callerSignal, 30000);

  const enqueue = (key: keyof ClientClimatePayload, urlKey: 'cmip6_url' | 'era5_url', url: string) => {
    if (!isAllowedOpenMeteoUrl(url, urlKey)) {
      throw new Error(`Refusing disallowed browser fallback URL for ${key}`);
    }
    tasks.push(
      (async () => {
        const resp = await fetchImpl(url, {
          method: 'GET',
          headers: { Accept: 'application/json' },
          cache: 'no-store',
          signal,
        });
        if (!resp.ok) {
          throw new Error(`Browser Open-Meteo ${key} fetch returned HTTP ${resp.status}`);
        }
        const json = await resp.json();
        const compacted = compactOpenMeteoResponse(json);
        if (!compacted) {
          throw new Error(`Browser Open-Meteo ${key} response missing daily series`);
        }
        return [key, compacted];
      })(),
    );
  };

  if (urls.cmip6_url) enqueue('cmip6', 'cmip6_url', urls.cmip6_url);
  if (urls.era5_url) enqueue('era5', 'era5_url', urls.era5_url);

  if (tasks.length === 0) {
    cleanup();
    throw new Error('No valid Open-Meteo fallback URLs supplied');
  }

  try {
    const entries = await Promise.all(tasks);
    const payload: ClientClimatePayload = {};
    for (const [k, v] of entries) {
      payload[k] = v;
    }
    return payload;
  } finally {
    cleanup();
  }
}

/**
 * Call `POST /api/engine` for `/api/compute`. If the backend returns HTTP 429
 * with `code: "CLIENT_FETCH_REQUIRED"`, fetch Open-Meteo directly from the
 * browser once and retry `/api/compute` with `client_climate_payload` attached.
 */
export async function fetchEngineComputeWithFallback(
  payload: Record<string, unknown>,
  signal?: AbortSignal,
  fetchImpl: typeof fetch = fetch,
): Promise<Response> {
  const initialRes = await fetchImpl('/api/engine', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({ endpoint: '/api/compute', payload }),
  });

  if (initialRes.status !== 429) {
    return initialRes;
  }

  let errData: unknown = null;
  try {
    errData = await initialRes.clone().json();
  } catch {
    return initialRes;
  }

  const urls = extractClientFetchUrls(errData);
  if (!urls) {
    return initialRes;
  }

  let clientClimatePayload: ClientClimatePayload;
  try {
    clientClimatePayload = await fetchClientClimateFallback(urls, signal, fetchImpl);
  } catch {
    // If browser abort occurred, propagate abort cleanly instead of showing a fake 429
    if (signal?.aborted) {
      throw signal.reason ?? new DOMException('Aborted', 'AbortError');
    }
    return initialRes;
  }

  return fetchImpl('/api/engine', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({
      endpoint: '/api/compute',
      payload: {
        ...payload,
        client_climate_payload: clientClimatePayload,
      },
    }),
  });
}
