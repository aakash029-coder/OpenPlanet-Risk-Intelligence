"""
tests/test_hex_containment_dhaka.py — Regression guard for Dhaka rural-strip polygon bug.

Ensures Nominatim candidates that miss the actual city centroid (like Dhamrai/Saturia
35 km NW of Dhaka 23.8103, 90.4125) are strictly rejected in both hex_grid.py and
worldcover_service.py cache validation.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import h3
import pytest

from climate_engine.api.physics import hex_grid
from climate_engine.services import worldcover_service

DHAKA_LAT, DHAKA_LNG = 23.8103, 90.4125

DHAMRAI_STRIP = {
    "class": "boundary",
    "type": "administrative",
    "addresstype": "county",
    "lat": "23.9500",
    "lon": "90.0800",
    "extratags": {"admin_level": "6"},
    "boundingbox": ["23.85", "24.08", "90.00", "90.18"],
    "geojson": {
        "type": "Polygon",
        "coordinates": [[
            [90.00, 23.85],
            [90.18, 23.85],
            [90.18, 24.08],
            [90.00, 24.08],
            [90.00, 23.85],
        ]],
    },
}

DHAKA_CORE = {
    "class": "boundary",
    "type": "administrative",
    "addresstype": "city",
    "lat": "23.8103",
    "lon": "90.4125",
    "extratags": {"admin_level": "6"},
    "boundingbox": ["23.70", "23.92", "90.32", "90.52"],
    "geojson": {
        "type": "Polygon",
        "coordinates": [[
            [90.32, 23.70],
            [90.52, 23.70],
            [90.52, 23.92],
            [90.32, 23.92],
            [90.32, 23.70],
        ]],
    },
}


def test_dhamrai_strip_rejected_and_dhaka_core_accepted():
    assert hex_grid._polygon_candidate_is_valid(DHAMRAI_STRIP, DHAKA_LAT, DHAKA_LNG) is False
    assert hex_grid._polygon_candidate_is_valid(DHAKA_CORE, DHAKA_LAT, DHAKA_LNG) is True


def test_worldcover_cache_rejects_stale_off_center_dhamrai_grid():
    dhamrai_hex = h3.latlng_to_cell(23.95, 90.08, 8)
    dhaka_hex = h3.latlng_to_cell(DHAKA_LAT, DHAKA_LNG, 8)
    assert worldcover_service._cached_grid_covers_center({"cells": [[dhamrai_hex, 0.5]]}, DHAKA_LAT, DHAKA_LNG) is False
    assert worldcover_service._cached_grid_covers_center({"cells": [[dhaka_hex, 0.8]]}, DHAKA_LAT, DHAKA_LNG) is True


@pytest.mark.asyncio
async def test_get_city_hexagons_falls_back_to_dhaka_core_when_nominatim_returns_only_dhamrai():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [DHAMRAI_STRIP]

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    with (
        patch.object(hex_grid, "_try_ucdb_r2024a_polygon", return_value=None),
        patch.object(hex_grid, "_read_boundary_cache", return_value=None),
        patch.object(hex_grid, "_find_verified_city_polygon", return_value=None),
        patch.object(hex_grid, "_fetch_nominatim_reverse_boundary", new=AsyncMock(return_value=None)),
        patch.object(hex_grid.httpx, "AsyncClient", return_value=mock_cm),
    ):
        res = await hex_grid.get_city_hexagons("Dhaka, Bangladesh", 8, center_lat=DHAKA_LAT, center_lng=DHAKA_LNG)

    assert res.boundary_source == "authoritative_coords_containment_guard"
    assert hex_grid._hexagons_cover_center(res.hexagons, DHAKA_LAT, DHAKA_LNG, max_km=2.0) is True
    # None of the hexagons should sit out in Dhamrai (~35 km NW)
    for hx in res.hexagons:
        h_lat, h_lng = h3.cell_to_latlng(hx)
        assert hex_grid._haversine_km(h_lat, h_lng, DHAKA_LAT, DHAKA_LNG) < 25.0


@pytest.mark.asyncio
async def test_option2_reverse_fallback_accepts_dhaka_when_search_returns_only_dhamrai():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [DHAMRAI_STRIP]

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    rev_spy = AsyncMock(return_value=DHAKA_CORE)
    with (
        patch.object(hex_grid, "_try_ucdb_r2024a_polygon", return_value=None),
        patch.object(hex_grid, "_read_boundary_cache", return_value=None),
        patch.object(hex_grid, "_find_verified_city_polygon", return_value=None),
        patch.object(hex_grid, "_fetch_nominatim_reverse_boundary", rev_spy),
        patch.object(hex_grid, "_write_boundary_cache"),
        patch.object(hex_grid.httpx, "AsyncClient", return_value=mock_cm),
    ):
        res = await hex_grid.get_city_hexagons("Dhaka, Bangladesh", 8, center_lat=DHAKA_LAT, center_lng=DHAKA_LNG)

    rev_spy.assert_awaited_once()
    assert res.boundary_source in ("nominatim_polygon", "verified_metro_bounds")
    assert hex_grid._hexagons_cover_center(res.hexagons, DHAKA_LAT, DHAKA_LNG, max_km=2.0) is True
    assert h3.latlng_to_cell(23.95, 90.08, 8) not in res.hexagons


@pytest.mark.asyncio
async def test_get_city_hexagons_selects_dhaka_candidate_2_over_dhamrai_candidate_1():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [DHAMRAI_STRIP, DHAKA_CORE]

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    with (
        patch.object(hex_grid, "_try_ucdb_r2024a_polygon", return_value=None),
        patch.object(hex_grid, "_read_boundary_cache", return_value=None),
        patch.object(hex_grid, "_find_verified_city_polygon", return_value=None),
        patch.object(hex_grid, "_write_boundary_cache"),
        patch.object(hex_grid.httpx, "AsyncClient", return_value=mock_cm),
    ):
        res = await hex_grid.get_city_hexagons("Dhaka, Bangladesh", 8, center_lat=DHAKA_LAT, center_lng=DHAKA_LNG)

    assert res.boundary_source in ("nominatim_polygon", "verified_metro_bounds")
    assert hex_grid._hexagons_cover_center(res.hexagons, DHAKA_LAT, DHAKA_LNG, max_km=2.0) is True
    # Confirm none of the selected hexagons sit out in the rejected Dhamrai strip (~35 km NW)
    dhamrai_hex = h3.latlng_to_cell(23.95, 90.08, 8)
    assert dhamrai_hex not in res.hexagons


def test_extract_satellite_urban_footprint_organic_water_masked_and_fills_park_hole():
    import numpy as np

    # Build a synthetic WorldCover raster spanning ~0.35° x 0.35° around Dhaka
    origin_lat, origin_lng = 24.00, 90.24
    pw = ph = 0.002  # ~220 m pixels
    h = w = 175
    arr = np.full((h, w), 40, dtype=np.uint8)  # Default rural cropland

    center_cell = h3.latlng_to_cell(DHAKA_LAT, DHAKA_LNG, 8)
    urban_core = set(h3.grid_disk(center_cell, 2))  # 19 cells

    # Pick one interior neighbor as a 1-cell park hole (non-water, should be filled back)
    ring1 = list(h3.grid_ring(center_cell, 1))
    park_hole = ring1[0]
    # Pick an outer edge cell as permanent river water (should remain masked)
    ring2 = list(h3.grid_ring(center_cell, 2))
    river_cell = ring2[0]

    # Assign each raster pixel to its exact H3 cell (zero bounding-box bleed)
    for r in range(h):
        p_lat = origin_lat - (r + 0.5) * ph
        for c in range(w):
            p_lng = origin_lng + (c + 0.5) * pw
            hx = h3.latlng_to_cell(p_lat, p_lng, 8)
            if hx == river_cell:
                arr[r, c] = 80  # Permanent river water
            elif hx == park_hole:
                arr[r, c] = 10  # Interior 1-cell park hole
            elif hx in urban_core:
                arr[r, c] = 50  # Built-up urban fabric

    patch = worldcover_service.RasterPatch(
        data=arr,
        origin_lng=origin_lng,
        origin_lat=origin_lat,
        pixel_w_deg=pw,
        pixel_h_deg=ph,
    )
    footprint = worldcover_service._extract_satellite_urban_footprint(
        DHAKA_LAT, DHAKA_LNG, ucdb_area_km2=60.0, patches=[patch], res=8
    )
    fp_set = set(footprint)
    assert center_cell in fp_set
    assert park_hole in fp_set, "1-cell interior park hole (>=4/6 urban neighbors) must be filled"
    assert river_cell not in fp_set, "Permanent water cell must stay strictly masked"
    # Distant rural cells should NOT be included
    far_rural = h3.latlng_to_cell(23.95, 90.08, 8)
    assert far_rural not in fp_set


@pytest.mark.asyncio
async def test_get_city_hexagons_uses_tier3_worldcover_footprint_when_search_and_reverse_fail():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [DHAMRAI_STRIP]

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    center_cell = h3.latlng_to_cell(DHAKA_LAT, DHAKA_LNG, 8)
    fake_footprint = sorted(h3.grid_disk(center_cell, 2))
    sat_spy = AsyncMock(return_value=fake_footprint)

    with (
        patch.object(hex_grid, "_try_ucdb_r2024a_polygon", return_value=None),
        patch.object(hex_grid, "_read_boundary_cache", return_value=None),
        patch.object(hex_grid, "_find_verified_city_polygon", return_value=None),
        patch.object(hex_grid, "_fetch_nominatim_reverse_boundary", new=AsyncMock(return_value=None)),
        patch.object(hex_grid, "_write_boundary_cache"),
        patch.object(worldcover_service, "extract_satellite_urban_footprint_live", sat_spy),
        patch.object(hex_grid.httpx, "AsyncClient", return_value=mock_cm),
    ):
        res = await hex_grid.get_city_hexagons(
            "Dhaka, Bangladesh", 8, center_lat=DHAKA_LAT, center_lng=DHAKA_LNG, ucdb_area_km2=300.0
        )

    sat_spy.assert_awaited_once()
    assert res.boundary_source == "satellite_worldcover_footprint"
    assert res.coverage_method == "satellite_worldcover_footprint"
    assert hex_grid._hexagons_cover_center(res.hexagons, DHAKA_LAT, DHAKA_LNG, max_km=2.0) is True


@pytest.mark.asyncio
async def test_worldcover_stale_r2_cache_discarded_and_overwritten():
    import numpy as np

    stale_hex = h3.latlng_to_cell(23.95, 90.08, 8)  # Dhamrai (~35 km NW)
    stale_payload = {"res": 8, "cells": [[stale_hex, 0.7]], "source": worldcover_service.WORLDCOVER_SOURCE_TAG}

    dhaka_hex = h3.latlng_to_cell(DHAKA_LAT, DHAKA_LNG, 8)
    fresh_cells = sorted(h3.grid_disk(dhaka_hex, 2))
    patch_arr = np.full((64, 64), 50, dtype=np.uint8)
    fresh_patch = worldcover_service.RasterPatch(
        data=patch_arr,
        origin_lng=90.30,
        origin_lat=23.92,
        pixel_w_deg=0.004,
        pixel_h_deg=0.004,
    )

    put_spy = MagicMock()
    ckey = f"{worldcover_service.WORLDCOVER_DISK_PREFIX}_{worldcover_service.city_cache_key('Dhaka Test R2', DHAKA_LAT, DHAKA_LNG)}_r8"
    worldcover_service._GRID_MEM_CACHE.pop(ckey, None)

    try:
        with (
            patch.object(worldcover_service, "_read_disk_grid_cache", return_value=None),
            patch.object(worldcover_service, "_write_disk_grid_cache"),
            patch.object(worldcover_service, "is_r2_read_enabled", return_value=True),
            patch.object(worldcover_service, "is_r2_write_enabled", return_value=True),
            patch.object(worldcover_service, "r2_get_json", new=AsyncMock(return_value=stale_payload)),
            patch.object(worldcover_service, "fetch_worldcover_patches_for_bbox", new=AsyncMock(return_value=[fresh_patch])),
            patch.object(worldcover_service, "r2_schedule_put", put_spy),
        ):
            res = await worldcover_service.get_or_build_worldcover_h3(
                city_name="Dhaka Test R2",
                lat=DHAKA_LAT,
                lng=DHAKA_LNG,
                hex_ids=fresh_cells,
                res=8,
            )
        assert res is not None
        assert res.from_cache is False
        assert put_spy.called, "Stale off-center R2 entry must be overwritten after recompute"
        written_key, written_payload = put_spy.call_args.args
        assert "worldcover_h3_v3" in written_key
        assert worldcover_service._cached_grid_covers_center(written_payload, DHAKA_LAT, DHAKA_LNG) is True
    finally:
        worldcover_service._GRID_MEM_CACHE.pop(ckey, None)
