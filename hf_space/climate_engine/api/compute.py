"""
climate_engine/api/compute.py — Single source of truth for city heat-risk projections.

All API consumers (/api/predict, /api/climate-risk, /api/compute) and downstream UI
surfaces (Dashboard, Deep Dive, Compare, Excel export) call compute_city_projection().
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

import httpx

from climate_engine.api._helpers import (
    _CITY_COORDS,
    _coords_vault_key,
    _generate_hex_grid_data,
    _is_high_emission,
    _iso2_to_iso3,
    _normalize_ssp,
    compute_urban_uhi_delta,
)
from climate_engine.api.errors import ScientificDataUnavailableError
from climate_engine.api.physics import (
    WetBulbResult,
    ZoneClassification,
    _build_audit_trail,
    _fetch_era5_humidity_p95,
    _fetch_relative_humidity_live,
    _fetch_worldbank_death_rate,
    _gasparrini_mortality,
    _stull_wetbulb,
    climate_intelligence_to_dict,
    compute_biome_cooling,
    compute_hybrid_economic_loss,
    describe_economic_scope,
    detect_climate_archetype,
    mortality_confidence_level,
    resolve_peak_heat_season,
)
from climate_engine.api.physics.accuracy_guard import verify_prediction
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.api.physics.koppen import classify_koppen_live
from climate_engine.api.physics.wetbulb import WBT_LETHAL_DANGER_THRESHOLD_C
from climate_engine.science import compute_healthcare_vuln_mult, get_climate_regime
from climate_engine.services.cmip6_service import (
    PROJECTION_HORIZON_YEAR,
    fetch_cmip6_projection,
    fetch_historical_baseline_full,
    fetch_wetbulb_profile,
)
from climate_engine.services.country_vault import get_ppp_price_level_ratio
from climate_engine.services.historical_service import fetch_historical_eras
from climate_engine.services.llm_service import (
    build_analyst_brief_payload,
    generate_strategic_analysis,
)
from climate_engine.services.socioeconomic_service import (
    GeocodingResult,
    fetch_live_socioeconomics,
    geocode_city,
)

logger = logging.getLogger(__name__)


async def compute_city_projection(
    *,
    city: str,
    lat: float,
    lng: float,
    ssp: str,
    year: int = 2050,
    canopy: float = 0.0,
    cool_roof: float = 0.0,
    elevation: float = 0.0,
    include_hex: bool = True,
    include_ai: bool = True,
    include_eras: bool = True,
    strict_coords: bool = True,
) -> dict:
    """
    Canonical single-source-of-truth heat-risk computation.

    Always evaluates real 2030, 2040, and 2050 CMIP6 horizons (never interpolating
    2040), applies mitigation directly to model inputs (TXx, Tx5d, T_mean, hw_days,
    and biome-attenuated wet-bulb), and returns a superset payload consumable by
    /api/predict, /api/climate-risk, /api/compute, and the Excel audit workbook.
    """
    target_year = int(year)
    if target_year > PROJECTION_HORIZON_YEAR:
        raise ValueError(
            f"Projection year {target_year} exceeds the validated CMIP6 data horizon "
            f"({PROJECTION_HORIZON_YEAR}). OpenPlanet projections are capped at "
            f"{PROJECTION_HORIZON_YEAR} per strict adherence to available peer-reviewed "
            f"CMIP6 outputs. Request a year <= {PROJECTION_HORIZON_YEAR}."
        )

    ssp_code = _normalize_ssp(ssp)
    extreme = _is_high_emission(ssp_code)
    location_hint = city.strip()

    # ── Vault-first coordinate resolution ────────────────────────────────────
    _vault_key = _coords_vault_key(location_hint)
    if _vault_key:
        _cv = _CITY_COORDS[_vault_key]
        resolved_lat = lat if (abs(lat) >= 0.001 or abs(lng) >= 0.001) else float(_cv.get("lat", 0.0))
        resolved_lng = lng if (abs(lat) >= 0.001 or abs(lng) >= 0.001) else float(_cv.get("lng", 0.0))
        geo = GeocodingResult(
            city_population=0,
            country_code=_cv["country_code"],
            latitude=resolved_lat,
            longitude=resolved_lng,
            elevation=float(elevation or 0.0),
            elevation_source="request" if elevation else "unresolved",
            source="city_coords_vault",
        )
    elif strict_coords and abs(lat) < 0.001 and abs(lng) < 0.001:
        raise ValueError("Location not found—please select from dropdown.")
    elif (abs(lat) >= 0.001 or abs(lng) >= 0.001):
        # Fast path: resolve country/coords locally via GHS-UCDB (zero Nominatim/Open-Meteo call)
        try:
            from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store
            _row = get_ucdb_store().lookup_by_coords(lat, lng)
        except Exception:
            _row = None
        if strict_coords or _row is not None:
            _cc = str((_row or {}).get("iso2") or (_row or {}).get("country_code") or "UN")
            geo = GeocodingResult(
                city_population=int((_row or {}).get("pop_2025") or 0),
                country_code=_cc,
                latitude=lat,
                longitude=lng,
                elevation=float(elevation or 0.0),
                elevation_source="request" if elevation else "unresolved",
                source="ucdb_coords" if _row else "request_coords",
            )
        else:
            try:
                async with httpx.AsyncClient(timeout=30.0, trust_env=False) as geo_client:
                    geo = await geocode_city(location_hint, geo_client)
            except Exception as exc:
                raise ValueError("Location not found—please select from dropdown.") from exc
    else:
        try:
            async with httpx.AsyncClient(timeout=30.0, trust_env=False) as geo_client:
                geo = await geocode_city(location_hint, geo_client)
        except Exception as exc:
            raise ValueError("Location not found—please select from dropdown.") from exc

    res_lat = geo.latitude
    res_lng = geo.longitude

    if abs(res_lat) < 0.001 and abs(res_lng) < 0.001:
        raise ValueError("Location not found—please select from dropdown.")

    # ── DEM-reconciled elevation ─────────────────────────────────────────────
    elevation_m = geo.elevation if geo.elevation else float(elevation or 0.0)
    elevation_src = geo.elevation_source
    if elevation_src in ("unresolved", "") or elevation_m == 0.0:
        try:
            from climate_engine.services.socioeconomic.geocoding import _fetch_dem_elevation
            async with httpx.AsyncClient(timeout=12.0, trust_env=False) as _elev_client:
                elevation_m, elevation_src = await _fetch_dem_elevation(res_lat, res_lng, _elev_client)
        except Exception as exc:
            logger.warning(
                "[compute] DEM elevation unresolved for (%.2f,%.2f): %s",
                round(res_lat, 2), round(res_lng, 2), exc,
            )

    # ── 1 & 2. Historical baseline + Socioeconomics (concurrent) ─────────────
    elev_arg = elevation_m if elevation_src != "unresolved" else None
    baseline_res, socio_res = await asyncio.gather(
        fetch_historical_baseline_full(res_lat, res_lng, target_elevation_m=elev_arg),
        fetch_live_socioeconomics(location_hint, pre_resolved_geo=geo),
        return_exceptions=True,
    )
    if isinstance(baseline_res, Exception):
        raise ScientificDataUnavailableError(
            f"ERA5 historical baseline unavailable for ({res_lat:.2f}, {res_lng:.2f}): {baseline_res}"
        ) from baseline_res
    if isinstance(socio_res, Exception):
        raise ScientificDataUnavailableError(
            f"Socioeconomic data unavailable for city '{location_hint}': {socio_res}"
        ) from socio_res

    baseline = baseline_res
    socio = socio_res
    p95 = baseline["p95_threshold_c"]
    ann_mean = baseline["annual_mean_c"]
    tx5d_baseline = baseline["tx5d_baseline_c"]
    txx_baseline = baseline.get("txx_baseline_c", tx5d_baseline)

    pop = socio["population"]
    gdp = socio["city_gdp_usd"]
    gdp_pc = float(socio.get("gdp_per_capita") or (gdp / max(1.0, pop)))
    urban_prof = socio.get("urban_profile") or {}
    iso2 = socio.get("country_code", "UN")
    _ucdb_iso3 = str(urban_prof.get("iso3") or "").strip().upper()
    iso3 = _ucdb_iso3 if (len(_ucdb_iso3) == 3 and _ucdb_iso3 != "WLD") else _iso2_to_iso3(iso2)
    vuln = socio.get("vulnerability_multiplier", 1.0)

    # ── 3. Fail-fast local crude death rate (no 7.5/8.0 substitutes) ─────────
    try:
        death_rate = await _fetch_worldbank_death_rate(iso3)
    except ScientificDataUnavailableError:
        raise
    except Exception as exc:
        raise ScientificDataUnavailableError(
            f"Crude death rate unavailable for '{location_hint}' ({iso3}): {exc}"
        ) from exc

    # ── 3a. External climate inputs ──────────────────────────────────────────
    from climate_engine.services.climate_cube_store import get_cube_rh_p95
    _cube_has_rh = get_cube_rh_p95(res_lat, res_lng) is not None
    tasks = [
        # Skip live Open-Meteo Forecast RH call for covered cube cities (baseline WBT comes from cube).
        _fetch_relative_humidity_live(res_lat, res_lng) if (include_ai and not _cube_has_rh) else asyncio.sleep(0, result=None),
        _fetch_era5_humidity_p95(res_lat, res_lng),
        (
            fetch_historical_eras(
                res_lat, res_lng,
                target_elevation_m=elev_arg,
                ref_tx5d=tx5d_baseline,
                ref_txx=txx_baseline,
            )
            if include_eras
            else asyncio.sleep(0, result=None)
        ),
    ]
    rh_live, rh_p95, historical_eras = await asyncio.gather(*tasks, return_exceptions=True)

    if isinstance(rh_live, Exception) or rh_live is None:
        rh_live = None
    if isinstance(rh_p95, Exception) or rh_p95 is None:
        raise ScientificDataUnavailableError(
            f"ERA5 P95 relative humidity unavailable for ({res_lat:.2f}, {res_lng:.2f})"
        )
    if isinstance(historical_eras, Exception):
        logger.warning("[compute] historical eras unavailable (non-fatal): %s", historical_eras)
        historical_eras = None

    # ── 3b. Köppen-Geiger & biome-gated adaptation cooling ───────────────────
    # Prefer authoritative GHS-UCDB R2024A / Beck et al. code locally (0 extra API calls)
    # so a secondary monthly-normals timeout/429 never fails a verified city with 503.
    _ucdb_koppen = str(urban_prof.get("koppen_code") or "").strip()
    koppen = await classify_koppen_live(
        res_lat, res_lng,
        ann_mean_c=ann_mean,
        rh_p95=rh_p95,
        p95_temp_c=p95,
        fallback_koppen_code=_ucdb_koppen or None,
        prefer_fallback=bool(_ucdb_koppen),
    )
    koppen_code = koppen["koppen_code"]
    koppen_source = koppen["source"]
    city_climate_intelligence = koppen["macro"]
    effective_koppen = _ucdb_koppen or koppen_code

    biome_cooling = compute_biome_cooling(
        city_climate_intelligence,
        canopy,
        cool_roof,
        rh_p95=rh_p95,
        max_feasible_canopy_increase_pct=urban_prof.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=urban_prof.get("paintable_roof_fraction_cap"),
        water_stress_score=urban_prof.get("water_stress_score"),
        precise_koppen_code=effective_koppen,
        lat=res_lat,
    )
    total_cooling = biome_cooling["dry_cooling_c"]

    logger.info(
        "[compute] city=%r ssp=%r year=%d extreme=%s koppen=%s cooling=%.3f°C wbt_cool=%.3f°C",
        location_hint, ssp_code, target_year, extreme, effective_koppen,
        total_cooling, biome_cooling["wbt_cooling_c"],
    )

    # ── 4. Real CMIP6 projections for 2030, 2040, and 2050 ───────────────────
    chart_years = sorted(
        {yr for yr in {2030, 2040, 2050, target_year} if yr <= PROJECTION_HORIZON_YEAR}
    )
    results = await asyncio.gather(
        *[
            fetch_cmip6_projection(
                res_lat, res_lng, ssp_code, yr, baseline, total_cooling,
                country_iso3=iso3,
                warming_factor=city_climate_intelligence.ipcc_warming_rate_factor,
            )
            for yr in chart_years
        ],
        return_exceptions=True,
    )
    projections: dict[int, dict] = {}
    for yr, res in zip(chart_years, results):
        if isinstance(res, Exception):
            logger.warning("[compute] CMIP6 year=%d failed: %s", yr, res)
            continue
        projections[yr] = res

    if not projections or len(projections) < len(chart_years):
        missing_yrs = [yr for yr in chart_years if yr not in projections]
        raise ScientificDataUnavailableError(
            f"CMIP6 projections unavailable for ({res_lat:.2f}, {res_lng:.2f}) under "
            f"{ssp} ({ssp_code}); missing year(s): {missing_yrs}."
        )

    # Clamp monotonically across years for live fallback HighResMIP runs only;
    # native offline cube projections preserve unskewed ensemble medians so
    # API, UI, Tables 3–4, Figure 3, and .provenance-box share one source of truth.
    _prev_tx5d_raw = tx5d_baseline
    _prev_txx_raw = txx_baseline
    _prev_hw_raw = baseline["hw_days_baseline"]
    _prev_mean_raw = ann_mean
    for yr in chart_years:
        if yr not in projections:
            continue
        proj = projections[yr]
        is_cube_yr = str(proj.get("source", "")).startswith("openplanet_cube_")
        raw_tx5d = proj.get("tx5d_raw_c", proj["tx5d_c"] + total_cooling)
        raw_txx = proj.get("txx_raw_c", proj.get("txx_c", raw_tx5d) + total_cooling)
        raw_hw = proj.get("hw_days_raw", proj["hw_days"] + total_cooling * 3.5)
        raw_mean = proj.get("mean_temp_raw_c", proj["mean_temp_c"] + total_cooling)

        if is_cube_yr:
            mono_tx5d_raw = raw_tx5d
            mono_txx_raw = max(raw_txx, mono_tx5d_raw)
            mono_hw_raw = raw_hw
            mono_mean_raw = raw_mean
        else:
            mono_tx5d_raw = max(raw_tx5d, _prev_tx5d_raw)
            mono_txx_raw = max(raw_txx, _prev_txx_raw, mono_tx5d_raw)
            mono_hw_raw = max(raw_hw, _prev_hw_raw)
            mono_mean_raw = max(raw_mean, _prev_mean_raw)

        _td = 4 if is_cube_yr else 2
        proj["tx5d_raw_c"] = round(mono_tx5d_raw, _td)
        proj["txx_raw_c"] = round(mono_txx_raw, _td)
        proj["hw_days_raw"] = round(mono_hw_raw, 1)
        proj["mean_temp_raw_c"] = round(mono_mean_raw, _td)
        proj["tx5d_c"] = round(mono_tx5d_raw - total_cooling, _td)
        proj["txx_c"] = round(mono_txx_raw - total_cooling, _td)
        proj["mean_temp_c"] = round(mono_mean_raw - total_cooling, _td)
        proj["hw_days"] = round(max(0.0, mono_hw_raw - total_cooling * 3.5), 1)
        if not is_cube_yr:
            _prev_tx5d_raw = mono_tx5d_raw
            _prev_txx_raw = mono_txx_raw
            _prev_hw_raw = mono_hw_raw
            _prev_mean_raw = mono_mean_raw

    # ── 5. Wet-bulb profiles & per-year canonical projection records ─────────
    wb_results = await asyncio.gather(
        *[fetch_wetbulb_profile(res_lat, res_lng, ssp_code, yr) for yr in chart_years],
        return_exceptions=True,
    )
    wb_profiles: dict[int, dict] = {}
    _prev_wbt_raw: Optional[float] = None
    for yr, wb_res in zip(chart_years, wb_results):
        if isinstance(wb_res, Exception):
            logger.warning("[compute] Physical wet-bulb unavailable for year=%d (%s)", yr, wb_res)
            continue
        wb_copy = dict(wb_res)
        raw_wb_val = float(wb_copy["projected_wb_c"])
        wb_is_cube = str(wb_copy.get("source", "")).startswith("openplanet_cube_")
        if not wb_is_cube and _prev_wbt_raw is not None:
            raw_wb_val = max(raw_wb_val, _prev_wbt_raw)
        wb_copy["projected_wb_c"] = round(raw_wb_val, 2)
        if not wb_is_cube:
            _prev_wbt_raw = wb_copy["projected_wb_c"]
        wb_profiles[yr] = wb_copy

    built_up_pct = urban_prof.get("built_pct")
    sci_regime = get_climate_regime(effective_koppen)
    ppp_ratio, ppp_year, ppp_source_label, ppp_is_fallback = get_ppp_price_level_ratio(iso3)
    hc_vuln_mult = compute_healthcare_vuln_mult(
        urban_prof.get("hospitals_per_100k"),
        urban_prof.get("hdi_2020"),
    )
    eff_vuln = vuln * sci_regime.mort_acclim_mult * hc_vuln_mult

    heatwave_chart: list[dict] = []
    economic_chart: list[dict] = []
    projection_records: list[dict] = []
    year_state: dict[int, dict] = {}
    _prev_wbt_eff: Optional[float] = None

    for yr in chart_years:
        if yr not in projections:
            continue
        proj = projections[yr]
        tx5d_yr = proj["tx5d_c"]
        txx_yr = proj.get("txx_c", tx5d_yr)
        hw_yr = proj["hw_days"]
        mean_yr = proj["mean_temp_c"]
        hw_raw_yr = proj.get("hw_days_raw", hw_yr)
        mean_raw_yr = proj.get("mean_temp_raw_c", mean_yr)
        tx5d_raw_yr = proj.get("tx5d_raw_c", tx5d_yr)
        temp_excess_yr = max(0.0, tx5d_yr - p95)

        wb_yr = wb_profiles.get(yr)
        wbt_raw_yr = wb_yr["projected_wb_c"] if wb_yr else None
        wbt_eff_yr: Optional[float] = None
        if wbt_raw_yr is not None:
            wbt_eff_yr = (
                round(max(0.0, min(wbt_raw_yr - biome_cooling["wbt_cooling_c"], txx_yr)), 2)
                if total_cooling > 0
                else min(wbt_raw_yr, txx_yr)
            )
            wb_yr_is_cube = str((wb_yr or {}).get("source", "")).startswith("openplanet_cube_")
            if not wb_yr_is_cube and _prev_wbt_eff is not None:
                wbt_eff_yr = max(wbt_eff_yr, _prev_wbt_eff)
            if not wb_yr_is_cube:
                _prev_wbt_eff = round(wbt_eff_yr, 2)

        zone_yr: ZoneClassification = detect_climate_archetype(
            mean_temp=mean_yr,
            p95_rh=rh_p95,
            tx5d=tx5d_yr,
            true_wbt=wbt_eff_yr,
            koppen_code=effective_koppen,
        )
        deaths_yr = _gasparrini_mortality(
            pop=pop,
            baseline_death_rate_per1000=death_rate,
            temp_excess_c=temp_excess_yr,
            hw_days=hw_yr,
            vulnerability_multiplier=eff_vuln,
        )
        econ_bd_yr = compute_hybrid_economic_breakdown(
            city_gdp=gdp,
            t_mean=mean_yr,
            tx5d=tx5d_yr,
            hw_days=hw_yr,
            gdp_per_capita=gdp_pc,
            wbt_max_c=wbt_eff_yr,
            koppen_code=effective_koppen,
            built_up_pct=built_up_pct,
            iso3=iso3,
            utci_hot_days=urban_prof.get("utci_hot_days_2020"),
            baseline_mean_c=ann_mean,
        )
        loss_mit_yr = float(econ_bd_yr["total_loss_usd"])
        loss_unmit_yr = (
            compute_hybrid_economic_loss(
                city_gdp=gdp,
                t_mean=mean_raw_yr,
                tx5d=tx5d_raw_yr,
                hw_days=hw_raw_yr,
                gdp_per_capita=gdp_pc,
                wbt_max_c=wbt_raw_yr,
                koppen_code=effective_koppen,
                built_up_pct=built_up_pct,
                iso3=iso3,
                utci_hot_days=urban_prof.get("utci_hot_days_2020"),
                baseline_mean_c=ann_mean,
            )
            if total_cooling > 0
            else loss_mit_yr
        )
        econ_scope_yr = describe_economic_scope(t_mean=mean_yr, tx5d=tx5d_yr, gdp_per_capita=gdp_pc)
        wbt_result_yr: WetBulbResult = _stull_wetbulb(temp_c=tx5d_yr, rh_pct=rh_p95, zone=zone_yr.zone)
        if wbt_eff_yr is not None:
            wbt_out_yr = wbt_eff_yr
            wbt_capped_yr = bool(wb_yr["capped"])
        else:
            wbt_out_yr = wbt_result_yr.wbt_celsius
            if total_cooling > 0:
                wbt_out_yr = round(max(0.0, wbt_out_yr - biome_cooling["wbt_cooling_c"]), 2)
            wbt_capped_yr = wbt_result_yr.capped_at_survivability_limit

        cdd_yr = round(max(0.0, mean_yr - 18.0) * hw_yr, 1)
        lethal_risk_yr = bool(wbt_out_yr >= WBT_LETHAL_DANGER_THRESHOLD_C)
        theoretical_35c_yr = bool(wbt_capped_yr or wbt_result_yr.capped_at_survivability_limit or wbt_out_yr >= 35.0)
        if lethal_risk_yr:
            survivability_status = "CRITICAL"
        elif wbt_out_yr >= 28:
            # Operational warning tier below the 31.0 °C empirical uncompensable threshold
            # (Vecellio et al. 2022) and 35.0 °C theoretical ceiling (Sherwood & Huber 2010).
            survivability_status = "DANGER"
        else:
            survivability_status = "STABLE"

        audit_yr = _build_audit_trail(
            pop=pop,
            death_rate=death_rate,
            hw_days=hw_yr,
            temp_excess=temp_excess_yr,
            vuln=eff_vuln,
            gdp=gdp,
            mean_temp=mean_yr,
            tx5d=tx5d_yr,
            rh=rh_p95,
            zone=zone_yr,
            true_wbt=wbt_out_yr if wb_yr else None,
            txx=txx_yr,
            deaths=deaths_yr,
            econ_loss=loss_mit_yr,
            wbt_baseline_p95_c=wb_yr["baseline_wb_c"] if wb_yr else None,
            wbt_warming_delta_c=((wbt_out_yr - wb_yr["baseline_wb_c"]) if wb_yr else None),
            vuln_components=socio.get("vulnerability_components"),
            koppen_code=effective_koppen,
            built_up_pct=built_up_pct,
            regime_acclim_mult=sci_regime.mort_acclim_mult,
            hdi_capacity_mult=hc_vuln_mult,
            pct_over65_source=socio.get("pct_over65_source"),
            iso3=iso3,
            ppp_price_level_ratio=ppp_ratio,
            ppp_year=ppp_year,
            ppp_source_label=ppp_source_label,
            wbt_source=(str(wb_yr.get("source")) if wb_yr and wb_yr.get("source") else None),
            utci_hot_days=urban_prof.get("utci_hot_days_2020"),
            baseline_mean_c=ann_mean,
        )

        # ── Real inter-model P10–P90 climate forcing propagated through physics (<2ms) ──
        tx5d_lo_yr = max(0.0, float(proj.get("tx5d_low_c", tx5d_yr)))
        tx5d_hi_yr = max(tx5d_yr, float(proj.get("tx5d_high_c", tx5d_yr)))
        txx_lo_yr = max(0.0, float(proj.get("txx_low_c", txx_yr)))
        txx_hi_yr = max(txx_yr, float(proj.get("txx_high_c", txx_yr)))
        mean_lo_yr = float(proj.get("tmean_low_c", mean_yr))
        mean_hi_yr = max(mean_yr, float(proj.get("tmean_high_c", mean_yr)))
        hw_lo_yr = max(0.0, float(proj.get("hw_days_low", hw_yr)))
        hw_hi_yr = max(hw_yr, float(proj.get("hw_days_high", hw_yr)))
        wbt_cool_c = float(biome_cooling["wbt_cooling_c"]) if total_cooling > 0 else 0.0
        wbt_lo_yr = (
            max(0.0, min(35.0, float(wb_yr.get("wbt_low_c", wbt_raw_yr)) - wbt_cool_c))
            if wb_yr is not None
            else wbt_out_yr
        )
        wbt_hi_yr = (
            max(wbt_out_yr, min(35.0, float(wb_yr.get("wbt_high_c", wbt_raw_yr)) - wbt_cool_c))
            if wb_yr is not None
            else wbt_out_yr
        )

        deaths_lo_yr = min(
            deaths_yr,
            _gasparrini_mortality(pop=pop, baseline_death_rate_per1000=death_rate, temp_excess_c=max(0.0, tx5d_lo_yr - p95), hw_days=hw_lo_yr, vulnerability_multiplier=eff_vuln),
        )
        deaths_hi_yr = max(
            deaths_yr,
            _gasparrini_mortality(pop=pop, baseline_death_rate_per1000=death_rate, temp_excess_c=max(0.0, tx5d_hi_yr - p95), hw_days=hw_hi_yr, vulnerability_multiplier=eff_vuln),
        )
        loss_lo_yr = min(
            loss_mit_yr,
            float(
                compute_hybrid_economic_breakdown(
                    city_gdp=gdp, t_mean=mean_lo_yr, tx5d=tx5d_lo_yr, hw_days=hw_lo_yr,
                    gdp_per_capita=gdp_pc, wbt_max_c=wbt_lo_yr, koppen_code=effective_koppen, built_up_pct=built_up_pct, iso3=iso3,
                    utci_hot_days=urban_prof.get("utci_hot_days_2020"),
                    baseline_mean_c=ann_mean,
                )["total_loss_usd"]
            ),
        )
        loss_hi_yr = max(
            loss_mit_yr,
            float(
                compute_hybrid_economic_breakdown(
                    city_gdp=gdp, t_mean=mean_hi_yr, tx5d=tx5d_hi_yr, hw_days=hw_hi_yr,
                    gdp_per_capita=gdp_pc, wbt_max_c=wbt_hi_yr, koppen_code=effective_koppen, built_up_pct=built_up_pct, iso3=iso3,
                    utci_hot_days=urban_prof.get("utci_hot_days_2020"),
                    baseline_mean_c=ann_mean,
                )["total_loss_usd"]
            ),
        )

        ens_models_yr = list(proj.get("ensemble_models_used") or [])
        ens_size_yr = int(proj.get("ensemble_size") or proj.get("n_models") or 1)
        ens_total_yr = int(proj.get("ensemble_total") or 7)
        _is_cube_rec = str(proj.get("source", "")).startswith("openplanet_cube_")
        spread_method_yr = (
            "nex_gddp_cmip6_v2_intermodel_p10_p90"
            if _is_cube_rec
            else str(proj.get("spread_method") or "cmip6_highresmip_intermodel_p10_p90")
        )

        heatwave_chart.append({"year": str(yr), "val": int(round(hw_raw_yr))})
        economic_chart.append({
            "year": str(yr),
            "noAction": round(loss_unmit_yr / 1_000_000, 4),
            "adapt": round(loss_mit_yr / 1_000_000, 4),
        })
        _rec_td = 4 if str(proj.get("source", "")).startswith("openplanet_cube_") else 2
        projection_records.append({
            "year": yr,
            "source": proj["source"],
            "heatwave_days": round(hw_yr),
            "heatwave_days_exact": round(float(hw_yr), 4),
            "hw_days_low": round(hw_lo_yr, 1),
            "hw_days_median": round(float(hw_yr), 1),
            "hw_days_high": round(hw_hi_yr, 1),
            "peak_tx5d_c": round(tx5d_yr, _rec_td),
            "tx5d_low": round(tx5d_lo_yr, _rec_td),
            "tx5d_high": round(tx5d_hi_yr, _rec_td),
            "peak_txx_c": round(txx_yr, _rec_td),
            "txx_low": round(txx_lo_yr, _rec_td),
            "txx_high": round(txx_hi_yr, _rec_td),
            "mean_temp_c": round(mean_yr, _rec_td),
            "tmean_low": round(mean_lo_yr, _rec_td),
            "tmean_high": round(mean_hi_yr, _rec_td),
            "attributable_deaths": deaths_yr,
            "deaths_low": int(deaths_lo_yr),
            "deaths_median": int(deaths_yr),
            "deaths_high": int(deaths_hi_yr),
            "economic_decay_usd": round(loss_mit_yr, 2),
            "econ_loss_low": round(loss_lo_yr, 2),
            "econ_loss_median": round(loss_mit_yr, 2),
            "econ_loss_high": round(loss_hi_yr, 2),
            "economic_branch": econ_bd_yr["branch"],
            "loss_label": econ_scope_yr["label"],
            "loss_scope": econ_scope_yr["scope"],
            "wbt_max_c": wbt_out_yr,
            "wbt_low": round(wbt_lo_yr, 2),
            "wbt_high": round(wbt_hi_yr, 2),
            "uhi_intensity_c": compute_urban_uhi_delta(zone_yr.zone, pop),
            "grid_stress_factor": cdd_yr,
            "survivability_status": survivability_status,
            "n_models": ens_size_yr,
            "ensemble_models_used": ens_models_yr,
            "ensemble_size": ens_size_yr,
            "ensemble_total": ens_total_yr,
            "spread_method": spread_method_yr,
            "model_deltas": proj.get("model_deltas") or {},
            "uncertainty": {
                "source": (
                    f"openplanet_cube_cmip6_v2_{ens_total_yr}model_spread"
                    if str(proj.get("source", "")).startswith("openplanet_cube_")
                    else "cmip6_highresmip_7model_spread"
                ),
                "spread_method": spread_method_yr,
                "ensemble_size": ens_size_yr,
                "ensemble_total": ens_total_yr,
                "txx_low": round(txx_lo_yr, _rec_td),
                "txx_high": round(txx_hi_yr, _rec_td),
                "tx5d_low": round(tx5d_lo_yr, _rec_td),
                "tx5d_high": round(tx5d_hi_yr, _rec_td),
                "wbt_low": round(wbt_lo_yr, 2),
                "wbt_high": round(wbt_hi_yr, 2),
                "hw_days_low": round(hw_lo_yr, 1),
                "hw_days_high": round(hw_hi_yr, 1),
                "deaths_low": int(deaths_lo_yr),
                "deaths_high": int(deaths_hi_yr),
                "econ_loss_low": round(loss_lo_yr, 2),
                "econ_loss_high": round(loss_hi_yr, 2),
            },
            "climate_zone": zone_yr.zone.value,
            "zone_confidence": zone_yr.confidence,
            "zone_diagnostics": list(zone_yr.diagnostic_flags),
            "lethal_risk_flag": lethal_risk_yr,
            "theoretical_35c_flag": theoretical_35c_yr,
            "methodology": "Hybrid Bipartite Model (Burke Baseline + WBGT Labor Loss)",
            "audit_trail": audit_yr,
        })
        year_state[yr] = {
            "proj": proj,
            "zone": zone_yr,
            "deaths": deaths_yr,
            "loss": loss_mit_yr,
            "econ_bd": econ_bd_yr,
            "econ_scope": econ_scope_yr,
            "wbt": wbt_out_yr,
            "wbt_capped": wbt_capped_yr,
            "wb_profile": wb_yr,
            "audit": audit_yr,
            "tx5d": tx5d_yr,
            "txx": txx_yr,
            "hw_days": hw_yr,
            "mean_temp": mean_yr,
        }

    if target_year not in year_state:
        target_year = max(year_state.keys())
    ts = year_state[target_year]
    tgt = ts["proj"]
    zone_obj_target = ts["zone"]
    deaths = ts["deaths"]
    final_loss = ts["loss"]
    econ_scope = ts["econ_scope"]
    wbt_proj = ts["wbt"]
    wbt_capped = ts["wbt_capped"]
    wb_profile = ts["wb_profile"]
    tx5d = ts["tx5d"]
    txx = ts["txx"]
    hw_days_tgt = ts["hw_days"]
    audit = ts["audit"]

    if wb_profile:
        wbt_live = min(wb_profile["baseline_wb_c"], txx_baseline)
    else:
        rh_for_live = rh_live if rh_live is not None else rh_p95
        wbt_live = _stull_wetbulb(temp_c=tx5d_baseline, rh_pct=rh_for_live, zone=zone_obj_target.zone).wbt_celsius

    # ── 6. Accuracy guard & confidence tier ──────────────────────────────────
    guard_metrics = {
        "lat": res_lat, "lng": res_lng, "elevation_m": elevation_m,
        "koppen_main": effective_koppen[0] if effective_koppen else None,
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
    historical_data_available: Optional[bool] = (
        bool(
            isinstance(historical_eras, dict)
            and isinstance(historical_eras.get("era1"), dict)
            and isinstance(historical_eras.get("era3"), dict)
            and historical_eras["era1"].get("peak_temp") is not None
            and historical_eras["era3"].get("peak_temp") is not None
        )
        if include_eras
        else None
    )

    pop_source = socio.get("_geocoder_source", "geocoder")
    mort_conf = mortality_confidence_level(hw_days_tgt, pop_source)
    n_models = int(tgt.get("n_models", 1) or 1)
    ens_total = int(tgt.get("ensemble_total") or 7)
    ens_models_used = list(tgt.get("ensemble_models_used") or [])
    is_cube_proj = str(tgt.get("source", "")).startswith("openplanet_cube_")
    ens_family = "NEX-GDDP-CMIP6 v2.0" if is_cube_proj else "CMIP6 HighResMIP"
    has_urban_profile = socio.get("urban_profile") is not None
    gdp_is_proxy = bool(socio.get("_gdp_is_proxy", False))
    ens_high_label = f"High — {ens_total}-Model {ens_family} Ensemble ({n_models}/{ens_total} active models)"
    ens_mod_label = (
        f"Moderate — {n_models}-Model NEX-GDDP-CMIP6 v2.0 Subset"
        if is_cube_proj
        else f"Moderate — {n_models}-Model HighResMIP Subset"
    )

    if (
        any_fallback
        or historical_data_available is False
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
        input_quality = "Partial" if has_urban_profile and not any_fallback else "Proxy"
        ensemble_tier = "HIGH" if n_models >= 5 else ("MODERATE" if n_models >= 2 else "LIMITED")
        ensemble_label = ens_high_label if n_models >= 5 else ens_mod_label
        conf_label = "Low Confidence · Proxy Baseline"
        conf_note = (
            "Coordinate is outside curated GHS-UCDB urban centres, lacks reported nominal GDP, "
            "or relied on statistical/proxy climate fallbacks."
        )
    elif (
        historical_data_available is True
        and pop_source in ("ghs_ucdb_r2024a", "verified_city_vault", "verified_city_vault_proximity")
        and verification.get("status") == "verified"
        and n_models >= 2
    ):
        input_quality = "Verified"
        ensemble_tier = "HIGH" if n_models >= 5 else "MODERATE"
        ensemble_label = ens_high_label if n_models >= 5 else ens_mod_label
        conf_tier = "HIGH" if n_models >= 5 else "MODERATE"
        conf_label = (
            f"Verified · {ens_total}-Model CMIP6 Ensemble ({n_models}/{ens_total})"
            if n_models >= 5
            else f"Verified Inputs · {n_models}-Model Subset"
        )
        conf_note = (
            f"Input Data Quality: Verified (GHS-UCDB R2024A + World Bank nominal GDP + observed ERA5). "
            f"Climate Model Ensemble Spread: {ensemble_label} (accuracy guard status={verification.get('status')})."
        )
    else:
        input_quality = "Verified" if (has_urban_profile and not gdp_is_proxy and not any_fallback) else "Partial"
        ensemble_tier = "HIGH" if n_models >= 5 else ("MODERATE" if n_models >= 2 else "LIMITED")
        ensemble_label = ens_high_label if n_models >= 5 else ens_mod_label
        conf_tier = "MODERATE"
        conf_label = "Moderate · Historical Eras Not Fetched" if historical_data_available is None else "Regional Proxy Estimate"
        conf_note = (
            f"Observed ERA5 baseline + CMIP6 ({n_models}/{ens_total} model(s)); "
            + ("historical decadal eras were omitted on this fast endpoint." if historical_data_available is None else f"paired with regional socioeconomic baseline ({pop_source}).")
        )

    confidence_obj = {
        "tier": conf_tier,
        "label": conf_label,
        "input_data_quality": input_quality,
        "ensemble_tier": ensemble_tier,
        "ensemble_label": ensemble_label,
        "n_models": n_models,
        "ensemble_size": n_models,
        "ensemble_total": ens_total,
        "ensemble_models_used": ens_models_used,
        "spread_method": str(tgt.get("spread_method") or "cmip6_highresmip_intermodel_p10_p90"),
        "uncertainty_note": conf_note,
        "historical_data_available": historical_data_available,
    }
    audit["confidence"] = confidence_obj

    # ── 7. H3 hex grid ────────────────────────────────────────────────────────
    if include_hex:
        hex_grid_data, hex_coverage_method, hex_grid_meta = await _generate_hex_grid_data(
            city_name=location_hint,
            city_wbt=wbt_proj,
            city_temp=txx,
            p95_rh=rh_p95,
            ann_mean=ann_mean,
            resolution=9,
            center_lat_hint=res_lat,
            center_lng_hint=res_lng,
            ucdb_area_km2=float(urban_prof["area_km2"]) if urban_prof.get("area_km2") is not None else None,
            id_uc_g0=urban_prof.get("ucdb_id"),
        )
    else:
        hex_grid_data, hex_coverage_method, hex_grid_meta = [], "skipped", {}

    # ── 8. Analyst Summary payload (LLM decoupled onto /api/analyst-summary) ─
    _econ_bd = ts["econ_bd"]
    _brief_payload = build_analyst_brief_payload(
        ucdb_id=urban_prof.get("ucdb_id"),
        city_name=urban_prof.get("city_name") or location_hint,
        country_name=urban_prof.get("country_name") or (geo.country_code or ""),
        lat=res_lat,
        lon=res_lng,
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
        ssp=ssp,
        year=str(target_year),
        peak_txx_c=round(txx, 1),
        heatwave_days=int(round(hw_days_tgt)),
        attributable_deaths=deaths,
        total_loss_usd=final_loss,
        total_pct_gdp=float(_econ_bd.get("total_pct_gdp", 0.0)),
        economic_branch=str(_econ_bd.get("branch", "science_v2_hybrid")),
        mitigation_primary_action=urban_prof.get("mitigation_primary_action"),
        mitigation_secondary_action=urban_prof.get("mitigation_secondary_action"),
        mitigation_reason=urban_prof.get("mitigation_reason"),
        max_feasible_canopy_increase_pct=urban_prof.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=urban_prof.get("paintable_roof_fraction_cap"),
        canopy_water_warning=biome_cooling.get("canopy_water_warning"),
        canopy_max_c=biome_cooling.get("canopy_max_c"),
        albedo_max_c=biome_cooling.get("albedo_max_c"),
        canopy_offset=int(round(canopy)),
        albedo_offset=int(round(cool_roof)),
        cooling_c=float(biome_cooling.get("dry_cooling_c", 0.0)),
    )
    ai: Optional[dict] = None
    if include_ai:
        try:
            ai = await generate_strategic_analysis(
                location_hint,
                ssp,
                str(target_year),
                int(round(canopy)),
                int(round(cool_roof)),
                round(txx, 1),
                int(round(hw_days_tgt)),
                deaths,
                final_loss,
                brief_payload=_brief_payload,
            )
        except Exception as exc:
            logger.warning("[compute] AI narrative failed (non-fatal): %s", exc)

    wbt_str = f"{wbt_proj:.1f}" if wbt_proj is not None else None
    elevation_out = round(elevation_m, 1) if elevation_m is not None else None
    # Unified survivability danger threshold (WBT >= 31.0°C) matching projections[] and auditTrail.wetbulb
    lethal_flag = bool(wbt_proj is not None and wbt_proj >= WBT_LETHAL_DANGER_THRESHOLD_C)
    theoretical_35c_flag = bool(wbt_capped or (wbt_proj is not None and wbt_proj >= 35.0))
    if isinstance(audit.get("wetbulb"), dict):
        audit["wetbulb"]["lethal_risk_flag"] = lethal_flag
        audit["wetbulb"]["theoretical_35c_flag"] = theoretical_35c_flag
    uhi_delta = compute_urban_uhi_delta(zone_obj_target.zone, pop)
    peak_season_label = resolve_peak_heat_season(res_lat, lng=res_lng, koppen_code=effective_koppen)
    ci_source = "ghs_ucdb_r2024a" if urban_prof.get("koppen_code") else koppen_source
    ci_dict = climate_intelligence_to_dict(
        city_climate_intelligence,
        precise_code=effective_koppen,
        classification_source=ci_source,
        rh_p95=rh_p95,
        lat=res_lat,
        lng=res_lng,
        country_code=geo.country_code,
    )

    from climate_engine.api.contract import (
        build_display_contract,
        compute_adaptation_presets,
        detect_cube_txx_overlap,
    )

    _tgt_record = next((r for r in projection_records if r["year"] == target_year), projection_records[-1])
    _adaptation_presets = compute_adaptation_presets(
        base_proj=_tgt_record,
        p95=p95,
        pop=pop,
        death_rate=death_rate,
        vuln=eff_vuln,
        gdp=gdp,
        koppen=effective_koppen,
        rh_p95=rh_p95,
        built_pct=built_up_pct,
        lat=res_lat,
        urban_profile=urban_prof,
        iso3=iso3,
        ci_params=ci_dict.get("adaptation_params") if isinstance(ci_dict, dict) else None,
        ci_obj=city_climate_intelligence,
        baseline_mean_c=ann_mean,
    )
    _has_txx_overlap = detect_cube_txx_overlap(res_lat, res_lng, elevation_m=elevation_out)
    _display_contract = build_display_contract(
        econ_bd=_econ_bd,
        wbt_max_c=float(wbt_proj if wbt_proj is not None else 0.0),
        urban_profile=urban_prof,
        ppp_ratio=ppp_ratio,
        ppp_year=ppp_year,
        has_txx_overlap=_has_txx_overlap,
    )

    return {
        # ── Shared canonical fields (Dashboard, Deep Dive, Compare, Excel) ──
        "threshold_c": p95,
        "tx5d_baseline_c": tx5d_baseline,
        "txx_baseline_c": txx_baseline,
        "cooling_offset_c": round(total_cooling, 2),
        "gdp_usd": gdp,
        "population": pop,
        "death_rate": round(death_rate, 3),
        "projections": projection_records,
        "baseline": {"baseline_mean_c": ann_mean},
        "era5_humidity_p95": rh_p95,
        # ── /api/predict compatible fields ───────────────────────────────────
        "resolvedLocation": {
            "city": location_hint,
            "lat": res_lat,
            "lng": res_lng,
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
            "theoretical_35c_flag": theoretical_35c_flag,
            "uhi": round(uhi_delta, 2),
            "surface_uhi": round(uhi_delta, 2),
            "peak_heat_season": peak_season_label,
        },
        "_data_confidence": {
            "peak_tx5d":     {"level": "high",   "source": f"{ens_family} {ens_total}-model ensemble ({n_models}/{ens_total}, P50/P10–P90) + ERA5 P95"},
            "peak_txx":      {"level": "high",   "source": f"{ens_family} {ens_total}-model ensemble ({n_models}/{ens_total}, P50/P10–P90) + ERA5 TXx"},
            "wet_bulb":      {"level": "high",   "source": (
                f"{wb_profile['source']} (precomputed ERA5 daily-max WBT P95 + NEX-GDDP-CMIP6 v2.0 Δwbt_tx_p95)"
                if wb_profile and str(wb_profile.get("source", "")).startswith("openplanet_cube_")
                else "ERA5 co-occurring WBT + CMIP6 ensemble delta (Stull 2011 fallback)"
            )},
            "heatwave_days": {"level": "high",   "source": f"{ens_family} {ens_total}-model ensemble ({n_models}/{ens_total}) + ERA5 P95",
                              "definition": "Days/year exceeding the 2011-2020 local 95th-percentile daily max temperature (extreme-heat days vs the city's own historical baseline), not absolute-threshold heatwaves."},
            "deaths":        mort_conf,
            "economic_loss": {"level": "medium", "source": "Burke 2015 Δg + Dunne/Kjellstrom/Parsons WBGT",
                              "label": econ_scope["label"],
                              "note": econ_scope["scope"]},
            "population":    {"level": "high" if ("verified_city_vault" in pop_source or pop_source == "ghs_ucdb_r2024a") else "medium",
                              "source": pop_source},
            "death_rate":    {"level": "high",   "source": "vault/UN Population Division"},
        },
        "climateIntelligence": ci_dict,
        "historicalEras": historical_eras,
        "uncertainty": tgt_record_unc if (tgt_record_unc := next((r.get("uncertainty") for r in projection_records if r["year"] == target_year), None)) else {},
        "ensemble_spread": {
            "source": (
                f"openplanet_cube_cmip6_v2_{ens_total}model_spread"
                if is_cube_proj
                else "cmip6_highresmip_7model_spread"
            ),
            "spread_method": str(tgt.get("spread_method") or "cmip6_highresmip_intermodel_p10_p90"),
            "ensemble_models_used": ens_models_used,
            "ensemble_size": n_models,
            "ensemble_total": ens_total,
        },
        "urban_profile": socio.get("urban_profile"),
        "country_vault": {
            "iso3": iso3,
            "outdoor_labor_share": _econ_bd.get("s_outdoor"),
            "outdoor_labor_source": _econ_bd.get("outdoor_labor_source"),
            "outdoor_labor_year": _econ_bd.get("outdoor_labor_year"),
            "ac_ownership_est": _econ_bd.get("ac_ownership_est"),
            "ac_national_pct": _econ_bd.get("ac_national_pct"),
            "city_gdp_ratio": _econ_bd.get("city_gdp_ratio"),
            "ac_source": _econ_bd.get("ac_source"),
            "ac_source_label": _econ_bd.get("ac_source_label"),
            "ppp_price_level_ratio": ppp_ratio,
            "ppp_year": ppp_year,
            "ppp_source_label": ppp_source_label,
            "ppp_is_fallback": ppp_is_fallback,
        },
        "outdoor_labor_share": _econ_bd.get("s_outdoor"),
        "outdoor_labor_source": _econ_bd.get("outdoor_labor_source"),
        "ac_ownership_est": _econ_bd.get("ac_ownership_est"),
        "ac_source": _econ_bd.get("ac_source"),
        "ppp_price_level_ratio": ppp_ratio,
        "ppp_year": ppp_year,
        "adaptation_presets": _adaptation_presets,
        "display_contract": _display_contract,
        "hexGrid": hex_grid_data,
        "aiAnalysis": ai,
        "brief_payload": _brief_payload,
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
