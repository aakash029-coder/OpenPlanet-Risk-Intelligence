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
