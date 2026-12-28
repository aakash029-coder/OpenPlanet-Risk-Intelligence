"""
climate_engine/services/climate_cube_store.py
Columnar, zero-pandas offline loader for OpenPlanet's 11,117-city climate cube
(30-yr ERA5 1995-2024 + 12-model NEX-GDDP-CMIP6 v2.0 ensemble deltas).

Follows ucdb_store.py's local data/ -> /tmp -> optional R2 URL fallback pattern.
Keeps columns as numpy arrays (~20 MB RAM) instead of 11k Python dicts.
"""
from __future__ import annotations

import logging
import math
import os
import threading
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

_DEFAULT_R2_URL = "https://pub-f6f5eba8665a48199b74a75c3bb5f290.r2.dev/v1/climate_cube_11k.parquet"
_LOCAL_PARQUET_PATH = Path(__file__).resolve().parents[1] / "data" / "climate_cube_11k.parquet"
_TMP_PARQUET_PATH = Path("/tmp/openplanet_climate_cube_11k.parquet")
_STR_COLS = ("ucdb_id", "city_name", "country_name", "iso3")
_BASELINE_MID_YEAR = 2015.5
_MAX_CUBE_YEAR = 2050.0


def _resolve_parquet_path() -> Optional[Path]:
    env_local = os.getenv("CLIMATE_CUBE_LOCAL_PATH", "").strip()
    if env_local:
        p = Path(env_local)
        if p.exists() and p.stat().st_size > 1_000_000:
            return p
    if _LOCAL_PARQUET_PATH.exists() and _LOCAL_PARQUET_PATH.stat().st_size > 1_000_000:
        return _LOCAL_PARQUET_PATH
    if _TMP_PARQUET_PATH.exists() and _TMP_PARQUET_PATH.stat().st_size > 1_000_000:
        return _TMP_PARQUET_PATH

    url = os.getenv("CLIMATE_CUBE_PARQUET_URL", _DEFAULT_R2_URL).strip() or _DEFAULT_R2_URL
    tmp_part = Path(f"{_TMP_PARQUET_PATH}.tmp")
    try:
        logger.info("[climate_cube] Downloading climate_cube_11k.parquet from %s", url)
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "OpenPlanet-Risk-Engine/2.0"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp, tmp_part.open("wb") as out:
            while chunk := resp.read(1024 * 1024):
                out.write(chunk)
        os.replace(tmp_part, _TMP_PARQUET_PATH)
        return _TMP_PARQUET_PATH
    except Exception as exc:
        logger.warning("[climate_cube] Download failed (%s); falling back to live APIs", exc)
        if tmp_part.exists():
            tmp_part.unlink(missing_ok=True)
        return None


def _normalize_ssp(ssp: str) -> Optional[str]:
    s = str(ssp).strip().lower().replace("-", "").replace("_", "").replace(".", "")
    if s in ("ssp245", "245", "ssp2"):
        return "ssp245"
    if s in ("ssp585", "585", "ssp5"):
        return "ssp585"
    return None


def _haversine_km_vec(lat: float, lng: float, lat_arr: np.ndarray, lng_arr: np.ndarray) -> np.ndarray:
    dp = np.radians(lat_arr - lat)
    dl = np.radians(((lng_arr - lng + 180.0) % 360.0) - 180.0)
    a = (
        np.sin(dp * 0.5) ** 2
        + math.cos(math.radians(lat)) * np.cos(np.radians(lat_arr)) * np.sin(dl * 0.5) ** 2
    )
    return 2.0 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _to_py_scalar(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (np.floating, float)):
        f = float(val)
        return None if not math.isfinite(f) else f
    if isinstance(val, (np.integer, int)):
        return int(val)
    if isinstance(val, (np.bool_, bool)):
        return bool(val)
    return val


class ClimateCubeStore:
    """Thread-safe columnar in-memory store for 11,117 global urban centres."""

    def __init__(self, path: Optional[Path]) -> None:
        self.path = path
        self.n_rows = 0
        self._str_cols: Dict[str, list] = {}
        self._num_cols: Dict[str, np.ndarray] = {}
        self._id_to_row: Dict[str, int] = {}
        self._lats: Optional[np.ndarray] = None
        self._lngs: Optional[np.ndarray] = None
        if path is not None:
            self._load(path)

    def _load(self, path: Path) -> None:
        tbl = pq.read_table(path)
        self.n_rows = tbl.num_rows
        for name in tbl.column_names:
            col = tbl.column(name)
            if name in _STR_COLS:
                self._str_cols[name] = col.to_pylist()
            else:
                self._num_cols[name] = np.asarray(col.to_numpy(zero_copy_only=False))
        uids = self._str_cols.get("ucdb_id", [])
        self._id_to_row = {str(uid).strip(): idx for idx, uid in enumerate(uids)}
        self._lats = self._num_cols["lat"].astype(np.float64, copy=False)
        self._lngs = self._num_cols["lng"].astype(np.float64, copy=False)
        logger.info("[climate_cube] Loaded %d cities x %d cols from %s", self.n_rows, tbl.num_columns, path)

    @property
    def available(self) -> bool:
        return self.n_rows > 0

    def lookup_index_by_id(self, ucdb_id: Any) -> Optional[int]:
        if not self.available or ucdb_id is None:
            return None
        return self._id_to_row.get(str(ucdb_id).strip())

    def lookup_index_by_coords(
        self,
        lat: float,
        lng: float,
        max_km: float = 25.0,
    ) -> Optional[Tuple[int, float]]:
        """Return (row_idx, dist_km) for nearest UCDB centre within max_km, else None."""
        if not self.available or self._lats is None or self._lngs is None:
            return None
        dists = _haversine_km_vec(float(lat), float(lng), self._lats, self._lngs)
        idx = int(np.argmin(dists))
        d_km = float(dists[idx])
        if d_km > max_km:
            return None
        return idx, d_km

    def get_scalar(self, row_idx: int, col: str) -> Any:
        if col in self._str_cols:
            return self._str_cols[col][row_idx]
        arr = self._num_cols.get(col)
        if arr is None:
            return None
        return _to_py_scalar(arr[row_idx])

    def get_row_dict(self, row_idx: int) -> Dict[str, Any]:
        out: Dict[str, Any] = {k: v[row_idx] for k, v in self._str_cols.items()}
        for k, arr in self._num_cols.items():
            out[k] = _to_py_scalar(arr[row_idx])
        return out

    def get_delta(
        self,
        row_idx: int,
        ssp: str,
        target_year: float,
        var: str,
        stat: str = "p50",
    ) -> Optional[float]:
        """Linearly interpolate CMIP6 delta (2011-2020 baseline -> 2030/2040/2050).

        Returns None for unsupported SSPs, missing values, or target_year > 2050
        so callers fall back to live projections instead of extrapolating.
        """
        sc = _normalize_ssp(ssp)
        yr = float(target_year)
        if sc is None or yr > _MAX_CUBE_YEAR:
            return None
        if yr <= _BASELINE_MID_YEAR:
            return 0.0
        v30 = self.get_scalar(row_idx, f"d_{sc}_2030_{var}_{stat}")
        v40 = self.get_scalar(row_idx, f"d_{sc}_2040_{var}_{stat}")
        v50 = self.get_scalar(row_idx, f"d_{sc}_2050_{var}_{stat}")
        if v30 is None or v40 is None or v50 is None:
            return None
        knots = (
            (_BASELINE_MID_YEAR, 0.0),
            (2030.0, float(v30)),
            (2040.0, float(v40)),
            (2050.0, float(v50)),
        )
        for (y0, x0), (y1, x1) in zip(knots, knots[1:]):
            if yr <= y1:
                t = (yr - y0) / (y1 - y0)
                return x0 + t * (x1 - x0)
        return float(v50)

    def get_delta_band(
        self,
        row_idx: int,
        ssp: str,
        target_year: float,
        var: str,
    ) -> Optional[Dict[str, float]]:
        out = {}
        for stat in ("p10", "p50", "p90", "mean"):
            v = self.get_delta(row_idx, ssp, target_year, var, stat=stat)
            if v is None:
                return None
            out[stat] = v
        return out


_LOCK = threading.Lock()
_STORE: Optional[ClimateCubeStore] = None


def get_climate_cube_store() -> ClimateCubeStore:
    global _STORE
    if _STORE is None:
        with _LOCK:
            if _STORE is None:
                _STORE = ClimateCubeStore(_resolve_parquet_path())
    return _STORE


import time as _time

_CUBE_CMIP6_MODELS = (
    "ACCESS-ESM1-5", "CMCC-ESM2", "CNRM-ESM2-1", "EC-Earth3",
    "FGOALS-g3", "GFDL-ESM4", "GISS-E2-1-G", "INM-CM5-0",
    "MIROC6", "MPI-ESM1-2-HR", "MRI-ESM2-0", "NorESM2-MM",
)
_SUPPORTED_CUBE_SSPS = ("ssp245", "ssp585")

def is_cube_enabled() -> bool:
    return os.getenv("CLIMATE_CUBE_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")

def max_cube_snap_km() -> float:
    try:
        return max(1.0, float(os.getenv("CLIMATE_CUBE_MAX_KM", "25.0").strip()))
    except ValueError:
        return 25.0

def _cube_lapse_delta(target_elevation_m: Optional[float], grid_elevation_m: Optional[float]) -> float:
    if target_elevation_m is None or grid_elevation_m is None:
        return 0.0
    elev_diff = float(target_elevation_m) - float(grid_elevation_m)
    return 0.0 if abs(elev_diff) <= 300.0 else max(-18.0, min(10.0, -0.0065 * elev_diff))

def _lookup_cube_hit(lat: float, lng: float) -> Optional[Tuple[ClimateCubeStore, int, float]]:
    if not is_cube_enabled():
        return None
    st = get_climate_cube_store()
    if not st.available:
        return None
    hit = st.lookup_index_by_coords(lat, lng, max_km=max_cube_snap_km())
    return None if hit is None else (st, hit[0], hit[1])

def get_cube_baseline_full(lat: float, lng: float, target_elevation_m: Optional[float] = None) -> Optional[Dict[str, Any]]:
    hit = _lookup_cube_hit(lat, lng)
    if hit is None:
        return None
    st, idx, d_km = hit
    vals = [st.get_scalar(idx, c) for c in (
        "era5_base11_20_mean_c", "era5_base11_20_p95_c", "era5_base11_20_tx5d_c",
        "era5_base11_20_txx_c", "era5_base11_20_days_ge_p95_yr",
    )]
    if any(v is None for v in vals):
        return None
    mean, p95, tx5d, txx, hw_days = vals
    lapse = _cube_lapse_delta(target_elevation_m, st.get_scalar(idx, "era5_elev_m"))
    logger.info("[climate_cube] baseline hit (%.4f, %.4f) -> ucdb=%s d=%.2fkm lapse=%+.2fC", lat, lng, st.get_scalar(idx, "ucdb_id"), d_km, lapse)
    return {
        "annual_mean_c": round(float(mean) + lapse, 4), "p95_threshold_c": round(float(p95) + lapse, 4),
        "tx5d_baseline_c": round(float(tx5d) + lapse, 4), "txx_baseline_c": round(float(txx) + lapse, 4),
        "hw_days_baseline": round(float(hw_days), 1), "_lineage": "empirical_api", "_compiled_at": _time.time(),
    }

def get_cube_historical_eras(lat: float, lng: float, target_elevation_m: Optional[float] = None) -> Optional[Dict[str, Any]]:
    hit = _lookup_cube_hit(lat, lng)
    if hit is None:
        return None
    st, idx, d_km = hit
    lapse = _cube_lapse_delta(target_elevation_m, st.get_scalar(idx, "era5_elev_m"))
    res, any_data = {}, False
    for key, label, pfx in (("era1", "1995–2004", "era5_d95_04"), ("era2", "2005–2014", "era5_d05_14"), ("era3", "2015–2024", "era5_d15_24")):
        dm, dx5, dxx = st.get_scalar(idx, f"{pfx}_mean_c"), st.get_scalar(idx, f"{pfx}_tx5d_c"), st.get_scalar(idx, f"{pfx}_txx_c")
        if dx5 is not None and dm is not None:
            any_data = True
        res[key] = {
            "label": label,
            "avg_mean_temp": round(float(dm) + lapse, 1) if dm is not None else None,
            "peak_temp": round(float(dx5) + lapse, 1) if dx5 is not None else None,
            "peak_txx": round(float(dxx) + lapse, 1) if dxx is not None else (round(float(dx5) + lapse, 1) if dx5 is not None else None),
        }
    if not any_data:
        return None
    logger.info("[climate_cube] historical_eras hit (%.4f, %.4f) -> ucdb=%s d=%.2fkm", lat, lng, st.get_scalar(idx, "ucdb_id"), d_km)
    return res

def get_cube_rh_p95(lat: float, lng: float) -> Optional[float]:
    hit = _lookup_cube_hit(lat, lng)
    rh = None if hit is None else hit[0].get_scalar(hit[1], "era5_base11_20_rh_p95_pct")
    return None if rh is None else round(float(rh), 1)


def get_cube_cmip6_projection(
    lat: float, lng: float, ssp_param: str, target_year: int, baseline: Dict[str, Any],
    total_cooling: float, ssp_scale: float, min_delta: float, spread_method: str,
) -> Optional[Dict[str, Any]]:
    if ssp_param not in _SUPPORTED_CUBE_SSPS or float(target_year) > _MAX_CUBE_YEAR:
        return None
    hit = _lookup_cube_hit(lat, lng)
    if hit is None:
        return None
    st, idx, d_km = hit
    bm = st.get_delta_band(idx, ssp_param, target_year, "tas_mean")
    b5 = st.get_delta_band(idx, ssp_param, target_year, "tasmax_tx5d")
    bx = st.get_delta_band(idx, ssp_param, target_year, "tasmax_txx")
    if bm is None or b5 is None or bx is None:
        return None
    e_tx5d = float(baseline["tx5d_baseline_c"])
    e_txx = float(baseline.get("txx_baseline_c", e_tx5d))
    e_hw = float(baseline["hw_days_baseline"])
    e_mean = float(baseline["annual_mean_c"])
    n_m = int(st.get_scalar(idx, "cmip6_n_models") or len(_CUBE_CMIP6_MODELS))
    dm = bm["p50"] * ssp_scale
    d5 = b5["p50"] * ssp_scale
    dx = bx["p50"] * ssp_scale
    dm_lo, dm_hi = min(dm, bm["p10"] * ssp_scale), max(dm, bm["p90"] * ssp_scale)
    d5_lo, d5_hi = min(d5, max(b5["p10"] * ssp_scale, 0.0)), max(d5, b5["p90"] * ssp_scale)
    dx_lo, dx_hi = min(dx, max(bx["p10"] * ssp_scale, 0.0)), max(dx, bx["p90"] * ssp_scale)
    p90b, p95b = st.get_scalar(idx, "era5_base11_20_p90_c"), st.get_scalar(idx, "era5_base11_20_p95_c")
    bp95 = st.get_delta_band(idx, ssp_param, target_year, "tasmax_p95")
    if p90b is not None and p95b is not None and bp95 is not None:
        hw_per_c, hw_src = min(max(18.25 / max(float(p95b) - float(p90b), 0.5), 3.5), 35.0), bp95
    else:
        hw_per_c, hw_src = 3.5, bm
    dhw = max(0.0, hw_src["p50"] * ssp_scale * hw_per_c)
    dhw_lo = min(dhw, max(0.0, hw_src["p10"] * ssp_scale * hw_per_c))
    dhw_hi = max(dhw, max(0.0, hw_src["p90"] * ssp_scale * hw_per_c))
    p_tx5d = max(e_tx5d + d5, e_tx5d)
    p_txx = max(e_txx + dx, e_txx, p_tx5d)
    p_hw = min(365.0, max(e_hw + dhw, e_hw))
    p_mean = e_mean + dm
    r_tx5d, r_txx, r_hw, r_mean = round(p_tx5d, 4), round(p_txx, 4), round(p_hw, 1), round(p_mean, 4)
    m_tx5d, m_txx, m_mean = round(r_tx5d - total_cooling, 4), round(r_txx - total_cooling, 4), round(r_mean - total_cooling, 4)
    m_hw = round(max(0.0, r_hw - (total_cooling * 3.5)), 1)
    tx5d_lo, tx5d_hi = max(e_tx5d, e_tx5d + d5_lo), max(p_tx5d, e_tx5d + d5_hi)
    txx_lo, txx_hi = max(e_txx, e_txx + dx_lo, tx5d_lo), max(p_txx, e_txx + dx_hi, tx5d_hi)
    hw_lo, hw_hi = min(p_hw, max(e_hw, e_hw + dhw_lo)), min(365.0, max(p_hw, e_hw + dhw_hi))
    logger.info("[climate_cube] cmip6 hit (%.4f, %.4f) %s %d -> ucdb=%s d=%.2fkm dTXx=%+.2fC", lat, lng, ssp_param, target_year, st.get_scalar(idx, "ucdb_id"), d_km, dx)
    return {
        "year": target_year, "tx5d_c": m_tx5d, "tx5d_raw_c": r_tx5d,
        "tx5d_low_c": round(max(0.0, tx5d_lo - total_cooling), 4), "tx5d_high_c": round(max(m_tx5d, tx5d_hi - total_cooling), 4),
        "txx_c": m_txx, "txx_raw_c": r_txx,
        "txx_low_c": round(max(0.0, txx_lo - total_cooling), 4), "txx_high_c": round(max(m_txx, txx_hi - total_cooling), 4),
        "delta_tx5d_c": round(d5, 4), "delta_txx_c": round(dx, 4),
        "delta_txx_mean_c": round(bx["mean"] * ssp_scale, 4), "delta_tx5d_mean_c": round(b5["mean"] * ssp_scale, 4),
        "hw_days": m_hw, "hw_days_raw": r_hw,
        "hw_days_low": round(max(0.0, hw_lo - (total_cooling * 3.5)), 1), "hw_days_high": round(max(m_hw, hw_hi - (total_cooling * 3.5)), 1),
        "delta_hw_mean": round(max(0.0, hw_src["mean"] * ssp_scale * hw_per_c), 2),
        "mean_temp_c": m_mean, "mean_temp_raw_c": r_mean,
        "tmean_low_c": round(e_mean + dm_lo - total_cooling, 4), "tmean_high_c": round(max(m_mean, max(p_mean, e_mean + dm_hi) - total_cooling), 4),
        "delta_mean_c": round(dm, 4), "delta_mean_ensemble_mean_c": round(bm["mean"] * ssp_scale, 4),
        "baseline_tx5d_c": round(e_tx5d, 4), "baseline_txx_c": round(e_txx, 4),
        "n_models": n_m, "ensemble_models_used": list(_CUBE_CMIP6_MODELS) if n_m == len(_CUBE_CMIP6_MODELS) else [],
        "ensemble_size": n_m, "ensemble_total": n_m, "spread_method": "nex_gddp_cmip6_v2_intermodel_p10_p90",
        "model_deltas": {}, "source": f"openplanet_cube_cmip6_v2_{n_m}models",
    }

def get_cube_wetbulb_profile(lat: float, lng: float, ssp_param: str, target_year: int, ssp_scale: float, cap_c: float = 35.0) -> Optional[Dict[str, Any]]:
    if ssp_param not in _SUPPORTED_CUBE_SSPS or float(target_year) > _MAX_CUBE_YEAR:
        return None
    hit = _lookup_cube_hit(lat, lng)
    if hit is None:
        return None
    st, idx, d_km = hit
    wb0 = st.get_scalar(idx, "era5_base11_20_wbt_max_p95_c")
    band = st.get_delta_band(idx, ssp_param, target_year, "wbt_tx_p95")
    if wb0 is None or band is None:
        return None
    wb_base = float(wb0)
    delta = max(0.0, band["p50"] * ssp_scale)
    d_lo, d_hi = min(delta, max(0.0, band["p10"] * ssp_scale)), max(delta, max(0.0, band["p90"] * ssp_scale))
    proj = wb_base + delta
    capped = proj > cap_c
    proj = min(proj, cap_c)
    n_m = int(st.get_scalar(idx, "cmip6_n_models") or len(_CUBE_CMIP6_MODELS))
    return {
        "baseline_wb_c": round(min(wb_base, cap_c), 2), "projected_wb_c": round(proj, 2),
        "wbt_low_c": round(min(proj, min(wb_base + d_lo, cap_c)), 2),
        "wbt_high_c": round(max(proj, min(wb_base + d_hi, cap_c)), 2),
        "delta_c": round(delta, 2), "capped": capped,
        "ensemble_size": n_m, "ensemble_total": n_m,
        "source": "openplanet_cube_era5_wbt + cmip6_v2_delta",
    }


def evaluate_txx_crossover(
    s245: Dict[str, float],
    s585: Dict[str, float],
    *,
    year: int = 2050,
    max_gap_c: float = 0.15,
) -> Optional[Dict[str, Any]]:
    """Evaluate 2-tier mid-century TXx median crossover / wide-spread overlap.

    Tier 1 ('parity'):
      - year <= 2050
      - ssp585.txx_p50 - ssp245.txx_p50 <= 0 and abs(diff) <= max_gap_c (0.15 °C)
      - ssp585 strictly higher on mean_p50, tx5d_p50, hw_days; txx_p90 >=
    Tier 2 ('wide_spread'):
      - year <= 2050
      - ssp585.txx_p50 - ssp245.txx_p50 < -max_gap_c
      - ssp585 strictly higher on mean_p50 AND wbt_tx_p95 (when provided)
      - P10–P90 TXx intervals overlap (max(p10_2, p10_5) <= min(p90_2, p90_5))
    Suppressed completely if tas_mean inverts (ssp585.mean_p50 <= ssp245.mean_p50).
    """
    if int(year) > int(_MAX_CUBE_YEAR):
        return None
    txx_diff = float(s585["txx_p50"]) - float(s245["txx_p50"])
    if txx_diff > 0.0:
        return None
    if float(s585["mean_p50"]) <= float(s245["mean_p50"]):
        return None

    t2 = float(s245["txx_p50"])
    t5 = float(s585["txx_p50"])
    m_diff = float(s585["mean_p50"]) - float(s245["mean_p50"])
    x5_diff = float(s585["tx5d_p50"]) - float(s245["tx5d_p50"])
    p90_2 = float(s245["txx_p90"])
    p90_5 = float(s585["txx_p90"])
    hw_2 = float(s245["hw_days"])
    hw_5 = float(s585["hw_days"])

    # Tier 1: minor mid-century parity (<= 0.15 °C)
    if (
        abs(txx_diff) <= max_gap_c
        and float(s585["tx5d_p50"]) > float(s245["tx5d_p50"])
        and float(s585["hw_days"]) > float(s245["hw_days"])
        and float(s585["txx_p90"]) >= float(s245["txx_p90"])
    ):
        is_tie = abs(txx_diff) < 1e-6
        same_1dp = f"{t5:.1f}" == f"{t2:.1f}"
        dp_note = f" (both round to {t5:.1f} °C at 1 decimal)" if same_1dp else ""
        if is_tie:
            lead = (
                f"In {year}, the 12-model ensemble median single-day Peak TXx values match exactly "
                f"(SSP5-8.5: {t5:.2f} °C vs. SSP2-4.5: {t2:.2f} °C){dp_note}."
            )
        else:
            lead = (
                f"In {year}, the 12-model ensemble median single-day Peak TXx under SSP5-8.5 "
                f"({t5:.2f} °C) sits {abs(txx_diff):.2f} °C below SSP2-4.5 ({t2:.2f} °C){dp_note}."
            )
        body = (
            f"{lead} This small mid-century overlap reflects single-day extreme sampling "
            f"variance across models over a 9-year averaging window before forcing pathways "
            f"diverge; broader indicators remain higher under SSP5-8.5 (annual mean {m_diff:+.2f} °C, "
            f"Tx5d {x5_diff:+.2f} °C, TXx P90 {p90_5:.2f} °C vs. {p90_2:.2f} °C, and >P95 "
            f"exceedance days {hw_5:.1f} vs. {hw_2:.1f} d/yr)."
        )
        return {
            "triggered": True,
            "tier": "parity",
            "is_tie": is_tie,
            "year": int(year),
            "txx_diff_c": round(txx_diff, 4),
            "ssp245_txx_c": round(t2, 2),
            "ssp585_txx_c": round(t5, 2),
            "mean_diff_c": round(m_diff, 2),
            "tx5d_diff_c": round(x5_diff, 2),
            "ssp245_txx_p90_c": round(p90_2, 2),
            "ssp585_txx_p90_c": round(p90_5, 2),
            "ssp245_hw_days": round(hw_2, 1),
            "ssp585_hw_days": round(hw_5, 1),
            "text": body,
        }

    # Tier 2: wide inter-model spread (diff < -0.15 °C, monotonic mean + WBT, overlapping P10–P90)
    if txx_diff < -max_gap_c:
        p10_2 = s245.get("txx_p10")
        p10_5 = s585.get("txx_p10")
        wb_2 = s245.get("wbt_p50")
        wb_5 = s585.get("wbt_p50")
        mean_txx_2 = s245.get("txx_mean")
        mean_txx_5 = s585.get("txx_mean")
        if p10_2 is None or p10_5 is None:
            return None
        if wb_2 is not None and wb_5 is not None and float(wb_5) <= float(wb_2):
            return None
        # Require P10–P90 bands to overlap
        if max(float(p10_2), float(p10_5)) > min(p90_2, p90_5):
            return None
        m2_str = f", mean {float(mean_txx_2):.2f} °C" if mean_txx_2 is not None else ""
        m5_str = f", mean {float(mean_txx_5):.2f} °C" if mean_txx_5 is not None else ""
        wb_clause = (
            f" and P95 wet-bulb temperature ({float(wb_5) - float(wb_2):+.2f} °C)"
            if wb_2 is not None and wb_5 is not None
            else ""
        )
        body = (
            f"For {year} (9-year averaging window), median single-day Peak TXx "
            f"under SSP5-8.5 ({t5:.2f} °C; P10 {float(p10_5):.2f} / P90 {p90_5:.2f}{m5_str}) sits "
            f"{abs(txx_diff):.2f} °C below SSP2-4.5 ({t2:.2f} °C; P10 {float(p10_2):.2f} / "
            f"P90 {p90_2:.2f}{m2_str}). Ensemble intervals overlap across both pathways, while "
            f"annual mean temperature ({m_diff:+.2f} °C){wb_clause} remain higher under SSP5-8.5."
        )
        return {
            "triggered": True,
            "tier": "wide_spread",
            "is_tie": False,
            "year": int(year),
            "txx_diff_c": round(txx_diff, 4),
            "ssp245_txx_c": round(t2, 2),
            "ssp585_txx_c": round(t5, 2),
            "ssp245_txx_p10_c": round(float(p10_2), 2),
            "ssp585_txx_p10_c": round(float(p10_5), 2),
            "ssp245_txx_p90_c": round(p90_2, 2),
            "ssp585_txx_p90_c": round(p90_5, 2),
            "mean_diff_c": round(m_diff, 2),
            "tx5d_diff_c": round(x5_diff, 2),
            "ssp245_hw_days": round(hw_2, 1),
            "ssp585_hw_days": round(hw_5, 1),
            "text": body,
        }

    return None


def check_txx_median_crossover(
    lat: float,
    lng: float,
    target_year: int,
    *,
    target_elevation_m: Optional[float] = None,
    max_gap_c: float = 0.15,
) -> Optional[Dict[str, Any]]:
    """Compare native cube SSP2-4.5 vs SSP5-8.5 slices in RAM (zero network calls)."""
    if int(target_year) > int(_MAX_CUBE_YEAR):
        return None
    hit = _lookup_cube_hit(lat, lng)
    if hit is None:
        return None
    st, idx, _ = hit
    e_mean = st.get_scalar(idx, "era5_base11_20_mean_c")
    e_tx5d = st.get_scalar(idx, "era5_base11_20_tx5d_c")
    e_txx = st.get_scalar(idx, "era5_base11_20_txx_c")
    e_hw = st.get_scalar(idx, "era5_base11_20_days_ge_p95_yr")
    e_wb = st.get_scalar(idx, "era5_base11_20_wbt_max_p95_c")
    if any(v is None for v in (e_mean, e_tx5d, e_txx, e_hw)):
        return None
    lapse = _cube_lapse_delta(target_elevation_m, st.get_scalar(idx, "era5_elev_m"))
    p90b = st.get_scalar(idx, "era5_base11_20_p90_c")
    p95b = st.get_scalar(idx, "era5_base11_20_p95_c")

    slices: Dict[str, Dict[str, float]] = {}
    for sc in ("ssp245", "ssp585"):
        bm = st.get_delta_band(idx, sc, target_year, "tas_mean")
        b5 = st.get_delta_band(idx, sc, target_year, "tasmax_tx5d")
        bx = st.get_delta_band(idx, sc, target_year, "tasmax_txx")
        bw = st.get_delta_band(idx, sc, target_year, "wbt_tx_p95")
        if bm is None or b5 is None or bx is None:
            return None
        bp95 = st.get_delta_band(idx, sc, target_year, "tasmax_p95")
        if p90b is not None and p95b is not None and bp95 is not None:
            hw_per_c, hw_src = min(max(18.25 / max(float(p95b) - float(p90b), 0.5), 3.5), 35.0), bp95
        else:
            hw_per_c, hw_src = 3.5, bm
        dhw = max(0.0, float(hw_src["p50"]) * hw_per_c)
        entry: Dict[str, float] = {
            "mean_p50": float(e_mean) + lapse + float(bm["p50"]),
            "tx5d_p50": max(float(e_tx5d) + lapse + float(b5["p50"]), float(e_tx5d) + lapse),
            "txx_p10": max(float(e_txx) + lapse + float(bx["p10"]), float(e_txx) + lapse),
            "txx_p50": max(float(e_txx) + lapse + float(bx["p50"]), float(e_txx) + lapse),
            "txx_p90": max(float(e_txx) + lapse + float(bx["p90"]), float(e_txx) + lapse),
            "txx_mean": max(float(e_txx) + lapse + float(bx["mean"]), float(e_txx) + lapse),
            "hw_days": min(365.0, max(float(e_hw) + dhw, float(e_hw))),
        }
        if e_wb is not None and bw is not None:
            entry["wbt_p50"] = float(e_wb) + max(0.0, float(bw["p50"]))
        slices[sc] = entry

    return evaluate_txx_crossover(slices["ssp245"], slices["ssp585"], year=int(target_year), max_gap_c=max_gap_c)
