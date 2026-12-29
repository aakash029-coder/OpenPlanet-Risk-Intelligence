"""
climate_engine/services/socioeconomic — Socioeconomic Data Service package.

Public API surface (all existing importers continue to work unchanged):
    fetch_live_socioeconomics(city) -> Dict[str, Any]
    geocode_city(city, client) -> GeocodingResult
    search_geocode_candidates(query, client) -> List[GeocodingCandidate]
    GeocodingResult, GeocodingCandidate
    get_cache_stats() -> Dict[str, Any]
    invalidate_city_cache(city) -> bool
    flush_all_caches() -> Dict[str, int]
    get_socioeconomic_profile  (alias for fetch_live_socioeconomics)
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional

import httpx

from climate_engine.api.errors import ScientificDataUnavailableError

from .fallback import (
    _CITY_VAULT,
    _OFFLINE_VAULT,
    COUNTRY_TO_TIER,
    DEFAULT_TIER,
    get_tier_for_country,
)
from .geocoding import (
    HEADERS,
    GeocodingCandidate,
    GeocodingResult,
    geocode_city,
    search_geocode_candidates,
)
from .population import (
    _fetch_openmeteo_population,
    _metro_pop_lookup,
    compute_metro_population,
    validate_census_data,
)
from .ucdb_store import UcdbStore, get_ucdb_store
from .vulnerability import (
    apply_metro_gdp_cap,
    compute_median_age,
    compute_urban_productivity_ratio,
    compute_vulnerability_breakdown,
    compute_vulnerability_multiplier,
)
from .worldbank import BoundedTTLCache, _country_cache, fetch_country_indicators, iso2_to_iso3

logger = logging.getLogger(__name__)

CACHE_MAX_CITIES = 50_000
CACHE_TTL_SECONDS = 86_400 * 7  # 7 days

_city_cache = BoundedTTLCache(max_size=CACHE_MAX_CITIES, ttl_seconds=CACHE_TTL_SECONDS)


# ── City Vault Key Lookup ─────────────────────────────────────────────────────

def _city_vault_key(city: str) -> Optional[str]:
    """
    Map a raw city query string to a city vault key via slug matching.
    Tries exact slug match, then partial first-token match.
    """
    import unicodedata

    def _slug(s: str) -> str:
        s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode()
        s = re.sub(r"[^a-z0-9 ]", "", s.lower())
        return re.sub(r"\s+", "_", s.strip())

    parts = [p.strip() for p in city.split(",")]
    # Try "city_country" slug first
    if len(parts) >= 2:
        slug = _slug(f"{parts[0]} {parts[-1]}")
        if slug in _CITY_VAULT:
            return slug
    # Try city-only strict equality or exact underscore boundary match
    city_slug = _slug(parts[0])
    for key in _CITY_VAULT:
        if key == city_slug or key.startswith(f"{city_slug}_"):
            return key
    return None


def _vault_match_by_proximity(lat: float, lng: float, country_code: str) -> Optional[str]:
    """
    If a queried district/capital core (e.g. 'New Delhi' inside 'Delhi', or 'Manhattan'
    inside 'New York') sits within ~6 km (0.06 deg) of a verified City Vault metro centroid
    in the same country, resolve to that parent metro vault entry generically.
    """
    import json as _json
    import os as _os
    try:
        coords_path = _os.path.join(_os.path.dirname(__file__), "../../data/city_coords.json")
        with open(coords_path, "r") as _f:
            coords_map = _json.load(_f)
    except Exception:
        return None
    cc = (country_code or "").upper()
    best_key = None
    best_dist2 = 0.06 ** 2
    for key, info in coords_map.items():
        if key not in _CITY_VAULT:
            continue
        if cc and (info.get("country_code") or "").upper() != cc:
            continue
        d2 = (float(info.get("lat", 999)) - lat) ** 2 + (float(info.get("lng", 999)) - lng) ** 2
        if d2 <= best_dist2:
            best_dist2 = d2
            best_key = key
    return best_key


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ═══════════════════════════════════════════════════════════════════════════════

async def fetch_live_socioeconomics(
    city: str, pre_resolved_geo: Optional[GeocodingResult] = None
) -> Dict[str, Any]:
    """
    Fetch comprehensive city socioeconomics.
    Priority: (1) Verified City Vault → (2) Geocoder + Country Vault → (3) Tier fallback.
    Runs validate_census_data before any population value enters the pipeline.
    """
    cache_key = city.strip().lower()
    cached = await _city_cache.get(cache_key)
    if cached:
        logger.info(
            "City cache hit: '%s' (rate: %.1f%%)",
            city,
            _city_cache.stats["hit_rate"] * 100,
        )
        return cached

    # ── Priority 0: GHS-UCDB R2024A (11,422 urban centres) ───────────────────
    ucdb_store = get_ucdb_store()
    ucdb_row = None
    if pre_resolved_geo is not None and (pre_resolved_geo.latitude != 0.0 or pre_resolved_geo.longitude != 0.0):
        ucdb_row = ucdb_store.lookup_by_coords(pre_resolved_geo.latitude, pre_resolved_geo.longitude, max_km=35.0)
    if ucdb_row is None and city:
        parts = [p.strip() for p in city.split(",") if p.strip()]
        c_name = parts[0] if parts else city
        cnt_name = parts[-1] if len(parts) >= 2 else None
        ucdb_row = ucdb_store.lookup_by_name(c_name, cnt_name)

    if ucdb_row is not None:
        raw_pop = max(1, int(round(ucdb_row["pop_2025"])))
        iso3 = ucdb_row["iso3"] or (iso2_to_iso3(pre_resolved_geo.country_code) if pre_resolved_geo else "")
        iso2 = (pre_resolved_geo.country_code if pre_resolved_geo and pre_resolved_geo.country_code else iso3[:2]).upper()
        country_data = _OFFLINE_VAULT.get(iso3, {})
        tier = get_tier_for_country(iso2)
        physicians = country_data.get("physicians_per_1000") or tier.physicians_per1000
        death_rate_val = country_data.get("death_rate") or tier.death_rate
        raw_u15 = country_data.get("pct_under15")
        raw_o65 = country_data.get("pct_over65")
        pct_u15 = raw_u15 if raw_u15 is not None else tier.pct_under15
        pct_o65 = raw_o65 if raw_o65 is not None else tier.pct_over65
        pct_o65_src = "socio_vault" if raw_o65 is not None else "fallback_estimated"
        median_age = compute_median_age(pct_u15, pct_o65)
        life_exp = ucdb_row.get("life_expectancy_2020") or country_data.get("life_expectancy") or tier.life_expectancy
        national_gdp_total = country_data.get("gdp_total_usd")

        if ucdb_row.get("gdp_nominal_usd") is not None and ucdb_row["gdp_nominal_usd"] > 0:
            city_gdp = float(ucdb_row["gdp_nominal_usd"])
            gdp_pc = float(ucdb_row["gdp_per_capita_usd"] or (city_gdp / raw_pop))
            gdp_is_proxy = False
        else:
            gdp_pc = float(country_data.get("gdp_per_capita") or tier.gdp_per_capita)
            city_gdp = float(raw_pop * gdp_pc)
            gdp_is_proxy = True

        v_bd = compute_vulnerability_breakdown(gdp_pc, median_age, physicians)
        urban_profile = UcdbStore.build_urban_profile(ucdb_row)
        result: Dict[str, Any] = {
            "population": raw_pop,
            "city_gdp_usd": city_gdp,
            "gdp_basis": "nominal_usd",
            "gdp_productivity_premium": 1.0,
            "gdp_capped_at_national": False,
            "national_gdp_usd": national_gdp_total,
            "country_code": iso2,
            "vulnerability_multiplier": v_bd["vulnerability_multiplier"],
            "vulnerability_components": {
                "gdp_ac_factor": v_bd["gdp_ac_factor"],
                "demographic_elderly_factor": v_bd["demographic_elderly_factor"],
                "healthcare_capacity_factor": v_bd["healthcare_capacity_factor"],
            },
            "gdp_per_capita": gdp_pc,
            "median_age": median_age,
            "pct_over65": pct_o65,
            "pct_over65_source": pct_o65_src,
            "life_expectancy": life_exp,
            "physicians_per1000": physicians,
            "death_rate_per1000": death_rate_val,
            "urban_profile": urban_profile,
            "_gdp_is_proxy": gdp_is_proxy,
            "_geocoder_source": "ghs_ucdb_r2024a_proxy" if gdp_is_proxy else "ghs_ucdb_r2024a",
            "_tier_imputed": COUNTRY_TO_TIER.get(iso2, DEFAULT_TIER),
            "_cache_stats": _city_cache.stats,
        }
        await _city_cache.set(cache_key, result)
        return result

    # ── Priority 1: Verified City Vault ──────────────────────────────────────
    vault_key = _city_vault_key(city)
    if vault_key:
        entry = _CITY_VAULT[vault_key]
        raw_pop = entry.get("metro_population") or entry.get("population", 0)
        if not validate_census_data(raw_pop, city):
            # Poisoned entry — skip vault, fall through to geocoder
            logger.warning("[vault] Skipping poisoned vault entry for '%s'", city)
        else:
            iso2 = entry.get("country_code", "")
            iso3 = iso2_to_iso3(iso2)
            gdp_pc = entry["gdp_pc"]
            physicians = entry["physicians"]
            death_rate_vault = entry.get("death_rate", 8.0)
            tier = get_tier_for_country(iso2)
            country_data = _OFFLINE_VAULT.get(iso3, {})
            life_exp = country_data.get("life_expectancy") or tier.life_expectancy
            raw_u15 = country_data.get("pct_under15")
            raw_o65 = country_data.get("pct_over65")
            pct_u15 = raw_u15 if raw_u15 is not None else tier.pct_under15
            pct_o65 = raw_o65 if raw_o65 is not None else tier.pct_over65
            pct_o65_src = "socio_vault" if raw_o65 is not None else "fallback_estimated"
            median_age = compute_median_age(pct_u15, pct_o65)
            # The verified city-vault gdp_pc is ALREADY a metro-level per-capita
            # figure, so the national→metro productivity premium must NOT be applied
            # again (doing so double-counted and inflated metro GDP, e.g. London).
            national_gdp_total = country_data.get("gdp_total_usd")
            city_gdp = raw_pop * gdp_pc
            city_gdp, gdp_capped = apply_metro_gdp_cap(city_gdp, national_gdp_total)
            v_bd = compute_vulnerability_breakdown(gdp_pc, median_age, physicians)
            vulnerability = v_bd["vulnerability_multiplier"]
            result: Dict[str, Any] = {
                "population": raw_pop,
                "city_gdp_usd": city_gdp,
                "gdp_basis": "nominal_usd",
                "gdp_productivity_premium": 1.0,
                "gdp_capped_at_national": gdp_capped,
                "national_gdp_usd": national_gdp_total,
                "country_code": iso2,
                "vulnerability_multiplier": vulnerability,
                "vulnerability_components": {
                    "gdp_ac_factor": v_bd["gdp_ac_factor"],
                    "demographic_elderly_factor": v_bd["demographic_elderly_factor"],
                    "healthcare_capacity_factor": v_bd["healthcare_capacity_factor"],
                },
                "gdp_per_capita": gdp_pc,
                "median_age": median_age,
                "pct_over65": pct_o65,
                "pct_over65_source": pct_o65_src,
                "life_expectancy": life_exp,
                "physicians_per1000": physicians,
                "death_rate_per1000": death_rate_vault,
                "_geocoder_source": "verified_city_vault",
                "_vault_key": vault_key,
                "_tier_imputed": COUNTRY_TO_TIER.get(iso2.upper(), DEFAULT_TIER),
                "_cache_stats": _city_cache.stats,
            }
            await _city_cache.set(cache_key, result)
            logger.info(
                "[vault] City Vault hit for '%s' → key=%s  metro=%d  gdp_pc=$%d",
                city, vault_key, raw_pop, gdp_pc,
            )
            return result

    # ── Priority 2: Live geocoder + Country Vault ─────────────────────────────
    async with httpx.AsyncClient(headers=HEADERS, timeout=30.0, trust_env=False) as client:
        geo = pre_resolved_geo if pre_resolved_geo is not None else await geocode_city(city, client)

        if not geo.country_code:
            raise ValueError(f"Geocoding returned no identifiable country parameters for '{city}'")

        iso2 = geo.country_code
        iso3 = iso2_to_iso3(iso2)

        # Generic urban-core proximity rollup (e.g., central capital municipal wards like
        # New Delhi -> Delhi metro, Westminster -> London) before fetching sub-city stats.
        prox_vault_key = _vault_match_by_proximity(geo.latitude, geo.longitude, iso2)
        if prox_vault_key:
            entry = _CITY_VAULT[prox_vault_key]
            raw_pop = entry.get("metro_population") or entry.get("population", 0)
            if validate_census_data(raw_pop, city):
                gdp_pc = entry["gdp_pc"]
                physicians = entry["physicians"]
                death_rate_vault = entry.get("death_rate", 8.0)
                tier = get_tier_for_country(iso2)
                country_data = _OFFLINE_VAULT.get(iso3, {})
                life_exp = country_data.get("life_expectancy") or tier.life_expectancy
                raw_u15 = country_data.get("pct_under15")
                raw_o65 = country_data.get("pct_over65")
                pct_u15 = raw_u15 if raw_u15 is not None else tier.pct_under15
                pct_o65 = raw_o65 if raw_o65 is not None else tier.pct_over65
                pct_o65_src = "socio_vault" if raw_o65 is not None else "fallback_estimated"
                median_age = compute_median_age(pct_u15, pct_o65)
                national_gdp_total = country_data.get("gdp_total_usd")
                city_gdp = raw_pop * gdp_pc
                city_gdp, gdp_capped = apply_metro_gdp_cap(city_gdp, national_gdp_total)
                v_bd = compute_vulnerability_breakdown(gdp_pc, median_age, physicians)
                vulnerability = v_bd["vulnerability_multiplier"]
                result: Dict[str, Any] = {
                    "population": raw_pop,
                    "city_gdp_usd": city_gdp,
                    "gdp_basis": "nominal_usd",
                    "gdp_productivity_premium": 1.0,
                    "gdp_capped_at_national": gdp_capped,
                    "national_gdp_usd": national_gdp_total,
                    "country_code": iso2,
                    "vulnerability_multiplier": vulnerability,
                    "vulnerability_components": {
                        "gdp_ac_factor": v_bd["gdp_ac_factor"],
                        "demographic_elderly_factor": v_bd["demographic_elderly_factor"],
                        "healthcare_capacity_factor": v_bd["healthcare_capacity_factor"],
                    },
                    "gdp_per_capita": gdp_pc,
                    "median_age": median_age,
                    "pct_over65": pct_o65,
                    "pct_over65_source": pct_o65_src,
                    "life_expectancy": life_exp,
                    "physicians_per1000": physicians,
                    "death_rate_per1000": death_rate_vault,
                    "_geocoder_source": "verified_city_vault_proximity",
                    "_vault_key": prox_vault_key,
                    "_tier_imputed": COUNTRY_TO_TIER.get(iso2.upper(), DEFAULT_TIER),
                    "_cache_stats": _city_cache.stats,
                }
                await _city_cache.set(cache_key, result)
                logger.info(
                    "[vault] Proximity metro rollup '%s' → key=%s  metro=%d  gdp_pc=$%d",
                    city, prox_vault_key, raw_pop, gdp_pc,
                )
                return result

        indicators = await fetch_country_indicators(iso3, iso2, client)

        # Tier A (offline, instant): Natural Earth metro-area population.
        metro_vault_pop = _metro_pop_lookup(city, iso2)

        # Tier B (live): GeoNames per-city population, only if not in the vault.
        geonames_pop = 0
        if not metro_vault_pop:
            geonames_pop = await _fetch_openmeteo_population(city, iso2, client)

    if metro_vault_pop and metro_vault_pop > 0:
        # Natural Earth pop_max IS the metro-area figure — use directly, no multiplier.
        metro_pop = metro_vault_pop
        pop_source = "natural_earth_metro"
    elif geonames_pop and geonames_pop > 0:
        # GeoNames figures >= ~2M are already agglomeration/prefecture level and
        # must NOT be re-multiplied (would overshoot, e.g. Wuhan 10.4M -> 17M).
        # Smaller figures are city-core and are scaled to the urban agglomeration.
        if geonames_pop >= 2_000_000:
            metro_pop = geonames_pop
        else:
            metro_pop = compute_metro_population(
                geonames_pop,
                indicators["urban_share"],
                indicators["density_factor"],
            )
        pop_source = "geonames_open_meteo"
    else:
        # Fallback: legacy geocoder placeholder (only when no real figure exists)
        city_pop = geo.city_population
        if city_pop == 0:
            logger.warning(
                "Precision population unresolvable for '%s'. Downstream scaling will be bypassed.",
                city,
            )
        metro_pop = compute_metro_population(
            city_pop,
            indicators["urban_share"],
            indicators["density_factor"],
        )
        pop_source = geo.source

    # Validate population before it enters any calculation (fail closed — no silent 500k substitute)
    if not validate_census_data(metro_pop, city):
        raise ScientificDataUnavailableError(
            f"Validated metropolitan population unavailable for '{city}' (got {metro_pop})."
        )

    median_age = compute_median_age(
        indicators["pct_under15"],
        indicators["pct_over65"],
    )

    national_gdp_total = indicators.get("gdp_total_usd")
    gdp_capped = False
    if metro_pop > 0:
        urban_ratio = compute_urban_productivity_ratio(indicators["gdp_per_capita"])
        city_gdp = metro_pop * indicators["gdp_per_capita"] * urban_ratio
        city_gdp, gdp_capped = apply_metro_gdp_cap(city_gdp, national_gdp_total)
    else:
        tier = get_tier_for_country(iso2)
        urban_ratio = compute_urban_productivity_ratio(tier.gdp_per_capita)
        city_gdp = tier.gdp_per_capita * 500_000
        city_gdp, gdp_capped = apply_metro_gdp_cap(city_gdp, national_gdp_total)
        logger.warning(
            "Missing accurate population data for '%s'; applying baseline regional GDP estimate: $%.1fM",
            city, city_gdp / 1e6,
        )

    v_bd = compute_vulnerability_breakdown(
        indicators["gdp_per_capita"],
        median_age,
        indicators["physicians_per1000"],
    )
    vulnerability = v_bd["vulnerability_multiplier"]

    result: Dict[str, Any] = {
        "population": metro_pop,
        "city_gdp_usd": city_gdp,
        "gdp_basis": "nominal_usd",
        "gdp_productivity_premium": urban_ratio,
        "gdp_capped_at_national": gdp_capped,
        "national_gdp_usd": national_gdp_total,
        "country_code": iso2,
        "vulnerability_multiplier": vulnerability,
        "vulnerability_components": {
            "gdp_ac_factor": v_bd["gdp_ac_factor"],
            "demographic_elderly_factor": v_bd["demographic_elderly_factor"],
            "healthcare_capacity_factor": v_bd["healthcare_capacity_factor"],
        },
        "gdp_per_capita": indicators["gdp_per_capita"],
        "median_age": median_age,
        "pct_over65": indicators["pct_over65"],
        "pct_over65_source": indicators.get("pct_over65_source", "fallback_estimated"),
        "life_expectancy": indicators["life_expectancy"],
        "physicians_per1000": indicators["physicians_per1000"],
        "_geocoder_source": pop_source,
        "_population_source": pop_source,
        "_tier_imputed": COUNTRY_TO_TIER.get(iso2.upper(), DEFAULT_TIER),
        "_cache_stats": _city_cache.stats,
    }

    await _city_cache.set(cache_key, result)

    logger.info(
        "Resolved Profile '%s' (%s/%s): metro=%d | gdp=$%.1fB | vuln=%s | age=%s | cache=%s",
        city,
        iso2,
        iso3,
        metro_pop,
        city_gdp / 1e9,
        vulnerability,
        median_age,
        geo.source,
    )

    return result


# Public alias used in verification scripts and external tooling
get_socioeconomic_profile = fetch_live_socioeconomics


# ═══════════════════════════════════════════════════════════════════════════════
# CACHE MANAGEMENT UTILITIES
# ═══════════════════════════════════════════════════════════════════════════════

def get_cache_stats() -> Dict[str, Any]:
    """Return combined live statistics for system caches."""
    return {
        "city": _city_cache.stats,
        "country": _country_cache.stats,
    }


async def invalidate_city_cache(city: str) -> bool:
    """Manually evicts a localized index from the cache tree."""
    cache_key = city.strip().lower()
    removed = await _city_cache.invalidate(cache_key)
    if removed:
        logger.info("Evicted index from cache: '%s'", cache_key)
    return removed


async def flush_all_caches() -> Dict[str, int]:
    """Drops all cache pointers and resets memory buffers."""
    city_count = await _city_cache.clear()
    country_count = await _country_cache.clear()
    logger.warning(
        "Caches reset initialized: %d city buffers, %d country buffers dropped.",
        city_count,
        country_count,
    )
    return {"city_evicted": city_count, "country_evicted": country_count}


__all__ = [
    "fetch_live_socioeconomics",
    "get_socioeconomic_profile",
    "geocode_city",
    "search_geocode_candidates",
    "GeocodingResult",
    "GeocodingCandidate",
    "get_cache_stats",
    "invalidate_city_cache",
    "flush_all_caches",
]
