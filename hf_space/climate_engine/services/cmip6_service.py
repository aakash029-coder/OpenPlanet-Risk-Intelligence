"""
climate_engine/services/cmip6_service.py
100% Real Data — Open-Meteo ERA5 + CMIP6 APIs + NASA POWER reanalysis.

Baseline pipeline (2-tier):
  Tier 1: ERA5 daily via archive-api.open-meteo.com (WMO 2011–2020 reference decade)
  Tier 2: NASA POWER daily reanalysis (power.larc.nasa.gov) — no arithmetic fallbacks.

Projection pipeline:
  Primary: Open-Meteo CMIP6 multi-model ensemble (MRI-AGCM3-2-S + MPI-ESM1-2-XR)
  If all models fail, raises ValueError — no invented trend extrapolations.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import threading
import time
from collections import OrderedDict
from typing import Dict, List, Optional

import httpx

from climate_engine.api.errors import ScientificDataUnavailableError, UpstreamRateLimitError
from climate_engine.services.disk_cache import disk_get, disk_set
from climate_engine.services.r2_cache import r2_get_json, r2_schedule_put
from climate_engine.settings import settings

logger = logging.getLogger(__name__)

# WMO reference decade used everywhere for the ERA5 baseline climatology.
ERA5_BASELINE_START = "2011-01-01"
ERA5_BASELINE_END = "2020-12-31"
# Disk-cache TTL for heavy upstream payloads (30 days). On HF free tier this makes
# the warm path a zero-API-call read that survives cold starts.
_DISK_TTL = 86400 * 30

# All ERA5 daily variables the engine needs, fetched in ONE archive call and
# shared by the baseline, Köppen, humidity-P95 and wet-bulb computations.
ERA5_BUNDLE_VARS = [
    "temperature_2m_max",
    "temperature_2m_mean",
    "precipitation_sum",
    "relative_humidity_2m_mean",
    "dew_point_2m_mean",
    "wet_bulb_temperature_2m_max",
]

# ── Optional Edge Proxy Tunnel ──────────────────────────────────────────────
VERCEL_TUNNEL_URL = settings.VERCEL_TUNNEL_URL or getattr(settings, "PROXY_TUNNEL_URL", "")

HEADERS = {
    "User-Agent": "OpenPlanet-Risk-Engine/2.0 (Academic Research)",
    "Accept": "application/json",
}

# ── Cache — 30-day TTL on 0.25° Open-Meteo grid cells, hard size cap ───
_CACHE_TTL = 86400 * 30
_CACHE_MAX  = 20_000   # (cell, model, scenario, period) tuples


def _cell_key(lat: float, lng: float) -> str:
    """Snap coordinates to the nearest 0.25° ERA5/CMIP6 grid cell."""
    return f"{round(lat * 4) / 4:.2f}_{round(lng * 4) / 4:.2f}"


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


_CACHE = _BoundedCache(maxsize=_CACHE_MAX, ttl=_CACHE_TTL)
_IN_FLIGHT_TASKS: dict[str, asyncio.Task] = {}
_ERA5_FAIL_CACHE: dict[str, tuple[float, str]] = {}
_CMIP6_LAST_WAS_429: dict[str, bool] = {}
_ERA5_FAIL_TTL = 45.0
_CMIP6_FAIL_CACHE: dict[str, float] = {}
_CMIP6_FAIL_TTL = 45.0
_CMIP6_FAIL_TTL_429 = 45.0
_UPSTREAM_SEMS: dict[int, asyncio.Semaphore] = {}


def _cmip6_fail_ttl_for_key(key: str) -> float:
    return _CMIP6_FAIL_TTL_429 if _CMIP6_LAST_WAS_429.get(key) else _CMIP6_FAIL_TTL


def _bundle_was_rate_limited(lat: float, lng: float, models: List[str]) -> bool:
    """Return True if any missing model in `models` hit HTTP 429 within the 45s window."""
    cell = _cell_key(lat, lng)
    now_ts = time.time()
    for m in models:
        mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
        if not _CMIP6_LAST_WAS_429.get(mk):
            continue
        ts = _CMIP6_FAIL_CACHE.get(mk)
        if ts is not None and (now_ts - ts) < _CMIP6_FAIL_TTL_429:
            return True
    return False


def _get_upstream_sem() -> asyncio.Semaphore:
    """Return a per-event-loop Semaphore(2) capping concurrent Open-Meteo requests."""
    loop = asyncio.get_running_loop()
    lid = id(loop)
    sem = _UPSTREAM_SEMS.get(lid)
    if sem is None:
        if len(_UPSTREAM_SEMS) > 32:
            _UPSTREAM_SEMS.clear()
        sem = asyncio.Semaphore(2)
        _UPSTREAM_SEMS[lid] = sem
    return sem


async def _coalesce_async(flight_key: str, coro_fn):
    """Deduplicate concurrent async calls with the same key into a single shared task."""
    existing = _IN_FLIGHT_TASKS.get(flight_key)
    if existing is not None and not existing.done():
        return await asyncio.shield(existing)
    task = asyncio.create_task(coro_fn())
    _IN_FLIGHT_TASKS[flight_key] = task
    try:
        return await asyncio.shield(task)
    finally:
        if _IN_FLIGHT_TASKS.get(flight_key) is task:
            _IN_FLIGHT_TASKS.pop(flight_key, None)


class HorizonUnavailable(Exception):
    """
    Raised when a projection year exceeds the validated CMIP6 data horizon (2050).
    OpenPlanet projections are strictly capped at 2050. Beyond this horizon,
    no peer-reviewed CMIP6 output is available via the Open-Meteo ensemble.
    Use IPCC AR6 WG1 published regional warming deltas for indicative 2075/2100 ranges.
    """


PROJECTION_HORIZON_YEAR = 2050  # Hard scientific cap — Open-Meteo CMIP6 ends here


def _cache_get(key: str):
    return _CACHE.get(key)


def _cache_set(key: str, data):
    _CACHE.set(key, data)


def _percentile(data: List[float], p: float) -> float:
    """Pure Python percentile — no numpy dependency."""
    if not data:
        raise ValueError("Empty data for percentile calculation.")
    s = sorted(data)
    k = (len(s) - 1) * (p / 100.0)
    f, c = math.floor(k), math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] * (c - k) + s[c] * (k - f)


def _rolling_max_mean(temps: List[float], window: int = 5) -> float:
    """
    Hottest N-day mean over a *date-ordered* daily series. NOTE: callers must
    pass chronologically-ordered values — sorting beforehand breaks the
    'consecutive days' definition. Retained for the per-year Tx5d helper below.
    """
    if len(temps) < window:
        return max(temps) if temps else 0.0
    return max(
        sum(temps[i : i + window]) / window
        for i in range(len(temps) - window + 1)
    )


def _climate_year(date_str: str, lat: float = 0.0) -> str:
    """
    Group dates by meteorological warm-season year:
      - Northern Hemisphere / Tropics (lat >= 0): calendar year (Jan–Dec).
      - Southern Hemisphere (lat < 0): Jul–Jun hydrologic/summer year so
        austral summer (Dec YYYY + Jan–Feb YYYY+1) stays contiguous.
    """
    yr = int(date_str[:4])
    if lat < 0.0 and len(date_str) >= 7:
        mo = int(date_str[5:7])
        if mo >= 7:
            return str(yr + 1)
    return str(yr)


def _group_tmax_by_season_year(
    times: List[str], tmax: List[Optional[float]], lat: float = 0.0
) -> "OrderedDict[str, List[float]]":
    by_year: "OrderedDict[str, List[float]]" = OrderedDict()
    for t, v in zip(times, tmax):
        if not t or v is None:
            continue
        by_year.setdefault(_climate_year(t, lat), []).append(float(v))
    # Exclude partial boundary season-years (< 200 days) when complete years exist
    # (prevents half-year SH slices lacking Jan-Feb from diluting annual extremes).
    if len(by_year) > 1:
        full_years = OrderedDict((y, vals) for y, vals in by_year.items() if len(vals) >= 200)
        if full_years:
            return full_years
    return by_year


def _annual_tx5d_values(
    times: List[str], tmax: List[Optional[float]], lat: float = 0.0
) -> List[float]:
    """
    WMO Tx5d per season-year = annual maximum of the 5-CONSECUTIVE-day mean of
    daily Tmax. Uses July–June grouping in the Southern Hemisphere so DJF stays contiguous.
    """
    by_year = _group_tmax_by_season_year(times, tmax, lat=lat)
    out: List[float] = []
    for _yr, vals in by_year.items():
        if len(vals) >= 5:
            out.append(_rolling_max_mean(vals, 5))
    return out


def _annual_txx_values(
    times: List[str], tmax: List[Optional[float]], lat: float = 0.0
) -> List[float]:
    """
    ETCCDI TXx per season-year = annual maximum of daily maximum temperature.
    Represents the true hottest day of the year (not a 5-day average or summer mean).
    """
    by_year = _group_tmax_by_season_year(times, tmax, lat=lat)
    return [max(vals) for vals in by_year.values() if vals]


def _tx5d_normal(
    times: List[str], tmax: List[Optional[float]], lat: float = 0.0
) -> Optional[float]:
    """Decadal Tx5d 'normal' = mean of the per-year annual Tx5d maxima."""
    vals = _annual_tx5d_values(times, tmax, lat=lat)
    if not vals:
        return None
    return sum(vals) / len(vals)


def _txx_normal(
    times: List[str], tmax: List[Optional[float]], lat: float = 0.0
) -> Optional[float]:
    """Decadal TXx 'normal' = mean of the per-year annual maximum daily Tmax."""
    vals = _annual_txx_values(times, tmax, lat=lat)
    if not vals:
        return None
    return sum(vals) / len(vals)


def _window_stats(daily: dict, p95_threshold: float, lat: float = 0.0) -> Optional[dict]:
    """
    Compute {txx_c, tx5d_c, hw_days, mean_temp_c} over a daily window using:
      - true annual single-day max TXx (_txx_normal)
      - consecutive 5-day max Tx5d (_tx5d_normal)
      - the supplied P95 heat threshold for heatwave days
    Used identically for the CMIP6 baseline and future windows so model bias cancels.
    """
    times = daily.get("time", [])
    tmax_raw = daily.get("temperature_2m_max", [])
    tmean_raw = daily.get("temperature_2m_mean", [])
    if not times or not tmax_raw:
        return None

    pairs = [(t, v) for t, v in zip(times, tmax_raw) if t and v is not None]
    if not pairs:
        return None
    times_c = [t for t, _ in pairs]
    tmax_c = [v for _, v in pairs]

    tx5d = _tx5d_normal(times_c, tmax_c, lat=lat)
    txx = _txx_normal(times_c, tmax_c, lat=lat)
    if tx5d is None or txx is None:
        return None

    years = {t[:4] for t in times_c}
    hw_total = sum(1 for v in tmax_c if v > p95_threshold)
    hw_days = hw_total / max(1, len(years))

    tmean_clean = [v for v in tmean_raw if v is not None]
    mean_temp = sum(tmean_clean) / len(tmean_clean) if tmean_clean else None
    if mean_temp is None:
        return None

    return {
        "txx_c": round(txx, 2),
        "tx5d_c": round(tx5d, 2),
        "hw_days": round(hw_days, 1),
        "mean_temp_c": round(mean_temp, 2),
        "n_days": len(tmax_c),
    }


# ── SSP → 7-model HighResMIP ensemble mapping ──────────────────────────────
# All 7 free CMIP6 HighResMIP models on Open-Meteo's Climate API.
# Quorum requires >= 5 of 7 valid models; < 5 raises ScientificDataUnavailableError.
CMIP6_ALL_MODELS: List[str] = [
    "CMCC_CM2_VHR4",
    "FGOALS_f3_H",
    "HiRAM_SIT_HR",
    "MRI_AGCM3_2_S",
    "EC_Earth3P_HR",
    "MPI_ESM1_2_XR",
    "NICAM16_8S",
]
CMIP6_MIN_QUORUM = 5
CMIP6_SPREAD_METHOD = "cmip6_highresmip_intermodel_p10_p90"

CMIP6_MODELS_BY_SSP = {
    "ssp245": list(CMIP6_ALL_MODELS),
    "ssp585": list(CMIP6_ALL_MODELS),
    "ssp126": list(CMIP6_ALL_MODELS),
    "ssp370": list(CMIP6_ALL_MODELS),
}


def _linear_percentile(vals: List[float], pct: float) -> float:
    """Linearly interpolated percentile (matching numpy.percentile default)."""
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    if len(s) == 1:
        return s[0]
    rank = (max(0.0, min(100.0, pct)) / 100.0) * (len(s) - 1)
    lo = int(math.floor(rank))
    hi = min(len(s) - 1, lo + 1)
    frac = rank - lo
    return s[lo] + frac * (s[hi] - s[lo])

SSP_PARAM_MAP = {
    "ssp245": "ssp245",
    "ssp585": "ssp585",
    "ssp126": "ssp126",
    "ssp370": "ssp370",
    "SSP2-4.5": "ssp245",
    "SSP5-8.5": "ssp585",
    "SSP1-2.6": "ssp126",
    "SSP3-7.0": "ssp370",
}


async def _tunnel_get(
    url: str,
    client: httpx.AsyncClient,
    timeout: float = 45.0,
    max_attempts: int = 3,
) -> dict:
    """
    Fetch a remote URL with retry + exponential backoff.

    Two execution modes — selected automatically at runtime:
      TUNNEL mode  (VERCEL_TUNNEL_URL is set): POSTs the target URL to the
                   Vercel edge proxy, which forwards the GET request server-side.
                   Required when the engine is hosted on Vercel to avoid CORS
                   restrictions and client-IP rate limits on Open-Meteo.
      DIRECT mode  (VERCEL_TUNNEL_URL is not set): Calls Open-Meteo APIs directly
                   via HTTP GET. Used in local and Docker deployments where no
                   client-side CORS restriction exists.
    """
    use_tunnel = bool(VERCEL_TUNNEL_URL)
    last_exc: Optional[Exception] = None

    if use_tunnel:
        safe_tunnel_url = VERCEL_TUNNEL_URL
        if not safe_tunnel_url.startswith("http://") and not safe_tunnel_url.startswith("https://"):
            safe_tunnel_url = "https://" + safe_tunnel_url

    for attempt in range(1, max_attempts + 1):
        try:
            if use_tunnel:
                resp = await client.post(
                    safe_tunnel_url,
                    json={"target_url": url},
                    timeout=min(timeout, 25.0),
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    logger.warning(
                        "Tunnel %s returned %d (attempt %d) — falling back to direct GET",
                        safe_tunnel_url, resp.status_code, attempt,
                    )
                    resp = await client.get(url, timeout=timeout)
            else:
                resp = await client.get(url, timeout=timeout)

            if resp.status_code == 429:
                # Respect Retry-After header when provided, else exponential backoff with jitter
                if attempt >= max_attempts:
                    last_exc = ValueError("HTTP 429 Too Many Requests")
                    continue
                retry_after_raw = resp.headers.get("Retry-After")
                jitter = random.uniform(0.1, 0.55)
                try:
                    base_wait = float(retry_after_raw) if retry_after_raw else 1.2 * (2 ** (attempt - 1))
                except ValueError:
                    base_wait = 1.2 * (2 ** (attempt - 1))
                wait = min(10.0, base_wait + jitter)
                logger.warning("API 429 (attempt %d/%d), waiting %.1fs", attempt, max_attempts, wait)
                await asyncio.sleep(wait)
                continue

            resp.raise_for_status()
            data = resp.json()

            if use_tunnel and isinstance(data, dict) and "error" in data:
                # Tunnel edge error — retry directly once before raising
                resp2 = await client.get(url, timeout=timeout)
                resp2.raise_for_status()
                return resp2.json()

            return data

        except Exception as exc:
            last_exc = exc
            if use_tunnel:
                try:
                    resp_direct = await client.get(url, timeout=timeout)
                    if resp_direct.status_code != 429:
                        resp_direct.raise_for_status()
                        return resp_direct.json()
                except Exception as direct_exc:
                    last_exc = direct_exc
            if attempt < max_attempts:
                wait = min(4.0, 1.5 * attempt)
                logger.warning(
                    "Fetch attempt %d/%d failed (%s mode): %s — retrying in %.1fs",
                    attempt, max_attempts, "tunnel" if use_tunnel else "direct", last_exc, wait,
                )
                await asyncio.sleep(wait)

    raise ValueError(
        f"All {max_attempts} fetch attempts failed "
        f"({'tunnel' if use_tunnel else 'direct'} mode). Last error: {last_exc}"
    )


async def _fetch_era5_daily(
    lat: float,
    lng: float,
    start_date: str,
    end_date: str,
    variables: List[str],
    client: httpx.AsyncClient,
) -> dict:
    """Fetch ERA5 reanalysis via Vercel Tunnel."""
    vars_str = ",".join(variables)
    url = (
        f"https://archive-api.open-meteo.com/v1/archive"
        f"?latitude={lat}&longitude={lng}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&daily={vars_str}"
        f"&timezone=auto"
    )

    data = await _tunnel_get(url, client, timeout=15.0, max_attempts=2)

    if "daily" not in data:
        raise ValueError(f"ERA5 API returned no daily data for {lat},{lng}")

    daily = data["daily"]
    if "elevation" in data and data["elevation"] is not None:
        daily["_grid_elevation_m"] = float(data["elevation"])
    return daily


async def fetch_era5_bundle(lat: float, lng: float) -> dict:
    """
    Fetch ALL ERA5 daily variables for the 2011–2020 baseline decade in a single
    archive-api call, memory- and disk-cached. This is the engine's one ERA5
    request per location; the baseline, Köppen, humidity-P95 and wet-bulb paths
    all read from it instead of issuing their own calls — critical for staying
    under the Open-Meteo rate limit on Hugging Face's shared free-tier IP.
    """
    cell = _cell_key(lat, lng)
    key = f"era5_bundle_{cell}_{ERA5_BASELINE_START}_{ERA5_BASELINE_END}"
    r2_key = f"cache/era5_v1/{cell}.json.gz"
    cached = _cache_get(key)
    if cached is not None:
        return cached
    on_disk = disk_get(key, ttl=_DISK_TTL)
    if on_disk is not None:
        _cache_set(key, on_disk)
        return on_disk

    fail_entry = _ERA5_FAIL_CACHE.get(key)
    if fail_entry is not None:
        fail_ts, fail_msg = fail_entry
        if (time.time() - fail_ts) < _ERA5_FAIL_TTL:
            raise ValueError(fail_msg)
        _ERA5_FAIL_CACHE.pop(key, None)

    async def _do_fetch() -> dict:
        # Check optional rebuild-proof R2 cache before touching Open-Meteo
        from_r2 = await r2_get_json(r2_key)
        if isinstance(from_r2, dict) and from_r2.get("temperature_2m_max"):
            _ERA5_FAIL_CACHE.pop(key, None)
            _cache_set(key, from_r2)
            disk_set(key, from_r2)
            return from_r2

        try:
            async with _get_upstream_sem():
                async with httpx.AsyncClient(headers=HEADERS, trust_env=False) as client:
                    daily = await _fetch_era5_daily(
                        lat, lng, ERA5_BASELINE_START, ERA5_BASELINE_END, ERA5_BUNDLE_VARS, client
                    )
            if not daily.get("temperature_2m_max"):
                raise ValueError(f"ERA5 bundle returned no Tmax for ({lat:.2f}, {lng:.2f})")
            _ERA5_FAIL_CACHE.pop(key, None)
            _cache_set(key, daily)
            disk_set(key, daily)
            r2_schedule_put(r2_key, daily)
            return daily
        except Exception as exc:
            _ERA5_FAIL_CACHE[key] = (time.time(), str(exc))
            raise

    return await _coalesce_async(f"flight:{key}", _do_fetch)


async def _fetch_cmip6_model(
    lat: float,
    lng: float,
    model: str,
    start_date: str,
    end_date: str,
    client: httpx.AsyncClient,
) -> Optional[dict]:
    """Fetch single CMIP6 model via Vercel Tunnel."""
    url = (
        f"https://climate-api.open-meteo.com/v1/climate"
        f"?latitude={lat}&longitude={lng}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&models={model}"
        f"&daily=temperature_2m_max,temperature_2m_min,temperature_2m_mean"
        f"&timezone=auto"
    )
    try:
        data = await _tunnel_get(url, client, timeout=60.0, max_attempts=2)
        if "daily" not in data:
            logger.warning("CMIP6 %s: no daily data", model)
            return None
        return data["daily"]
    except Exception as e:
        logger.warning("CMIP6 model %s failed: %s", model, e)
        return None


# Full CMIP6 series per model, fetched ONCE per (lat,lng,model) and sliced for the
# baseline window, every projection horizon, and the wet-bulb profile. This keeps
# the engine to 2 CMIP6 requests per city (one per model) instead of ~8, so the
# live site stays fast and well under the free-tier rate limit.
CMIP6_FULL_START = "2011-01-01"
CMIP6_FULL_END = "2050-12-31"


# ── Browser-Direct Open-Meteo Fallback (Write-Through Cache) ───────────────
_ERA5_MIN_DAYS = 3000
_CMIP6_MIN_DAYS = 10000


def build_open_meteo_urls(lat: float, lng: float) -> dict[str, str]:
    """Return canonical HTTPS Open-Meteo URLs for browser-direct fallback fetches."""
    lat_r = round(float(lat), 4)
    lng_r = round(float(lng), 4)
    models_csv = ",".join(CMIP6_ALL_MODELS)
    era5_vars_csv = ",".join(ERA5_BUNDLE_VARS)
    return {
        "cmip6_url": (
            f"https://climate-api.open-meteo.com/v1/climate"
            f"?latitude={lat_r}&longitude={lng_r}"
            f"&start_date={CMIP6_FULL_START}&end_date={CMIP6_FULL_END}"
            f"&models={models_csv}"
            f"&daily=temperature_2m_max,temperature_2m_mean,dew_point_2m_mean"
            f"&timezone=auto"
        ),
        "era5_url": (
            f"https://archive-api.open-meteo.com/v1/archive"
            f"?latitude={lat_r}&longitude={lng_r}"
            f"&start_date={ERA5_BASELINE_START}&end_date={ERA5_BASELINE_END}"
            f"&daily={era5_vars_csv}"
            f"&timezone=auto"
        ),
    }


def get_missing_open_meteo_urls(
    lat: float, lng: float, models: Optional[List[str]] = None
) -> dict[str, str]:
    """Return only the Open-Meteo URL(s) missing from local memory/disk caches."""
    cell = _cell_key(lat, lng)
    urls = build_open_meteo_urls(lat, lng)
    missing: dict[str, str] = {}

    era5_key = f"era5_bundle_{cell}_{ERA5_BASELINE_START}_{ERA5_BASELINE_END}"
    if _cache_get(era5_key) is None and disk_get(era5_key, ttl=_DISK_TTL) is None:
        missing["era5_url"] = urls["era5_url"]

    req_models = models or CMIP6_ALL_MODELS
    quorum = min(len(req_models), CMIP6_MIN_QUORUM) if len(req_models) >= CMIP6_MIN_QUORUM else len(req_models)
    warm_models = 0
    for m in req_models:
        mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
        if _cache_get(mk) is not None or disk_get(mk, ttl=_DISK_TTL) is not None:
            warm_models += 1
    if warm_models < quorum:
        missing["cmip6_url"] = urls["cmip6_url"]

    return missing if missing else urls


def _validate_numeric_series(
    values: object,
    *,
    min_val: float,
    max_val: float,
    min_finite: int,
    label: str,
) -> int:
    if not isinstance(values, list) or not values:
        raise ValueError(f"Client climate payload '{label}' must be a non-empty list.")
    finite_count = 0
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"Client climate payload '{label}' contains non-numeric value.")
        fv = float(v)
        if not math.isfinite(fv) or fv < min_val or fv > max_val:
            raise ValueError(
                f"Client climate payload '{label}' contains out-of-range value {fv} "
                f"(expected [{min_val}, {max_val}])."
            )
        finite_count += 1
    if finite_count < min_finite:
        raise ValueError(
            f"Client climate payload '{label}' has too few valid values "
            f"({finite_count} < {min_finite})."
        )
    return finite_count


def _extract_daily_dict(raw: object, label: str) -> tuple[dict, Optional[float]]:
    if not isinstance(raw, dict):
        raise ValueError(f"Client climate payload '{label}' must be a JSON object.")
    elev: Optional[float] = None
    if isinstance(raw.get("daily"), dict):
        daily = dict(raw["daily"])
        raw_elev = raw.get("elevation")
        if not isinstance(raw_elev, bool) and isinstance(raw_elev, (int, float)) and math.isfinite(float(raw_elev)):
            elev = float(raw_elev)
    else:
        daily = dict(raw)
    times = daily.get("time")
    if not isinstance(times, list) or not times or not isinstance(times[0], str):
        raise ValueError(f"Client climate payload '{label}' is missing a valid daily.time array.")
    return daily, elev


def ingest_client_climate_payload(lat: float, lng: float, payload: dict) -> dict:
    """Validate and write-through browser-fetched Open-Meteo payloads into local + R2 caches.

    Stores data under the exact same cache keys used by server-side Open-Meteo fetches:
      - ERA5:  `cache/era5_v1/{cell}.json.gz`
      - CMIP6: `cache/cmip6_v2_7model/{cell}.json.gz`

    Raises ValueError on malformed, out-of-range, or below-quorum (<5/7) payloads.
    """
    if not isinstance(payload, dict):
        raise ValueError("client_climate_payload must be a JSON object.")
    raw_era5 = payload.get("era5")
    raw_cmip6 = payload.get("cmip6")
    if raw_era5 is None and raw_cmip6 is None:
        raise ValueError("client_climate_payload must include at least one of 'cmip6' or 'era5'.")

    cell = _cell_key(lat, lng)
    era5_cached = False
    cmip6_models_cached = 0

    if raw_era5 is not None:
        era5_daily, elev = _extract_daily_dict(raw_era5, "era5")
        if len(era5_daily["time"]) < _ERA5_MIN_DAYS:
            raise ValueError(
                f"Client ERA5 payload has too few days ({len(era5_daily['time'])} < {_ERA5_MIN_DAYS})."
            )
        _validate_numeric_series(
            era5_daily.get("temperature_2m_max"),
            min_val=-90.0,
            max_val=65.0,
            min_finite=_ERA5_MIN_DAYS,
            label="era5.temperature_2m_max",
        )
        for opt_var, lo, hi in (
            ("temperature_2m_mean", -90.0, 65.0),
            ("dew_point_2m_mean", -95.0, 50.0),
            ("wet_bulb_temperature_2m_max", -90.0, 55.0),
            ("relative_humidity_2m_mean", 0.0, 100.0),
            ("precipitation_sum", 0.0, 2000.0),
        ):
            if era5_daily.get(opt_var) is not None:
                _validate_numeric_series(
                    era5_daily[opt_var],
                    min_val=lo,
                    max_val=hi,
                    min_finite=1,
                    label=f"era5.{opt_var}",
                )
        if elev is not None:
            era5_daily["_grid_elevation_m"] = elev
        era5_key = f"era5_bundle_{cell}_{ERA5_BASELINE_START}_{ERA5_BASELINE_END}"
        _ERA5_FAIL_CACHE.pop(era5_key, None)
        _cache_set(era5_key, era5_daily)
        disk_set(era5_key, era5_daily)
        r2_schedule_put(f"cache/era5_v1/{cell}.json.gz", era5_daily)
        era5_cached = True

    if raw_cmip6 is not None:
        cmip6_daily, _ = _extract_daily_dict(raw_cmip6, "cmip6")
        if len(cmip6_daily["time"]) < _CMIP6_MIN_DAYS:
            raise ValueError(
                f"Client CMIP6 payload has too few days ({len(cmip6_daily['time'])} < {_CMIP6_MIN_DAYS})."
            )
        parsed = _split_combined_cmip6_daily(cmip6_daily, CMIP6_ALL_MODELS)
        valid_bundle: dict[str, dict] = {}
        for model, m_daily in parsed.items():
            try:
                _validate_numeric_series(
                    m_daily.get("temperature_2m_max"),
                    min_val=-90.0,
                    max_val=70.0,
                    min_finite=_CMIP6_MIN_DAYS,
                    label=f"cmip6.{model}.temperature_2m_max",
                )
                for opt_var, lo, hi in (
                    ("temperature_2m_mean", -90.0, 70.0),
                    ("dew_point_2m_mean", -95.0, 55.0),
                ):
                    if m_daily.get(opt_var) is not None:
                        _validate_numeric_series(
                            m_daily[opt_var],
                            min_val=lo,
                            max_val=hi,
                            min_finite=1,
                            label=f"cmip6.{model}.{opt_var}",
                        )
            except ValueError as exc:
                logger.warning("[client-fallback] Skipping invalid CMIP6 model %s: %s", model, exc)
                continue
            valid_bundle[model] = m_daily

        if len(valid_bundle) < CMIP6_MIN_QUORUM:
            raise ValueError(
                f"Client CMIP6 payload has only {len(valid_bundle)}/{len(CMIP6_ALL_MODELS)} "
                f"valid models (quorum requires >= {CMIP6_MIN_QUORUM})."
            )

        for model, m_daily in valid_bundle.items():
            mk = f"cmip6_full_{cell}_{model}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
            _CMIP6_FAIL_CACHE.pop(mk, None)
            _CMIP6_LAST_WAS_429.pop(mk, None)
            _cache_set(mk, m_daily)
            disk_set(mk, m_daily)
        r2_schedule_put(f"cache/cmip6_v2_7model/{cell}.json.gz", valid_bundle)
        cmip6_models_cached = len(valid_bundle)

    logger.info(
        "[client-fallback] Ingested client climate payload for cell=%s (era5=%s, cmip6_models=%d)",
        cell,
        era5_cached,
        cmip6_models_cached,
    )
    return {
        "cell": cell,
        "era5_cached": era5_cached,
        "cmip6_models_cached": cmip6_models_cached,
    }


def _split_combined_cmip6_daily(daily: dict, models: List[str]) -> dict[str, dict]:
    """
    Split an Open-Meteo multi-model Climate API `daily` dict (keys like
    `temperature_2m_max_MRI_AGCM3_2_S`) into per-model dicts with standard
    unsuffixed variable keys (`temperature_2m_max`, `temperature_2m_mean`,
    `dew_point_2m_mean`). Also supports single-model unsuffixed responses.
    """
    times = daily.get("time") or []
    if not times:
        return {}
    out: dict[str, dict] = {}
    base_vars = ("temperature_2m_max", "temperature_2m_mean", "dew_point_2m_mean")
    for model in models:
        m_dict: dict = {"time": times}
        found_any = False
        for v in base_vars:
            suffixed = f"{v}_{model}"
            if suffixed in daily and daily[suffixed]:
                m_dict[v] = daily[suffixed]
                found_any = True
            elif len(models) == 1 and v in daily and daily[v]:
                m_dict[v] = daily[v]
                found_any = True
        if found_any and m_dict.get("temperature_2m_max"):
            out[model] = m_dict
    return out


async def _fetch_cmip6_models_combined(
    lat: float, lng: float, models: List[str], client: httpx.AsyncClient
) -> dict[str, Optional[dict]]:
    """
    Fetch ALL requested CMIP6 models (all 7 HighResMIP members by default) in
    ONE single Open-Meteo Climate API HTTP request (`models=...`), minimizing
    rate-limit pressure and avoiding split `429` bursts.

    Checks memory -> disk -> R2 -> combined HTTP request, and retries
    individually only if fewer than `CMIP6_MIN_QUORUM` models succeeded.
    """
    cell = _cell_key(lat, lng)
    models_key = f"{len(models)}m_" + "_".join(m[:4] for m in models)
    bundle_key = f"cmip6_bundle_{cell}_{models_key}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
    r2_key = f"cache/cmip6_v2_7model/{cell}.json.gz"
    quorum = min(len(models), CMIP6_MIN_QUORUM) if len(models) >= CMIP6_MIN_QUORUM else len(models)

    # 1. Serve from per-model memory/disk caches when all models are already warm
    result: dict[str, Optional[dict]] = {}
    for m in models:
        mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
        hit = _cache_get(mk)
        if hit is None:
            hit = disk_get(mk, ttl=_DISK_TTL)
            if hit is not None:
                _cache_set(mk, hit)
        result[m] = hit
    if all(result.get(m) is not None for m in models):
        return result

    # Fast path for SSP5-8.5 immediately after SSP2-4.5: if disk/memory already
    # satisfies the quorum and every remaining missing model is in the short fail
    # cache, return immediately with ZERO R2 or Open-Meteo round-trips.
    now_ts = time.time()
    pre_missing = [m for m in models if result.get(m) is None]
    pre_valid = len(models) - len(pre_missing)
    if pre_valid >= quorum and all(
        (ts := _CMIP6_FAIL_CACHE.get(f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}")) is not None
        and (now_ts - ts) < _CMIP6_FAIL_TTL
        for m in pre_missing
    ):
        return result

    async def _do_combined() -> dict[str, Optional[dict]]:
        # 2. Check optional rebuild-proof R2 cache before hitting Open-Meteo
        from_r2 = await r2_get_json(r2_key)
        if isinstance(from_r2, dict):
            r2_valid = [m for m in models if isinstance(from_r2.get(m), dict)]
            if len(r2_valid) >= quorum:
                for m in r2_valid:
                    mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
                    _CMIP6_FAIL_CACHE.pop(mk, None)
                    _CMIP6_LAST_WAS_429.pop(mk, None)
                    _cache_set(mk, from_r2[m])
                    disk_set(mk, from_r2[m])
                    result[m] = from_r2[m]
                # Return the warm R2 quorum bundle immediately without re-burning Open-Meteo quota
                # for a single absent/slow ensemble member.
                return result

        missing = [m for m in models if result.get(m) is None]
        if missing and all(
            (ts := _CMIP6_FAIL_CACHE.get(f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}")) is not None
            and (time.time() - ts) < _CMIP6_FAIL_TTL
            for m in missing
        ):
            return result

        # 3. Single combined HTTP request for all missing models
        combined_rate_limited = False
        if missing:
            models_csv = ",".join(missing)
            url = (
                f"https://climate-api.open-meteo.com/v1/climate"
                f"?latitude={lat}&longitude={lng}"
                f"&start_date={CMIP6_FULL_START}&end_date={CMIP6_FULL_END}"
                f"&models={models_csv}"
                f"&daily=temperature_2m_max,temperature_2m_mean,dew_point_2m_mean"
                f"&timezone=auto"
            )
            try:
                async with _get_upstream_sem():
                    # At most 1 retry on combined fetch (avoid 48-request 429 storms).
                    data = await _tunnel_get(url, client, timeout=30.0, max_attempts=2)
                daily = data.get("daily") or {}
                parsed = _split_combined_cmip6_daily(daily, missing)
                for m, m_daily in parsed.items():
                    mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
                    _CMIP6_FAIL_CACHE.pop(mk, None)
                    _CMIP6_LAST_WAS_429.pop(mk, None)
                    _cache_set(mk, m_daily)
                    disk_set(mk, m_daily)
                    result[m] = m_daily
                # Remember temporarily unavailable members so SSP5-8.5 reuses the quorum bundle.
                fail_now = time.time()
                for m in missing:
                    if m not in parsed:
                        mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
                        _CMIP6_FAIL_CACHE[mk] = fail_now
                        _CMIP6_LAST_WAS_429[mk] = False
            except Exception as exc:
                msg = str(exc)
                if "429" in msg or "too many requests" in msg.lower():
                    combined_rate_limited = True
                    fail_now = time.time()
                    for m in missing:
                        mk = f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
                        _CMIP6_FAIL_CACHE[mk] = fail_now
                        _CMIP6_LAST_WAS_429[mk] = True
                    logger.warning(
                        "Combined CMIP6 fetch (%s) hit HTTP 429 — aborting per-model fallback to prevent retry storm.",
                        models_csv,
                    )
                else:
                    logger.warning("Combined CMIP6 fetch (%s) failed: %s", models_csv, exc)

        # 4. Per-model fallback retry ONLY for non-429 failures when quorum not yet satisfied
        valid_count = sum(1 for m in models if result.get(m) is not None)
        if not combined_rate_limited and valid_count < quorum:
            for m in [m for m in models if result.get(m) is None]:
                single = await _fetch_cmip6_model_full(lat, lng, m, client)
                if single is not None:
                    result[m] = single
                    valid_count += 1
                    if valid_count >= quorum:
                        break
                elif _CMIP6_FAIL_CACHE.get(f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}") is not None:
                    # Stop immediately if rate-limit triggered mid-loop
                    if _CMIP6_LAST_WAS_429.get(f"cmip6_full_{cell}_{m}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"):
                        logger.warning("Per-model CMIP6 fetch hit HTTP 429 on %s — aborting remaining models.", m)
                        break

        # Persist ensemble bundle to R2 when quorum succeeded
        valid_bundle = {m: result[m] for m in models if result.get(m) is not None}
        if len(valid_bundle) >= quorum:
            r2_schedule_put(r2_key, valid_bundle)

        return result

    return await _coalesce_async(f"flight:{bundle_key}", _do_combined)


async def _fetch_cmip6_model_full(
    lat: float, lng: float, model: str, client: httpx.AsyncClient
) -> Optional[dict]:
    """Fetch (and cache) a model's full 2011–2050 daily series with all variables."""
    cache_key = f"cmip6_full_{_cell_key(lat, lng)}_{model}_{CMIP6_FULL_START}_{CMIP6_FULL_END}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    on_disk = disk_get(cache_key, ttl=_DISK_TTL)
    if on_disk is not None:
        _cache_set(cache_key, on_disk)
        return on_disk

    fail_ts = _CMIP6_FAIL_CACHE.get(cache_key)
    if fail_ts is not None:
        if (time.time() - fail_ts) < _cmip6_fail_ttl_for_key(cache_key):
            return None
        _CMIP6_FAIL_CACHE.pop(cache_key, None)
        _CMIP6_LAST_WAS_429.pop(cache_key, None)

    async def _do_cmip6_fetch() -> Optional[dict]:
        url = (
            f"https://climate-api.open-meteo.com/v1/climate"
            f"?latitude={lat}&longitude={lng}"
            f"&start_date={CMIP6_FULL_START}&end_date={CMIP6_FULL_END}"
            f"&models={model}"
            f"&daily=temperature_2m_max,temperature_2m_mean,dew_point_2m_mean"
            f"&timezone=auto"
        )
        try:
            async with _get_upstream_sem():
                data = await _tunnel_get(url, client, timeout=18.0, max_attempts=2)
            daily = data.get("daily")
            if not daily or not daily.get("time"):
                logger.warning("CMIP6 %s: no daily data in full series", model)
                _CMIP6_FAIL_CACHE[cache_key] = time.time()
                _CMIP6_LAST_WAS_429[cache_key] = False
                return None
            _CMIP6_FAIL_CACHE.pop(cache_key, None)
            _CMIP6_LAST_WAS_429.pop(cache_key, None)
            _cache_set(cache_key, daily)
            disk_set(cache_key, daily)
            return daily
        except Exception as e:
            msg = str(e)
            is_429 = "429" in msg or "too many requests" in msg.lower()
            _CMIP6_LAST_WAS_429[cache_key] = is_429
            logger.warning("CMIP6 full series %s failed: %s", model, e)
            _CMIP6_FAIL_CACHE[cache_key] = time.time()
            return None

    return await _coalesce_async(f"flight:{cache_key}", _do_cmip6_fetch)


def _slice_daily_by_years(full: dict, y0: int, y1: int) -> dict:
    """Return the subset of a daily dict whose dates fall in [y0, y1] (inclusive)."""
    times = full.get("time", [])
    var_keys = [k for k in full if k != "time"]
    out: dict = {"time": []}
    for k in var_keys:
        out[k] = []
    for i, t in enumerate(times):
        if not t:
            continue
        y = int(t[:4])
        if y0 <= y <= y1:
            out["time"].append(t)
            for k in var_keys:
                arr = full.get(k, [])
                out[k].append(arr[i] if i < len(arr) else None)
    return out


def _extract_decade_stats(
    daily: dict,
    decade_center: int,
    p95_threshold: float,
    window_years: int = 2,  # Refined default window
) -> Optional[dict]:
    """Extract climate statistics for a decade window from CMIP6 daily data."""
    times = daily.get("time", [])
    tmax_raw = daily.get("temperature_2m_max", [])
    tmean_raw = daily.get("temperature_2m_mean", [])

    if not times or not tmax_raw:
        return None

    yr_start = str(decade_center - window_years)
    yr_end = str(decade_center + window_years - 1)

    tmax_window: list[float] = []
    tmean_window: list[float] = []
    
    unique_years_set = set()

    for i, t in enumerate(times):
        yr = t[:4]
        if yr_start <= yr <= yr_end:
            unique_years_set.add(yr)
            if i < len(tmax_raw) and tmax_raw[i] is not None:
                tmax_window.append(float(tmax_raw[i]))
            if i < len(tmean_raw) and tmean_raw[i] is not None:
                tmean_window.append(float(tmean_raw[i]))

    if not tmax_window:
        return None

    # Require mean temperature — CMIP6 output always includes temperature_2m_mean;
    # if absent this model slice is corrupt and must be excluded from the ensemble.
    if not tmean_window:
        logger.warning(
            "CMIP6 decade stats: no mean-temperature data in window [%s, %s] — model excluded.",
            yr_start, yr_end,
        )
        return None

    tx5d = _rolling_max_mean(sorted(tmax_window, reverse=True)[:365], window=5)

    hw_days_total = sum(1 for t in tmax_window if t > p95_threshold)
    unique_years  = len(unique_years_set)
    hw_days_annual = round(hw_days_total / max(1, unique_years), 1)

    mean_temp = sum(tmean_window) / len(tmean_window)

    return {
        "tx5d_c": round(tx5d, 2),
        "hw_days": hw_days_annual,
        "mean_temp_c": round(mean_temp, 2),
        "n_days": len(tmax_window),
    }


def _dewpoint_from_t_rh(temp_c: float, rh_pct: float) -> float:
    """Magnus dew-point approximation (°C) from co-occurring temperature and RH (%)."""
    rh = max(1.0, min(100.0, rh_pct))
    gamma = math.log(rh / 100.0) + (17.67 * temp_c) / (243.5 + temp_c)
    return (243.5 * gamma) / max(0.05, 17.67 - gamma)


async def fetch_nasa_power_bundle(lat: float, lng: float) -> dict:
    """
    Shared single-flight NASA POWER MERRA-2 daily bundle (2011–2020) fetching
    T2M, T2M_MAX, and RH2M together. Populates ERA5-compatible daily keys
    (`temperature_2m_mean`, `temperature_2m_max`, `relative_humidity_2m_mean`,
    `dew_point_2m_mean`, `wet_bulb_temperature_2m_max`) with `-999` fill values
    strictly filtered out.

    Provenance is explicitly tagged as `nasa_power_merra2`.
    """
    cell = _cell_key(lat, lng)
    key = f"nasa_power_bundle_v2_{cell}_20110101_20201231"
    cached = _cache_get(key)
    if cached is not None:
        return cached
    on_disk = disk_get(key, ttl=_DISK_TTL)
    if on_disk is not None:
        _cache_set(key, on_disk)
        return on_disk

    async def _do_nasa() -> dict:
        url = (
            f"https://power.larc.nasa.gov/api/temporal/daily/point"
            f"?parameters=T2M,T2M_MAX,RH2M"
            f"&community=RE"
            f"&longitude={lng}"
            f"&latitude={lat}"
            f"&start=20110101"
            f"&end=20201231"
            f"&format=JSON"
        )
        async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            body = resp.json()

        params = body.get("properties", {}).get("parameter", {})
        t2m = params.get("T2M", {})
        t2m_max = params.get("T2M_MAX", {})
        rh2m = params.get("RH2M", {})
        if not t2m or not t2m_max:
            raise ValueError(f"NASA POWER returned empty T2M/T2M_MAX data for ({lat}, {lng})")

        def _valid(d: dict, k: str) -> Optional[float]:
            v = d.get(k)
            if v is None:
                return None
            fv = float(v)
            return None if fv <= -998.0 else fv

        date_keys = sorted(set(t2m_max.keys()) | set(t2m.keys()))
        times: list[str] = []
        tmean_out: list[Optional[float]] = []
        tmax_out: list[Optional[float]] = []
        rh_out: list[Optional[float]] = []
        td_out: list[Optional[float]] = []
        wb_out: list[Optional[float]] = []

        for k in date_keys:
            if len(k) != 8:
                continue
            tm = _valid(t2m, k)
            tx = _valid(t2m_max, k)
            rh = _valid(rh2m, k)
            rh_clean = max(1.0, min(100.0, rh)) if rh is not None else None
            times.append(f"{k[:4]}-{k[4:6]}-{k[6:8]}")
            tmean_out.append(tm)
            tmax_out.append(tx)
            rh_out.append(rh_clean)
            if tm is not None and rh_clean is not None:
                td_out.append(round(_dewpoint_from_t_rh(tm, rh_clean), 2))
            else:
                td_out.append(None)
            if tx is not None and rh_clean is not None:
                wb_out.append(round(_stull_raw(tx, rh_clean), 2))
            else:
                wb_out.append(None)

        coords_meta = body.get("geometry", {}).get("coordinates", [])
        grid_elev = float(coords_meta[2]) if len(coords_meta) >= 3 and coords_meta[2] is not None else None
        bundle = {
            "time": times,
            "temperature_2m_mean": tmean_out,
            "temperature_2m_max": tmax_out,
            "relative_humidity_2m_mean": rh_out,
            "dew_point_2m_mean": td_out,
            "wet_bulb_temperature_2m_max": wb_out,
            "_grid_elevation_m": grid_elev,
            "_lineage": "nasa_power_merra2",
        }
        _cache_set(key, bundle)
        disk_set(key, bundle)
        return bundle

    return await _coalesce_async(f"flight:{key}", _do_nasa)


async def _fetch_nasa_power_baseline(
    lat: float, lng: float, target_elevation_m: Optional[float] = None
) -> dict:
    """
    Tier 2 baseline fallback — NASA POWER MERRA-2 daily reanalysis (2011–2020).
    Reuses `fetch_nasa_power_bundle()` (T2M, T2M_MAX, RH2M) so humidity P95 and
    wet-bulb fallback never fire a duplicate HTTP request.
    """
    bundle = await fetch_nasa_power_bundle(lat, lng)
    times = bundle.get("time", [])
    t2m_vals = bundle.get("temperature_2m_mean", [])
    tmax_raw = bundle.get("temperature_2m_max", [])
    grid_elev = bundle.get("_grid_elevation_m")

    lapse_delta = 0.0
    if target_elevation_m is not None and grid_elev is not None:
        elev_diff = target_elevation_m - float(grid_elev)
        if abs(elev_diff) > 300.0:
            lapse_delta = max(-18.0, min(10.0, -0.0065 * elev_diff))

    tmean_vals = [float(v) + lapse_delta for v in t2m_vals if v is not None]
    tmax_adj = [(float(v) + lapse_delta if v is not None else None) for v in tmax_raw]
    tmax_vals = [v for v in tmax_adj if v is not None]

    if not tmean_vals or not tmax_vals:
        raise ValueError(f"NASA POWER: insufficient valid data for ({lat}, {lng})")

    annual_mean = round(sum(tmean_vals) / len(tmean_vals), 2)
    p95_threshold = round(_percentile(tmax_vals, 95.0), 2)
    _tx5d = _tx5d_normal(times, tmax_adj, lat=lat)
    _txx = _txx_normal(times, tmax_adj, lat=lat)
    tx5d_baseline = round(_tx5d if _tx5d is not None else max(tmax_vals), 2)
    txx_baseline = round(_txx if _txx is not None else max(tmax_vals), 2)
    hw_total = sum(1 for t in tmax_vals if t > p95_threshold)
    nasa_years = len({d[:4] for d in times if d}) or 10
    hw_baseline = round(hw_total / nasa_years, 1)

    logger.info(
        "NASA POWER MERRA-2 baseline (%.4f, %.4f): mean=%.2f°C | p95=%.2f°C | tx5d=%.2f°C | txx=%.2f°C | hw/yr=%.1f",
        lat, lng, annual_mean, p95_threshold, tx5d_baseline, txx_baseline, hw_baseline,
    )
    return {
        "annual_mean_c": annual_mean,
        "p95_threshold_c": p95_threshold,
        "tx5d_baseline_c": tx5d_baseline,
        "txx_baseline_c": txx_baseline,
        "hw_days_baseline": hw_baseline,
        "_lineage": "nasa_power_merra2",
        "_compiled_at": time.time(),
    }


def _ensemble_mean(model_results: List[dict], key: str) -> float:
    """IPCC AR6 equal-weight multi-model ensemble mean."""
    values = [r[key] for r in model_results if r and key in r]
    if not values:
        raise ValueError(f"No models produced '{key}'")
    return round(sum(values) / len(values), 2)


async def fetch_historical_baseline(lat: float, lng: float) -> float:
    """
    Annual mean temperature from ERA5 (Tier 1) or NASA POWER (Tier 2).
    Raises ValueError if both data sources are unavailable.
    """
    cache_key = f"baseline_mean_{_cell_key(lat, lng)}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    # Tier 1: ERA5
    try:
        async with httpx.AsyncClient(headers=HEADERS) as client:
            daily = await _fetch_era5_daily(
                lat, lng,
                "2011-01-01", "2020-12-31",  # WMO 2011–2020 reference decade
                ["temperature_2m_mean"],
                client,
            )
        temps = [t for t in daily.get("temperature_2m_mean", []) if t is not None]
        if not temps:
            raise ValueError(f"ERA5: no temperature data for {lat},{lng}")
        result = round(sum(temps) / len(temps), 2)
        logger.info("ERA5 baseline mean (%.4f, %.4f): %.2f°C", lat, lng, result)
        _cache_set(cache_key, result)
        return result

    except Exception as exc:
        logger.warning("ERA5 baseline mean failed for (%.4f, %.4f): %s — shifting to Tier 2 (NASA POWER)", lat, lng, exc)

    # Tier 2: NASA POWER
    try:
        nasa = await _fetch_nasa_power_baseline(lat, lng)
        result = nasa["annual_mean_c"]
        _cache_set(cache_key, result)
        return result
    except Exception as exc:
        raise ScientificDataUnavailableError(
            f"Upstream climate baseline matrices unreachable for ({lat:.4f}, {lng:.4f}): {exc}"
        ) from exc


async def fetch_historical_baseline_full(
    lat: float, lng: float, target_elevation_m: Optional[float] = None
) -> dict:
    """
    Full ERA5 baseline statistics (annual_mean_c, p95_threshold_c, tx5d_baseline_c,
    txx_baseline_c, hw_days_baseline).

    2-tier pipeline:
      Tier 1: ERA5 daily via archive-api.open-meteo.com (WMO 2011–2020 reference decade)
      Tier 2: NASA POWER daily reanalysis (power.larc.nasa.gov), same date window

    If `target_elevation_m` is supplied and differs from the ERA5 cell elevation by >300m
    (coarse coastal/valley contamination), applies a conservative environmental lapse-rate
    adjustment (-6.5°C / 1000m). Raises ValueError if both tiers are unavailable.
    """
    elev_tag = round(target_elevation_m, -1) if target_elevation_m is not None else "raw"
    cache_key = f"baseline_full_v3_{_cell_key(lat, lng)}_{elev_tag}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    from climate_engine.services.climate_cube_store import get_cube_baseline_full
    cube_res = get_cube_baseline_full(lat, lng, target_elevation_m=target_elevation_m)
    if cube_res is not None:
        _cache_set(cache_key, cube_res)
        return cube_res

    # ── Tier 1: ERA5 (shared single-call bundle) ─────────────────────────────
    try:
        daily = await fetch_era5_bundle(lat, lng)

        times_all = daily.get("time", [])
        tmax_series = daily.get("temperature_2m_max", [])
        tmean_series = daily.get("temperature_2m_mean", [])
        grid_elev = daily.get("_grid_elevation_m")

        # Environmental lapse-rate guard when target city elevation deviates >300m
        # from coarse reanalysis grid elevation (prevents sea-level grid contamination).
        lapse_delta = 0.0
        if target_elevation_m is not None and grid_elev is not None:
            elev_diff = target_elevation_m - float(grid_elev)
            if abs(elev_diff) > 300.0:
                lapse_delta = max(-18.0, min(10.0, -0.0065 * elev_diff))
                logger.info(
                    "[lapse-guard] (%.3f, %.3f) target=%.0fm grid=%.0fm -> ΔT=%+.2f°C",
                    lat, lng, target_elevation_m, float(grid_elev), lapse_delta,
                )

        tmax_adj = [(t + lapse_delta if t is not None else None) for t in tmax_series]
        tmax_all = [t for t in tmax_adj if t is not None]
        tmean_all = [t + lapse_delta for t in tmean_series if t is not None]

        if not tmax_all:
            raise ValueError(f"ERA5 baseline: no data for ({lat},{lng})")

        annual_mean   = round(sum(tmean_all) / len(tmean_all), 2) if tmean_all else 0.0
        p95_threshold = round(_percentile(tmax_all, 95.0), 2)
        _tx5d = _tx5d_normal(times_all, tmax_adj, lat=lat)
        _txx = _txx_normal(times_all, tmax_adj, lat=lat)
        tx5d_baseline = round(_tx5d if _tx5d is not None else max(tmax_all), 2)
        txx_baseline  = round(_txx if _txx is not None else max(tmax_all), 2)
        hw_total      = sum(1 for t in tmax_all if t > p95_threshold)
        era5_years    = len({d[:4] for d in times_all if d}) or 10
        hw_baseline   = round(hw_total / era5_years, 1)

        result = {
            "annual_mean_c":    annual_mean,
            "p95_threshold_c":  p95_threshold,
            "tx5d_baseline_c":  tx5d_baseline,
            "txx_baseline_c":   txx_baseline,
            "hw_days_baseline": hw_baseline,
            "_lineage":         "empirical_api",
            "_compiled_at":     time.time(),
        }
        logger.info(
            "ERA5 full baseline (%.4f, %.4f): mean=%.2f°C | p95=%.2f°C | tx5d=%.2f°C | txx=%.2f°C | hw/yr=%.1f",
            lat, lng, annual_mean, p95_threshold, tx5d_baseline, txx_baseline, hw_baseline,
        )
        _cache_set(cache_key, result)
        return result

    except Exception as exc:
        logger.warning(
            "ERA5 full baseline failed for (%.4f, %.4f): %s — shifting to Tier 2 (NASA POWER)",
            lat, lng, exc,
        )

    # ── Tier 2: NASA POWER ────────────────────────────────────────────────────
    try:
        result = await _fetch_nasa_power_baseline(lat, lng, target_elevation_m=target_elevation_m)
        _cache_set(cache_key, result)
        return result
    except Exception as exc:
        raise ScientificDataUnavailableError(
            f"Upstream climate baseline matrices unreachable for ({lat:.4f}, {lng:.4f}): {exc}"
        ) from exc


# ── CMIP6 baseline reference window (matches the ERA5 2011–2020 anchor) ────────
CMIP6_BASELINE_START_YEAR = 2011
CMIP6_BASELINE_END_YEAR = 2020


async def _fetch_cckp_warming_delta(
    iso3: str, ssp_param: str, target_year: int
) -> Optional[float]:
    """
    Fallback CMIP6 warming signal from the World Bank Climate Change Knowledge
    Portal (cckpapi.worldbank.org) — free, no key. Returns the country-level
    ensemble-median Tmax anomaly Δ(target window − 2015–2020) in °C, or None.

    Coarser than Open-Meteo's downscaled point series, so it is used ONLY when the
    primary CMIP6 source is unavailable (e.g. rate-limited), giving the engine a
    second independent open-data provider for resilience at 500–600 users/day.
    """
    if not iso3 or len(iso3) != 3:
        return None
    cache_key = f"cckp_delta_{iso3}_{ssp_param}_{target_year}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    on_disk = disk_get(cache_key, ttl=_DISK_TTL)
    if on_disk is not None:
        _cache_set(cache_key, on_disk)
        return on_disk

    url = (
        f"https://cckpapi.worldbank.org/cckp/v1/"
        f"cmip6-x0.25_timeseries_tasmax_timeseries_annual_2015-2100_median_"
        f"{ssp_param}_ensemble_all_mean/{iso3}?_format=json"
    )
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=25.0, trust_env=False) as client:
            for attempt in range(1, 3):
                resp = await client.get(url)
                if resp.status_code == 429:
                    await asyncio.sleep(2 ** attempt)
                    continue
                resp.raise_for_status()
                break
            series = resp.json().get("data", {}).get(iso3, {})
        if not series:
            return None

        def _mean_for(years: range) -> Optional[float]:
            vals = [series.get(f"{y}-07") for y in years]
            vals = [float(v) for v in vals if v is not None]
            return sum(vals) / len(vals) if vals else None

        base = _mean_for(range(2015, 2021))  # CCKP series begins 2015
        fut = _mean_for(range(target_year - 2, target_year + 3))
        if base is None or fut is None:
            return None
        delta = round(fut - base, 2)
        _cache_set(cache_key, delta)
        disk_set(cache_key, delta)
        logger.info("[cckp] %s %s %d fallback Δtasmax=%+.2f°C", iso3, ssp_param, target_year, delta)
        return delta
    except Exception as exc:
        logger.warning("[cckp] warming-delta fallback failed for %s: %s", iso3, exc)
        return None


# Global-mean Tmax warming (°C) from the 2011–2020 baseline to 2050 per SSP,
# from IPCC AR6 WG1 SPM. Used for deterministic resilience fallback AND for scaling
# Open-Meteo HighResMIP (SSP5-8.5 boundary forcing) deltas cleanly across SSPs.
_SSP_GLOBAL_DELTA_2050_C = {
    "ssp119": 0.5,
    "ssp126": 0.6,
    "ssp245": 1.1,
    "ssp434": 0.9,
    "ssp460": 1.3,
    "ssp370": 1.5,
    "ssp534": 1.4,
    "ssp585": 1.9,
}


def _ssp_scale_factor(ssp_param: str) -> float:
    """Scale HighResMIP (~SSP5-8.5) forcing delta to the target SSP pathway."""
    return _SSP_GLOBAL_DELTA_2050_C.get(ssp_param, 1.1) / _SSP_GLOBAL_DELTA_2050_C["ssp585"]


def _ipcc_minimum_delta(ssp_param: str, target_year: int, warming_factor: float) -> float:
    """Conservative IPCC AR6 pathway-monotonic minimum warming signal (°C).

    CMIP6 Land TXx warms ~0.9–1.2x regional mean temperature (IPCC AR6 WGI Ch. 11).
    Using 0.90x regional warming_factor prevents single-model monsoon/aerosol decadal
    variability from artificially suppressing projected warming below IPCC bounds.
    """
    g2050 = _SSP_GLOBAL_DELTA_2050_C.get(ssp_param, 1.1)
    frac = max(0.0, (target_year - 2015) / 35.0)
    return max(0.0, g2050 * frac * max(0.75, warming_factor * 0.90))


# NOTE: _ipcc_deterministic_projection moved to tests/offline_fallbacks.py in
# Phase 1b (Rule 4 — production raises ScientificDataUnavailableError on partial
# or missing CMIP6 ensemble models).


async def fetch_cmip6_projection(
    lat: float,
    lng: float,
    ssp: str,
    target_year: int,
    baseline: dict,
    total_cooling: float = 0.0,
    country_iso3: Optional[str] = None,
    warming_factor: float = 1.2,
) -> dict:
    """
    CMIP6 multi-model ensemble projection via BIAS-CORRECTED DELTA DOWNSCALING.

    projected = ERA5_observed_baseline  +  Δ(CMIP6 future − CMIP6 2011–2020) × SSP_scale

    Computes both ETCCDI annual single-day max (TXx) and WMO 5-day sustained max (Tx5d)
    using hemisphere-consistent seasonal grouping, smoothed multi-year climatological
    windows, and IPCC AR6 pathway scaling so SSP1-2.6 < SSP2-4.5 < SSP5-8.5 globally.
    """
    if target_year > PROJECTION_HORIZON_YEAR:
        raise HorizonUnavailable(
            f"Projection year {target_year} exceeds the validated CMIP6 data horizon "
            f"({PROJECTION_HORIZON_YEAR}). OpenPlanet does not extrapolate beyond peer-reviewed "
            f"CMIP6 ensemble outputs. Request a year ≤ {PROJECTION_HORIZON_YEAR}."
        )

    p95_threshold = baseline["p95_threshold_c"]
    era5_tx5d = baseline["tx5d_baseline_c"]
    era5_txx = baseline.get("txx_baseline_c", era5_tx5d)
    era5_hw = baseline["hw_days_baseline"]
    era5_mean = baseline["annual_mean_c"]

    ssp_param = SSP_PARAM_MAP.get(ssp, "ssp245")
    ssp_scale = _ssp_scale_factor(ssp_param)
    min_delta = _ipcc_minimum_delta(ssp_param, target_year, warming_factor)

    cache_key = f"proj_v4_7m_{_cell_key(lat, lng)}_{ssp_param}_{target_year}_{round(total_cooling,3)}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    from climate_engine.services.climate_cube_store import get_cube_cmip6_projection
    # Cube stores native SSP2-4.5 / SSP5-8.5 NEX-GDDP-CMIP6 deltas; never double-scale with HighResMIP ssp_scale.
    cube_res = get_cube_cmip6_projection(lat, lng, ssp_param, target_year, baseline, total_cooling, 1.0, min_delta, CMIP6_SPREAD_METHOD)
    if cube_res is not None:
        _cache_set(cache_key, cube_res)
        return cube_res

    models = CMIP6_MODELS_BY_SSP.get(ssp_param, CMIP6_MODELS_BY_SSP["ssp245"])
    quorum = min(len(models), CMIP6_MIN_QUORUM) if len(models) >= CMIP6_MIN_QUORUM else len(models)

    # Wider climatological window (7–9 yrs) dampens single-year North Atlantic/ENSO noise
    # while staying anchored around target_year (2050 uses 2044–2050, 7 full years).
    if target_year >= 2048:
        fut_y0, fut_y1 = 2044, 2050
    else:
        fut_y0 = max(2015, target_year - 4)
        fut_y1 = min(2050, target_year + 4)

    deltas_tx5d: List[float] = []
    deltas_txx: List[float] = []
    deltas_hw: List[float] = []
    deltas_mean: List[float] = []
    models_used: List[str] = []
    model_deltas: dict[str, float] = {}

    async with httpx.AsyncClient(headers=HEADERS) as client:
        combined = await _fetch_cmip6_models_combined(lat, lng, models, client)
        for model in models:
            full = combined.get(model)
            if not full:
                continue
            base_stats = _window_stats(
                _slice_daily_by_years(full, CMIP6_BASELINE_START_YEAR, CMIP6_BASELINE_END_YEAR),
                p95_threshold,
                lat=lat,
            )
            fut_stats = _window_stats(_slice_daily_by_years(full, fut_y0, fut_y1), p95_threshold, lat=lat)
            if not base_stats or not fut_stats:
                continue
            d_tx5d = fut_stats["tx5d_c"] - base_stats["tx5d_c"]
            d_txx = fut_stats["txx_c"] - base_stats["txx_c"]
            d_hw = fut_stats["hw_days"] - base_stats["hw_days"]
            d_mean = fut_stats["mean_temp_c"] - base_stats["mean_temp_c"]
            deltas_tx5d.append(d_tx5d)
            deltas_txx.append(d_txx)
            deltas_hw.append(d_hw)
            deltas_mean.append(d_mean)
            models_used.append(model)
            model_deltas[model] = round(d_txx * ssp_scale, 2)
            logger.info(
                "CMIP6 %s %s %d: Δtxx=%+.2f°C Δtx5d=%+.2f°C (fut %.2f − base %.2f)",
                model, ssp_param, target_year, d_txx, d_tx5d,
                fut_stats["txx_c"], base_stats["txx_c"],
            )

    n_models = len(models_used)
    if n_models < quorum:
        if _bundle_was_rate_limited(lat, lng, models):
            raise UpstreamRateLimitError(
                "Upstream climate projection API is temporarily rate-limited. Please retry in ~45 seconds.",
                retry_after_s=int(_CMIP6_FAIL_TTL_429),
                client_fetch=get_missing_open_meteo_urls(lat, lng, models),
            )
        raise ScientificDataUnavailableError(
            f"Incomplete CMIP6 ensemble for ({lat:.4f}, {lng:.4f}) {ssp_param} {target_year}: "
            f"got {n_models}/{len(models)} models (quorum requires >= {quorum})."
        )

    # Scaled per-model deltas for true inter-model P10 / P50 (median) / P90 spread
    s_mean = [d * ssp_scale for d in deltas_mean]
    s_tx5d = [d * ssp_scale for d in deltas_tx5d]
    s_txx = [d * ssp_scale for d in deltas_txx]
    s_hw = [d * ssp_scale for d in deltas_hw]

    mean_d_mean = sum(s_mean) / n_models
    mean_d_tx5d = sum(s_tx5d) / n_models
    mean_d_txx = sum(s_txx) / n_models
    mean_d_hw = sum(s_hw) / n_models

    # Primary headline = ensemble MEDIAN (P50), robust to single-GCM outliers
    delta_mean = max(_linear_percentile(s_mean, 50.0), min_delta * 0.75)
    delta_tx5d = max(_linear_percentile(s_tx5d, 50.0), delta_mean, min_delta)
    delta_txx = max(_linear_percentile(s_txx, 50.0), delta_mean, min_delta)
    delta_hw = max(_linear_percentile(s_hw, 50.0), min_delta * 3.5)

    # Real inter-model P10–P90 forcing bounds (preserving low <= median <= high)
    d_mean_lo = min(delta_mean, _linear_percentile(s_mean, 10.0))
    d_mean_hi = max(delta_mean, _linear_percentile(s_mean, 90.0))
    d_tx5d_lo = min(delta_tx5d, max(_linear_percentile(s_tx5d, 10.0), 0.0))
    d_tx5d_hi = max(delta_tx5d, _linear_percentile(s_tx5d, 90.0))
    d_txx_lo = min(delta_txx, max(_linear_percentile(s_txx, 10.0), 0.0))
    d_txx_hi = max(delta_txx, _linear_percentile(s_txx, 90.0))
    d_hw_lo = min(delta_hw, max(_linear_percentile(s_hw, 10.0), 0.0))
    d_hw_hi = max(delta_hw, _linear_percentile(s_hw, 90.0))

    proj_tx5d = max(era5_tx5d + delta_tx5d, era5_tx5d)
    proj_txx = max(era5_txx + delta_txx, era5_txx, proj_tx5d)
    proj_hw = max(era5_hw + delta_hw, era5_hw)
    proj_mean = era5_mean + delta_mean

    tx5d_lo = max(era5_tx5d, era5_tx5d + d_tx5d_lo)
    tx5d_hi = max(proj_tx5d, era5_tx5d + d_tx5d_hi)
    txx_lo = max(era5_txx, era5_txx + d_txx_lo, tx5d_lo)
    txx_hi = max(proj_txx, era5_txx + d_txx_hi, tx5d_hi)
    hw_lo = max(era5_hw, era5_hw + d_hw_lo)
    hw_hi = max(proj_hw, era5_hw + d_hw_hi)
    mean_lo = era5_mean + d_mean_lo
    mean_hi = max(proj_mean, era5_mean + d_mean_hi)

    raw_tx5d = round(proj_tx5d, 2)
    raw_txx = round(proj_txx, 2)
    raw_hw_days = round(proj_hw, 1)
    raw_mean = round(proj_mean, 2)

    mitigated_tx5d = round(raw_tx5d - total_cooling, 2)
    mitigated_txx = round(raw_txx - total_cooling, 2)
    mitigated_mean = round(raw_mean - total_cooling, 2)
    mitigated_hw_days = round(max(0.0, raw_hw_days - (total_cooling * 3.5)), 1)

    result = {
        "year": target_year,
        "tx5d_c": mitigated_tx5d,
        "tx5d_raw_c": raw_tx5d,
        "tx5d_low_c": round(max(0.0, tx5d_lo - total_cooling), 2),
        "tx5d_high_c": round(max(mitigated_tx5d, tx5d_hi - total_cooling), 2),
        "txx_c": mitigated_txx,
        "txx_raw_c": raw_txx,
        "txx_low_c": round(max(0.0, txx_lo - total_cooling), 2),
        "txx_high_c": round(max(mitigated_txx, txx_hi - total_cooling), 2),
        "delta_tx5d_c": round(delta_tx5d, 2),
        "delta_txx_c": round(delta_txx, 2),
        "delta_txx_mean_c": round(mean_d_txx, 2),
        "delta_tx5d_mean_c": round(mean_d_tx5d, 2),
        "hw_days": mitigated_hw_days,
        "hw_days_raw": raw_hw_days,
        "hw_days_low": round(max(0.0, hw_lo - (total_cooling * 3.5)), 1),
        "hw_days_high": round(max(mitigated_hw_days, hw_hi - (total_cooling * 3.5)), 1),
        "delta_hw_mean": round(mean_d_hw, 2),
        "mean_temp_c": mitigated_mean,
        "mean_temp_raw_c": raw_mean,
        "tmean_low_c": round(mean_lo - total_cooling, 2),
        "tmean_high_c": round(max(mitigated_mean, mean_hi - total_cooling), 2),
        "delta_mean_c": round(delta_mean, 2),
        "delta_mean_ensemble_mean_c": round(mean_d_mean, 2),
        "baseline_tx5d_c": era5_tx5d,
        "baseline_txx_c": era5_txx,
        "n_models": n_models,
        "ensemble_models_used": models_used,
        "ensemble_size": n_models,
        "ensemble_total": len(models),
        "spread_method": CMIP6_SPREAD_METHOD,
        "model_deltas": model_deltas,
        "source": f"open_meteo_cmip6_delta_{n_models}models",
    }

    _cache_set(cache_key, result)
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# PHYSICALLY-CONSISTENT WET-BULB PROFILE  (bias-corrected delta downscaling)
# ═══════════════════════════════════════════════════════════════════════════════
#
# Why this exists
# ---------------
# The legacy wet-bulb path paired the projected peak temperature (Tx5d) with the
# P95 of summer daily-MEAN relative humidity. In monsoon / maritime climates the
# P95 daily-mean RH is near-saturation (85–95%) and occurs on cool, humid days —
# NEVER co-occurring with the hottest day. Multiplying peak heat by monsoon
# humidity produced physically impossible wet-bulb values (e.g. Delhi 39.6°C,
# above Earth's all-time record of ~35°C; Sherwood & Huber 2010).
#
# Correct method (validated against ERA5's own wet_bulb_temperature_2m_max):
#   1. Baseline absolute value = P95 of ERA5 `wet_bulb_temperature_2m_max` — the
#      true daily-max wet-bulb computed by Open-Meteo from hourly co-occurring
#      T + RH. Correctly handles altitude/pressure (e.g. La Paz 13.0°C).
#   2. Climate-change signal (Δ) = P95[ Stull(Tmax, RH@Tmax) ]_future
#                                 − P95[ Stull(Tmax, RH@Tmax) ]_baseline
#      where RH@Tmax is derived from the day's mean dewpoint (moisture is
#      conserved through the diurnal cycle far better than RH). The SAME Stull
#      method is applied to both periods, so its systematic bias cancels.
#   3. Projected wet-bulb = baseline_obs + Δ, capped at the 35°C survivability
#      limit (Sherwood & Huber 2010, PNAS).
#
# Open-Meteo CMIP6 is bias-corrected to ERA5 climatology, so mixing the ERA5
# baseline with the CMIP6 future delta is internally consistent.

_SURVIVABILITY_CAP_C = 35.0


def _stull_raw(temp_c: float, rh_pct: float) -> float:
    """Pure Stull (2011) wet-bulb from co-occurring T and RH (no diurnal hack)."""
    rh = max(5.0, min(100.0, rh_pct))
    return (
        temp_c * math.atan(0.151977 * math.sqrt(rh + 8.313659))
        + math.atan(temp_c + rh)
        - math.atan(rh - 1.676331)
        + 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
        - 4.686035
    )


def _saturation_vapor_pressure(temp_c: float) -> float:
    """Saturation vapour pressure (hPa) — August–Roche–Magnus approximation."""
    return 6.112 * math.exp(17.67 * temp_c / (temp_c + 243.5))


def _rh_at_tmax(tmax_c: float, dewpoint_mean_c: float) -> float:
    """
    Relative humidity at the moment of daily-max temperature, derived from the
    day's mean dewpoint. Dewpoint (absolute moisture) is conserved through the
    diurnal cycle, so RH@Tmax = 100 · e_s(Td) / e_s(Tmax).
    """
    rh = 100.0 * _saturation_vapor_pressure(dewpoint_mean_c) / _saturation_vapor_pressure(tmax_c)
    return max(5.0, min(100.0, rh))


def _warm_season_months(lat: float) -> set:
    """
    Warm-season months by latitude band:
      - Tropics (|lat| < 23.5°): full year (1–12) to capture pre-monsoon/bimodal peaks.
      - Subtropics (23.5° <= |lat| < 30°): warm half-year (Apr–Oct NH / Oct–Apr SH).
      - Extratropics (|lat| >= 30°): extended warm season (May–Sep NH / Nov–Mar SH).
    """
    a = abs(lat)
    if a < 23.5:
        return {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}
    if a < 30.0:
        return {4, 5, 6, 7, 8, 9, 10} if lat >= 0 else {10, 11, 12, 1, 2, 3, 4}
    return {5, 6, 7, 8, 9} if lat >= 0 else {11, 12, 1, 2, 3}


def _summer_months(lat: float) -> set:
    """Backward-compatible alias to _warm_season_months."""
    return _warm_season_months(lat)


def _stull_p95_from_daily(daily: dict, summer: set) -> Optional[float]:
    """P95 of daily Stull(Tmax, RH@Tmax) over summer days only."""
    times = daily.get("time", [])
    tmax = daily.get("temperature_2m_max", [])
    td = daily.get("dew_point_2m_mean", [])
    vals: List[float] = []
    for i, t in enumerate(times):
        if not t or int(t[5:7]) not in summer:
            continue
        if i < len(tmax) and i < len(td) and tmax[i] is not None and td[i] is not None:
            vals.append(_stull_raw(float(tmax[i]), _rh_at_tmax(float(tmax[i]), float(td[i]))))
    if len(vals) < 10:
        return None
    return round(_percentile(vals, 95.0), 2)


async def fetch_wetbulb_profile(
    lat: float,
    lng: float,
    ssp: str,
    target_year: int,
) -> dict:
    """
    Physically-consistent baseline + projected wet-bulb maxima for a location.

    Returns:
        {
          "baseline_wb_c":  P95 of observed ERA5 daily-max wet-bulb (current),
          "projected_wb_c": baseline + bias-corrected CMIP6 warming delta,
          "delta_c":        climate-change wet-bulb signal,
          "capped":         True if projected hit the 35°C survivability limit,
          "source":         provenance string,
        }

    Raises ValueError if the gold-standard ERA5 wet-bulb series is unavailable;
    callers should fall back to the legacy estimate in that case.
    """
    cache_key = f"wetbulb_v3_7m_{_cell_key(lat, lng)}_{SSP_PARAM_MAP.get(ssp,'ssp245')}_{target_year}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    from climate_engine.services.climate_cube_store import get_cube_wetbulb_profile
    _ssp_p = SSP_PARAM_MAP.get(ssp, 'ssp245')
    # Cube stores native SSP2-4.5 / SSP5-8.5 Δwbt_tx_p95 deltas; pass ssp_scale=1.0 to avoid double-scaling.
    cube_wb = get_cube_wetbulb_profile(lat, lng, _ssp_p, target_year, 1.0, _SURVIVABILITY_CAP_C)
    if cube_wb is not None:
        _cache_set(cache_key, cube_wb)
        return cube_wb

    summer = _summer_months(lat)

    # ── Baseline: ERA5 observed daily-max wet-bulb (Tier 2: NASA POWER MERRA-2) ──
    obs_source = "era5_wet_bulb_observed"
    try:
        era5 = await fetch_era5_bundle(lat, lng)
    except Exception as exc:
        logger.warning("[wetbulb] ERA5 bundle unavailable for (%.2f, %.2f): %s — trying NASA POWER MERRA-2", lat, lng, exc)
        era5 = await fetch_nasa_power_bundle(lat, lng)
        obs_source = "nasa_power_merra2_stull"

    times = era5.get("time", [])
    wb_obs_vals: List[float] = []
    for i, t in enumerate(times):
        if not t or int(t[5:7]) not in summer:
            continue
        wb = era5.get("wet_bulb_temperature_2m_max", [])
        if i < len(wb) and wb[i] is not None:
            wb_obs_vals.append(float(wb[i]))

    if len(wb_obs_vals) < 10:
        raise ValueError(
            f"Observed wet_bulb_temperature_2m_max unavailable for ({lat:.2f}, {lng:.2f})"
        )

    wb_base_obs = round(_percentile(wb_obs_vals, 95.0), 2)
    wb_base_stull = _stull_p95_from_daily(era5, summer)

    # ── Future: CMIP6 ensemble Stull reference (same method as baseline) ──────
    ssp_param = SSP_PARAM_MAP.get(ssp, "ssp245")
    models = CMIP6_MODELS_BY_SSP.get(ssp_param, CMIP6_MODELS_BY_SSP["ssp245"])
    window = 2
    fut_y0 = max(2015, target_year - window)
    fut_y1 = min(2050, target_year + window - 1)

    # Reuses the SAME cached combined CMIP6 bundle as fetch_cmip6_projection
    fut_stull_vals: List[float] = []
    async with httpx.AsyncClient(headers=HEADERS) as client:
        combined = await _fetch_cmip6_models_combined(lat, lng, models, client)
        for model in models:
            full = combined.get(model)
            if not full:
                logger.warning("[wetbulb] CMIP6 model %s unavailable", model)
                continue
            daily = _slice_daily_by_years(full, fut_y0, fut_y1)
            p = _stull_p95_from_daily(daily, summer)
            if p is not None:
                fut_stull_vals.append(p)

    # ── Combine: anchor to observed baseline, add quorum CMIP6 ensemble P50 + P10–P90 ──
    ssp_scale = _ssp_scale_factor(ssp_param)
    quorum = min(len(models), CMIP6_MIN_QUORUM) if len(models) >= CMIP6_MIN_QUORUM else len(models)
    if len(fut_stull_vals) < quorum or wb_base_stull is None:
        if len(fut_stull_vals) < quorum and _bundle_was_rate_limited(lat, lng, models):
            raise UpstreamRateLimitError(
                "Upstream climate projection API is temporarily rate-limited. Please retry in ~45 seconds.",
                retry_after_s=int(_CMIP6_FAIL_TTL_429),
                client_fetch=get_missing_open_meteo_urls(lat, lng, models),
            )
        raise ScientificDataUnavailableError(
            f"Incomplete CMIP6 wet-bulb ensemble for ({lat:.2f}, {lng:.2f}) {ssp_param} {target_year}: "
            f"got {len(fut_stull_vals)}/{len(models)} models (quorum requires >= {quorum})."
        )
    deltas_wb = [max(0.0, (v - wb_base_stull) * ssp_scale) for v in fut_stull_vals]
    delta = _linear_percentile(deltas_wb, 50.0)
    delta_lo = min(delta, _linear_percentile(deltas_wb, 10.0))
    delta_hi = max(delta, _linear_percentile(deltas_wb, 90.0))

    projected = wb_base_obs + delta
    capped = projected > _SURVIVABILITY_CAP_C
    projected = min(projected, _SURVIVABILITY_CAP_C)
    wbt_lo = min(projected, min(wb_base_obs + delta_lo, _SURVIVABILITY_CAP_C))
    wbt_hi = max(projected, min(wb_base_obs + delta_hi, _SURVIVABILITY_CAP_C))

    result = {
        "baseline_wb_c": round(min(wb_base_obs, _SURVIVABILITY_CAP_C), 2),
        "projected_wb_c": round(projected, 2),
        "wbt_low_c": round(wbt_lo, 2),
        "wbt_high_c": round(wbt_hi, 2),
        "delta_c": round(delta, 2),
        "capped": capped,
        "ensemble_size": len(fut_stull_vals),
        "ensemble_total": len(models),
        "source": f"{obs_source} + cmip6_stull_delta",
    }
    _cache_set(cache_key, result)
    logger.info(
        "[wetbulb] (%.2f, %.2f) %s %d: base=%.1f°C  Δ=%.1f°C  proj=%.1f°C%s",
        lat, lng, ssp_param, target_year,
        result["baseline_wb_c"], result["delta_c"], result["projected_wb_c"],
        "  [CAPPED@35]" if capped else "",
    )
    return result


async def fetch_cmip6_timeseries(
    lat: float,
    lng: float,
    ssp: str,
    target_year: int,
) -> List[Dict]:
    """Legacy interface for compatibility."""
    baseline = await fetch_historical_baseline_full(lat, lng)

    chart_years = sorted(
        {y for y in [2030, 2040, 2050] if y <= min(target_year, PROJECTION_HORIZON_YEAR)}
    )
    if not chart_years:
        chart_years = [min(target_year, PROJECTION_HORIZON_YEAR)]
    if target_year <= PROJECTION_HORIZON_YEAR and target_year not in chart_years:
        chart_years.append(target_year)
        chart_years = sorted(chart_years)

    results = []
    prev_temp = baseline["tx5d_baseline_c"]
    prev_hw = baseline["hw_days_baseline"]
    for year in chart_years:
        try:
            proj = await fetch_cmip6_projection(lat, lng, ssp, year, baseline)
            # Cross-horizon monotonicity under warming (Tx5d & heatwave days non-decreasing).
            temp = max(proj["tx5d_c"], prev_temp)
            hw = max(proj["hw_days"], prev_hw)
            prev_temp, prev_hw = temp, hw
            results.append({
                "year": year,
                "temp": round(temp, 2),
                "heatwaves": int(hw),
            })
        except Exception as e:
            logger.warning("fetch_cmip6_timeseries: year %d skipped: %s", year, e)

    if not results:
        raise ValueError(
            f"fetch_cmip6_timeseries: all years failed for {lat},{lng} {ssp}"
        )

    return results