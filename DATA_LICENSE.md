# Licensing & Data Attribution — OpenPlanet Risk Intelligence

**Copyright & Steward:** Copyright (c) 2026 Aakash Goswami (`OpenPlanet Risk Intelligence`)  
**Official Contact:** [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)

---

## 1. Software Code
- **License:** [MIT License](LICENSE) (OSI-Approved)
- Applies to all Python backend source code (`climate_engine/`, `hf_space/`, `scripts/`, `tests/`, `examples/`) and Next.js frontend source code (`frontend/`).
- **Notable Python dependency license disclosures:**
  - `pycountry` (ISO 3166 country lookup): **`LGPL-2.1-only`** (dynamically imported, unmodified upstream wheel; compatible with MIT application code).
  - `global-land-mask` (coarse land/sea mask fallback): package wheel metadata reports license as **unspecified** (`UNKNOWN`); upstream GitHub repository is published under MIT.
  - All other core Python runtime packages (`fastapi`, `uvicorn`, `pydantic`, `numpy`, `duckdb`, `pyarrow`, `h3`, `httpx`, `weasyprint`, `jinja2`, `segno`, `pillow`, `cachetools`, `tenacity`, `openai`) use permissive MIT, BSD-3-Clause, MIT-CMU, or Apache-2.0 licenses.

## 2. Documentation, Methodology & Derived Open Outputs
- **Export & Derived Dataset License:** **MIT (code) / CC0-1.0 (NEX-GDDP-CMIP6 v2.0 primary cube) & source-specific terms for upstream datasets (non-commercial restriction applies where WHO GHO `CC BY-NC-SA 3.0 IGO` or Open-Meteo free-tier fallback data are included; see `/terms`).**
- OpenPlanet methodology documentation (`README.md`, `docs/`, `VALIDATION_REPORT.md`) and OpenPlanet-original visual assets remain [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
- **Important Commercial-Use Restriction:** Exported analytical datasets generated via Dashboard JSON, CSV, and RFC 7946 GeoJSON exports incorporate upstream indicators subject to non-commercial and share-alike terms — specifically **WHO Global Health Observatory** (`CC BY-NC-SA 3.0 IGO`) and, for live fallback runs only (`>25 km`, `>2050`, or `SSP1-2.6`), the **Open-Meteo free tier** (non-commercial). They are **NOT** redistributed under unrestricted `CC-BY-4.0`. Commercial deployments must obtain direct commercial licenses where applicable (e.g., an Open-Meteo commercial API license or UN WPP 2022 `CC BY 3.0 IGO` mortality schedule replacement) and satisfy attribution/share-alike duties.
- Fallback administrative boundaries and basemap tiles integrate OpenStreetMap-derived layers; redistributed geographic outputs derived from OSM must retain OpenStreetMap attribution (`ODbL 1.0`).

## 3. Upstream Data Sources & Licenses (Synced with PDF Table 14)

| Dataset / Provider | Version / Scope | Usage in OpenPlanet | License / Terms |
| --- | --- | --- | --- |
| **Copernicus C3S ERA5 Reanalysis** | 2011–2020 baseline; 1995–2024 eras | 0.25° daily Tmax/Tmean/RH/WBT climatology & P95 thresholds | [Copernicus License](https://cds.climate.copernicus.eu/) (free & open) |
| **NASA NEX-GDDP-CMIP6 v2.0** | 12-model subset (v2.0, BCSD downscaled) | **Primary** forward projections: 0.25° (~25–28 km), daily, 1950–2100, 60°S–90°N (native SSP2-4.5 / SSP5-8.5; offline cube capped at 2050) | [CC0-1.0](https://www.nccs.nasa.gov/services/data-collections/land-based-products/nex-gddp-cmip6) (NASA NCCS Public Domain) |
| **Open-Meteo Weather & Climate API** | CMIP6 HighResMIP (7 GCMs, ≥5/7 quorum; fallback) | **Live fallback pathway only** (>25 km from cube urban centres, >2050, or SSP1-2.6) | **Non-Commercial Free Tier** ([CC BY 4.0 data](https://open-meteo.com/en/docs/climate-api)) |
| **EC JRC GHS-UCDB R2024A** | R2024A (11,117 verified centres) | Urban population, polygon footprints, built %, LCZ, Köppen, HDI | [CC BY 4.0](https://human-settlement.emergency.copernicus.eu/) (European Commission JRC) |
| **World Bank WDI / ILOSTAT** | 2025 v2 API (218 ISO3 economies) | GDP, crude death rate, age 65+, physicians, non-agri labor share, ICP PPP price ratio | [CC BY 4.0](https://data.worldbank.org/) |
| **IEA / Pavanello et al. (2021)** | 62 national AC anchors | Residential AC ownership baseline (city-GDP adjusted + cold-regime gated) | [Published research benchmarks](https://www.iea.org/reports/the-future-of-cooling) |
| **WHO GHO / UN WPP 2022** | Age-specific mortality schedules | National baseline mortality & demographic proxy | **CC BY-NC-SA 3.0 IGO** (non-commercial, share-alike; [WHO GHO](https://www.who.int/data/gho)) |
| **WRI Aqueduct 4.0** | v4.0 (2023) | Baseline water stress, drought & flood risk indices | [CC BY 4.0](https://www.wri.org/aqueduct) |
| **ESA WorldCover 10 m (2021 v200)** | v200 (AWS Open Data COGs) | 10 m land cover (built, tree cover, permanent water mask) | [CC BY 4.0](https://doi.org/10.5281/zenodo.7254221) |
| **OpenStreetMap & Uber H3** | ODbL 1.0 / H3 v4.x (r7–r9) | Fallback boundaries, light basemap & adaptive hexagonal index | Esri Light Gray Base / [OSM ODbL 1.0](https://www.openstreetmap.org/copyright) / Apache-2.0 (H3) |
| **NASA/USGS Landsat 8 & 9 C2 L2 (`lwir11`)** | Collection 2 Level-2 (Planetary Computer STAC) | Optional observed 100 m land surface temperature toggle | [Public Domain (USGS / NASA)](https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2) |
| **OpenPlanet Archival Record** | Canonical methodology & release DOI | Archival citation (`10.5281/zenodo.19341384`, software/docs only; upstream datasets retain source licenses) | [CC-BY-4.0](https://doi.org/10.5281/zenodo.19341384) |
