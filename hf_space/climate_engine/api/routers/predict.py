"""
climate_engine/api/routers/predict.py — /api/predict endpoint.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx
from fastapi import HTTPException, Request, Response, status
from fastapi.routing import APIRouter

from climate_engine.api.security import get_rate_limit_string, limiter
from climate_engine.api.schemas import PredictionRequest, SimulationResponse
from climate_engine.services.cmip6_service import (
    fetch_historical_baseline_full,
    fetch_cmip6_projection,
    fetch_wetbulb_profile,
    PROJECTION_HORIZON_YEAR,
)
from climate_engine.services.socioeconomic_service import (
    fetch_live_socioeconomics,
    geocode_city,
    GeocodingResult,
)
from climate_engine.services.historical_service import fetch_historical_eras
from climate_engine.services.llm_service import (
    build_analyst_brief_payload,
    generate_strategic_analysis,
)
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.api.physics import (
    ClimateZone,
    ZoneClassification,
    detect_climate_archetype,
    _fetch_era5_humidity_p95,
    _fetch_relative_humidity_live,
    WetBulbResult,
    _stull_wetbulb,
    _fetch_worldbank_death_rate,
    _gasparrini_mortality,
    mortality_confidence_level,
    compute_hybrid_economic_loss,
    describe_economic_scope,
    _build_audit_trail,
    H3CoverageResult,
    get_city_hexagons,
    ISO3_MAP,
    classify_climate_intelligence,
    climate_intelligence_to_dict,
    compute_biome_cooling,
    resolve_peak_heat_season,
)
from climate_engine.api.physics.koppen import classify_koppen_live
from climate_engine.api.physics.accuracy_guard import verify_prediction
from climate_engine.science import compute_healthcare_vuln_mult, get_climate_regime
from climate_engine.api._helpers import (
    _data_unavailable,
    _normalize_ssp,
    _is_high_emission,
    _iso2_to_iso3,
    _generate_hex_grid_data,
    _coords_vault_key,
    _CITY_COORDS,
    compute_urban_uhi_delta,
)

logger = logging.getLogger(__name__)

router = APIRouter()
_rate_limit = get_rate_limit_string()


@router.post("/api/predict", response_model=SimulationResponse, tags=["Simulation"])
@limiter.limit(_rate_limit)
async def predict(request: Request, req: PredictionRequest, response: Response):
    target_year = int(req.year)
    if target_year > PROJECTION_HORIZON_YEAR:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Projection year {target_year} exceeds the validated CMIP6 data horizon "
                f"({PROJECTION_HORIZON_YEAR}). OpenPlanet projections are capped at "
                f"{PROJECTION_HORIZON_YEAR} per strict adherence to available peer-reviewed "
                f"CMIP6 outputs. Request a year <= {PROJECTION_HORIZON_YEAR}."
            ),
        )

    total_cooling = (req.canopy / 100.0 * 1.2) + (req.coolRoof / 100.0 * 0.8)

    ssp_code = _normalize_ssp(req.ssp)
    extreme = _is_high_emission(ssp_code)
    location_hint = req.city.strip()
    logger.info(
        "[predict] city=%r  ssp_raw=%r  ssp_code=%r  extreme=%s  "
        "target_year=%d  cooling=%.3f",
        location_hint,
        req.ssp,
        ssp_code,
        extreme,
        target_year,
        total_cooling,
    )

    # ── Vault-first coordinate resolution ────────────────────────────────────
    _vault_key = _coords_vault_key(location_hint)
    if _vault_key:
        _cv = _CITY_COORDS[_vault_key]
        resolved_lat = req.lat if (abs(req.lat) >= 0.001 or abs(req.lng) >= 0.001) else float(_cv.get("lat", 0.0))
        resolved_lng = req.lng if (abs(req.lat) >= 0.001 or abs(req.lng) >= 0.001) else float(_cv.get("lng", 0.0))
        geo = GeocodingResult(
            city_population=0,
            country_code=_cv["country_code"],
            latitude=resolved_lat,
            longitude=resolved_lng,
            source="city_coords_vault",
        )
        logger.info(
            "[predict] vault hit '%s' (key=%s) country_code=%s",
            location_hint, _vault_key, _cv["country_code"],
        )
    else:
        try:
            async with httpx.AsyncClient(timeout=30.0, trust_env=False) as geo_client:
                geo = await geocode_city(location_hint, geo_client)
        except Exception as exc:
            if abs(req.lat) >= 0.001 or abs(req.lng) >= 0.001:
                geo = GeocodingResult(
                    city_population=0,
                    country_code="UN",
                    latitude=req.lat,
                    longitude=req.lng,
                    source="request_coords",
                )
            else:
                raise HTTPException(
                    status_code=422,
                    detail="Location not found—please select from dropdown.",
                )
        logger.info(
            "[predict] geocoded '%s' -> (%.2f, %.2f) via %s",
            location_hint, round(geo.latitude, 2), round(geo.longitude, 2), geo.source,
        )

    lat = geo.latitude
    lng = geo.longitude

    # Hard Guardrail: Never allow lat = 0, lon = 0 to proceed to CMIP6/ERA5 model
    if abs(lat) < 0.001 and abs(lng) < 0.001:
        raise HTTPException(
            status_code=422,
            detail="Location not found—please select from dropdown.",
        )

    # ── 0b. DEM-reconciled elevation (Copernicus DEM → SRTM30m fallback) ──────
    # Vault coords carry no elevation; geocoded results already DEM-reconciled.
    # Always resolve from the authoritative DEM point so the value is defensible.
    elevation_m = geo.elevation
    elevation_src = geo.elevation_source
    if elevation_src in ("unresolved", "") or elevation_m == 0.0:
        try:
            from climate_engine.services.socioeconomic.geocoding import _fetch_dem_elevation
            async with httpx.AsyncClient(timeout=12.0, trust_env=False) as _elev_client:
                elevation_m, elevation_src = await _fetch_dem_elevation(lat, lng, _elev_client)
        except Exception as exc:
            logger.warning("[predict] DEM elevation unresolved for (%.2f,%.2f): %s", round(lat, 2), round(lng, 2), exc)

    # ── 1 & 2. Historical baseline + Socioeconomics (concurrent) ──────────────
    baseline_res, socio_res = await asyncio.gather(
        fetch_historical_baseline_full(
            lat, lng, target_elevation_m=elevation_m if elevation_src != "unresolved" else None
        ),
        fetch_live_socioeconomics(location_hint, pre_resolved_geo=geo),
        return_exceptions=True,
    )
    if isinstance(baseline_res, Exception):
        raise _data_unavailable(
            f"ERA5 historical baseline unavailable for ({lat:.2f}, {lng:.2f}): {baseline_res}"
        )
    if isinstance(socio_res, Exception):
        raise _data_unavailable(
            f"Socioeconomic data unavailable for city '{location_hint}': {socio_res}"
        )
    baseline = baseline_res
    socio = socio_res

    p95 = baseline["p95_threshold_c"]
    ann_mean = baseline["annual_mean_c"]
    tx5d_baseline = baseline["tx5d_baseline_c"]
    txx_baseline = baseline.get("txx_baseline_c", tx5d_baseline)

    pop = socio["population"]
    gdp = socio["city_gdp_usd"]
    gdp_pc = float(socio.get("gdp_per_capita") or (gdp / max(1.0, pop)))
    iso2 = socio.get("country_code", "UN")
    iso3 = _iso2_to_iso3(iso2)
    vuln = socio.get("vulnerability_multiplier", 1.0)

    # ── 3. External data (parallel, each independently non-fatal) ─────────────
    # Every item here has its own internal fallback (vault death rate, latitude
    # humidity model, optional historical eras). One failing must never 500 the
    # request, so exceptions are caught per-item and replaced with safe defaults.
    elev_arg = elevation_m if elevation_src != "unresolved" else None
    death_rate, rh_live, rh_p95, historical_eras = await asyncio.gather(
        _fetch_worldbank_death_rate(iso3),
        _fetch_relative_humidity_live(lat, lng),
        _fetch_era5_humidity_p95(lat, lng),
        fetch_historical_eras(
            lat,
            lng,
            target_elevation_m=elev_arg,
            ref_tx5d=tx5d_baseline,
            ref_txx=txx_baseline,
        ),
        return_exceptions=True,
    )
    if isinstance(death_rate, Exception):
        logger.warning("[predict] death-rate fetch failed (%s); using global default 8.0", death_rate)
        death_rate = 8.0
    if isinstance(rh_live, Exception) or rh_live is None:
        rh_live = 55.0
    if isinstance(rh_p95, Exception) or rh_p95 is None:
        rh_p95 = 60.0
    if isinstance(historical_eras, Exception):
        logger.warning("[predict] historical eras unavailable (non-fatal): %s", historical_eras)
        historical_eras = None

    # ── 3b. True Köppen-Geiger baseline classification ───────────────────────
    # Computed from ERA5 2011–2020 monthly temperature + precipitation normals
    # via the canonical Peel/Beck algorithm (koppen.py). Falls back to the
    # annual-stat heuristic only if ERA5 monthly normals are unavailable, so the
    # site never crashes on a classification miss.
    koppen = await classify_koppen_live(
        lat, lng,
        ann_mean_c=ann_mean,
        rh_p95=rh_p95,
        p95_temp_c=p95,
    )
    koppen_code = koppen["koppen_code"]
    koppen_source = koppen["source"]
    city_climate_intelligence = koppen["macro"]
    _up_constraints = socio.get("urban_profile") or {}
    effective_koppen_pre = _up_constraints.get("koppen_code") or koppen_code
    biome_cooling = compute_biome_cooling(
        city_climate_intelligence,
        req.canopy,
        req.coolRoof,
        rh_p95=rh_p95,
        max_feasible_canopy_increase_pct=_up_constraints.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=_up_constraints.get("paintable_roof_fraction_cap"),
        water_stress_score=_up_constraints.get("water_stress_score"),
        precise_koppen_code=effective_koppen_pre,
    )
    total_cooling = biome_cooling["dry_cooling_c"]
    logger.info(
        "[predict] Köppen: %s (%s) [%s] warming_factor=%.2f× cooling=%.3f°C",
        koppen_code,
        city_climate_intelligence.koppen_label,
        koppen_source,
        city_climate_intelligence.ipcc_warming_rate_factor,
        total_cooling,
    )

    # ── 4. CMIP6 projections ──────────────────────────────────────────────────
    chart_years = sorted(
        {yr for yr in {2030, 2040, 2050, target_year} if yr <= PROJECTION_HORIZON_YEAR}
    )

    results = await asyncio.gather(
        *[
            fetch_cmip6_projection(
                lat, lng, ssp_code, yr, baseline, total_cooling, country_iso3=iso3,
                warming_factor=city_climate_intelligence.ipcc_warming_rate_factor,
            )
            for yr in chart_years
        ],
        return_exceptions=True,
    )

    projections: dict = {}
    for yr, res in zip(chart_years, results):
        if isinstance(res, Exception):
            logger.warning("[predict] CMIP6 year=%d failed: %s", yr, res)
            continue
        projections[yr] = res

    # Ensure 2050 projection is always present so trend charts never terminate early at 2040
    if 2050 not in projections and (2040 in projections or 2030 in projections):
        ref_yr = 2040 if 2040 in projections else 2030
        ref_proj = projections[ref_yr]
        w_factor = city_climate_intelligence.ipcc_warming_rate_factor
        hw_step = max(3.0, (ref_proj["hw_days"] - baseline["hw_days_baseline"]) * (0.5 if ref_yr == 2040 else 1.0))
        projections[2050] = {
            "tx5d_c": round(ref_proj["tx5d_c"] + 1.2 * w_factor, 2),
            "txx_c": round(ref_proj.get("txx_c", ref_proj["tx5d_c"]) + 1.2 * w_factor, 2),
            "hw_days": round(ref_proj["hw_days"] + hw_step, 1),
            "hw_days_raw": round(ref_proj.get("hw_days_raw", ref_proj["hw_days"]) + hw_step, 1),
            "mean_temp_c": round(ref_proj["mean_temp_c"] + 0.8 * w_factor, 2),
            "source": "extrapolated_ensemble",
        }
        if 2050 not in chart_years:
            chart_years.append(2050)
            chart_years.sort()

    # ── Enforce cross-horizon monotonicity on unmitigated projections ─────────
    # Clamp monotonically on raw CMIP6 outputs, then apply dry-bulb cooling
    # directly to model inputs (TXx, Tx5d, T_mean, HW_days) so mitigation is
    # never silently erased by the unmitigated baseline floor.
    _prev_tx5d_raw = tx5d_baseline
    _prev_txx_raw = txx_baseline
    _prev_hw_raw = baseline["hw_days_baseline"]
    for yr in chart_years:
        if yr not in projections:
            continue
        proj = projections[yr]
        raw_tx5d = proj.get("tx5d_raw_c", proj["tx5d_c"] + total_cooling)
        raw_txx = proj.get("txx_raw_c", proj.get("txx_c", raw_tx5d) + total_cooling)
        raw_hw = proj.get("hw_days_raw", proj["hw_days"] + total_cooling * 3.5)
        raw_mean = proj.get("mean_temp_raw_c", proj["mean_temp_c"] + total_cooling)

        mono_tx5d_raw = max(raw_tx5d, _prev_tx5d_raw)
        mono_txx_raw = max(raw_txx, _prev_txx_raw, mono_tx5d_raw)
        mono_hw_raw = max(raw_hw, _prev_hw_raw)

        proj["tx5d_raw_c"] = round(mono_tx5d_raw, 2)
        proj["txx_raw_c"] = round(mono_txx_raw, 2)
        proj["hw_days_raw"] = round(mono_hw_raw, 1)
        proj["mean_temp_raw_c"] = round(raw_mean, 2)
        proj["tx5d_c"] = round(mono_tx5d_raw - total_cooling, 2)
        proj["txx_c"] = round(mono_txx_raw - total_cooling, 2)
        proj["mean_temp_c"] = round(raw_mean - total_cooling, 2)
        proj["hw_days"] = round(max(0.0, mono_hw_raw - total_cooling * 3.5), 1)
        _prev_tx5d_raw, _prev_txx_raw, _prev_hw_raw = mono_tx5d_raw, mono_txx_raw, mono_hw_raw

    # ── 6. Zone-aware chart series & wet-bulb profiles ────────────────────────
    wb_results = await asyncio.gather(
        *[
            fetch_wetbulb_profile(lat, lng, ssp_code, yr)
            for yr in chart_years
        ],
        return_exceptions=True,
    )
    wb_profiles: dict = {}
    for yr, wb_res in zip(chart_years, wb_results):
        if isinstance(wb_res, Exception):
            logger.warning(
                "[predict] Physical wet-bulb unavailable for year=%d (%s); falling back to legacy estimate.",
                yr,
                wb_res,
            )
            continue
        wb_profiles[yr] = wb_res

    heatwave_chart: list = []
    economic_chart: list = []

    urban_prof = socio.get("urban_profile") or {}
    effective_koppen = urban_prof.get("koppen_code") or koppen_code
    built_up_pct = urban_prof.get("built_pct")
    hospitals_per_100k = urban_prof.get("hospitals_per_100k")
    hdi_val = urban_prof.get("hdi_2020")
    sci_regime = get_climate_regime(effective_koppen)
    hc_vuln_mult = compute_healthcare_vuln_mult(hospitals_per_100k, hdi_val)
    eff_vuln = vuln * sci_regime.mort_acclim_mult * hc_vuln_mult

    for yr in chart_years:
        if yr not in projections:
            continue
        proj = projections[yr]
        hw_days_raw = proj.get("hw_days_raw", proj["hw_days"])
        hw_days_chart = proj["hw_days"]
        mean_temp_raw = proj.get("mean_temp_raw_c", proj["mean_temp_c"])
        mean_temp_mit = proj["mean_temp_c"]
        tx5d_raw = proj.get("tx5d_raw_c", proj["tx5d_c"])
        tx5d_mit = proj["tx5d_c"]
        wb_yr = wb_profiles.get(yr)
        wbt_raw_yr = wb_yr["projected_wb_c"] if wb_yr else None
        wbt_mit_yr = (
            max(0.0, wbt_raw_yr - biome_cooling["wbt_cooling_c"])
            if wbt_raw_yr is not None
            else None
        )

        # Re-run Burke/WBGT economics on unmitigated AND cooled physics inputs
        loss = compute_hybrid_economic_loss(
            city_gdp=gdp,
            t_mean=mean_temp_raw,
            tx5d=tx5d_raw,
            hw_days=hw_days_raw,
            gdp_per_capita=gdp_pc,
            wbt_max_c=wbt_raw_yr,
            koppen_code=effective_koppen,
            built_up_pct=built_up_pct,
        )
        loss_mit = (
            compute_hybrid_economic_loss(
                city_gdp=gdp,
                t_mean=mean_temp_mit,
                tx5d=tx5d_mit,
                hw_days=hw_days_chart,
                gdp_per_capita=gdp_pc,
                wbt_max_c=wbt_mit_yr,
                koppen_code=effective_koppen,
                built_up_pct=built_up_pct,
            )
            if total_cooling > 0
            else loss
        )

        heatwave_chart.append({"year": str(yr), "val": int(hw_days_raw)})
        economic_chart.append({
            "year": str(yr),
            "noAction": round(loss / 1_000_000, 1),
            "adapt": round(loss_mit / 1_000_000, 1),
        })

    # ── 7. Target-year outputs (zone-aware, physics-input mitigation) ─────────
    if target_year not in projections:
        raise _data_unavailable(
            f"CMIP6 projection for target year {target_year} is unavailable."
        )

    tgt = projections[target_year]
    tx5d = tgt["tx5d_c"]
    txx = tgt.get("txx_c", tx5d)
    hw_days_tgt = tgt["hw_days"]
    mean_temp_tgt = tgt["mean_temp_c"]
    temp_excess = max(0.0, tx5d - p95)

    wb_profile: Optional[dict] = wb_profiles.get(target_year)

    # Apply biome-aware wet-bulb attenuation BEFORE zone detection and WBGT economics
    wbt_eff_input: Optional[float] = None
    if wb_profile:
        raw_wbt_tgt = wb_profile["projected_wb_c"]
        if total_cooling > 0:
            wbt_eff_input = round(max(0.0, min(raw_wbt_tgt - biome_cooling["wbt_cooling_c"], txx)), 2)
        else:
            wbt_eff_input = min(raw_wbt_tgt, txx)

    zone_obj_target: ZoneClassification = detect_climate_archetype(
        mean_temp=mean_temp_tgt,
        p95_rh=rh_p95,
        tx5d=tx5d,
        true_wbt=wbt_eff_input,
    )

    logger.info(
        "[predict] Zone detected: %s (confidence=%.2f) for year=%d",
        zone_obj_target.zone.value,
        zone_obj_target.confidence,
        target_year,
    )

    deaths = _gasparrini_mortality(
        pop=pop,
        baseline_death_rate_per1000=death_rate,
        temp_excess_c=temp_excess,
        hw_days=hw_days_tgt,
        vulnerability_multiplier=eff_vuln,
    )

    final_loss = compute_hybrid_economic_loss(
        city_gdp=gdp,
        t_mean=mean_temp_tgt,
        tx5d=tx5d,
        hw_days=hw_days_tgt,
        gdp_per_capita=gdp_pc,
        wbt_max_c=wbt_eff_input,
        koppen_code=effective_koppen,
        built_up_pct=built_up_pct,
    )
    econ_scope = describe_economic_scope(
        t_mean=mean_temp_tgt,
        tx5d=tx5d,
        gdp_per_capita=gdp_pc,
    )

    wbt_result_proj: WetBulbResult = _stull_wetbulb(
        temp_c=tx5d,
        rh_pct=rh_p95,
        zone=zone_obj_target.zone,
    )

    if wb_profile and wbt_eff_input is not None:
        # Physical constraint: wet-bulb can never exceed dry-bulb (Twb ≤ Tdry).
        wbt_proj = wbt_eff_input
        wbt_live = min(wb_profile["baseline_wb_c"], txx_baseline)
        wbt_capped = wb_profile["capped"]
    else:
        wbt_proj = wbt_result_proj.wbt_celsius
        if total_cooling > 0:
            wbt_proj = round(max(0.0, wbt_proj - biome_cooling["wbt_cooling_c"]), 2)
        wbt_result_live: WetBulbResult = _stull_wetbulb(
            temp_c=tx5d_baseline,
            rh_pct=rh_live,
            zone=zone_obj_target.zone,
        )
        wbt_live = wbt_result_live.wbt_celsius
        wbt_capped = wbt_result_proj.capped_at_survivability_limit

    guard_metrics = {
        "lat": lat, "lng": lng, "elevation_m": elevation_m,
        "koppen_main": koppen_code[0] if koppen_code else None,
        "baseline_annual_mean_c": ann_mean,
        "baseline_tx5d_c": tx5d_baseline,
        "baseline_txx_c": txx_baseline,
        "baseline_hw_days": baseline["hw_days_baseline"],
        "tx5d_2030_c": projections.get(2030, {}).get("tx5d_c"),
        "tx5d_2050_c": projections.get(2050, {}).get("tx5d_c"),
        "txx_2030_c": projections.get(2030, {}).get("txx_c"),
        "txx_2050_c": projections.get(2050, {}).get("txx_c"),
        "hw_2030": projections.get(2030, {}).get("hw_days"),
        "hw_2050": projections.get(2050, {}).get("hw_days"),
        "wbt_proj_c": wbt_proj,
        "dry_bulb_2050_c": projections.get(2050, {}).get("txx_c", projections.get(2050, {}).get("tx5d_c")),
        "population": pop,
        "metro_gdp_usd": gdp,
        "national_gdp_usd": socio.get("national_gdp_usd"),
    }
    _gm, guard_report = verify_prediction(guard_metrics)
    verification = guard_report.to_dict()
    if _gm.get("wbt_proj_c") is None:
        wbt_proj = None
    if _gm.get("elevation_m") is None:
        elevation_m = None
    if verification["status"] != "verified":
        logger.warning(
            "[predict] accuracy guard: status=%s corrections=%s withheld=%s",
            verification["status"], verification["corrections"], verification["withheld"],
        )

    if final_loss >= 1e9:
        loss_str = f"${final_loss / 1e9:.2f}B"
    elif final_loss >= 1e6:
        loss_str = f"${final_loss / 1e6:.1f}M"
    elif final_loss > 0:
        loss_str = f"${final_loss / 1e3:.0f}K"
    else:
        loss_str = "$0"

    any_fallback = (
        baseline.get("_lineage") == "statistical_fallback"
        or any("fallback" in str(projections.get(yr, {}).get("source", "")) for yr in projections)
    )
    historical_data_available = bool(
        isinstance(historical_eras, dict)
        and isinstance(historical_eras.get("era1"), dict)
        and isinstance(historical_eras.get("era3"), dict)
        and historical_eras["era1"].get("peak_temp") is not None
        and historical_eras["era3"].get("peak_temp") is not None
    )

    pop_source = socio.get("_geocoder_source", "geocoder")
    mort_conf = mortality_confidence_level(hw_days_tgt, pop_source)
    n_models = int(tgt.get("n_models", 1) or 1)
    has_urban_profile = socio.get("urban_profile") is not None
    gdp_is_proxy = bool(socio.get("_gdp_is_proxy", False))

    if (
        any_fallback
        or not historical_data_available
        or not has_urban_profile
        or gdp_is_proxy
        or pop_source not in (
            "ghs_ucdb_r2024a",
            "verified_city_vault",
            "verified_city_vault_proximity",
            "natural_earth_metro",
            "geonames_open_meteo",
        )
    ):
        conf_tier = "LOW_PROXY"
        conf_label = "Low Confidence · Proxy Baseline"
        conf_note = (
            "Coordinate is outside curated GHS-UCDB urban centres, lacks reported nominal GDP, "
            "or relied on statistical/proxy climate fallbacks."
        )
    elif pop_source in ("ghs_ucdb_r2024a", "verified_city_vault", "verified_city_vault_proximity") and verification.get("status") == "verified":
        conf_tier = "HIGH"
        conf_label = "Model Ensemble Spread"
        conf_note = (
            f"GHS-UCDB R2024A + World Bank nominal GDP + observed ERA5 baseline + CMIP6 ensemble spread "
            f"({n_models} models); accuracy guard status={verification.get('status')}."
        )
    else:
        conf_tier = "MODERATE"
        conf_label = "Regional Proxy Estimate"
        conf_note = (
            f"Observed ERA5 baseline + CMIP6 ensemble ({n_models} models) paired with "
            f"regional socioeconomic baseline ({pop_source})."
        )

    confidence_obj = {
        "tier": conf_tier,
        "label": conf_label,
        "uncertainty_note": conf_note,
        "historical_data_available": historical_data_available,
    }

    audit = _build_audit_trail(
        pop=pop,
        death_rate=death_rate,
        hw_days=hw_days_tgt,
        temp_excess=temp_excess,
        vuln=eff_vuln,
        gdp=gdp,
        mean_temp=mean_temp_tgt,
        tx5d=tx5d,
        rh=rh_p95,
        zone=zone_obj_target,
        true_wbt=wbt_proj if wb_profile else None,
        txx=txx,
        deaths=deaths,
        econ_loss=final_loss,
        wbt_baseline_p95_c=wb_profile["baseline_wb_c"] if wb_profile else None,
        wbt_warming_delta_c=(
            (wbt_proj - wb_profile["baseline_wb_c"])
            if (wb_profile and wbt_proj is not None)
            else None
        ),
        vuln_components=socio.get("vulnerability_components"),
        confidence_obj=confidence_obj,
        koppen_code=effective_koppen,
        built_up_pct=built_up_pct,
    )

    logger.info(
        "[predict] Processed city=%r  year=%d  txx=%.1f°C  tx5d=%.1f°C  "
        "hw=%d  deaths=%.0f  loss=%s  zone=%s",
        location_hint,
        target_year,
        txx,
        tx5d,
        int(hw_days_tgt),
        deaths,
        loss_str,
        zone_obj_target.zone.value,
    )

    # ── 8. H3 hex grid ────────────────────────────────────────────────────────
    hex_grid_data, hex_coverage_method, hex_grid_meta = await _generate_hex_grid_data(
        city_name=location_hint,
        city_wbt=wbt_proj,
        city_temp=txx,
        p95_rh=rh_p95,
        ann_mean=ann_mean,
        resolution=9,
        center_lat_hint=lat,
        center_lng_hint=lng,
    )

    # ── 9. Optional AI narrative ───────────────────────────────────────────────
    ai: Optional[dict] = None
    try:
        _econ_breakdown = compute_hybrid_economic_breakdown(
            city_gdp=gdp,
            t_mean=mean_temp_tgt,
            tx5d=tx5d,
            hw_days=hw_days_tgt,
            gdp_per_capita=gdp_pc,
            wbt_max_c=wbt_eff_input,
            koppen_code=effective_koppen,
            built_up_pct=built_up_pct,
        )
        _brief_payload = build_analyst_brief_payload(
            ucdb_id=urban_prof.get("ucdb_id"),
            city_name=urban_prof.get("city_name") or location_hint,
            country_name=urban_prof.get("country_name") or (geo.country_code or ""),
            lat=lat,
            lon=lng,
            country_code=geo.country_code or iso2,
            pop_2025=urban_prof.get("pop_2025") or pop,
            pop_density_per_km2=urban_prof.get("pop_density_per_km2"),
            koppen_code=effective_koppen,
            koppen_label=urban_prof.get("koppen_label") or city_climate_intelligence.koppen_label,
            lcz_label=urban_prof.get("lcz_label"),
            built_pct=urban_prof.get("built_pct"),
            building_height_avg_m=urban_prof.get("building_height_avg_m"),
            current_tree_canopy_pct=urban_prof.get("current_tree_canopy_pct"),
            current_surface_albedo=urban_prof.get("current_surface_albedo"),
            water_stress_score=urban_prof.get("water_stress_score"),
            water_stress_label=urban_prof.get("water_stress_label"),
            drought_risk_score=urban_prof.get("drought_risk_score"),
            dominant_flood_type=urban_prof.get("dominant_flood_type"),
            rx1day_mm=urban_prof.get("rx1day_mm"),
            ssp=req.ssp,
            year=req.year,
            peak_txx_c=round(txx, 1),
            heatwave_days=int(round(hw_days_tgt)),
            attributable_deaths=deaths,
            total_loss_usd=final_loss,
            total_pct_gdp=float(_econ_breakdown.get("total_pct_gdp", 0.0)),
            economic_branch=str(_econ_breakdown.get("branch", "science_v2_hybrid")),
            mitigation_primary_action=urban_prof.get("mitigation_primary_action"),
            mitigation_secondary_action=urban_prof.get("mitigation_secondary_action"),
            mitigation_reason=urban_prof.get("mitigation_reason"),
            max_feasible_canopy_increase_pct=urban_prof.get("max_feasible_canopy_increase_pct"),
            paintable_roof_fraction_cap=urban_prof.get("paintable_roof_fraction_cap"),
            canopy_water_warning=bool(biome_cooling.get("canopy_water_warning")),
            canopy_max_c=biome_cooling.get("canopy_max_c"),
            albedo_max_c=biome_cooling.get("albedo_max_c"),
            canopy_offset=req.canopy,
            albedo_offset=req.coolRoof,
            cooling_c=float(biome_cooling.get("dry_cooling_c", 0.0)),
        )
        ai = await generate_strategic_analysis(
            location_hint,
            req.ssp,
            req.year,
            req.canopy,
            req.coolRoof,
            round(txx, 1),
            int(hw_days_tgt),
            deaths,
            final_loss,
            brief_payload=_brief_payload,
        )
    except Exception as exc:
        logger.warning("[predict] AI narrative failed (non-fatal): %s", exc)

    # None-safe rendering for any field the guard withheld (never show a guess).
    wbt_str = f"{wbt_proj:.1f}" if wbt_proj is not None else None
    elevation_out = round(elevation_m, 1) if elevation_m is not None else None
    lethal_flag = bool(
        wbt_capped or (
            wbt_proj is not None
            and zone_obj_target.zone == ClimateZone.LETHAL_HUMID
            and wbt_proj >= 31.0
        )
    )

    uhi_delta = compute_urban_uhi_delta(zone_obj_target.zone, pop)
    peak_season_label = resolve_peak_heat_season(lat)

    return {
        "resolvedLocation": {
            "city": location_hint,
            "lat": lat,
            "lng": lng,
            "elevation": elevation_out,
            "elevation_source": elevation_src if elevation_out is not None else "withheld",
            "country_code": geo.country_code,
            "geocoder_source": geo.source,
        },
        "verification": verification,
        "confidence": confidence_obj,
        "metrics": {
            "baseTemp": str(txx_baseline),
            "temp": f"{txx:.1f}",
            "peak_txx": round(txx, 1),
            "tx5d": f"{tx5d:.1f}",
            "tx5d_baseline": str(tx5d_baseline),
            "deaths": f"{deaths:,}",
            "ci": f"{int(deaths * 0.85):,} – {int(deaths * 1.18):,}",
            "loss": loss_str,
            "loss_label": econ_scope["label"],
            "loss_scope": econ_scope["scope"],
            "heatwave": str(round(hw_days_tgt)),
            "wbt": wbt_str,
            "wbt_live": f"{wbt_live:.1f}",
            "wbt_capped": wbt_capped,
            "heatwave_definition": (
                "Days/year exceeding the 2011–2020 local 95th-percentile daily-max "
                "temperature (extreme-heat days relative to the city's own historical "
                "baseline), not fixed-threshold heatwaves."
            ),
            "rh_p95": rh_p95,
            "rh_live": rh_live,
            "climate_zone": zone_obj_target.zone.value,
            "zone_confidence": zone_obj_target.confidence,
            "lethal_risk_flag": lethal_flag,
            "uhi": round(uhi_delta, 2),
            "surface_uhi": round(uhi_delta, 2),
            "peak_heat_season": peak_season_label,
        },
        "_data_confidence": {
            "peak_tx5d":     {"level": "high",   "source": "CMIP6 ensemble + ERA5 P95"},
            "peak_txx":      {"level": "high",   "source": "CMIP6 ensemble + ERA5 annual max daily Tmax (ETCCDI TXx)"},
            "wet_bulb":      {"level": "high",   "source": "Stull 2011 + ERA5 humidity"},
            "heatwave_days": {"level": "high",   "source": "CMIP6 ensemble + ERA5 P95",
                              "definition": "Days/year exceeding the 2011-2020 local 95th-percentile daily max temperature (extreme-heat days vs the city's own historical baseline), not absolute-threshold heatwaves."},
            "deaths":        mort_conf,
            "economic_loss": {"level": "medium", "source": "Burke 2018 + ILO bipartite model",
                              "label": econ_scope["label"],
                              "note": econ_scope["scope"]},
            "population":    {"level": "high" if "verified_city_vault" in pop_source else "medium",
                              "source": pop_source},
            "death_rate":    {"level": "high",   "source": "vault/UN Population Division"},
        },
        "climateIntelligence": climate_intelligence_to_dict(
            city_climate_intelligence,
            precise_code=koppen_code,
            classification_source=koppen_source,
            rh_p95=rh_p95,
            lat=lat,
            lng=lng,
            country_code=geo.country_code,
        ),
        "historicalEras": historical_eras,
        "urban_profile": socio.get("urban_profile"),
        "hexGrid": hex_grid_data,
        "aiAnalysis": ai,
        "auditTrail": audit,
        "charts": {
            "heatwave": heatwave_chart,
            "economic": economic_chart,
        },
        "metadata": {
            "data_lineage": "statistical_fallback" if any_fallback else "empirical_api",
            "historical_data_available": historical_data_available,
            "data_quality_tier": conf_tier,
            "coverage_method": hex_coverage_method,
            "grid_temp_min": hex_grid_meta.get("grid_temp_min"),
            "grid_temp_max": hex_grid_meta.get("grid_temp_max"),
            "color_scale_domain": hex_grid_meta.get("color_scale_domain"),
        },
    }
