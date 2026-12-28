import { NextRequest, NextResponse } from 'next/server';
import { getEngineBaseUrl } from '@/lib/engine';
import { isAllowedOpenMeteoUrl } from '@/lib/clientClimateFallback';
import { buildForwardedIpHeaders } from '@/lib/clientIp';

const ALLOWED_POST = new Set(['/api/predict', '/api/climate-risk', '/api/compute', '/api/analyst-summary']);
const ALLOWED_GET = new Set(['/health', '/api/geocode-search', '/api/thermal-lst', '/']);

const RATE_LIMIT_MESSAGE =
  'Climate data server is momentarily busy for uncached cities. Retry in ~45 seconds, or explore one of our 25 instant pre-loaded cities.';

function normalizeEndpoint(raw: unknown): string {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim().replace(/\/+$/, '');
  return trimmed || '/';
}

function sanitizeUpstreamMessage(status: number, rawText: string): { error: string; code?: string } {
  if (status === 429) {
    return { error: RATE_LIMIT_MESSAGE, code: 'RATE_LIMITED' };
  }
  const trimmed = rawText.trim();
  let extracted = '';
  if (trimmed.startsWith('{')) {
    try {
      const parsed = JSON.parse(trimmed) as { detail?: unknown; error?: unknown };
      if (typeof parsed.detail === 'string') extracted = parsed.detail;
      else if (typeof parsed.error === 'string') extracted = parsed.error;
    } catch {
      extracted = '';
    }
  }
  // Never leak URLs or raw JSON payloads into client error text
  const safe = extracted && !/https?:\/\//i.test(extracted) && !extracted.includes('{')
    ? extracted.replace(/^Scientific Data Unavailable:\s*/i, '').trim()
    : '';
  if (status === 503) {
    if (/rate[- ]?limit|429|too many requests/i.test(safe)) {
      return { error: RATE_LIMIT_MESSAGE, code: 'RATE_LIMITED' };
    }
    return {
      error: safe
        ? `Climate data temporarily unavailable for this city (${safe.slice(0, 140)}). Please retry shortly.`
        : 'Climate data is temporarily unavailable for this city. Please retry shortly or pick a pre-loaded city.',
      code: 'DATA_UNAVAILABLE',
    };
  }
  if (status === 504) {
    return { error: 'The climate data server took too long to respond. Please retry in a moment.', code: 'TIMEOUT' };
  }
  if (status === 422 && safe) {
    return { error: safe.slice(0, 180), code: 'INVALID_REQUEST' };
  }
  return {
    error: safe ? safe.slice(0, 180) : `Unable to load projection right now (HTTP ${status}). Please retry.`,
    code: 'ENGINE_ERROR',
  };
}

function formatProxyError(err: unknown): NextResponse {
  const errObj = err as { message?: string; name?: string; cause?: { code?: string; message?: string } };
  const causeCode = errObj?.cause?.code;
  const msg = errObj?.message ?? '';

  if (causeCode === 'ECONNREFUSED' || causeCode === 'ENOTFOUND' || msg.includes('fetch failed')) {
    return NextResponse.json(
      { error: 'Climate data server is temporarily unreachable. Please retry in a moment.', code: 'UNREACHABLE' },
      { status: 503 },
    );
  }
  if (errObj?.name === 'TimeoutError' || causeCode === 'UND_ERR_HEADERS_TIMEOUT') {
    return NextResponse.json(
      { error: 'The climate data server took too long to respond. Please retry in a moment.', code: 'TIMEOUT' },
      { status: 504 },
    );
  }
  return NextResponse.json(
    { error: 'Unable to reach the climate data server right now. Please retry.', code: 'PROXY_ERROR' },
    { status: 500 },
  );
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const endpoint = normalizeEndpoint(body?.endpoint);
    const payload = body?.payload ?? {};

    if (!ALLOWED_POST.has(endpoint)) {
      return NextResponse.json(
        { error: `Invalid or disallowed POST endpoint: '${endpoint}'` },
        { status: 400 },
      );
    }

    const engineBase = getEngineBaseUrl();
    const targetUrl = `${engineBase}${endpoint}`;
    const response = await fetch(targetUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'OpenPlanet-Frontend/2.0',
        ...buildForwardedIpHeaders(req.headers),
      },
      body: JSON.stringify(payload),
      cache: 'no-store',
      signal: AbortSignal.timeout(90000),
    });

    if (!response.ok) {
      const errorText = await response.text();
      if (response.status === 429) {
        const retryAfter = response.headers.get('retry-after') ?? '45';
        try {
          const parsed = JSON.parse(errorText) as {
            code?: unknown;
            cmip6_url?: unknown;
            era5_url?: unknown;
          };
          if (parsed?.code === 'CLIENT_FETCH_REQUIRED') {
            const safeCmip6Url = isAllowedOpenMeteoUrl(parsed.cmip6_url, 'cmip6_url')
              ? parsed.cmip6_url
              : undefined;
            const safeEra5Url = isAllowedOpenMeteoUrl(parsed.era5_url, 'era5_url')
              ? parsed.era5_url
              : undefined;
            if (safeCmip6Url || safeEra5Url) {
              return NextResponse.json(
                {
                  status: 429,
                  code: 'CLIENT_FETCH_REQUIRED',
                  error: RATE_LIMIT_MESSAGE,
                  retryAfter: Number(retryAfter) || 45,
                  ...(safeCmip6Url ? { cmip6_url: safeCmip6Url } : {}),
                  ...(safeEra5Url ? { era5_url: safeEra5Url } : {}),
                },
                {
                  status: 429,
                  headers: { 'Retry-After': retryAfter },
                },
              );
            }
          }
        } catch {
          // Fall through to standard sanitized 429 response
        }
      }
      const clean = sanitizeUpstreamMessage(response.status, errorText);
      const retryAfter = response.headers.get('retry-after') ?? (response.status === 429 ? '45' : null);
      const outStatus = clean.code === 'RATE_LIMITED' ? 429 : response.status;
      return NextResponse.json(
        { ...clean, ...(outStatus === 429 ? { retryAfter: Number(retryAfter) || 45 } : {}) },
        {
          status: outStatus,
          ...(retryAfter ? { headers: { 'Retry-After': retryAfter } } : {}),
        },
      );
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (err: unknown) {
    return formatProxyError(err);
  }
}

export async function GET(req: NextRequest) {
  try {
    const endpoint = normalizeEndpoint(req.nextUrl.searchParams.get('endpoint') ?? '/health');
    if (!ALLOWED_GET.has(endpoint)) {
      return NextResponse.json(
        { error: `Invalid or disallowed GET endpoint: '${endpoint}'` },
        { status: 400 },
      );
    }

    const engineBase = getEngineBaseUrl();
    const qs = new URLSearchParams();
    req.nextUrl.searchParams.forEach((val, key) => {
      if (key !== 'endpoint') qs.set(key, val);
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    const targetUrl = `${engineBase}${endpoint}${suffix}`;

    const response = await fetch(targetUrl, {
      method: 'GET',
      headers: {
        'Accept': 'application/json',
        'User-Agent': 'OpenPlanet-Frontend/2.0',
      },
      cache: 'no-store',
      signal: AbortSignal.timeout(20000),
    });

    if (!response.ok) {
      const errorText = await response.text();
      const clean = sanitizeUpstreamMessage(response.status, errorText);
      const outStatus = clean.code === 'RATE_LIMITED' ? 429 : response.status;
      return NextResponse.json(clean, { status: outStatus });
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (err: unknown) {
    return formatProxyError(err);
  }
}
