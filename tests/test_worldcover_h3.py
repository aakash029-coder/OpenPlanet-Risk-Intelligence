"""Unit tests for ESA WorldCover 10m COG reader, water masking & land-cover UHI scoring."""
from __future__ import annotations

import asyncio
import math
import os
import struct
import zlib
from unittest.mock import AsyncMock, patch

import h3
import numpy as np

from climate_engine.services.worldcover_service import (
    RasterPatch,
    compute_worldcover_h3_scores,
    decode_tile_bytes,
    fetch_worldcover_patches_for_bbox,
    parse_cog_header,
    tile_id_for_latlng,
    tiles_for_bbox,
)


def _build_synthetic_deflate_cog(data: np.ndarray, origin_lng: float, origin_lat: float, span_deg: float = 3.0) -> bytes:
    """Construct a valid minimal classic TIFF/COG buffer with DEFLATE compression (tag 259=8)."""
    h, w = data.shape
    compressed = zlib.compress(data.tobytes())
    # Layout: 8-byte header | IFD (10 entries * 12 + 2 + 4 = 126 bytes) | pixel_scale (24B) | tiepoint (48B) | tile data
    ifd_off = 8
    n_entries = 10
    after_ifd = ifd_off + 2 + n_entries * 12 + 4
    ps_off = after_ifd
    tp_off = ps_off + 24
    tile_off = tp_off + 48

    ps = struct.pack("<ddd", span_deg / w, span_deg / h, 0.0)
    tp = struct.pack("<dddddd", 0.0, 0.0, 0.0, origin_lng, origin_lat, 0.0)
    entries = [
        (256, 4, 1, w),
        (257, 4, 1, h),
        (259, 3, 1, 8),            # DEFLATE
        (317, 3, 1, 1),            # predictor = 1
        (322, 4, 1, w),            # tile_w
        (323, 4, 1, h),            # tile_h
        (324, 4, 1, tile_off),     # tile offset
        (325, 4, 1, len(compressed)),  # tile byte count
        (33550, 12, 3, ps_off),    # ModelPixelScaleTag
        (33922, 12, 6, tp_off),    # ModelTiepointTag
    ]
    buf = bytearray()
    buf += b"II" + struct.pack("<HI", 42, ifd_off)
    buf += struct.pack("<H", n_entries)
    for tag, typ, cnt, val in entries:
        buf += struct.pack("<HHII", tag, typ, cnt, val)
    buf += struct.pack("<I", 0)  # next IFD = 0
    buf += ps + tp + compressed
    return bytes(buf)


def test_tile_id_all_four_hemispheres() -> None:
    assert tile_id_for_latlng(55.7558, 37.6173) == "N54E036"   # Moscow
    assert tile_id_for_latlng(19.0760, 72.8777) == "N18E072"   # Mumbai
    assert tile_id_for_latlng(-36.8485, 174.7633) == "S39E174"  # Auckland
    assert tile_id_for_latlng(40.7128, -74.0060) == "N39W075"  # New York
    assert tile_id_for_latlng(-23.5505, -46.6333) == "S24W048"  # Sao Paulo

    # Multi-tile bbox crossing 3-degree boundary at lat=54 / lng=36
    spans = tiles_for_bbox(53.8, 35.8, 54.2, 36.2)
    ids = {t[0] for t in spans}
    assert ids == {"N51E033", "N51E036", "N54E033", "N54E036"}


def test_synthetic_cog_header_and_deflate_roundtrip() -> None:
    arr = np.full((64, 64), 50, dtype=np.uint8)
    arr[20:40, 20:40] = 80
    cog = _build_synthetic_deflate_cog(arr, origin_lng=36.0, origin_lat=57.0, span_deg=3.0)
    hdr = parse_cog_header(cog, "N54E036")
    assert hdr.origin_lng == 36.0 and hdr.origin_lat == 57.0
    ov = hdr.overviews[0]
    raw_tile = cog[ov.tile_offsets[0] : ov.tile_offsets[0] + ov.tile_byte_counts[0]]
    decoded = decode_tile_bytes(raw_tile, ov)
    assert np.array_equal(decoded, arr)


def test_water_masking_excludes_rivers_and_built_beats_parks() -> None:
    # Build a synthetic city patch centered at (55.75, 37.62), ~16km x 16km
    h, w = 160, 160
    origin_lat, origin_lng = 55.83, 37.49
    pw, ph = 0.0016, 0.0010
    data = np.full((h, w), 50, dtype=np.uint8)  # Default: Built-up (Class 50)
    # Carve a wide river channel running through the middle (Class 80)
    data[70:92, :] = 80
    # Add a large urban park in the northern sector (Class 10) overlapping the H3 disk
    data[25:62, 40:125] = 10

    patch_obj = RasterPatch(data=data, origin_lng=origin_lng, origin_lat=origin_lat, pixel_w_deg=pw, pixel_h_deg=ph)

    c_cell = h3.latlng_to_cell(55.75, 37.62, 8)
    candidates = sorted(h3.grid_disk(c_cell, 5))
    res = compute_worldcover_h3_scores(candidates, [patch_obj])
    assert res is not None
    assert res.water_masked_count > 0
    assert res.kept_count > 0

    kept_map = dict(res.cells)

    # Every cell deep inside the river channel must be dropped (100% excluded)
    for hx in candidates:
        la, lo = h3.cell_to_latlng(hx)
        row = int((origin_lat - la) / ph)
        if 74 <= row <= 88:
            assert hx not in kept_map, f"River cell {hx} (row={row}) should have been masked!"

    # Built-up cells must score strictly hotter than park cells
    built_scores = []
    park_scores = []
    for hx, u in kept_map.items():
        la, lo = h3.cell_to_latlng(hx)
        row = int((origin_lat - la) / ph)
        col = int((lo - origin_lng) / pw)
        if 30 <= row <= 58 and 45 <= col <= 115:
            park_scores.append(u)
        elif 98 <= row <= 135 and 45 <= col <= 125:
            built_scores.append(u)

    assert built_scores and park_scores
    assert (sum(built_scores) / len(built_scores)) > (sum(park_scores) / len(park_scores)) + 0.35
    assert res.water_edge_cells > 0


def test_tiny_island_safety_guard_never_returns_empty() -> None:
    data = np.full((64, 64), 80, dtype=np.uint8)  # Almost all ocean
    # Tiny land islet with <90% water in a couple of cells
    data[30:34, 30:34] = 50
    patch_obj = RasterPatch(data=data, origin_lng=72.0, origin_lat=19.1, pixel_w_deg=0.002, pixel_h_deg=0.002)
    c_cell = h3.latlng_to_cell(19.036, 72.064, 8)
    candidates = sorted(h3.grid_disk(c_cell, 2))
    res = compute_worldcover_h3_scores(candidates, [patch_obj])
    assert res is not None
    assert len(res.cells) >= 1
    assert all(math.isfinite(u) and 0.0 <= u <= 1.0 for _, u in res.cells)


def test_offline_s3_timeout_graceful_fallback() -> None:
    env = {k: v for k, v in os.environ.items() if k != "OPENPLANET_DISABLE_LIVE_WORLDCOVER"}
    with (
        patch.dict(os.environ, env, clear=True),
        patch("climate_engine.services.worldcover_service._fetch_cog_header", new=AsyncMock(side_effect=TimeoutError("S3 down"))),
    ):
        patches = asyncio.run(fetch_worldcover_patches_for_bbox(55.6, 37.4, 55.9, 37.8))
    assert patches is None


def test_per_hex_land_cover_sums_to_100_and_strict_nulls_without_dem() -> None:
    """All 11 WorldCover classes sum to 100%, built > tree in core, tree > built in park, elev_m is None without DEM."""
    h, w = 160, 160
    origin_lat, origin_lng = 55.83, 37.49
    pw, ph = 0.0016, 0.0010
    data = np.full((h, w), 50, dtype=np.uint8)  # Built-up
    data[70:92, :] = 80                         # River (Class 80)
    data[25:62, 40:125] = 10                    # Urban park (Class 10)
    # Include Class 70 (snow/ice), Class 95 (mangrove), Class 100 (moss/lichen), Class 60 (bare)
    data[110:120, 40:55] = 70
    data[110:120, 55:70] = 100
    data[110:120, 70:85] = 60
    data[110:120, 85:100] = 95

    patch_obj = RasterPatch(data=data, origin_lng=origin_lng, origin_lat=origin_lat, pixel_w_deg=pw, pixel_h_deg=ph)
    c_cell = h3.latlng_to_cell(55.75, 37.62, 8)
    candidates = sorted(h3.grid_disk(c_cell, 5))

    # Without DEM -> elev_m MUST be None (never fake 0!)
    res = compute_worldcover_h3_scores(candidates, [patch_obj], dem_points=None)
    assert res is not None and res.cell_meta is not None
    found_park = False
    found_built = False
    found_edge = False
    for hx, _ in res.cells:
        m = res.cell_meta[hx]
        total = m["built_pct"] + m["tree_pct"] + m["veg_pct"] + m["bare_pct"] + m["water_pct"]
        assert total == 100, f"Cell {hx} summed to {total}%, expected 100%: {m}"
        assert m["lc_source"] == "esa_worldcover_2021_v200"
        assert m["elev_m"] is None, f"Expected None elev_m when DEM unavailable, got {m['elev_m']}"
        if m["tree_pct"] >= 80 and m["built_pct"] < 15:
            found_park = True
            assert m["tree_pct"] > m["built_pct"]
        if m["built_pct"] >= 80 and m["tree_pct"] < 15:
            found_built = True
            assert m["built_pct"] > m["tree_pct"]
        if m["water_edge"]:
            found_edge = True

    assert found_park and found_built and found_edge

    # With DEM -> elev_m MUST be integer meters (never None)
    dem_pts = [(55.70, 37.50, 140.0), (55.80, 37.50, 145.0), (55.70, 37.75, 160.0), (55.80, 37.75, 155.0)]
    res_dem = compute_worldcover_h3_scores(candidates, [patch_obj], dem_points=dem_pts)
    assert res_dem is not None and res_dem.cell_meta is not None
    for hx, _ in res_dem.cells:
        ev = res_dem.cell_meta[hx]["elev_m"]
        assert isinstance(ev, int) and 130 <= ev <= 170
