# Roadmap — OpenPlanet Risk Intelligence

This roadmap organizes open scientific, data, engineering, and licensing milestones into clear contributor tracks. Contributions and issue proposals are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Track 1 — Science & Physics Refinement (`TODO(science)`)
- **4-Layer Physical H3 Downscaling:** Incorporate DEM elevation lapse rates, sea-breeze coastal decay, impervious fraction (GHS-BUILT), and canopy shading into the H3 hexagon thermal field (currently city-scale modelled gradient from Oke 1973/1982).
- **Acute Heatwave Mortality Calibration:** Add an explicitly scoped acute multi-day nocturnal-heatwave modifier (referencing Gasparrini 2017 Appendix S4) to address production undershoots on short events (Moscow 2010 `−54.8%`, Paris 2003 `−84.9%`, Chicago 1995 `−82.9%`).
- **Vulnerability Collinearity Review:** Audit overlap between `physicians/1k` and HDI life expectancy inside the HDI composite capacity modifier (`climate_engine/api/physics/audit.py`).
- **Replace Remaining `assumed` Thresholds:** Collect peer-reviewed literature or formal empirical validation for the `28°C` WBT Danger buffer, `200/500 °C·days` ΔCDD cutoffs, `6.0°C` excess-heat asymptote, `0.35` AF cap, `0.35` macro/acute blend weight, and `3.5 d/°C` HW reduction slope.
- **Area-Based Adaptation ROI Capex:** Replace the current linear order-of-magnitude `0.50×`/`0.30×` scaling with discounted, area-based unit pricing incorporating canopy maturation ramps and maintenance costs.

## Track 2 — Data & Climate Pipeline (`TODO(data)`)
- **GDP Base-Year Alignment (v2.1 Parquet):** Align GHS-UCDB `SC_GDP_SUM_2020` numerator with `pop_2025` denominator to eliminate downward per-capita dilution in fast-growing cities.
- **Precomputed 11,117-City Climate Summary Parquet:** Precompute baseline ERA5/CMIP6 screening summaries so initial `/discover` and comparative views load instantaneously without live upstream calls.
- **WMO 1991–2020 Baseline Upgrade:** Offer optional switching between the current CMIP6-matched `2011–2020` baseline and the full 30-year `1991–2020` WMO climatological normal.

## Track 3 — Commercial Licensing Readiness
- **WHO GHO → UN WPP 2022 Swap:** Replace age-specific baseline mortality schedules currently derived from WHO GHO (`CC BY-NC-SA 3.0 IGO`) with **UN WPP 2022 (`CC BY 3.0 IGO`)** to remove share-alike/non-commercial constraints.
- **Commercial Weather API / Self-Hosted Open-Meteo:** Document and test a turnkey self-hosted Open-Meteo or commercial-tier provider configuration for enterprise deployments.

## Track 4 — Engineering, QA & Tooling
- **Playwright E2E Visual Suite:** Add automated `375px` / `768px` / `1440px` browser checks verifying zero console/hydration errors, zero horizontal overflow, H3 palette accuracy, and modal `Escape` closing in CI.
- **LibreOffice Headless `.xlsx` Recalculation Test:** Verify Excel formulas recalculate cleanly in LibreOffice Calc matching backend canonical outputs for Chennai, Cairo, and Pune.
- **Full Strict TypeScript & ESLint Zero-Warning Cleanup:** Gradually replace remaining `@typescript-eslint/no-explicit-any` warnings inside chart renderers.
