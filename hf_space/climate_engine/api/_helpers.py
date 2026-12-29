"""
climate_engine/api/_helpers.py — Shared helpers for the API layer.

Contains: vault loaders, SSP helpers, UHI spatial decay, H3 hex grid generation.
Not intended for import by external code — use the public API in main.py.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
from typing import Optional

import h3
import pycountry
from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from global_land_mask import globe

from climate_engine.api.physics import (
    ISO3_MAP,
    ClimateZone,
    H3CoverageResult,
    detect_climate_archetype,
    get_city_hexagons,
)

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# City Coordinate Vault — local geocoding intercept (zero HTTP, zero 429 risk)
# ─────────────────────────────────────────────────────────────────────────────

try:
    _CITY_COORDS_PATH = os.path.join(
        os.path.dirname(__file__), "../data/city_coords.json"
    )
    with open(_CITY_COORDS_PATH, "r") as _f:
        _CITY_COORDS: dict = json.load(_f)
    logger.info("City Coords Vault loaded: %d entries", len(_CITY_COORDS))
except Exception as _e:
    logger.error("Failed to load city_coords.json: %s", _e)
    _CITY_COORDS = {}


def _coords_vault_key(city: str) -> Optional[str]:
    """Slug-match a raw city query string against the coordinate vault."""
    parts = [p.strip() for p in city.split(",")]

    def _slug(s: str) -> str:
        import unicodedata
        s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()
        s = re.sub(r"[^a-z0-9 ]", "", s.lower())
        return re.sub(r"\s+", "_", s.strip())

    if len(parts) >= 2:
        slug = _slug(f"{parts[0]} {parts[-1]}")
        if slug in _CITY_COORDS:
            return slug
    city_slug = _slug(parts[0])
    for key in _CITY_COORDS:
        if key.startswith(city_slug):
            return key
    return None


# ─────────────────────────────────────────────────────────────────────────────
# ISO2 → ISO3 helper
# ─────────────────────────────────────────────────────────────────────────────

def _iso2_to_iso3(iso2: str) -> str:
    if not iso2 or iso2 == "UN":
        return "WLD"
    try:
        country = pycountry.countries.get(alpha_2=iso2.upper())
        if country:
            return country.alpha_3
    except Exception:
        pass
    return ISO3_MAP.get(iso2, "WLD")


# ─────────────────────────────────────────────────────────────────────────────
# SSP Normalisation helpers
# ─────────────────────────────────────────────────────────────────────────────

_SSP_DISPLAY: dict[str, str] = {
    "ssp119": "SSP1-1.9",
    "ssp126": "SSP1-2.6",
    "ssp245": "SSP2-4.5",
    "ssp370": "SSP3-7.0",
    "ssp434": "SSP4-3.4",
    "ssp460": "SSP4-6.0",
    "ssp534": "SSP5-3.4",
    "ssp585": "SSP5-8.5",
}

_SSP_HIGH_EMISSION: frozenset[str] = frozenset({"ssp585", "ssp370"})


def _normalize_ssp(ssp: str) -> str:
    code = ssp.strip().lower().replace("-", "").replace(".", "")
    if code not in _SSP_DISPLAY:
        logger.warning(
            "[_normalize_ssp] Unrecognised SSP code '%s' (raw='%s'). "
            "Proceeding best-effort.",
            code,
            ssp,
        )
    return code


def _is_high_emission(ssp_code: str) -> bool:
    return ssp_code in _SSP_HIGH_EMISSION


# ─────────────────────────────────────────────────────────────────────────────
# Canonical error helpers
# ─────────────────────────────────────────────────────────────────────────────

def _data_unavailable(detail: str) -> HTTPException:
    logger.error("DATA UNAVAILABLE 503: %s", detail)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"Scientific Data Unavailable: {detail}",
    )


def _rate_limited(detail: str, retry_after_s: int = 45) -> HTTPException:
    retry_s = max(5, int(retry_after_s))
    logger.warning("UPSTREAM RATE LIMITED 429 (retry_after=%ds): %s", retry_s, detail)
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail or "Upstream climate projection API is temporarily rate-limited. Please retry in ~45 seconds.",
        headers={"Retry-After": str(retry_s)},
    )


def _rate_limited_client_fetch(
    detail: str,
    retry_after_s: int = 45,
    client_fetch: dict[str, str] | None = None,
) -> JSONResponse:
    """Return a structured HTTP 429 prompting the browser to fetch Open-Meteo directly."""
    retry_s = max(5, int(retry_after_s))
    logger.warning(
        "UPSTREAM RATE LIMITED 429 -> CLIENT_FETCH_REQUIRED (keys=%s, retry_after=%ds): %s",
        sorted((client_fetch or {}).keys()),
        retry_s,
        detail,
    )
    body: dict[str, object] = {
        "status": 429,
        "code": "CLIENT_FETCH_REQUIRED",
        "detail": detail or "Upstream climate projection API is temporarily rate-limited. Fetching directly from browser.",
        "retryAfter": retry_s,
    }
    if client_fetch:
        for k in ("cmip6_url", "era5_url"):
            val = client_fetch.get(k)
            if isinstance(val, str) and val.startswith("https://"):
                body[k] = val
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content=body,
        headers={"Retry-After": str(retry_s)},
    )


# ─────────────────────────────────────────────────────────────────────────────
# Köppen-Calibrated UHI Spatial Decay Parameters
# Sources:
#   Oke TR (1982) "The energetic basis of the urban heat island."
#     Q J R Meteorol Soc 108(455):1–24. Table 2 — UHI intensity by climate type.
#   Arnfield AJ (2003) "Two decades of urban climate research: a review of
#     turbulence, exchanges of energy and water, and the urban heat island."
#     Int J Climatol 23(1):1–26. §4.2 — lateral decay morphology.
#   Roth M (2007) "Review of atmospheric turbulence over cities."
#     Q J R Meteorol Soc 133(629):1551–1563. Fig. 3 — lateral decay profiles.
#
# Format: (core_warmth_offset, decay_per_km)
#   core_warmth_offset  — fractional risk addition at the urban centre
#   decay_per_km        — fractional reduction per km from centre
# ─────────────────────────────────────────────────────────────────────────────

# Biome-calibrated UHI amplitude & lateral decay parameters (°C span from urban
# core down to suburban/rural edge; Arnfield 2003, Oke 1982, Roth 2007).
# Screening Proxy Disclosure: ``risk_core_offset``, ``risk_decay_per_km``, and
# derived H3 ``risk_weight`` values ([0.05, 1.0]) are heuristic spatial weights
# informed by literature ranges — not city-specific empirical LST regressions.
# Format: (risk_core_offset, risk_decay_per_km, uhi_max_drop_c, uhi_c_per_km)
_UHI_DECAY_PARAMS: dict[ClimateZone, tuple[float, float, float, float]] = {
    ClimateZone.HYPER_ARID:          (0.14, 0.018, 4.5, 0.22),
    ClimateZone.LETHAL_HUMID:        (0.06, 0.025, 2.8, 0.16),
    ClimateZone.EXTREME_CONTINENTAL: (0.10, 0.024, 3.8, 0.20),
    ClimateZone.PERMAFROST:          (0.04, 0.038, 2.2, 0.18),
    ClimateZone.STANDARD:            (0.08, 0.028, 3.2, 0.18),
}


def compute_urban_uhi_delta(zone: ClimateZone, population: float) -> float:
    """Estimate core-to-rural Urban Heat Island intensity (°C) via Oke (1982) scaling."""
    base_span = _UHI_DECAY_PARAMS[zone][2]
    pop_scale = 0.72 + 0.14 * math.log10(max(100_000.0, float(population or 100_000.0)) / 100_000.0)
    return round(min(6.0, max(0.8, base_span * pop_scale)), 1)

_MIN_VIABLE_LAND_HEXES = 19


from climate_engine.api.physics.uhi_field import (
    compute_morphological_uhi_temps,
    fetch_dem_elevation_grid,
)
from climate_engine.services.worldcover_service import (
    WORLDCOVER_SOURCE_TAG,
    get_or_build_worldcover_h3,
)


def _compute_color_scale_domain(temps: list[float], min_span_c: float = 5.0) -> list[float]:
    """Compute a clean, rounded [min, max] domain bracketing actual hex °C values."""
    if not temps:
        return [15.0, 25.0]
    t_min = math.floor(min(temps))
    t_max = math.ceil(max(temps))
    if t_max - t_min < min_span_c:
        mid = 0.5 * (t_min + t_max)
        t_min = math.floor(mid - min_span_c / 2.0)
        t_max = math.ceil(mid + min_span_c / 2.0)
    return [float(t_min), float(t_max)]


# ─────────────────────────────────────────────────────────────────────────────
# H3 Hex Grid Generation Helper
# ─────────────────────────────────────────────────────────────────────────────

async def _generate_hex_grid_data(
    city_name: str,
    city_wbt: Optional[float],
    city_temp: float,
    p95_rh: float = 65.0,
    ann_mean: float = 15.0,
    resolution: int = 9,
    center_lat_hint: Optional[float] = None,
    center_lng_hint: Optional[float] = None,
    ucdb_area_km2: Optional[float] = None,
    id_uc_g0: Optional[int | str] = None,
) -> tuple[list[dict], str, dict]:
    """
    Generate H3 hex grid with Köppen-calibrated UHI distance-decay modelling and
    physical °C hex temperatures anchored to the city's projected Peak TXx.

    1. Resolves H3 cells via Nominatim polygon or authoritative-coords grid disk.
    2. Filters ocean cells using global_land_mask, with small-island/coastal fallback
       so tiny islands/peninsulas (Malé, Funafuti, Reykjavik) never collapse to 0 hexes.
    3. Computes physical per-hex `temp_c` anchored at `city_temp` (`Peak TXx`) in the
       urban core with Oke (1982)/Arnfield (2003) radial cooling outward.
    """
    try:
        hex_coverage: H3CoverageResult = await get_city_hexagons(
            city_name,
            resolution,
            center_lat=center_lat_hint,
            center_lng=center_lng_hint,
            ucdb_area_km2=ucdb_area_km2,
            id_uc_g0=id_uc_g0,
        )
        center_lat = hex_coverage.center_lat
        center_lng = hex_coverage.center_lng

        zone_obj = detect_climate_archetype(
            mean_temp=ann_mean, p95_rh=p95_rh, tx5d=city_temp, true_wbt=city_wbt
        )
        uhi_core, uhi_slope, uhi_drop_max, uhi_c_per_km = _UHI_DECAY_PARAMS[zone_obj.zone]

        wbt_ref = float(city_wbt) if city_wbt is not None else min(city_temp - 3.0, 22.0)
        base_intensity = min(0.85, max(0.1, (wbt_ref - 15.0) / 20.0))

        # Coastal / small-island protection: preserve core cells if 1km land-mask
        # drops below _MIN_VIABLE_LAND_HEXES.
        land_candidates: list[tuple[str, float, float]] = []
        all_candidates: list[tuple[str, float, float]] = []
        for hx in hex_coverage.hexagons:
            lat, lng = h3.cell_to_latlng(hx)
            all_candidates.append((hx, lat, lng))
            if globe.is_land(lat, lng):
                land_candidates.append((hx, lat, lng))

        if len(land_candidates) >= _MIN_VIABLE_LAND_HEXES:
            active_cells = land_candidates
        elif len(all_candidates) >= _MIN_VIABLE_LAND_HEXES:
            active_cells = all_candidates
        else:
            c_cell = h3.latlng_to_cell(center_lat, center_lng, resolution)
            disk_cells = list(h3.grid_disk(c_cell, 4))
            active_cells = [(hx, *h3.cell_to_latlng(hx)) for hx in disk_cells]

        cell_lats = [la for _, la, _ in active_cells]
        cell_lngs = [lo for _, _, lo in active_cells]
        dem_pts, has_dem = await fetch_dem_elevation_grid(
            min(cell_lats), min(cell_lngs), max(cell_lats), max(cell_lngs)
        )

        # Prefer real ESA WorldCover 10m land cover & strict permanent-water masking (cached in R2 + disk)
        wc_res = await get_or_build_worldcover_h3(
            city_name=city_name,
            lat=center_lat,
            lng=center_lng,
            hex_ids=[hx for hx, _, _ in active_cells],
            res=hex_coverage.resolution_used,
            dem_points=dem_pts if has_dem else None,
            cache_suffix="_hf60" if hex_coverage.dropped_small_holes else "",
        )

        hex_grid_data: list[dict] = []
        hex_temps: list[float] = []
        water_masked_cells = 0
        spread = max(1.5, float(uhi_drop_max))
        if wc_res is not None and wc_res.cells:
            water_masked_cells = wc_res.water_masked_count
            meta_map = wc_res.cell_meta or {}
            for hx, u_norm in wc_res.cells:
                la, lo = h3.cell_to_latlng(hx)
                hex_temp_c = round(float(city_temp) - (1.0 - float(u_norm)) * spread, 2)
                hex_temps.append(hex_temp_c)
                final_risk = min(1.0, max(0.05, base_intensity + (float(u_norm) - 0.35) * (uhi_core + 0.25)))
                m = meta_map.get(hx) or {}
                hex_grid_data.append({
                    "position": [float(lo), float(la)],
                    "temp_c": hex_temp_c,
                    "risk_weight": round(final_risk, 3),
                    "hex_id": str(hx),
                    "built_pct": m.get("built_pct"),
                    "tree_pct": m.get("tree_pct"),
                    "veg_pct": m.get("veg_pct"),
                    "bare_pct": m.get("bare_pct"),
                    "water_pct": m.get("water_pct"),
                    "water_edge": bool(m.get("water_edge", False)),
                    "elev_m": m.get("elev_m"),  # Strictly None when DEM missing
                    "lc_source": m.get("lc_source"),
                })
            # Enforce strict peak anchor: max(temp_c) == round(city_temp, 2)
            if hex_grid_data:
                target_peak = round(float(city_temp), 2)
                cur_peak = max(float(it["temp_c"]) for it in hex_grid_data)
                if abs(target_peak - cur_peak) > 1e-6:
                    shift = target_peak - cur_peak
                    for it in hex_grid_data:
                        it["temp_c"] = round(float(it["temp_c"]) + shift, 2)
                    hex_temps = [float(it["temp_c"]) for it in hex_grid_data]
            uhi_model = "esa_worldcover_10m_dem" if has_dem else "esa_worldcover_10m"
            uhi_source = WORLDCOVER_SOURCE_TAG
        else:
            from climate_engine.api.physics.uhi_field import _idw_interpolate_elevation

            cos_lat_fb = max(0.15, math.cos(math.radians(center_lat)))
            uhi_cells = compute_morphological_uhi_temps(
                active_cells,
                center_lat=center_lat,
                center_lng=center_lng,
                peak_temp_c=city_temp,
                uhi_drop_max_c=uhi_drop_max,
                dem_points=dem_pts if has_dem else None,
            )
            for item in uhi_cells:
                hex_temp_c = float(item["temp_c"])
                hex_temps.append(hex_temp_c)
                norm = float(item["norm"])
                final_risk = min(1.0, max(0.05, base_intensity + (norm - 0.35) * (uhi_core + 0.25)))
                elev_val = (
                    int(round(_idw_interpolate_elevation(float(item["lat"]), float(item["lng"]), dem_pts, cos_lat_fb)))
                    if has_dem
                    else None
                )
                hex_grid_data.append({
                    "position": [float(item["lng"]), float(item["lat"])],
                    "temp_c": hex_temp_c,
                    "risk_weight": round(final_risk, 3),
                    "hex_id": str(item["hex_id"]),
                    "built_pct": None,
                    "tree_pct": None,
                    "veg_pct": None,
                    "bare_pct": None,
                    "water_pct": None,
                    "water_edge": False,
                    "elev_m": elev_val,
                    "lc_source": None,
                })
            uhi_model = "morphological_topographic_dem" if has_dem else "morphological_pca"
            uhi_source = "morphological_dem_fallback"

        # Populate immutable intra-city thermal delta: clamped [0.0, spread]
        if hex_temps:
            min_t = min(hex_temps)
            for it in hex_grid_data:
                it["local_uhi_delta_c"] = round(max(0.0, min(spread, float(it["temp_c"]) - min_t)), 2)

        domain = _compute_color_scale_domain(hex_temps)
        grid_meta = {
            "grid_temp_min": round(min(hex_temps), 2) if hex_temps else None,
            "grid_temp_max": round(max(hex_temps), 2) if hex_temps else None,
            "color_scale_domain": domain,
            "uhi_model": uhi_model,
            "uhi_source": uhi_source,
            "water_masked_cells": water_masked_cells,
            "dem_elevation_used": has_dem,
        }

        logger.info(
            "[hex_grid] Generated %d modelled hexagons for '%s' (coverage=%s, uhi_model=%s, temp=[%.1f, %.1f]°C)",
            len(hex_grid_data),
            city_name,
            hex_coverage.coverage_method,
            grid_meta["uhi_model"],
            grid_meta["grid_temp_min"] or 0.0,
            grid_meta["grid_temp_max"] or 0.0,
        )
        return hex_grid_data, hex_coverage.coverage_method, grid_meta

    except Exception as exc:
        logger.warning("[hex_grid] Failed for '%s': %s", city_name, exc)
        # Final safety fallback around authoritative center if coords are available
        if center_lat_hint is not None and center_lng_hint is not None and (
            abs(center_lat_hint) >= 0.001 or abs(center_lng_hint) >= 0.001
        ):
            try:
                c_cell = h3.latlng_to_cell(center_lat_hint, center_lng_hint, resolution)
                disk = list(h3.grid_disk(c_cell, 3))
                fallback_hexes = []
                hex_temps = []
                for hx in disk:
                    lat, lng = h3.cell_to_latlng(hx)
                    dy = lat - center_lat_hint
                    dx = (lng - center_lng_hint) * math.cos(math.radians(center_lat_hint))
                    dist_km = math.sqrt(dx * dx + dy * dy) * 111.0
                    t_c = round(city_temp - min(3.0, dist_km * 0.18), 2)
                    hex_temps.append(t_c)
                    fallback_hexes.append({
                        "position": [lng, lat],
                        "temp_c": t_c,
                        "risk_weight": round(max(0.1, 0.5 - dist_km * 0.02), 3),
                        "hex_id": hx,
                    })
                return fallback_hexes, "fallback_grid_disk", {
                    "grid_temp_min": round(min(hex_temps), 2),
                    "grid_temp_max": round(max(hex_temps), 2),
                    "color_scale_domain": _compute_color_scale_domain(hex_temps),
                }
            except Exception:
                pass
        return [], "unavailable", {"grid_temp_min": None, "grid_temp_max": None, "color_scale_domain": None}
