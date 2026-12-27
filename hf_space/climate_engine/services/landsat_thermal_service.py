"""
climate_engine/services/landsat_thermal_service.py

Isolated NASA/USGS Landsat 8 & 9 Collection 2 Level-2 Thermal Infrared (LST)
service backed by the free, keyless Microsoft Planetary Computer STAC API.

Design goals:
  - ZERO heavy dependencies: uses only stdlib (struct, zlib, math, json),
    httpx, numpy, and h3 (all already installed in requirements.txt).
  - Completely decoupled from compute.py, hex_grid.py, worldcover_service.py,
    ucdb_store.py, and pdf_service.py.
  - Strict timeouts & fail-safe contract: network errors, missing clear scenes,
    or malformed COGs return {"available": False, "source": ..., "reason": ...,
    "cells": {}} — never raising HTTP 500.
  - Rebuild-proof persistent caching via Cloudflare R2 + local disk cache
    under cache/landsat_lst_v1/{city_slug}_r{res}.json(.gz).

Physics / QA constants (USGS Landsat 8-9 Collection 2 Level-2 Science Product):
  - ST_B10 / lwir11 scale factor: 0.00341802 K / DN
  - ST_B10 / lwir11 additive offset: 149.0 K
  - Celsius conversion: lst_c = dn * 0.00341802 + 149.0 - 273.15
  - QA_PIXEL bitmask 0xBF masks:
      bit 0 (0x01) Fill
      bit 1 (0x02) Dilated Cloud
      bit 2 (0x04) Cirrus
      bit 3 (0x08) Cloud
      bit 4 (0x10) Cloud Shadow
      bit 5 (0x20) Snow
      bit 7 (0x80) Water
    while keeping bit 6 (0x40) Clear.
  - Valid physical LST range: [-20.0, 75.0] °C.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import math
import os
import re
import struct
import time
import zlib
from pathlib import Path
from typing import Any, Optional

import h3
import httpx
import numpy as np

from climate_engine.services.r2_cache import (
    is_r2_read_enabled,
    is_r2_write_enabled,
    r2_get_json,
    r2_schedule_put,
)

logger = logging.getLogger(__name__)

STAC_SEARCH_URL = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS_TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"
SOURCE_ID = "nasa_usgs_landsat_c2_l2"
LANDSAT_CACHE_PREFIX = "cache/landsat_lst_v2"
_CACHE_DIR = Path(os.environ.get("OPENPLANET_LANDSAT_CACHE_DIR", "/tmp/landsat_lst_cache_v2"))

# USGS Collection 2 Level-2 Surface Temperature scaling constants
LST_SCALE_FACTOR = 0.00341802
LST_ADD_OFFSET_K = 149.0
KELVIN_TO_CELSIUS = 273.15
QA_MASK_BITS = 0xBF  # bits 0,1,2,3,4,5,7 masked; bit 6 (0x40) Clear allowed
MIN_VALID_LST_C = -20.0
MAX_VALID_LST_C = 75.0
MIN_VALID_CELLS = 10

# Strict network budgets (seconds)
STAC_TIMEOUT_S = 6.0
SAS_TIMEOUT_S = 4.0
COG_HEADER_TIMEOUT_S = 6.0
COG_TILE_TIMEOUT_S = 6.0
TOTAL_COG_BUDGET_S = 15.0
MAX_TILE_CONCURRENCY = 6
MAX_SCENES_TO_MERGE = 3
MAX_TILES_PER_ASSET = 48

# TIFF tag constants
_TAG_IMAGE_WIDTH = 256
_TAG_IMAGE_LENGTH = 257
_TAG_BITS_PER_SAMPLE = 258
_TAG_COMPRESSION = 259
_TAG_PREDICTOR = 317
_TAG_TILE_WIDTH = 322
_TAG_TILE_LENGTH = 323
_TAG_TILE_OFFSETS = 324
_TAG_TILE_BYTE_COUNTS = 325
_TAG_MODEL_PIXEL_SCALE = 33550
_TAG_MODEL_TIEPOINT = 33922
_TAG_GEO_KEY_DIRECTORY = 34735

_TIFF_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
_TIFF_STRUCT_FMT = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 11: "f", 12: "d"}

# In-memory SAS token cache (refreshed 5 minutes prior to msft:expiry)
_SAS_LOCK = asyncio.Lock()
_SAS_TOKEN: Optional[str] = None
_SAS_EXPIRY_EPOCH: float = 0.0
_SAS_REFRESH_MARGIN_S = 300.0

# Small in-memory city result cache
_MEM_CACHE: dict[str, dict[str, Any]] = {}
_MEM_CACHE_MAX = 64


# ── Pure-Python Helpers (zero heavy deps, directly unit-testable) ─────────────

def dn_to_lst_celsius(dn: np.ndarray | float | int) -> np.ndarray | float:
    """Convert Landsat C2 L2 lwir11 DN to surface temperature in degrees Celsius."""
    return dn * LST_SCALE_FACTOR + LST_ADD_OFFSET_K - KELVIN_TO_CELSIUS


def is_valid_qa_pixel(qa: np.ndarray | int) -> np.ndarray | bool:
    """Return True where QA_PIXEL passes mask 0xBF (bits 0..5 and 7 must be 0)."""
    return (qa & QA_MASK_BITS) == 0


def build_city_slug(city: str, lat: float, lng: float) -> str:
    """Build a deterministic, filesystem- and R2-safe cache slug."""
    base = re.sub(r"[^a-z0-9]+", "_", city.strip().lower()).strip("_")[:48] or "city"
    digest = hashlib.sha1(f"{base}:{lat:.3f}:{lng:.3f}".encode("utf-8")).hexdigest()[:8]
    return f"{base}_{digest}"


def _unavailable(reason: str, *, scene_ids: Optional[list[str]] = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "available": False,
        "source": SOURCE_ID,
        "reason": reason,
        "cells": {},
    }
    if scene_ids:
        out["scene_ids"] = scene_ids
    return out


def latlon_to_utm(lat_deg: float, lon_deg: float, epsg_code: int) -> tuple[float, float]:
    """
    Pure-Python WGS84 geographic (lat, lon) -> UTM (easting, northing) in meters.
    Uses Snyder's Transverse Mercator expansion (sub-millimeter accuracy within zone).
    Supports EPSG:32601..32660 (Northern) and EPSG:32701..32760 (Southern).
    """
    if 32601 <= epsg_code <= 32660:
        zone = epsg_code - 32600
        is_north = True
    elif 32701 <= epsg_code <= 32760:
        zone = epsg_code - 32700
        is_north = False
    else:
        raise ValueError(f"Unsupported UTM EPSG code: {epsg_code}")

    a = 6378137.0
    f = 1.0 / 298.257223563
    e2 = f * (2.0 - f)
    ep2 = e2 / (1.0 - e2)
    k0 = 0.9996

    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)

    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    tan_lat = math.tan(lat)

    n = a / math.sqrt(1.0 - e2 * sin_lat * sin_lat)
    t = tan_lat * tan_lat
    c = ep2 * cos_lat * cos_lat
    a_term = cos_lat * (lon - lon0)

    e4 = e2 * e2
    e6 = e4 * e2
    m = a * (
        (1.0 - e2 / 4.0 - 3.0 * e4 / 64.0 - 5.0 * e6 / 256.0) * lat
        - (3.0 * e2 / 8.0 + 3.0 * e4 / 32.0 + 45.0 * e6 / 1024.0) * math.sin(2.0 * lat)
        + (15.0 * e4 / 256.0 + 45.0 * e6 / 1024.0) * math.sin(4.0 * lat)
        - (35.0 * e6 / 3072.0) * math.sin(6.0 * lat)
    )

    easting = 500000.0 + k0 * n * (
        a_term
        + (1.0 - t + c) * (a_term ** 3) / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * c - 58.0 * ep2) * (a_term ** 5) / 120.0
    )
    northing = k0 * (
        m
        + n
        * tan_lat
        * (
            (a_term ** 2) / 2.0
            + (5.0 - t + 9.0 * c + 4.0 * c * c) * (a_term ** 4) / 24.0
            + (61.0 - 58.0 * t + t * t + 600.0 * c - 330.0 * ep2) * (a_term ** 6) / 720.0
        )
    )
    if not is_north:
        northing += 10000000.0
    return easting, northing


def _append_sas_token(url: str, token: str) -> str:
    tok = token.lstrip("?&")
    if not tok:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{tok}"


def _parse_iso_expiry(raw: Optional[str]) -> float:
    if not raw:
        return time.time() + 1800.0
    try:
        cleaned = raw.strip().replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except Exception:
        return time.time() + 1800.0


async def get_sas_token(client: httpx.AsyncClient, *, force_refresh: bool = False) -> str:
    """Fetch and cache Planetary Computer SAS token for landsat-c2-l2."""
    global _SAS_TOKEN, _SAS_EXPIRY_EPOCH
    now = time.time()
    if not force_refresh and _SAS_TOKEN and now < (_SAS_EXPIRY_EPOCH - _SAS_REFRESH_MARGIN_S):
        return _SAS_TOKEN

    async with _SAS_LOCK:
        now = time.time()
        if not force_refresh and _SAS_TOKEN and now < (_SAS_EXPIRY_EPOCH - _SAS_REFRESH_MARGIN_S):
            return _SAS_TOKEN
        resp = await client.get(SAS_TOKEN_URL, timeout=SAS_TIMEOUT_S)
        resp.raise_for_status()
        payload = resp.json()
        token = str(payload.get("token") or "").strip()
        if not token:
            raise ValueError("Empty SAS token returned by Planetary Computer")
        _SAS_TOKEN = token
        _SAS_EXPIRY_EPOCH = _parse_iso_expiry(payload.get("msft:expiry"))
        return _SAS_TOKEN


def _warm_season_distance(month: int, lat: float) -> int:
    """Distance in months to peak astronomical warm season (Jul N / Jan S)."""
    peak = 7 if lat >= 0 else 1
    d = abs(month - peak)
    return min(d, 12 - d)


def _bbox_overlap_fraction(
    scene_bbox: Optional[list[float]],
    city_bbox: Optional[list[float]],
) -> float:
    """Return fraction [0, 1] of city_bbox covered by scene_bbox (1.0 if unknown)."""
    if (
        not scene_bbox
        or not city_bbox
        or len(scene_bbox) < 4
        or len(city_bbox) < 4
    ):
        return 1.0
    ix0 = max(float(scene_bbox[0]), float(city_bbox[0]))
    iy0 = max(float(scene_bbox[1]), float(city_bbox[1]))
    ix1 = min(float(scene_bbox[2]), float(city_bbox[2]))
    iy1 = min(float(scene_bbox[3]), float(city_bbox[3]))
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    city_area = max(1e-9, (float(city_bbox[2]) - float(city_bbox[0])) * (float(city_bbox[3]) - float(city_bbox[1])))
    return min(1.0, ((ix1 - ix0) * (iy1 - iy0)) / city_area)


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    """Fast ray-casting point-in-polygon check for STAC scene footprint screening."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _feature_cell_coverage_fraction(
    feat: dict[str, Any],
    sample_coords: Optional[list[tuple[str, float, float]]],
    city_bbox: Optional[list[float]],
) -> float:
    """Estimate fraction of city cells inside the actual rotated STAC footprint."""
    geom = feat.get("geometry") or {}
    if sample_coords and geom.get("type") == "Polygon" and geom.get("coordinates"):
        ring = geom["coordinates"][0]
        # Sample up to 64 evenly spaced cells for O(1) polygon screening.
        step = max(1, len(sample_coords) // 64)
        pts = sample_coords[::step]
        hits = sum(1 for _, clat, clng in pts if _point_in_ring(clng, clat, ring))
        return hits / max(1, len(pts))
    return _bbox_overlap_fraction(feat.get("bbox"), city_bbox)


def _extract_wrs_path_row(feat: dict[str, Any]) -> str:
    """Extract canonical WRS-2 'PPP/RRR' from STAC properties or scene ID."""
    props = feat.get("properties") or {}
    wp = props.get("landsat:wrs_path")
    wr = props.get("landsat:wrs_row")
    if wp is not None and wr is not None:
        return f"{str(wp).zfill(3)}/{str(wr).zfill(3)}"
    item_id = str(feat.get("id") or "")
    parts = item_id.split("_")
    if len(parts) >= 3 and len(parts[2]) == 6 and parts[2].isdigit():
        return f"{parts[2][:3]}/{parts[2][3:]}"
    return item_id


def _covered_cell_indices(
    feat: dict[str, Any],
    sample_pts: list[tuple[str, float, float]],
    city_bbox: Optional[list[float]],
) -> set[int]:
    """Return indices of sampled H3 centroids covered by the STAC footprint."""
    geom = feat.get("geometry") or {}
    if sample_pts and geom.get("type") == "Polygon" and geom.get("coordinates"):
        ring = geom["coordinates"][0]
        return {i for i, (_, clat, clng) in enumerate(sample_pts) if _point_in_ring(clng, clat, ring)}
    if sample_pts:
        sb = feat.get("bbox")
        if sb and len(sb) >= 4:
            x0, y0, x1, y1 = float(sb[0]), float(sb[1]), float(sb[2]), float(sb[3])
            return {i for i, (_, clat, clng) in enumerate(sample_pts) if x0 <= clng <= x1 and y0 <= clat <= y1}
    if not sample_pts and _bbox_overlap_fraction(feat.get("bbox"), city_bbox) >= 0.05:
        return {0}
    return set()


def select_best_landsat_scenes(
    features: list[dict[str, Any]],
    city_lat: float,
    *,
    city_bbox: Optional[list[float]] = None,
    sample_coords: Optional[list[tuple[str, float, float]]] = None,
    max_scenes: int = MAX_SCENES_TO_MERGE,
) -> list[dict[str, Any]]:
    """
    Greedy multi-swath WRS-2 scene selector for Landsat 8/9 L2SP scenes:
      1. Pick Scene 1 with best footprint overlap + low cloud cover + warm season.
      2. For Scene 2 (and Scene 3 only if >15% of centroids remain uncovered),
         greedily pick the scene covering the maximum STILL-UNCOVERED centroids,
         preferring a distinct WRS-2 path/row first and only falling back to a
         same-path/row backup scene when no new swath helps fill cloud gaps.
    """
    sample_pts: list[tuple[str, float, float]] = []
    if sample_coords:
        step = max(1, len(sample_coords) // 128)
        sample_pts = sample_coords[::step]

    candidates: list[dict[str, Any]] = []
    for feat in features:
        item_id = str(feat.get("id") or "")
        if "_L2SP_" not in item_id:
            continue
        assets = feat.get("assets") or {}
        if "lwir11" not in assets or "qa_pixel" not in assets:
            continue
        props = feat.get("properties") or {}
        platform = str(props.get("platform") or "").lower()
        if platform and platform not in ("landsat-8", "landsat-9"):
            continue
        cloud = props.get("eo:cloud_cover")
        if cloud is None:
            continue
        try:
            cloud_f = float(cloud)
        except Exception:
            continue
        if cloud_f >= 25.0:
            continue

        covered_idxs = _covered_cell_indices(feat, sample_pts, city_bbox)
        if sample_pts:
            overlap = len(covered_idxs) / max(1, len(sample_pts))
        else:
            overlap = _bbox_overlap_fraction(feat.get("bbox"), city_bbox)
        if overlap < 0.05:
            continue

        dt_str = str(props.get("datetime") or "")
        month = 7 if city_lat >= 0 else 1
        ts = 0.0
        if dt_str:
            try:
                parsed = dt.datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                month = parsed.month
                ts = parsed.timestamp()
            except Exception:
                pass
        warm_dist = _warm_season_distance(month, city_lat)
        warm_penalty = 0.0 if warm_dist <= 2 else (warm_dist - 2) * 3.0
        quality_cost = cloud_f + warm_penalty - (ts / 1e10)
        path_row = _extract_wrs_path_row(feat)
        parts = item_id.split("_")
        dedup_key = f"{path_row}_{parts[3]}" if len(parts) >= 4 else item_id

        candidates.append({
            "feature": feat,
            "id": item_id,
            "path_row": path_row,
            "dedup_key": dedup_key,
            "overlap": overlap,
            "covered": covered_idxs,
            "quality_cost": quality_cost,
            "score": (1.0 - overlap) * 60.0 + quality_cost,
        })

    if not candidates:
        return []

    selected: list[dict[str, Any]] = []
    used_dedup: set[str] = set()
    used_path_rows: set[str] = set()
    covered_union: set[int] = set()
    total_pts = len(sample_pts)

    # Scene 1: best overall overlap + cloud + warm-season balance
    candidates.sort(key=lambda c: c["score"])
    first = candidates[0]
    selected.append(first["feature"])
    used_dedup.add(first["dedup_key"])
    used_path_rows.add(first["path_row"])
    covered_union |= first["covered"]

    # Scene 2..max_scenes: greedy uncovered-centroid maximization (distinct WRS-2 first)
    while len(selected) < max_scenes:
        if total_pts > 0:
            uncovered_frac = (total_pts - len(covered_union)) / total_pts
            # Stop after Scene 2 if <= 15% remains uncovered; still allow Scene 2 for cloud gaps
            if len(selected) >= 2 and uncovered_frac <= 0.15:
                break
        remaining = [c for c in candidates if c["dedup_key"] not in used_dedup]
        if not remaining:
            break

        if total_pts > 0:
            best_gain_new = max(
                (len(c["covered"] - covered_union) for c in remaining if c["path_row"] not in used_path_rows),
                default=0,
            )
            if best_gain_new > 0:
                pool = [c for c in remaining if c["path_row"] not in used_path_rows and len(c["covered"] - covered_union) > 0]
                pool.sort(key=lambda c: (-(len(c["covered"] - covered_union) / total_pts) * 100.0 + c["quality_cost"]))
                nxt = pool[0]
            else:
                # No distinct WRS-2 swath adds new footprint; pick lowest-cloud backup on same path/row
                remaining.sort(key=lambda c: ((1.0 - c["overlap"]) * 60.0 + c["quality_cost"]))
                nxt = remaining[0]
        else:
            distinct = [c for c in remaining if c["path_row"] not in used_path_rows]
            pool = distinct if distinct else remaining
            pool.sort(key=lambda c: c["score"])
            nxt = pool[0]

        selected.append(nxt["feature"])
        used_dedup.add(nxt["dedup_key"])
        used_path_rows.add(nxt["path_row"])
        covered_union |= nxt["covered"]

    return selected


# ── Pure-Python Classic TIFF / COG Reader (DEFLATE uint16, predictor=1) ──────

def _parse_ifd_entries(buf: bytes, endian: str, off: int) -> tuple[dict[int, tuple[int, int, int]], int]:
    if off < 0 or off + 2 > len(buf):
        raise ValueError("TIFF IFD offset out of bounds")
    num_entries = struct.unpack_from(endian + "H", buf, off)[0]
    tags: dict[int, tuple[int, int, int]] = {}
    pos = off + 2
    for _ in range(num_entries):
        if pos + 12 > len(buf):
            break
        tag, typ, cnt, val_off = struct.unpack_from(endian + "HHII", buf, pos)
        tags[tag] = (typ, cnt, val_off)
        pos += 12
    next_ifd = struct.unpack_from(endian + "I", buf, pos)[0] if pos + 4 <= len(buf) else 0
    return tags, next_ifd


def _read_tag_scalar(buf: bytes, endian: str, entry: Optional[tuple[int, int, int]], default: int = 0) -> int:
    if not entry:
        return default
    typ, cnt, val_raw = entry
    if cnt != 1:
        return default
    size = _TIFF_TYPE_SIZES.get(typ, 4)
    fmt = _TIFF_STRUCT_FMT.get(typ)
    if not fmt:
        return default
    if size <= 4:
        raw_bytes = struct.pack(endian + "I", val_raw)[:size]
        return int(struct.unpack(endian + fmt, raw_bytes)[0])
    if val_raw + size > len(buf):
        return default
    return int(struct.unpack_from(endian + fmt, buf, val_raw)[0])


def _read_tag_array(buf: bytes, endian: str, entry: Optional[tuple[int, int, int]]) -> Optional[list[Any]]:
    if not entry:
        return None
    typ, cnt, val_raw = entry
    size = _TIFF_TYPE_SIZES.get(typ)
    fmt = _TIFF_STRUCT_FMT.get(typ)
    if not size or not fmt or cnt <= 0:
        return None
    total = size * cnt
    if total <= 4:
        raw_bytes = struct.pack(endian + "I", val_raw)[:total]
        return list(struct.unpack(endian + fmt * cnt, raw_bytes))
    if val_raw + total > len(buf):
        return None
    return list(struct.unpack_from(endian + fmt * cnt, buf, val_raw))


async def _read_tag_array_remote(
    client: httpx.AsyncClient,
    url: str,
    buf: bytes,
    endian: str,
    entry: tuple[int, int, int],
    deadline: float,
) -> list[Any]:
    local = _read_tag_array(buf, endian, entry)
    if local is not None:
        return local
    typ, cnt, val_raw = entry
    size = _TIFF_TYPE_SIZES[typ]
    fmt = _TIFF_STRUCT_FMT[typ]
    total = size * cnt
    remaining = max(1.0, deadline - time.monotonic())
    resp = await client.get(
        url,
        headers={"Range": f"bytes={val_raw}-{val_raw + total - 1}"},
        timeout=min(COG_HEADER_TIMEOUT_S, remaining),
    )
    if resp.status_code not in (200, 206):
        raise ValueError(f"COG tag range fetch failed: HTTP {resp.status_code}")
    return list(struct.unpack_from(endian + fmt * cnt, resp.content, 0))


async def _read_cog_metadata(
    client: httpx.AsyncClient,
    url: str,
    deadline: float,
    *,
    prefer_overview: bool = True,
    overview_index: int = 1,
) -> dict[str, Any]:
    """Parse Classic TIFF COG header, GeoKey UTM EPSG, tiepoint/scale, and chosen IFD."""
    remaining = max(1.0, deadline - time.monotonic())
    resp = await client.get(
        url,
        headers={"Range": "bytes=0-65535"},
        timeout=min(COG_HEADER_TIMEOUT_S, remaining),
    )
    if resp.status_code not in (200, 206):
        raise ValueError(f"COG header HTTP {resp.status_code}")
    buf = resp.content
    if len(buf) < 16:
        raise ValueError("COG header truncated")
    if buf[:2] == b"II":
        endian = "<"
    elif buf[:2] == b"MM":
        endian = ">"
    else:
        raise ValueError("Invalid TIFF byte order")
    magic, ifd0_off = struct.unpack_from(endian + "HI", buf, 2)
    if magic != 42:
        raise ValueError(f"Unsupported TIFF magic: {magic}")

    ifd0, next_ifd = _parse_ifd_entries(buf, endian, ifd0_off)
    w0 = _read_tag_scalar(buf, endian, ifd0.get(_TAG_IMAGE_WIDTH))
    h0 = _read_tag_scalar(buf, endian, ifd0.get(_TAG_IMAGE_LENGTH))
    scale = _read_tag_array(buf, endian, ifd0.get(_TAG_MODEL_PIXEL_SCALE))
    tie = _read_tag_array(buf, endian, ifd0.get(_TAG_MODEL_TIEPOINT))
    geokeys = _read_tag_array(buf, endian, ifd0.get(_TAG_GEO_KEY_DIRECTORY))
    if not w0 or not h0 or not scale or len(scale) < 2 or not tie or len(tie) < 6:
        raise ValueError("COG missing required geospatial tags")

    epsg_code = 0
    if geokeys and len(geokeys) >= 4:
        for i in range(4, len(geokeys) - 3, 4):
            if geokeys[i] == 3072 and geokeys[i + 1] == 0:
                epsg_code = int(geokeys[i + 3])
                break
    if not (32601 <= epsg_code <= 32660 or 32701 <= epsg_code <= 32760):
        raise ValueError(f"Unsupported or missing UTM EPSG in COG: {epsg_code}")

    # Walk overview chain so large r7 megacities (e.g. Dhaka 125x170 km) can read IFD2 (~120m)
    # matching Landsat's native 100m thermal resolution without truncating at 36-48 tiles.
    chosen = ifd0
    if prefer_overview and overview_index > 0:
        cur_next = next_ifd
        for _ in range(overview_index):
            if not cur_next or cur_next + 2 > len(buf):
                break
            try:
                cand_ifd, cand_next = _parse_ifd_entries(buf, endian, cur_next)
                cw = _read_tag_scalar(buf, endian, cand_ifd.get(_TAG_IMAGE_WIDTH))
                ch = _read_tag_scalar(buf, endian, cand_ifd.get(_TAG_IMAGE_LENGTH))
                if cw > 0 and ch > 0 and _TAG_TILE_OFFSETS in cand_ifd and _TAG_TILE_BYTE_COUNTS in cand_ifd:
                    chosen = cand_ifd
                    cur_next = cand_next
                else:
                    break
            except Exception:
                break

    width = _read_tag_scalar(buf, endian, chosen.get(_TAG_IMAGE_WIDTH))
    height = _read_tag_scalar(buf, endian, chosen.get(_TAG_IMAGE_LENGTH))
    bps = _read_tag_scalar(buf, endian, chosen.get(_TAG_BITS_PER_SAMPLE), 16)
    comp = _read_tag_scalar(buf, endian, chosen.get(_TAG_COMPRESSION), 1)
    predictor = _read_tag_scalar(buf, endian, chosen.get(_TAG_PREDICTOR), 1)
    tw = _read_tag_scalar(buf, endian, chosen.get(_TAG_TILE_WIDTH))
    th = _read_tag_scalar(buf, endian, chosen.get(_TAG_TILE_LENGTH))
    if bps != 16 or comp != 8 or predictor != 1 or not tw or not th:
        raise ValueError(f"Unsupported COG encoding bps={bps} comp={comp} pred={predictor}")

    off_entry = chosen.get(_TAG_TILE_OFFSETS)
    cnt_entry = chosen.get(_TAG_TILE_BYTE_COUNTS)
    if not off_entry or not cnt_entry:
        raise ValueError("COG missing tile offset/count tags")
    tile_offsets = await _read_tag_array_remote(client, url, buf, endian, off_entry, deadline)
    tile_counts = await _read_tag_array_remote(client, url, buf, endian, cnt_entry, deadline)

    # Pixel-is-point tiepoint (Landsat C2 L2): pixel 0 center at (tx, ty)
    sx0, sy0 = float(scale[0]), float(scale[1])
    corner_x = float(tie[3]) - 0.5 * sx0
    corner_y = float(tie[4]) + 0.5 * sy0
    sx = sx0 * (w0 / float(width))
    sy = sy0 * (h0 / float(height))

    tiles_across = math.ceil(width / tw)
    tiles_down = math.ceil(height / th)

    return {
        "endian": endian,
        "width": width,
        "height": height,
        "tile_width": tw,
        "tile_height": th,
        "tiles_across": tiles_across,
        "tiles_down": tiles_down,
        "tile_offsets": tile_offsets,
        "tile_counts": tile_counts,
        "corner_x": corner_x,
        "corner_y": corner_y,
        "scale_x": sx,
        "scale_y": sy,
        "epsg_code": epsg_code,
    }


async def _fetch_tile_uint16(
    client: httpx.AsyncClient,
    url: str,
    meta: dict[str, Any],
    tile_idx: int,
    sem: asyncio.Semaphore,
    deadline: float,
) -> Optional[np.ndarray]:
    if tile_idx < 0 or tile_idx >= len(meta["tile_offsets"]):
        return None
    offset = int(meta["tile_offsets"][tile_idx])
    count = int(meta["tile_counts"][tile_idx])
    if offset <= 0 or count <= 0:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0.3:
        return None
    async with sem:
        remaining = deadline - time.monotonic()
        if remaining <= 0.3:
            return None
        resp = await client.get(
            url,
            headers={"Range": f"bytes={offset}-{offset + count - 1}"},
            timeout=min(COG_TILE_TIMEOUT_S, remaining),
        )
        if resp.status_code not in (200, 206):
            return None
        raw = zlib.decompress(resp.content)
        tw, th = int(meta["tile_width"]), int(meta["tile_height"])
        dtype = "<u2" if meta["endian"] == "<" else ">u2"
        expected = tw * th
        arr = np.frombuffer(raw, dtype=dtype, count=expected)
        if arr.size != expected:
            return None
        return arr.reshape((th, tw))


async def _sample_scene_cells(
    client: httpx.AsyncClient,
    scene: dict[str, Any],
    sas_token: str,
    cell_coords: list[tuple[str, float, float]],
    deadline: float,
) -> dict[str, float]:
    """Sample valid median LST (°C) per H3 cell from a single Landsat L2SP scene."""
    assets = scene.get("assets") or {}
    lwir_url = _append_sas_token(assets["lwir11"]["href"], sas_token)
    qa_url = _append_sas_token(assets["qa_pixel"]["href"], sas_token)

    # Adaptive overview selection: IFD1 (~60m) for compact cities; IFD2 (~120m) for massive r7 footprints
    # (120m still matches Landsat's 100m native thermal band while covering 4x area per HTTP Range tile).
    ov_idx = 1
    if cell_coords:
        c_lats = [c[1] for c in cell_coords]
        c_lngs = [c[2] for c in cell_coords]
        lat_span_km = (max(c_lats) - min(c_lats)) * 111.32
        mid_cos = max(0.2, math.cos(math.radians(sum(c_lats) / len(c_lats))))
        lng_span_km = (max(c_lngs) - min(c_lngs)) * 111.32 * mid_cos
        if max(lat_span_km, lng_span_km) > 48.0:
            ov_idx = 2

    lwir_meta, qa_meta = await asyncio.gather(
        _read_cog_metadata(client, lwir_url, deadline, prefer_overview=True, overview_index=ov_idx),
        _read_cog_metadata(client, qa_url, deadline, prefer_overview=True, overview_index=ov_idx),
    )

    # Confirm both bands share identical grid geometry
    if (
        lwir_meta["width"] != qa_meta["width"]
        or lwir_meta["height"] != qa_meta["height"]
        or lwir_meta["tile_width"] != qa_meta["tile_width"]
        or lwir_meta["tile_height"] != qa_meta["tile_height"]
    ):
        raise ValueError("lwir11 and qa_pixel grid geometry mismatch")

    epsg = lwir_meta["epsg_code"]
    corner_x, corner_y = lwir_meta["corner_x"], lwir_meta["corner_y"]
    sx, sy = lwir_meta["scale_x"], lwir_meta["scale_y"]
    width, height = lwir_meta["width"], lwir_meta["height"]
    tw, th = lwir_meta["tile_width"], lwir_meta["tile_height"]
    tiles_across = lwir_meta["tiles_across"]

    # Map each H3 cell centroid to (row, col) and collect required tiles for 3x3 patch.
    cell_pixels: list[tuple[str, int, int]] = []
    needed_tiles: set[int] = set()
    for hx, lat, lng in cell_coords:
        try:
            easting, northing = latlon_to_utm(lat, lng, epsg)
        except Exception:
            continue
        col = int(round((easting - corner_x) / sx - 0.5))
        row = int(round((corner_y - northing) / sy - 0.5))
        if col < 0 or col >= width or row < 0 or row >= height:
            continue
        cell_pixels.append((hx, row, col))
        for rr in (max(0, row - 1), min(height - 1, row + 1)):
            tr = rr // th
            for cc in (max(0, col - 1), min(width - 1, col + 1)):
                tc = cc // tw
                needed_tiles.add(tr * tiles_across + tc)

    if not cell_pixels or not needed_tiles:
        return {}
    if len(needed_tiles) > MAX_TILES_PER_ASSET:
        # Sort tiles closest to city center so we stay strictly within budget
        mid_r = sum(r for _, r, _ in cell_pixels) / len(cell_pixels)
        mid_c = sum(c for _, _, c in cell_pixels) / len(cell_pixels)
        sorted_tiles = sorted(
            needed_tiles,
            key=lambda idx: ((idx // tiles_across) * th + th * 0.5 - mid_r) ** 2
            + ((idx % tiles_across) * tw + tw * 0.5 - mid_c) ** 2,
        )
        needed_tiles = set(sorted_tiles[:MAX_TILES_PER_ASSET])

    tile_list = sorted(needed_tiles)
    sem = asyncio.Semaphore(MAX_TILE_CONCURRENCY)

    async def _fetch_pair(t_idx: int) -> tuple[int, Optional[np.ndarray], Optional[np.ndarray]]:
        lwir_t, qa_t = await asyncio.gather(
            _fetch_tile_uint16(client, lwir_url, lwir_meta, t_idx, sem, deadline),
            _fetch_tile_uint16(client, qa_url, qa_meta, t_idx, sem, deadline),
        )
        return t_idx, lwir_t, qa_t

    fetched = await asyncio.gather(*(_fetch_pair(t) for t in tile_list))
    lwir_tiles: dict[int, np.ndarray] = {}
    qa_tiles: dict[int, np.ndarray] = {}
    for t_idx, lt, qt in fetched:
        if lt is not None and qt is not None:
            lwir_tiles[t_idx] = lt
            qa_tiles[t_idx] = qt

    out: dict[str, float] = {}
    for hx, row, col in cell_pixels:
        dns: list[int] = []
        qas: list[int] = []
        for dr in (-1, 0, 1):
            rr = row + dr
            if rr < 0 or rr >= height:
                continue
            tr, ly = divmod(rr, th)
            for dc in (-1, 0, 1):
                cc = col + dc
                if cc < 0 or cc >= width:
                    continue
                tc, lx = divmod(cc, tw)
                t_idx = tr * tiles_across + tc
                lt = lwir_tiles.get(t_idx)
                qt = qa_tiles.get(t_idx)
                if lt is None or qt is None:
                    continue
                dns.append(int(lt[ly, lx]))
                qas.append(int(qt[ly, lx]))
        if not dns:
            continue
        dn_arr = np.asarray(dns, dtype=np.float64)
        qa_arr = np.asarray(qas, dtype=np.int64)
        valid_mask = (dn_arr > 0) & is_valid_qa_pixel(qa_arr)
        if not np.any(valid_mask):
            continue
        lst_vals = dn_to_lst_celsius(dn_arr[valid_mask])
        lst_vals = lst_vals[(lst_vals >= MIN_VALID_LST_C) & (lst_vals <= MAX_VALID_LST_C)]
        if lst_vals.size == 0:
            continue
        out[hx] = float(np.median(lst_vals))
    return out


# ── Local Disk + R2 Cache Helpers ────────────────────────────────────────────

def _read_disk_cache(slug: str, res: int) -> Optional[dict[str, Any]]:
    path = _CACHE_DIR / f"{slug}_r{res}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("available") is True:
            return data
    except Exception:
        return None
    return None


def _write_disk_cache(slug: str, res: int, data: dict[str, Any]) -> None:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        path = _CACHE_DIR / f"{slug}_r{res}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:
        logger.debug("[landsat_lst] disk cache write skipped: %s", exc)


# ── Public Entry Point ───────────────────────────────────────────────────────

async def fetch_landsat_lst_for_cells(
    *,
    city: str,
    lat: float,
    lng: float,
    hex_ids: list[str],
    res: int,
    bypass_cache: bool = False,
) -> dict[str, Any]:
    """
    Fetch (or return cached) NASA/USGS Landsat 8/9 C2 L2 Land Surface Temperature
    for the supplied H3 cells. Always returns a JSON-serializable dict and never raises.
    """
    if not hex_ids:
        return _unavailable("No H3 cells available for city.")

    slug = build_city_slug(city, lat, lng)
    cache_key = f"{slug}_r{res}"
    r2_key = f"{LANDSAT_CACHE_PREFIX}/{cache_key}.json.gz"

    if not bypass_cache:
        mem = _MEM_CACHE.get(cache_key)
        if mem is not None:
            return {**mem, "from_cache": True}

        disk = _read_disk_cache(slug, res)
        if disk is not None:
            _MEM_CACHE[cache_key] = disk
            if len(_MEM_CACHE) > _MEM_CACHE_MAX:
                _MEM_CACHE.pop(next(iter(_MEM_CACHE)))
            return {**disk, "from_cache": True}

        if is_r2_read_enabled():
            r2_data = await r2_get_json(r2_key)
            if isinstance(r2_data, dict) and r2_data.get("available") is True:
                _write_disk_cache(slug, res, r2_data)
                _MEM_CACHE[cache_key] = r2_data
                return {**r2_data, "from_cache": True}

    cell_coords: list[tuple[str, float, float]] = []
    min_lat, max_lat = 90.0, -90.0
    min_lng, max_lng = 180.0, -180.0
    for hx in hex_ids:
        try:
            clat, clng = h3.cell_to_latlng(hx)
        except Exception:
            continue
        cell_coords.append((hx, clat, clng))
        if clat < min_lat:
            min_lat = clat
        if clat > max_lat:
            max_lat = clat
        if clng < min_lng:
            min_lng = clng
        if clng > max_lng:
            max_lng = clng

    if not cell_coords:
        return _unavailable("No valid H3 cell coordinates.")

    now_utc = dt.datetime.now(dt.timezone.utc)
    start_utc = now_utc - dt.timedelta(days=730)
    pad = 0.02
    bbox = [round(min_lng - pad, 4), round(min_lat - pad, 4), round(max_lng + pad, 4), round(max_lat + pad, 4)]

    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            stac_body = {
                "collections": ["landsat-c2-l2"],
                "bbox": bbox,
                "datetime": f"{start_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}/{now_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}",
                "query": {
                    "platform": {"in": ["landsat-8", "landsat-9"]},
                    "eo:cloud_cover": {"lt": 25},
                },
                "limit": 60,
            }
            stac_resp = await client.post(STAC_SEARCH_URL, json=stac_body, timeout=STAC_TIMEOUT_S)
            stac_resp.raise_for_status()
            features = stac_resp.json().get("features") or []

            scenes = select_best_landsat_scenes(
                features,
                lat,
                city_bbox=bbox,
                sample_coords=cell_coords,
                max_scenes=MAX_SCENES_TO_MERGE,
            )
            if not scenes:
                return _unavailable("Cloud-free Landsat 8/9 L2SP scene unavailable.")

            sas_token = await get_sas_token(client)
            deadline = time.monotonic() + TOTAL_COG_BUDGET_S

            merged: dict[str, float] = {}
            used_scene_ids: list[str] = []
            used_scene_dates: list[str] = []
            used_clouds: list[float] = []

            for scene in scenes:
                if time.monotonic() >= deadline - 0.8:
                    break
                # Skip remaining scenes if >= 95% of cells already covered
                if len(merged) >= int(len(cell_coords) * 0.95):
                    break
                missing_coords = [c for c in cell_coords if c[0] not in merged]
                if not missing_coords:
                    break
                try:
                    scene_vals = await _sample_scene_cells(
                        client, scene, sas_token, missing_coords, deadline
                    )
                except Exception as exc:
                    logger.warning("[landsat_lst] scene %s sample failed: %s", scene.get("id"), exc)
                    continue
                if scene_vals:
                    for hx, val in scene_vals.items():
                        if hx not in merged:
                            merged[hx] = val
                    sid = str(scene.get("id") or "")
                    props = scene.get("properties") or {}
                    used_scene_ids.append(sid)
                    sdate = str(props.get("datetime") or "")[:10]
                    if sdate:
                        used_scene_dates.append(sdate)
                    cc = props.get("eo:cloud_cover")
                    if cc is not None:
                        used_clouds.append(round(float(cc), 1))

            if len(merged) < MIN_VALID_CELLS:
                return _unavailable(
                    f"Insufficient cloud-free Landsat pixels ({len(merged)} valid cells).",
                    scene_ids=used_scene_ids or [str(s.get("id") or "") for s in scenes],
                )

            vals = np.asarray(list(merged.values()), dtype=np.float64)
            city_median = float(np.median(vals))
            min_lst = float(np.min(vals))
            max_lst = float(np.max(vals))
            coverage_pct = round(100.0 * len(merged) / len(cell_coords), 1)

            cells_payload = {
                hx: {
                    "lst_c": round(v, 2),
                    "anomaly_c": round(v - city_median, 2),
                }
                for hx, v in merged.items()
            }

            result: dict[str, Any] = {
                "available": True,
                "source": SOURCE_ID,
                "platform_label": "Landsat 8/9",
                "resolution_m": 100,
                "sampling_spacing_m": 60,
                "scene_ids": used_scene_ids,
                "scene_dates": used_scene_dates,
                "cloud_cover_pct": used_clouds,
                "city_median_lst_c": round(city_median, 2),
                "min_lst_c": round(min_lst, 2),
                "max_lst_c": round(max_lst, 2),
                "valid_cell_count": len(merged),
                "total_cell_count": len(cell_coords),
                "coverage_pct": coverage_pct,
                "from_cache": False,
                "cells": cells_payload,
            }

            _write_disk_cache(slug, res, result)
            _MEM_CACHE[cache_key] = result
            if len(_MEM_CACHE) > _MEM_CACHE_MAX:
                _MEM_CACHE.pop(next(iter(_MEM_CACHE)))
            if is_r2_write_enabled():
                r2_schedule_put(r2_key, result)

            return result
    except Exception as exc:
        logger.warning("[landsat_lst] fetch failed for %s: %s", city, exc)
        return _unavailable("Landsat 8/9 STAC service temporarily unavailable.")
