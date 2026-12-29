/**
 * lib/methodologyContent.ts — Single source of truth for OpenPlanet's canonical
 * Methodology, parameters, backtests, WBT threshold ladder, upstream datasets,
 * licensing, and peer-reviewed references.
 *
 * Consumed by the live Methodology tab (MethodologyModule.tsx) and kept aligned
 * with the backend WeasyPrint dossier template (climate_engine/reporting/templates/dossier.html)
 * and canonical JSON (climate_engine/reporting/methodology_canonical.json).
 */

import { ASSUMED_BANDS } from '@/lib/assumedBands';

export const DOSSIER_VERSION = {
  engine: 'OpenPlanet Science v2.4',
  dataset: 'GHS-UCDB R2024A + ERA5 (2011–2020) + NEX-GDDP-CMIP6 v2.0 (12 models)',
  template: 'Dossier A4 v2.4',
} as const;

export const MODEL_PARAMETERS = [
  { param: 'Dose-response slope (β)', value: '0.0801', status: 'Peer-Reviewed (Gasparrini 2017)', sensitivity: 'High (~40%/°C deaths)', scope: 'Mortality' },
  { param: 'Excess-heat asymptote (S)', value: '∞ (unsaturated)', status: 'Empirically calibrated (20-event LOOCV; MdAPE 54.0%, MAPE 54.3%)', sensitivity: 'High at >6°C ΔT', scope: 'Mortality' },
  { param: 'AF safety cap', value: `${ASSUMED_BANDS.mortality_af_cap.toFixed(2)} (${Math.round(ASSUMED_BANDS.mortality_af_cap * 100)}%)`, status: 'Empirically calibrated (20-event LOOCV; binds >13.1°C raw excess)', sensitivity: 'Binds >13.1°C raw excess', scope: 'Mortality' },
  { param: 'Regime acclimatization', value: '0.85–1.15×', status: 'assumed · TODO(science)', sensitivity: 'Linear (±15%)', scope: 'Mortality (Arid–Temp)' },
  { param: 'HDI composite capacity modifier', value: '0.80–1.25×', status: 'assumed · TODO(science) collinearity w/ physicians/1k', sensitivity: 'Linear (1.25−0.45·HDI)', scope: 'Mortality' },
  { param: 'Macro/acute blend weight', value: `${ASSUMED_BANDS.economics_macro_acute_blend_weight.toFixed(2)}`, status: 'assumed · TODO(science)', sensitivity: 'Moderate (secondary term)', scope: 'Economics' },
  { param: 'AC shield ceiling by regime', value: '30%–72%', status: 'assumed · TODO(science)', sensitivity: 'High in wealthy hot cities', scope: 'Economics' },
  { param: 'AC shield GDP midpoint', value: '$18k–$40k', status: 'assumed · TODO(science)', sensitivity: 'Moderate (logistic inflection)', scope: 'Economics' },
  { param: 'Chronic / labor AC weights', value: '0.65× / 0.50×', status: 'assumed · TODO(science)', sensitivity: 'Moderate', scope: 'Economics' },
  { param: 'Acute infra threshold (T_adapt)', value: 'min(34, max(26, T_mean + 8°C))', status: 'assumed · TODO(science)', sensitivity: 'High near threshold', scope: 'Economics' },
  { param: 'HW reduction per °C cooling', value: `${ASSUMED_BANDS.hw_days_per_cooling_c.toFixed(1)} d/°C`, status: 'assumed · TODO(science)', sensitivity: 'Linear', scope: 'Mitigation' },
  { param: 'ROI canopy / albedo scaling', value: '0.50× / 0.30×', status: 'assumed · TODO(science)', sensitivity: 'Linear on capex', scope: 'ROI Engine' },
  { param: 'WBT Danger / Critical / Cap', value: `${ASSUMED_BANDS.wbt_danger_threshold_c.toFixed(0)} / ${ASSUMED_BANDS.wbt_critical_threshold_c.toFixed(0)} / ${ASSUMED_BANDS.wbt_survivability_cap_c.toFixed(0)} °C`, status: '28°C assumed buffer · ≥31°C Vecellio 2022 · 35°C Sherwood & Huber 2010 / Raymond 2020', sensitivity: 'Badge classification', scope: 'Wet-Bulb' },
  { param: 'Mortality display band', value: `±${ASSUMED_BANDS.mortality_display_band_pct}%`, status: 'assumed · TODO(science)', sensitivity: 'Flat band (~40%/°C unprop.)', scope: 'UI Display Band' },
  { param: 'Economic display band', value: `±${ASSUMED_BANDS.economic_display_band_pct}%`, status: 'assumed · TODO(science)', sensitivity: 'Flat band', scope: 'UI Display Band' },
  { param: 'Heatwave / TXx display bands', value: `±${ASSUMED_BANDS.heatwave_days_display_band_pct}% / ±${ASSUMED_BANDS.peak_txx_display_band_c.toFixed(1)}°C`, status: 'assumed · TODO(science)', sensitivity: 'Flat band', scope: 'UI Display Band' },
] as const;

export const BACKTESTS = [
  { event: 'Andhra Pradesh, India', year: '2015', duration: '12 days', observed: '4,620', unsat: '5,075', unsatErr: 9.8, prod: '4,416', prodErr: -4.4, sciV2: '3,534', sciV2Err: -23.5 },
  { event: 'England, United Kingdom', year: '2022', duration: '5 days', observed: '3,271', unsat: '2,725', unsatErr: -16.7, prod: '2,591', prodErr: -20.8, sciV2: '1,789', sciV2Err: -45.3 },
  { event: 'Moscow, Russia', year: '2010', duration: '44 days', observed: '11,300', unsat: '8,104', unsatErr: -28.3, prod: '8,374', prodErr: -25.9, sciV2: '5,105', sciV2Err: -54.8 },
  { event: 'Paris, France', year: '2003', duration: '9 days', observed: '4,500', unsat: '1,196', unsatErr: -73.4, prod: '1,123', prodErr: -75.0, sciV2: '681', sciV2Err: -84.9 },
  { event: 'Chicago, United States', year: '1995', duration: '5 days', observed: '739', unsat: '184', unsatErr: -75.1, prod: '181', prodErr: -75.5, sciV2: '127', sciV2Err: -82.8 },
] as const;

export interface WbtTierRow {
  range: string;
  tier: string;
  color: string;
  description: string;
  minC: number;
  maxC: number;
}

export const WBT_THRESHOLD_LADDER: ReadonlyArray<WbtTierRow> = [
  { range: '< 26.0 °C', tier: 'Stable', color: '#0D9488', description: 'Evaporative cooling effective for healthy adults at rest and moderate work.', minC: -Infinity, maxC: 26.0 },
  { range: '26.0 – 27.9 °C', tier: 'Caution', color: '#CA8A04', description: 'Elevated thermal load during sustained outdoor exertion; hydration and rest cycles advised.', minC: 26.0, maxC: 28.0 },
  { range: '28.0 – 30.9 °C', tier: 'Danger — Severe Outdoor Labor Stress', color: '#EA580C', description: 'Sharp loss in heavy/moderate work capacity (assumed operational buffer before empirical uncompensable limit).', minC: 28.0, maxC: 31.0 },
  { range: '31.0 – 34.9 °C', tier: 'Lethal Risk Threshold', color: '#E11D48', description: 'Empirical uncompensable heat-stress onset for young, healthy adults (Vecellio et al. 2022, PSU HEAT).', minC: 31.0, maxC: 35.0 },
  { range: '≥ 35.0 °C', tier: 'Sherwood–Huber Theoretical Limit', color: '#7F1D1D', description: 'Theoretical physiological ceiling of human thermoregulation; sustained exposure is fatal even in shade.', minC: 35.0, maxC: Infinity },
];

export interface CanonicalMethodologySection {
  num: string;
  title: string;
  paragraphs: string[];
  equation?: string;
}

export const CANONICAL_METHODOLOGY_SECTIONS: ReadonlyArray<CanonicalMethodologySection> = [
  {
    num: '01',
    title: 'Climate Data Sources & ERA5 / CMIP6 Baseline',
    paragraphs: [
      'Analytical temperature baselines, P95 heatwave thresholds, and annual means anchor to the Copernicus C3S ERA5 reanalysis (2011–2020 analytical delta baseline, 0.25° / ~25–28 km grid). Historical Climate Record cards separately summarize three observed decades (1995–2024).',
      'Primary forward projections for all 11,117 GHS-UCDB urban centres use the offline 12-model NASA NEX-GDDP-CMIP6 v2.0 daily downscaled ensemble (0.25° / ~25–28 km, BCSD, native SSP2-4.5 and SSP5-8.5; 2011–2020 baseline formed from 2011–2014 historical + 2015–2020 SSP; 9-year windows 2026–2034, 2036–2044, 2046–2054). Live fallback pathway only (out-of-cube >25 km, year >2050, or SSP1-2.6): 7-model CMIP6 HighResMIP via Open-Meteo (CMCC-CM2-VHR4, FGOALS-f3-H, HiRAM-SIT-HR, MRI-AGCM3-2-S, EC-Earth3P-HR, MPI-ESM1-2-XR, NICAM16-8S; ≥5/7 quorum, pattern-scaled relative to 2011–2020 by ΔT_SSP / ΔT_SSP5-8.5).',
      'Urban morphology, population, and built-area fractions come from EC JRC GHS-UCDB R2024A (11,117 verified urban centres). Baseline water stress and flood exposure come from WRI Aqueduct 4.0. Missing Aqueduct coverage is flagged honestly as "unknown" (never imputed as 1.5/5).',
    ],
    equation: 'Fallback pathway only: ΔT_SSP(y) = ΔT_HighResMIP(y) × (ΔT_global,SSP / ΔT_global,SSP5-8.5)',
  },
  {
    num: '02',
    title: 'Heatwave-Attributable Mortality (>P95 Days)',
    paragraphs: [
      'OpenPlanet uses a reduced-form acute heatwave approximation (>P95 days, LOOCV-calibrated unsaturated ΔT and AF cap 0.65 across 20 all-cause historical heatwaves) parameterized from Gasparrini et al. (2017, Lancet Planetary Health)—not a full DLNM epidemiological reproduction. Restricting exposure to >P95 days yields a conservative acute-heatwave subset rather than all-summer heat mortality.',
      'Composite vulnerability V combines AC/wealth, age structure (real socio_vault.json pct_over65 when available, explicitly flagged fallback_estimated otherwise), and physicians/1k as a geometric mean, multiplied by climate-regime acclimatization (0.85–1.15×) and HDI capacity modulation (clamp(1.25 − 0.45·HDI, 0.80, 1.25)).',
      'Uncertainty bands propagate the active CMIP6 inter-model P10–P90 climate forcing (12-model NEX-GDDP-CMIP6 v2.0 offline cube; 7-model HighResMIP live fallback) through the same mortality equation; structural epidemiological parameter uncertainty remains distinct from climate-model spread. Unrounded engine floats compute headline figures; intermediate table cells are rounded for readability.',
    ],
    equation: 'D = Pop × (DR/1000) × (HW/365) × min((e^(0.0801·ΔT)−1)/RR, 0.65) × V',
  },
  {
    num: '03',
    title: 'Hybrid Bipartite Economic & Labor Productivity Model',
    paragraphs: [
      'Direct damages combine a reduced-form Burke, Hsiang & Miguel (2015, Nature 527:235–239; T* = 13.04 °C, |β₂| = 0.000487) incremental annual warming growth-rate drag relative to the city\'s ERA5 baseline mean temperature (applied as a single-year flow loss screening proxy to non-heatwave days; Burke et al. 2018 provides mitigation-target context) with acute shaded-WBGT labor productivity losses (Dunne et al. 2013: WBGT_shade = 0.7·Tw + 0.3·Ta; Kjellstrom et al. 2018 / Parsons et al. 2022 cumulative normal erf curves for Heavy 400W, Moderate 300W, and Light 200W sectors).',
      'Both channels are combined via the anti-double-counting blend L = max(L_macro, L_acute) + 0.35·min(L_macro, L_acute), where w = 0.35 is a calibrated assumption. Cool/high-altitude cities (Tx5d < 26°C) apply a bounded P95 anomaly disruption floor. Total City-Allocated GDP derives from GHS-UCDB R2024A Kummu 2020 PPP × (wb_nom_gdp_usd / wb_ppp_2020_2017int); GDP per capita divides that total by pop_2025.',
      'Economic totals combine a reduced-form macroeconomic drag proxy with acute shaded-WBGT labor and heat/grid/infrastructure-stress shock terms (included inside L_acute). Insured physical asset or structural flood-or-fire damage, supply-chain cascades, VSL mortality valuation, and public healthcare outlays are excluded. Reported low–high bands reflect propagated CMIP6 P10–P90 climate spread (12-model NEX-GDDP-CMIP6 v2.0 offline cube; 7-model HighResMIP live fallback); structural economic parameter uncertainty remains separate.',
    ],
    equation: 'L = max(L_macro, L_acute) + 0.35 × min(L_macro, L_acute)',
  },
  {
    num: '04',
    title: 'Wet-Bulb Thermodynamics (Stull 2011)',
    paragraphs: [
      'Primary wet-bulb projections pair co-occurring ERA5 daily-max wet-bulb (P95) with CMIP6 warming delta ΔWBT—avoiding artificial pairing of peak Tmax with non-co-occurring peak RH. ERA5 P95 RH is shown strictly as seasonal humidity context. Where co-occurring profiles are unavailable, the Stull (2011) empirical equation is used as fallback.',
      'Outputs follow the 4-tier operational ladder: <26.0°C Stable, 26.0–27.9°C Caution, 28.0–30.9°C Danger (severe outdoor labor stress), ≥31.0°C Lethal Risk Threshold (Vecellio et al. 2022), and ≥35.0°C Sherwood–Huber Theoretical Limit (hard physiological cap).',
    ],
    equation: 'Tw = T·atan(0.151977√(RH+8.313659)) + atan(T+RH) − atan(RH−1.676331) + 0.00391838·RH^1.5·atan(0.023101·RH) − 4.686035',
  },
  {
    num: '05',
    title: 'Urban Heat Island, H3 Spatial Decay & Adaptation Physics',
    paragraphs: [
      'Intra-city heat gradients map onto adaptive Uber H3 hexagonal grids (r7/r8/r9 scaled by urban footprint) using GHS-UCDB R2024A boundaries (OSM fallback) and masked strictly against ESA WorldCover 10 m 2021 v200 permanent water (Class 80 rivers/lakes/coasts and Class 0 ocean). Modelled UHI weights reflect real built-up vs. tree/park/bare land-cover fractions, 1-ring urban-fabric smoothing, water-edge cooling, and DEM elevation lapse rate—not direct satellite LST.',
      'Adaptation cooling sliders (tree canopy per Bowler et al. 2010; reflective cool roofs per Santamouris 2015) apply biome-gated dry-bulb cooling directly to temperature inputs (TXx, Tx5d, T_mean, HW_days) and humidity-dampened cooling to wet-bulb, then re-evaluate Gasparrini mortality and Burke/WBGT economics. Sliders respect city open-land and paintable-roof caps; 30-year ROI defaults to 0% discount rate (undiscounted nominal) with 3% (19.60×) and 5% (15.37×) PV toggles.',
    ],
  },
  {
    num: '06',
    title: 'Validation Benchmarks, Proxy Disclosures & Known Limitations',
    paragraphs: [
      'Reproducible 20-event all-cause historical heatwave backtests with strict Leave-One-Out Cross-Validation (scripts/calibrate_mortality_model.py → docs/production_backtest_report.json) show legacy S=6.0°C, AF_max=0.35 had MAPE = 60.4% (MdAPE = 59.8%, log-bias −0.921, 8/20 within 2×), while LOOCV-calibrated unsaturated S=∞, AF_max=0.65 improves out-of-sample MAPE = 54.3% (MdAPE = 54.0%, log-bias −0.615, 9/20 within 2×).',
      'Limitations: projections are strictly capped at 2050 (no post-2050 extrapolation); coarse ERA5 (0.25°) and CMIP6 (0.25° / ~25–28 km cube; ~20–50 km live fallback) cells do not resolve individual street canyons; nocturnal T_min shock and institutional care-system failures are unmodelled; outputs are directional research/screening proxies, not certified forecasts, actuarial ratings, or engineering filings.',
    ],
  },
];

export interface UpstreamDatasetRow {
  dataset: string;
  version: string;
  scope: string;
  url: string;
  license: string;
}

export const UPSTREAM_DATASETS: ReadonlyArray<UpstreamDatasetRow> = [
  {
    dataset: 'Copernicus C3S ERA5 Reanalysis',
    version: '2011–2020 baseline; 1995–2024 eras',
    scope: '0.25° (~25–28 km) daily Tmax/Tmean/RH/WBT',
    url: 'https://cds.climate.copernicus.eu/',
    license: 'Copernicus License (free & open)',
  },
  {
    dataset: 'NASA NEX-GDDP-CMIP6 v2.0',
    version: '12-model subset (v2.0, BCSD downscaled)',
    scope: '0.25° (~25–28 km), daily, 1950–2100, 60°S–90°N (native SSP2-4.5/5-8.5)',
    url: 'https://www.nccs.nasa.gov/services/data-collections/land-based-products/nex-gddp-cmip6',
    license: 'CC0-1.0 (NASA NCCS Public Domain)',
  },
  {
    dataset: 'Open-Meteo Weather & Climate API',
    version: 'CMIP6 HighResMIP (7 GCMs, ≥5/7 quorum; fallback)',
    scope: 'Live fallback pathway only (>25 km, >2050, or SSP1-2.6)',
    url: 'https://open-meteo.com/en/docs/climate-api',
    license: 'Non-Commercial Free Tier (CC BY 4.0 data)',
  },
  {
    dataset: 'EC JRC GHS-UCDB R2024A',
    version: 'R2024A (11,117 verified centres)',
    scope: 'Urban pop, footprint, built %, LCZ, Köppen, HDI',
    url: 'https://human-settlement.emergency.copernicus.eu/',
    license: 'CC BY 4.0 (European Commission JRC)',
  },
  {
    dataset: 'World Bank WDI / ILOSTAT',
    version: '2025 v2 API (218 ISO3 economies)',
    scope: 'GDP, CDR, age 65+, physicians, non-agri labor, PPP price ratio',
    url: 'https://data.worldbank.org/',
    license: 'CC BY 4.0',
  },
  {
    dataset: 'IEA / Pavanello et al. (2021)',
    version: '62 national AC anchors',
    scope: 'Residential AC ownership baseline (city-GDP adjusted)',
    url: 'https://www.iea.org/reports/the-future-of-cooling',
    license: 'Published research benchmarks',
  },
  {
    dataset: 'WHO GHO / UN WPP 2022',
    version: 'Age-specific mortality schedules',
    scope: 'National baseline mortality & demographic proxy',
    url: 'https://www.who.int/data/gho',
    license: 'CC BY-NC-SA 3.0 IGO (non-commercial)',
  },
  {
    dataset: 'WRI Aqueduct 4.0',
    version: 'v4.0 (2023)',
    scope: 'Baseline water stress, drought & flood indices',
    url: 'https://www.wri.org/aqueduct',
    license: 'CC BY 4.0',
  },
  {
    dataset: 'ESA WorldCover 10 m (2021 v200)',
    version: 'v200 (AWS Open Data COGs)',
    scope: '10 m land cover (built, tree, water mask)',
    url: 'https://doi.org/10.5281/zenodo.7254221',
    license: 'CC BY 4.0',
  },
  {
    dataset: 'OpenStreetMap & Uber H3',
    version: 'ODbL 1.0 / H3 v4.x (r7–r9)',
    scope: 'Fallback boundaries, light basemap & hex index',
    url: 'https://www.openstreetmap.org/copyright',
    license: 'Esri Light Gray Base / OSM ODbL 1.0 / Apache-2.0 (H3)',
  },
  {
    dataset: 'NASA/USGS Landsat 8 & 9 C2 L2 (lwir11)',
    version: 'Collection 2 Level-2 (Planetary Computer STAC)',
    scope: 'Optional observed 100 m surface temperature (dashboard toggle)',
    url: 'https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2',
    license: 'Public Domain (USGS / NASA)',
  },
];

export const PEER_REVIEWED_REFERENCES: ReadonlyArray<string> = [
  'Gasparrini A. et al. (2017). Projections of temperature-related excess mortality under climate change scenarios. The Lancet Planetary Health 1(9): e360–e367. doi:10.1016/S2542-5196(17)30156-0.',
  'Burke M., Hsiang S.M., Miguel E. (2015). Global non-linear effect of temperature on economic production. Nature 527(7577): 235–239. doi:10.1038/nature15725.',
  'Burke M., Davis W.M., Diffenbaugh N.S. (2018). Large potential reduction in economic damages under UN mitigation targets. Nature 557(7706): 549–553. doi:10.1038/s41586-018-0071-9.',
  'Dunne J.P., Stouffer R.J., John J.G. (2013). Reductions in labour capacity from heat stress under climate warming. Nature Climate Change 3: 563–566. doi:10.1038/nclimate1827.',
  'Kjellstrom T. et al. (2018). Estimating population heat exposure and impacts on working people in conjunction with climate change. Int. J. Biometeorology 62: 291–306. doi:10.1007/s00484-017-1407-0.',
  'Parsons L.A., Masuda Y.J., Kroeger T., Shindell D., Wolff N.H., Spector J.T. (2022). Global labor loss due to humid heat exposure underestimated for outdoor workers. Environ. Res. Lett. 17(1): 014050. doi:10.1088/1748-9326/ac3dae.',
  'Stull R. (2011). Wet-Bulb Temperature from Relative Humidity and Air Temperature. J. Applied Meteorology and Climatology 50(11): 2267–2269. doi:10.1175/JAMC-D-11-0143.1.',
  'Sherwood S.C., Huber M. (2010). An adaptability limit to climate change due to heat stress. PNAS 107(21): 9552–9555. doi:10.1073/pnas.0913352107.',
  'Vecellio D.J. et al. (2022). Evaluating the 35°C wet-bulb temperature adaptability threshold for young, healthy subjects (PSU HEAT Project). J. Appl. Physiol. 132(2): 340–345. doi:10.1152/japplphysiol.00738.2021.',
  'Raymond C., Matthews T., Horton R.M. (2020). The emergence of heat and humidity too severe for human tolerance. Sci. Adv. 6(19): eaaw1838. doi:10.1126/sciadv.aaw1838.',
  'Bowler D.E. et al. (2010). Urban greening to cool towns and cities: A systematic review of the empirical evidence. Landscape and Urban Planning 97(3): 147–155. doi:10.1016/j.landurbplan.2010.05.006.',
  'Santamouris M. (2015). Regulating the damaged thermostat of the cities. Energy and Buildings 91: 43–56. doi:10.1016/j.enbuild.2015.01.027.',
  'Oke T.R. (1982). The energetic basis of the urban heat island. Q. J. R. Meteorol. Soc. 108(455): 1–24. doi:10.1002/qj.49710845502.',
  'Hersbach H. et al. (2020). The ERA5 global reanalysis. Q. J. R. Meteorol. Soc. 146(730): 1999–2049. doi:10.1002/qj.3803.',
  'Thrasher B., Wang W., Michaelis A., Melton F., Lee T., Nemani R. (2022). NASA Global Daily Downscaled Projections, CMIP6. Scientific Data 9: 262. doi:10.1038/s41597-022-01393-4. (Dataset DOI 10.7917/OFSG3345; NASA NCCS v2.0 Tech Note, May 2025.)',
  'Zippenfenig P. (2023). Open-Meteo.com Weather API. Zenodo. Concept doi:10.5281/zenodo.7970649 (v14582479).',
  'Pavanello F., De Cian E., Davide M. et al. (2021). Air-conditioning and the adaptation cooling deficit in emerging economies. Nature Communications 12: 6460. doi:10.1038/s41467-021-26592-2.',
  'IEA (2018). The Future of Cooling: Opportunities for energy-efficient air conditioning. International Energy Agency, Paris.',
  'IPCC (2021). Climate Change 2021: The Physical Science Basis (AR6 WG1). Cambridge University Press.',
  'Zanaga D., Van De Kerchove R., Daems D., De Keersmaecker W., Brockmann C. et al. (2022). ESA WorldCover 10 m 2021 v200. Zenodo. doi:10.5281/zenodo.7254221 (CC BY 4.0).',
];
