import { NextRequest, NextResponse } from 'next/server';
import { getEngineBaseUrl } from '@/lib/engine';

export async function POST(req: NextRequest) {
  const engineBase = getEngineBaseUrl();
  const targetUrl = `${engineBase}/api/export/pdf`;
  try {
    const payload = await req.json();
    const upstream = await fetch(targetUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/pdf',
        'User-Agent': 'OpenPlanet-Frontend/2.0',
      },
      body: JSON.stringify(payload),
      cache: 'no-store',
      signal: AbortSignal.timeout(90000),
    });

    if (!upstream.ok) {
      const text = await upstream.text();
      return NextResponse.json(
        { error: `PDF engine ${upstream.status}: ${text.slice(0, 240)}` },
        { status: upstream.status },
      );
    }

    const pdfBuffer = await upstream.arrayBuffer();
    const contentDisposition =
      upstream.headers.get('content-disposition') ??
      'attachment; filename="OpenPlanet_City_Risk_Dossier.pdf"';

    return new NextResponse(pdfBuffer, {
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Content-Disposition': contentDisposition,
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
      },
    });
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : 'PDF proxy failed';
    return NextResponse.json({ error: msg }, { status: 503 });
  }
}
