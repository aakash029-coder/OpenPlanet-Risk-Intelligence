"""
climate_engine/api/routers/climate.py — /api/climate-risk, /api/cities/search, /v1/city endpoints.
Delegates all scientific computation to compute_city_projection().
"""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request, Response, status
from fastapi.routing import APIRouter

from climate_engine.api._helpers import _data_unavailable, _rate_limited
from climate_engine.api.compute import compute_city_projection
from climate_engine.api.errors import ScientificDataUnavailableError, UpstreamRateLimitError
from climate_engine.api.physics.hex_grid import get_city_hexagons
from climate_engine.api.physics.uhi_field import fetch_dem_elevation_grid
from climate_engine.api.schemas import ClimateRiskRequest
from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.single_flight import single_flight_run
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store
from climate_engine.services.worldcover_service import get_or_build_worldcover_h3

router = APIRouter()
_rate_limit = get_rate_limit_string()


async def _compute_spatial_grid_payload(city: str, lat: float, lng: float, safe_res: int) -> dict:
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
        city, safe_res, center_lat=lat, center_lng=lng, ucdb_area_km2=ucdb_area_km2, id_uc_g0=id_uc_g0
    )
    hex_ids = list(hex_cov.hexagons)
    if not hex_ids:
        return {"res": safe_res, "cells": [], "source": "unavailable"}

    import h3

    coords = [h3.cell_to_latlng(hx) for hx in hex_ids]
    lats = [c[0] for c in coords]
    lngs = [c[1] for c in coords]
    dem_pts, has_dem = await fetch_dem_elevation_grid(min(lats), min(lngs), max(lats), max(lngs))
    wc = await get_or_build_worldcover_h3(
        city_name=city,
        lat=hex_cov.center_lat,
        lng=hex_cov.center_lng,
        hex_ids=hex_ids,
        res=hex_cov.resolution_used,
        dem_points=dem_pts if has_dem else None,
        cache_suffix="_hf60" if hex_cov.dropped_small_holes else "",
    )
    if wc is None:
        return {"res": hex_cov.resolution_used, "cells": [], "source": "fallback_unavailable"}
    return {
        "res": wc.res,
        "cells": [[hx, round(u, 3)] for hx, u in wc.cells],
        "cell_meta": wc.cell_meta or {},
        "source": wc.source,
        "coverage_method": hex_cov.coverage_method,
        "boundary_source": hex_cov.boundary_source,
        "center": [round(hex_cov.center_lat, 4), round(hex_cov.center_lng, 4)],
        "water_masked_count": wc.water_masked_count,
        "from_cache": wc.from_cache,
    }


@router.get("/api/spatial-grid", tags=["Spatial"])
@limiter.limit(_rate_limit)
async def get_spatial_grid(
    request: Request,
    response: Response,
    city: str,
    lat: float,
    lng: float,
    res: int = 8,
):
    """Return cached water-masked, ESA WorldCover 10m land-cover-scored H3 cells."""
    if not city.strip() or not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide valid city, lat [-90,90], and lng [-180,180].",
        )
    safe_res = max(6, min(9, int(res)))
    sf_key = f"spatial:{city.strip().lower()}:{round(lat, 3)}:{round(lng, 3)}:{safe_res}"
    payload = await single_flight_run(
        sf_key,
        lambda: _compute_spatial_grid_payload(city.strip(), lat, lng, safe_res),
    )
    response.headers["Cache-Control"] = "public, max-age=86400"
    return payload


@router.post("/api/climate-risk", tags=["Simulation"])
@limiter.limit(_rate_limit)
async def climate_risk(request: Request, req: ClimateRiskRequest, response: Response):
    location_query = req.location_hint.strip()
    if not location_query.split(",")[0].strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="location_hint must contain at least a city name.",
        )
    try:
        return await compute_city_projection(
            city=location_query,
            lat=req.lat,
            lng=req.lng,
            ssp=req.ssp,
            year=2050,
            canopy=float(req.canopy_offset_pct),
            cool_roof=float(req.albedo_offset_pct),
            elevation=float(req.elevation or 0.0),
            include_hex=True,
            include_ai=False,
            include_eras=False,
            strict_coords=True,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except UpstreamRateLimitError as exc:
        raise _rate_limited(str(exc), exc.retry_after_s) from exc
    except ScientificDataUnavailableError as exc:
        raise _data_unavailable(str(exc)) from exc


@router.get("/api/cities/search", tags=["Geocoding"])
async def search_ucdb_cities(response: Response, q: str = "", limit: int = 10):
    """Strict 11,117-city search over GHS-UCDB R2024A (zero external geocoders)."""
    response.headers["Cache-Control"] = "public, max-age=86400"
    store = get_ucdb_store()
    return {"results": store.search_cities(q, limit=limit)}


@router.get("/v1/city", tags=["Cities"])
async def get_v1_city(
    name: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
):
    """Return full UCDB city profile, multi-hazard scores, and slider constraints."""
    store = get_ucdb_store()
    row = None
    if lat is not None and lng is not None:
        row = store.lookup_by_coords(lat, lng)
    elif name and name.strip():
        q = name.strip()
        parts = [p.strip() for p in q.split(",", 1)]
        row = store.lookup_by_name(parts[0], parts[1] if len(parts) > 1 else None)
        if row is None:
            hits = store.search_cities(q, limit=1)
            if hits:
                row = store.lookup_by_name(hits[0]["city_name"], hits[0]["country_name"])
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide ?name= or ?lat=&lng= query parameters.",
        )

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="City not found in GHS-UCDB dataset.",
        )

    profile = store.build_urban_profile(row)
    ws_score = profile.get("water_stress_score")
    canopy_warn = bool(
        profile.get("canopy_water_warning")
        or (ws_score is not None and float(ws_score) >= 3.0)
    )
    return {
        "meta": {
            "ucdb_id": profile["ucdb_id"],
            "city_name": profile["city_name"],
            "country_name": profile["country_name"],
            "iso3": profile["iso3"],
            "lat": round(row["lat"], 5),
            "lng": round(row["lng"], 5),
            "koppen_code": profile.get("koppen_code"),
            "koppen_label": profile.get("koppen_label"),
            "source": profile["source"],
        },
        "demographics_and_exposure": {
            "pop_2025": profile["pop_2025"],
            "area_km2": profile["area_km2"],
            "pop_density_per_km2": profile["pop_density_per_km2"],
            "gdp_nominal_usd": profile["gdp_nominal_usd"],
            "gdp_per_capita_usd": profile["gdp_per_capita_usd"],
            "hdi_2020": profile["hdi_2020"],
            "hospitals_per_100k": profile["hospitals_per_100k"],
        },
        "urban_morphology": {
            "built_pct": profile["built_pct"],
            "building_height_avg_m": profile["building_height_avg_m"],
            "lcz_code": profile["lcz_code"],
            "lcz_label": profile["lcz_label"],
            "current_tree_canopy_pct": profile.get("current_tree_canopy_pct"),
            "current_surface_albedo": profile.get("current_surface_albedo"),
        },
        "hazards": {
            "heat": {
                "utci_hot_days_1970": profile.get("utci_hot_days_1970"),
                "utci_hot_days_1990": profile.get("utci_hot_days_1990"),
                "utci_hot_days_2020": profile.get("utci_hot_days_2020"),
                "utci_hot_days_delta_50yr": profile.get("utci_hot_days_delta_50yr"),
                "koppen_ssp245_2070": profile.get("koppen_ssp245_2070"),
                "koppen_ssp585_2070": profile.get("koppen_ssp585_2070"),
            },
            "water_and_drought": {
                "water_stress_score": ws_score,
                "water_stress_label": profile.get("water_stress_label"),
                "water_depletion_score": profile.get("water_depletion_score"),
                "drought_risk_score": profile.get("drought_risk_score"),
                "overall_water_risk_score": profile.get("overall_water_risk_score"),
            },
            "flood": {
                "riverine_flood_risk_score": profile.get("riverine_flood_risk_score"),
                "coastal_flood_risk_score": profile.get("coastal_flood_risk_score"),
                "pluvial_flood_risk_score": profile.get("pluvial_flood_risk_score"),
                "rx1day_mm": profile.get("rx1day_mm"),
                "dominant_flood_type": profile.get("dominant_flood_type"),
            },
        },
        "mitigation_plan": {
            "primary_action": profile.get("mitigation_primary_action"),
            "secondary_action": profile.get("mitigation_secondary_action"),
            "priority": profile.get("mitigation_priority"),
            "reason": profile.get("mitigation_reason"),
            "slider_constraints": {
                "max_feasible_canopy_increase_pct": profile.get("max_feasible_canopy_increase_pct"),
                "paintable_roof_fraction_cap": profile.get("paintable_roof_fraction_cap"),
                "canopy_water_warning": canopy_warn,
            },
        },
    }
