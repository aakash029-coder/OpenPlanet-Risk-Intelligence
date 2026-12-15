# Licensing & Data Attribution — OpenPlanet Risk Intelligence

**Copyright & Steward:** Copyright (c) 2026 Aakash Goswami (`OpenPlanet Risk Intelligence`)  
**Official Contact:** [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)

---

## 1. Software Code
- **License:** [MIT License](LICENSE) (OSI-Approved)
- Applies to all Python backend source code (`climate_engine/`, `hf_space/`, `scripts/`, `tests/`) and Next.js frontend source code (`frontend/`).

## 2. Documentation, Methodology & Derived Open Outputs
- **License:** [Creative Commons Attribution 4.0 International (CC-BY-4.0)](https://creativecommons.org/licenses/by/4.0/)
- Applies to methodology documentation (`README.md`, `docs/`, `VALIDATION_REPORT.md`), project visual assets created for OpenPlanet, Zenodo archival record ([DOI: 10.5281/zenodo.19340991](https://doi.org/10.5281/zenodo.19340991)), and exported analytical datasets generated via Dashboard JSON, CSV, and RFC 7946 GeoJSON exports.
- Derived urban H3 polygon layers integrate municipal boundary geometries from OpenStreetMap; redistributed geographic outputs must retain OpenStreetMap attribution (`ODbL 1.0`).

## 3. Upstream Data Sources & Licenses

| Dataset / Provider | Usage in OpenPlanet | License / Terms |
| --- | --- | --- |
| **Copernicus C3S / ECMWF ERA5** (via Open-Meteo Archive) | 1995–2024 historical daily reanalysis, 2011–2020 baseline, P95 RH, monthly normals | [Copernicus License](https://cds.climate.copernicus.eu/licences/to-use-copernicus-products) (open access with attribution) |
| **WCRP CMIP6 Ensemble** (`MRI-AGCM3-2-S`, `MPI-ESM1-2-XR`) | 2030–2050 SSP2-4.5 / SSP5-8.5 temperature & humidity deltas | [CC-BY-4.0](https://pcmdi.llnl.gov/CMIP6/TermsOfUse/TermsOfUse6-2.html) |
| **OpenStreetMap / Nominatim** | Municipal administrative boundaries & geocoding fallback | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (`© OpenStreetMap contributors`) |
| **World Bank WDI & UN Population Division** | National GDP/capita, physicians/1,000, age structure, crude death rates | [CC-BY-4.0](https://datacatalog.worldbank.org/public-licenses#cc-by) |
| **NASA POWER (GEWEX / MERRA-2)** | Multi-tier meteorological reanalysis fallback | Public Domain / NASA Open Data |
| **Natural Earth** | Metropolitan population vault reference | Public Domain |
| **Copernicus DEM / SRTM30m** (Open-Meteo / OpenTopoData) | Elevation lookup & adiabatic lapse-rate guard | Copernicus / Public Domain |
| **OpenPlanet Archival Record** | Canonical methodology & baseline dataset DOI | [CC-BY-4.0](https://doi.org/10.5281/zenodo.19340991) (`10.5281/zenodo.19340991`) |
