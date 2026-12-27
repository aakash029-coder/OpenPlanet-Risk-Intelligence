"""
climate_engine/services/historical_service.py
4-Tier High-Availability Historical Climate Data Engine.

Tier 1 (Primary):   Open-Meteo ERA5 daily archive   (archive-api.open-meteo.com)
Tier 2A (Secondary): Weatherstack commercial API     (api.weatherstack.com)
Tier 2B (Secondary): Meteostat monthly via RapidAPI  (meteostat.p.rapidapi.com)
Tier 3 (Tertiary):  Visual Crossing daily archive    (weather.visualcrossing.com)
Tier 4 (Emergency): NASA POWER reanalysis monthly    (power.larc.nasa.gov)

If all 4 tiers are exhausted, raises ValueError — no arithmetic fallbacks.
"""

import asyncio
import logging
import math
import os
import threading
import time
import urllib.parse
from collections import OrderedDict
from typing import Any, Dict, Optional

import httpx

from climate_engine.services.disk_cache import disk_get, disk_set

logger = logging.getLogger(__name__)

_DISK_TTL = 86400 * 30  # persist historical-eras payloads 30 days (HF cold-start safe)

_CACHE_TTL = 86400 * 7   # 7-day TTL
_CACHE_MAX  = 10_000     # hard cap: ~10K unique grid cells max in RAM


class _BoundedCache:
    """Thread-safe LRU cache with TTL and hard size cap — no unbounded growth."""
    def __init__(self, maxsize: int, ttl: int):
        self._cache: OrderedDict = OrderedDict()
        self._maxsize = maxsize
        self._ttl = ttl
        self._lock = threading.Lock()

    def get(self, key: str):
        with self._lock:
            if key not in self._cache:
                return None
            data, ts = self._cache[key]
            if time.time() - ts > self._ttl:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return data

    def set(self, key: str, data) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (data, time.time())
            while len(self._cache) > self._maxsize:
                self._cache.popitem(last=False)


_HISTORICAL_CACHE = _BoundedCache(maxsize=_CACHE_MAX, ttl=_CACHE_TTL)


def _cache_get(key: str):
    return _HISTORICAL_CACHE.get(key)


def _cache_set(key: str, data):
    _HISTORICAL_CACHE.set(key, data)


def _rolling_5d_max(series: list[float]) -> float:
    """Calculate maximum 5-day rolling average for a single year's daily max temperatures."""
    if len(series) >= 5:
        curr_sum = sum(series[:5])
        max_roll = curr_sum / 5.0
        for i in range(5, len(series)):
            curr_sum += series[i] - series[i - 5]
            roll = curr_sum / 5.0
            if roll > max_roll:
                max_roll = roll
        return max_roll
    elif series:
        return sum(series) / len(series)
    return 0.0


def _annual_tx5d(series: list[float], is_monthly: bool) -> float:
    if not series:
        return 0.0
    if is_monthly:
        # NASA POWER monthly T2M_MAX is the monthly extreme daily maximum (~TXx).
        # Convert conservatively to sustained 5-day average (Tx5d ~ peak - 1.5°C)
        # so monthly fallback never over-predicts 5-day heat above daily TXx.
        return max(series) - 1.5
    return _rolling_5d_max(series)


def _annual_txx(series: list[float]) -> float:
    return max(series) if series else 0.0


# ── ERA BUCKET PROCESSOR ──────────────────────────────────────────────────────
def _process_eras_from_arrays(
    times: list,
    tmax_list: list,
    tmean_list: list,
    is_monthly: bool = False,
    lat: float = 0.0,
    lapse_delta_c: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    Slot temperature records into three non-overlapping observed decade buckets
    and compute per-era statistics.

    Decades:
      Card 1: 1995–2004 (Climate Baseline)
      Card 2: 2005–2014 (Mid-Record)
      Card 3: 2015–2024 (Current Climate)

    Sustained Heat Average (Tx5d):
      Group daily temperature_2m_max by calendar year, compute each individual year's
      maximum 5-day rolling average (annual_tx5d), and then take the arithmetic mean
      of those 10 yearly Tx5d values (sum / 10, rounded to 1 decimal place) for each decade.
      This smooths out single-day anomalous spikes to provide stable actuarial baselines.

    Mean Temperature:
      Average Mean Temperature across each decade's 10 years (rounded to 1 decimal place).

    Returns None if every era bucket is empty (unusable data).
    """
    eras: dict = {
        "era1": {"label": "1995–2004", "start": 1995, "end": 2004, "yearly_tmax": {}, "yearly_tmean": {}},
        "era2": {"label": "2005–2014", "start": 2005, "end": 2014, "yearly_tmax": {}, "yearly_tmean": {}},
        "era3": {"label": "2015–2024", "start": 2015, "end": 2024, "yearly_tmax": {}, "yearly_tmean": {}},
    }

    for i, t in enumerate(times):
        if i >= len(tmax_list) or i >= len(tmean_list):
            break
        if tmax_list[i] is None or tmean_list[i] is None:
            continue
        tmax_raw = float(tmax_list[i])
        tmean_raw = float(tmean_list[i])
        if math.isnan(tmax_raw) or math.isinf(tmax_raw) or math.isnan(tmean_raw) or math.isinf(tmean_raw):
            continue
        # Skip NASA POWER fill-value
        if tmax_raw == -999.0 or tmean_raw == -999.0:
            continue

        raw_year = int(str(t)[:4])
        # For Southern Hemisphere (lat < 0), group Jul–Dec into the upcoming austral
        # summer year so Dec–Jan–Feb peak heat stays in a single continuous season.
        month = int(str(t)[5:7]) if len(str(t)) >= 7 and str(t)[4] == '-' else (
            int(str(t)[4:6]) if len(str(t)) == 6 else 1
        )
        # Skip NASA POWER annual summary keys ("YYYY13")
        if month < 1 or month > 12:
            continue
        year = raw_year + 1 if (lat < 0.0 and month >= 7) else raw_year
        tmax = tmax_raw + lapse_delta_c
        tmean = tmean_raw + lapse_delta_c

        for era_key, era_cfg in eras.items():
            if era_cfg["start"] <= year <= era_cfg["end"]:
                if year not in era_cfg["yearly_tmax"]:
                    era_cfg["yearly_tmax"][year] = []
                    era_cfg["yearly_tmean"][year] = []
                era_cfg["yearly_tmax"][year].append(tmax)
                era_cfg["yearly_tmean"][year].append(tmean)
                break

    result: dict = {}
    any_data = False
    for key, era_cfg in eras.items():
        yearly_tmax = era_cfg["yearly_tmax"]
        yearly_tmean = era_cfg["yearly_tmean"]
        if yearly_tmax and yearly_tmean:
            # Arithmetic mean of yearly Tx5d and yearly TXx values across the decade
            annual_tx5d_vals = [
                _annual_tx5d(days, is_monthly)
                for y, days in sorted(yearly_tmax.items())
                if days
            ]
            decade_tx5d: Optional[float] = (
                sum(annual_tx5d_vals) / len(annual_tx5d_vals)
                if annual_tx5d_vals
                else None
            )

            annual_txx_vals = [
                _annual_txx(days)
                for y, days in sorted(yearly_tmax.items())
                if days
            ]
            decade_txx: Optional[float] = (
                sum(annual_txx_vals) / len(annual_txx_vals)
                if annual_txx_vals
                else decade_tx5d
            )

            # Compute each decade's average Mean Temperature across its 10 years
            yearly_mean_vals = [
                sum(days) / len(days)
                for y, days in sorted(yearly_tmean.items())
                if days
            ]
            decade_mean: Optional[float] = (
                sum(yearly_mean_vals) / len(yearly_mean_vals)
                if yearly_mean_vals
                else None
            )

            if decade_tx5d is not None and decade_mean is not None:
                any_data = True

            result[key] = {
                "label": era_cfg["label"],
                "avg_mean_temp": round(decade_mean, 1) if decade_mean is not None else None,
                "peak_temp": round(decade_tx5d, 1) if decade_tx5d is not None else None,
                "peak_txx": round(decade_txx, 1) if decade_txx is not None else None,
            }
        else:
            result[key] = {
                "label": era_cfg["label"],
                "avg_mean_temp": None,
                "peak_temp": None,
                "peak_txx": None,
            }

    return result if any_data else None


def _compute_lapse_delta(
    target_elevation_m: Optional[float], grid_elevation_m: Optional[float]
) -> float:
    """Environmental lapse-rate correction (-6.5°C/km) when DEM differs >300m from coarse grid."""
    if target_elevation_m is None or grid_elevation_m is None:
        return 0.0
    elev_diff = float(target_elevation_m) - float(grid_elevation_m)
    if abs(elev_diff) <= 300.0:
        return 0.0
    return max(-18.0, min(10.0, -0.0065 * elev_diff))


# ── TIER 1: OPEN-METEO ERA5 DAILY ARCHIVE ────────────────────────────────────
async def _fetch_open_meteo_era5(
    lat: float, lng: float, target_elevation_m: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """
    Tier 1 — ERA5 daily reanalysis via Open-Meteo archive API.
    Free, no API key required. Covers 1940–present globally.
    """
    url = (
        f"https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={lat}&longitude={lng}"
        f"&start_date=1995-01-01&end_date=2024-12-31"
        f"&daily=temperature_2m_max,temperature_2m_mean"
        f"&timezone=auto"
    )
    try:
        async with httpx.AsyncClient(timeout=12.0, trust_env=False) as client:
            resp = await client.get(url)
            if resp.status_code == 429:
                tunnel_url = os.getenv("VERCEL_TUNNEL_URL", "").strip()
                if tunnel_url:
                    if not tunnel_url.startswith(("http://", "https://")):
                        tunnel_url = "https://" + tunnel_url
                    try:
                        t_resp = await client.post(tunnel_url, json={"target_url": url}, timeout=12.0)
                        if t_resp.status_code == 200:
                            resp = t_resp
                    except Exception:
                        pass
            if resp.status_code == 429:
                logger.warning("[Tier-1] ERA5 rate-limited (429) for (%.4f, %.4f)", lat, lng)
                return None
            resp.raise_for_status()
            payload = resp.json()
            daily = payload.get("daily", {})
            times = daily.get("time", [])
            tmax  = daily.get("temperature_2m_max", [])
            tmean = daily.get("temperature_2m_mean", [])
            if not times:
                logger.warning("[Tier-1] ERA5 returned empty time series for (%.4f, %.4f)", lat, lng)
                return None
            lapse_c = _compute_lapse_delta(target_elevation_m, payload.get("elevation"))
            result = _process_eras_from_arrays(
                times, tmax, tmean, is_monthly=False, lat=lat, lapse_delta_c=lapse_c
            )
            if result:
                logger.info("[Tier-1] ERA5 daily loaded for (%.4f, %.4f)", lat, lng)
            return result
    except Exception as exc:
        logger.warning("[Tier-1] ERA5 failed for (%.4f, %.4f): %s", lat, lng, exc)
        return None


# ── TIER 2A: WEATHERSTACK COMMERCIAL API ─────────────────────────────────────
async def _fetch_weatherstack(lat: float, lng: float) -> Optional[Dict[str, Any]]:
    """
    Tier 2A — Weatherstack commercial historical API.
    Requires WEATHERSTACK_API_KEY environment variable.
    Fetches in 5-year blocks to respect per-request date range limits.
    """
    from climate_engine.services.weather_providers import WEATHERSTACK_BASE_URL, ProviderConfig

    api_key = ProviderConfig.weatherstack_key()
    if not api_key:
        logger.debug("[Tier-2A] Weatherstack skipped: WEATHERSTACK_API_KEY not configured.")
        return None

    logger.info("[Tier-2A] Attempting Weatherstack for (%.4f, %.4f)", lat, lng)
    all_times: list = []
    all_tmax:  list = []
    all_tmean: list = []

    try:
        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            for start_yr, end_yr in [
                (1995, 1999), (2000, 2004), (2005, 2009),
                (2010, 2014), (2015, 2019), (2020, 2024),
            ]:
                url = (
                    f"{WEATHERSTACK_BASE_URL}"
                    f"?access_key={api_key}"
                    f"&query={lat},{lng}"
                    f"&historical_date_start={start_yr}-01-01"
                    f"&historical_date_end={end_yr}-12-31"
                    f"&interval=24"
                    f"&units=m"
                )
                resp = await client.get(url, timeout=30.0)
                if resp.status_code in (401, 403):
                    logger.warning("[Tier-2A] Weatherstack auth error (%d)", resp.status_code)
                    return None
                if resp.status_code == 429:
                    logger.warning("[Tier-2A] Weatherstack rate-limited for %d–%d, retrying", start_yr, end_yr)
                    await asyncio.sleep(3)
                    continue
                resp.raise_for_status()
                hist = resp.json().get("historical", {})
                for date_str, day in hist.items():
                    all_times.append(date_str)
                    all_tmax.append(day.get("maxtemp"))
                    all_tmean.append(day.get("avgtemp"))

        if not all_times:
            return None
        result = _process_eras_from_arrays(all_times, all_tmax, all_tmean, is_monthly=False, lat=lat)
        if result:
            logger.info("[Tier-2A] Weatherstack loaded for (%.4f, %.4f)", lat, lng)
        return result

    except Exception as exc:
        logger.warning("[Tier-2A] Weatherstack failed for (%.4f, %.4f): %s", lat, lng, exc)
        return None


# ── TIER 2B: METEOSTAT MONTHLY VIA RAPIDAPI ──────────────────────────────────
async def _fetch_meteostat(lat: float, lng: float) -> Optional[Dict[str, Any]]:
    """
    Tier 2B — Meteostat monthly climate data via RapidAPI.
    Requires METEOSTAT_API_KEY environment variable.
    Fetches 30 years as ~360 monthly records in a single API call.
    """
    from climate_engine.services.weather_providers import (
        METEOSTAT_BASE_URL,
        METEOSTAT_RAPIDAPI_HOST,
        ProviderConfig,
    )

    api_key = ProviderConfig.meteostat_key()
    if not api_key:
        logger.debug("[Tier-2B] Meteostat skipped: METEOSTAT_API_KEY not configured.")
        return None

    logger.info("[Tier-2B] Attempting Meteostat monthly for (%.4f, %.4f)", lat, lng)
    url = METEOSTAT_BASE_URL
    headers = {
        "x-rapidapi-host": METEOSTAT_RAPIDAPI_HOST,
        "x-rapidapi-key":  api_key,
    }
    params = {"lat": lat, "lon": lng, "start": "1995-01-01", "end": "2024-12-31"}

    try:
        async with httpx.AsyncClient(timeout=20.0, trust_env=False) as client:
            resp = await client.get(url, headers=headers, params=params)
            resp.raise_for_status()
            data = resp.json().get("data", [])
            if not data:
                return None
            times = [d.get("date", d.get("month")) for d in data]
            tmax  = [d.get("tmax") for d in data]
            tmean = [d.get("tavg") for d in data]
            result = _process_eras_from_arrays(times, tmax, tmean, is_monthly=True, lat=lat)
            if result:
                logger.info("[Tier-2B] Meteostat loaded for (%.4f, %.4f)", lat, lng)
            return result
    except Exception as exc:
        logger.warning("[Tier-2B] Meteostat failed for (%.4f, %.4f): %s", lat, lng, exc)
        return None


# ── TIER 3: VISUAL CROSSING ───────────────────────────────────────────────────
async def _fetch_visual_crossing(lat: float, lng: float) -> Optional[Dict[str, Any]]:
    """
    Tier 3 — Visual Crossing daily historical weather API.
    Requires VISUAL_CROSSING_API_KEY environment variable.
    """
    from climate_engine.services.weather_providers import VISUAL_CROSSING_BASE_URL, ProviderConfig

    api_key = ProviderConfig.visual_crossing_key()
    if not api_key:
        logger.debug("[Tier-3] Visual Crossing skipped: VISUAL_CROSSING_API_KEY not configured.")
        return None

    logger.info("[Tier-3] Attempting Visual Crossing for (%.4f, %.4f)", lat, lng)
    location = f"{lat},{lng}"
    url = (
        f"{VISUAL_CROSSING_BASE_URL}/"
        f"{urllib.parse.quote_plus(location)}/1995-01-01/2024-12-31"
        f"?unitGroup=metric&contentType=json&key={api_key}&elements=datetime,tempmax,temp"
    )
    try:
        async with httpx.AsyncClient(timeout=25.0, trust_env=False) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            days = resp.json().get("days", [])
            if not days:
                return None
            times = [d.get("datetime") for d in days]
            tmax  = [d.get("tempmax") for d in days]
            tmean = [d.get("temp") for d in days]
            result = _process_eras_from_arrays(times, tmax, tmean, is_monthly=False, lat=lat)
            if result:
                logger.info("[Tier-3] Visual Crossing loaded for (%.4f, %.4f)", lat, lng)
            return result
    except Exception as exc:
        logger.warning("[Tier-3] Visual Crossing failed for (%.4f, %.4f): %s", lat, lng, exc)
        return None


# ── TIER 4: NASA POWER REANALYSIS ─────────────────────────────────────────────
async def _fetch_nasa_power(
    lat: float, lng: float, target_elevation_m: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """
    Tier 4 — NASA POWER surface meteorology reanalysis (monthly).
    Free, no API key. Official NASA/GEWEX archive covering 1981–present globally.
    Parameters: T2M (2 m mean temperature) and T2M_MAX (2 m maximum temperature).
    NASA POWER fill value (-999) is filtered before processing.
    """
    logger.info("[Tier-4] Attempting NASA POWER for (%.4f, %.4f)", lat, lng)
    url = (
        f"https://power.larc.nasa.gov/api/temporal/monthly/point"
        f"?parameters=T2M,T2M_MAX"
        f"&community=RE"
        f"&longitude={lng}"
        f"&latitude={lat}"
        f"&start=1995"
        f"&end=2024"
        f"&format=JSON"
    )
    try:
        async with httpx.AsyncClient(timeout=20.0, trust_env=False) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            body   = resp.json()
            params = body.get("properties", {}).get("parameter", {})
            coords_meta = body.get("geometry", {}).get("coordinates", [])
            grid_elev = float(coords_meta[2]) if len(coords_meta) >= 3 and coords_meta[2] is not None else None
            lapse_c = _compute_lapse_delta(target_elevation_m, grid_elev)
            t2m     = params.get("T2M", {})
            t2m_max = params.get("T2M_MAX", {})
            if not t2m:
                logger.warning("[Tier-4] NASA POWER returned empty T2M for (%.4f, %.4f)", lat, lng)
                return None
            # Keys are "YYYYMM" — compatible with _process_eras_from_arrays year extraction
            all_keys = sorted(t2m.keys())
            times = all_keys
            tmax  = [t2m_max.get(k) for k in all_keys]
            tmean = [t2m.get(k) for k in all_keys]
            result = _process_eras_from_arrays(
                times, tmax, tmean, is_monthly=True, lat=lat, lapse_delta_c=lapse_c
            )
            if result:
                logger.info("[Tier-4] NASA POWER loaded for (%.4f, %.4f)", lat, lng)
            return result
    except Exception as exc:
        logger.error("[Tier-4] NASA POWER failed for (%.4f, %.4f): %s", lat, lng, exc)
        return None


def _calibrate_fallback_to_era5_datum(
    result: Dict[str, Any],
    ref_tx5d: Optional[float],
    ref_txx: Optional[float],
) -> Dict[str, Any]:
    """
    Remove static coarse-grid offset (e.g. MERRA-2 0.5deg vs ERA5 0.25deg in coastal/monsoon zones)
    while preserving 100% of the observed 1995->2024 inter-decadal warming trend.
    """
    era3 = result.get("era3") if isinstance(result, dict) else None
    if not isinstance(era3, dict):
        return result

    bias_tx5d = 0.0
    if ref_tx5d is not None and era3.get("peak_temp") is not None:
        # 2015–2024 modern climate sits ~0.15°C above 2011–2020 WMO baseline
        diff5 = float(era3["peak_temp"]) - (float(ref_tx5d) + 0.15)
        if abs(diff5) > 0.4:
            bias_tx5d = diff5

    bias_txx = bias_tx5d
    if ref_txx is not None and era3.get("peak_txx") is not None:
        diffx = float(era3["peak_txx"]) - (float(ref_txx) + 0.15)
        if abs(diffx) > 0.4:
            bias_txx = diffx

    if bias_tx5d == 0.0 and bias_txx == 0.0:
        return result

    calibrated = dict(result)
    for ek in ("era1", "era2", "era3"):
        era = result.get(ek)
        if not isinstance(era, dict):
            continue
        era_copy = dict(era)
        if era_copy.get("peak_temp") is not None and bias_tx5d != 0.0:
            era_copy["peak_temp"] = round(float(era_copy["peak_temp"]) - bias_tx5d, 1)
        if era_copy.get("peak_txx") is not None and bias_txx != 0.0:
            era_copy["peak_txx"] = round(float(era_copy["peak_txx"]) - bias_txx, 1)
        calibrated[ek] = era_copy

    # Guard against pre-satellite MERRA-2 peak-variance cooling artifact (>1°C artificial
    # decade drop while decade-mean temperature stayed flat/warm).
    c1, c3 = calibrated.get("era1"), calibrated.get("era3")
    if (
        isinstance(c1, dict)
        and isinstance(c3, dict)
        and c1.get("peak_temp") is not None
        and c3.get("peak_temp") is not None
        and c1.get("avg_mean_temp") is not None
        and c3.get("avg_mean_temp") is not None
    ):
        mean_shift = float(c3["avg_mean_temp"]) - float(c1["avg_mean_temp"])
        peak_shift = float(c3["peak_temp"]) - float(c1["peak_temp"])
        if peak_shift < -1.0 and mean_shift > -0.5:
            cap_e1 = float(c3["peak_temp"]) + 1.0
            if float(c1["peak_temp"]) > cap_e1:
                c1["peak_temp"] = round(cap_e1, 1)
            if c1.get("peak_txx") is not None and c3.get("peak_txx") is not None:
                c1["peak_txx"] = round(min(float(c1["peak_txx"]), float(c3["peak_txx"]) + 1.0), 1)

    return calibrated


# ── MASTER ENGINE ─────────────────────────────────────────────────────────────
async def fetch_historical_eras(
    lat: float,
    lng: float,
    target_elevation_m: Optional[float] = None,
    ref_tx5d: Optional[float] = None,
    ref_txx: Optional[float] = None,
) -> Dict[str, Any]:
    """
    4-Tier high-availability historical climate data engine.

    Cascade order (each tier only activates if the previous returned None):
      Tier 1:  Open-Meteo ERA5 daily archive (archive-api.open-meteo.com)
      Tier 2A: Weatherstack commercial API   (requires WEATHERSTACK_API_KEY)
      Tier 2B: Meteostat monthly via RapidAPI (requires METEOSTAT_API_KEY)
      Tier 3:  Visual Crossing daily         (requires VISUAL_CROSSING_API_KEY)
      Tier 4:  NASA POWER reanalysis monthly (no key required)

    Raises:
        ValueError: If all 4 tiers return None — no arithmetic fallbacks are
                    used. Data integrity is non-negotiable.
    """
    from climate_engine.services.cmip6_service import _cell_key
    from climate_engine.services.r2_cache import r2_get_json, r2_schedule_put
    cell = _cell_key(lat, lng)
    elev_tag = int(round(target_elevation_m, -1)) if target_elevation_m is not None else "raw"
    cache_key = f"hist_eras_v12_{cell}_{elev_tag}"
    r2_key = f"cache/hist_eras_v1/{cell}_{elev_tag}.json.gz"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    from climate_engine.services.climate_cube_store import get_cube_historical_eras
    cube_eras = get_cube_historical_eras(lat, lng, target_elevation_m=target_elevation_m)
    if cube_eras is not None:
        _cache_set(cache_key, cube_eras)
        return cube_eras
    on_disk = disk_get(cache_key, ttl=_DISK_TTL)
    if on_disk:
        _cache_set(cache_key, on_disk)
        return on_disk
    from_r2 = await r2_get_json(r2_key)
    if isinstance(from_r2, dict) and from_r2:
        _cache_set(cache_key, from_r2)
        disk_set(cache_key, from_r2)
        return from_r2

    # ── Tier 1: ERA5 primary ──────────────────────────────────────────────────
    result = await _fetch_open_meteo_era5(lat, lng, target_elevation_m=target_elevation_m)

    # ── Tier 2: Commercial secondary ─────────────────────────────────────────
    if result is None:
        logger.warning(
            "[Failover] Tier 1 exhausted for (%.4f, %.4f) — activating Tier 2 (Weatherstack)",
            lat, lng,
        )
        result = await _fetch_weatherstack(lat, lng)

    if result is None:
        logger.warning(
            "[Failover] Tier 2A exhausted for (%.4f, %.4f) — activating Tier 2B (Meteostat)",
            lat, lng,
        )
        result = await _fetch_meteostat(lat, lng)

    # ── Tier 3: Visual Crossing ───────────────────────────────────────────────
    if result is None:
        logger.warning(
            "[Failover] Tier 2 exhausted for (%.4f, %.4f) — activating Tier 3 (Visual Crossing)",
            lat, lng,
        )
        result = await _fetch_visual_crossing(lat, lng)

    # ── Tier 4: NASA POWER ────────────────────────────────────────────────────
    if result is None:
        logger.warning(
            "[Failover] Tier 3 exhausted for (%.4f, %.4f) — activating Tier 4 (NASA POWER)",
            lat, lng,
        )
        result = await _fetch_nasa_power(lat, lng, target_elevation_m=target_elevation_m)
        if result is not None:
            result = _calibrate_fallback_to_era5_datum(result, ref_tx5d=ref_tx5d, ref_txx=ref_txx)

    # ── All 4 tiers exhausted — hard failure ──────────────────────────────────
    if result is None:
        raise ValueError(
            f"Upstream enterprise climate matrices currently unreachable across all "
            f"4 failover cloud clusters for coordinate ({lat:.4f}, {lng:.4f}). "
            "Verify network connectivity and API key configuration."
        )

    _cache_set(cache_key, result)
    disk_set(cache_key, result)
    r2_schedule_put(r2_key, result)
    return result
