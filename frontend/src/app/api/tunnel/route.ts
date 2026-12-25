import { NextRequest, NextResponse } from 'next/server';

/**
 * /api/tunnel — Hardened server-side proxy for approved Open-Meteo / NASA POWER GET requests.
 * Enforces strict HTTPS hostname allowlist, redirect blocking (anti-SSRF), response size cap,
 * timeout, and per-IP sliding-window rate limiting.
 */
const ALLOWED_HOSTS = new Set([
  'api.open-meteo.com',
  'archive-api.open-meteo.com',
  'climate-api.open-meteo.com',
  'power.larc.nasa.gov',
]);

const MAX_RESPONSE_BYTES = 8 * 1024 * 1024; // 8 MB ceiling
const RATE_LIMIT_WINDOW_MS = 60_000;
const RATE_LIMIT_MAX_REQ = 60;
const ipHits = new Map<string, number[]>();

function getClientIp(req: NextRequest): string {
  const xff = req.headers.get('x-forwarded-for');
  if (xff) {
    const first = xff.split(',')[0]?.trim();
    if (first) return first;
  }
  return req.headers.get('x-real-ip')?.trim() || 'unknown';
}

function checkRateLimit(ip: string): { allowed: boolean; retryAfterSec: number } {
  const now = Date.now();
  const prev = (ipHits.get(ip) ?? []).filter((ts) => now - ts < RATE_LIMIT_WINDOW_MS);
  if (prev.length >= RATE_LIMIT_MAX_REQ) {
    const retryAfterSec = Math.max(1, Math.ceil((RATE_LIMIT_WINDOW_MS - (now - prev[0])) / 1000));
    ipHits.set(ip, prev);
    return { allowed: false, retryAfterSec };
  }
  prev.push(now);
  ipHits.set(ip, prev);
  if (ipHits.size > 5_000) {
    const firstKey = ipHits.keys().next().value;
    if (firstKey !== undefined) ipHits.delete(firstKey);
  }
  return { allowed: true, retryAfterSec: 0 };
}

export async function POST(req: NextRequest) {
  const ip = getClientIp(req);
  const rl = checkRateLimit(ip);
  if (!rl.allowed) {
    return NextResponse.json(
      { error: 'Too many requests to upstream proxy.' },
      { status: 429, headers: { 'Retry-After': String(rl.retryAfterSec) } },
    );
  }

  try {
    const body = (await req.json()) as { target_url?: unknown };
    const rawUrl = typeof body.target_url === 'string' ? body.target_url.trim() : '';

    if (!rawUrl || rawUrl.length > 2_048) {
      return NextResponse.json({ error: 'Invalid target URL' }, { status: 400 });
    }

    let parsed: URL;
    try {
      parsed = new URL(rawUrl);
    } catch {
      return NextResponse.json({ error: 'Malformed target URL' }, { status: 400 });
    }

    if (
      parsed.protocol !== 'https:' ||
      !ALLOWED_HOSTS.has(parsed.hostname.toLowerCase()) ||
      parsed.username ||
      parsed.password ||
      (parsed.port && parsed.port !== '443')
    ) {
      return NextResponse.json({ error: 'Target URL not in allowlist' }, { status: 403 });
    }

    const response = await fetch(parsed.toString(), {
      method: 'GET',
      redirect: 'error',
      headers: {
        'User-Agent': 'OpenPlanet-Engine/2.4 (Vercel Tunnel)',
        Accept: 'application/json',
      },
      cache: 'no-store',
      signal: AbortSignal.timeout(25_000),
    });

    const contentLength = Number(response.headers.get('content-length') || 0);
    if (Number.isFinite(contentLength) && contentLength > MAX_RESPONSE_BYTES) {
      return NextResponse.json({ error: 'Upstream response too large' }, { status: 502 });
    }

    const rawBuf = await response.arrayBuffer();
    if (rawBuf.byteLength > MAX_RESPONSE_BYTES) {
      return NextResponse.json({ error: 'Upstream response too large' }, { status: 502 });
    }
    const textData = new TextDecoder('utf-8').decode(rawBuf);

    const contentType = response.headers.get('content-type');
    if (contentType?.includes('application/json')) {
      const data = JSON.parse(textData);
      return NextResponse.json(data, { status: response.status });
    }

    return NextResponse.json(
      { error: 'Upstream returned non-JSON response', details: textData.slice(0, 500) },
      { status: response.status },
    );
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Unknown error';
    return NextResponse.json({ error: `Tunnel error: ${message}` }, { status: 502 });
  }
}
