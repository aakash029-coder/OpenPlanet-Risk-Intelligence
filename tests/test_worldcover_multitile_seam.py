"""
tests/test_worldcover_multitile_seam.py — Regression guards for ESA WorldCover 3°×3° seams,
3-way Nominatim polygon gate, anti-collapse guard, v3 cache prefix, and PDF caption mapping.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import h3
import numpy as np
import pytest

from climate_engine.api.physics import hex_grid
from climate_engine.reporting.pdf_service import format_coverage_label
from climate_engine.services import worldcover_service as wc


def test_worldcover_cache_prefix_bumped_to_v3():
    assert wc.WORLDCOVER_CACHE_PREFIX == "cache/worldcover_h3_v3"
    assert wc.WORLDCOVER_DISK_PREFIX == "v3"


@pytest.mark.parametrize(
    "label,lat,lng,axis",
    [
        ("Dhaka 24N", 24.00, 90.4125, "lat"),
        ("Cairo 30N", 30.00, 31.2357, "lat"),
        ("Yangon 96E", 16.8661, 96.00, "lng"),
        ("London 0E", 51.5074, 0.00, "lng"),
    ],
)
def test_multitile_seam_sampling_never_overwrites_or_masks_padding_zeros(label, lat, lng, axis):
    """
    Reproduce the exact production bug: adjacent 3°×3° overview tiles contain
    large zero-padded border regions (Class 0). Sampling across both latitude and
    longitude seams must preserve 100% of real land cells from Tile 1 and Tile 2.
    """
    center_cell = h3.latlng_to_cell(lat, lng, 8)
    hex_ids = sorted(h3.grid_disk(center_cell, 4))  # 61 cells spanning BOTH sides of the seam

    if axis == "lat":
        t_lo = wc.tile_id_for_latlng(lat - 0.1, lng)
        t_hi = wc.tile_id_for_latlng(lat + 0.1, lng)
        # South tile: valid built-up land up to `lat`, zero padding is absent/cropped
        p_a = wc.RasterPatch(
            data=np.full((60, 120), 50, dtype=np.uint8),
            origin_lng=lng - 0.3,
            origin_lat=lat,
            pixel_w_deg=0.005,
            pixel_h_deg=0.005,
            tile_id=t_lo,
            is_ocean_tile=False,
        )
        # North tile: valid tree/built land above `lat`, PLUS overhanging zero-padding
        # extending SOUTH over Tile 1 (the exact N24E090 / N30E030 defect!)
        north_arr = np.full((120, 120), 50, dtype=np.uint8)
        north_arr[60:, :] = 0  # Overhanging TIFF padding zeros
        p_b = wc.RasterPatch(
            data=north_arr,
            origin_lng=lng - 0.3,
            origin_lat=lat + 0.3,
            pixel_w_deg=0.005,
            pixel_h_deg=0.005,
            tile_id=t_hi,
            is_ocean_tile=False,
        )
        patches = [p_a, p_b]
    else:
        t_w = wc.tile_id_for_latlng(lat, lng - 0.1)
        t_e = wc.tile_id_for_latlng(lat, lng + 0.1)
        # West tile: valid built-up land up to `lng`, PLUS overhanging zero-padding
        # extending EAST over Tile 2 (the exact N15E093 / N51W003 defect!)
        west_arr = np.full((120, 120), 50, dtype=np.uint8)
        west_arr[:, 60:] = 0  # Overhanging TIFF padding zeros
        p_a = wc.RasterPatch(
            data=west_arr,
            origin_lng=lng - 0.3,
            origin_lat=lat + 0.3,
            pixel_w_deg=0.005,
            pixel_h_deg=0.005,
            tile_id=t_w,
            is_ocean_tile=False,
        )
        # East tile: valid built-up land starting at `lng`
        p_b = wc.RasterPatch(
            data=np.full((120, 60), 50, dtype=np.uint8),
            origin_lng=lng,
            origin_lat=lat + 0.3,
            pixel_w_deg=0.005,
            pixel_h_deg=0.005,
            tile_id=t_e,
            is_ocean_tile=False,
        )
        patches = [p_a, p_b]

    res = wc.compute_worldcover_h3_scores(hex_ids, patches)
    assert res is not None, f"{label}: WorldCover result unexpectedly None"
    assert res.kept_count == len(hex_ids), f"{label}: lost land cells across seam ({res.kept_count}/{len(hex_ids)})"
    assert res.water_masked_count == 0, f"{label}: padding zeros wrongly masked as water ({res.water_masked_count})"
    for hx, _u in res.cells:
        meta = (res.cell_meta or {})[hx]
        assert meta["built_pct"] == 100


def test_anti_collapse_guard_preserves_cells_when_over_85pct_water():
    center_cell = h3.latlng_to_cell(16.8661, 96.1951, 8)
    hex_ids = sorted(h3.grid_disk(center_cell, 3))  # 37 cells
    # 92% water (Class 80) simulating a corrupt tile read
    arr = np.full((100, 100), 80, dtype=np.uint8)
    arr[:15, :15] = 50
    patch = wc.RasterPatch(
        data=arr,
        origin_lng=96.0,
        origin_lat=17.0,
        pixel_w_deg=0.004,
        pixel_h_deg=0.004,
        tile_id="N15E096",
        is_ocean_tile=False,
    )
    res = wc.compute_worldcover_h3_scores(hex_ids, [patch])
    assert res is not None
    assert res.kept_count >= 25, f"Anti-collapse guard failed: kept={res.kept_count}/{len(hex_ids)}"


def test_3way_polygon_gate_rejects_province_sprawl_and_tiny_ward():
    # Yangon center: UCDB urban area ~545 km²
    lat, lng = 16.8661, 96.1951
    ucdb_area = 545.0

    # Bloated Yangon Region (~10,000 km², > max(4.5*545=2452.5, 2500))
    bloated_province = {
        "type": "Polygon",
        "coordinates": [[
            [95.70, 16.40],
            [96.65, 16.40],
            [96.65, 17.35],
            [95.70, 17.35],
            [95.70, 16.40],
        ]],
    }
    assert hex_grid._is_valid_city_polygon(bloated_province, lat, lng, ucdb_area_km2=ucdb_area) is False

    # Tiny single inner ward (~12 km², < 0.15*545=81.75 km²)
    tiny_ward = {
        "type": "Polygon",
        "coordinates": [[
            [96.17, 16.85],
            [96.21, 16.85],
            [96.21, 16.88],
            [96.17, 16.88],
            [96.17, 16.85],
        ]],
    }
    assert hex_grid._is_valid_city_polygon(tiny_ward, lat, lng, ucdb_area_km2=ucdb_area) is False

    # Realistic Yangon urban boundary (~900 km²)
    valid_city = {
        "type": "Polygon",
        "coordinates": [[
            [96.04, 16.72],
            [96.32, 16.72],
            [96.32, 17.00],
            [96.04, 17.00],
            [96.04, 16.72],
        ]],
    }
    assert hex_grid._is_valid_city_polygon(valid_city, lat, lng, ucdb_area_km2=ucdb_area) is True


@pytest.mark.asyncio
async def test_province_sprawl_triggers_satellite_worldcover_footprint():
    lat, lng = 16.8661, 96.1951
    bloated_cand = {
        "class": "boundary",
        "type": "administrative",
        "addresstype": "state",
        "lat": str(lat),
        "lon": str(lng),
        "extratags": {"admin_level": "4"},
        "boundingbox": ["16.40", "17.35", "95.70", "96.65"],
        "geojson": {
            "type": "Polygon",
            "coordinates": [[
                [95.70, 16.40],
                [96.65, 16.40],
                [96.65, 17.35],
                [95.70, 17.35],
                [95.70, 16.40],
            ]],
        },
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = [bloated_cand]
    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = False

    center_cell = h3.latlng_to_cell(lat, lng, 9)
    sat_cells = sorted(h3.grid_disk(center_cell, 3))
    sat_spy = AsyncMock(return_value=sat_cells)

    with (
        patch.object(hex_grid, "_try_ucdb_r2024a_polygon", return_value=None),
        patch.object(hex_grid, "_read_boundary_cache", return_value=None),
        patch.object(hex_grid, "_find_verified_city_polygon", return_value=None),
        patch.object(hex_grid, "_fetch_nominatim_reverse_boundary", new=AsyncMock(return_value=None)),
        patch.object(hex_grid, "_write_boundary_cache"),
        patch.object(wc, "extract_satellite_urban_footprint_live", sat_spy),
        patch.object(hex_grid.httpx, "AsyncClient", return_value=mock_cm),
    ):
        res = await hex_grid.get_city_hexagons(
            "Yangon, Myanmar", 9, center_lat=lat, center_lng=lng, ucdb_area_km2=545.0
        )

    sat_spy.assert_awaited_once()
    assert res.coverage_method == "satellite_worldcover_footprint"
    assert res.boundary_source == "satellite_worldcover_footprint"
    assert len(res.hexagons) >= 25


def test_pdf_caption_maps_satellite_worldcover_footprint_cleanly():
    assert format_coverage_label("ucdb_r2024a_polygon") == "EC JRC GHS-UCDB R2024A Urban Footprint"
    assert format_coverage_label("satellite_worldcover_footprint") == "ESA WorldCover 10m Urban Footprint"
    assert format_coverage_label("nominatim_polygon") == "OpenStreetMap Municipal Boundary"
    assert format_coverage_label("verified_metro_bounds") == "Verified Metropolitan Bounds"
    assert format_coverage_label("custom_some_source") == "Custom Some Source"
    assert format_coverage_label(None) == "Adaptive Urban Footprint"


def test_ucdb_polygons_store_adaptive_res_and_zero_nominatim():
    from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_polygon

    assert hex_grid.choose_ucdb_h3_res(100.0) == 9
    assert hex_grid.choose_ucdb_h3_res(180.0) == 9
    assert hex_grid.choose_ucdb_h3_res(545.0) == 8
    assert hex_grid.choose_ucdb_h3_res(2500.0) == 8
    assert hex_grid.choose_ucdb_h3_res(6611.0) == 7

    for name, lat, lng, expected_res in [
        ("Dhaka, Bangladesh", 23.8103, 90.4125, 7),
        ("Yangon, Myanmar", 16.8661, 96.1951, 8),
        ("Mumbai, India", 19.0760, 72.8777, 8),
        ("London, United Kingdom", 51.5074, -0.1278, 8),
        ("Cairo, Egypt", 30.0444, 31.2357, 8),
    ]:
        poly = get_ucdb_polygon(city_name=name, lat=lat, lng=lng)
        assert poly is not None, f"Missing UCDB polygon for {name}"
        assert poly["geojson"]["type"] in ("Polygon", "MultiPolygon")
        cov = hex_grid._try_ucdb_r2024a_polygon(name, lat, lng)
        assert cov is not None
        assert cov.coverage_method == "ucdb_r2024a_polygon"
        assert cov.resolution_used == expected_res
        assert 15 <= len(cov.hexagons) <= 5000


def test_filter_small_polygon_holes_drops_le_60km2_and_keeps_large_holes():
    # Exterior ~100 km x 100 km around Chicago
    outer = [[-88.4, 41.4], [-87.2, 41.4], [-87.2, 42.3], [-88.4, 42.3], [-88.4, 41.4]]
    # Small hole (~25 km² — airport / urban park -> must be DROPPED)
    small_hole = [[-87.95, 41.96], [-87.89, 41.96], [-87.89, 42.005], [-87.95, 42.005], [-87.95, 41.96]]
    # Huge rural floodplain hole (~220 km² -> must be KEPT)
    large_hole = [[-87.70, 41.60], [-87.52, 41.60], [-87.52, 41.73], [-87.70, 41.73], [-87.70, 41.60]]

    small_area = hex_grid._ring_geodesic_area_km2(small_hole)
    large_area = hex_grid._ring_geodesic_area_km2(large_hole)
    assert small_area <= 60.0
    assert large_area > 60.0

    poly = {"type": "Polygon", "coordinates": [outer, small_hole, large_hole]}
    filtered, dropped = hex_grid._filter_small_polygon_holes(poly, max_hole_km2=60.0)
    assert dropped is True
    assert len(filtered["coordinates"]) == 2  # outer + large_hole only
    assert filtered["coordinates"][1] == large_hole

    # Polygon with only large holes must report dropped=False (keeps v3 cache key untouched)
    large_only = {"type": "Polygon", "coordinates": [outer, large_hole]}
    filtered2, dropped2 = hex_grid._filter_small_polygon_holes(large_only, max_hole_km2=60.0)
    assert dropped2 is False
    assert len(filtered2["coordinates"]) == 2

    # MultiPolygon support
    mp = {"type": "MultiPolygon", "coordinates": [[outer, small_hole], [outer, large_hole]]}
    mp_out, mp_dropped = hex_grid._filter_small_polygon_holes(mp, max_hole_km2=60.0)
    assert mp_dropped is True
    assert len(mp_out["coordinates"][0]) == 1
    assert len(mp_out["coordinates"][1]) == 2
