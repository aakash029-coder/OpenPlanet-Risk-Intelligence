---
title: 'OpenPlanet: An open-source urban heat-risk, mortality, and adaptation screening engine for 11,117 global cities'
tags:
  - Python
  - climate risk
  - urban heat island
  - CMIP6
  - wet-bulb temperature
  - geospatial
  - H3
authors:
  - name: Aakash Goswami
    orcid: 0009-0006-6943-4941
    corresponding: true
    affiliation: 1
affiliations:
  - name: OpenPlanet Risk Intelligence, Kolkata, India
    index: 1
date: 29 December 2026
bibliography: paper.bib
---

# Summary

OpenPlanet (`openplanet-climate`, Science v2.4.0) is an open-source, deterministic Python simulation engine—paired with a FastAPI service, Next.js web interface, Excel/JSON/CSV/GeoJSON exporters, and a WeasyPrint academic PDF generator—that translates continental-scale reanalysis and downscaled climate projections into city-level extreme-heat screening metrics for 11,117 global urban centres defined by the European Commission JRC GHS-UCDB R2024A database.

For each urban centre across validated horizons (2030, 2040, and 2050, evaluated individually without interpolation or post-2050 extrapolation), OpenPlanet combines Copernicus ERA5 2011–2020 climatology [@Hersbach2020] with an offline 12-model NASA NEX-GDDP-CMIP6 v2.0 daily downscaled ensemble [@Thrasher2022] serving native SSP2-4.5 and SSP5-8.5 pathways (`0.25°` / ~25–28 km resolution, 9-year averaging windows, P50 median with true inter-model P10–P90 spread). For coordinates outside the 25 km cube snap radius, beyond 2050, or requesting SSP1-2.6, the engine falls back to a 7-model Open-Meteo CMIP6 HighResMIP ensemble (`≥ 5/7` active model quorum). The physical outputs drive peer-reviewed equations for wet-bulb survivability [@Stull2011; @Sherwood2010; @Vecellio2022], heat-attributable mortality [@Gasparrini2017], combined macroeconomic and shaded-WBGT labor productivity loss [@Burke2015; @Burke2018; @Dunne2013; @Kjellstrom2018; @Parsons2022], adaptive Uber H3 (`r7–r9`) thermal surfaces masked against permanent water using ESA WorldCover 10 m [@Zanaga2022], and constraint-aware urban canopy and cool-roof adaptation portfolios [@Bowler2010; @Santamouris2015].

# Statement of need

Municipal resilience planners, public-health researchers, and climate-adaptation analysts—particularly in rapidly urbanizing, data-sparse regions of the Global South—frequently face a gap between raw gridded climate archives and reproducible, decision-ready city screening. Constructing city-specific heat-risk estimates from scratch requires downloading multi-gigabyte NetCDF ensembles, reconciling urban boundary polygons, deriving local temperature thresholds and co-occurring humidity metrics, joining national demographic and air-conditioning datasets, and propagating scenario spread through health and economic equations. Proprietary climate-risk platforms solve parts of this workflow but often obscure underlying equations, licensing terms, and input uncertainty.

OpenPlanet addresses this gap with a transparent, lightweight, locally reproducible software stack that installs as a standard Python package (`pip install -e .`), operates without proprietary GIS infrastructure or paid API keys, and enforces strict scientific-data honesty: missing critical inputs fail closed (`HTTP 503`) rather than substituting silent defaults, inter-model climate forcing spread (P10–P90) is separated from structural epidemiological uncertainty, and every figure reports its spatial resolution and upstream license.

# State of the field

Several mature open-source tools address adjacent layers of climate-risk analysis, each with distinct design goals:

- **CLIMADA** [@AznarSiguan2019] provides a general-purpose, probabilistic natural-catastrophe risk framework coupling hazard sets, spatially explicit asset exposure, and vulnerability curves for economic impact and adaptation appraisal. It excels at multi-peril catastrophe modeling (cyclones, floods, heat) but leaves urban boundary curation, co-occurring wet-bulb projections, epidemiological heat-mortality calibration, and city-specific canopy/albedo feasibility caps to the user.
- **xclim** [@Bourgault2023] is an `xarray`-based library for computing standardized climate indices (such as TXx, heatwave duration, and thermal-comfort indicators) directly on gridded meteorological datasets. It serves as an upstream climate-analytics toolkit rather than an integrated urban exposure, mortality, labor-loss, and adaptation-costing engine.
- **InVEST Urban Cooling** [@Hamel2024] models intra-urban heat-mitigation indices from land cover, evapotranspiration, shade, and albedo at local raster resolution to guide green-infrastructure planning. It focuses on static biophysical cooling relative to a local reference temperature rather than multi-model CMIP6 trajectories, heat-attributable mortality, or global multi-city macroeconomic screening.

OpenPlanet was developed as a dedicated urban heat-health-economics screening package rather than a plugin to any single tool above because its core contribution lies in tightly coupling five layers under one deterministic contract: (i) pre-indexed morphology, population, GDP, and water-stress attributes for 11,117 GHS-UCDB urban centres; (ii) co-occurring ERA5 daily-max wet-bulb baselines with NEX-GDDP-CMIP6 v2.0 deltas; (iii) a Leave-One-Out Cross-Validation (LOOCV) calibrated Gasparrini mortality model across 20 historical all-cause heatwaves; (iv) an anti-double-counting Burke + WBGT economic blend using World Bank ILOSTAT labor shares and thermally gated IEA/Pavanello air-conditioning estimates [@Pavanello2021]; and (v) biome- and water-stress-constrained canopy/cool-roof adaptation physics.

# Software design

OpenPlanet is organized as a modular, stateless Python package (`climate_engine/`). Core computation resides in `climate_engine/api/compute.py` and pure-function physics modules under `climate_engine/api/physics/`: `mortality.py` (Gasparrini dose-response with unsaturated excess heat `S = ∞`, calibrated safety cap `AF_max = 0.65`, and 5-regime Köppen acclimatization), `economics.py` (Burke chronic drag blended with Dunne/Kjellstrom/Parsons shaded-WBGT labor loss using blend weight `w = 0.35`, continuous cool-climate anomaly floor below `26 °C`, and cold-regime AC attenuation when `T_mean < 10 °C` and zero annual `UTCI > 32 °C` days), `wetbulb.py` (precomputed ERA5/CMIP6 WBT with Stull 2011 fallback and `31.0 °C` danger / `35.0 °C` survivability ceilings), and `hex_grid.py` (adaptive `r7–r9` Uber H3 polygonization inside GHS-UCDB R2024A boundaries with ESA WorldCover 10 m permanent-water masking and surface urban heat island scaling [@Oke1982]).

To eliminate drift between analytical interfaces, `climate_engine/api/contract.py` serves as the single source of truth for `adaptation_presets` (`baseline`, `partial`, and `max_feasible`, strictly enforced to be monotonically non-increasing across TXx, WBT, heatwave days, deaths, and economic loss) and `display_contract` (economic-scope wording, remaining-risk disclosures, flood-guardrail messaging when `Rx1day < 50 mm`, and conditional mid-century TXx overlap flags). The FastAPI JSON endpoint, Next.js dashboard, Excel workbooks, open-data exports, and WeasyPrint 12-page PDF dossier (`climate_engine/reporting/`) consume this contract directly. PDF typography uses locally bundled `STIX Two` and `Source Sans 3` fonts verified by an offline deterministic QA gate (`scripts/qa_pdf_gate.py`).

Reproducibility and regression safety are enforced by automated continuous integration (`.github/workflows/ci.yml`): 626 offline `pytest` unit, invariant, security, and parity tests (including an 11,117-city invariant scan in `tests/test_global_11k_invariants.py` and a 12-archetype API-to-PDF parity suite in `tests/test_archetype_ui_pdf_parity.py`), `ruff` linting, Hugging Face mirror byte-identity checks (`scripts/check_hf_sync.py`), and an offline fixture-backed smoke test (`examples/run_local_demo.py --check`) that executes `compute_city_projection()` for Chennai, Cairo, and Pune with zero network calls or API keys.

# Research impact statement

OpenPlanet Science v2.4.0 supports transparent, auditable urban heat-risk screening across 11,117 global cities and provides an archived reference technical dossier for Kolkata, India (`10.5281/zenodo.19341384`) [@Goswami2026]. Its mortality module is transparently benchmarked against a reproducible, open 20-event all-cause historical heatwave dataset (`climate_engine/data/heatwave_benchmark.json`, `scripts/calibrate_mortality_model.py`, `docs/production_backtest_report.json`): out-of-sample LOOCV yields `54.3%` MAPE and `54.0%` MdAPE (`9/20` events within `2×`, mean log-bias `−0.615`), improving over the superseded saturated legacy cap (`S = 6.0 °C`, `AF_max = 0.35`: `60.4%` MAPE, `8/20` within `2×`, rejected in 20/21 folds) while candidly documenting acute short-duration undershoot. Source code is released under the OSI-approved MIT License, with dataset-level licensing and non-commercial fallback boundaries audited explicitly in `DATA_LICENSE.md`.

# AI usage disclosure

Large language model coding assistants were used during software development for boilerplate refactoring, test scaffolding, frontend layout polishing, and initial documentation drafting. All scientific equations, physical guardrails, dataset curation and provenance checks, LOOCV calibration design, invariant verification, and final review of the source code and manuscript were authored, verified, and approved by the human author, who takes full responsibility for the software and paper.

# References
