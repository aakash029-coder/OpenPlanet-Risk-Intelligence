"""
scripts/prewarm_cache.py — Politely pre-warm OpenPlanet's live HF Space caches.

Warms BOTH `/api/compute` (SSP2-4.5 & SSP5-8.5, 2050) AND `/api/spatial-grid`
(ESA WorldCover 10 m `worldcover_h3_v2`) for the top 25 flagship global cities.
Skips fast when responses come back cached, and backs off automatically on HTTP 429.

Usage:
    python scripts/prewarm_cache.py
    python scripts/prewarm_cache.py --base-url https://albus2903-openplanet-engine.hf.space --delay 65
    python scripts/prewarm_cache.py --cities "Mumbai, India" "Cairo, Egypt"
"""
from __future__ import annotations

import argparse
import asyncio
import time
from typing import Optional

import httpx

DEFAULT_BASE_URL = "https://albus2903-openplanet-engine.hf.space"

FLAGSHIP_CITIES: list[tuple[str, float, float]] = [
    ("Mumbai, India", 19.0760, 72.8777),
    ("Delhi, India", 28.6139, 77.2090),
    ("Ahmedabad, India", 23.0225, 72.5714),
    ("Kolkata, India", 22.5726, 88.3639),
    ("Bengaluru, India", 12.9716, 77.5946),
    ("Chennai, India", 13.0827, 80.2707),
    ("London, United Kingdom", 51.5074, -0.1278),
    ("Moscow, Russia", 55.7558, 37.6173),
    ("Cairo, Egypt", 30.0444, 31.2357),
    ("Tokyo, Japan", 35.6762, 139.6503),
    ("New York, United States", 40.7128, -74.0060),
    ("Los Angeles, United States", 34.0522, -118.2437),
    ("Paris, France", 48.8566, 2.3522),
    ("Dubai, United Arab Emirates", 25.2048, 55.2708),
    ("Singapore, Singapore", 1.3521, 103.8198),
    ("Sydney, Australia", -33.8688, 151.2093),
    ("Phoenix, United States", 33.4484, -112.0740),
    ("Sao Paulo, Brazil", -23.5505, -46.6333),
    ("Lagos, Nigeria", 6.5244, 3.3792),
    ("Jakarta, Indonesia", -6.2088, 106.8456),
    ("Bangkok, Thailand", 13.7563, 100.5018),
    ("Seoul, South Korea", 37.5665, 126.9780),
    ("Istanbul, Turkey", 41.0082, 28.9784),
    ("Mexico City, Mexico", 19.4326, -99.1332),
    ("Karachi, Pakistan", 24.8607, 67.0011),
]


async def _post_with_backoff(
    client: httpx.AsyncClient,
    url: str,
    payload: dict,
    *,
    retry_wait_s: float = 90.0,
    max_attempts: int = 2,
) -> tuple[bool, float, bool]:
    """Return (ok, elapsed_s, likely_cached). Retries once after 90s on 503/429."""
    for attempt in range(1, max_attempts + 1):
        t0 = time.monotonic()
        resp = await client.post(url, json=payload)
        elapsed = time.monotonic() - t0
        if resp.status_code == 200:
            return True, elapsed, elapsed < 2.0
        if resp.status_code in (429, 503) and attempt < max_attempts:
            print(
                f"  [{resp.status_code}] transient error on {payload.get('city')} "
                f"({payload.get('ssp')}); waiting {retry_wait_s:.0f}s and retrying once…"
            )
            await asyncio.sleep(retry_wait_s)
            continue
        print(f"  [err {resp.status_code}] {url} {payload.get('city')} ({payload.get('ssp')}): {resp.text[:120]}")
        return False, elapsed, False
    return False, 0.0, False


async def _warm_spatial_grid(
    client: httpx.AsyncClient,
    base_url: str,
    city: str,
    lat: float,
    lng: float,
) -> tuple[bool, float, bool]:
    t0 = time.monotonic()
    resp = await client.get(
        f"{base_url}/api/spatial-grid",
        params={"city": city, "lat": lat, "lng": lng, "res": 8},
    )
    elapsed = time.monotonic() - t0
    if resp.status_code == 200:
        data = resp.json()
        return True, elapsed, bool(data.get("from_cache"))
    print(f"  [err {resp.status_code}] spatial-grid {city}: {resp.text[:120]}")
    return False, elapsed, False


def _select_cities(only: Optional[list[str]]) -> list[tuple[str, float, float]]:
    if not only:
        return FLAGSHIP_CITIES
    wanted = {c.split(",")[0].strip().lower() for c in only}
    selected = [entry for entry in FLAGSHIP_CITIES if entry[0].split(",")[0].strip().lower() in wanted]
    return selected


async def run_prewarm(base_url: str, delay_s: float, only: Optional[list[str]]) -> int:
    cities = _select_cities(only)
    if not cities:
        print("No matching flagship cities found for --cities.")
        return 1

    base = base_url.rstrip("/")
    ok_cities = 0
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        for idx, (city, lat, lng) in enumerate(cities, start=1):
            print(f"[{idx:02d}/{len(cities):02d}] {city}")

            # PredictionRequest requires year as a string ("2030"|"2040"|"2050")
            year_str = str(2050)
            c1_ok, c1_s, c1_cached = await _post_with_backoff(
                client,
                f"{base}/api/compute",
                {"city": city, "lat": lat, "lng": lng, "ssp": "SSP2-4.5", "year": year_str, "canopy": 0, "coolRoof": 0},
                retry_wait_s=90.0,
            )
            print(f"  compute SSP2-4.5: {'HIT' if c1_cached else 'WARM' if c1_ok else 'FAIL'} ({c1_s:.1f}s)")

            if not c1_ok:
                print("  skipping SSP5-8.5 for this city after SSP2-4.5 failure to protect quota.")
                c2_ok, c2_cached = False, False
            else:
                c2_ok, c2_s, c2_cached = await _post_with_backoff(
                    client,
                    f"{base}/api/compute",
                    {"city": city, "lat": lat, "lng": lng, "ssp": "SSP5-8.5", "year": year_str, "canopy": 0, "coolRoof": 0},
                    retry_wait_s=90.0,
                )
                print(f"  compute SSP5-8.5: {'HIT' if c2_cached else 'WARM' if c2_ok else 'FAIL'} ({c2_s:.1f}s)")

            sg_ok, sg_s, sg_cached = await _warm_spatial_grid(client, base, city, lat, lng)
            print(f"  spatial-grid v2 : {'HIT' if sg_cached else 'WARM' if sg_ok else 'FAIL'} ({sg_s:.1f}s)")

            if c1_ok and c2_ok and sg_ok:
                ok_cities += 1

            # Skip the 65s sleep whenever BOTH SSP2-4.5 and SSP5-8.5 were already cache HITs
            both_compute_hits = c1_ok and c1_cached and c2_ok and c2_cached
            if not both_compute_hits and (c1_ok or c2_ok) and idx < len(cities) and delay_s > 0:
                print(f"  sleeping {delay_s:.0f}s before next uncached city…")
                await asyncio.sleep(delay_s)

    print(f"\nPre-warm complete: {ok_cities}/{len(cities)} flagship cities fully warm at {base}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-warm OpenPlanet flagship cities on HF Space.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Target API base URL")
    parser.add_argument("--delay", type=float, default=65.0, help="Seconds to pause after cold fetches")
    parser.add_argument("--cities", nargs="*", help="Optional subset of flagship city names")
    args = parser.parse_args()
    return asyncio.run(run_prewarm(args.base_url, args.delay, args.cities))


if __name__ == "__main__":
    raise SystemExit(main())
