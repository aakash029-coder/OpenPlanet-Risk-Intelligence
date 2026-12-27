"""
tests/test_landsat_thermal.py

Unit tests for the isolated NASA/USGS Landsat 8 & 9 Collection 2 Level-2
Thermal Infrared (LST) service and GET /api/thermal-lst endpoint.
Zero live network calls.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import time
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient

from climate_engine.api.main import app
from climate_engine.services import landsat_thermal_service as lts

# ── 1. USGS Collection 2 Level-2 Kelvin -> Celsius Conversion ────────────────

def test_dn_to_lst_celsius_formula():
    """Verify exact USGS C2 L2 ST_B10/lwir11 formula: dn * 0.00341802 + 149.0 - 273.15."""
    # DN = 36322 -> 36322 * 0.00341802 + 149.0 = 273.14932... K -> ~0.0°C
    assert abs(lts.dn_to_lst_celsius(36322) - (36322 * 0.00341802 + 149.0 - 273.15)) < 1e-9
    # DN = 45000 -> ~29.66°C (typical warm urban surface)
    val = lts.dn_to_lst_celsius(45000)
    assert pytest.approx(val, abs=1e-4) == 45000 * 0.00341802 + 149.0 - 273.15
    # Vectorized numpy array parity
    arr = np.array([40000, 45000, 50000], dtype=np.float64)
    out = lts.dn_to_lst_celsius(arr)
    expected = arr * 0.00341802 + 149.0 - 273.15
    np.testing.assert_allclose(out, expected, rtol=0, atol=1e-9)


# ── 2. QA_PIXEL 0xBF Bitmask Filtering ───────────────────────────────────────

@pytest.mark.parametrize(
    "qa_val,expected_valid",
    [
        (0x0000, True),   # all clear bits zero
        (0x0040, True),   # bit 6 = Clear (allowed)
        (0x5540, True),   # bit 6 Clear + high-order confidence bits only
        (0x0001, False),  # bit 0 = Fill
        (0x0002, False),  # bit 1 = Dilated Cloud
        (0x0004, False),  # bit 2 = Cirrus
        (0x0008, False),  # bit 3 = Cloud
        (0x0010, False),  # bit 4 = Cloud Shadow
        (0x0020, False),  # bit 5 = Snow
        (0x0080, False),  # bit 7 = Water
        (0x00C0, False),  # Clear + Water -> masked
    ],
)
def test_qa_pixel_0xbf_bitmask(qa_val: int, expected_valid: bool):
    assert bool(lts.is_valid_qa_pixel(qa_val)) is expected_valid


def test_qa_pixel_bitmask_vectorized():
    qa = np.array([0x0040, 0x0001, 0x0008, 0x0080, 0x0000, 0x0010], dtype=np.int64)
    np.testing.assert_array_equal(
        lts.is_valid_qa_pixel(qa),
        np.array([True, False, False, False, True, False]),
    )


# ── 3. Pure-Python WGS84 -> UTM Projection ───────────────────────────────────

def test_latlon_to_utm_known_anchor():
    # Chicago (41.8781 N, 87.6298 W) -> UTM Zone 16N (EPSG:32616)
    e, n = lts.latlon_to_utm(41.8781, -87.6298, 32616)
    assert 447000 < e < 448500
    assert 4636000 < n < 4637500
    # Southern hemisphere check (Sydney ~33.87 S, 151.21 E, Zone 56S EPSG:32756)
    e_s, n_s = lts.latlon_to_utm(-33.8688, 151.2093, 32756)
    assert 333000 < e_s < 336000
    assert 6250000 < n_s < 6253000
    with pytest.raises(ValueError):
        lts.latlon_to_utm(0.0, 0.0, 4326)


# ── 4. STAC Scene Selection (_L2SP_ Filter + Footprint Coverage Preference) ─

def test_select_best_landsat_scenes_filters_and_prefers_coverage():
    city_bbox = [72.75, 18.88, 73.15, 19.32]
    features = [
        # Non-L2SP product -> must be excluded
        {
            "id": "LC09_L2SR_148047_20261209_02_T1",
            "bbox": [71.2, 17.7, 73.5, 19.9],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {"platform": "landsat-9", "eo:cloud_cover": 0.0, "datetime": "2026-12-09T05:30:00Z"},
        },
        # Cloud cover >= 25% -> must be excluded
        {
            "id": "LC09_L2SP_148047_20260710_02_T1",
            "bbox": [71.2, 17.7, 73.5, 19.9],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {"platform": "landsat-9", "eo:cloud_cover": 31.0, "datetime": "2026-07-10T05:30:00Z"},
        },
        # Partial north-edge graze (low overlap ~25%)
        {
            "id": "LC09_L2SP_148046_20261014_02_T1",
            "bbox": [71.6, 19.20, 73.84, 21.3],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {"platform": "landsat-9", "eo:cloud_cover": 0.0, "datetime": "2026-10-14T05:30:00Z"},
        },
        # Full city coverage scene (must rank #1!)
        {
            "id": "LC08_L2SP_148047_20261107_02_T1",
            "bbox": [71.26, 17.70, 73.48, 19.86],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {"platform": "landsat-8", "eo:cloud_cover": 0.5, "datetime": "2026-11-07T05:30:00Z"},
        },
    ]
    picked = lts.select_best_landsat_scenes(features, 19.076, city_bbox=city_bbox, max_scenes=2)
    assert len(picked) == 2
    assert picked[0]["id"] == "LC08_L2SP_148047_20261107_02_T1"


# ── 5. SAS Token Caching & 5-Minute Pre-Expiry Refresh ───────────────────────

def test_sas_token_cache_and_refresh():
    async def _run():
        lts._SAS_TOKEN = None
        lts._SAS_EXPIRY_EPOCH = 0.0
        future_exp = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30)).isoformat()
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json = MagicMock(return_value={"token": "tok_v1", "msft:expiry": future_exp})
        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_resp)

        t1 = await lts.get_sas_token(mock_client)
        t2 = await lts.get_sas_token(mock_client)
        assert t1 == "tok_v1"
        assert t2 == "tok_v1"
        assert mock_client.get.await_count == 1  # cached!

        # Simulate token inside 5-minute refresh margin -> must re-fetch
        lts._SAS_EXPIRY_EPOCH = time.time() + 120.0
        mock_resp.json = MagicMock(return_value={"token": "tok_v2", "msft:expiry": future_exp})
        t3 = await lts.get_sas_token(mock_client)
        assert t3 == "tok_v2"
        assert mock_client.get.await_count == 2

    asyncio.run(_run())


# ── 6. Fail-Safe HTTP 200 Fallback on Timeout / Upstream Error ───────────────

def test_thermal_lst_endpoint_returns_200_on_timeout():
    client = TestClient(app)
    with (
        patch("climate_engine.api.routers.thermal._resolve_city_hex_ids", AsyncMock(return_value=(["882664c1a1fffff"] * 12, 8))),
        patch("climate_engine.services.landsat_thermal_service.is_r2_read_enabled", return_value=False),
        patch("climate_engine.services.landsat_thermal_service._read_disk_cache", return_value=None),
        patch("httpx.AsyncClient.post", side_effect=TimeoutError("simulated STAC timeout")),
    ):
        lts._MEM_CACHE.clear()
        resp = client.get("/api/thermal-lst", params={"city": "TimeoutTestCity, Nowhereland", "lat": 10.0, "lng": 20.0, "res": 8})
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert body["source"] == "nasa_usgs_landsat_c2_l2"
    assert body["cells"] == {}
    assert "reason" in body


def test_thermal_lst_invalid_coords_returns_200_unavailable():
    client = TestClient(app)
    resp = client.get("/api/thermal-lst", params={"city": "", "lat": 999.0, "lng": 0.0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert body["cells"] == {}


# ── 7. Greedy Multi-Swath WRS-2 Selection ────────────────────────────────────

def test_greedy_multi_swath_picks_distinct_wrs_paths():
    # City spans lng [90.0 .. 91.0], lat [23.0 .. 24.0] across 10 sample centroids
    coords = [(f"h{i}", 23.5, 90.05 + i * 0.1) for i in range(10)]
    city_bbox = [90.0, 23.0, 91.0, 24.0]
    features = [
        # Swath A (path 137/044) covers western 60% (cloud 0.2%)
        {
            "id": "LC09_L2SP_137044_20261110_02_T1",
            "bbox": [89.5, 22.8, 90.6, 24.2],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {
                "platform": "landsat-9",
                "landsat:wrs_path": "137",
                "landsat:wrs_row": "044",
                "eo:cloud_cover": 0.2,
                "datetime": "2026-11-10T04:30:00Z",
            },
        },
        # Same Swath A (different date, slightly cleaner cloud 0.1%): MUST NOT beat Swath B!
        {
            "id": "LC08_L2SP_137044_20261102_02_T1",
            "bbox": [89.5, 22.8, 90.6, 24.2],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {
                "platform": "landsat-8",
                "landsat:wrs_path": "137",
                "landsat:wrs_row": "044",
                "eo:cloud_cover": 0.1,
                "datetime": "2026-11-02T04:30:00Z",
            },
        },
        # Swath B (path 136/044) covers eastern 40% (cloud 2.5%) -> completes 100%!
        {
            "id": "LC09_L2SP_136044_20261025_02_T1",
            "bbox": [90.6, 22.8, 91.5, 24.2],
            "assets": {"lwir11": {}, "qa_pixel": {}},
            "properties": {
                "platform": "landsat-9",
                "landsat:wrs_path": "136",
                "landsat:wrs_row": "044",
                "eo:cloud_cover": 2.5,
                "datetime": "2026-10-25T04:30:00Z",
            },
        },
    ]
    picked = lts.select_best_landsat_scenes(
        features,
        23.5,
        city_bbox=city_bbox,
        sample_coords=coords,
        max_scenes=3,
    )
    ids = [p["id"] for p in picked]
    assert len(ids) == 2, f"Should stop after 2 scenes once 100% covered (got {ids})"
    assert ids[0] == "LC08_L2SP_137044_20261102_02_T1"
    assert ids[1] == "LC09_L2SP_136044_20261025_02_T1"
    assert lts.LANDSAT_CACHE_PREFIX == "cache/landsat_lst_v2"

