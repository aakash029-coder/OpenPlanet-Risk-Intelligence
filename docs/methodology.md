# OpenPlanet: Scientific Protocol & Methodology

Version: 2.0.0 (Defensible Scientific Framework)  
Architecture: Stateless, vectorized pure-function pipeline (Python/NumPy)

> **Data Integrity Statement:** Socioeconomic inputs are anchored to **11,117 verified EC JRC GHS-UCDB R2024A urban centres** (`cities_11k.parquet`, R2-cached) paired with World Bank WDI nominal USD GDP and country/territory crude death rates (including INSEE 2022–2024 records for French overseas departments `REU`/`MTQ`/`MYT`/`GUF`). Missing upstream scientific inputs fail closed with HTTP `503` (`ScientificDataUnavailableError`); zero silent defaults are substituted.

> **Projection Horizon:** OpenPlanet projections are **capped at 2050**. We do not provide or extrapolate data for 2075 or 2100, maintaining strict adherence to available high-resolution CMIP6 peer-reviewed outputs. The Open-Meteo CMIP6 ensemble (MRI-AGCM3-2-S, MPI-ESM1-2-XR) provides validated daily data through 2050 only. Requests for post-2050 years return a `HorizonUnavailable` error by design.

---

## 1. Abstract
The OpenPlanet Climate Engine is a high-resolution translation layer that converts raw climatological data into localized financial and epidemiological risk metrics. It operates as a deterministic, purely functional pipeline, ensuring reproducibility and strict separation between spatial data querying and scientific computation.

All climate outputs are driven by Copernicus ERA5 (2011–2020 analytical baseline; 1995–2024 decadal trend cards) and CMIP6 HighResMIP 2-model mean projections, processed through peer-reviewed Science v2 dose-response functions and paired with GHS-UCDB R2024A urban-centre exposure records.

---

## 2. Core Data Pipelines

### 2.1 Historical Baseline (ERA5)
The heatwave threshold is an emergent, data-driven property of each coordinate's contemporary climatology.
- Source: Open-Meteo ERA5 Reanalysis Archive (mirrors ECMWF Copernicus).
- Resolution: ~0.25° / ~31 km spatial grid (`_cell_key` caching).
- Method: We compute the 95th percentile (P95) from daily $T_{max}$ observations across the **2011–2020** analytical baseline decade (while **1995–2024** drives the 3-decade historical trend cards only).
- **Peak TXx & Tx5d:** **Peak TXx** is the ETCCDI annual maximum single-day temperature displayed in headline cards; **Tx5d** is the WMO hottest consecutive 5-day mean driving the Gasparrini dose-response and WBGT equations.
- Humidity: Co-occurring ERA5 daily-max wet-bulb temperature P95 + CMIP6 $\Delta$WBT delta (Stull 2011 empirical equation fallback).

### 2.2 Future Projections (CMIP6 Ensemble) — Horizon: 2050
Near-term projections (2015–2050) utilize a 2-model CMIP6 ensemble (MRI-AGCM3-2-S, MPI-ESM1-2-XR) using equal-weight averaging per IPCC AR6 methodology.

**Projection horizon is strictly capped at 2050.** The Open-Meteo CMIP6 API provides validated daily data only through this date. No extrapolation to 2075 or 2100 is performed. Institutional users requiring indicative end-century risk should apply IPCC AR6 WG1 published regional warming deltas (Ch. 4 Table 4.5; Ch. 11 Table 11.1) to the 2050 baseline independently.

### 2.3 Socioeconomic Data — GHS-UCDB R2024A (11,117 Verified Urban Centres)
Population, nominal GDP, urban footprint, built fraction, tree canopy, albedo, Local Climate Zone (LCZ), Köppen-Geiger class, and WRI Aqueduct 4.0 water-stress status are sourced from **EC JRC GHS-UCDB R2024A** merged with World Bank WDI nominal USD (`cities_11k.parquet`, loaded once into memory via `climate_engine/services/socioeconomic/ucdb_store.py`):
- **11,117 verified urban centres** with finite `pop_2025 > 0` and World Bank nominal GDP
- Reproducible cleanup via `etl/cleanup_cities_11k_p2.py` (zero placeholder names, `REU`/`MTQ`/`MYT`/`GUF` ISO3 separation with INSEE 2022–2024 `socio_vault.json` entries, open-land canopy ceiling, `water_stress_status: "known" | "unknown"` with zero silent `+30%`/`1.5` defaults, unique `export_slug`)
- Automated validation in `tests/test_dataset_integrity.py` and `scripts/audit_dataset.py`

---

## 3. Epidemiological Translation Model

Heat-attributable mortality utilizes the dose-response framework established by Gasparrini et al. (2017), aligned with Global Burden of Disease (GBD) methodology.

### 3.1 Relative Risk (RR) and Attributable Fraction (AF)
The engine calculates the Relative Risk of mortality using a log-linear increase above the Minimum Mortality Temperature (MMT):

$$RR = \exp(\beta \times \max(T - MMT, 0))$$

Where $\beta$ is the region-specific coefficient (global mean $\approx 0.0801$). The Attributable Fraction is strictly clipped to $[0, 1]$ to satisfy database constraints:

$$AF = \frac{RR - 1}{RR}$$

### 3.2 Attributable Deaths
Total heat-attributable mortality is calculated combining World Bank baseline rates and GeoNames metro populations:

$$Deaths = Pop \times \left(\frac{DR}{1000}\right) \times \left(\frac{HW}{365}\right) \times AF \times V$$

Where $V$ represents the vulnerability multiplier (0.25 to 2.5), accounting for AC penetration proxy, age structure, and healthcare access.

---

## 4. Economic Vulnerability Model (Science v2)

Direct economic loss combines the reduced-form macroeconomic proxy from **Burke et al. (2018)** with shaded WBGT labor-capacity loss from **Dunne et al. (2013)**, **Kjellstrom et al. (2018)**, and **Parsons et al. (2021)**, modulated by 5-regime AC shielding (`ac_shield`) and income-stratified outdoor labor share (`s_outdoor`):

$$L_{macro} = GDP_{normal} \times \left(\frac{0.0127 \times \max(0, T_{mean} - 13)^2}{100}\right) \times (1 - 0.65 \cdot ac\_shield)$$

$$WBGT_{shade} = 0.7 \cdot T_w + 0.3 \cdot Tx5d, \qquad loss\_frac = \frac{1}{2}\left(1 + \operatorname{erf}\!\left(\frac{WBGT_{shade} - \mu}{\sigma\sqrt{2}}\right)\right)$$

$$L_{total} = \max(L_{macro}, L_{acute}) + 0.35 \cdot \min(L_{macro}, L_{acute})$$

Sectoral `erf` parameters: Heavy (`μ=32.47°C, σ=4.16`), Moderate (`μ=33.49°C, σ=3.94`), Light (`μ=35.33°C, σ=3.94`). The `0.35` anti-double-counting blend weight is a calibrated assumption. For cool/high-altitude cities where `Tx5d < 26°C`, a P95 anomaly disruption floor applies. *(Legacy `ILO (2019)` `0.40 × 0.20` flat fraction was removed in Science v2 / Phase 1.)*

---

## 5. Survivability Thresholds (Wet-Bulb)

Wet-bulb temperature (WBT) is computed deterministically using the Stull (2011) empirical formula with ERA5 P95 humidity. 

Critical Limit: The engine recognizes 31.0°C WBT as the onset of severe danger, and 35.0°C WBT as the theoretical limit of human thermoregulation and survivability, as defined by Sherwood & Huber (2010). Above these thresholds, a $\kappa$ (kappa) steepness multiplier accelerates the Relative Risk.

---

## 6. Limitations & Transparency Disclosures

OpenPlanet provides research-grade estimates intended for analytical modeling. We explicitly disclose the following limitations:
1. **Projection Horizon:** Projections are strictly capped at 2050. Post-2050 scenarios require independent application of IPCC AR6 regional deltas and are outside this engine's validated scope.
2. **City GDP:** City-level GDP uses GHS-UCDB R2024A Kummu 2020 PPP scaled to latest World Bank WDI nominal USD (`wb_nom_gdp_usd / wb_ppp_2020_2017int`) across 11,117 urban centres; French overseas departments use published INSEE 2022–2024 figures in `socio_vault.json`.
3. **Mortality Confidence & Production Backtest:** Reproducible via `python scripts/backtest_production_model.py` (`docs/production_backtest_report.json`): unsaturated acute benchmark MAPE `40.7%` (bias `−36.7%`, MAE `1,611.2` deaths, `3/5` within 2×); **production saturated** (`6°C` asymptote, `0.35` AF cap) MAPE `58.3%` (bias `−58.3%`, MAE `2,639.6` deaths, `2/5` within 2×); **Science v2** (saturated + regime acclimatization + HDI modifier) MAPE `60.6%` (bias `−60.6%`, MAE `2,715.8` deaths, `2/5` within 2×). Acute short-duration events are systematically undershot because β = 0.0801 is a chronic seasonal coefficient. Where `pct_over65` is null in `socio_vault.json` (e.g., French DOMs), the engine flags `pct_over65_source: "fallback_estimated"`.
4. **Spatial Resolution & Uncertainty Separation:** ERA5 operates at ~0.25° (~31 km) and CMIP6 HighResMIP at ~20–50 km. Observed CMIP6 2-model climate spread (`MRI-AGCM3-2-S` vs `MPI-ESM1-2-XR`) is distinct from assumed impact screening bands (`±15%` mortality, `±8%` direct economic loss). 30-year ROI defaults to `0%` discount rate (undiscounted nominal), with `3%` (`19.60×`) / `5%` (`15.37×`) social discount sensitivity toggles in the UI.
5. **No Deterministic Forecasting:** All outputs represent plausible risk horizons under stated SSP scenarios, not meteorological forecasts.
6. **Socioeconomic Provenance:** Vault data reflects 2023-2024 census/World Bank snapshots. Values are periodically reviewed; dynamic scraping is explicitly prohibited to prevent data poisoning.

---

## 7. Scientific Citations

- Gasparrini A. et al. (2017). Projections of temperature-related excess mortality under climate change scenarios. Lancet Planetary Health.
- Burke M. et al. (2018). Global non-linear effect of temperature on economic production. Nature.
- Dunne J.P., Stouffer R.J. & John J.G. (2013). Reductions in labour capacity from heat stress under climate warming. *Nature Climate Change.*
- Kjellstrom T. et al. (2018). Estimating population heat exposure and impacts on working people. *Int. J. Biometeorology.*
- Parsons L.A. et al. (2021). Global labor loss due to humid heat exposure underestimated. *Environ. Res. Lett.*
- EC JRC GHS-UCDB R2024A (2024). Global Human Settlement Urban Centre Database.
- Sherwood S.C. & Huber M. (2010). An adaptability limit to climate change due to heat stress. PNAS.
- Anderson, G.B., & Bell, M.L. (2011). Heat Waves in the United States: Mortality Risk during Heat Waves and Effect Modification... Environmental Health Perspectives.
- Hersbach H. et al. (2020). The ERA5 global reanalysis. Q. J. R. Meteorol. Soc.
- IPCC AR6 WG1 (2021). Climate Change 2021: The Physical Science Basis. Cambridge University Press.
