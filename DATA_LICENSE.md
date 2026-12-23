# Licensing & Data Attribution — OpenPlanet Risk Intelligence

**Copyright & Steward:** Copyright (c) 2026 Aakash Goswami (`OpenPlanet Risk Intelligence`)  
**Official Contact:** [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)

---

## 1. Software Code
- **License:** [MIT License](LICENSE) (OSI-Approved)
- Applies to all Python backend source code (`climate_engine/`, `hf_space/`, `scripts/`, `tests/`) and Next.js frontend source code (`frontend/`).

## 2. Documentation, Methodology & Derived Open Outputs
- **Export & Derived Dataset License:** **MIT (code) / Non-Commercial Research Only (upstream WHO GHO CC BY-NC-SA 3.0 IGO & Open-Meteo free tier; see DATA_LICENSE.md & /terms)**
- OpenPlanet methodology documentation (`README.md`, `docs/`, `VALIDATION_REPORT.md`) and OpenPlanet-original visual assets remain [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/).
- **Important Commercial-Use Restriction:** Exported analytical datasets generated via Dashboard JSON, CSV, and RFC 7946 GeoJSON exports incorporate upstream data subject to non-commercial and share-alike terms — specifically **WHO Global Health Observatory** (`CC BY-NC-SA 3.0 IGO`) and **Open-Meteo free tier** (non-commercial). They are **NOT** redistributed under unrestricted `CC-BY-4.0`. Commercial deployments must obtain direct commercial licenses from upstream providers (e.g., an Open-Meteo commercial API license) and satisfy share-alike / attribution duties.
- Derived urban H3 polygon layers integrate municipal boundary geometries from OpenStreetMap; redistributed geographic outputs must retain OpenStreetMap attribution (`ODbL 1.0`).

## 3. Upstream Data Sources & Licenses

| Dataset / Provider | Usage in OpenPlanet | License / Terms |
| --- | --- | --- |
| **Copernicus C3S / ECMWF ERA5** (via Open-Meteo Archive) | 1995–2024 historical daily reanalysis, 2011–2020 baseline, P95 RH, monthly normals | [Copernicus License](https://cds.climate.copernicus.eu/licences/to-use-copernicus-products) + **Open-Meteo free tier (non-commercial only)** |
| **WCRP CMIP6 Ensemble** (`MRI-AGCM3-2-S`, `MPI-ESM1-2-XR`) | 2030–2050 SSP2-4.5 / SSP5-8.5 temperature & humidity deltas (via Open-Meteo) | [CC-BY-4.0](https://pcmdi.llnl.gov/CMIP6/TermsOfUse/TermsOfUse6-2.html) + **Open-Meteo free tier (non-commercial only)** |
| **WHO Global Health Observatory (GHO)** | Baseline health & mortality reference indicators | **CC BY-NC-SA 3.0 IGO (non-commercial, share-alike)** |
| **EU JRC GHS-UCDB R2024A** | 11,117 urban centres, footprint areas, built-up & demographic layers | [CC-BY-4.0](https://human-settlement.emergency.copernicus.eu/ghs_ucdb_2024.php) (with upstream source attribution) |
| **OpenStreetMap / Nominatim** | Municipal administrative boundaries & geocoding fallback | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (`© OpenStreetMap contributors`) |
| **World Bank WDI & UN Population Division** | National GDP/capita, physicians/1,000, age structure, crude death rates | [CC-BY-4.0](https://datacatalog.worldbank.org/public-licenses#cc-by) |
| **NASA POWER (GEWEX / MERRA-2)** | Multi-tier meteorological reanalysis fallback | Public Domain / NASA Open Data |
| **Natural Earth** | Metropolitan population vault reference | Public Domain |
| **Copernicus DEM / SRTM30m** (Open-Meteo / OpenTopoData) | Elevation lookup & adiabatic lapse-rate guard | Copernicus / Public Domain |
| **OpenPlanet Archival Record** | Canonical methodology & baseline dataset DOI | [CC-BY-4.0](https://doi.org/10.5281/zenodo.19340991) (`10.5281/zenodo.19340991`, software/docs only; upstream datasets retain source licenses) |
