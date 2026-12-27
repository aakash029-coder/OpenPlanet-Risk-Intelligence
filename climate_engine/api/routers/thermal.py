"""
climate_engine/api/routers/thermal.py

Isolated GET /api/thermal-lst endpoint serving observed NASA/USGS Landsat 8 & 9
Collection 2 Level-2 Land Surface Temperature (lwir11) per H3 cell.

Strictly decoupled from /api/compute, /api/climate-risk, /api/spatial-grid, and
PDF generation. Always returns HTTP 200 with {"available": False, ...} on any
upstream error, cloud-cover miss, or timeout.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import Request, Response
from fastapi.routing import APIRouter

from climate_engine.api.physics.hex_grid import get_city_hexagons
from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.single_flight import single_flight_run
from climate_engine.services.landsat_thermal_service import (
    SOURCE_ID,
    fetch_landsat_lst_for_cells,
)
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store

logger = logging.getLogger(__name__)
router = APIRouter()
_rate_limit = get_rate_limit_string()


async def _resolve_city_hex_ids(city: str, lat: float, lng: float, safe_res: int) -> tuple[list[str], int]:
    """Read-only reuse of the offline UCDB + H3 hexagon resolver."""
    ucdb_area_km2: Optional[float] = None
    id_uc_g0: Optional[int | str] = None
    try:
        row = get_ucdb_store().lookup_by_coords(lat, lng)
        if row:
            if row.get("area_km2") is not None:
                ucdb_area_km2 = float(row["area_km2"])
            id_uc_g0 = row.get("ucdb_id")
    except Exception:
        ucdb_area_km2 = None

    hex_cov = await get_city_hexagons(
        city,
        safe_res,
        center_lat=lat,
        center_lng=lng,
        ucdb_area_km2=ucdb_area_km2,
        id_uc_g0=id_uc_g0,
    )
    return list(hex_cov.hexagons), int(hex_cov.resolution_used)


@router.get("/api/thermal-lst", tags=["Spatial"])
@limiter.limit(_rate_limit)
async def get_thermal_lst(
    request: Request,
    response: Response,
    city: str = "",
    lat: float = 0.0,
    lng: float = 0.0,
    res: int = 8,
):
    """Return observed Landsat 8/9 C2 L2 Land Surface Temperature (°C) per H3 cell."""
    clean_city = city.strip()
    if not clean_city or not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        return {
            "available": False,
            "source": SOURCE_ID,
            "reason": "Provide valid city, lat [-90,90], and lng [-180,180].",
            "cells": {},
        }

    safe_res = max(6, min(9, int(res)))
    sf_key = f"landsat_lst:{clean_city.lower()}:{round(lat, 3)}:{round(lng, 3)}:{safe_res}"

    async def _run() -> dict:
        try:
            hex_ids, used_res = await _resolve_city_hex_ids(clean_city, lat, lng, safe_res)
            if not hex_ids:
                return {
                    "available": False,
                    "source": SOURCE_ID,
                    "reason": "City H3 footprint unavailable.",
                    "cells": {},
                }
            return await fetch_landsat_lst_for_cells(
                city=clean_city,
                lat=lat,
                lng=lng,
                hex_ids=hex_ids,
                res=used_res,
            )
        except Exception as exc:
            logger.warning("[/api/thermal-lst] unexpected error for %s: %s", clean_city, exc)
            return {
                "available": False,
                "source": SOURCE_ID,
                "reason": "Landsat 8/9 LST temporarily unavailable.",
                "cells": {},
            }

    payload = await single_flight_run(sf_key, _run)
    if payload.get("available"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    else:
        response.headers["Cache-Control"] = "no-store"
    return payload
