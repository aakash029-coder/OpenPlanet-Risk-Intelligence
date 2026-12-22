"""
climate_engine/api/routers/climate.py — /api/climate-risk endpoint.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import HTTPException, Request, Response, status
from fastapi.routing import APIRouter

from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.schemas import ClimateRiskRequest
from climate_engine.services.cmip6_service import (
    fetch_historical_baseline_full,
    fetch_cmip6_projection,
    fetch_wetbulb_profile,
)
from climate_engine.services.socioeconomic_service import fetch_live_socioeconomics
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store
from climate_engine.api.physics import (
    ZoneClassification,
    detect_climate_archetype,
    _fetch_era5_humidity_p95,
    WetBulbResult,
    _stull_wetbulb,
    _fetch_worldbank_death_rate,
    _gasparrini_mortality,
    mortality_confidence_level,
    describe_economic_scope,
    _build_audit_trail,
    climate_intelligence_to_dict,
    compute_biome_cooling,
)
from climate_engine.api.physics.koppen import classify_koppen_live
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.science import compute_healthcare_vuln_mult, get_climate_regime
from climate_engine.api._helpers import (
    _data_unavailable,
    _normalize_ssp,
    _is_high_emission,
    _iso2_to_iso3,
    _generate_hex_grid_data,
    compute_urban_uhi_delta,
)

logger = logging.getLogger(__name__)

router = APIRouter()
_rate_limit = get_rate_limit_string()


@router.post("/api/climate-risk", tags=["Simulation"])
@limiter.limit(_rate_limit)
async def climate_risk(request: Request, req: ClimateRiskRequest, response: Response):
    total_cooling = (
        (req.canopy_offset_pct / 100.0 * 1.2)
        + (req.albedo_offset_pct / 100.0 * 0.8)
    )

    ssp_code = _normalize_ssp(req.ssp)
    extreme = _is_high_emission(ssp_code)
    logger.info(
        "[climate-risk] lat=%.2f  lng=%.2f  ssp_code=%r  "
        "extreme=%s  canopy=%d%%  albedo=%d%%",
        round(req.lat, 2),
        round(req.lng, 2),
        ssp_code,
        extreme,
        req.canopy_offset_pct,
        req.albedo_offset_pct,
    )

    # ── Baseline ──────────────────────────────────────────────────────────────
    if abs(req.lat) < 0.001 and abs(req.lng) < 0.001:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Location not found—please select from dropdown.",
        )

    try:
        baseline = await fetch_historical_baseline_full(
            req.lat, req.lng, target_elevation_m=req.elevation if req.elevation != 0.0 else None
        )
    except Exception as exc:
        raise _data_unavailable(
            f"ERA5 historical baseline unavailable for "
            f"({req.lat:.2f}, {req.lng:.2f}): {exc}"
        )

    p95 = baseline["p95_threshold_c"]
    ann_mean = baseline["annual_mean_c"]
    tx5d_baseline = baseline["tx5d_baseline_c"]
    txx_baseline = baseline.get("txx_baseline_c", tx5d_baseline)

    # ── Socioeconomics ────────────────────────────────────────────────────────
    location_query = req.location_hint.strip()
    if not location_query.split(",")[0].strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="location_hint must contain at least a city name.",
        )

    try:
        socio = await fetch_live_socioeconomics(location_query)
    except Exception as exc:
        raise _data_unavailable(
            f"Socioeconomic data unavailable for '{location_query}': {exc}"
        )

    pop = socio["population"]
    gdp = socio["city_gdp_usd"]
    gdp_pc = float(socio.get("gdp_per_capita") or (gdp / max(1.0, pop)))
    iso2 = socio.get("country_code", "UN")
    iso3 = _iso2_to_iso3(iso2)
    vuln = socio.get("vulnerability_multiplier", 1.0)

    # ── External data (parallel) ──────────────────────────────────────────────
    try:
        death_rate, rh_p95 = await asyncio.gather(
            _fetch_worldbank_death_rate(iso3),
            _fetch_era5_humidity_p95(req.lat, req.lng),
        )
    except Exception as exc:
        raise _data_unavailable(
            f"World Bank death rate / ERA5 humidity fetch failed: {exc}"
        )

    # ── Köppen-Geiger & biome-gated adaptation parameters ───────────────────
    koppen = await classify_koppen_live(
        req.lat, req.lng, ann_mean_c=ann_mean, rh_p95=rh_p95, p95_temp_c=p95
    )
    koppen_code = koppen["koppen_code"]
    koppen_source = koppen["source"]
    city_climate_intelligence = koppen["macro"]
    _up_constraints = socio.get("urban_profile") or {}
    effective_koppen_pre = _up_constraints.get("koppen_code") or koppen_code
    biome_cooling = compute_biome_cooling(
        city_climate_intelligence,
        req.canopy_offset_pct,
        req.albedo_offset_pct,
        rh_p95=rh_p95,
        max_feasible_canopy_increase_pct=_up_constraints.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=_up_constraints.get("paintable_roof_fraction_cap"),
        water_stress_score=_up_constraints.get("water_stress_score"),
        precise_koppen_code=effective_koppen_pre,
    )
    total_cooling = biome_cooling["dry_cooling_c"]

    # ── CMIP6 base projections ────────────────────────────────────────────────
    res_2030, res_2050 = await asyncio.gather(
        fetch_cmip6_projection(
            req.lat, req.lng, ssp_code, 2030, baseline, total_cooling,
            country_iso3=iso3,
            warming_factor=city_climate_intelligence.ipcc_warming_rate_factor,
        ),
        fetch_cmip6_projection(
            req.lat, req.lng, ssp_code, 2050, baseline, total_cooling,
            country_iso3=iso3,
            warming_factor=city_climate_intelligence.ipcc_warming_rate_factor,
        ),
        return_exceptions=True,
    )

    base_projs: dict = {}
    if not isinstance(res_2030, Exception):
        base_projs[2030] = res_2030
    else:
        logger.warning("[climate-risk] CMIP6 2030 failed: %s", res_2030)

    if not isinstance(res_2050, Exception):
        base_projs[2050] = res_2050
    else:
        logger.warning("[climate-risk] CMIP6 2050 failed: %s", res_2050)

    if not base_projs:
        raise _data_unavailable(
            f"CMIP6 projections unavailable for ({req.lat:.2f}, {req.lng:.2f}) "
            f"under scenario {req.ssp} (normalised: {ssp_code})."
        )

    # ── Per-decade projections (zone-aware) ───────────────────────────────────
    projection_records: list = []
    wbt = 20.0
    tx5d = p95

    for year in [2030, 2050]:
        try:
            if year not in base_projs:
                raise ValueError(f"CMIP6 data for {year} unavailable.")
            proj = base_projs[year]

            tx5d = proj["tx5d_c"]
            txx = proj.get("txx_c", tx5d)
            hw_days = proj["hw_days"]
            mean_temp = proj["mean_temp_c"]
            temp_excess = max(0.0, tx5d - p95)

            wb_profile_yr: Optional[dict] = None
            try:
                wb_profile_yr = await fetch_wetbulb_profile(req.lat, req.lng, ssp_code, year)
            except Exception as exc:
                logger.warning("[climate-risk] Physical wet-bulb unavailable for %d (%s)", year, exc)

            # Apply biome-aware wet-bulb cooling BEFORE zone detection & WBGT economics
            true_wbt_yr: Optional[float] = None
            if wb_profile_yr:
                raw_wbt_yr = wb_profile_yr["projected_wb_c"]
                if total_cooling > 0:
                    true_wbt_yr = round(max(0.0, min(raw_wbt_yr - biome_cooling["wbt_cooling_c"], txx)), 2)
                else:
                    true_wbt_yr = min(raw_wbt_yr, txx)

            zone_obj: ZoneClassification = detect_climate_archetype(
                mean_temp=mean_temp,
                p95_rh=rh_p95,
                tx5d=tx5d,
                true_wbt=true_wbt_yr,
            )

            urban_prof = socio.get("urban_profile") or {}
            effective_koppen = urban_prof.get("koppen_code") or koppen_code
            built_up_pct = urban_prof.get("built_pct")
            sci_regime = get_climate_regime(effective_koppen)
            hc_vuln_mult = compute_healthcare_vuln_mult(
                urban_prof.get("hospitals_per_100k"),
                urban_prof.get("hdi_2020"),
            )
            eff_vuln = vuln * sci_regime.mort_acclim_mult * hc_vuln_mult

            deaths = _gasparrini_mortality(
                pop=pop,
                baseline_death_rate_per1000=death_rate,
                temp_excess_c=temp_excess,
                hw_days=hw_days,
                vulnerability_multiplier=eff_vuln,
            )

            econ_breakdown = compute_hybrid_economic_breakdown(
                city_gdp=gdp,
                t_mean=mean_temp,
                tx5d=tx5d,
                hw_days=hw_days,
                gdp_per_capita=gdp_pc,
                wbt_max_c=true_wbt_yr,
                koppen_code=effective_koppen,
                built_up_pct=built_up_pct,
            )
            econ_loss = float(econ_breakdown["total_loss_usd"])
            econ_scope = describe_economic_scope(
                t_mean=mean_temp,
                tx5d=tx5d,
                gdp_per_capita=gdp_pc,
            )

            cdd = round(max(0.0, mean_temp - 18.0) * hw_days, 1)

            wbt_result: WetBulbResult = _stull_wetbulb(
                temp_c=tx5d,
                rh_pct=rh_p95,
                zone=zone_obj.zone,
            )
            if true_wbt_yr is not None:
                wbt = true_wbt_yr
            else:
                wbt = wbt_result.wbt_celsius
                if total_cooling > 0:
                    wbt = round(max(0.0, wbt - biome_cooling["wbt_cooling_c"]), 2)

            audit = _build_audit_trail(
                pop=pop,
                death_rate=death_rate,
                hw_days=hw_days,
                temp_excess=temp_excess,
                vuln=eff_vuln,
                gdp=gdp,
                mean_temp=mean_temp,
                tx5d=tx5d,
                rh=rh_p95,
                zone=zone_obj,
                true_wbt=wbt if wb_profile_yr else None,
                txx=txx,
                deaths=deaths,
                econ_loss=econ_loss,
                wbt_baseline_p95_c=wb_profile_yr["baseline_wb_c"] if wb_profile_yr else None,
                wbt_warming_delta_c=(
                    (wbt - wb_profile_yr["baseline_wb_c"])
                    if wb_profile_yr
                    else None
                ),
                vuln_components=socio.get("vulnerability_components"),
                koppen_code=effective_koppen,
                built_up_pct=built_up_pct,
            )

            if wbt >= 31:
                survivability_status = "CRITICAL"
            elif wbt >= 28:
                survivability_status = "DANGER"
            else:
                survivability_status = "STABLE"

            projection_records.append({
                "year": year,
                "source": proj["source"],
                "heatwave_days": round(hw_days),
                "peak_tx5d_c": round(tx5d, 2),
                "peak_txx_c": round(txx, 2),
                "mean_temp_c": round(mean_temp, 2),
                "attributable_deaths": deaths,
                "economic_decay_usd": round(econ_loss, 2),
                "economic_branch": econ_breakdown["branch"],
                "loss_label": econ_scope["label"],
                "loss_scope": econ_scope["scope"],
                "wbt_max_c": wbt,
                "uhi_intensity_c": compute_urban_uhi_delta(zone_obj.zone, pop),
                "grid_stress_factor": cdd,
                "survivability_status": survivability_status,
                "n_models": proj.get("n_models", 1),
                "climate_zone": zone_obj.zone.value,
                "zone_confidence": zone_obj.confidence,
                "zone_diagnostics": list(zone_obj.diagnostic_flags),
                "lethal_risk_flag": wbt_result.lethal_risk_flag,
                "methodology": "Hybrid Bipartite Model (Burke Baseline + ILO Extreme Shocks)",
                "audit_trail": audit,
            })

        except Exception as exc:
            logger.warning("[climate-risk] year=%d failed: %s", year, exc)

    if not projection_records:
        raise _data_unavailable(
            "All projection years failed — no valid CMIP6 data returned. "
            f"Location: ({req.lat:.2f}, {req.lng:.2f})  "
            f"SSP: {req.ssp} (code: {ssp_code})"
        )

    logger.info(
        "[climate-risk] Processed %d projections for city=%r",
        len(projection_records),
        location_query,
    )

    final_txx = projection_records[-1].get("peak_txx_c", tx5d) if projection_records else tx5d
    hex_grid_data, hex_coverage_method, hex_grid_meta = await _generate_hex_grid_data(
        city_name=location_query,
        city_wbt=wbt,
        city_temp=final_txx,
        p95_rh=rh_p95,
        ann_mean=ann_mean,
        resolution=9,
        center_lat_hint=req.lat,
        center_lng_hint=req.lng,
    )

    any_fallback = (
        baseline.get("_lineage") == "statistical_fallback"
        or any("fallback" in str(r.get("source", "")) for r in projection_records)
    )

    cr_pop_source = socio.get("_geocoder_source", "geocoder")
    _avg_hw = (
        sum(r["heatwave_days"] for r in projection_records) / len(projection_records)
        if projection_records else 30.0
    )
    cr_mort_conf = mortality_confidence_level(_avg_hw, cr_pop_source)

    return {
        "threshold_c": p95,
        "tx5d_baseline_c": tx5d_baseline,
        "txx_baseline_c": txx_baseline,
        "cooling_offset_c": round(total_cooling, 2),
        "gdp_usd": gdp,
        "population": pop,
        "projections": projection_records,
        "baseline": {"baseline_mean_c": ann_mean},
        "era5_humidity_p95": rh_p95,
        "climateIntelligence": climate_intelligence_to_dict(
            city_climate_intelligence,
            precise_code=koppen_code,
            classification_source=koppen_source,
            rh_p95=rh_p95,
            lat=req.lat,
            lng=req.lng,
            country_code=iso2,
        ),
        "urban_profile": socio.get("urban_profile"),
        "hexGrid": hex_grid_data,
        "_data_confidence": {
            "peak_tx5d":     {"level": "high",   "source": "CMIP6 ensemble + ERA5 P95"},
            "peak_txx":      {"level": "high",   "source": "CMIP6 ensemble + ERA5 annual max daily Tmax (ETCCDI TXx)"},
            "wet_bulb":      {"level": "high",   "source": "Stull 2011 + ERA5 humidity"},
            "heatwave_days": {"level": "high",   "source": "CMIP6 ensemble + ERA5 P95",
                              "definition": "Days/year exceeding the 2011-2020 local 95th-percentile daily max temperature (extreme-heat days vs the city's own historical baseline), not absolute-threshold heatwaves."},
            "deaths":        cr_mort_conf,
            "economic_loss": {"level": "medium", "source": "Burke 2018 + Dunne/Kjellstrom WBGT",
                              "note": "Reduced-form Burke macro proxy + WBGT labor loss."},
            "population":    {"level": "high" if ("verified_city_vault" in cr_pop_source or cr_pop_source == "ghs_ucdb_r2024a") else "medium",
                              "source": cr_pop_source},
        },
        "metadata": {
            "data_lineage": "statistical_fallback" if any_fallback else "empirical_api",
            "coverage_method": hex_coverage_method,
            "grid_temp_min": hex_grid_meta.get("grid_temp_min"),
            "grid_temp_max": hex_grid_meta.get("grid_temp_max"),
            "color_scale_domain": hex_grid_meta.get("color_scale_domain"),
        },
    }


@router.get("/api/cities/search", tags=["Geocoding"])
async def search_ucdb_cities(q: str = "", limit: int = 10):
    """Strict 11,422-city search over GHS-UCDB R2024A (zero external geocoders)."""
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
