import json
import math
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
OUT_CSV = Path("data/etl/gee_canopy_albedo_11k.csv")
BATCH_SIZE = 50

df = pd.read_parquet(PARQUET_PATH)
id_col = next(c for c in ["ucdb_id", "city_id", "id", "ID_UC_G0"] if c in df.columns)
lat_col = next(c for c in ["lat", "latitude", "GCPNT_LAT"] if c in df.columns)
lng_col = next(c for c in ["lng", "lon", "longitude", "GCPNT_LON"] if c in df.columns)
area_col = next((c for c in ["area_km2", "AREA"] if c in df.columns), None)

print(f"Loaded {len(df)} cities | id={id_col}, lat={lat_col}, lng={lng_col}, area={area_col}", flush=True)

done_ids = set()
if OUT_CSV.exists():
    existing = pd.read_csv(OUT_CSV)
    done_ids = set(existing[id_col].astype(str))
    print(f"Resuming: {len(done_ids)} cities already done.", flush=True)

todo = df[~df[id_col].astype(str).isin(done_ids)].reset_index(drop=True)
if len(todo) == 0:
    print("All cities already extracted!")
    raise SystemExit(0)

# ESA WorldCover v200 (2021)
wc = ee.ImageCollection("ESA/WorldCover/v200").first().select("Map")
tree_mask = wc.eq(10).rename("tree_frac")
grass_mask = wc.eq(20).Or(wc.eq(30)).rename("grass_frac")
bare_mask = wc.eq(60).rename("bare_frac")

# NASA MODIS MCD43A3 (2023 annual mean — 10x faster than 5-yr median)
albedo = (
    ee.ImageCollection("MODIS/061/MCD43A3")
    .filterDate("2023-01-01", "2024-01-01")
    .select("Albedo_WSA_shortwave")
    .mean()
    .multiply(0.001)
    .rename("surface_albedo")
)

combined = ee.Image.cat([tree_mask, grass_mask, bare_mask, albedo])

def build_fc(batch_df):
    features = []
    for _, row in batch_df.iterrows():
        area = float(row[area_col]) if area_col and pd.notna(row[area_col]) else 50.0
        radius_m = max(1500.0, min(35000.0, math.sqrt(max(area, 1.0) / math.pi) * 1000.0))
        geom = ee.Geometry.Point([float(row[lng_col]), float(row[lat_col])]).buffer(radius_m)
        features.append(ee.Feature(geom, {id_col: str(row[id_col])}))
    return ee.FeatureCollection(features)

write_header = not OUT_CSV.exists()
for start in tqdm(range(0, len(todo), BATCH_SIZE), desc="GEE Fast Batches"):
    batch = todo.iloc[start : start + BATCH_SIZE]
    fc = build_fc(batch)
    for attempt in range(3):
        try:
            reduced = combined.reduceRegions(
                collection=fc,
                reducer=ee.Reducer.mean(),
                scale=250,
                tileScale=2,
            ).getInfo()

            rows = []
            for f in reduced["features"]:
                p = f["properties"]
                rows.append({
                    id_col: p.get(id_col),
                    "current_tree_canopy_pct": round((p.get("tree_frac") or 0.0) * 100.0, 2),
                    "current_grass_shrub_pct": round((p.get("grass_frac") or 0.0) * 100.0, 2),
                    "current_bare_pct": round((p.get("bare_frac") or 0.0) * 100.0, 2),
                    "current_surface_albedo": round(p.get("surface_albedo"), 4) if p.get("surface_albedo") is not None else None,
                })
            pd.DataFrame(rows).to_csv(OUT_CSV, mode="a", header=write_header, index=False)
            write_header = False
            break
        except Exception as e:
            print(f"\nBatch {start} attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(3 * (attempt + 1))

print(f"Done! Saved to {OUT_CSV}")
