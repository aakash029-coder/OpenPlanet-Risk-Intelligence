#!/usr/bin/env python3
"""
etl/cleanup_cities_11k_p2.py — Reproducible P2 dataset & ETL integrity cleanup.

Fixes applied deterministically to `climate_engine/data/cities_11k.parquet`
(no fabricated physics constants, no silent defaults):
  1. Replace 14 placeholder/corrupted city names (13 '-' + 1 'АЗС') using
     documented OpenStreetMap / Nominatim reverse-geocoding results.
  2. Separate French overseas departments currently tagged as 'FRA' into their
     official ISO 3166-1 alpha-3 codes (REU, MTQ, MYT, GUF) and verify matching
     INSEE-sourced entries exist in `climate_engine/data/socio_vault.json`.
  3. Eliminate silent ws_val=1.5 / +30% / canopy_water_warning=False defaults
     on the 1,724 rows lacking WRI Aqueduct 4.0 water-stress coverage:
       - water_stress_status = 'unknown' (vs 'known')
       - water_stress_label  = 'Unknown / No Aqueduct Coverage'
       - canopy_water_warning = None (nullable boolean; never assumed safe)
       - mitigation_reason explicitly states Aqueduct coverage is unavailable
  4. Enforce physical open-land canopy ceiling across all 11,117 rows:
       built_frac_2025*100 + current_tree_canopy_pct + max_feasible_canopy_increase_pct <= 100.0
     (floored to 0.1% precision so rounding never exceeds 100.0%).
  5. Flag extreme density outliers (>60,000/km² or <10% built with >25,000/km²)
     via `density_anomaly_flag` without inventing replacement areas/populations.
  6. Generate deterministic, collision-free `export_slug` values:
       <ascii-slug(city_name)>-<iso3>-<ucdb_id>
     and assert 11,117 / 11,117 unique values.
  7. Audit 2020 -> 2025 GDP scaling ratio consistency and print before/after summary.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PARQUET_PATH = ROOT / "climate_engine" / "data" / "cities_11k.parquet"
VAULT_PATH = ROOT / "climate_engine" / "data" / "socio_vault.json"

# Documented reverse-geocoding fixes (Nominatim OSM, zoom 10-14, 2026-12-24;
# id=6879 verified 7.8 km south of ucdb_id=6820 Tenth Of Ramadan in Ash Sharqia;
# id=5974 verified 11.0 km from ucdb_id=6046 Malemba-Nkulu in Haut-Lomami).
BAD_NAME_FIXES: dict[str, tuple[str, str]] = {
    "7706": ("Petropavlovsk-Kamchatsky", "OSM Nominatim z10/z14 (node 'АЗС' was a gas station inside Petropavlovsk-Kamchatsky)"),
    "4893": ("Modyam", "OSM Nominatim z13 (village Modyam, Gaissan, Blue Nile, Sudan)"),
    "6879": ("10th of Ramadan South", "OSM/JRC spatial match (7.8 km S of ucdb_id=6820 Tenth Of Ramadan; Nominatim returned generic 'Cairo')"),
    "316": ("Ankoronga", "OSM Nominatim z13 (village Ankoronga, Toliara II, Madagascar)"),
    "6708": ("Gosairhat", "OSM Nominatim z13 (town Goshairhat / county Gosairhat Upazila, Bangladesh)"),
    "11058": ("Kochadhamin", "OSM Nominatim z10/z13 (county Kochadhamin, Kishanganj, Bihar, India)"),
    "3147": ("Nawa-i-Barakzayi", "OSM Nominatim z10 (county Nawa-i-Barakzayi, Helmand, Afghanistan)"),
    "5974": ("Haut-Lomami", "OSM Nominatim z10/z14 (province Haut-Lomami; 11.0 km from Malemba-Nkulu, DRC)"),
    "10480": ("Pakri Dayal", "OSM Nominatim z10 (county Pakri Dayal, East Champaran, Bihar, India)"),
    "5740": ("Dilla", "OSM Nominatim z10 (city Dilla, Gedeo, South Ethiopia Regional State)"),
    "7339": ("Fotehpur", "OSM Nominatim z13 (village Fotehpur, Zakiganj Upazila, Sylhet, Bangladesh)"),
    "7014": ("Ajaokuta", "OSM Nominatim z10 (town Ajaokuta, Kogi State, Nigeria)"),
    "4887": ("Kapanga", "OSM Nominatim z10 (county Kapanga, Lualaba, DRC)"),
    "4116": ("Mudula", "OSM Nominatim z13 (town Mudula, Tembaro Special Woreda, Ethiopia)"),
}

# French overseas departments -> official ISO 3166-1 alpha-3 codes
TERRITORY_ISO3_OVERRIDES: dict[str, str] = {
    "Réunion": "REU",
    "Martinique": "MTQ",
    "French Guiana": "GUF",
    "Mayotte": "MYT",
    "Guadeloupe": "GLP",
}


def _ascii_slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "location"


def _compute_export_slug(city_name: str, iso3: str, ucdb_id: int | str) -> str:
    city_s = _ascii_slug(city_name)
    iso_s = _ascii_slug(iso3)
    id_s = str(int(float(str(ucdb_id))))
    return f"{city_s}-{iso_s}-{id_s}"


def _clean_row_mitigation(row: pd.Series) -> tuple[str, str, float, bool | None, str]:
    ws = row["water_stress_score"]
    ws_known = pd.notna(ws)
    ws_val = float(ws) if ws_known else None
    ws_status = "known" if ws_known else "unknown"
    ws_label = (
        str(row["water_stress_label"]).strip()
        if ws_known and pd.notna(row.get("water_stress_label")) and str(row.get("water_stress_label")).strip() != "No Data"
        else "Unknown / No Aqueduct Coverage"
    )
    if ws_known and ws_label == "Unknown / No Aqueduct Coverage":
        # Derive Aqueduct standard bin label if missing
        if ws_val < 1.0:
            ws_label = "Low (<10%)"
        elif ws_val < 2.0:
            ws_label = "Low-Medium (10-20%)"
        elif ws_val < 3.0:
            ws_label = "Medium-High (20-40%)"
        elif ws_val < 4.0:
            ws_label = "High (40-80%)"
        else:
            ws_label = "Extremely High (>80%)"

    canopy_pct = float(row["current_tree_canopy_pct"]) if pd.notna(row["current_tree_canopy_pct"]) else 0.0
    built_f = float(row["built_frac_2025"]) if pd.notna(row["built_frac_2025"]) else 0.0
    built_pct = built_f * 100.0
    albedo = float(row["current_surface_albedo"]) if pd.notna(row["current_surface_albedo"]) else 0.15
    rx_mm = float(row["rx1day_mm"]) if pd.notna(row["rx1day_mm"]) else None
    dom_flood = str(row.get("dominant_flood_type") or "Low / Localized")
    rfr = float(row["riverine_flood_risk_score"]) if pd.notna(row["riverine_flood_risk_score"]) else 0.0
    cfr = float(row["coastal_flood_risk_score"]) if pd.notna(row["coastal_flood_risk_score"]) else 0.0
    pfr = float(row["pluvial_flood_risk_score"]) if pd.notna(row["pluvial_flood_risk_score"]) else 0.0
    high_flood = max(rfr, cfr, pfr) >= 3.0

    # Strict physical open-land bound: floor to 0.1% so sum <= 100.0
    open_land_pct = max(0.0, 100.0 - built_pct - canopy_pct)
    open_land_cap = math.floor(open_land_pct * 10.0) / 10.0

    if ws_known:
        canopy_warn: bool | None = bool(ws_val >= 3.0)
        ws_cap = 10.0 if ws_val >= 4.0 else (15.0 if ws_val >= 3.0 else 30.0)
        max_canopy_inc = round(min(ws_cap, open_land_cap), 1)
        reason = str(row.get("mitigation_reason") or "")
    else:
        # Unknown Aqueduct coverage: do NOT fabricate ws_val=1.5 or claim safe irrigation
        canopy_warn = None
        max_canopy_inc = round(min(30.0, open_land_cap), 1)
        ws_note = "Aqueduct 4.0 water-stress coverage is unavailable for this coordinate (cap reflects open land only)"
        if high_flood:
            rx_part = f"Rx1day {rx_mm:.0f} mm, " if rx_mm is not None else ""
            reason = (
                f"Elevated {dom_flood.lower()} flood risk ({rx_part}{built_pct:.0f}% built surface); "
                f"{ws_note}. Bioswales, permeable parks, and targeted shade cut heat and stormwater runoff."
            )
        elif canopy_pct < 20.0:
            reason = (
                f"Current tree canopy is {canopy_pct:.1f}%; {ws_note}. "
                f"Verify local water availability before mass irrigation-dependent planting."
            )
        else:
            reason = (
                f"Tree canopy is {canopy_pct:.1f}% (albedo {albedo:.3f}); {ws_note}. "
                f"Prioritize preserving existing shade cover and upgrading dark roofs in dense hotspots."
            )

    return ws_status, ws_label, max_canopy_inc, canopy_warn, reason


def main() -> None:
    df = pd.read_parquet(PARQUET_PATH)
    df["ucdb_id"] = df["ucdb_id"].astype(str)

    # ── Before counts ────────────────────────────────────────────────────────
    before_bad = int(df["city_name"].isin(["-", "АЗС"]).sum())
    before_fra_dom = int(df["country_name"].isin(TERRITORY_ISO3_OVERRIDES.keys()).sum())
    before_ws_null = int(df["water_stress_score"].isna().sum())
    before_canopy_viol = int(
        (df["built_frac_2025"].fillna(0.0) * 100.0 + df["current_tree_canopy_pct"].fillna(0.0) + df["max_feasible_canopy_increase_pct"].fillna(0.0) > 100.0).sum()
    )
    old_slugs = (df["city_name"].astype(str) + "-" + df["country_name"].astype(str)).map(_ascii_slug)
    before_slug_coll = int(old_slugs.duplicated(keep=False).sum())

    # ── 1. Fix 14 placeholder / corrupted city names ─────────────────────────
    renamed: list[tuple[str, str, str, str]] = []
    for uid, (new_name, source) in BAD_NAME_FIXES.items():
        mask = df["ucdb_id"] == uid
        if mask.sum() == 1:
            old_name = str(df.loc[mask, "city_name"].iloc[0])
            if old_name != new_name:
                df.loc[mask, "city_name"] = new_name
                renamed.append((uid, old_name, new_name, source))

    # ── 2. Separate French overseas departments from FRA ─────────────────────
    iso_changes = 0
    for country, new_iso3 in TERRITORY_ISO3_OVERRIDES.items():
        mask = (df["country_name"] == country) & (df["iso3"] != new_iso3)
        cnt = int(mask.sum())
        if cnt:
            df.loc[mask, "iso3"] = new_iso3
            iso_changes += cnt

    # Verify socio_vault.json has explicit entries for all active DOM ISO3 codes
    with VAULT_PATH.open() as f:
        vault = json.load(f)
    active_dom_codes = sorted(set(df.loc[df["country_name"].isin(TERRITORY_ISO3_OVERRIDES.keys()), "iso3"]))
    missing_vault = [c for c in active_dom_codes if c not in vault or vault[c].get("death_rate") is None]
    if missing_vault:
        raise RuntimeError(f"Missing socio_vault.json entries for DOM ISO3 codes: {missing_vault}")

    # ── 3 & 4. Water-stress status + strict open-land canopy ceiling ─────────
    statuses, labels, caps, warns, reasons = [], [], [], [], []
    for _, row in df.iterrows():
        st, lbl, cap, warn, rsn = _clean_row_mitigation(row)
        statuses.append(st)
        labels.append(lbl)
        caps.append(cap)
        warns.append(warn)
        reasons.append(rsn)

    df["water_stress_status"] = statuses
    df["water_stress_label"] = labels
    df["max_feasible_canopy_increase_pct"] = pd.Series(caps, index=df.index, dtype="float64")
    df["canopy_water_warning"] = pd.Series(warns, index=df.index, dtype="boolean")
    df["mitigation_reason"] = reasons

    # ── 5. Density anomaly flag (no fabricated area/pop edits) ───────────────
    dens = df["pop_2025"] / df["area_km2"].clip(lower=0.1)
    built_f = df["built_frac_2025"].fillna(0.0)
    df["density_anomaly_flag"] = ((dens > 60_000.0) | ((dens > 25_000.0) & (built_f < 0.10))).astype(bool)

    # ── 6. Collision-free export_slug ────────────────────────────────────────
    df["export_slug"] = [
        _compute_export_slug(c, iso, uid)
        for c, iso, uid in zip(df["city_name"], df["iso3"], df["ucdb_id"])
    ]
    assert df["export_slug"].nunique() == len(df), "export_slug collision detected!"

    # ── Save parquet ─────────────────────────────────────────────────────────
    df.to_parquet(PARQUET_PATH, index=False)

    # ── After counts ─────────────────────────────────────────────────────────
    after_bad = int(df["city_name"].isin(["-", "АЗС"]).sum())
    after_canopy_viol = int(
        (df["built_frac_2025"].fillna(0.0) * 100.0 + df["current_tree_canopy_pct"].fillna(0.0) + df["max_feasible_canopy_increase_pct"].fillna(0.0) > 100.001).sum()
    )
    after_slug_coll = int(df["export_slug"].duplicated(keep=False).sum())
    after_unknown_ws = int((df["water_stress_status"] == "unknown").sum())
    after_unknown_warn_nonnull = int(df.loc[df["water_stress_status"] == "unknown", "canopy_water_warning"].notna().sum())
    density_flagged = int(df["density_anomaly_flag"].sum())

    print("=== P2 DATASET CLEANUP SUMMARY ===")
    print(f"Rows: {len(df)} | Cols: {len(df.columns)} | Size: {PARQUET_PATH.stat().st_size / (1024*1024):.2f} MB")
    print(f"Bad city names ('-' / 'АЗС'): {before_bad} -> {after_bad} (renamed {len(renamed)})")
    for uid, old, new, src in renamed:
        print(f"  - id={uid}: {old!r} -> {new!r} [{src}]")
    print(f"French DOM ISO3 separated: {iso_changes} rows (active codes: {active_dom_codes}, total DOM rows: {before_fra_dom})")
    print(f"Water-stress null rows: {before_ws_null} -> status='unknown': {after_unknown_ws} | non-null warning: {after_unknown_warn_nonnull}")
    print(f"Canopy open-land violations (>100%): {before_canopy_viol} -> {after_canopy_viol}")
    print(f"Export slug collisions: {before_slug_coll} rows -> {after_slug_coll} rows ({df['export_slug'].nunique()} unique)")
    print(f"Density anomaly rows flagged: {density_flagged}")

    print("\n=== GDP 2020->2025 SCALING AUDIT ===")
    for name in ["London", "Cairo", "La Paz", "Tromsø", "Tokyo", "Paris"]:
        sub = df[df["city_name"] == name][["ucdb_id", "city_name", "country_name", "iso3", "pop_2025", "wb_nom_year", "wb_ppp2017_to_nom_ratio", "gdp_latest_nominal_usd", "gdp_per_capita_nominal_usd"]]
        for _, r in sub.iterrows():
            recomp = r["gdp_latest_nominal_usd"] / r["pop_2025"]
            print(f"  {r['city_name']}, {r['country_name']} ({r['iso3']}, id={r['ucdb_id']}): yr={int(r['wb_nom_year'])} ratio={r['wb_ppp2017_to_nom_ratio']:.4f} gdp_pc=${r['gdp_per_capita_nominal_usd']:,.1f} (recomp=${recomp:,.1f})")

    male = df[df["ucdb_id"] == "165"].iloc[0]
    print(f"\nMalé (id=165): pop={male['pop_2025']:,.0f}, area={male['area_km2']} km², dens={male['pop_2025']/male['area_km2']:,.0f}/km², flag={male['density_anomaly_flag']}, koppen={male['koppen_code']}, ws_status={male['water_stress_status']}")


if __name__ == "__main__":
    main()
