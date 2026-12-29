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

OpenPlanet (`openplanet-climate`, Science v2.4.0) is an open-source, deterministic Python simulation engine—paired with a FastAPI service, Next.js web interface, Excel/JSON/CSV/GeoJSON exporters, and a WeasyPrint academic PDF generator—that translates continental-scale reanalysis and downscaled climate projections into city-level extreme-heat screening metrics for 11,117 global urban centres defined by the European Commission JRC GHS-UCDB R2024A database [@Kemper2024].

For each urban centre across validated horizons (2030, 2040, and 2050, evaluated individually without interpolation), OpenPlanet combines Copernicus ERA5 2011–2020 climatology [@Hersbach2020] with an offline 12-model NASA NEX-GDDP-CMIP6 v2.0 daily downscaled ensemble [@Thrasher2022] serving native SSP2-4.5 and SSP5-8.5 pathways (`0.25°` / ~25–28 km, 9-year windows, P50 median with inter-model P10–P90 spread). Outside the 25 km cube snap radius, beyond 2050, or for SSP1-2.6, it falls back to a 7-model Open-Meteo CMIP6 HighResMIP ensemble (`≥ 5/7` quorum). Physical outputs drive peer-reviewed wet-bulb survivability [@Stull2011; @Sherwood2010; @Vecellio2022], heat-attributable mortality [@Gasparrini2017], combined macroeconomic and shaded-WBGT labor loss [@Burke2015; @Burke2018; @Dunne2013; @Kjellstrom2018; @Parsons2022], adaptive Uber H3 (`r7–r9`) thermal surfaces masked using ESA WorldCover 10 m [@Zanaga2022], and constrained canopy and cool-roof adaptation portfolios [@Bowler2010; @Santamouris2015].

# Statement of need

Municipal resilience planners, public-health researchers, and climate-adaptation analysts—particularly in rapidly urbanizing, data-sparse regions of the Global South—frequently face a gap between raw gridded climate archives and reproducible, decision-ready city screening. Constructing city-specific heat-risk estimates from scratch requires downloading multi-gigabyte NetCDF ensembles, reconciling urban boundary polygons, deriving local temperature thresholds and co-occurring humidity metrics, joining national demographic and air-conditioning datasets, and propagating scenario spread through health and economic equations. Proprietary climate-risk platforms solve parts of this workflow but often obscure underlying equations, licensing terms, and input uncertainty.

OpenPlanet addresses this gap with a transparent, lightweight, locally reproducible software stack that installs as a standard Python package (`pip install -e .`), operates without proprietary GIS infrastructure or paid API keys, and enforces strict scientific-data honesty: missing critical inputs fail closed (`HTTP 503`) rather than substituting silent defaults, inter-model climate forcing spread (P10–P90) is separated from structural epidemiological uncertainty, and every figure reports its spatial resolution and upstream license.

# State of the field

Several mature open-source tools address adjacent layers of climate-risk analysis, each with distinct design goals:

- **CLIMADA** [@AznarSiguan2019] provides a general-purpose, probabilistic natural-catastrophe risk framework coupling hazard sets, spatially explicit asset exposure, and vulnerability curves for economic impact and adaptation appraisal. It excels at multi-peril catastrophe modeling (cyclones, floods, heat) but leaves urban boundary curation, co-occurring wet-bulb projections, epidemiological heat-mortality calibration, and city-specific canopy/albedo feasibility caps to the user.
- **xclim** [@Bourgault2023] is an `xarray`-based library for computing standardized climate indices (such as TXx, heatwave duration, and thermal-comfort indicators) directly on gridded meteorological datasets. It serves as an upstream climate-analytics toolkit rather than an integrated urban exposure, mortality, labor-loss, and adaptation-costing engine.
- **InVEST Urban Cooling** [@Hamel2024] models intra-urban heat-mitigation indices from land cover, evapotranspiration, shade, and albedo at local raster resolution to guide green-infrastructure planning. It focuses on static biophysical cooling relative to a local reference temperature rather than multi-model CMIP6 trajectories, heat-attributable mortality, or global multi-city macroeconomic screening.

OpenPlanet was developed as a dedicated urban heat-health-economics screening package rather than a plugin to any single tool above because its core contribution lies in tightly coupling five layers under one deterministic contract: (i) pre-indexed morphology, population, GDP, Köppen-Geiger class [@Peel2007; @Beck2018], and WRI Aqueduct 4.0 water-stress attributes [@Kuzma2023] for 11,117 GHS-UCDB urban centres [@Kemper2024]; (ii) co-occurring ERA5 daily-max wet-bulb baselines with NEX-GDDP-CMIP6 v2.0 deltas; (iii) a Leave-One-Out Cross-Validation (LOOCV) calibrated Gasparrini mortality model across 20 historical all-cause heatwaves; (iv) an anti-double-counting Burke + WBGT economic blend using World Bank WDI/ILOSTAT labor shares [@WorldBankWDI2024] and thermally gated IEA/Pavanello air-conditioning estimates [@Pavanello2021]; and (v) biome- and water-stress-constrained canopy/cool-roof adaptation physics.

# Software design

OpenPlanet is organized as a modular, stateless Python package (`climate_engine/`). Core computation resides in `climate_engine/api/compute.py` and pure-function physics modules under `climate_engine/api/physics/`: `mortality.py` (Gasparrini dose-response with unsaturated excess heat $S = \infty$, calibrated cap $AF_{\max} = 0.65$, and 5-regime Köppen acclimatization [@Peel2007; @Beck2018]), `economics.py` (Burke, Hsiang & Miguel 2015 incremental annual warming growth-rate drag $\Delta g = 0.000487\,[\max(0, T_{\text{proj}}-13.04)^2 - \max(0, T_{\text{base}}-13.04)^2]$ applied as a reduced-form single-year flow proxy with optimal temperature $T^* = 13.04\,^{\circ}\mathrm{C}$ and $|\beta_2| = 0.000487$, blended with Dunne/Kjellstrom/Parsons shaded-WBGT labor loss using weight $w = 0.35$, continuous cool-climate anomaly floor below $26\,^{\circ}\mathrm{C}$, and cold-regime AC attenuation when $T_{\text{mean}} < 10\,^{\circ}\mathrm{C}$ and zero annual `UTCI > 32 °C` days), `wetbulb.py` (precomputed ERA5/CMIP6 WBT with exact @Stull2011 Eq. (1) fallback valid over $[-20, 50]\,^{\circ}\mathrm{C}$ and $[5, 99]\%$ RH at sea-level standard pressure $101.325\,\mathrm{kPa}$, clamping out-of-domain inputs with an explicit warning, and $28.0\,^{\circ}\mathrm{C}$ danger / $31.0\,^{\circ}\mathrm{C}$ empirical uncompensable / $35.0\,^{\circ}\mathrm{C}$ theoretical survivability thresholds), and `hex_grid.py` (adaptive `r7–r9` Uber H3 polygonization inside GHS-UCDB R2024A boundaries with ESA WorldCover 10 m permanent-water masking and surface UHI scaling [@Oke1982]).

To eliminate drift between analytical interfaces, `climate_engine/api/contract.py` serves as the single source of truth for `adaptation_presets` (`baseline`, `partial`, and `max_feasible`, strictly enforced to be monotonically non-increasing across TXx, WBT, heatwave days, deaths, and economic loss) and `display_contract` (economic-scope wording, remaining-risk disclosures, flood-guardrail messaging when `Rx1day < 50 mm`, and conditional mid-century TXx overlap flags). The FastAPI JSON endpoint, Next.js dashboard, Excel workbooks, open-data exports, and WeasyPrint 12-page PDF dossier (`climate_engine/reporting/`) consume this contract directly. PDF typography uses locally bundled `STIX Two` and `Source Sans 3` fonts verified by an offline deterministic QA gate (`scripts/qa_pdf_gate.py`).

Reproducibility and regression safety are enforced by automated continuous integration (`.github/workflows/ci.yml`): 635 collected `pytest` unit, invariant, security, and parity tests (`623` passed, `12` skipped on a fresh CI runner without the R2-hosted parquets; parquet-gated suites such as `tests/test_global_11k_invariants.py`, `tests/test_archetype_ui_pdf_parity.py`, and `tests/test_cube_open_meteo_429_block.py` run when those parquets are present locally and skip cleanly otherwise), `ruff` linting, wheel-packaging verification, Hugging Face mirror byte-identity checks (`scripts/check_hf_sync.py`), and an offline fixture-backed smoke test (`examples/run_local_demo.py --check`) that executes `compute_city_projection()` for Chennai, Cairo, and Pune with zero network calls or API keys.

# Research impact statement

OpenPlanet Science v2.4.0 supports transparent, auditable urban heat-risk screening across 11,117 global cities and provides an archived reference technical report for Kolkata, India [@Goswami2026]. Its mortality module is benchmarked against an open 20-event all-cause historical heatwave dataset (`climate_engine/data/heatwave_benchmark.json`, `scripts/calibrate_mortality_model.py`, `docs/production_backtest_report.json`): out-of-sample LOOCV yields `54.3%` MAPE and `54.0%` MdAPE (`9/20` within `2×`, mean log-bias `−0.615`), improving over the superseded saturated legacy cap ($S = 6.0\,^{\circ}\mathrm{C}$, $AF_{\max} = 0.35$: `60.4%` MAPE, `8/20` within `2×`; rejected in 20 of 21 bounded-event LOOCV folds) while candidly documenting acute short-duration undershoot. Source code is MIT-licensed, with upstream dataset licenses and non-commercial fallback boundaries audited in `DATA_LICENSE.md`.

To demonstrate end-to-end offline reproducibility without API keys or external R2 caches, `python examples/run_local_demo.py --year 2050 --ssp SSP2-4.5 --canopy 10 --albedo 11 --check` replays committed ERA5, 7-model HighResMIP fallback, and elevation recordings (`tests/fixtures/phase1b_upstream_recordings.json`) through `compute_city_projection()` across three distinct Köppen regimes (comparing `0/0%` baseline against `+10%` canopy / `+11%` cool-roof albedo):

| City (Köppen) | TXx (Base / Adapt) | Deaths (Base / Adapt) | Direct Loss in USD/yr (Base / Adapt) |
|---|---|---|---|
| Chennai, India (`Aw`) | 41.40 / 41.19 °C | 788 / 712 (−9.6%) | 811.6M / 619.4M (−23.7%) |
| Cairo, Egypt (`BWh`) | 44.78 / 44.55 °C | 2,050 / 1,859 (−9.3%) | 1.09B / 1.03B (−5.7%) |
| Pune, India (`BSh`) | 41.51 / 41.28 °C | 481 / 426 (−11.4%) | 572.2M / 448.7M (−21.6%) |

*(The full 20-event LOOCV backtest and all-cause diagnostics are reproduced identically offline via `python scripts/calibrate_mortality_model.py`.)*

# AI usage disclosure

During development and manuscript preparation, the author used Google Gemini (Gemini Helium) for audit review, debugging guidance, documentation review, and manuscript drafting/copy-editing; Google Antigravity and Claude Code (Anthropic Claude Opus 5.6) were used for code refactoring, packaging fixes, frontend/backend parity updates, test scaffolding, and documentation edits across `climate_engine/`, `frontend/`, `tests/`, `docs/`, and `paper/paper.md`. All scientific equations, dataset provenance, calibration choices, test invariants, and final code and manuscript text were reviewed and verified by the author, Aakash Goswami, who takes full responsibility for the software and paper.

# Acknowledgements

This project is independently developed and self-funded with no grants awarded; `funding.json` records an Optimism Retro Funding registry identifier only. The author thanks Khushi Kunwar (`Khushii75`) for an external frontend performance contribution (pull request #1), and acknowledges the open data providers whose public archives enable this work: NASA NEX-GDDP-CMIP6, Copernicus Climate Change Service (ERA5), the European Commission Joint Research Centre (GHS-UCDB R2024A), ESA WorldCover, the World Resources Institute (Aqueduct 4.0), and the World Bank / ILOSTAT.

# References
