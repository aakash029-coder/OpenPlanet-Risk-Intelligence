#!/usr/bin/env python3
"""
scripts/audit_dataset.py — Repeatable Offline Data Integrity & Biome Audit.

Checks all 11,117 GHS-UCDB urban centres in `climate_engine/data/cities_11k.parquet`
(when present locally), all country entries in `climate_engine/data/socio_vault.json`,
and runs offline edge-case biome stress tests across core physics functions.

Exit codes:
    0 — All invariants passed (warnings may be logged for non-blocking metadata gaps).
    1 — One or more critical data integrity or physics crash invariants failed.

Usage:
    python scripts/audit_dataset.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PARQUET_PATH = ROOT / "climate_engine" / "data" / "cities_11k.parquet"
SOCIO_VAULT_PATH = ROOT / "climate_engine" / "data" / "socio_vault.json"


def _is_finite(val: object) -> bool:
    if val is None or isinstance(val, bool):
        return False
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def audit_socio_vault() -> tuple[list[str], list[str]]:
    """Validate every country entry in socio_vault.json."""
    errors: list[str] = []
    warnings: list[str] = []

    if not SOCIO_VAULT_PATH.exists():
        errors.append(f"Missing required dataset: {SOCIO_VAULT_PATH}")
        return errors, warnings

    vault = json.loads(SOCIO_VAULT_PATH.read_text(encoding="utf-8"))
    if not isinstance(vault, dict) or len(vault) == 0:
        errors.append("socio_vault.json is empty or not a JSON object")
        return errors, warnings

    bad_death_rate = 0
    bad_gdp_pc = 0
    missing_fields: list[str] = []

    for iso3, entry in vault.items():
        if not isinstance(iso3, str) or len(iso3.strip()) != 3:
            errors.append(f"Invalid ISO3 key in socio_vault.json: {iso3!r}")
            continue
        if not isinstance(entry, dict):
            errors.append(f"Non-dict entry for {iso3} in socio_vault.json")
            continue

        dr = entry.get("death_rate")
        if dr is not None:
            if not _is_finite(dr) or float(dr) <= 0:
                bad_death_rate += 1
                errors.append(f"socio_vault[{iso3}].death_rate invalid: {dr!r}")
        else:
            missing_fields.append(f"{iso3}:death_rate")

        gdp_pc = entry.get("gdp_per_capita")
        if gdp_pc is not None:
            if not _is_finite(gdp_pc) or float(gdp_pc) < 0:
                bad_gdp_pc += 1
                errors.append(f"socio_vault[{iso3}].gdp_per_capita invalid: {gdp_pc!r}")

        for pct_key in ("pct_over65", "pct_under15"):
            pv = entry.get(pct_key)
            if pv is not None and (not _is_finite(pv) or not (0.0 <= float(pv) <= 100.0)):
                errors.append(f"socio_vault[{iso3}].{pct_key} out of [0,100]: {pv!r}")

    if missing_fields:
        warnings.append(
            f"socio_vault.json: {len(missing_fields)} missing optional/null death_rate entries "
            f"(first 5: {missing_fields[:5]})"
        )
    print(f"[audit] socio_vault.json: {len(vault)} entries | bad_dr={bad_death_rate} | bad_gdp_pc={bad_gdp_pc}")
    return errors, warnings


def audit_parquet(socio_iso3: set[str]) -> tuple[list[str], list[str]]:
    """Validate all 11,117 urban centres in cities_11k.parquet."""
    errors: list[str] = []
    warnings: list[str] = []

    if not PARQUET_PATH.exists():
        warnings.append(
            f"cities_11k.parquet not present locally ({PARQUET_PATH.name} is gitignored/R2-backed); "
            "skipping parquet scan."
        )
        print("[audit] cities_11k.parquet: SKIPPED (not present locally)")
        return errors, warnings

    import numpy as np
    import pandas as pd

    df = pd.read_parquet(PARQUET_PATH)
    n_rows = len(df)
    print(f"[audit] cities_11k.parquet: {n_rows:,} rows × {len(df.columns)} columns")

    # 1. Duplicate IDs
    if "ucdb_id" in df.columns:
        dups = int(df["ucdb_id"].duplicated().sum())
        if dups > 0:
            errors.append(f"Duplicate ucdb_id values: {dups}")

    # 2. Empty city/country names
    for col in ("city_name", "country_name"):
        if col in df.columns:
            empty = int(df[col].isna().sum() + (df[col].astype(str).str.strip() == "").sum())
            if empty > 0:
                errors.append(f"Empty/null {col} rows: {empty}")

    # 3. Coordinate validity + Null Island
    lat = pd.to_numeric(df["lat"], errors="coerce")
    lng = pd.to_numeric(df["lng"], errors="coerce")
    bad_lat = int((lat.isna() | ~np.isfinite(lat) | (lat < -90) | (lat > 90)).sum())
    bad_lng = int((lng.isna() | ~np.isfinite(lng) | (lng < -180) | (lng > 180)).sum())
    null_island = int(((lat.abs() < 0.001) & (lng.abs() < 0.001)).sum())
    if bad_lat:
        errors.append(f"Invalid lat rows: {bad_lat}")
    if bad_lng:
        errors.append(f"Invalid lng rows: {bad_lng}")
    if null_island:
        errors.append(f"Null Island (0,0) rows: {null_island}")

    # 4. Strictly positive required fields
    for col in ("pop_2025", "area_km2", "gdp_latest_nominal_usd"):
        if col in df.columns:
            s = pd.to_numeric(df[col], errors="coerce")
            bad = int((s.isna() | ~np.isfinite(s) | (s <= 0)).sum())
            if bad > 0:
                errors.append(f"Invalid/non-positive {col} rows: {bad}")

    # 5. Infinite values across all numeric columns
    num_cols = df.select_dtypes(include=[np.number]).columns
    inf_cols = {}
    for col in num_cols:
        inf_cnt = int(np.isinf(df[col].to_numpy(dtype=float, na_value=0.0)).sum())
        if inf_cnt > 0:
            inf_cols[col] = inf_cnt
    if inf_cols:
        errors.append(f"Infinite values found in numeric columns: {inf_cols}")

    # 6. Bounded fractions & percentages
    if "built_frac_2025" in df.columns:
        bf = pd.to_numeric(df["built_frac_2025"], errors="coerce").dropna()
        out_bf = int(((bf < 0.0) | (bf > 1.0)).sum())
        if out_bf > 0:
            errors.append(f"built_frac_2025 outside [0, 1]: {out_bf}")

    for pct_col in ("current_tree_canopy_pct", "current_grass_shrub_pct", "current_bare_pct"):
        if pct_col in df.columns:
            s = pd.to_numeric(df[pct_col], errors="coerce").dropna()
            out_p = int(((s < 0.0) | (s > 100.0)).sum())
            if out_p > 0:
                errors.append(f"{pct_col} outside [0, 100]: {out_p}")

    for cap_col in ("max_feasible_canopy_increase_pct", "paintable_roof_fraction_cap"):
        if cap_col in df.columns:
            s = pd.to_numeric(df[cap_col], errors="coerce").dropna()
            neg = int((s < 0.0).sum())
            if neg > 0:
                errors.append(f"Negative values in {cap_col}: {neg}")

    # 7. ISO3 coverage vs socio_vault.json
    if "iso3" in df.columns:
        missing_iso = int((df["iso3"].isna() | (df["iso3"].astype(str).str.strip() == "")).sum())
        if missing_iso > 0:
            warnings.append(f"cities_11k.parquet: {missing_iso} rows with missing iso3")
        parquet_iso3 = {
            str(x).strip().upper()
            for x in df["iso3"].dropna().unique()
            if str(x).strip()
        }
        unmatched = sorted(parquet_iso3 - socio_iso3)
        if unmatched:
            warnings.append(
                f"ISO3 codes in parquet missing from socio_vault.json ({len(unmatched)}): {unmatched[:10]}"
            )
        print(
            f"[audit] ISO3 coverage: {len(parquet_iso3)} unique in parquet | "
            f"{len(unmatched)} absent from socio_vault.json"
        )

    return errors, warnings


def audit_biome_edge_cases() -> tuple[list[str], list[str]]:
    """Offline stress test of core physics functions across extreme global biomes."""
    from climate_engine.api.physics.climate_intelligence import (
        classify_climate_intelligence,
        compute_biome_cooling,
    )
    from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
    from climate_engine.api.physics.mortality import _gasparrini_mortality
    from climate_engine.api.physics.wetbulb import _stull_wetbulb

    errors: list[str] = []
    warnings: list[str] = []

    cases = [
        # (label, lat, koppen, pop, gdp_usd, dr, t_mean, tx5d, hw_days, p95, rh, built_pct)
        ("Chennai (Hot Humid)", 13.04, "Aw", 11_466_400, 6.67e10, 6.59, 28.7, 40.3, 21.0, 37.5, 87.0, 21.1),
        ("Cairo (Hot Arid)", 30.07, "BWh", 25_230_325, 5.87e10, 5.51, 23.8, 41.9, 36.0, 39.0, 58.0, 22.5),
        ("Pune (Tropical Savanna)", 18.52, "Aw", 6_674_000, 2.67e10, 6.59, 25.7, 40.6, 24.0, 38.2, 91.0, 22.5),
        ("Reykjavik (Subpolar Oceanic)", 64.14, "Cfc", 230_000, 1.5e10, 6.8, 5.2, 17.5, 5.0, 15.0, 75.0, 12.0),
        ("La Paz (High-Altitude)", -16.50, "Cwb", 1_900_000, 8.0e9, 6.2, 9.4, 21.5, 10.0, 19.5, 65.0, 18.0),
        ("Sydney (Southern Coastal)", -33.87, "Cfa", 5_300_000, 3.2e11, 6.5, 18.5, 36.2, 14.0, 33.0, 72.0, 24.0),
        ("Timbuktu (Small Extreme Arid)", 16.77, "BWh", 55_000, 6.0e7, 9.1, 30.2, 46.8, 45.0, 44.0, 38.0, 8.0),
        ("Singapore (Equatorial Megacity)", 1.35, "Af", 5_900_000, 4.5e11, 5.1, 27.8, 34.8, 22.0, 33.5, 89.0, 35.0),
    ]

    for label, lat, koppen, pop, gdp, dr, t_mean, tx5d, hw, p95, rh, built in cases:
        try:
            ci = classify_climate_intelligence(
                lat=lat,
                ann_mean_c=t_mean,
                rh_p95=rh,
                p95_temp_c=p95,
            )
            cooling = compute_biome_cooling(
                ci,
                canopy_pct=10.0,
                cool_roof_pct=11.0,
                rh_p95=rh,
                precise_koppen_code=koppen,
                lat=lat,
            )
            cool_c = float(cooling["dry_cooling_c"])
            wbt_cool_c = float(cooling["wbt_cooling_c"])
            deaths = _gasparrini_mortality(
                pop=pop,
                baseline_death_rate_per1000=dr,
                temp_excess_c=max(0.0, tx5d - p95),
                hw_days=hw,
                vulnerability_multiplier=1.0,
            )
            econ = compute_hybrid_economic_breakdown(
                city_gdp=gdp,
                t_mean=t_mean,
                tx5d=tx5d,
                hw_days=hw,
                gdp_per_capita=gdp / pop,
                koppen_code=koppen,
                built_up_pct=built,
            )
            wbt = _stull_wetbulb(temp_c=tx5d, rh_pct=rh)
            vals = [cool_c, wbt_cool_c, deaths, econ["total_loss_usd"], wbt.wbt_celsius]
            if any(not _is_finite(v) or float(v) < 0 for v in vals):
                errors.append(f"{label}: invalid non-finite/negative output: {vals}")
        except Exception as exc:
            errors.append(f"{label}: raised {type(exc).__name__}: {exc}")

    print(f"[audit] Biome edge-case stress tests: {len(cases)} cities tested")
    return errors, warnings


def main() -> int:
    all_errors: list[str] = []
    all_warnings: list[str] = []

    sv_err, sv_warn = audit_socio_vault()
    all_errors.extend(sv_err)
    all_warnings.extend(sv_warn)

    socio_iso3: set[str] = set()
    if SOCIO_VAULT_PATH.exists():
        socio_iso3 = {
            k.strip().upper()
            for k in json.loads(SOCIO_VAULT_PATH.read_text(encoding="utf-8")).keys()
        }

    pq_err, pq_warn = audit_parquet(socio_iso3)
    all_errors.extend(pq_err)
    all_warnings.extend(pq_warn)

    bm_err, bm_warn = audit_biome_edge_cases()
    all_errors.extend(bm_err)
    all_warnings.extend(bm_warn)

    for w in all_warnings:
        print(f"WARN: {w}")
    for e in all_errors:
        print(f"ERROR: {e}")

    if all_errors:
        print(f"\nFAILED: {len(all_errors)} critical error(s), {len(all_warnings)} warning(s).")
        return 1
    print(f"\nPASSED: 0 critical errors, {len(all_warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
