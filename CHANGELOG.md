# Changelog

All notable changes to OpenPlanet Risk Intelligence are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.4.0] - 2026-12-28

### Added
- **Offline 12-model NASA NEX-GDDP-CMIP6 v2.0 climate cube** (`climate_cube_11k.parquet`, R2-hosted) serving native SSP2-4.5 and SSP5-8.5 daily projections (`0.25°`, 2030/2040/2050 9-year windows) with true inter-model P10–P90 spread and precomputed ERA5 daily-max WBT P95 baselines across all 11,117 GHS-UCDB R2024A urban centres (`8b31f67`, `576b2e8`, `c61026d`, `e66d92b`).
- **Single-source-of-truth response contract** (`climate_engine/api/contract.py`) exposing canonical `adaptation_presets` (`baseline`, `partial`, `max_feasible`), `display_contract`, and `country_vault` metadata identically across the JSON API, Dashboard UI, Deep Dive, Excel (`.xlsx`), Open Data exports, and 12-page WeasyPrint PDF dossier (`43e0da3`, `b43e18f`).
- **Universal physical & editorial guardrails:** thermal-regime attenuation gate for cold/high-altitude air-conditioning ownership estimates (preventing cities such as Lhasa from inheriting hot-city national anchors), low-`Rx1day` (`< 50 mm`) stormwater/Sponge-City flood-copy guardrail across all 11,117 rows, and conditional Page 5 TXx overlap disclosure (`43e0da3`).
- **Global automated verification suites:** offline 11,117-city invariant scan (`tests/test_global_11k_invariants.py`) and 12-archetype API ↔ PDF parity suite (`tests/test_archetype_ui_pdf_parity.py`).
- **Browser-direct Open-Meteo 429 fallback** with Cloudflare R2 write-through caching (`eea3592`) and editorial provenance box / web Sources drawer (`f82e345`).
- **Optional NASA/USGS Landsat 8 & 9 (`lwir11`) 100 m LST layer** via Microsoft Planetary Computer STAC with greedy multi-swath WRS-2 coverage.
- **Empirical ~218-economy country vault** (`country_vault.json`: World Bank WDI / ILOSTAT `CC BY 4.0`, ICP PPP price-level ratios, and IEA / Pavanello et al. 2021 AC anchors).

### Changed
- **LOOCV-calibrated mortality model (`S = ∞`, `AF_max = 0.65`):** expanded benchmark from 5 events to 20 all-cause historical heatwaves (24 total in vault; 21 bounded evaluated, 3 seasonal reported separately); out-of-sample LOOCV achieves `54.3%` MAPE / `54.0%` MdAPE (`9/20` within 2×), replacing the legacy `S = 6.0 °C` / `AF_max = 0.35` cap.
- **4-decimal internal cube precision** eliminating premature double-rounding (`b84c97d`) and unclamped native cube median ordering across horizons (`fba79f8`).
- **PDF font determinism:** replaced `ui-monospace` fallback stack in the provenance box with locally bundled `Source Sans 3` + `tabular-nums`, eliminating `DejaVu-Sans-Mono` fallback on Linux CI (`fa29cc0`).
- **Documentation & metadata:** synced `README.md`, `docs/methodology.md`, `DATA_LICENSE.md`, `pyproject.toml`, and `CITATION.cff` to Science v2.4.0.

## [2.0.0] - 2026-10-28

### Added
- **EC JRC GHS-UCDB R2024A 11,117-city urban-centre backbone** (`cities_11k.parquet` + `ucdb_polygons.parquet`) with reproducible ETL cleanup (`etl/cleanup_cities_11k_p2.py`), ESA WorldCover 10 m permanent-water masking, and adaptive Uber H3 (`r7–r9`) polygon grids.
- **Science v2 economic loss model:** Burke et al. (2018) chronic macro drag + Dunne (2013) shaded WBGT / Kjellstrom (2018) / Parsons (2021) labor-capacity loss with 5-regime AC shielding (replacing the legacy flat ILO 2019 fraction).
- **WeasyPrint 12-page academic PDF dossier** with locally bundled `STIX Two Text`, `STIX Two Math`, and `Source Sans 3` fonts, deterministic offline PDF QA gate (`scripts/qa_pdf_gate.py`), and active-mitigation Excel (`.xlsx`) / JSON / CSV / GeoJSON exports.
- **Offline reproducible demo** (`examples/run_local_demo.py`) and GitHub Actions CI workflow (`.github/workflows/ci.yml`).

### Fixed
- Security & container hygiene hardening (`.dockerignore`, Next.js security headers, fail-closed production CORS/secret checks), strict adaptation monotonicity across all climate regimes, and 7-model CMIP6 HighResMIP combined fetch for live fallback queries.

## [1.0.0] - 2026-03-02

### Added
- Initial public release of OpenPlanet Risk Intelligence (`climate_engine/` FastAPI backend + Next.js interactive dashboard) with ERA5 historical baselines, CMIP6 near-term projections, Gasparrini et al. (2017) mortality screening, Stull (2011) wet-bulb calculations, and H3 thermal risk mapping.
