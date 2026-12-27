"""
climate_engine/api/physics/hex_grid.py — H3 hex grid generation and UHI decay.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import h3
import httpx

from .utils import rate_limit_lock

logger = logging.getLogger(__name__)

_CITY_BOUNDS_PATH = os.path.join(os.path.dirname(__file__), "../../data/city_bounds.json")
_CITY_COORDS_PATH = os.path.join(os.path.dirname(__file__), "../../data/city_coords.json")
_CITY_POLYGONS_PATH = os.path.join(os.path.dirname(__file__), "../../data/city_polygons.json")
try:
    with open(_CITY_BOUNDS_PATH, "r") as _fb:
        _METRO_BOUNDS: dict = json.load(_fb)
    with open(_CITY_COORDS_PATH, "r") as _fc:
        _METRO_COORDS: dict = json.load(_fc)
except Exception:
    _METRO_BOUNDS = {}
    _METRO_COORDS = {}

try:
    with open(_CITY_POLYGONS_PATH, "r") as _fp:
        _CITY_POLYGONS: dict = json.load(_fp)
except Exception:
    _CITY_POLYGONS = {}


def _resolve_polygon_entry(key: str) -> Optional[dict]:
    entry = _CITY_POLYGONS.get(key)
    if not entry:
        return None
    if "alias" in entry:
        return _CITY_POLYGONS.get(entry["alias"])
    return entry


def _find_verified_city_polygon(
    city_name: str, center_lat: Optional[float], center_lng: Optional[float]
) -> Optional[dict]:
    """Match a city query or center coordinates against pre-loaded verified city polygons."""
    if not _CITY_POLYGONS:
        return None
    parts = [p.strip().lower() for p in city_name.split(",") if p.strip()]
    slug_city = re.sub(r"\s+", "_", re.sub(r"[^a-z0-9 ]", "", parts[0])) if parts else ""
    slug_full = re.sub(r"\s+", "_", re.sub(r"[^a-z0-9 ]", "", f"{parts[0]} {parts[-1]}")) if len(parts) >= 2 else ""

    if slug_full:
        resolved = _resolve_polygon_entry(slug_full)
        if resolved:
            return resolved
    for key in _CITY_POLYGONS:
        if slug_city and (key == slug_city or key.startswith(f"{slug_city}_")):
            resolved = _resolve_polygon_entry(key)
            if resolved:
                return resolved

    if center_lat is not None and center_lng is not None:
        best_entry = None
        best_d2 = 0.15 ** 2
        for key, raw in _CITY_POLYGONS.items():
            resolved = _resolve_polygon_entry(key)
            if not resolved:
                continue
            d2 = (float(resolved.get("center_lat", 999)) - center_lat) ** 2 + (float(resolved.get("center_lng", 999)) - center_lng) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best_entry = resolved
        if best_entry:
            return best_entry
    return None


def _find_verified_metro_bounds(
    city_name: str, center_lat: Optional[float], center_lng: Optional[float]
) -> Optional[dict]:
    """Match city query or downtown coordinates against verified metro bounding boxes."""
    parts = [p.strip().lower() for p in city_name.split(",") if p.strip()]
    slug_city = re.sub(r"\s+", "_", re.sub(r"[^a-z0-9 ]", "", parts[0])) if parts else ""
    slug_full = re.sub(r"\s+", "_", re.sub(r"[^a-z0-9 ]", "", f"{parts[0]} {parts[-1]}")) if len(parts) >= 2 else ""

    if slug_full and slug_full in _METRO_BOUNDS:
        return _METRO_BOUNDS[slug_full]
    for key, bbox in _METRO_BOUNDS.items():
        if slug_city and (key == slug_city or key.startswith(f"{slug_city}_")):
            return bbox

    if center_lat is not None and center_lng is not None:
        best_key = None
        best_d2 = 0.12 ** 2
        for key, coord in _METRO_COORDS.items():
            if key not in _METRO_BOUNDS:
                continue
            d2 = (float(coord.get("lat", 999)) - center_lat) ** 2 + (float(coord.get("lng", 999)) - center_lng) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best_key = key
        if best_key:
            return _METRO_BOUNDS[best_key]
    return None


# ── H3CoverageResult ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class H3CoverageResult:
    """H3 hexagon coverage result with methodology tracking."""

    hexagons: tuple[str, ...]
    coverage_method: str
    center_lat: float
    center_lng: float
    boundary_source: str
    coverage_area_km2: Optional[float] = None
    resolution_used: int = 9
    dropped_small_holes: bool = False


# ── GeoJSON coordinate extraction ─────────────────────────────────────────────

def _point_in_ring(lat: float, lng: float, ring: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon check over [lon, lat] GeoJSON ring."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersect = ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def _ring_min_dist_km(ring: list[list[float]], ref_lat: float, ref_lng: float) -> float:
    """Minimum surface distance (km) from a polygon ring to (ref_lat, ref_lng)."""
    if _point_in_ring(ref_lat, ref_lng, ring):
        return 0.0
    cos_lat = max(0.1, math.cos(math.radians(ref_lat)))
    min_d2 = float("inf")
    for pt in ring:
        dy = pt[1] - ref_lat
        dx = (pt[0] - ref_lng) * cos_lat
        d2 = dx * dx + dy * dy
        if d2 < min_d2:
            min_d2 = d2
    return math.sqrt(min_d2) * 111.0 if min_d2 < float("inf") else float("inf")


def _filter_contiguous_urban_polygons(
    geojson: dict,
    center_lat: Optional[float],
    center_lng: Optional[float],
    max_island_dist_km: float = 45.0,
) -> dict:
    """
    Strip distant offshore islands (e.g., Tokyo's Izu/Ogasawara chains) from
    MultiPolygon city boundaries while retaining mainland cores and nearby bay/harbor islands.
    """
    if geojson.get("type") != "MultiPolygon":
        return geojson
    coords = geojson.get("coordinates", [])
    polys = [poly for poly in coords if poly and poly[0] and len(poly[0]) >= 4]
    if len(polys) <= 1:
        return geojson

    if center_lat is not None and center_lng is not None and (
        abs(center_lat) >= 0.001 or abs(center_lng) >= 0.001
    ):
        ref_lat, ref_lng = float(center_lat), float(center_lng)
    else:
        largest = max(polys, key=lambda p: _estimate_polygon_area_km2(p[0]))
        ref_lat = sum(pt[1] for pt in largest[0]) / len(largest[0])
        ref_lng = sum(pt[0] for pt in largest[0]) / len(largest[0])

    scored: list[tuple[float, float, list]] = []
    for poly in polys:
        dist_km = _ring_min_dist_km(poly[0], ref_lat, ref_lng)
        area_km2 = _estimate_polygon_area_km2(poly[0])
        scored.append((dist_km, -area_km2, poly))

    scored.sort(key=lambda item: (item[0] > 0.0, item[0], item[1]))
    primary_dist, _, primary_poly = scored[0]

    kept: list = [primary_poly]
    for dist_km, _, poly in scored[1:]:
        if dist_km <= max_island_dist_km:
            kept.append(poly)

    if len(kept) < len(polys):
        logger.info(
            "[hex_grid] Filtered MultiPolygon offshore islands (>%.0f km): kept %d/%d polygons near (%.4f, %.4f)",
            max_island_dist_km, len(kept), len(polys), ref_lat, ref_lng,
        )

    if len(kept) == 1:
        return {"type": "Polygon", "coordinates": kept[0]}
    return {"type": "MultiPolygon", "coordinates": kept}


def _extract_polygon_rings(geojson: dict) -> list[list[list[float]]]:
    """Extract outer coordinate rings from GeoJSON Polygon or MultiPolygon."""
    geom_type = geojson.get("type", "")
    coords = geojson.get("coordinates", [])

    if geom_type == "Polygon":
        if coords and coords[0]:
            return [coords[0]]
    elif geom_type == "MultiPolygon":
        # Sort rings largest-first and retain up to top 8 contiguous urban landmasses
        rings = [poly[0] for poly in coords if poly and poly[0] and len(poly[0]) >= 4]
        rings.sort(key=_estimate_polygon_area_km2, reverse=True)
        if rings:
            return rings[:8]

    raise ValueError(f"Unsupported geometry type: {geom_type}")


def _extract_polygon_coords(geojson: dict) -> list[list[float]]:
    """Extract largest outer polygon ring from GeoJSON Polygon or MultiPolygon."""
    return _extract_polygon_rings(geojson)[0]


# ── Adaptive H3 Resolution ────────────────────────────────────────────────────

_H3_CELL_AREA_KM2: dict[int, float] = {
    9: 0.1053,
    8: 0.7373,
    7: 5.1609,
    6: 36.1290,
}
_HEX_OVERFLOW_THRESHOLD = 7_500
_HEX_HARD_CAP           = 8_000
_HEX_RESOLUTION_MIN     = 6
_MIN_VIABLE_HEXES       = 19  # H3 grid_disk(k=2) guarantees viable coverage on tiny islands/coasts


def _estimate_polygon_area_km2(coords: list[list[float]]) -> float:
    """
    Shoelace area over [lon, lat] GeoJSON pairs, projected to km² via centre-latitude.
    Fast O(n) estimate — no external dependencies.
    """
    n = len(coords)
    if n < 3:
        return 0.0
    area_deg2 = 0.0
    for i in range(n - 1):
        area_deg2 += coords[i][0] * coords[i + 1][1]
        area_deg2 -= coords[i + 1][0] * coords[i][1]
    area_deg2 = abs(area_deg2) / 2.0
    lat_c   = sum(c[1] for c in coords) / n
    lat_rad = math.radians(lat_c)
    return area_deg2 * 110.574 * (111.32 * math.cos(lat_rad))


def _adaptive_polyfill(
    geo_dict: dict,
    coords: list[list[float]],
    start_resolution: int = 9,
) -> tuple[set, int]:
    """
    Run h3.polyfill at the highest resolution whose estimated cell count stays
    within _HEX_OVERFLOW_THRESHOLD. Never executes an over-budget polyfill.

    Returns (hex_set, resolution_used).
    """
    area_km2   = _estimate_polygon_area_km2(coords)
    chosen_res = _HEX_RESOLUTION_MIN

    for res in range(start_resolution, _HEX_RESOLUTION_MIN - 1, -1):
        cell_area = _H3_CELL_AREA_KM2.get(res, _H3_CELL_AREA_KM2[9])
        estimated = int(area_km2 / cell_area) if cell_area > 0 else 0
        if estimated <= _HEX_OVERFLOW_THRESHOLD or res == _HEX_RESOLUTION_MIN:
            chosen_res = res
            break

    if chosen_res < start_resolution:
        logger.warning(
            "[hex_grid] Resolution %d overflow detected. "
            "Stepping down resolution to balance compute constraints. "
            "(polygon %.1f km² → using Resolution %d)",
            start_resolution, area_km2, chosen_res,
        )

    outer_latlng = [(c[1], c[0]) for c in coords]
    poly = h3.LatLngPoly(outer_latlng)
    hex_set = set(h3.h3shape_to_cells(poly, chosen_res))
    return hex_set, chosen_res


_MAX_URBAN_HEX_RADIUS_KM = 52.0


def _cap_hexagons(
    hexagons: list[str],
    cap: int = _HEX_HARD_CAP,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
) -> list[str]:
    """
    Keep cells within an urban metropolitan radius (`_MAX_URBAN_HEX_RADIUS_KM`) and
    cap cell count for lightweight JSON payloads while preserving the urban core.
    Prevents giant province/emirate/rainforest administrative boundaries or distant
    archipelagos from placing heat hexagons 100+ km outside the urban footprint.
    """
    if center_lat is not None and center_lng is not None and hexagons:
        cos_lat = max(0.1, math.cos(math.radians(center_lat)))

        def _dist2(hx: str) -> float:
            h_lat, h_lng = h3.cell_to_latlng(hx)
            d_lat = h_lat - center_lat
            d_lng = (h_lng - center_lng) * cos_lat
            return d_lat * d_lat + d_lng * d_lng

        # Approximate km via equirectangular projection (1 deg lat ~= 111.0 km)
        max_r_deg2 = (_MAX_URBAN_HEX_RADIUS_KM / 111.0) ** 2
        within_urban = [hx for hx in hexagons if _dist2(hx) <= max_r_deg2]
        if len(within_urban) >= 15:
            hexagons = within_urban
        if len(hexagons) <= cap:
            return hexagons
        return sorted(hexagons, key=_dist2)[:cap]
    if len(hexagons) <= cap:
        return hexagons
    hexagons.sort()
    stride = max(1, len(hexagons) // cap)
    return hexagons[::stride][:cap]


def _ensure_minimum_hex_disk(
    hex_set: set[str], center_lat: float, center_lng: float, resolution: int
) -> list[str]:
    """Guarantee at least _MIN_VIABLE_HEXES and presence of core ring around the city center."""
    center_cell = h3.latlng_to_cell(center_lat, center_lng, resolution)
    if len(hex_set) < _MIN_VIABLE_HEXES:
        disk = set(h3.grid_disk(center_cell, 4))  # 61 cells (~6 km² at res 9)
        hex_set = hex_set | disk
    else:
        # Ensure at least the 7-cell downtown center ring is present alongside the boundary
        hex_set = hex_set | set(h3.grid_disk(center_cell, 1))
    return _cap_hexagons(list(hex_set), center_lat=center_lat, center_lng=center_lng)


_BOUNDARY_CACHE_DIR = Path(os.environ.get("OPENPLANET_BOUNDARY_CACHE_DIR", "/tmp/openplanet_boundary_cache"))
_BOUNDARY_MEM_CACHE: dict[str, H3CoverageResult] = {}


def _boundary_cache_key(city_name: str, resolution: int, center_lat: Optional[float], center_lng: Optional[float]) -> str:
    norm = re.sub(r"\s+", " ", city_name.strip().lower())
    lat_s = f"{float(center_lat):.3f}" if center_lat is not None else "none"
    lng_s = f"{float(center_lng):.3f}" if center_lng is not None else "none"
    digest = hashlib.sha256(f"v2|{norm}|{resolution}|{lat_s}|{lng_s}".encode("utf-8")).hexdigest()[:16]
    return f"h3cov_{digest}"


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _hexagons_cover_center(
    hexagons: tuple[str, ...] | list[str],
    center_lat: float,
    center_lng: float,
    max_km: float = 5.0,
) -> bool:
    """Return True if at least one hex centroid lies within `max_km` of (center_lat, center_lng)."""
    if not hexagons:
        return False
    # Fast degree bounding filter before exact haversine
    d_lat = max_km / 110.5
    d_lng = max_km / (111.0 * max(0.15, math.cos(math.radians(center_lat))))
    for hx in hexagons:
        try:
            h_lat, h_lng = h3.cell_to_latlng(hx)
        except Exception:
            continue
        if abs(h_lat - center_lat) <= d_lat and abs(h_lng - center_lng) <= d_lng:
            if _haversine_km(h_lat, h_lng, center_lat, center_lng) <= max_km:
                return True
    return False


def _polygon_candidate_is_valid(
    candidate: dict,
    ref_lat: float,
    ref_lng: float,
    max_touch_dist_km: float = 3.0,
    max_centroid_offset_km: float = 25.0,
    ucdb_area_km2: Optional[float] = None,
) -> bool:
    """
    3-way city polygon gate rejecting:
      1. Off-center / degenerate polygons (must contain point within <=3 km, centroid <=25 km).
      2. Bloated province/region polygons (> max(4.5 * ucdb_area_km2, 2500.0) km²).
      3. Tiny single-ward polygons (< max(0.15 * ucdb_area_km2, 12.0) km²).
    """
    gj = candidate.get("geojson") or {}
    gtype = gj.get("type")
    if gtype not in ("Polygon", "MultiPolygon"):
        return False
    try:
        rings = _extract_polygon_rings(gj)
    except Exception:
        return False
    if not rings:
        return False

    # 1. Must contain (ref_lat, ref_lng) or touch within max_touch_dist_km
    min_dist = min(_ring_min_dist_km(ring, ref_lat, ref_lng) for ring in rings)
    if min_dist > max_touch_dist_km:
        return False

    # 2. Centroid-offset & degenerate strip aspect/fill-ratio check on primary ring
    primary = max(rings, key=_estimate_polygon_area_km2)
    poly_area = _estimate_polygon_area_km2(primary)
    total_area = sum(_estimate_polygon_area_km2(r) for r in rings)
    lons = [pt[0] for pt in primary]
    lats = [pt[1] for pt in primary]
    poly_c_lat = sum(lats) / len(lats)
    poly_c_lng = sum(lons) / len(lons)
    centroid_offset_km = _haversine_km(poly_c_lat, poly_c_lng, ref_lat, ref_lng)

    if centroid_offset_km > max_centroid_offset_km:
        return False

    bbox_lat_km = abs(max(lats) - min(lats)) * 110.574
    bbox_lng_km = abs(max(lons) - min(lons)) * 111.32 * max(0.15, math.cos(math.radians(ref_lat)))
    bbox_area = bbox_lat_km * bbox_lng_km
    if bbox_area > 0 and (poly_area / bbox_area) < 0.15 and centroid_offset_km > 10.0:
        return False

    # 3. Size gate against GHS-UCDB urban area (reject province sprawl & tiny single wards)
    if ucdb_area_km2 is not None and float(ucdb_area_km2) > 0.0:
        u_area = float(ucdb_area_km2)
        max_allowed = max(4.5 * u_area, 2500.0)
        min_allowed = max(0.15 * u_area, 12.0)
        if total_area > max_allowed:
            return False
        if u_area >= 20.0 and total_area < min_allowed:
            return False

    return True


def _is_valid_city_polygon(
    geom: dict,
    ref_lat: float,
    ref_lng: float,
    ucdb_area_km2: Optional[float] = None,
    max_touch_dist_km: float = 3.0,
    max_centroid_offset_km: float = 25.0,
) -> bool:
    """Reusable 3-way centroid, province-cap, and tiny-ward validator for GeoJSON polygons."""
    return _polygon_candidate_is_valid(
        {"geojson": geom},
        ref_lat,
        ref_lng,
        max_touch_dist_km=max_touch_dist_km,
        max_centroid_offset_km=max_centroid_offset_km,
        ucdb_area_km2=ucdb_area_km2,
    )


async def _fetch_nominatim_reverse_boundary(
    lat: float,
    lng: float,
    headers: dict[str, str],
    ucdb_area_km2: Optional[float] = None,
) -> Optional[dict]:
    """
    Option 2 fallback: resolve the enclosing city/municipality OSM boundary via
    Nominatim /reverse (zoom=10, then zoom=11) with strict <=5s timeout, validating
    through `_is_valid_city_polygon(geom, lat, lng, ucdb_area_km2)`.
    """
    for zoom in (10, 11):
        rev_url = (
            f"https://nominatim.openstreetmap.org/reverse"
            f"?lat={lat}&lon={lng}&zoom={zoom}&polygon_geojson=1&addressdetails=1&format=jsonv2"
        )
        try:
            async with rate_limit_lock:
                async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                    resp = await client.get(rev_url, headers=headers)
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
            gj = data.get("geojson") if isinstance(data, dict) else None
            if isinstance(gj, dict) and _is_valid_city_polygon(gj, lat, lng, ucdb_area_km2=ucdb_area_km2):
                logger.info(
                    "[hex_grid] Reverse-geocode boundary (zoom=%d) accepted for (%.4f, %.4f): %s",
                    zoom, lat, lng, data.get("display_name", "")[:80],
                )
                return data
        except Exception as exc:
            logger.debug("[hex_grid] Nominatim /reverse zoom=%d failed for (%.4f, %.4f): %s", zoom, lat, lng, exc)
    return None


def _read_boundary_cache(
    key: str,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
) -> Optional[H3CoverageResult]:
    has_center = (
        center_lat is not None
        and center_lng is not None
        and (abs(center_lat) >= 0.001 or abs(center_lng) >= 0.001)
    )
    mem = _BOUNDARY_MEM_CACHE.get(key)
    if mem is not None:
        if not has_center or _hexagons_cover_center(mem.hexagons, float(center_lat), float(center_lng)):
            return mem
        _BOUNDARY_MEM_CACHE.pop(key, None)
    path = _BOUNDARY_CACHE_DIR / f"{key}.json"
    try:
        if path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("hexagons"):
                hexs = tuple(d["hexagons"])
                if has_center and not _hexagons_cover_center(hexs, float(center_lat), float(center_lng)):
                    logger.warning("[hex_grid] Discarding stale off-center boundary cache %s", key)
                    return None
                res = H3CoverageResult(
                    hexagons=hexs,
                    coverage_method=str(d["coverage_method"]),
                    center_lat=float(d["center_lat"]),
                    center_lng=float(d["center_lng"]),
                    boundary_source=str(d["boundary_source"]),
                    coverage_area_km2=float(d["coverage_area_km2"]) if d.get("coverage_area_km2") is not None else None,
                    resolution_used=int(d.get("resolution_used", 9)),
                )
                _BOUNDARY_MEM_CACHE[key] = res
                return res
    except Exception:
        pass
    return None


def _write_boundary_cache(key: str, res: H3CoverageResult) -> None:
    if not res.hexagons or res.boundary_source == "core_hex_disk":
        return
    _BOUNDARY_MEM_CACHE[key] = res
    if len(_BOUNDARY_MEM_CACHE) > 256:
        _BOUNDARY_MEM_CACHE.pop(next(iter(_BOUNDARY_MEM_CACHE)))
    try:
        _BOUNDARY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "hexagons": list(res.hexagons),
            "coverage_method": res.coverage_method,
            "center_lat": res.center_lat,
            "center_lng": res.center_lng,
            "boundary_source": res.boundary_source,
            "coverage_area_km2": res.coverage_area_km2,
            "resolution_used": res.resolution_used,
        }
        (_BOUNDARY_CACHE_DIR / f"{key}.json").write_text(json.dumps(payload), encoding="utf-8")
    except Exception:
        pass


async def _try_satellite_urban_footprint(
    city_name: str,
    center_lat: float,
    center_lng: float,
    ucdb_area_km2: Optional[float],
    resolution: int,
) -> Optional[H3CoverageResult]:
    """Tier-3 ESA WorldCover 10m satellite urban flood-fill (organic, zero-circle fallback)."""
    try:
        from climate_engine.services.worldcover_service import (
            choose_adaptive_h3_res,
            extract_satellite_urban_footprint_live,
        )

        flood_res = choose_adaptive_h3_res(ucdb_area_km2) if ucdb_area_km2 else min(resolution, 8)
        cells = await extract_satellite_urban_footprint_live(
            center_lat, center_lng, ucdb_area_km2=ucdb_area_km2, res=flood_res
        )
        if cells and _hexagons_cover_center(cells, center_lat, center_lng, max_km=5.0):
            cell_area = _H3_CELL_AREA_KM2.get(flood_res, 0.7373)
            logger.info(
                "[hex_grid] Satellite WorldCover urban footprint for '%s': %d hexagons (res %d, ~%.1f km²)",
                city_name, len(cells), flood_res, len(cells) * cell_area,
            )
            return H3CoverageResult(
                hexagons=tuple(cells),
                coverage_method="satellite_worldcover_footprint",
                center_lat=center_lat,
                center_lng=center_lng,
                boundary_source="satellite_worldcover_footprint",
                coverage_area_km2=round(len(cells) * cell_area, 2),
                resolution_used=flood_res,
            )
    except Exception as exc:
        logger.debug("[hex_grid] Satellite WorldCover footprint unavailable for '%s': %s", city_name, exc)
    return None


def choose_ucdb_h3_res(area_km2: float) -> int:
    """
    Adaptive H3 resolution for official GHS-UCDB R2024A urban polygons:
      - area_km2 <= 180   -> res 9 (~0.105 km²/hex)
      - 180 < area <= 2500 -> res 8 (~0.737 km²/hex)
      - area_km2 > 2500   -> res 7 (~5.16 km²/hex)
    """
    a = float(area_km2 or 0.0)
    if a > 2500.0:
        return 7
    if a > 180.0:
        return 8
    return 9


def _ring_geodesic_area_km2(ring: list[list[float]]) -> float:
    """Fast planar shoelace area in km² over [lon, lat] ring (111.32 km/deg, cos mean lat)."""
    n = len(ring)
    if n < 4:
        return 0.0
    mean_lat = sum(float(pt[1]) for pt in ring) / n
    cos_lat = max(0.05, math.cos(math.radians(mean_lat)))
    area_deg2 = 0.0
    for i in range(n - 1):
        x0, y0 = float(ring[i][0]), float(ring[i][1])
        x1, y1 = float(ring[i + 1][0]), float(ring[i + 1][1])
        area_deg2 += x0 * y1 - x1 * y0
    return (abs(area_deg2) * 0.5) * 111.32 * (111.32 * cos_lat)


def _filter_small_polygon_holes(geojson: dict, max_hole_km2: float = 60.0) -> tuple[dict, bool]:
    """
    Drop small/medium interior holes (<= max_hole_km2, e.g. airports & urban parks) so
    ESA WorldCover 10m classifies them cleanly (paved airports/parks kept, real lakes/rivers
    masked), while preserving massive rural floodplain holes (> max_hole_km2).
    """
    gtype = geojson.get("type")
    coords = geojson.get("coordinates") or []
    dropped_any = False

    def _filter_poly(poly_rings: list) -> list:
        nonlocal dropped_any
        if len(poly_rings) <= 1:
            return poly_rings
        kept = [poly_rings[0]]
        for hole in poly_rings[1:]:
            if not hole or len(hole) < 4:
                continue
            if _ring_geodesic_area_km2(hole) <= max_hole_km2:
                dropped_any = True
            else:
                kept.append(hole)
        return kept

    if gtype == "Polygon":
        if not coords:
            return geojson, False
        return {"type": "Polygon", "coordinates": _filter_poly(coords)}, dropped_any
    if gtype == "MultiPolygon":
        new_polys = [_filter_poly(poly) for poly in coords if poly]
        return {"type": "MultiPolygon", "coordinates": new_polys}, dropped_any
    return geojson, False


def _polyfill_geojson_to_cells(geojson: dict, res: int) -> set[str]:
    """Convert GeoJSON Polygon/MultiPolygon (with optional holes) into H3 cell indices."""
    gtype = geojson.get("type")
    coords = geojson.get("coordinates") or []
    polys = [coords] if gtype == "Polygon" else coords if gtype == "MultiPolygon" else []
    cells: set[str] = set()
    for poly_rings in polys:
        if not poly_rings or len(poly_rings[0]) < 4:
            continue
        outer = [(float(pt[1]), float(pt[0])) for pt in poly_rings[0]]
        holes = [
            [(float(pt[1]), float(pt[0])) for pt in h]
            for h in poly_rings[1:]
            if h and len(h) >= 4
        ]
        try:
            shape = h3.LatLngPoly(outer, *holes) if holes else h3.LatLngPoly(outer)
            cells.update(h3.h3shape_to_cells(shape, res))
        except Exception:
            try:
                cells.update(h3.h3shape_to_cells(h3.LatLngPoly(outer), res))
            except Exception:
                continue
    return cells


def _try_ucdb_r2024a_polygon(
    city_name: str,
    center_lat: Optional[float],
    center_lng: Optional[float],
    id_uc_g0: Optional[int | str] = None,
) -> Optional[H3CoverageResult]:
    """Tier-1 100% offline EC JRC GHS-UCDB R2024A urban polygon (zero Nominatim HTTP)."""
    try:
        from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_polygon

        poly_entry = get_ucdb_polygon(
            city_name=city_name,
            lat=center_lat,
            lng=center_lng,
            id_uc_g0=id_uc_g0,
        )
    except Exception as exc:
        logger.debug("[hex_grid] UCDB polygon store lookup skipped: %s", exc)
        return None
    if not poly_entry:
        return None

    gj = poly_entry.get("geojson")
    bounds = poly_entry.get("bounds") or [0.0, 0.0, 0.0, 0.0]
    area_km2 = float(poly_entry.get("area_km2") or 0.0)
    if not gj:
        return None

    has_auth = (
        center_lat is not None
        and center_lng is not None
        and (abs(float(center_lat)) >= 0.001 or abs(float(center_lng)) >= 0.001)
    )
    c_lat = float(center_lat) if has_auth else 0.5 * (float(bounds[1]) + float(bounds[3]))
    c_lng = float(center_lng) if has_auth else 0.5 * (float(bounds[0]) + float(bounds[2]))

    gj, dropped_small_holes = _filter_small_polygon_holes(gj, max_hole_km2=60.0)
    res_used = choose_ucdb_h3_res(area_km2)
    cell_set = _polyfill_geojson_to_cells(gj, res_used)

    # Step up resolution for tiny towns producing < 15 cells (max res 9)
    while len(cell_set) < 15 and res_used < 9:
        res_used += 1
        cell_set = _polyfill_geojson_to_cells(gj, res_used)

    # Ensure city centroid cell is included & guard sub-hex islands with compact disk
    center_cell = h3.latlng_to_cell(c_lat, c_lng, res_used)
    if len(cell_set) < 15:
        cell_set.update(h3.grid_disk(center_cell, 2))  # 19 contiguous cells around core
    elif not _hexagons_cover_center(list(cell_set), c_lat, c_lng, max_km=3.0):
        cell_set.add(center_cell)

    hex_list = sorted(cell_set)
    if len(hex_list) > 5000:
        cos_lat = max(0.15, math.cos(math.radians(c_lat)))
        hex_list.sort(
            key=lambda hx: (
                (h3.cell_to_latlng(hx)[0] - c_lat) ** 2
                + ((h3.cell_to_latlng(hx)[1] - c_lng) * cos_lat) ** 2
            )
        )
        hex_list = sorted(hex_list[:5000])

    return H3CoverageResult(
        hexagons=tuple(hex_list),
        coverage_method="ucdb_r2024a_polygon",
        center_lat=c_lat,
        center_lng=c_lng,
        boundary_source="ucdb_r2024a_polygon",
        coverage_area_km2=round(area_km2, 2) if area_km2 > 0 else None,
        resolution_used=res_used,
        dropped_small_holes=dropped_small_holes,
    )


async def get_city_hexagons(
    city_name: str,
    resolution: int = 9,
    center_lat: Optional[float] = None,
    center_lng: Optional[float] = None,
    ucdb_area_km2: Optional[float] = None,
    id_uc_g0: Optional[int | str] = None,
) -> H3CoverageResult:
    """
    Generate H3 hexagons covering a city boundary (with memory + disk cache).

    Resolution cascade:
      1. Official EC JRC GHS-UCDB R2024A polygon (`ucdb_polygons.parquet`, 0 ms, zero Nominatim)
      2. Verified organic city polygon (local cache)
      3. Nominatim /search -> 3-way centroid/province/ward gate
      4. Nominatim /reverse (zoom=10/11) -> 3-way gate
      5. ESA WorldCover 10m satellite built-up flood-fill (organic, water-masked)
      6. Authoritative UCDB-centered urban disk fallback (last resort if offline)
    """
    # ── Tier 1: Official EC JRC GHS-UCDB R2024A Polygon (0 ms, zero Nominatim) ──
    ucdb_res = _try_ucdb_r2024a_polygon(
        city_name=city_name,
        center_lat=center_lat,
        center_lng=center_lng,
        id_uc_g0=id_uc_g0,
    )
    if ucdb_res is not None:
        return ucdb_res

    cache_key = _boundary_cache_key(city_name, resolution, center_lat, center_lng)
    cached = _read_boundary_cache(cache_key, center_lat=center_lat, center_lng=center_lng)
    if cached is not None:
        return cached

    has_auth_center = (
        center_lat is not None
        and center_lng is not None
        and (abs(center_lat) >= 0.001 or abs(center_lng) >= 0.001)
    )

    # ── Tier 0: Verified Organic City Boundary Polygon (zero external round-trip) ──
    verified_poly = _find_verified_city_polygon(city_name, center_lat, center_lng)
    if verified_poly and verified_poly.get("coordinates"):
        coords = verified_poly["coordinates"]
        ring = coords[0]
        c_lat = float(verified_poly.get("center_lat", center_lat or 0.0))
        c_lng = float(verified_poly.get("center_lng", center_lng or 0.0))
        geo_dict = {"type": verified_poly.get("type", "Polygon"), "coordinates": coords}
        hex_set, res_used = _adaptive_polyfill(geo_dict, ring, resolution)
        hexagons = _ensure_minimum_hex_disk(hex_set, c_lat, c_lng, res_used)
        if hexagons:
            logger.info(
                "[hex_grid] Verified polygon H3 coverage for '%s': %d hexagons (res %d, area=%s km²)",
                city_name, len(hexagons), res_used, verified_poly.get("area_km2"),
            )
            return H3CoverageResult(
                hexagons=tuple(hexagons),
                coverage_method="verified_city_polygon",
                center_lat=c_lat,
                center_lng=c_lng,
                boundary_source="verified_city_polygon",
                coverage_area_km2=float(verified_poly["area_km2"]) if verified_poly.get("area_km2") is not None else None,
                resolution_used=res_used,
            )

    url = (
        f"https://nominatim.openstreetmap.org/search"
        f"?q={city_name}&format=json&polygon_geojson=1&addressdetails=1&extratags=1&limit=5"
        f"&featuretype=settlement&layer=address"
    )
    headers = {"User-Agent": "OpenPlanet-Climate-Engine/2.0"}

    max_attempts = 2
    results = None

    for attempt in range(1, max_attempts + 1):
        try:
            async with rate_limit_lock:
                async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
                    resp = await client.get(url, headers=headers)
                    if resp.status_code == 429:
                        await asyncio.sleep(1.5 * attempt)
                        continue
                    resp.raise_for_status()
                    results = resp.json()
            break
        except Exception as exc:
            if attempt < max_attempts:
                await asyncio.sleep(1.5 * attempt)
                logger.warning("Nominatim attempt %d for '%s' failed: %s", attempt, city_name, exc)
            else:
                logger.error("Nominatim completely failed for '%s': %s", city_name, exc)

    if not results:
        if has_auth_center:
            c_lat, c_lng = float(center_lat), float(center_lng)
            rev_hit = await _fetch_nominatim_reverse_boundary(c_lat, c_lng, headers, ucdb_area_km2=ucdb_area_km2)
            if rev_hit is not None:
                results = [rev_hit]
            else:
                sat_res = await _try_satellite_urban_footprint(
                    city_name, c_lat, c_lng, ucdb_area_km2, resolution
                )
                if sat_res is not None:
                    _write_boundary_cache(cache_key, sat_res)
                    return sat_res
                center_cell = h3.latlng_to_cell(c_lat, c_lng, resolution)
                hex_collection = _cap_hexagons(list(h3.grid_disk(center_cell, 25)))
                logger.info(
                    "[hex_grid] Authoritative grid_disk fallback for '%s': %d hexagons at (%.4f, %.4f)",
                    city_name, len(hex_collection), c_lat, c_lng,
                )
                return H3CoverageResult(
                    hexagons=tuple(hex_collection),
                    coverage_method="dynamic_hex_mesh_generation",
                    center_lat=c_lat,
                    center_lng=c_lng,
                    boundary_source="authoritative_coords",
                    resolution_used=resolution,
                )

        logger.warning(
            "Nominatim returned no results for '%s' — shifting to Open-Meteo dynamic mesh router",
            city_name,
        )
        try:
            async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
                resp = await client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={
                        "name": city_name.split(",")[0].strip(),
                        "count": 1,
                        "format": "json",
                    },
                )
                resp.raise_for_status()
                geo_results = resp.json().get("results", [])

            if not geo_results:
                raise ValueError(f"Open-Meteo: no geographic coordinate mesh for '{city_name}'")

            c_lat = float(geo_results[0]["latitude"])
            c_lng = float(geo_results[0]["longitude"])

            center_cell = h3.latlng_to_cell(c_lat, c_lng, resolution)
            radius_steps = 35
            hex_collection = _cap_hexagons(list(h3.grid_disk(center_cell, radius_steps)))

            logger.info(
                "[hex_grid] Dynamic mesh for '%s': %d hexagons (k=%d, res=%d) "
                "centred at (%.4f, %.4f)",
                city_name, len(hex_collection), radius_steps, resolution,
                c_lat, c_lng,
            )
            return H3CoverageResult(
                hexagons=tuple(hex_collection),
                coverage_method="dynamic_hex_mesh_generation",
                center_lat=c_lat,
                center_lng=c_lng,
                boundary_source="open_meteo_geocoder",
                resolution_used=resolution,
            )

        except Exception as geo_exc:
            logger.error("Open-Meteo dynamic mesh failed for '%s': %s", city_name, geo_exc)

        raise ValueError(
            f"Geographic coordinate mesh could not resolve for '{city_name}'. "
            "Please verify spelling or supply a major surrounding municipality."
        )

    best_result = None
    # Prefer city/municipal-scale OSM polygons near authoritative center
    # (admin_level 4–8, avoiding tiny inner wards/suburbs when city center matches).
    _WARD_ADDRESSTYPES = frozenset({"suburb", "neighbourhood", "quarter", "city_district", "hamlet"})
    _CITY_ADMIN_LEVELS = frozenset({"4", "5", "6", "7", "8"})

    def _poly_score(r: dict) -> tuple[int, int, float]:
        addr_type = str(r.get("addresstype") or "").lower()
        admin_lvl = str((r.get("extratags") or {}).get("admin_level") or "")
        is_tiny_ward = 1 if (addr_type in _WARD_ADDRESSTYPES or (admin_lvl and admin_lvl not in _CITY_ADMIN_LEVELS)) else 0
        # Penalize province/state/region-scale polygons (> ~5000 km²) when a city polygon exists
        is_province_sprawl = 0
        bb = r.get("boundingbox")
        if isinstance(bb, list) and len(bb) == 4:
            try:
                lat_span = abs(float(bb[1]) - float(bb[0])) * 110.6
                lon_span = abs(float(bb[3]) - float(bb[2])) * 111.3 * max(0.15, math.cos(math.radians(float(bb[0]))))
                if lat_span * lon_span > 5500.0 or max(lat_span, lon_span) > 120.0:
                    is_province_sprawl = 1
            except Exception:
                pass
        if has_auth_center:
            dist2 = (float(r.get("lat", 0)) - float(center_lat)) ** 2 + (float(r.get("lon", 0)) - float(center_lng)) ** 2
        else:
            dist2 = 0.0
        return (is_province_sprawl, is_tiny_ward, dist2)

    candidates_poly = [
        r for r in results
        if (r.get("class") == "boundary" or r.get("type") == "administrative")
        and r.get("geojson", {}).get("type") in ("Polygon", "MultiPolygon")
    ]
    if has_auth_center and candidates_poly:
        valid_poly = [
            r for r in candidates_poly
            if _polygon_candidate_is_valid(r, float(center_lat), float(center_lng), ucdb_area_km2=ucdb_area_km2)
        ]
        if valid_poly:
            best_result = min(valid_poly, key=_poly_score)
        else:
            # 3-way gate rejected all /search polygons (off-center, province sprawl, or tiny ward)
            # -> try Nominatim /reverse validated through the same 3-way gate, then WorldCover flood-fill.
            c_lat_auth, c_lng_auth = float(center_lat), float(center_lng)
            logger.warning(
                "[hex_grid] Rejected %d Nominatim /search polygon(s) by 3-way gate for '%s' "
                "(%.4f, %.4f, ucdb_area=%s km²); trying /reverse boundary fallback.",
                len(candidates_poly), city_name, c_lat_auth, c_lng_auth, ucdb_area_km2,
            )
            rev_hit = await _fetch_nominatim_reverse_boundary(c_lat_auth, c_lng_auth, headers, ucdb_area_km2=ucdb_area_km2)
            if rev_hit is not None:
                best_result = rev_hit
            else:
                sat_res = await _try_satellite_urban_footprint(
                    city_name, c_lat_auth, c_lng_auth, ucdb_area_km2, resolution
                )
                if sat_res is not None:
                    _write_boundary_cache(cache_key, sat_res)
                    return sat_res
                logger.warning(
                    "[hex_grid] /reverse + WorldCover returned no valid footprint for '%s' (%.4f, %.4f); "
                    "using UCDB-centered urban disk fallback.",
                    city_name, c_lat_auth, c_lng_auth,
                )
                center_cell = h3.latlng_to_cell(c_lat_auth, c_lng_auth, resolution)
                disk_k = 14 if resolution <= 8 else 22
                hex_disk = _cap_hexagons(list(h3.grid_disk(center_cell, disk_k)), center_lat=c_lat_auth, center_lng=c_lng_auth)
                return H3CoverageResult(
                    hexagons=tuple(hex_disk),
                    coverage_method="ucdb_urban_footprint_disk",
                    center_lat=c_lat_auth,
                    center_lng=c_lng_auth,
                    boundary_source="authoritative_coords_containment_guard",
                    resolution_used=resolution,
                )
    elif candidates_poly:
        best_result = min(candidates_poly, key=_poly_score)

    if not best_result:
        if has_auth_center:
            best_result = min(
                results,
                key=lambda r: (float(r.get("lat", 0)) - float(center_lat)) ** 2 + (float(r.get("lon", 0)) - float(center_lng)) ** 2,
            )
        else:
            best_result = results[0]

    c_lat = float(best_result.get("lat", center_lat or 0))
    c_lng = float(best_result.get("lon", center_lng or 0))
    if has_auth_center:
        # Preserve authoritative downtown coordinates so sprawling emirate/prefecture
        # boundary centroids (e.g. exclave mountains) never displace the UHI core.
        c_lat_auth, c_lng_auth = float(center_lat), float(center_lng)
        if abs(c_lat - c_lat_auth) > 1.5 or abs(c_lng - c_lng_auth) > 1.5:
            center_cell = h3.latlng_to_cell(c_lat_auth, c_lng_auth, resolution)
            return H3CoverageResult(
                hexagons=tuple(_cap_hexagons(list(h3.grid_disk(center_cell, 25)), center_lat=c_lat_auth, center_lng=c_lng_auth)),
                coverage_method="dynamic_hex_mesh_generation",
                center_lat=c_lat_auth,
                center_lng=c_lng_auth,
                boundary_source="authoritative_coords_guard",
                resolution_used=resolution,
            )
        c_lat, c_lng = c_lat_auth, c_lng_auth

    geojson = best_result.get("geojson")

    if geojson and geojson.get("type") in ("Polygon", "MultiPolygon"):
        try:
            geojson = _filter_contiguous_urban_polygons(geojson, c_lat, c_lng)
            rings = _extract_polygon_rings(geojson)
            combined_hex: set[str] = set()
            res_used = resolution
            for ring in rings:
                if len(ring) < 4:
                    continue
                geo_dict = {"type": "Polygon", "coordinates": [ring]}
                sub_set, res_used = _adaptive_polyfill(geo_dict, ring, resolution)
                combined_hex.update(sub_set)
            hexagons = _ensure_minimum_hex_disk(combined_hex, c_lat, c_lng, res_used)
            # If Nominatim returned only a tiny inner municipal ward (< 15% of UCDB area, or
            # < 800 hexes inside verified metro bounds), upgrade to verified metro bounds or
            # Tier-3 ESA WorldCover 10m satellite urban flood-fill.
            primary_ring_area = max((_estimate_polygon_area_km2(r) for r in rings), default=0.0)
            is_tiny_ward = bool(
                ucdb_area_km2 is not None
                and ucdb_area_km2 >= 20.0
                and primary_ring_area < 0.15 * float(ucdb_area_km2)
            )
            metro_box = _find_verified_metro_bounds(city_name, c_lat, c_lng)
            if metro_box and (len(hexagons) < 800 or is_tiny_ward):
                b_coords = [
                    [float(metro_box["lng_min"]), float(metro_box["lat_min"])],
                    [float(metro_box["lng_max"]), float(metro_box["lat_min"])],
                    [float(metro_box["lng_max"]), float(metro_box["lat_max"])],
                    [float(metro_box["lng_min"]), float(metro_box["lat_max"])],
                    [float(metro_box["lng_min"]), float(metro_box["lat_min"])],
                ]
                b_dict = {"type": "Polygon", "coordinates": [b_coords]}
                box_set, box_res = _adaptive_polyfill(b_dict, b_coords, resolution)
                merged_hex = _ensure_minimum_hex_disk(box_set, c_lat, c_lng, box_res)
                if len(merged_hex) > len(hexagons):
                    logger.info(
                        "[hex_grid] Expanded inner ward (%d hexes) to full metro bounds (%d hexes, res %d) for '%s'",
                        len(hexagons), len(merged_hex), box_res, city_name,
                    )
                    return H3CoverageResult(
                        hexagons=tuple(merged_hex),
                        coverage_method="metro_bounds_expansion",
                        center_lat=c_lat,
                        center_lng=c_lng,
                        boundary_source="verified_metro_bounds",
                        resolution_used=box_res,
                    )
            if is_tiny_ward and has_auth_center:
                sat_res = await _try_satellite_urban_footprint(
                    city_name, c_lat, c_lng, ucdb_area_km2, resolution
                )
                if sat_res is not None and len(sat_res.hexagons) > len(hexagons):
                    _write_boundary_cache(cache_key, sat_res)
                    return sat_res

            if hexagons:
                logger.info(
                    "H3 coverage for '%s': %d hexagons (res %d) from %s boundary",
                    city_name, len(hexagons), res_used, geojson["type"],
                )
                cov_res = H3CoverageResult(
                    hexagons=tuple(hexagons),
                    coverage_method=geojson["type"].lower(),
                    center_lat=c_lat,
                    center_lng=c_lng,
                    boundary_source="nominatim_polygon",
                    resolution_used=res_used,
                )
                _write_boundary_cache(cache_key, cov_res)
                return cov_res
        except Exception as exc:
            logger.warning("Polygon extraction failed for '%s': %s", city_name, exc)

    bbox = best_result.get("boundingbox")
    if bbox and len(bbox) == 4:
        lat_min, lat_max, lon_min, lon_max = map(float, bbox)
        bbox_coords = [
            [lon_min, lat_min],
            [lon_max, lat_min],
            [lon_max, lat_max],
            [lon_min, lat_max],
            [lon_min, lat_min],
        ]
        geo_dict = {"type": "Polygon", "coordinates": [bbox_coords]}
        hex_set, res_used = _adaptive_polyfill(geo_dict, bbox_coords, resolution)
        hexagons = _ensure_minimum_hex_disk(hex_set, c_lat, c_lng, res_used)

        lat_rad        = math.radians(abs(c_lat))
        lng_km_per_deg = 111.32 * math.cos(lat_rad)
        area_km2       = (abs(lat_max - lat_min) * 110.574) * (abs(lon_max - lon_min) * lng_km_per_deg)

        logger.info(
            "H3 coverage for '%s': %d hexagons (res %d) from bounding box (%.1f km²)",
            city_name, len(hexagons), res_used, area_km2,
        )
        bbox_res = H3CoverageResult(
            hexagons=tuple(hexagons),
            coverage_method="official_bounding_box",
            center_lat=c_lat,
            center_lng=c_lng,
            boundary_source="nominatim_bbox",
            coverage_area_km2=round(area_km2, 2),
            resolution_used=res_used,
        )
        _write_boundary_cache(cache_key, bbox_res)
        return bbox_res

    logger.info("No boundary data for '%s' — using core hex disk mesh", city_name)
    hexagons = _ensure_minimum_hex_disk(set(), c_lat, c_lng, resolution)
    return H3CoverageResult(
        hexagons=tuple(hexagons),
        coverage_method="dynamic_hex_mesh_generation",
        center_lat=c_lat,
        center_lng=c_lng,
        boundary_source="core_hex_disk",
        resolution_used=resolution,
    )
