"""
climate_engine/api/physics/wetbulb.py — Stull (2011) wet-bulb temperature.

Includes:
- ERA5 humidity fetching (P95 and live)
- Stull (2011) empirical wet-bulb calculation with Clausius-Clapeyron correction
"""
from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from typing import Optional

import httpx

from climate_engine.api.errors import ScientificDataUnavailableError

from .climate_zone import ClimateZone
from .utils import (
    _ERA5_CACHE,
    _cache_get,
    _cache_set,
    rate_limit_lock,
)

logger = logging.getLogger(__name__)


# ── ERA5 Humidity ──────────────────────────────────────────────────────────────

async def _fetch_era5_humidity_p95(lat: float, lng: float) -> float:
    """
    Compute warm-season 95th-percentile relative humidity for the 2011–2020
    reference decade from the shared baseline bundle:
      - Tier 1: ERA5 daily `relative_humidity_2m_mean` (Open-Meteo archive)
      - Tier 2: NASA POWER MERRA-2 daily `RH2M` (when ERA5 is rate-limited)

    Never fabricates a synthetic latitude-model RH value. Raises
    ScientificDataUnavailableError only if both Tier 1 and Tier 2 fail.
    """
    from climate_engine.services.cmip6_service import (
        _cell_key,
        _warm_season_months,
        fetch_era5_bundle,
        fetch_nasa_power_bundle,
    )

    cache_key = f"era5_rh_{_cell_key(lat, lng)}"
    cached = _cache_get(_ERA5_CACHE, cache_key)
    if cached is not None:
        return cached

    from climate_engine.services.climate_cube_store import get_cube_rh_p95
    cube_rh = get_cube_rh_p95(lat, lng)
    if cube_rh is not None:
        _cache_set(_ERA5_CACHE, cache_key, cube_rh)
        return cube_rh

    def _p95_from_daily(daily: dict) -> Optional[float]:
        times = daily.get("time", [])
        rh_vals = daily.get("relative_humidity_2m_mean", [])
        summer_months = _warm_season_months(lat)
        summer_rh = [
            float(rh)
            for t, rh in zip(times, rh_vals)
            if rh is not None and t and int(t[5:7]) in summer_months
        ]
        if len(summer_rh) < 10:
            return None
        sorted_rh = sorted(summer_rh)
        p95_idx = min(int(len(sorted_rh) * 0.95), len(sorted_rh) - 1)
        return round(sorted_rh[p95_idx], 1)

    era5_exc: Optional[Exception] = None
    try:
        daily = await fetch_era5_bundle(lat, lng)
        p95_rh = _p95_from_daily(daily)
        if p95_rh is not None:
            _cache_set(_ERA5_CACHE, cache_key, p95_rh)
            logger.info("ERA5 P95 RH for (%.2f, %.2f): %.1f%%", lat, lng, p95_rh)
            return p95_rh
    except Exception as exc:
        era5_exc = exc
        logger.warning(
            "ERA5 P95 RH via bundle failed for (%.2f, %.2f): %s — trying Tier 2 NASA POWER MERRA-2 RH2M",
            lat, lng, exc,
        )

    # Tier 2: reuse shared NASA POWER MERRA-2 RH2M bundle (no duplicate ERA5 call)
    try:
        nasa_daily = await fetch_nasa_power_bundle(lat, lng)
        p95_rh = _p95_from_daily(nasa_daily)
        if p95_rh is not None:
            _cache_set(_ERA5_CACHE, cache_key, p95_rh)
            logger.info("NASA POWER MERRA-2 P95 RH for (%.2f, %.2f): %.1f%%", lat, lng, p95_rh)
            return p95_rh
    except Exception as nasa_exc:
        if era5_exc is not None and ("429" in str(era5_exc) or "too many requests" in str(era5_exc).lower()):
            from climate_engine.api.errors import UpstreamRateLimitError
            from climate_engine.services.cmip6_service import get_missing_open_meteo_urls

            raise UpstreamRateLimitError(
                "Upstream ERA5 archive API is temporarily rate-limited. Please retry in ~45 seconds.",
                retry_after_s=45,
                client_fetch=get_missing_open_meteo_urls(lat, lng),
            ) from nasa_exc
        raise ScientificDataUnavailableError(
            f"ERA5 and NASA POWER MERRA-2 P95 relative humidity unavailable for ({lat:.2f}, {lng:.2f}): "
            f"ERA5={era5_exc}; NASA={nasa_exc}"
        ) from nasa_exc

    raise ScientificDataUnavailableError(
        f"Warm-season relative humidity has insufficient observations for ({lat:.2f}, {lng:.2f})."
    )


async def _fetch_relative_humidity_live(lat: float, lng: float) -> float:
    """
    Fetch current relative humidity from Open-Meteo Forecast API.
    Raises ScientificDataUnavailableError if unavailable.
    """
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lng}"
        f"&current=relative_humidity_2m"
        f"&timezone=auto"
    )

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        try:
            async with rate_limit_lock:
                async with httpx.AsyncClient(timeout=8.0, trust_env=False) as client:
                    resp = await client.get(url)
                    if resp.status_code == 429:
                        await asyncio.sleep(2 ** attempt)
                        continue
                    resp.raise_for_status()
                    rh = resp.json().get("current", {}).get("relative_humidity_2m")

            if rh is not None:
                return float(rh)

        except Exception as exc:
            if attempt < max_attempts:
                await asyncio.sleep(2 ** attempt)
                logger.warning("Live RH attempt %d failed: %s", attempt, exc)
            else:
                logger.error("Live RH completely failed: %s", exc)

    raise ScientificDataUnavailableError(
        f"Live relative humidity unavailable for ({lat:.2f}, {lng:.2f})."
    )


# ── Stull (2011) Wet-Bulb Temperature ─────────────────────────────────────────

# Unified survivability danger threshold (°C wet-bulb) used consistently across
# metrics.lethal_risk_flag, projections[].lethal_risk_flag, and auditTrail.wetbulb.
WBT_LETHAL_DANGER_THRESHOLD_C = 31.0


@dataclass(frozen=True)
class WetBulbResult:
    """Wet-bulb calculation result with zone-aware metadata."""

    wbt_celsius: float
    capped_at_survivability_limit: bool
    zone: ClimateZone
    theoretical_uncapped_wbt: Optional[float] = None
    lethal_risk_flag: bool = False


def _stull_wetbulb(
    temp_c: float,
    rh_pct: float,
    zone: ClimateZone = ClimateZone.STANDARD,
) -> WetBulbResult:
    """
    Calculate wet-bulb temperature using the Stull (2011) empirical equation.
    Includes Clausius-Clapeyron diurnal correction to convert nighttime maximum
    RH into co-occurring afternoon RH.

    Diurnal swing scales linearly from 0°C at 18°C to 12°C at 34°C (capped),
    eliminating the non-physical discontinuity that existed at the old 20°C
    hard cutoff.
    """
    if temp_c > 18.0:
        swing = min(12.0, (temp_c - 18.0) * 0.75)
        night_temp = temp_c - swing

        e_s_day = math.exp(17.67 * temp_c / (temp_c + 243.5))
        e_s_night = math.exp(17.67 * night_temp / (night_temp + 243.5))

        afternoon_rh = rh_pct * (e_s_night / e_s_day)

        if temp_c > 35.0:
            rh_to_use = max(10.0, min(60.0, afternoon_rh))
        elif temp_c > 30.0:
            rh_to_use = max(15.0, min(70.0, afternoon_rh))
        else:
            rh_to_use = max(15.0, min(95.0, afternoon_rh))
    else:
        rh_to_use = max(5.0, min(99.0, rh_pct))

    wbt_raw = (
        temp_c * math.atan(0.151977 * math.sqrt(rh_to_use + 8.313659))
        + math.atan(temp_c + rh_to_use)
        - math.atan(rh_to_use - 1.676331)
        + 0.00391838 * (rh_to_use ** 1.5) * math.atan(0.023101 * rh_to_use)
        - 4.686035
    )

    wbt_final = wbt_raw

    SURVIVABILITY_LIMIT = 35.0
    capped = wbt_raw > SURVIVABILITY_LIMIT

    lethal_flag = zone == ClimateZone.LETHAL_HUMID and capped

    return WetBulbResult(
        wbt_celsius=round(wbt_final, 2),
        capped_at_survivability_limit=capped,
        zone=zone,
        theoretical_uncapped_wbt=round(wbt_raw, 2) if capped else None,
        lethal_risk_flag=lethal_flag,
    )


def stull_wetbulb_simple(
    temp_c: float,
    rh_pct: float,
    zone: ClimateZone = ClimateZone.STANDARD,
) -> float:
    """Simplified wet-bulb returning only the capped temperature float."""
    return _stull_wetbulb(temp_c, rh_pct, zone).wbt_celsius
