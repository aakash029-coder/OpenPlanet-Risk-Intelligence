import { NextRequest, NextResponse } from 'next/server';
import { getEngineBaseUrl } from '@/lib/engine';

const ALLOWED_POST = new Set(['/api/predict', '/api/climate-risk', '/api/compute', '/api/analyst-summary']);
const ALLOWED_GET = new Set(['/health', '/api/geocode-search', '/']);

function normalizeEndpoint(raw: unknown): string {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim().replace(/\/+$/, '');
  return trimmed || '/';
}

function formatProxyError(err: unknown, targetUrl: string): NextResponse {
  const errObj = err as { message?: string; name?: string; cause?: { code?: string; message?: string } };
  const causeCode = errObj?.cause?.code;
  const msg = errObj?.message ?? 'Proxy failed';

  if (causeCode === 'ECONNREFUSED' || causeCode === 'ENOTFOUND' || msg.includes('fetch failed')) {
    return NextResponse.json(
      { error: `Climate engine backend unavailable at ${targetUrl} (${causeCode ?? 'connection failed'})` },
      { status: 503 },
    );
  }
  if (errObj?.name === 'TimeoutError' || causeCode === 'UND_ERR_HEADERS_TIMEOUT') {
    return NextResponse.json(
      { error: `Climate engine request timed out at ${targetUrl}` },
      { status: 504 },
    );
  }
  return NextResponse.json({ error: msg }, { status: 500 });
}

export async function POST(req: NextRequest) {
  let targetUrl = `${getEngineBaseUrl()}/api/predict`;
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
    targetUrl = `${engineBase}${endpoint}`;
    const response = await fetch(targetUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'OpenPlanet-Frontend/2.0',
      },
      body: JSON.stringify(payload),
      cache: 'no-store',
      signal: AbortSignal.timeout(90000),
    });

    if (!response.ok) {
      const errorText = await response.text();
      return NextResponse.json(
        { error: `Engine ${response.status} (${targetUrl}): ${errorText.slice(0, 240)}` },
        { status: response.status },
      );
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (err: unknown) {
    return formatProxyError(err, targetUrl);
  }
}

export async function GET(req: NextRequest) {
  let targetUrl = `${getEngineBaseUrl()}/health`;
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
    targetUrl = `${engineBase}${endpoint}${suffix}`;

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
      return NextResponse.json(
        { error: `Engine ${response.status}: ${errorText.slice(0, 240)}` },
        { status: response.status },
      );
    }

    const data = await response.json();
    return NextResponse.json(data);
  } catch (err: unknown) {
    return formatProxyError(err, targetUrl);
  }
}
