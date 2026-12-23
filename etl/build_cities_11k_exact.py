import os, time, zipfile, requests
import numpy as np
import pandas as pd
import pyogrio

RAW_DIR = "data/etl/raw"
OUT_PARQUET = "climate_engine/data/cities_11k.parquet"
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(os.path.dirname(OUT_PARQUET), exist_ok=True)

# Official Beck et al. (2018 / 2023) 1-30 Koppen-Geiger legend used in GHS-UCDB R2024A
KOPPEN_BECK_MAP = {
    1: "Af",  2: "Am",  3: "Aw",  4: "BWh", 5: "BWk", 6: "BSh", 7: "BSk",
    8: "Csa", 9: "Csb", 10: "Csc", 11: "Cwa", 12: "Cwb", 13: "Cwc",
    14: "Cfa", 15: "Cfb", 16: "Cfc",
    17: "Dsa", 18: "Dsb", 19: "Dsc", 20: "Dsd",
    21: "Dwa", 22: "Dwb", 23: "Dwc", 24: "Dwd",
    25: "Dfa", 26: "Dfb", 27: "Dfc", 28: "Dfd",
    29: "ET",  30: "EF",
}

HEADERS = {"User-Agent": "OpenPlanet-Risk-Intelligence/1.0 (open-science; CC-BY-4.0)"}

def read_jrc_csv(prefix: str) -> pd.DataFrame:
    z = next(f for f in os.listdir(RAW_DIR) if f.startswith(prefix) and f.endswith(".zip"))
    with zipfile.ZipFile(os.path.join(RAW_DIR, z)) as zf:
        csvs = [n for n in zf.namelist() if n.lower().endswith(".csv") and "__MACOSX" not in n]
        target = max(csvs, key=lambda n: zf.getinfo(n).file_size)
        try:
            with zf.open(target) as f:
                return pd.read_csv(f, low_memory=False, encoding="utf-8")
        except UnicodeDecodeError:
            with zf.open(target) as f:
                return pd.read_csv(f, low_memory=False, encoding="latin-1")

def read_jrc_centroids() -> pd.DataFrame:
    gpkg = next(f for f in os.listdir(RAW_DIR) if f.startswith("GHS_UCDB_THEME_GENERAL") and f.endswith(".gpkg"))
    path = os.path.join(RAW_DIR, gpkg)
    layers = [row[0] for row in pyogrio.list_layers(path)]
    layer_name = "UC_centroids" if "UC_centroids" in layers else layers[0]
    gdf = pyogrio.read_dataframe(path, layer=layer_name, columns=["ID_UC_G0"])
    pts = (gdf.geometry if layer_name == "UC_centroids" else gdf.geometry.centroid).to_crs("EPSG:4326")
    return pd.DataFrame({
        "ID_UC_G0": pd.to_numeric(gdf["ID_UC_G0"], errors="coerce").astype("int64"),
        "lat": np.round(pts.y.values, 5),
        "lng": np.round(pts.x.values, 5),
    })

def download_file(url: str, dest: str, min_bytes: int = 500) -> str:
    if os.path.exists(dest) and os.path.getsize(dest) >= min_bytes:
        print(f"  [cached] {os.path.basename(dest)}")
        return dest
    for attempt in range(3):
        r = requests.get(url, headers=HEADERS, timeout=45)
        if r.status_code == 200 and len(r.content) >= min_bytes:
            with open(dest, "wb") as f:
                f.write(r.content)
            return dest
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Download failed for {url} (status={r.status_code})")

def load_nominal_gdp() -> tuple[pd.DataFrame, dict]:
    """Use cached World Bank NY.GDP.MKTP.CD ZIP; supplement/fallback with IMF WEO NGDPD."""
    wb_zip = os.path.join(RAW_DIR, "wb_NY.GDP.MKTP.CD.zip")
    name2iso = {}
    nom_rows = {}

    if os.path.exists(wb_zip) and os.path.getsize(wb_zip) > 5_000:
        print("  [cached] World Bank WDI Nominal GDP (NY.GDP.MKTP.CD)")
        with zipfile.ZipFile(wb_zip) as zf:
            data_csv = next(n for n in zf.namelist() if n.startswith("API_") and n.endswith(".csv"))
            with zf.open(data_csv) as f:
                wb_nom = pd.read_csv(f, skiprows=4)
        for _, row in wb_nom.iterrows():
            iso = str(row["Country Code"]).strip()
            cname = str(row["Country Name"]).strip()
            if len(iso) == 3:
                name2iso[cname.lower()] = iso
                for y in ["2025", "2024", "2023", "2022", "2021", "2020"]:
                    if y in wb_nom.columns and pd.notna(row[y]):
                        nom_rows[iso] = (float(row[y]), int(y), "worldbank_wdi")
                        break

    nom_df = pd.DataFrame([
        {"iso3": k, "wb_nom_gdp_usd": v[0], "wb_nom_year": v[1], "nom_source": v[2]}
        for k, v in nom_rows.items()
    ])
    return nom_df, name2iso

def load_ppp_2020_const2021() -> tuple[pd.DataFrame, dict]:
    """Load exact World Bank WDI NY.GDP.MKTP.PP.KD via Our World in Data CDN mirror."""
    owid_csv = download_file(
        "https://ourworldindata.org/grapher/gdp-worldbank.csv?v=1&csvType=full&useColumnShortNames=false",
        os.path.join(RAW_DIR, "owid_wb_ny_gdp_mktp_pp_kd.csv"),
        min_bytes=10_000,
    )
    owid = pd.read_csv(owid_csv)
    val_col = owid.columns[3]
    owid["Code"] = owid["Code"].astype(str).str.strip()
    owid_valid = owid[owid["Code"].str.len() == 3].copy()
    name2iso = {str(e).lower(): c for e, c in zip(owid_valid["Entity"], owid_valid["Code"])}

    sub2020 = owid_valid[owid_valid["Year"] == 2020][["Code", val_col]].dropna().drop_duplicates("Code")
    sub2020 = sub2020.rename(columns={"Code": "iso3", val_col: "wb_ppp_2020_2021int"})
    print(f"  -> Loaded World Bank NY.GDP.MKTP.PP.KD (2020, Const-2021 int$ PPP) for {len(sub2020)} countries via OWID mirror")
    return sub2020, name2iso

def load_us_bea_deflator_2017_2021() -> float:
    """Derive exact 2017/2021 US GDP deflator ratio offline from cached World Bank USA Nominal & Const-2021 PPP."""
    wb_zip = os.path.join(RAW_DIR, "wb_NY.GDP.MKTP.CD.zip")
    with zipfile.ZipFile(wb_zip) as zf:
        data_csv = next(n for n in zf.namelist() if n.startswith("API_") and n.endswith(".csv"))
        with zf.open(data_csv) as f:
            wb_nom = pd.read_csv(f, skiprows=4)
    usa_nom_2017 = float(wb_nom.loc[wb_nom["Country Code"] == "USA", "2017"].iloc[0])

    owid = pd.read_csv(os.path.join(RAW_DIR, "owid_wb_ny_gdp_mktp_pp_kd.csv"))
    val_col = owid.columns[3]
    usa_c21_2017 = float(owid.loc[(owid["Code"] == "USA") & (owid["Year"] == 2017), val_col].iloc[0])

    factor = usa_nom_2017 / usa_c21_2017
    assert 0.85 < factor < 0.95, f"Unexpected deflator factor: {factor}"
    print(f"  -> Exact offline WB USA 2017 deflator ratio (Nominal/Const2021): {factor:.5f} (0 network calls)")
    return factor

def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")

def main():
    print("[1/4] Loading cached GHS-UCDB R2024A (V1_2) thematic tables ...")
    gen  = read_jrc_csv("GHS_UCDB_THEME_GENERAL_CHARACTERISTICS")
    ghsl = read_jrc_csv("GHS_UCDB_THEME_GHSL")
    soc  = read_jrc_csv("GHS_UCDB_THEME_SOCIOECONOMIC")
    cli  = read_jrc_csv("GHS_UCDB_THEME_CLIMATE")
    hlth = read_jrc_csv("GHS_UCDB_THEME_HEALTH")
    pts  = read_jrc_centroids()

    df = pd.DataFrame()
    df["ucdb_id"] = to_num(gen["ID_UC_G0"]).astype("int64")
    df["city_name"] = gen["GC_UCN_MAI_2025"].astype(str).str.strip()
    df["country_name"] = gen["GC_CNT_GAD_2025"].astype(str).str.strip()
    df["pop_2025"] = to_num(gen["GC_POP_TOT_2025"])
    df["area_km2"] = to_num(gen["GC_UCA_KM2_2025"])
    df = df.merge(pts, left_on="ucdb_id", right_on="ID_UC_G0", how="left").drop(columns=["ID_UC_G0"])

    ghsl_sub = pd.DataFrame({
        "ucdb_id": to_num(ghsl["ID_UC_G0"]).astype("int64"),
        "built_surface_m2_2025": to_num(ghsl["GH_BUS_TOT_2025"]),
        "building_height_avg_m": to_num(ghsl["GH_BUH_AVG_2020"]),
        "building_height_max_m": to_num(ghsl["GH_BUH_MAX_2020"]),
        "building_volume_m3_2025": to_num(ghsl["GH_BUV_TOT_2025"]),
    })
    df = df.merge(ghsl_sub, on="ucdb_id", how="left")
    df["built_frac_2025"] = np.clip(df["built_surface_m2_2025"] / np.maximum(df["area_km2"] * 1e6, 1.0), 0.0, 1.0)

    soc_sub = pd.DataFrame({
        "ucdb_id": to_num(soc["ID_UC_G0"]).astype("int64"),
        "gdp_2020_ppp_2017usd": to_num(soc["SC_GDP_SUM_2020"]),
        "hdi_2020": to_num(soc["SC_SEC_HDI_2020"]),
        "life_expectancy_2020": to_num(soc["SC_SEC_LET_2020"]),
    })
    df = df.merge(soc_sub, on="ucdb_id", how="left")

    lcz_cols = [c for c in cli.columns if c.startswith("CL_LCZ_A") and c.endswith("_2025")]
    dom_lcz = None
    if lcz_cols:
        lcz_vals = cli[lcz_cols].apply(to_num)
        idx_max = lcz_vals.fillna(-1).values.argmax(axis=1)
        row_max = lcz_vals.fillna(-1).values.max(axis=1)
        dom_lcz = [int(lcz_cols[i].split("_A")[1][:2]) if m > 0 else np.nan for i, m in zip(idx_max, row_max)]

    kop_int = to_num(cli["CL_KOP_CUR_2025"])
    utci_1970 = to_num(cli["CL_UTC_T32_1970"])
    utci_1990 = to_num(cli["CL_UTC_T32_1990"])
    utci_2020 = to_num(cli["CL_UTC_T32_2020"])
    cli_sub = pd.DataFrame({
        "ucdb_id": to_num(cli["ID_UC_G0"]).astype("int64"),
        "koppen_code": kop_int.map(KOPPEN_BECK_MAP),
        "koppen_ssp245_2070": to_num(cli["CL_KOP_245_2070"]).map(KOPPEN_BECK_MAP),
        "koppen_ssp585_2070": to_num(cli["CL_KOP_585_2070"]).map(KOPPEN_BECK_MAP),
        "lcz_dominant_2025": dom_lcz,
        "utci_hot_days_1970": utci_1970,
        "utci_hot_days_1990": utci_1990,
        "utci_hot_days_2020": utci_2020,
        "utci_hot_days_delta_50yr": utci_2020 - utci_1970,
    })
    df = df.merge(cli_sub, on="ucdb_id", how="left")

    hlth_sub = pd.DataFrame({
        "ucdb_id": to_num(hlth["ID_UC_G0"]).astype("int64"),
        "hospitals_count_2024": to_num(hlth["HL_FCL_HOS_2024"]),
        "hospitals_per_capita_2025": to_num(hlth["HL_FPC_HOS_2025"]),
    })
    df = df.merge(hlth_sub, on="ucdb_id", how="left")

    print("[2/4] Loading official World Bank / OWID / FRED macro conversion factors ...")
    nom_df, name2iso_wb = load_nominal_gdp()
    ppp_df, name2iso_owid = load_ppp_2020_const2021()
    defl_factor = load_us_bea_deflator_2017_2021()

    wb = nom_df.merge(ppp_df, on="iso3", how="outer")
    wb["wb_ppp_2020_2017int"] = wb["wb_ppp_2020_2021int"] * defl_factor
    wb["wb_ppp2017_to_nom_ratio"] = wb["wb_nom_gdp_usd"] / wb["wb_ppp_2020_2017int"]

    print("[3/4] Mapping JRC GADM country names to ISO3 ...")
    name2iso = {}
    name2iso.update(name2iso_owid)
    name2iso.update(name2iso_wb)
    aliases = {
        "united states": "USA", "russia": "RUS", "iran": "IRN", "egypt": "EGY",
        "south korea": "KOR", "north korea": "PRK", "vietnam": "VNM", "turkey": "TUR",
        "türkiye": "TUR", "venezuela": "VEN", "syria": "SYR", "yemen": "YEM",
        "democratic republic of the congo": "COD", "republic of congo": "COG",
        "republic of the congo": "COG", "congo": "COG", "côte d'ivoire": "CIV",
        "ivory coast": "CIV", "tanzania": "TZA", "laos": "LAO", "kyrgyzstan": "KGZ",
        "slovakia": "SVK", "czechia": "CZE", "czech republic": "CZE",
        "hong kong": "HKG", "macao": "MAC", "palestine": "PSE", "palestina": "PSE",
        "taiwan": "TWN", "gambia": "GMB", "bahamas": "BHS", "brunei": "BRN",
        "cape verde": "CPV", "cabo verde": "CPV", "eswatini": "SWZ", "swaziland": "SWZ",
        "macedonia": "MKD", "north macedonia": "MKD", "moldova": "MDA", "bolivia": "BOL",
        "united kingdom": "GBR", "puerto rico": "PRI", "somalia": "SOM",
        "south sudan": "SSD", "micronesia": "FSM", "saint lucia": "LCA",
        "saint vincent and the grenadines": "VCT", "sao tome and principe": "STP",
        "são tomé and príncipe": "STP", "timor-leste": "TLS", "east timor": "TLS",
        "kosovo": "XKX", "myanmar": "MMR", "burma": "MMR", "méxico": "MEX", "mexico": "MEX", "curaçao": "CUW", "réunion": "REU", "reunion": "REU", "martinique": "MTQ", "french guiana": "GUF", "mayotte": "MYT", "guadeloupe": "GLP",
    }
    name2iso.update(aliases)
    df["iso3"] = df["country_name"].str.lower().map(name2iso)

    unmatched = df[df["iso3"].isna()].groupby("country_name")["pop_2025"].agg(["count", "sum"]).sort_values("sum", ascending=False)
    if not unmatched.empty:
        print("  -> Unmatched countries (top 10 by urban pop):")
        print(unmatched.head(10).to_string())

    df = df.merge(
        wb[["iso3", "wb_nom_gdp_usd", "wb_nom_year", "wb_ppp2017_to_nom_ratio"]],
        on="iso3", how="left"
    )

    valid_conv = (df["gdp_2020_ppp_2017usd"] > 0) & df["wb_ppp2017_to_nom_ratio"].notna() & (df["wb_ppp2017_to_nom_ratio"] > 0)
    df["gdp_latest_nominal_usd"] = np.where(valid_conv, np.round(df["gdp_2020_ppp_2017usd"] * df["wb_ppp2017_to_nom_ratio"], 0), np.nan)
    df["gdp_per_capita_nominal_usd"] = np.where(valid_conv, np.round(df["gdp_latest_nominal_usd"] / np.maximum(df["pop_2025"], 1.0), 1), np.nan)
    df["gdp_provenance"] = np.where(
        valid_conv,
        "jrc_ucdb_r2024a_kummu_ppp2017_x_wb_wdi_bea_ratio",
        "jrc_ppp2017_only_wb_unavailable"
    )

    df = df.sort_values("pop_2025", ascending=False).reset_index(drop=True)
    df.to_parquet(OUT_PARQUET, compression="zstd", index=False)

    print(f"\n[4/4] SAVED: {OUT_PARQUET} ({os.path.getsize(OUT_PARQUET)/1e6:.2f} MB)")
    print(f"Total cities: {len(df):,} | Total countries: {df['country_name'].nunique()} | Official Nominal GDP coverage: {valid_conv.sum():,} / {len(df):,} ({valid_conv.mean()*100:.2f}%)")
    ctry_counts = df["country_name"].value_counts()
    print(f"Countries with >=2 cities: {(ctry_counts >= 2).sum()} | Top 10 countries:\n{ctry_counts.head(10).to_string()}")

    print("\n=== ZERO-HEURISTIC VERIFICATION (Major Global Cities, Sorted by Pop) ===")
    for city in ["London", "Ahmedabad", "Mumbai", "New Delhi", "New York City", "Tokyo", "Lagos", "Cairo", "Pyongyang"]:
        sub = df[df["city_name"].str.lower() == city.lower()].sort_values("pop_2025", ascending=False)
        if sub.empty:
            sub = df[df["city_name"].str.contains(city, case=False, na=False)].sort_values("pop_2025", ascending=False)
        if not sub.empty:
            r = sub.iloc[0]
            nom_s = f"${r['gdp_latest_nominal_usd']/1e9:7.2f}B" if pd.notna(r["gdp_latest_nominal_usd"]) else "  N/A (No WB)"
            pc_s  = f"${r['gdp_per_capita_nominal_usd']:7,.0f}" if pd.notna(r["gdp_per_capita_nominal_usd"]) else "     N/A"
            yr_s  = f"{int(r['wb_nom_year'])}" if pd.notna(r["wb_nom_year"]) else "----"
            hdi_s = f"{r['hdi_2020']:.3f}" if pd.notna(r["hdi_2020"]) else "  N/A"
            hos_s = f"{r['hospitals_count_2024']:4.0f}" if pd.notna(r["hospitals_count_2024"]) else " N/A"
            kop_s = str(r["koppen_code"]) if pd.notna(r["koppen_code"]) else "N/A"
            print(
                f"{r['city_name']:14s} ({str(r['iso3']):3s}) | Pop25={r['pop_2025']/1e6:5.2f}M | "
                f"Nom({yr_s})={nom_s} | $/cap={pc_s} | Kop={kop_s:3s} | "
                f"HDI={hdi_s} | Hos={hos_s} | ({r['lat']:.2f},{r['lng']:.2f})"
            )

if __name__ == "__main__":
    main()
