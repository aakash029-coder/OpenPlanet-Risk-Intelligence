import math
import shutil
import numpy as np
import pandas as pd
from pathlib import Path

PARQUET_PATH = Path("climate_engine/data/cities_11k.parquet")
BACKUP_PATH = Path("data/etl/cities_11k_raw_backup.parquet")
CANOPY_CSV = Path("data/etl/gee_canopy_albedo_11k.csv")
WATER_CSV = Path("data/etl/gee_water_pluvial_11k.csv")

# 1. Backup raw parquet once
if not BACKUP_PATH.exists():
    shutil.copy2(PARQUET_PATH, BACKUP_PATH)
    print(f"Backed up raw parquet to {BACKUP_PATH}")

# 2. Load & filter to exact 11,117 cities
base = pd.read_parquet(PARQUET_PATH)
base = base[base["gdp_latest_nominal_usd"].notna()].copy()
base["ucdb_id"] = base["ucdb_id"].astype(str)

canopy = pd.read_csv(CANOPY_CSV)
canopy["ucdb_id"] = canopy["ucdb_id"].astype(str)
canopy = canopy.drop_duplicates(subset=["ucdb_id"], keep="last")

water = pd.read_csv(WATER_CSV)
water["ucdb_id"] = water["ucdb_id"].astype(str)
water = water.drop_duplicates(subset=["ucdb_id"], keep="last")

# Drop any existing columns that we are about to merge (safe re-runs)
merge_cols = [c for c in canopy.columns if c != "ucdb_id"] + [c for c in water.columns if c != "ucdb_id"]
base = base.drop(columns=[c for c in merge_cols if c in base.columns], errors="ignore")

df = base.merge(canopy, on="ucdb_id", how="left").merge(water, on="ucdb_id", how="left")

# 3. Clean Aqueduct sentinel values (-9999 -> NaN)
aq_num_cols = [
    "water_stress_score", "water_depletion_score", "drought_risk_score",
    "riverine_flood_risk_score", "coastal_flood_risk_score", "overall_water_risk_score"
]
for col in aq_num_cols:
    df[col] = pd.to_numeric(df[col], errors="coerce")
    df.loc[df[col] < 0, col] = np.nan

# 4. Compute Pluvial (Monsoon/Drainage) Flood Risk Score (0-5)
# Combines 5-yr max 1-day rainfall (Rx1day) with impervious built surface fraction
rx = df["rx1day_mm"].fillna(df["rx1day_mm"].median())
built = df["built_frac_2025"].fillna(0.4).clip(0.05, 1.0)
rain_norm = (rx / 150.0).clip(0.0, 1.0)
imp_norm = ((built - 0.10) / 0.70).clip(0.15, 1.0)
df["pluvial_flood_risk_score"] = (5.0 * (0.70 * rain_norm + 0.30 * imp_norm)).round(2)

# 5. Compute Dominant Flood Type, Mitigation Plan, Reason & Slider Constraints
def build_mitigation(row):
    ws = row["water_stress_score"]
    ws_known = pd.notna(ws)
    ws_val = float(ws) if ws_known else None
    ws_status = "known" if ws_known else "unknown"
    ws_label = (
        str(row["water_stress_label"]).strip()
        if ws_known and pd.notna(row.get("water_stress_label"))
        else "Unknown / No Aqueduct Coverage"
    )
    canopy_pct = float(row["current_tree_canopy_pct"]) if pd.notna(row["current_tree_canopy_pct"]) else 15.0
    albedo = float(row["current_surface_albedo"]) if pd.notna(row["current_surface_albedo"]) else 0.15
    built_f = float(row["built_frac_2025"]) if pd.notna(row["built_frac_2025"]) else 0.45
    built_pct = built_f * 100.0
    rx_mm = float(row["rx1day_mm"]) if pd.notna(row["rx1day_mm"]) else 60.0

    rfr = float(row["riverine_flood_risk_score"]) if pd.notna(row["riverine_flood_risk_score"]) else 0.0
    cfr = float(row["coastal_flood_risk_score"]) if pd.notna(row["coastal_flood_risk_score"]) else 0.0
    pfr = float(row["pluvial_flood_risk_score"]) if pd.notna(row["pluvial_flood_risk_score"]) else 0.0

    # Dominant flood type
    high_floods = []
    if pfr >= 3.0:
        high_floods.append("Pluvial")
    if rfr >= 3.0:
        high_floods.append("Riverine")
    if cfr >= 3.0:
        high_floods.append("Coastal")
    dom_flood = " & ".join(high_floods) if high_floods else "Low / Localized"

    high_flood = max(rfr, cfr, pfr) >= 3.0

    # Physical open-land constraint: built_pct + current_tree_canopy_pct + max_canopy_inc <= 100.0
    open_land_pct = max(0.0, 100.0 - built_pct - canopy_pct)
    open_land_cap = math.floor(open_land_pct * 10.0) / 10.0

    # Slider constraints — never fabricate ws_val=1.5 when Aqueduct 4.0 has no coverage
    canopy_warn = (ws_val >= 3.0) if ws_known else None
    if ws_known:
        ws_cap = 10.0 if ws_val >= 4.0 else (15.0 if ws_val >= 3.0 else 30.0)
    else:
        ws_cap = 30.0
    max_canopy_inc = round(min(ws_cap, open_land_cap), 1)
    roof_cap = round(min(0.60, built_f * 0.50), 2)

    ws_note = (
        f"baseline water stress is {ws_val:.1f}/5"
        if ws_known
        else "Aqueduct 4.0 water-stress coverage is unavailable for this coordinate"
    )

    # Action + Reason
    if ws_known and ws_val >= 3.0 and high_flood:
        primary = "Cool Roofs & Sponge-City Drainage"
        secondary = "Drought-Tolerant Shade Corridors"
        priority = "Critical"
        reason = (
            f"Baseline water stress is high ({ws_val:.1f}/5) and surface albedo is {albedo:.3f}, "
            f"making mass tree planting water-intensive. Meanwhile, {dom_flood.lower()} flood exposure "
            f"(Rx1day {rx_mm:.0f} mm over {built_pct:.0f}% built surface) demands reflective roofs paired with permeable stormwater drainage."
        )
    elif ws_known and ws_val >= 3.0:
        primary = "Cool Roofs & High-Albedo Surfaces"
        secondary = "Native Drought-Tolerant Urban Trees"
        priority = "High"
        reason = (
            f"Baseline water stress is high ({ws_val:.1f}/5) with low surface albedo ({albedo:.3f}). "
            f"Mass urban forestry requires heavy irrigation here; reflective roofs and pavements deliver immediate heat reduction with zero water demand."
        )
    elif high_flood:
        primary = "Sponge-City & Permeable Green Infrastructure"
        secondary = "Urban Tree Canopy Expansion" if canopy_pct < 25 else "Cool Roof Retrofits"
        priority = "High"
        reason = (
            f"Elevated {dom_flood.lower()} flood risk (Rx1day {rx_mm:.0f} mm, {built_pct:.0f}% built surface); "
            f"{ws_note}. Bioswales, permeable parks, and shade trees cut both urban heat and stormwater runoff."
        )
    elif canopy_pct < 20.0:
        primary = "Urban Tree Canopy Expansion"
        secondary = "Cool Roofs on High-Density Blocks"
        priority = "Moderate"
        reason = (
            f"Current tree canopy is only {canopy_pct:.1f}%; {ws_note}. "
            f"Expanding urban shade trees where open land allows provides dual cooling via shade and evapotranspiration."
        )
    else:
        primary = "Targeted Cool Roofs & Canopy Preservation"
        secondary = "Permeable Pavements"
        priority = "Standard"
        reason = (
            f"Tree canopy is {canopy_pct:.1f}%; {ws_note}. "
            f"Focus on preserving existing green cover and upgrading dark roofs (albedo {albedo:.3f}) in dense hotspots."
        )

    return pd.Series({
        "water_stress_status": ws_status,
        "water_stress_label": ws_label,
        "dominant_flood_type": dom_flood,
        "mitigation_primary_action": primary,
        "mitigation_secondary_action": secondary,
        "mitigation_priority": priority,
        "mitigation_reason": reason,
        "max_feasible_canopy_increase_pct": max_canopy_inc,
        "canopy_water_warning": canopy_warn,
        "paintable_roof_fraction_cap": roof_cap,
    })

mit = df.apply(build_mitigation, axis=1)
df = df.drop(columns=[c for c in ["water_stress_status", "water_stress_label"] if c in df.columns], errors="ignore")
df = pd.concat([df, mit], axis=1)

# 6. Save final parquet
df.to_parquet(PARQUET_PATH, index=False)
size_mb = PARQUET_PATH.stat().st_size / (1024 * 1024)
print(f"\nSaved final {PARQUET_PATH} | Rows: {len(df)} | Cols: {len(df.columns)} | Size: {size_mb:.2f} MB")

# 7. Sanity check on key cities
print("\n=== KEY CITIES CHECK ===")
check_names = ["Mumbai", "Jaipur", "Ahmadabad", "Ahmedabad", "London"]
sample = df[df["city_name"].isin(check_names)][[
    "city_name", "current_tree_canopy_pct", "current_surface_albedo",
    "water_stress_score", "rx1day_mm", "pluvial_flood_risk_score",
    "dominant_flood_type", "mitigation_primary_action"
]]
print(sample.to_string(index=False))
