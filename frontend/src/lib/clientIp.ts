/**
 * Trusted client IP extraction for forwarding behind Vercel Edge / reverse proxies.
 *
 * Priority:
 *  1. `x-vercel-forwarded-for` (set by Vercel edge; ignores client-spoofed values)
 *  2. `x-real-ip`
 *  3. Rightmost public IP in `x-forwarded-for` (never blindly trusts leftmost spoofable hop)
 *
 * Deliberately ignores `cf-connecting-ip` so arbitrary clients cannot spoof buckets.
 */

function isPrivateOrProxyIp(raw: string): boolean {
  const s = raw.trim().toLowerCase();
  if (!s || s === '::1' || s === '::' || s.startsWith('fc') || s.startsWith('fd') || s.startsWith('fe80:')) {
    return true;
  }
  const v4 = s.startsWith('::ffff:') ? s.slice(7) : s;
  const parts = v4.split('.');
  if (parts.length !== 4) return false;
  const nums = parts.map((p) => Number(p));
  if (nums.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return true;
  const [a, b] = nums;
  if (a === 0 || a === 10 || a === 127) return true;
  if (a === 100 && b >= 64 && b <= 127) return true;
  if (a === 169 && b === 254) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a === 192 && b === 168) return true;
  return false;
}

function isValidIpSyntax(raw: string): boolean {
  const s = raw.trim();
  if (!s || s.length > 64) return false;
  return /^[0-9a-fA-F.:]+$/.test(s);
}

export function resolveTrustedClientIp(headers: Pick<Headers, 'get'>): string | null {
  const vercelIp = headers.get('x-vercel-forwarded-for')?.split(',')[0]?.trim();
  if (vercelIp && isValidIpSyntax(vercelIp)) {
    return vercelIp;
  }

  const realIp = headers.get('x-real-ip')?.trim();
  if (realIp && isValidIpSyntax(realIp)) {
    return realIp;
  }

  const xff = headers.get('x-forwarded-for');
  if (xff) {
    const hops = xff
      .split(',')
      .map((h) => h.trim())
      .filter(isValidIpSyntax)
      .reverse();
    const publicHop = hops.find((h) => !isPrivateOrProxyIp(h));
    if (publicHop) return publicHop;
    if (hops[0]) return hops[0];
  }

  return null;
}

export function buildForwardedIpHeaders(headers: Pick<Headers, 'get'>): Record<string, string> {
  const ip = resolveTrustedClientIp(headers);
  if (!ip) return {};
  return {
    'X-Forwarded-For': ip,
    'X-Real-IP': ip,
    'X-Vercel-Forwarded-For': ip,
  };
}
