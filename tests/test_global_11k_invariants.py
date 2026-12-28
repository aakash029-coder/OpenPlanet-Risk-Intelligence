"""Fast offline global invariant scan over all 11,117 GHS-UCDB urban centres.

Runs in <10s using local parquet files (skips cleanly if absent in minimal CI).
Guards against:
- NaN / Inf values across baseline & delta columns
- P10 <= P50 <= P90 quantile inversions across 2030/2040/2050 x SSP2-4.5/SSP5-8.5
- Baseline TXx < Tx5d inversions
- Cold high-altitude / subarctic cities inheriting high AC ownership (e.g. Lhasa)
- Low-rainfall (< 50 mm Rx1day) cities emitting Sponge-City / pluvial stormwater copy
- Invalid city names or coordinates in ucdb_store
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from climate_engine.api.physics.economics import get_climate_regime
from climate_engine.services.country_vault import get_city_ac_estimate
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store

DATA_DIR = Path(__file__).resolve().parent.parent / "climate_engine" / "data"
CUBE_PATH = DATA_DIR / "climate_cube_11k.parquet"
CITIES_PATH = DATA_DIR / "cities_11k.parquet"


@pytest.mark.skipif(not CUBE_PATH.exists(), reason="climate_cube_11k.parquet not present locally")
def test_cube_11k_numeric_and_quantile_invariants() -> None:
    tbl = pq.read_table(CUBE_PATH)
    n = tbl.num_rows
    assert n == 11117, f"Expected 11,117 cube rows, got {n}"

    # 1. Baseline TXx >= Tx5d and finite core baseline scalars
    mean_arr = np.asarray(tbl["era5_base11_20_mean_c"].to_pylist(), dtype=np.float64)
    p95_arr = np.asarray(tbl["era5_base11_20_p95_c"].to_pylist(), dtype=np.float64)
    tx5d_arr = np.asarray(tbl["era5_base11_20_tx5d_c"].to_pylist(), dtype=np.float64)
    txx_arr = np.asarray(tbl["era5_base11_20_txx_c"].to_pylist(), dtype=np.float64)

    for label, arr in (("mean", mean_arr), ("p95", p95_arr), ("tx5d", tx5d_arr), ("txx", txx_arr)):
        bad = int(np.sum(~np.isfinite(arr)))
        assert bad == 0, f"Found {bad} non-finite values in era5_base11_20_{label}_c"

    inv_tx = int(np.sum(txx_arr < tx5d_arr - 1e-6))
    assert inv_tx == 0, f"Found {inv_tx} cities with baseline TXx < Tx5d"

    # 2. P10 <= P50 <= P90 across all SSPs, horizons, and core variables
    col_names = set(tbl.column_names)
    checked = 0
    for ssp in ("ssp245", "ssp585"):
        for yr in (2030, 2040, 2050):
            for var in ("tasmax_mean", "tasmax_tx5d", "tasmax_txx", "hw_days"):
                c10 = f"d_{ssp}_{yr}_{var}_p10"
                c50 = f"d_{ssp}_{yr}_{var}_p50"
                c90 = f"d_{ssp}_{yr}_{var}_p90"
                if not (c10 in col_names and c50 in col_names and c90 in col_names):
                    continue
                a10 = np.asarray(tbl[c10].to_pylist(), dtype=np.float64)
                a50 = np.asarray(tbl[c50].to_pylist(), dtype=np.float64)
                a90 = np.asarray(tbl[c90].to_pylist(), dtype=np.float64)
                assert int(np.sum(~np.isfinite(a10))) == 0, f"Non-finite in {c10}"
                assert int(np.sum(~np.isfinite(a50))) == 0, f"Non-finite in {c50}"
                assert int(np.sum(~np.isfinite(a90))) == 0, f"Non-finite in {c90}"
                inv_lo = int(np.sum(a10 > a50 + 1e-6))
                inv_hi = int(np.sum(a50 > a90 + 1e-6))
                assert inv_lo == 0, f"{inv_lo} P10 > P50 inversions in {ssp} {yr} {var}"
                assert inv_hi == 0, f"{inv_hi} P50 > P90 inversions in {ssp} {yr} {var}"
                checked += 1
    assert checked >= 18, f"Expected >=18 quantile triplets checked, got {checked}"


@pytest.mark.skipif(
    not (CUBE_PATH.exists() and CITIES_PATH.exists()),
    reason="local 11k parquet files not present",
)
def test_cold_city_ac_gate_and_low_rx1day_flood_guardrail_all_11k() -> None:
    store = get_ucdb_store()
    assert store.rows and len(store.rows) == 11117

    cube = pq.read_table(CUBE_PATH, columns=["ucdb_id", "era5_base11_20_mean_c"])
    mean_by_id = {
        int(uid): float(mt)
        for uid, mt in zip(cube["ucdb_id"].to_pylist(), cube["era5_base11_20_mean_c"].to_pylist())
        if uid is not None and mt is not None
    }

    bad_cold_ac: list[str] = []
    bad_low_rx: list[str] = []
    bad_names = 0
    bad_coords = 0

    for row in store.rows:
        uid = int(row.get("ucdb_id") or 0)
        name = str(row.get("city_name") or "").strip()
        if not name or name == "-":
            bad_names += 1
        lat = row.get("lat")
        lng = row.get("lng")
        if (
            not isinstance(lat, (int, float))
            or not isinstance(lng, (int, float))
            or not math.isfinite(lat)
            or not math.isfinite(lng)
            or abs(lat) > 90
            or abs(lng) > 180
        ):
            bad_coords += 1

        # 1. Cold-city AC gate: mean < 10°C AND utci_hot_days_2020 == 0 => AC <= 0.15
        mt = mean_by_id.get(uid)
        utci = row.get("utci_hot_days_2020")
        if mt is not None and mt < 10.0 and isinstance(utci, (int, float)) and utci <= 0:
            pop = max(1.0, float(row.get("pop_2025") or 1.0))
            gdp = float(row.get("gdp_2020_usd") or row.get("gdp_2025_usd") or 0.0)
            gdp_pc = gdp / pop if gdp > 0 else 8000.0
            iso3 = row.get("iso3")
            koppen = str(row.get("koppen_code") or "Dfb")
            ac_info = get_city_ac_estimate(
                iso3, gdp_pc, get_climate_regime(koppen), mean_temp_c=mt, utci_hot_days=float(utci)
            )
            if float(ac_info["ac_ownership_est"]) > 0.15 + 1e-9:
                bad_cold_ac.append(f"{name}({uid}, {iso3}): AC={ac_info['ac_ownership_est']:.3f}")

        # 2. Low-Rx1day (<50 mm) flood/stormwater guardrail
        rx = row.get("rx1day_mm")
        if isinstance(rx, (int, float)) and rx < 50.0:
            prim = str(row.get("raw_mit_primary") or row.get("mitigation_primary_action") or "").lower()
            reason = str(row.get("raw_mit_reason") or row.get("mitigation_reason") or "").lower()
            if "sponge-city" in prim or "sponge city" in prim or "sponge-city" in reason:
                bad_low_rx.append(f"{name}({uid}, rx={rx}): primary={prim}")
            elif "pluvial" in reason or "stormwater" in reason:
                if "prioritized over stormwater" not in reason:
                    bad_low_rx.append(f"{name}({uid}, rx={rx}): reason={reason[:80]}")

    assert bad_names == 0, f"Found {bad_names} empty/placeholder city names"
    assert bad_coords == 0, f"Found {bad_coords} invalid coordinates"
    assert not bad_cold_ac, f"Cold cities with AC > 15%: {bad_cold_ac[:10]}"
    assert not bad_low_rx, f"Low-Rx1day (<50mm) cities with Sponge-City/pluvial copy: {bad_low_rx[:10]}"
