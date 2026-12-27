"""
climate_engine/services/worldcover_service.py — ESA WorldCover 10m (2021, v200) COG Reader.

Zero-GDAL, zero-API-key, low-bandwidth HTTP Range reader for the public AWS Open Data
Cloud-Optimized GeoTIFF bucket (CC BY 4.0):
  https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{TILE}_Map.tif

Uses Python stdlib `struct` + `zlib` + `numpy` + `httpx` because ESA WorldCover 2021
v200 COGs use DEFLATE compression (tag 259=8) with predictor=1 and 1024x1024 internal
tiles across 7 built-in overview levels (IFD 0..6: 36000x36000 down to 562x562).

Capabilities:
  1. Exact 3°x3° tile math across all 4 hemispheres (HTTP 404 ocean tiles = pure water).
  2. Overview-aware byte-range window reads (~30-80 m spacing, <= 512x512 px, <150 KB).
  3. Strict permanent-water masking (Class 80 river/lake/sea + Class 0 NoData).
  4. Real land-cover surface thermal index (Built-up vs Tree/Park vs Bare vs Veg +
     1-ring urban-fabric smoothing + water-edge breeze cooling + DEM lapse rate).
  5. Compact Cloudflare R2 + local disk cache (`cache/worldcover_h3_v1/{city}_r{res}.json.gz`).
  6. Graceful offline/timeout fallback (never raises into API callers).
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import heapq
import json
import logging
import math
import os
import re
import struct
import zlib
from collections import OrderedDict
from dataclasses import dataclass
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

WORLDCOVER_BASE_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"
WORLDCOVER_SOURCE_TAG = "esa_worldcover_10m_2021_v200"

_CACHE_DIR = Path(os.environ.get("OPENPLANET_WORLDCOVER_CACHE_DIR", "/tmp/worldcover_cache"))
_HEADER_BYTES = 32768
_MAX_WINDOW_PX = 512
_HTTP_TIMEOUT_S = 4.0
_LAPSE_RATE_C_PER_M = 0.0065
_MAX_TOPO_COOL_C = 2.4

_HDR_MEM_CACHE: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_TILE_MEM_CACHE: "OrderedDict[str, np.ndarray]" = OrderedDict()
_GRID_MEM_CACHE: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_MEM_CACHE_MAX = 128

# ESA WorldCover 10m v200 discrete class codes
_CLASS_NODATA = 0
_CLASS_TREE = 10
_CLASS_SHRUB = 20
_CLASS_GRASS = 30
_CLASS_CROP = 40
_CLASS_BUILT = 50
_CLASS_BARE = 60
_CLASS_SNOW = 70
_CLASS_WATER = 80
_CLASS_WETLAND = 90
_CLASS_MANGROVE = 95
_CLASS_MOSS = 100

WORLDCOVER_LC_SOURCE = "esa_worldcover_2021_v200"
WORLDCOVER_CACHE_PREFIX = "cache/worldcover_h3_v3"
WORLDCOVER_DISK_PREFIX = "v3"

_TIFF_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 12: 8, 16: 8}
_TIFF_TYPE_FMTS = {1: "B", 3: "H", 4: "I", 12: "d", 16: "Q"}


@dataclass(frozen=True)
class CogOverview:
    index: int
    width: int
    height: int
    tile_w: int
    tile_h: int
    compression: int
    predictor: int
    tile_offsets: tuple[int, ...]
    tile_byte_counts: tuple[int, ...]

    @property
    def tiles_across(self) -> int:
        return (self.width + self.tile_w - 1) // self.tile_w


@dataclass(frozen=True)
class CogHeader:
    tile_id: str
    origin_lng: float
    origin_lat: float
    span_lng: float
    span_lat: float
    overviews: tuple[CogOverview, ...]


@dataclass
class WorldCoverGridResult:
    cells: list[tuple[str, float]]  # [(h3_id, u_norm in [0, 1]), ...]
    res: int
    source: str
    water_masked_count: int = 0
    kept_count: int = 0
    water_edge_cells: int = 0
    from_cache: bool = False
    cell_meta: dict[str, dict[str, Any]] | None = None


def largest_remainder_pcts(counts: list[float]) -> list[int]:
    """Round non-negative category counts to integer percentages summing to EXACTLY 100."""
    total = float(sum(max(0.0, c) for c in counts))
    if total <= 0.0:
        return [0] * len(counts)
    raw = [(max(0.0, c) / total) * 100.0 for c in counts]
    floors = [int(math.floor(v)) for v in raw]
    remainder = 100 - sum(floors)
    if remainder > 0:
        order = sorted(range(len(raw)), key=lambda i: (raw[i] - floors[i], raw[i]), reverse=True)
        for idx in order[:remainder]:
            floors[idx] += 1
    elif remainder < 0:
        order = sorted(range(len(raw)), key=lambda i: (raw[i] - floors[i], -raw[i]))
        for idx in order[: (-remainder)]:
            if floors[idx] > 0:
                floors[idx] -= 1
    return floors


# ── Exact 3°×3° Tile Math ─────────────────────────────────────────────────────

def tile_bounds(lat_tile: int, lng_tile: int) -> tuple[float, float, float, float]:
    """Return (min_lat, min_lng, max_lat, max_lng) for a 3°×3° lower-left corner."""
    return (float(lat_tile), float(lng_tile), float(lat_tile + 3), float(lng_tile + 3))


def tile_id_for_latlng(lat: float, lng: float) -> str:
    """
    Snap (lat, lng) to its ESA WorldCover 3°×3° lower-left corner tile ID.
    Examples:
      (55.7558, 37.6173)  -> 'N54E036'
      (19.0760, 72.8777)  -> 'N18E072'
      (-36.8485, 174.763) -> 'S39E174'
      (40.7128, -74.0060) -> 'N39W075'
    """
    lat_c = max(-90.0, min(89.9999, float(lat)))
    lng_c = max(-180.0, min(179.9999, float(lng)))
    lat_tile = int(math.floor(lat_c / 3.0) * 3)
    lng_tile = int(math.floor(lng_c / 3.0) * 3)
    ns = "N" if lat_tile >= 0 else "S"
    ew = "E" if lng_tile >= 0 else "W"
    return f"{ns}{abs(lat_tile):02d}{ew}{abs(lng_tile):03d}"


def tiles_for_bbox(
    min_lat: float,
    min_lng: float,
    max_lat: float,
    max_lng: float,
) -> list[tuple[str, float, float, float, float]]:
    """Return unique (tile_id, t_min_lat, t_min_lng, t_max_lat, t_max_lng) covering bbox."""
    la0 = int(math.floor(max(-90.0, min_lat) / 3.0) * 3)
    la1 = int(math.floor(min(89.9999, max_lat) / 3.0) * 3)
    lo0 = int(math.floor(max(-180.0, min_lng) / 3.0) * 3)
    lo1 = int(math.floor(min(179.9999, max_lng) / 3.0) * 3)
    out: list[tuple[str, float, float, float, float]] = []
    for lt in range(la0, la1 + 1, 3):
        for lg in range(lo0, lo1 + 1, 3):
            ns = "N" if lt >= 0 else "S"
            ew = "E" if lg >= 0 else "W"
            tid = f"{ns}{abs(lt):02d}{ew}{abs(lg):03d}"
            out.append((tid, float(lt), float(lg), float(lt + 3), float(lg + 3)))
    return out


def tile_url(tid: str) -> str:
    return f"{WORLDCOVER_BASE_URL}/ESA_WorldCover_10m_2021_v200_{tid}_Map.tif"


def city_cache_key(city_name: str, lat: float, lng: float) -> str:
    norm = re.sub(r"[^a-z0-9]+", "_", city_name.strip().lower()).strip("_")[:48] or "city"
    digest = hashlib.sha256(f"{norm}|{lat:.3f}|{lng:.3f}".encode("utf-8")).hexdigest()[:10]
    return f"{norm}_{digest}"


# ── Pure-Python TIFF/COG Header & Tile Decoder ────────────────────────────────

def _read_tag_values(buf: bytes, endian: str, typ: int, cnt: int, raw_field: int) -> list[Any]:
    size = _TIFF_TYPE_SIZES.get(typ)
    fmt = _TIFF_TYPE_FMTS.get(typ)
    if size is None or fmt is None or cnt <= 0:
        return []
    total = size * cnt
    if total <= 4:
        data = struct.pack(endian + "I", raw_field)[:total]
    else:
        if raw_field + total > len(buf):
            raise ValueError(f"TIFF tag array out of header bounds ({raw_field + total} > {len(buf)})")
        data = buf[raw_field : raw_field + total]
    return list(struct.unpack(endian + (fmt * cnt), data))


def parse_cog_header(buf: bytes, tile_id: str, fallback_min_lng: float = 0.0, fallback_max_lat: float = 0.0) -> CogHeader:
    """Parse classic TIFF/COG IFDs and geo-transform strictly from raw header bytes."""
    if len(buf) < 16:
        raise ValueError("TIFF header too short")
    byte_order = buf[:2]
    if byte_order == b"II":
        endian = "<"
    elif byte_order == b"MM":
        endian = ">"
    else:
        raise ValueError(f"Invalid TIFF byte order: {byte_order!r}")

    magic, first_ifd = struct.unpack(endian + "HI", buf[2:8])
    if magic != 42:
        raise ValueError(f"Unsupported TIFF magic (expected classic 42, got {magic})")

    ifds: list[dict[int, tuple[int, int, int]]] = []
    off = first_ifd
    while off and len(ifds) < 12:
        if off + 2 > len(buf):
            raise ValueError(f"IFD offset {off} exceeds header length {len(buf)}")
        cnt = struct.unpack(endian + "H", buf[off : off + 2])[0]
        pos = off + 2
        tags: dict[int, tuple[int, int, int]] = {}
        for _ in range(cnt):
            if pos + 12 > len(buf):
                raise ValueError("Truncated IFD entry")
            tag, typ, n_vals, raw_val = struct.unpack(endian + "HHII", buf[pos : pos + 12])
            tags[tag] = (typ, n_vals, raw_val)
            pos += 12
        ifds.append(tags)
        off = struct.unpack(endian + "I", buf[pos : pos + 4])[0] if pos + 4 <= len(buf) else 0

    if not ifds:
        raise ValueError("No IFDs found in COG")

    # GeoTransform from IFD 0 (ModelPixelScaleTag 33550, ModelTiepointTag 33922)
    origin_lng, origin_lat = float(fallback_min_lng), float(fallback_max_lat)
    span_lng, span_lat = 3.0, 3.0
    t0 = ifds[0]
    w0 = int(_read_tag_values(buf, endian, *t0[256])[0]) if 256 in t0 else 36000
    h0 = int(_read_tag_values(buf, endian, *t0[257])[0]) if 257 in t0 else 36000
    if 33922 in t0:
        tp = _read_tag_values(buf, endian, *t0[33922])
        if len(tp) >= 6:
            origin_lng = float(tp[3])
            origin_lat = float(tp[4])
    if 33550 in t0:
        ps = _read_tag_values(buf, endian, *t0[33550])
        if len(ps) >= 2 and ps[0] > 0 and ps[1] > 0:
            span_lng = float(ps[0]) * w0
            span_lat = float(ps[1]) * h0

    overviews: list[CogOverview] = []
    for idx, t in enumerate(ifds):
        if not ({256, 257, 322, 323, 324, 325} <= set(t.keys())):
            continue
        w = int(_read_tag_values(buf, endian, *t[256])[0])
        h = int(_read_tag_values(buf, endian, *t[257])[0])
        tw = int(_read_tag_values(buf, endian, *t[322])[0])
        th = int(_read_tag_values(buf, endian, *t[323])[0])
        comp = int(_read_tag_values(buf, endian, *t[259])[0]) if 259 in t else 1
        pred = int(_read_tag_values(buf, endian, *t[317])[0]) if 317 in t else 1
        offs = tuple(int(v) for v in _read_tag_values(buf, endian, *t[324]))
        bcnts = tuple(int(v) for v in _read_tag_values(buf, endian, *t[325]))
        if comp in (1, 8) and pred == 1 and offs and len(offs) == len(bcnts):
            overviews.append(
                CogOverview(
                    index=idx,
                    width=w,
                    height=h,
                    tile_w=tw,
                    tile_h=th,
                    compression=comp,
                    predictor=pred,
                    tile_offsets=offs,
                    tile_byte_counts=bcnts,
                )
            )

    if not overviews:
        raise ValueError("No supported DEFLATE/uncompressed tiled overviews in COG")

    return CogHeader(
        tile_id=tile_id,
        origin_lng=origin_lng,
        origin_lat=origin_lat,
        span_lng=span_lng,
        span_lat=span_lat,
        overviews=tuple(overviews),
    )


def select_overview(
    header: CogHeader,
    min_lat: float,
    min_lng: float,
    max_lat: float,
    max_lng: float,
    max_window_px: int = _MAX_WINDOW_PX,
) -> CogOverview:
    """
    Pick the finest internal overview whose city bounding-box window fits within
    `max_window_px` (~30-80 m spacing for typical cities, minimal S3 byte transfer).
    """
    lat_frac = max(1e-4, (max_lat - min_lat) / max(1e-4, header.span_lat))
    lng_frac = max(1e-4, (max_lng - min_lng) / max(1e-4, header.span_lng))
    # Sort finest -> coarsest
    ordered = sorted(header.overviews, key=lambda o: o.width, reverse=True)
    # Prefer ~40m (width ~9000) or coarser over IFD 0/1 to keep S3 range reads fast (<150 KB)
    for ov in ordered:
        est_w = lng_frac * ov.width
        est_h = lat_frac * ov.height
        if ov.width <= 18000 and max(est_w, est_h) <= max_window_px:
            return ov
    return ordered[-1]


def decode_tile_bytes(raw: bytes, ov: CogOverview) -> np.ndarray:
    """Decompress a single uint8 TIFF tile into shape `(tile_h, tile_w)`."""
    if ov.compression == 8:
        data = zlib.decompress(raw)
    elif ov.compression == 1:
        data = raw
    else:
        raise ValueError(f"Unsupported TIFF compression: {ov.compression}")
    expected = ov.tile_w * ov.tile_h
    if len(data) < expected:
        raise ValueError(f"Decoded tile too short: {len(data)} < {expected}")
    return np.frombuffer(data[:expected], dtype=np.uint8).reshape((ov.tile_h, ov.tile_w))


# ── Asynchronous S3 Range Fetching (with Mem + Disk Cache) ───────────────────

async def _fetch_cog_header(
    client: httpx.AsyncClient,
    tid: str,
    t_min_lat: float,
    t_min_lng: float,
) -> Optional[CogHeader]:
    """Fetch and cache COG header bytes; returns None on HTTP 404 (ocean-only tile)."""
    cached = _HDR_MEM_CACHE.get(tid)
    if cached is not None:
        _HDR_MEM_CACHE.move_to_end(tid)
        return cached["header"]

    hdr_path = _CACHE_DIR / f"hdr_{tid}.bin"
    try:
        if hdr_path.exists():
            raw = hdr_path.read_bytes()
            if raw == b"404":
                _HDR_MEM_CACHE[tid] = {"header": None}
                return None
            hdr = parse_cog_header(raw, tid, fallback_min_lng=t_min_lng, fallback_max_lat=t_min_lat + 3.0)
            _HDR_MEM_CACHE[tid] = {"header": hdr}
            return hdr
    except Exception:
        pass

    url = tile_url(tid)
    resp = await client.get(url, headers={"Range": f"bytes=0-{_HEADER_BYTES - 1}"}, timeout=_HTTP_TIMEOUT_S)
    if resp.status_code == 404:
        _HDR_MEM_CACHE[tid] = {"header": None}
        try:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            hdr_path.write_bytes(b"404")
        except Exception:
            pass
        return None
    if resp.status_code not in (200, 206):
        raise httpx.HTTPStatusError(f"WorldCover header HTTP {resp.status_code}", request=resp.request, response=resp)

    raw = resp.content
    hdr = parse_cog_header(raw, tid, fallback_min_lng=t_min_lng, fallback_max_lat=t_min_lat + 3.0)
    _HDR_MEM_CACHE[tid] = {"header": hdr}
    if len(_HDR_MEM_CACHE) > _MEM_CACHE_MAX:
        _HDR_MEM_CACHE.popitem(last=False)
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        hdr_path.write_bytes(raw)
    except Exception:
        pass
    return hdr


async def _fetch_single_cog_tile(
    client: httpx.AsyncClient,
    tid: str,
    ov: CogOverview,
    tx: int,
    ty: int,
) -> Optional[np.ndarray]:
    tidx = ty * ov.tiles_across + tx
    if tidx < 0 or tidx >= len(ov.tile_offsets):
        return None
    offset = ov.tile_offsets[tidx]
    byte_cnt = ov.tile_byte_counts[tidx]
    if byte_cnt <= 0:
        return np.zeros((ov.tile_h, ov.tile_w), dtype=np.uint8)

    key = f"{tid}_i{ov.index}_{tx}_{ty}"
    mem = _TILE_MEM_CACHE.get(key)
    if mem is not None:
        _TILE_MEM_CACHE.move_to_end(key)
        return mem

    tile_path = _CACHE_DIR / f"tile_{key}.bin"
    try:
        if tile_path.exists():
            arr = decode_tile_bytes(tile_path.read_bytes(), ov)
            _TILE_MEM_CACHE[key] = arr
            if len(_TILE_MEM_CACHE) > _MEM_CACHE_MAX:
                _TILE_MEM_CACHE.popitem(last=False)
            return arr
    except Exception:
        pass

    url = tile_url(tid)
    resp = await client.get(
        url,
        headers={"Range": f"bytes={offset}-{offset + byte_cnt - 1}"},
        timeout=_HTTP_TIMEOUT_S,
    )
    if resp.status_code not in (200, 206):
        raise httpx.HTTPStatusError(f"WorldCover tile HTTP {resp.status_code}", request=resp.request, response=resp)

    raw = resp.content
    arr = decode_tile_bytes(raw, ov)
    _TILE_MEM_CACHE[key] = arr
    if len(_TILE_MEM_CACHE) > _MEM_CACHE_MAX:
        _TILE_MEM_CACHE.popitem(last=False)
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tile_path.write_bytes(raw)
    except Exception:
        pass
    return arr


@dataclass
class RasterPatch:
    """In-memory subset of a WorldCover raster tile (or synthetic test raster)."""
    data: np.ndarray  # shape (H, W), uint8 class codes
    origin_lng: float
    origin_lat: float
    pixel_w_deg: float
    pixel_h_deg: float
    tile_id: Optional[str] = None
    is_ocean_tile: bool = False

    @property
    def min_lat(self) -> float:
        return self.origin_lat - self.data.shape[0] * self.pixel_h_deg

    @property
    def max_lng(self) -> float:
        return self.origin_lng + self.data.shape[1] * self.pixel_w_deg

    def sample_cell_pixels(self, hx: str) -> tuple[int, np.ndarray]:
        """Return `(centroid_class, pixels_in_cell_footprint)` clamped strictly to valid tile bounds."""
        c_lat, c_lng = h3.cell_to_latlng(hx)
        boundary = h3.cell_to_boundary(hx)
        b_lats = [p[0] for p in boundary]
        b_lngs = [p[1] for p in boundary]
        h, w = self.data.shape
        if h <= 0 or w <= 0:
            return -1, np.empty(0, dtype=np.uint8)

        # Skip immediately if cell footprint does not overlap this patch's valid extent
        if (
            max(b_lats) < self.min_lat
            or min(b_lats) > self.origin_lat
            or max(b_lngs) < self.origin_lng
            or min(b_lngs) > self.max_lng
        ):
            return -1, np.empty(0, dtype=np.uint8)

        col_c = int((c_lng - self.origin_lng) / self.pixel_w_deg)
        row_c = int((self.origin_lat - c_lat) / self.pixel_h_deg)
        c_cls = int(self.data[row_c, col_c]) if (0 <= row_c < h and 0 <= col_c < w) else -1

        r0 = max(0, min(h, int(math.floor((self.origin_lat - max(b_lats)) / self.pixel_h_deg))))
        r1 = max(0, min(h, int(math.ceil((self.origin_lat - min(b_lats)) / self.pixel_h_deg))))
        c0 = max(0, min(w, int(math.floor((min(b_lngs) - self.origin_lng) / self.pixel_w_deg))))
        c1 = max(0, min(w, int(math.ceil((max(b_lngs) - self.origin_lng) / self.pixel_w_deg))))
        if r1 <= r0 or c1 <= c0:
            if c_cls >= 0:
                return c_cls, np.array([c_cls], dtype=np.uint8)
            return -1, np.empty(0, dtype=np.uint8)

        sub = self.data[r0:r1, c0:c1].ravel()
        return c_cls, sub


def _bucket_hexes_by_tile(hex_ids: list[str]) -> dict[str, list[str]]:
    """Assign each H3 cell strictly to its owning 3°×3° ESA WorldCover tile ID."""
    buckets: dict[str, list[str]] = {}
    for hx in hex_ids:
        c_lat, c_lng = h3.cell_to_latlng(hx)
        tid = tile_id_for_latlng(c_lat, c_lng)
        buckets.setdefault(tid, []).append(hx)
    return buckets


def _sample_cell_across_patches(
    hx: str,
    patches: list[RasterPatch],
    patches_by_tile: dict[str, list[RasterPatch]],
) -> tuple[int, int, int, int, int, int, int]:
    """
    Accumulate real ESA WorldCover pixel counts for one H3 cell across all overlapping
    valid tile patches without ever overwriting Tile 1 with Tile 2 or counting out-of-tile
    TIFF padding `0` bytes as permanent water (`Class 80`).

    Returns `(centroid_cls, water_raw, ocean_nodata_raw, built_raw, tree_raw, veg_raw, bare_raw)`.
    """
    c_lat, c_lng = h3.cell_to_latlng(hx)
    owner_tid = tile_id_for_latlng(c_lat, c_lng)
    ordered_patches = list(patches_by_tile.get(owner_tid, ()))
    if len(ordered_patches) < len(patches):
        seen_ids = {id(p) for p in ordered_patches}
        for p in patches:
            if id(p) not in seen_ids:
                ordered_patches.append(p)

    centroid_cls = -1
    water_raw = 0
    ocean_nodata_raw = 0
    built_raw = 0
    tree_raw = 0
    veg_raw = 0
    bare_raw = 0
    sampled_any = False

    for p in ordered_patches:
        cc, sub = p.sample_cell_pixels(hx)
        if cc > 0 and centroid_cls <= 0:
            centroid_cls = cc
        elif cc == 0 and p.is_ocean_tile and centroid_cls < 0:
            centroid_cls = 0
        if sub.size == 0:
            continue
        sampled_any = True
        water_raw += int(np.count_nonzero(sub == _CLASS_WATER))
        if p.is_ocean_tile:
            ocean_nodata_raw += int(np.count_nonzero(sub == _CLASS_NODATA))
        built_raw += int(np.count_nonzero(sub == _CLASS_BUILT))
        tree_raw += int(np.count_nonzero((sub == _CLASS_TREE) | (sub == _CLASS_MANGROVE)))
        veg_raw += int(
            np.count_nonzero(
                (sub == _CLASS_SHRUB)
                | (sub == _CLASS_GRASS)
                | (sub == _CLASS_CROP)
                | (sub == _CLASS_WETLAND)
                | (sub == _CLASS_MOSS)
            )
        )
        bare_raw += int(np.count_nonzero((sub == _CLASS_BARE) | (sub == _CLASS_SNOW)))

    if not sampled_any:
        return -1, -1, 0, 0, 0, 0, 0
    return centroid_cls, water_raw, ocean_nodata_raw, built_raw, tree_raw, veg_raw, bare_raw


async def fetch_worldcover_patches_for_bbox(
    min_lat: float,
    min_lng: float,
    max_lat: float,
    max_lng: float,
    *,
    hex_ids: Optional[list[str]] = None,
) -> Optional[list[RasterPatch]]:
    """
    Fetch minimal per-tile clamped overview-window WorldCover patches.
    When `hex_ids` is supplied, every tile's GeoTIFF window is computed strictly from
    the H3 cells assigned to THAT tile, and every internal 1024×1024 TIFF tile is
    cropped to `[valid_h, valid_w]` so zero-padding past `ov.width`/`ov.height` NEVER
    overhangs across a 3°×3° latitude or longitude seam.
    """
    if os.environ.get("OPENPLANET_DISABLE_LIVE_WORLDCOVER") == "1":
        return None

    tile_windows: list[tuple[str, float, float, float, float, float, float, float, float]] = []
    if hex_ids:
        buckets = _bucket_hexes_by_tile(hex_ids)
        if not buckets or len(buckets) > 4:
            return None
        pad = 0.015  # ~1.6 km margin for hexes whose boundary straddles a seam
        for tid, t_hexes in buckets.items():
            t_lats = [h3.cell_to_latlng(hx)[0] for hx in t_hexes]
            t_lngs = [h3.cell_to_latlng(hx)[1] for hx in t_hexes]
            ns_sign = 1.0 if tid[0] == "N" else -1.0
            ew_sign = 1.0 if tid[3] == "E" else -1.0
            t_min_lat = ns_sign * int(tid[1:3])
            t_min_lng = ew_sign * int(tid[4:7])
            t_max_lat, t_max_lng = t_min_lat + 3.0, t_min_lng + 3.0
            s_min_lat = max(t_min_lat, min(t_lats) - pad)
            s_max_lat = min(t_max_lat, max(t_lats) + pad)
            s_min_lng = max(t_min_lng, min(t_lngs) - pad)
            s_max_lng = min(t_max_lng, max(t_lngs) + pad)
            tile_windows.append(
                (tid, t_min_lat, t_min_lng, t_max_lat, t_max_lng, s_min_lat, s_min_lng, s_max_lat, s_max_lng)
            )
    else:
        tile_specs = tiles_for_bbox(min_lat, min_lng, max_lat, max_lng)
        if not tile_specs or len(tile_specs) > 4:
            return None
        for tid, t_min_lat, t_min_lng, t_max_lat, t_max_lng in tile_specs:
            tile_windows.append((
                tid,
                t_min_lat,
                t_min_lng,
                t_max_lat,
                t_max_lng,
                max(t_min_lat, min_lat),
                max(t_min_lng, min_lng),
                min(t_max_lat, max_lat),
                min(t_max_lng, max_lng),
            ))

    patches: list[RasterPatch] = []
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_S, trust_env=False) as client:
            for tid, t_min_lat, t_min_lng, t_max_lat, t_max_lng, sub_min_lat, sub_min_lng, sub_max_lat, sub_max_lng in tile_windows:
                hdr = await _fetch_cog_header(client, tid, t_min_lat, t_min_lng)
                if hdr is None:
                    # HTTP 404 ocean-only tile -> explicitly flagged `is_ocean_tile=True`
                    patches.append(
                        RasterPatch(
                            data=np.zeros((16, 16), dtype=np.uint8),
                            origin_lng=t_min_lng,
                            origin_lat=t_max_lat,
                            pixel_w_deg=3.0 / 16.0,
                            pixel_h_deg=3.0 / 16.0,
                            tile_id=tid,
                            is_ocean_tile=True,
                        )
                    )
                    continue

                ov = select_overview(hdr, sub_min_lat, sub_min_lng, sub_max_lat, sub_max_lng)

                pw_deg = hdr.span_lng / ov.width
                ph_deg = hdr.span_lat / ov.height
                px0 = max(0, min(ov.width - 1, int(math.floor((sub_min_lng - hdr.origin_lng) / pw_deg))))
                px1 = max(px0 + 1, min(ov.width, int(math.ceil((sub_max_lng - hdr.origin_lng) / pw_deg)) + 1))
                py0 = max(0, min(ov.height - 1, int(math.floor((hdr.origin_lat - sub_max_lat) / ph_deg))))
                py1 = max(py0 + 1, min(ov.height, int(math.ceil((hdr.origin_lat - sub_min_lat) / ph_deg)) + 1))

                tx0, tx1 = px0 // ov.tile_w, max(px0, px1 - 1) // ov.tile_w
                ty0, ty1 = py0 // ov.tile_h, max(py0, py1 - 1) // ov.tile_h

                coords = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
                if len(coords) > 6:
                    # Fallback one overview coarser if bbox somehow straddles too many tiles
                    coarser = sorted(hdr.overviews, key=lambda o: o.width)
                    ov = coarser[min(len(coarser) - 1, 2)]
                    pw_deg = hdr.span_lng / ov.width
                    ph_deg = hdr.span_lat / ov.height
                    px0 = max(0, min(ov.width - 1, int(math.floor((sub_min_lng - hdr.origin_lng) / pw_deg))))
                    px1 = max(px0 + 1, min(ov.width, int(math.ceil((sub_max_lng - hdr.origin_lng) / pw_deg)) + 1))
                    py0 = max(0, min(ov.height - 1, int(math.floor((hdr.origin_lat - sub_max_lat) / ph_deg))))
                    py1 = max(py0 + 1, min(ov.height, int(math.ceil((hdr.origin_lat - sub_min_lat) / ph_deg)) + 1))
                    tx0, tx1 = px0 // ov.tile_w, max(px0, px1 - 1) // ov.tile_w
                    ty0, ty1 = py0 // ov.tile_h, max(py0, py1 - 1) // ov.tile_h
                    coords = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]

                tiles = await asyncio.gather(
                    *[_fetch_single_cog_tile(client, tid, ov, tx, ty) for tx, ty in coords],
                    return_exceptions=False,
                )
                for (tx, ty), arr in zip(coords, tiles):
                    if arr is None:
                        continue
                    # CRITICAL: crop internal 1024×1024 TIFF padding strictly to valid overview
                    # bounds so rightmost/bottommost tiles NEVER overhang across 3°×3° seams with 0s.
                    valid_w = min(ov.tile_w, ov.width - tx * ov.tile_w, arr.shape[1])
                    valid_h = min(ov.tile_h, ov.height - ty * ov.tile_h, arr.shape[0])
                    if valid_w <= 0 or valid_h <= 0:
                        continue
                    cropped = arr[:valid_h, :valid_w]
                    patches.append(
                        RasterPatch(
                            data=cropped,
                            origin_lng=hdr.origin_lng + tx * ov.tile_w * pw_deg,
                            origin_lat=hdr.origin_lat - ty * ov.tile_h * ph_deg,
                            pixel_w_deg=pw_deg,
                            pixel_h_deg=ph_deg,
                            tile_id=tid,
                            is_ocean_tile=False,
                        )
                    )
    except Exception as exc:
        logger.debug("[worldcover] S3 fetch fallback (%s)", exc)
        return None

    return patches if patches else None


# ── Strict Permanent-Water Mask + Real Land-Cover Thermal Scoring ─────────────

def _idw_elev(lat: float, lng: float, dem_pts: list[tuple[float, float, float]], cos_lat: float) -> float:
    num = 0.0
    den = 0.0
    for s_lat, s_lng, s_el in dem_pts:
        dy = lat - s_lat
        dx = (lng - s_lng) * cos_lat
        d2 = dx * dx + dy * dy
        if d2 < 1e-10:
            return s_el
        w = 1.0 / d2
        num += w * s_el
        den += w
    return num / den if den > 0.0 else 0.0


def compute_worldcover_h3_scores(
    hex_ids: list[str],
    patches: list[RasterPatch],
    *,
    dem_points: Optional[list[tuple[float, float, float]]] = None,
) -> Optional[WorldCoverGridResult]:
    """
    Pure, deterministic WorldCover water-masking & thermal scoring over candidate H3 cells.
    Zero radial bullseye term and zero random/hash noise.
    """
    if not hex_ids or not patches:
        return None

    # Group patches by 3°×3° tile ID so multi-tile cities accumulate cleanly without overwrite
    patches_by_tile: dict[str, list[RasterPatch]] = {}
    for p in patches:
        if p.tile_id:
            patches_by_tile.setdefault(p.tile_id, []).append(p)

    # Sample exact class fractions across every candidate H3 cell (master dict keyed by h3_id)
    cell_stats_map: dict[str, dict[str, Any]] = {}
    for hx in hex_ids:
        if hx in cell_stats_map:
            continue
        centroid_cls, water_raw, ocean_nodata_raw, built_raw, tree_raw, veg_raw, bare_raw = (
            _sample_cell_across_patches(hx, patches, patches_by_tile)
        )
        if water_raw < 0:
            continue

        valid_n = built_raw + tree_raw + veg_raw + bare_raw + water_raw
        eff_water_raw = water_raw + ocean_nodata_raw
        denom = built_raw + tree_raw + veg_raw + bare_raw + eff_water_raw

        if denom <= 0:
            # All sampled pixels were non-ocean TIFF padding nodata — keep as neutral land (NEVER mask as water)
            cell_stats_map[hx] = {
                "hx": hx,
                "water_frac": 0.0,
                "built_frac": 0.0,
                "tree_frac": 0.0,
                "veg_frac": 0.0,
                "bare_frac": 0.0,
                "pcts": None,
                "centroid_cls": centroid_cls,
                "drop_water": False,
            }
            continue

        n = float(denom)
        water_frac = float(eff_water_raw) / n
        built_frac = float(built_raw) / n
        tree_frac = float(tree_raw) / n
        veg_frac = float(veg_raw) / n
        bare_frac = float(bare_raw) / n

        pcts = largest_remainder_pcts([built_raw, tree_raw, veg_raw, bare_raw, water_raw]) if valid_n > 0 else None

        drop_water = (water_frac >= 0.50) or (centroid_cls == _CLASS_WATER and water_frac >= 0.35)
        cell_stats_map[hx] = {
            "hx": hx,
            "water_frac": water_frac,
            "built_frac": built_frac,
            "tree_frac": tree_frac,
            "veg_frac": veg_frac,
            "bare_frac": bare_frac,
            "pcts": pcts,
            "centroid_cls": centroid_cls,
            "drop_water": drop_water,
        }

    cell_stats = list(cell_stats_map.values())
    if not cell_stats:
        return None

    kept = [s for s in cell_stats if not s["drop_water"]]
    dropped_water_ids = {s["hx"] for s in cell_stats if s["drop_water"]}

    # Anti-collapse safety guard: if water masking removes >85% of a valid urban centre's
    # H3 cells (impossible unless a COG tile read failed), preserve unmasked land cells with
    # neutral defaults instead of returning a handful of scattered dots.
    total_candidates = len(cell_stats)
    if total_candidates >= 25 and len(kept) < 0.15 * total_candidates:
        logger.warning(
            "[worldcover] Anti-collapse guard triggered: water masking dropped %d/%d cells (>85%%); "
            "preserving unmasked land cells with neutral defaults.",
            total_candidates - len(kept),
            total_candidates,
        )
        preserved = sorted(cell_stats, key=lambda s: s["water_frac"])
        min_keep = max(25, int(math.ceil(0.20 * total_candidates)))
        kept = [s for s in preserved if s["water_frac"] < 0.95]
        if len(kept) < min_keep:
            kept = preserved[: min(total_candidates, max(min_keep, len(kept)))]
        kept_ids = {s["hx"] for s in kept}
        dropped_water_ids = {s["hx"] for s in cell_stats if s["hx"] not in kept_ids}
    elif len(kept) < 10:
        fallback_land = sorted(
            (s for s in cell_stats if s["water_frac"] < 0.90),
            key=lambda s: s["water_frac"],
        )
        if fallback_land:
            kept = fallback_land[: max(10, len(kept))]
            kept_ids = {s["hx"] for s in kept}
            dropped_water_ids = {s["hx"] for s in cell_stats if s["hx"] not in kept_ids}

    if not kept:
        return None

    # 1. Surface thermal index strictly from real ESA WorldCover 10m fractions
    surf_heat: dict[str, float] = {}
    for s in kept:
        surf_heat[s["hx"]] = (
            1.00 * s["built_frac"]
            + 0.55 * s["bare_frac"]
            + 0.15 * s["veg_frac"]
            - 0.65 * s["tree_frac"]
            - 0.35 * s["water_frac"]
        )

    kept_set = set(surf_heat.keys())

    # 2. Neighborhood urban-fabric smoothing (1-ring H3 average, ~35% blend) + water-edge cooling
    smoothed: dict[str, float] = {}
    adj_water_map: dict[str, bool] = {}
    water_edge_count = 0
    for hx, base_h in surf_heat.items():
        nb_vals: list[float] = []
        adj_water = False
        try:
            for nb in h3.grid_ring(hx, 1):
                if nb in kept_set:
                    nb_vals.append(surf_heat[nb])
                elif nb in dropped_water_ids:
                    adj_water = True
        except Exception:
            pass
        nb_mean = (sum(nb_vals) / len(nb_vals)) if nb_vals else base_h
        h_val = 0.65 * base_h + 0.35 * nb_mean
        if adj_water:
            h_val -= 0.12  # Subtle waterfront breeze cooling along rivers/coasts/lakes
            water_edge_count += 1
        adj_water_map[hx] = adj_water
        smoothed[hx] = h_val

    # 3. Optional real DEM elevation lapse-rate modulation (−0.65 °C / 100 m above P10 valley floor)
    elev_by_cell: dict[str, int] = {}
    if dem_points and len(dem_points) >= 4:
        coords = {hx: h3.cell_to_latlng(hx) for hx in kept_set}
        mean_lat = sum(la for la, _ in coords.values()) / len(coords)
        cos_lat = max(0.15, math.cos(math.radians(mean_lat)))
        elevs = {hx: _idw_elev(la, lo, dem_points, cos_lat) for hx, (la, lo) in coords.items()}
        sorted_e = sorted(elevs.values())
        p10 = sorted_e[max(0, int(0.10 * (len(sorted_e) - 1)))]
        for hx in kept_set:
            dz = max(0.0, elevs[hx] - p10)
            cool_c = min(_MAX_TOPO_COOL_C, dz * _LAPSE_RATE_C_PER_M)
            # Scale relative to typical ~3°C urban UHI range
            smoothed[hx] -= (cool_c / 3.0) * 0.55
            elev_by_cell[hx] = int(round(elevs[hx]))

    # 4. Robust P2–P98 normalization to [0.0, 1.0] (zero radial bullseye, zero hash noise)
    vals_sorted = sorted(smoothed.values())
    if len(vals_sorted) >= 20:
        p2 = vals_sorted[max(0, int(0.02 * (len(vals_sorted) - 1)))]
        p98 = vals_sorted[min(len(vals_sorted) - 1, int(0.98 * (len(vals_sorted) - 1)))]
    else:
        p2, p98 = vals_sorted[0], vals_sorted[-1]
    span = p98 - p2

    kept_by_id = {s["hx"]: s for s in kept}
    cells_out: list[tuple[str, float]] = []
    cell_meta_out: dict[str, dict[str, Any]] = {}
    for hx in sorted(smoothed.keys()):
        if span > 1e-6:
            u_norm = max(0.0, min(1.0, (smoothed[hx] - p2) / span))
        else:
            u_norm = 0.5
        cells_out.append((hx, round(u_norm, 3)))
        pcts = kept_by_id[hx].get("pcts")
        water_pct = int(pcts[4]) if pcts is not None else None
        is_water_edge = bool(adj_water_map.get(hx) or (water_pct is not None and water_pct >= 5))
        cell_meta_out[hx] = {
            "built_pct": int(pcts[0]) if pcts is not None else None,
            "tree_pct": int(pcts[1]) if pcts is not None else None,
            "veg_pct": int(pcts[2]) if pcts is not None else None,
            "bare_pct": int(pcts[3]) if pcts is not None else None,
            "water_pct": water_pct,
            "water_edge": is_water_edge,
            "elev_m": elev_by_cell.get(hx),  # Strictly None when DEM missing (never fake 0)
            "lc_source": WORLDCOVER_LC_SOURCE if pcts is not None else None,
        }

    res_used = h3.get_resolution(cells_out[0][0]) if cells_out else 8
    return WorldCoverGridResult(
        cells=cells_out,
        res=res_used,
        source=WORLDCOVER_SOURCE_TAG,
        water_masked_count=len(dropped_water_ids),
        kept_count=len(cells_out),
        water_edge_cells=water_edge_count,
        from_cache=False,
        cell_meta=cell_meta_out,
    )


# ── Tier-3 Satellite Urban Footprint Flood-Fill (Zero-Circle Fallback) ────────

def choose_adaptive_h3_res(ucdb_area_km2: Optional[float]) -> int:
    """Choose adaptive H3 resolution: res 9 (<=550 km²), res 8 (550..4500 km²), res 7 (>4500 km²)."""
    area = float(ucdb_area_km2 or 0.0)
    if area > 4500.0:
        return 7
    if area > 550.0:
        return 8
    return 9


def _extract_satellite_urban_footprint(
    center_lat: float,
    center_lng: float,
    ucdb_area_km2: Optional[float],
    patches: list[RasterPatch],
    res: int = 8,
    min_built_frac: float = 0.12,
) -> list[str]:
    """
    Derive an organic, water-masked urban footprint directly from ESA WorldCover 10m
    built-up pixels using a max-heap BFS connected-component flood-fill anchored at
    (center_lat, center_lng). Eliminates artificial circular disk fallbacks when
    Nominatim /search and /reverse fail any polygon gate.
    """
    if not patches:
        return []

    area_ref = max(1.0, float(ucdb_area_km2) if ucdb_area_km2 and ucdb_area_km2 > 0 else 25.0)
    r_km = max(6.0, min(26.0, 1.6 * math.sqrt(area_ref / math.pi)))
    edge_km = float(h3.average_hexagon_edge_length(res, unit="km"))
    k = max(5, min(40, int(math.ceil(r_km / max(0.05, edge_km * 1.65)))))

    center_cell = h3.latlng_to_cell(center_lat, center_lng, res)
    candidate_ids = set(h3.grid_disk(center_cell, k))

    patches_by_tile: dict[str, list[RasterPatch]] = {}
    for p in patches:
        if p.tile_id:
            patches_by_tile.setdefault(p.tile_id, []).append(p)

    cos_lat = max(0.15, math.cos(math.radians(center_lat)))
    built_map: dict[str, float] = {}
    water_set: set[str] = set()
    dist_map: dict[str, float] = {}

    for hx in candidate_ids:
        centroid_cls, water_raw, ocean_nodata_raw, built_raw, tree_raw, veg_raw, bare_raw = (
            _sample_cell_across_patches(hx, patches, patches_by_tile)
        )
        if water_raw < 0:
            continue
        eff_water_raw = water_raw + ocean_nodata_raw
        denom = built_raw + tree_raw + veg_raw + bare_raw + eff_water_raw
        if denom <= 0:
            continue
        n = float(denom)
        water_frac = float(eff_water_raw) / n
        if (water_frac >= 0.50) or (centroid_cls == _CLASS_WATER and water_frac >= 0.35):
            water_set.add(hx)
            continue
        built_frac = float(built_raw) / n
        built_map[hx] = built_frac
        h_lat, h_lng = h3.cell_to_latlng(hx)
        dist_map[hx] = math.hypot(h_lat - center_lat, (h_lng - center_lng) * cos_lat) * 111.0

    if not built_map:
        return []

    # Choose seed in the core 3-ring (handles centroids falling on rivers, bridges, or parks)
    seed_ring = [hx for hx in h3.grid_disk(center_cell, 3) if hx in built_map]
    if seed_ring:
        urban_seeds = [hx for hx in seed_ring if built_map[hx] >= min_built_frac]
        seed = (
            max(urban_seeds, key=lambda h: (built_map[h], -dist_map.get(h, 0.0)))
            if urban_seeds
            else max(seed_ring, key=lambda h: (built_map[h], -dist_map.get(h, 0.0)))
        )
    else:
        seed = min(built_map.keys(), key=lambda h: (dist_map.get(h, 999.0), -built_map[h]))

    cell_area_km2 = float(h3.average_hexagon_area(res, unit="km^2"))
    max_area_km2 = max(1.6 * float(ucdb_area_km2 or 0.0), 45.0)
    max_cells = min(4000, max(25, int(math.ceil(max_area_km2 / max(0.01, cell_area_km2)))))

    # Max-heap BFS expanding across connected built-up land hexes (>= 12% built-up)
    selected: set[str] = {seed}
    seen: set[str] = {seed}
    heap: list[tuple[float, float, str]] = [(-built_map[seed], dist_map.get(seed, 0.0), seed)]

    while heap and len(selected) < max_cells:
        _neg_b, _d, cur = heapq.heappop(heap)
        try:
            nbs = h3.grid_ring(cur, 1)
        except Exception:
            continue
        for nb in nbs:
            if nb in seen or nb in water_set or nb not in built_map:
                continue
            seen.add(nb)
            bf = built_map[nb]
            if bf >= min_built_frac:
                selected.add(nb)
                heapq.heappush(heap, (-bf, dist_map.get(nb, 0.0), nb))
                if len(selected) >= max_cells:
                    break

    # Safety floor guaranteeing contiguous coverage (>= 25 cells, never scattered dots)
    if len(selected) < min(25, len(built_map)):
        for hx in sorted(built_map.keys(), key=lambda h: (dist_map.get(h, 999.0), -built_map[h])):
            selected.add(hx)
            if len(selected) >= min(25, len(built_map)):
                break

    # Fill 1-cell interior park/courtyard holes (>= 4 of 6 neighbors urban, permanent water masked)
    holes_to_fill: list[str] = []
    for hx in built_map:
        if hx in selected or hx in water_set:
            continue
        try:
            nbs = h3.grid_ring(hx, 1)
        except Exception:
            continue
        if sum(1 for nb in nbs if nb in selected) >= 4:
            holes_to_fill.append(hx)
    selected.update(holes_to_fill)

    return sorted(selected)


async def extract_satellite_urban_footprint_live(
    center_lat: float,
    center_lng: float,
    ucdb_area_km2: Optional[float] = None,
    res: Optional[int] = None,
) -> Optional[list[str]]:
    """Fetch minimal per-tile clamped ESA WorldCover 10m window and extract urban footprint."""
    eff_res = res if res is not None else choose_adaptive_h3_res(ucdb_area_km2)
    area_ref = max(1.0, float(ucdb_area_km2) if ucdb_area_km2 and ucdb_area_km2 > 0 else 25.0)
    r_km = max(6.0, min(26.0, 1.6 * math.sqrt(area_ref / math.pi)))
    edge_km = float(h3.average_hexagon_edge_length(eff_res, unit="km"))
    k = max(5, min(40, int(math.ceil(r_km / max(0.05, edge_km * 1.65)))))
    candidate_ids = list(h3.grid_disk(h3.latlng_to_cell(center_lat, center_lng, eff_res), k))
    d_lat = r_km / 110.5
    d_lng = r_km / (111.0 * max(0.15, math.cos(math.radians(center_lat))))
    patches = await fetch_worldcover_patches_for_bbox(
        center_lat - d_lat,
        center_lng - d_lng,
        center_lat + d_lat,
        center_lng + d_lng,
        hex_ids=candidate_ids,
    )
    if not patches:
        return None
    cells = _extract_satellite_urban_footprint(center_lat, center_lng, ucdb_area_km2, patches, res=eff_res)
    return cells if cells else None


# ── Compact Persistent Cache (Memory -> Disk -> R2 -> AWS S3 COG) ─────────────

def _read_disk_grid_cache(cache_name: str) -> Optional[dict[str, Any]]:
    path = _CACHE_DIR / f"{cache_name}.json.gz"
    try:
        if path.exists():
            return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    except Exception:
        pass
    return None


def _write_disk_grid_cache(cache_name: str, payload: dict[str, Any]) -> None:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        gz = gzip.compress(json.dumps(payload, separators=(",", ":")).encode("utf-8"), compresslevel=6)
        (_CACHE_DIR / f"{cache_name}.json.gz").write_bytes(gz)
    except Exception:
        pass


def _decode_cached_result(data: dict[str, Any]) -> WorldCoverGridResult:
    cells: list[tuple[str, float]] = []
    cell_meta: dict[str, dict[str, Any]] = {}
    src = str(data.get("source", WORLDCOVER_SOURCE_TAG))
    for row in data.get("cells") or []:
        hx = str(row[0])
        u = float(row[1])
        cells.append((hx, u))
        if len(row) >= 9:
            built_v = row[2]
            has_lc = built_v is not None
            cell_meta[hx] = {
                "built_pct": int(row[2]) if has_lc else None,
                "tree_pct": int(row[3]) if has_lc else None,
                "veg_pct": int(row[4]) if has_lc else None,
                "bare_pct": int(row[5]) if has_lc else None,
                "water_pct": int(row[6]) if has_lc else None,
                "water_edge": bool(row[7]),
                "elev_m": int(row[8]) if row[8] is not None else None,
                "lc_source": WORLDCOVER_LC_SOURCE if has_lc else None,
            }
    return WorldCoverGridResult(
        cells=cells,
        res=int(data["res"]),
        source=src,
        kept_count=len(cells),
        from_cache=True,
        cell_meta=cell_meta if cell_meta else None,
    )


def _cached_grid_covers_center(
    data: dict[str, Any],
    lat: float,
    lng: float,
    max_km: float = 5.0,
) -> bool:
    """Reject stale cached WorldCover grids whose nearest hex lies >5 km from (lat, lng)."""
    cells = data.get("cells") or []
    if not cells:
        return False
    cos_lat = max(0.15, math.cos(math.radians(lat)))
    d_lat = max_km / 110.5
    d_lng = max_km / (111.0 * cos_lat)
    for row in cells:
        if not row:
            continue
        try:
            h_lat, h_lng = h3.cell_to_latlng(str(row[0]))
        except Exception:
            continue
        if abs(h_lat - lat) <= d_lat and abs(h_lng - lng) <= d_lng:
            # Exact equirectangular distance check
            dist_km = math.hypot(h_lat - lat, (h_lng - lng) * cos_lat) * 111.0
            if dist_km <= max_km:
                return True
    return False


async def get_or_build_worldcover_h3(
    *,
    city_name: str,
    lat: float,
    lng: float,
    hex_ids: list[str],
    res: int,
    dem_points: Optional[list[tuple[float, float, float]]] = None,
    cache_suffix: str = "",
) -> Optional[WorldCoverGridResult]:
    """
    Resolve compact WorldCover v3 H3 scores + real per-hex attributes via:
      1. Memory LRU
      2. Local disk cache (/tmp/worldcover_cache/v3_*)
      3. Cloudflare R2 (`cache/worldcover_h3_v3/{city_key}_r{res}{cache_suffix}.json.gz`)
      4. Live AWS Open Data S3 COG overview Range read
    Returns None cleanly when offline or unavailable.
    """
    if not hex_ids:
        return None
    ckey = f"{WORLDCOVER_DISK_PREFIX}_{city_cache_key(city_name, lat, lng)}_r{res}{cache_suffix}"
    r2_key = f"{WORLDCOVER_CACHE_PREFIX}/{city_cache_key(city_name, lat, lng)}_r{res}{cache_suffix}.json.gz"

    # Tier 1: memory
    mem = _GRID_MEM_CACHE.get(ckey)
    if mem is not None:
        if _cached_grid_covers_center(mem, lat, lng):
            _GRID_MEM_CACHE.move_to_end(ckey)
            return _decode_cached_result(mem)
        logger.warning("[worldcover] Ignoring stale off-center mem cache %s for (%.4f, %.4f)", ckey, lat, lng)
        _GRID_MEM_CACHE.pop(ckey, None)

    # Tier 2: local disk
    disk = _read_disk_grid_cache(ckey)
    if isinstance(disk, dict) and disk.get("cells"):
        if _cached_grid_covers_center(disk, lat, lng):
            _GRID_MEM_CACHE[ckey] = disk
            return _decode_cached_result(disk)
        logger.warning("[worldcover] Ignoring stale off-center disk cache %s for (%.4f, %.4f)", ckey, lat, lng)

    # Tier 3: Cloudflare R2
    if is_r2_read_enabled():
        r2_data = await r2_get_json(r2_key)
        if isinstance(r2_data, dict) and r2_data.get("cells"):
            if _cached_grid_covers_center(r2_data, lat, lng):
                _GRID_MEM_CACHE[ckey] = r2_data
                _write_disk_grid_cache(ckey, r2_data)
                return _decode_cached_result(r2_data)
            logger.warning("[worldcover] Ignoring stale off-center R2 cache %s for (%.4f, %.4f)", r2_key, lat, lng)

    # Tier 4: Live AWS S3 COG per-tile clamped overview read
    lats = [h3.cell_to_latlng(hx)[0] for hx in hex_ids]
    lngs = [h3.cell_to_latlng(hx)[1] for hx in hex_ids]
    patches = await fetch_worldcover_patches_for_bbox(
        min(lats), min(lngs), max(lats), max(lngs), hex_ids=hex_ids
    )
    if not patches:
        return None

    result = compute_worldcover_h3_scores(hex_ids, patches, dem_points=dem_points)
    if result is None or not result.cells:
        return None

    compact_cells: list[list[Any]] = []
    meta_map = result.cell_meta or {}
    for hx, u in result.cells:
        m = meta_map.get(hx)
        if m and m.get("built_pct") is not None:
            compact_cells.append([
                hx,
                round(u, 3),
                m["built_pct"],
                m["tree_pct"],
                m["veg_pct"],
                m["bare_pct"],
                m["water_pct"],
                1 if m["water_edge"] else 0,
                m["elev_m"],
            ])
        else:
            compact_cells.append([hx, round(u, 3), None, None, None, None, None, 0, m.get("elev_m") if m else None])

    payload = {
        "res": result.res,
        "cells": compact_cells,
        "source": WORLDCOVER_SOURCE_TAG,
    }
    _GRID_MEM_CACHE[ckey] = payload
    if len(_GRID_MEM_CACHE) > _MEM_CACHE_MAX:
        _GRID_MEM_CACHE.popitem(last=False)
    _write_disk_grid_cache(ckey, payload)
    if is_r2_write_enabled():
        r2_schedule_put(r2_key, payload)

    logger.info(
        "[worldcover] '%s' r%d: kept=%d land cells, masked=%d water cells, edge=%d",
        city_name, result.res, result.kept_count, result.water_masked_count, result.water_edge_cells,
    )
    return result
