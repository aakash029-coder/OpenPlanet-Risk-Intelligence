import json
import time
import ee
import pandas as pd
from pathlib import Path
from tqdm import tqdm

KEY_PATH = Path("gee-key.json")
sa_info = json.loads(KEY_PATH.read_text(encoding="utf-8"))
creds = ee.ServiceAccountCredentials(sa_info["client_email"], str(KEY_PATH))
ee.Initialize(creds, project=sa_info["project_id"])

PARQUET_PATH = Path("climate_engine/data/cities_11k.parquet")
OUT_CSV = Path("data/etl/gee_water_pluvial_11k.csv")
BATCH_SIZE = 150

# Exact 11,117 cities (dropping 305 rows with missing nominal GDP)
df = pd.read_parquet(PARQUET_PATH)
df = df[df["gdp_latest_nominal_usd"].notna()].reset_index(drop=True)
print(f"Filtered to exact {len(df)} cities.", flush=True)

done_ids = set()
if OUT_CSV.exists():
    existing = pd.read_csv(OUT_CSV)
    done_ids = set(existing["ucdb_id"].astype(str))
    print(f"Resuming: {len(done_ids)} cities already done.", flush=True)

todo = df[~df["ucdb_id"].astype(str).isin(done_ids)].reset_index(drop=True)
if len(todo) == 0:
    print("All 11,117 cities already extracted!")
    raise SystemExit(0)

# 1. WRI Aqueduct 4.0 (Baseline Annual)
aq = ee.FeatureCollection("WRI/Aqueduct_Water_Risk/V4/baseline_annual")
spatial_filter = ee.Filter.intersects(leftField=".geo", rightField=".geo")
save_first_join = ee.Join.saveFirst(matchKey="aq_match")

# 2. ERA5-Land Daily (2019-2023) -> 5-year Max 1-Day Rainfall (Rx1day in mm)
rx1day_img = (
    ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR")
    .filterDate("2019-01-01", "2024-01-01")
    .select("total_precipitation_sum")
    .max()
    .multiply(1000.0)
    .rename("rx1day_mm")
)

write_header = not OUT_CSV.exists()
for start in tqdm(range(0, len(todo), BATCH_SIZE), desc="Aqueduct + Rx1day Batches"):
    batch = todo.iloc[start : start + BATCH_SIZE]

    # 5 km buffer fixes coastal/island edge misses in Aqueduct 4.0
    fc_aq = ee.FeatureCollection([
        ee.Feature(
            ee.Geometry.Point([float(r["lng"]), float(r["lat"])]).buffer(5000),
            {"ucdb_id": str(r["ucdb_id"])}
        )
        for _, r in batch.iterrows()
    ])

    # 15 km buffer for ERA5-Land (~11 km native grid) ensures coastal coverage
    fc_rain = ee.FeatureCollection([
        ee.Feature(
            ee.Geometry.Point([float(r["lng"]), float(r["lat"])]).buffer(15000),
            {"ucdb_id": str(r["ucdb_id"])}
        )
        for _, r in batch.iterrows()
    ])

    for attempt in range(3):
        try:
            # Join Aqueduct 4.0
            aq_info = save_first_join.apply(
                primary=fc_aq, secondary=aq, condition=spatial_filter
            ).getInfo()

            # Reduce Rx1day
            rain_info = rx1day_img.reduceRegions(
                collection=fc_rain,
                reducer=ee.Reducer.mean(),
                scale=11132,
                tileScale=2,
            ).getInfo()

            rain_map = {
                f["properties"].get("ucdb_id"): f["properties"].get("mean")
                for f in rain_info["features"]
            }

            rows = []
            for f in aq_info["features"]:
                p = f["properties"]
                cid = p.get("ucdb_id")
                m = (p.get("aq_match") or {}).get("properties", {})
                rx = rain_map.get(cid)
                rows.append({
                    "ucdb_id": cid,
                    "water_stress_score": m.get("bws_score"),
                    "water_stress_label": m.get("bws_label"),
                    "water_depletion_score": m.get("bwd_score"),
                    "drought_risk_score": m.get("drr_score"),
                    "riverine_flood_risk_score": m.get("rfr_score"),
                    "coastal_flood_risk_score": m.get("cfr_score"),
                    "overall_water_risk_score": m.get("w_awr_def_tot_score"),
                    "overall_water_risk_label": m.get("w_awr_def_tot_label"),
                    "rx1day_mm": round(rx, 2) if rx is not None else None,
                })

            pd.DataFrame(rows).to_csv(OUT_CSV, mode="a", header=write_header, index=False)
            write_header = False
            break
        except Exception as e:
            print(f"\nBatch {start} attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(3 * (attempt + 1))

print(f"Done! Saved to {OUT_CSV}")
