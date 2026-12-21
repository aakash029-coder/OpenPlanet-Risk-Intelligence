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
OUT_CSV = Path("data/etl/gee_aqueduct4_11k.csv")
BATCH_SIZE = 300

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

aq = ee.FeatureCollection("WRI/Aqueduct_Water_Risk/V4/baseline_annual")
spatial_filter = ee.Filter.intersects(leftField=".geo", rightField=".geo")
save_first_join = ee.Join.saveFirst(matchKey="aq_match")

write_header = not OUT_CSV.exists()
for start in tqdm(range(0, len(todo), BATCH_SIZE), desc="Aqueduct 4.0 Batches"):
    batch = todo.iloc[start : start + BATCH_SIZE]
    pts = ee.FeatureCollection([
        ee.Feature(ee.Geometry.Point([float(r["lng"]), float(r["lat"])]), {"ucdb_id": str(r["ucdb_id"])})
        for _, r in batch.iterrows()
    ])
    for attempt in range(3):
        try:
            joined = save_first_join.apply(primary=pts, secondary=aq, condition=spatial_filter)
            info = joined.getInfo()
            rows = []
            for f in info["features"]:
                p = f["properties"]
                m = (p.get("aq_match") or {}).get("properties", {})
                rows.append({
                    "ucdb_id": p.get("ucdb_id"),
                    "water_stress_score": m.get("bws_score"),
                    "water_stress_label": m.get("bws_label"),
                    "water_depletion_score": m.get("bwd_score"),
                    "drought_risk_score": m.get("drr_score"),
                    "riverine_flood_risk_score": m.get("rfr_score"),
                    "coastal_flood_risk_score": m.get("cfr_score"),
                    "overall_water_risk_score": m.get("w_awr_def_tot_score"),
                    "overall_water_risk_label": m.get("w_awr_def_tot_label"),
                })
            pd.DataFrame(rows).to_csv(OUT_CSV, mode="a", header=write_header, index=False)
            write_header = False
            break
        except Exception as e:
            print(f"\nBatch {start} attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(3 * (attempt + 1))

print(f"Done! Saved to {OUT_CSV}")
