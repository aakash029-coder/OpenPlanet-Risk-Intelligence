#!/usr/bin/env python3
"""
scripts/build_ucdb_polygons.py — Build compact offline EC JRC GHS-UCDB R2024A polygon store.

Converts the official World Mollweide (ESRI:54009) urban-centre shapefile into a compact
WGS84 (EPSG:4326) ZSTD-compressed GeoParquet-like table (`climate_engine/data/ucdb_polygons.parquet`)
with pure 2D WKB geometry + precomputed bboxes + global DBF metadata columns.

No Git LFS needed (target <= 10 MB). Runtime reads require only `pyarrow` + pure-Python WKB.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SHP = Path("/tmp/ghsl_ucdb/GHS_UCDB_GLOBE_R2024A_UC_Boundaries.shp")
CITIES_PARQUET = REPO_ROOT / "climate_engine" / "data" / "cities_11k.parquet"
OUT_PARQUET = REPO_ROOT / "climate_engine" / "data" / "ucdb_polygons.parquet"
SIMPLIFY_TOL_DEG = 0.0008  # ~80-90 m at equator


def _extract_polygonal(geom: Any) -> Polygon | MultiPolygon | None:
    """Repair invalid geometry and strip non-polygonal artifacts."""
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        try:
            geom = shapely.make_valid(geom)
        except Exception:
            geom = geom.buffer(0)
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    polys: list[Polygon] = []
    for sub in getattr(geom, "geoms", []):
        if isinstance(sub, Polygon) and not sub.is_empty:
            polys.append(sub)
        elif isinstance(sub, MultiPolygon):
            polys.extend(p for p in sub.geoms if not p.is_empty)
    if not polys:
        return None
    return polys[0] if len(polys) == 1 else unary_union(polys)


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    return "" if s.lower() == "nan" else s


def _clean_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f:  # NaN
            return None
        return int(round(f))
    except Exception:
        return None


def main() -> int:
    shp_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SHP
    if not shp_path.exists():
        print(
            f"ERROR: Shapefile not found at {shp_path}\n"
            "Extract it first with:\n"
            '  mkdir -p /tmp/ghsl_ucdb && unzip -j -o /Users/aakash/Desktop/RR_THA_2026_675.zip '
            '"*GHS_UCDB_GLOBE_R2024A_UC_Boundaries.*" -d /tmp/ghsl_ucdb/',
            file=sys.stderr,
        )
        return 1

    t0 = time.perf_counter()
    print(f"Reading {shp_path} ...")
    gdf = gpd.read_file(shp_path)
    print(f"Loaded {len(gdf):,} polygons (CRS: {gdf.crs.name if gdf.crs else 'unknown'})")

    if gdf.crs is None:
        gdf = gdf.set_crs("ESRI:54009")
    gdf = gdf.to_crs("EPSG:4326")

    pq_ids: set[int] = set()
    if CITIES_PARQUET.exists():
        c_tbl = pq.read_table(CITIES_PARQUET, columns=["ucdb_id"])
        pq_ids = {int(round(float(v))) for v in c_tbl["ucdb_id"].to_pylist() if v is not None}

    rows: list[dict[str, Any]] = []
    repaired = 0
    dropped = 0

    for row in gdf.itertuples(index=False):
        raw_id = getattr(row, "ID_UC_G", None)
        uid = _clean_int(raw_id)
        if uid is None:
            dropped += 1
            continue

        geom = row.geometry
        if geom is None or geom.is_empty:
            dropped += 1
            continue
        if not geom.is_valid:
            repaired += 1
        geom = _extract_polygonal(geom)
        if geom is None or geom.is_empty:
            dropped += 1
            continue

        simp = geom.simplify(SIMPLIFY_TOL_DEG, preserve_topology=True)
        simp = _extract_polygonal(simp) or geom
        min_lng, min_lat, max_lng, max_lat = (float(x) for x in simp.bounds)
        # Clamp strictly to valid WGS84 range
        min_lng = max(-180.0, min(180.0, min_lng))
        max_lng = max(-180.0, min(180.0, max_lng))
        min_lat = max(-90.0, min(90.0, min_lat))
        max_lat = max(-90.0, min(90.0, max_lat))

        wkb = bytes(shapely.to_wkb(simp, output_dimension=2, byte_order=1, include_srid=False))
        area_val = getattr(row, "GC_UCA_", None)
        try:
            area_km2 = float(area_val) if area_val is not None and float(area_val) == float(area_val) else 0.0
        except Exception:
            area_km2 = 0.0

        cap_int = _clean_int(getattr(row, "GC_UCM_", None))
        rows.append({
            "id_uc_g0": uid,
            "geom_wkb": wkb,
            "min_lng": round(min_lng, 5),
            "min_lat": round(min_lat, 5),
            "max_lng": round(max_lng, 5),
            "max_lat": round(max_lat, 5),
            "area_km2": round(area_km2, 2),
            "alt_names": _clean_str(getattr(row, "GC_UCN_L", "")),
            "income_group": _clean_str(getattr(row, "GC_DEV_W", "")),
            "sdg_region": _clean_str(getattr(row, "GC_DEV_U", "")),
            "is_capital": bool(cap_int == 1) if cap_int is not None else False,
            "plausibility": _clean_str(getattr(row, "GC_PLS_", "")),
            "year_of_birth": _clean_int(getattr(row, "GC_UCB_YOB", None)),
        })

    rows.sort(key=lambda r: r["id_uc_g0"])
    matched_ids = {r["id_uc_g0"] for r in rows}

    schema = pa.schema([
        ("id_uc_g0", pa.int32()),
        ("geom_wkb", pa.binary()),
        ("min_lng", pa.float32()),
        ("min_lat", pa.float32()),
        ("max_lng", pa.float32()),
        ("max_lat", pa.float32()),
        ("area_km2", pa.float32()),
        ("alt_names", pa.string()),
        ("income_group", pa.string()),
        ("sdg_region", pa.string()),
        ("is_capital", pa.bool_()),
        ("plausibility", pa.string()),
        ("year_of_birth", pa.int16()),
    ])

    def _write_table(data_rows: list[dict[str, Any]]) -> float:
        tbl = pa.Table.from_pylist(data_rows, schema=schema)
        OUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(tbl, OUT_PARQUET, compression="zstd", compression_level=9)
        return OUT_PARQUET.stat().st_size / (1024 * 1024)

    size_mb = _write_table(rows)
    if size_mb > 10.0 and pq_ids:
        print(f"All {len(rows):,} rows = {size_mb:.2f} MB (>10 MB); filtering to cities_11k.parquet IDs ...")
        rows = [r for r in rows if r["id_uc_g0"] in pq_ids]
        matched_ids = {r["id_uc_g0"] for r in rows}
        size_mb = _write_table(rows)

    missing_pq = pq_ids - matched_ids
    elapsed = time.perf_counter() - t0
    print(f"Wrote {len(rows):,} polygons to {OUT_PARQUET} ({size_mb:.2f} MB, ZSTD)")
    print(f"Repaired invalid: {repaired:,} | Dropped empty: {dropped:,} | Runtime: {elapsed:.1f}s")
    if pq_ids:
        print(f"cities_11k.parquet coverage: {len(pq_ids) - len(missing_pq):,} / {len(pq_ids):,} ({100.0 * (len(pq_ids) - len(missing_pq)) / len(pq_ids):.2f}%)")
        if missing_pq:
            print(f"WARNING: missing IDs: {sorted(missing_pq)[:10]}", file=sys.stderr)
            return 2
    if size_mb > 10.0:
        print(f"WARNING: output file {size_mb:.2f} MB exceeds 10 MB budget", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
