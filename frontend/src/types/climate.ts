/**
 * types/climate.ts — Shared TypeScript interfaces for the climate data pipeline.
 *
 * All interfaces are exported from here and re-exported from ClimateDataContext.tsx
 * so existing importers remain unaffected.
 */

export interface AuditTrailClimateZone {
  detected_zone:    string;
  confidence:       number;
  diagnostic_flags: string[];
  lethal_risk_days: number;
  source:           string;
}

export interface AuditTrailMortality {
  formula:     string;
  variables:   Record<string, string | number>;
  computation: string;
  result:      number;
  source:      string;
}

export interface AuditTrailEconomics {
  formula:          string;
  zone_adjustment:  string;
  variables:        Record<string, string | number>;
  adjustment_notes: string[];
  computation:      string;
  result:           number;
  source:           string;
}

export interface AuditTrailWetbulb {
  formula:                 string;
  variables:               { T: number; RH: number; survivability_cap: string };
  result:                  number;
  capped:                  boolean;
  theoretical_uncapped:    number;
  lethal_risk_flag:        boolean;
  theoretical_35c_flag?:   boolean;
  source:                  string;
}

export interface AuditTrail {
  climate_zone: AuditTrailClimateZone;
  mortality:    AuditTrailMortality;
  economics:    AuditTrailEconomics;
  wetbulb:      AuditTrailWetbulb;
}

export interface Projection {
  year: number;
  source: string;
  heatwave_days: number;
  heatwave_days_exact?: number;
  peak_tx5d_c: number;
  peak_txx_c?: number;
  mean_temp_c: number;
  attributable_deaths: number;
  economic_decay_usd: number;
  economic_branch?: string;
  loss_label?: string;
  loss_scope?: string;
  wbt_max_c: number;
  uhi_intensity_c: number;
  grid_stress_factor: number;
  survivability_status: "STABLE" | "DANGER" | "CRITICAL";
  n_models: number;
  ensemble_size?: number;
  ensemble_total?: number;
  txx_low?: number;
  txx_high?: number;
  tx5d_low?: number;
  tx5d_high?: number;
  hw_days_low?: number;
  hw_days_high?: number;
  wbt_low?: number;
  wbt_high?: number;
  deaths_low?: number;
  deaths_high?: number;
  econ_loss_low?: number;
  econ_loss_high?: number;
  region: string;
  audit_trail?: AuditTrail;
}

export interface ClimateBaseline {
  baseline_mean_c: number;
}

export interface ResponseMetadata {
  data_lineage: 'empirical_api' | 'statistical_fallback';
  coverage_method?: string;
  grid_temp_min?: number | null;
  grid_temp_max?: number | null;
  color_scale_domain?: [number, number] | null;
}

export interface UrbanProfileData {
  ucdb_id: number;
  city_name: string;
  country_name: string;
  iso3: string;
  pop_2025: number;
  area_km2: number;
  pop_density_per_km2: number;
  global_pop_rank: number;
  country_pop_rank: number;
  country_city_count: number;
  global_density_percentile: number;
  built_pct: number | null;
  global_built_percentile: number;
  building_height_avg_m: number | null;
  lcz_code: number | null;
  lcz_label: string;
  koppen_code: string | null;
  koppen_label: string;
  koppen_ssp245_2070?: string | null;
  koppen_ssp245_2070_label?: string | null;
  koppen_ssp585_2070?: string | null;
  koppen_ssp585_2070_label?: string | null;
  utci_hot_days_1970?: number | null;
  utci_hot_days_1990?: number | null;
  utci_hot_days_2020?: number | null;
  utci_hot_days_delta_50yr?: number | null;
  gdp_nominal_usd: number | null;
  gdp_per_capita_usd: number | null;
  gdp_year: number | null;
  hdi_2020: number | null;
  hdi_tier: string | null;
  life_expectancy_2020: number | null;
  hospitals_count: number | null;
  hospitals_per_100k: number | null;
  current_tree_canopy_pct?: number | null;
  current_surface_albedo?: number | null;
  water_stress_score?: number | null;
  water_stress_status?: 'known' | 'unknown' | string | null;
  water_stress_label?: string | null;
  density_anomaly_flag?: boolean | null;
  export_slug?: string | null;
  water_depletion_score?: number | null;
  drought_risk_score?: number | null;
  riverine_flood_risk_score?: number | null;
  coastal_flood_risk_score?: number | null;
  pluvial_flood_risk_score?: number | null;
  overall_water_risk_score?: number | null;
  rx1day_mm?: number | null;
  dominant_flood_type?: string | null;
  mitigation_primary_action?: string | null;
  mitigation_secondary_action?: string | null;
  mitigation_priority?: string | null;
  mitigation_reason?: string | null;
  max_feasible_canopy_increase_pct?: number | null;
  canopy_water_warning?: boolean | null;
  paintable_roof_fraction_cap?: number | null;
  source: string;
}

export interface CountryVaultProvenance {
  iso3?: string | null;
  outdoor_labor_share?: number | null;
  outdoor_labor_source?: string | null;
  outdoor_labor_year?: number | null;
  ac_ownership_est?: number | null;
  ac_national_pct?: number | null;
  city_gdp_ratio?: number | null;
  ac_source?: string | null;
  ac_source_label?: string | null;
  ppp_price_level_ratio?: number | null;
  ppp_year?: number | null;
  ppp_source_label?: string | null;
  ppp_is_fallback?: boolean | null;
}

export interface AdaptationPreset {
  canopy_pct: number;
  albedo_pct: number;
  cooling_c: number;
  wbt_cooling_c: number;
  peak_txx_c: number;
  peak_tx5d_c: number;
  wbt_max_c: number;
  hw_days: number;
  deaths: number;
  deaths_avoided: number;
  deaths_avoided_pct: number;
  economic_loss_usd: number;
  loss_avoided_usd: number;
  loss_avoided_pct: number;
}

export interface AdaptationPresets {
  baseline: AdaptationPreset;
  partial: AdaptationPreset;
  max_feasible: AdaptationPreset;
}

export interface DisplayContract {
  economic_scope_short: string;
  economic_scope_long: string;
  infra_only_proxy: boolean;
  adaptation_strategy_title: string;
  adaptation_strategy_note?: string | null;
  ceiling_remaining_risk_note: string;
  has_txx_overlap: boolean;
  ppp_price_level_ratio?: number | null;
  ppp_year?: number | null;
}

export interface CityClimateData {
  // Identity
  city_name: string;
  lat: number;
  lng: number;
  ssp: string;
  canopy_offset_pct: number;
  albedo_offset_pct: number;

  // ERA5 baseline (real historical data)
  threshold_c: number;         // ERA5 P95 — heatwave threshold
  tx5d_baseline_c: number;     // WMO Tx5d historical baseline
  txx_baseline_c?: number;     // ETCCDI TXx historical baseline
  cooling_offset_c: number;

  // Socioeconomics (GHS-UCDB R2024A + World Bank)
  gdp_usd: number;
  population: number;
  death_rate?: number | null;

  // CMIP6 projections (2030, 2050) + IPCC AR6 (2075, 2100)
  projections: Projection[];

  // Historical baseline mean
  baseline: ClimateBaseline;

  // Humidity locked to ERA5 P95 (deterministic for projections)
  era5_humidity_p95: number;

  // Elevation (metres) — display & AI analysis only
  elevation: number;

  // Köppen-Geiger climate intelligence from backend classifier
  climateIntelligence?: Record<string, unknown> | null;

  // GHS-UCDB R2024A urban profile
  urban_profile?: UrbanProfileData | null;

  // Country vault empirical provenance (ILOSTAT urban labor, IEA AC, ICP PPP)
  country_vault?: CountryVaultProvenance | null;
  ppp_price_level_ratio?: number | null;
  ppp_year?: number | null;

  // Canonical single-source-of-truth backend contract (UI + PDF + Exports)
  adaptation_presets?: AdaptationPresets | null;
  display_contract?: DisplayContract | null;

  // Data lineage and cache freshness from backend compliance metadata
  metadata?: ResponseMetadata;

  // Fetch metadata
  fetched_at: number;        // timestamp — for cache validation
  fetch_duration_ms: number;
}

export interface FetchParams {
  city_name:         string;
  lat:               number;
  lng:               number;
  ssp:               string;
  canopy_offset_pct: number;
  albedo_offset_pct: number;
  elevation?:        number;
}

