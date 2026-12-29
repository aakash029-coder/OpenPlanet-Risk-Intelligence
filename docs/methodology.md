# OpenPlanet: Scientific Protocol & Methodology

Version: 2.4.0 (Science v2.4 — Defensible Scientific Framework)  
Architecture: Stateless, vectorized pure-function pipeline (Python/NumPy)

> **Data Integrity Statement:** Socioeconomic inputs are anchored to **11,117 verified EC JRC GHS-UCDB R2024A urban centres** (`cities_11k.parquet`, R2-cached) paired with World Bank WDI nominal USD GDP, an offline ~218-economy empirical vault (`country_vault.json`: World Bank WDI/ILOSTAT `CC BY 4.0`, ICP PPP ratios, IEA/Pavanello 2021 AC anchors), and country/territory crude death rates (including INSEE 2022–2024 records for French overseas departments `REU`/`MTQ`/`MYT`/`GUF`). Missing upstream scientific inputs fail closed with HTTP `503` (`ScientificDataUnavailableError`); zero silent defaults are substituted.

> **Projection Horizon:** OpenPlanet projections are **strictly capped at 2050** for validated near-to-mid-century horizons (`2030`, `2040`, `2050`, evaluated individually — never linearly interpolated for `2040`). We do not extrapolate to 2075 or 2100. Requests for post-2050 years raise a validation error by design.

---

## 1. Abstract
The OpenPlanet Climate Engine is a high-resolution translation layer that converts raw climatological data into localized financial and epidemiological risk metrics. It operates as a deterministic, purely functional pipeline, ensuring reproducibility and strict separation between spatial data querying and scientific computation.

Primary climate outputs for all 11,117 GHS-UCDB R2024A urban centres are driven by **Copernicus ERA5** (`2011–2020` analytical baseline; `1995–2024` decadal trend cards) and the **offline 12-model NASA NEX-GDDP-CMIP6 v2.0 daily downscaled ensemble** (`0.25°` / ~25–28 km, BCSD, native SSP2-4.5 and SSP5-8.5, true inter-model P10–P90 spread). For live fallback coordinates outside the 25 km cube snap radius, beyond 2050, or requesting `SSP1-2.6`, the engine falls back to the **7-model Open-Meteo CMIP6 HighResMIP ensemble** (`≥ 5/7` active model quorum). Outputs feed peer-reviewed Science v2.4 dose-response functions and a single-source-of-truth response contract (`climate_engine/api/contract.py`) shared identically by the Dashboard UI, Excel (`.xlsx`), Open Data exports, and 12-page WeasyPrint PDF dossiers.

---

## 2. Core Data Pipelines

### 2.1 Historical Baseline (ERA5)
The heatwave threshold is an emergent, data-driven property of each coordinate's contemporary climatology.
- Source: Copernicus C3S / ECMWF ERA5 reanalysis (precomputed inside `climate_cube_11k.parquet` for all 11,117 urban centres with lapse-rate elevation adjustment; Open-Meteo ERA5 archive fallback for off-grid coordinates).
- Resolution: ~0.25° / ~31 km spatial grid.
- Method: We compute the 95th percentile (P95) from daily $T_{\max}$ observations across the **2011–2020** analytical baseline decade (while **1995–2024** drives the 3-decade historical trend cards only).
- **Peak TXx & Tx5d:** **Peak TXx** is the ETCCDI annual maximum single-day temperature displayed in headline cards; **Tx5d** is the WMO hottest consecutive 5-day mean driving the Gasparrini dose-response and WBGT equations.
- Humidity & Wet-Bulb: Precomputed ERA5 co-occurring daily-max wet-bulb temperature P95 + NEX-GDDP-CMIP6 v2.0 $\Delta WBT$ delta (with Stull 2011 empirical equation fallback for non-cube coordinates).

### 2.2 Future Projections (CMIP6 Ensembles) — Horizon: 2050
- **Primary (11,117 cube cities):** Offline **12-model NASA NEX-GDDP-CMIP6 v2.0** ensemble (`CC0-1.0`, BCSD downscaled, `0.25°`, 9-year averaging windows centered on `2030`, `2040`, `2050`: `2026–2034`, `2036–2044`, `2046–2054`). Serves **native SSP2-4.5 and SSP5-8.5** deltas with **zero double-scaling**, **zero cross-year median clamping**, and **4-decimal internal cube precision** to avoid premature double-rounding. Headline values report the ensemble median (`P50`) with true inter-model `P10–P90` spread propagated through mortality and economic equations (`spread_method: "nex_gddp_cmip6_v2_intermodel_p10_p90"`).
- **Live Fallback (non-cube coordinates):** **7-model Open-Meteo CMIP6 HighResMIP** ensemble (`CMCC-CM2-VHR4`, `FGOALS-f3-H`, `HiRAM-SIT-HR`, `MRI-AGCM3-2-S`, `EC-Earth3P-HR`, `MPI-ESM1-2-XR`, `NICAM16-8S`; `≥ 5/7` quorum; `SSP2-4.5` pattern-scaled from HighResMIP ~SSP5-8.5; `spread_method: "cmip6_highresmip_intermodel_p10_p90"`).
- **Mid-century TXx overlap:** Single-day `TXx` medians can occasionally overlap between SSP2-4.5 and SSP5-8.5 across 9-year averaging windows before forcing pathways diverge; PDF dossiers emit the Page 5 overlap note conditionally only when `display_contract.has_txx_overlap` is `True`.

**Projection horizon is strictly capped at 2050.** No extrapolation to 2075 or 2100 is performed. Institutional users requiring indicative end-century risk should apply IPCC AR6 WG1 published regional warming deltas independently.

### 2.3 Socioeconomic & Geospatial Data — GHS-UCDB R2024A (11,117 Verified Urban Centres)
Population, nominal GDP, urban polygon footprints, built fraction, tree canopy, albedo, Local Climate Zone (LCZ), Köppen-Geiger class, WRI Aqueduct 4.0 water-stress status, and flood indices are sourced from **EC JRC GHS-UCDB R2024A** merged with World Bank WDI nominal USD (`cities_11k.parquet` + `ucdb_polygons.parquet`), paired with **ESA WorldCover 10 m (2021 v200)** permanent-water masking on adaptive **Uber H3 (`r7–r9`)** grids and an optional live **NASA/USGS Landsat 8 & 9 (`lwir11`) 100 m LST** toggle:
- **11,117 verified urban centres** with finite `pop_2025 > 0` and World Bank nominal GDP.
- Reproducible cleanup via `etl/cleanup_cities_11k_p2.py` (zero placeholder names, `REU`/`MTQ`/`MYT`/`GUF` ISO3 separation with INSEE 2022–2024 `socio_vault.json` entries, open-land canopy ceiling, `water_stress_status: "known" | "unknown"` with zero silent `+30%`/`1.5` defaults, unique `export_slug`).
- Low-rainfall flood guardrail: cities with `rx1day_mm < 50.0 mm` are normalized at load time so they never emit `"Sponge-City"` / pluvial stormwater copy citing `Rx1day` as a riverine driver.
- Automated verification in `tests/test_dataset_integrity.py`, `tests/test_global_11k_invariants.py`, `tests/test_archetype_ui_pdf_parity.py`, and `scripts/audit_dataset.py`.

---

## 3. Epidemiological Translation Model

Heat-attributable mortality utilizes the dose-response framework established by Gasparrini et al. (2017), calibrated via **20-event all-cause Leave-One-Out Cross-Validation (LOOCV)** (`scripts/calibrate_mortality_model.py`, `climate_engine/data/heatwave_benchmark.json`).

### 3.1 Relative Risk (RR) and Attributable Fraction (AF)
Using the unsaturated excess-heat response (`S = ∞`) and calibrated safety cap (`AF_max = 0.65`) selected by LOOCV across 20 all-cause historical heatwaves:

$$\Delta T = \max(0, Tx5d - T_{P95}), \qquad RR = \exp(\beta \times \Delta T), \qquad \beta = 0.0801$$

$$AF = \min\!\left(\frac{RR - 1}{RR},\; 0.65\right)$$

### 3.2 Attributable Deaths
Total heat-attributable mortality combines World Bank baseline crude death rates, GHS-UCDB urban populations, and the composite vulnerability multiplier `V`:

$$Deaths = Pop \times \left(\frac{DR}{1000}\right) \times \left(\frac{HW}{365}\right) \times AF \times V$$

Where $V = (AC \times Age \times Health)^{1/3} \times Regime_{Acclim} \times HDI_{CapacityMod}$ accounts for GDP/AC proxy, age structure, healthcare capacity, 5-regime Köppen acclimatization, and HDI modulation. Missing baseline death rates fail closed with HTTP `503`.

---

## 4. Economic Vulnerability Model (Science v2)

Direct economic loss combines the incremental annual warming growth-rate drag from **Burke, Hsiang & Miguel (2015)** (`T* = 13.04 °C`, `|β₂| = 0.000487`, applied as a reduced-form single-year flow loss screening proxy relative to each city's ERA5 baseline mean temperature `T_base`; **Burke et al., 2018** cited for mitigation-target context) with shaded WBGT labor-capacity loss from **Dunne et al. (2013)**, **Kjellstrom et al. (2018)**, and **Parsons et al. (2022)**, modulated by 5-regime AC shielding (`ac_shield`, with thermal-regime attenuation for cold/high-altitude cities where `mean_temp < 10 °C` and `utci_hot_days_2020 == 0` so AC ownership does not inherit hot-city national anchors) and World Bank ILOSTAT-anchored outdoor labor share (`s_outdoor`):

$$L_{macro} = GDP_{normal} \times 0.000487 \times \max\!\left(0,\; \max(0, T_{mean} - 13.04)^2 - \max(0, T_{base} - 13.04)^2\right) \times (1 - 0.65 \cdot ac\_shield)$$

$$WBGT_{shade} = 0.7 \cdot T_w + 0.3 \cdot Tx5d, \qquad loss\_frac = \frac{1}{2}\left(1 + \operatorname{erf}\!\left(\frac{WBGT_{shade} - \mu}{\sigma\sqrt{2}}\right)\right)$$

$$L_{total} = \max(L_{macro}, L_{acute}) + 0.35 \cdot \min(L_{macro}, L_{acute})$$

Sectoral `erf` parameters: Heavy (`μ=32.47°C, σ=4.16`), Moderate (`μ=33.49°C, σ=3.94`), Light (`μ=35.33°C, σ=3.94`). The `0.35` anti-double-counting blend weight is a calibrated assumption. For cool/high-altitude cities where `Tx5d < 26°C` and `HW > 0`, a continuous P95 anomaly disruption floor (`GDP × 0.00015 × HW / 365`) applies so cooling across `26°C` remains strictly monotonic. *(Legacy `ILO (2019)` `0.40 × 0.20` flat fraction was removed in Science v2.)*

---

## 5. Survivability Thresholds (Wet-Bulb)

Primary wet-bulb temperature (WBT) uses precomputed ERA5 daily-max WBT P95 plus NEX-GDDP-CMIP6 v2.0 $\Delta WBT$ delta (with Stull 2011 empirical equation fallback for non-cube coordinates).

Critical Limits: The engine recognizes **31.0°C WBT** as the unified lethal-danger screening threshold and **35.0°C WBT** as the theoretical physiological survivability ceiling (Sherwood & Huber, 2010).

---

## 6. Limitations & Transparency Disclosures

OpenPlanet provides research-grade screening estimates intended for analytical modeling. We explicitly disclose the following limitations:
1. **Projection Horizon:** Projections are strictly capped at 2050. Post-2050 scenarios require independent application of IPCC AR6 regional deltas and are outside this engine's validated scope.
2. **City GDP:** City-level GDP uses GHS-UCDB R2024A Kummu 2020 PPP scaled to latest World Bank WDI nominal USD (`wb_nom_gdp_usd / wb_ppp_2020_2017int`) across 11,117 urban centres; French overseas departments use published INSEE 2022–2024 figures in `socio_vault.json`.
3. **Mortality Confidence & LOOCV Backtest:** Reproducible via `python scripts/calibrate_mortality_model.py` and `python scripts/backtest_production_model.py` (`docs/production_backtest_report.json`):
   - **Calibrated Science v2.4 production model (`S = ∞`, `AF_max = 0.65`, 20-event all-cause LOOCV):** out-of-sample **MAPE `54.3%`** · **MdAPE `54.0%`** · mean log-bias `−0.615` · **`9/20` within 2×**.
   - **Historical comparison (legacy `S = 6.0 °C`, `0.35` AF cap):** 20-event LOOCV MAPE `60.4%` / MdAPE `59.8%` / `8/20` within 2× (rejected in 20/21 folds); legacy 5-event slice MAPE `58.3%` (`60.6%` with regime/HDI), `2/5` within 2×.
   - Acute short-duration events remain systematically undershot because β = 0.0801 is a seasonal epidemiological coefficient. Where `pct_over65` is null in `socio_vault.json` (e.g., French DOMs), the engine flags `pct_over65_source: "fallback_estimated"`.
4. **Spatial Resolution & Uncertainty Separation:** ERA5 operates at ~0.25° (~31 km) and NASA NEX-GDDP-CMIP6 v2.0 at 0.25° (~25–28 km). Reported **P10–P90 bands** propagate **true inter-model GCM climate forcing spread** (12-model NEX-GDDP cube; 7-model HighResMIP fallback) through the mortality and economic equations — distinct from structural epidemiological/economic parameter uncertainty. 30-year ROI defaults to `0%` discount rate (undiscounted nominal), with `3%` (`19.60×`) / `5%` (`15.37×`) social discount sensitivity toggles in the UI and PPP-adjusted Capex via World Bank ICP (`[0.22, 1.45]` clamp).
5. **No Deterministic Forecasting:** All outputs represent plausible risk horizons under stated SSP scenarios, not meteorological forecasts.
6. **Socioeconomic Provenance:** Vault data reflects latest World Bank WDI/ILOSTAT/ICP releases (2023–2025) and published IEA/Pavanello (2021) anchors. Values are periodically reviewed; dynamic scraping is explicitly prohibited to prevent data poisoning.
7. **Uncalibrated Heuristic Screening Proxies:** Beyond peer-reviewed dose-response equations, the following parameters are explicitly disclosed as uncalibrated cross-city screening proxies (not locally fitted regressions):
   - **`OP-CVI` composite vulnerability weights** (`vulnerability.py`: AC/wealth, age, healthcare geometric mean, metro productivity premium `[1.25, 1.35]`), plus 5-regime acclimatization multipliers (`0.85–1.15×`) and HDI capacity modifier (`0.80–1.25×`).
   - **Economic blend weight (`w = 0.35`)**, AC shield logistic ceilings (`30–72%`), and acute infrastructure exceedance threshold `T_adapt = min(34, max(26, T_mean + 8°C))`.
   - **Spatial UHI weights (`_helpers.py`):** `_UHI_DECAY_PARAMS` (`risk_core_offset`, `risk_decay_per_km`) and normalized H3 `risk_weight` (`[0.05, 1.0]`) are literature-informed spatial weights, not direct city-level LST regressions.
   - **Adaptation feasibility & costing rules (`contract.py` / `country_vault.py`):** water-stress canopy expansion caps (`15% / 10% / 5%`), linear heatwave-day cooling slope (`3.5 d/°C`), and PPP-scaled Capex cost factors (`0.50×` canopy / `0.30×` albedo).

---

## 7. Scientific Citations

- Thrasher B. et al. (2022). NASA Global Daily Downscaled Projections, CMIP6 (NEX-GDDP-CMIP6). *Scientific Data.*
- Gasparrini A. et al. (2017). Projections of temperature-related excess mortality under climate change scenarios. *Lancet Planetary Health.*
- Burke M., Hsiang S.M. & Miguel E. (2015). Global non-linear effect of temperature on economic production. *Nature* 527(7577): 235–239. doi:10.1038/nature15725.
- Burke M., Alampay Davis W.M. & Diffenbaugh N.S. (2018). Large potential reduction in economic damages under UN mitigation targets. *Nature* 557(7706): 549–553. doi:10.1038/s41586-018-0071-9.
- Dunne J.P., Stouffer R.J. & John J.G. (2013). Reductions in labour capacity from heat stress under climate warming. *Nature Climate Change.*
- Kjellstrom T. et al. (2018). Estimating population heat exposure and impacts on working people. *Int. J. Biometeorology.*
- Parsons L.A., Masuda Y.J., Kroeger T., Shindell D., Wolff N.H. & Spector J.T. (2022). Global labor loss due to humid heat exposure underestimated for outdoor workers. *Environ. Res. Lett.* 17(1): 014050. doi:10.1088/1748-9326/ac3dae.
- Pavanello F. et al. (2021). Air-conditioning and the adaptation cooling deficit in emerging economies. *Nature Communications.*
- EC JRC GHS-UCDB R2024A (2024). Global Human Settlement Urban Centre Database.
- Zanaga D. et al. (2022). ESA WorldCover 10 m 2021 v200. *Zenodo.*
- Sherwood S.C. & Huber M. (2010). An adaptability limit to climate change due to heat stress. *PNAS.*
- Stull R. (2011). Wet-bulb temperature from relative humidity and air temperature. *J. Appl. Meteorol. Climatol.*
- Anderson, G.B., & Bell, M.L. (2011). Heat Waves in the United States: Mortality Risk during Heat Waves and Effect Modification. *Environmental Health Perspectives.*
- Hersbach H. et al. (2020). The ERA5 global reanalysis. *Q. J. R. Meteorol. Soc.*
- IPCC AR6 WG1 (2021). Climate Change 2021: The Physical Science Basis. Cambridge University Press.
