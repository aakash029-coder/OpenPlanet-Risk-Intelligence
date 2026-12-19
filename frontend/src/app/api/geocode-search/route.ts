import { NextRequest, NextResponse } from 'next/server';
import { getEngineBaseUrl } from '@/lib/engine';

interface UcdbSearchItem {
  ucdb_id: number;
  name: string;
  city_name: string;
  country_name: string;
  iso3: string;
  lat: number;
  lng: number;
  pop_2025: number;
  has_nominal_gdp?: boolean;
}

export async function GET(req: NextRequest) {
  const q = req.nextUrl.searchParams.get('q') ?? '';
  const limitRaw = req.nextUrl.searchParams.get('limit') ?? '10';
  const limit = Math.max(1, Math.min(25, Number(limitRaw) || 10));

  if (!q || q.trim().length < 2) {
    return NextResponse.json({ results: [] });
  }

  try {
    const engineBase = getEngineBaseUrl();
    const upstream = await fetch(
      `${engineBase}/api/cities/search?q=${encodeURIComponent(q.trim())}&limit=${limit}`,
      {
        method: 'GET',
        headers: {
          Accept: 'application/json',
          'User-Agent': 'OpenPlanet-Frontend/2.0',
        },
        cache: 'no-store',
      },
    );

    if (!upstream.ok) {
      return NextResponse.json({ results: [] }, { status: upstream.status });
    }

    const data = (await upstream.json()) as { results?: UcdbSearchItem[] };
    const items = Array.isArray(data.results) ? data.results : [];
    const results = items.map((item) => ({
      id: item.ucdb_id,
      name: item.city_name,
      display_name: item.name || `${item.city_name}, ${item.country_name}`,
      country: item.country_name,
      country_code: item.iso3,
      latitude: item.lat,
      longitude: item.lng,
      population: item.pop_2025,
      source: 'remote' as const,
    }));

    return NextResponse.json({ results });
  } catch {
    return NextResponse.json({ results: [] });
  }
}
