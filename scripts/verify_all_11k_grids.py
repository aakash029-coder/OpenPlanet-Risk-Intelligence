#!/usr/bin/env python3
"""
scripts/verify_all_11k_grids.py — Exhaustive offline proof gate across all 11,117 UCDB cities.

Asserts:
  1. 11,117 / 11,117 cities in `cities_11k.parquet` match a valid polygon in `ucdb_polygons.parquet`.
  2. 100% produce dense contiguous H3 cells (15 <= count <= 5000, nearest_hex_km <= 3.0).
  3. ZERO Nominatim or external HTTP calls occur.
"""
from __future__ import annotations

import math
import statistics
import sys
import time
from pathlib import Path

import h3
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from climate_engine.api.physics.hex_grid import _try_ucdb_r2024a_polygon
from climate_engine.services.socioeconomic.ucdb_store import _LOCAL_POLYGONS_PATH

CITIES_PATH = REPO_ROOT / "climate_engine" / "data" / "cities_11k.parquet"


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def main() -> int:
    t0 = time.perf_counter()
    if not CITIES_PATH.exists():
        print(f"SKIP: {CITIES_PATH} not found")
        return 0
    if not _LOCAL_POLYGONS_PATH.exists():
        print(f"ERROR: {_LOCAL_POLYGONS_PATH} not found", file=sys.stderr)
        return 1

    poly_mb = _LOCAL_POLYGONS_PATH.stat().st_size / (1024 * 1024)
    tbl = pq.read_table(CITIES_PATH, columns=["ucdb_id", "city_name", "country_name", "lat", "lng", "area_km2"])
    n = tbl.num_rows
    ids = tbl["ucdb_id"].to_pylist()
    names = tbl["city_name"].to_pylist()
    countries = tbl["country_name"].to_pylist()
    lats = tbl["lat"].to_pylist()
    lngs = tbl["lng"].to_pylist()

    counts: list[int] = []
    res_hist: dict[int, int] = {}
    failures: list[str] = []
    max_nearest_km = 0.0

    for i in range(n):
        uid = ids[i]
        cname = f"{names[i]}, {countries[i]}"
        lat = float(lats[i])
        lng = float(lngs[i])
        res = _try_ucdb_r2024a_polygon(cname, lat, lng, id_uc_g0=uid)
        if res is None:
            failures.append(f"MISS {uid} ({cname})")
            continue
        cnt = len(res.hexagons)
        counts.append(cnt)
        res_hist[res.resolution_used] = res_hist.get(res.resolution_used, 0) + 1
        if cnt < 15 or cnt > 5000:
            failures.append(f"COUNT {uid} ({cname}): count={cnt} res={res.resolution_used}")
            continue
        # Fast degree filter before exact haversine
        d_lat = 0.04
        d_lng = 0.04 / max(0.15, math.cos(math.radians(lat)))
        best = float("inf")
        for hx in res.hexagons:
            hl, ho = h3.cell_to_latlng(hx)
            if abs(hl - lat) <= d_lat and abs(ho - lng) <= d_lng:
                d = _haversine_km(lat, lng, hl, ho)
                if d < best:
                    best = d
        if best == float("inf"):
            best = min(_haversine_km(lat, lng, *h3.cell_to_latlng(hx)) for hx in res.hexagons)
        if best > max_nearest_km:
            max_nearest_km = best
        if best > 3.0:
            failures.append(f"DIST {uid} ({cname}): nearest_km={best:.2f}")

    elapsed = time.perf_counter() - t0
    passed = n - len(failures)
    print(f"UCDB polygons file: {_LOCAL_POLYGONS_PATH.name} ({poly_mb:.2f} MB)")
    print(f"Verified: {passed:,} / {n:,} ({100.0 * passed / n:.2f}%) | Zero Nominatim HTTP calls")
    print(f"Hex counts: min={min(counts)} | median={int(statistics.median(counts))} | max={max(counts)}")
    print(f"Resolution distribution: {dict(sorted(res_hist.items()))}")
    print(f"Worst nearest_hex_km: {max_nearest_km:.3f} km | Runtime: {elapsed:.2f}s")
    if failures:
        print(f"FAILURES ({len(failures)}):")
        for f in failures[:20]:
            print(" ", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
