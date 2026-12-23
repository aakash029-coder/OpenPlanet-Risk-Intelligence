/**
 * lib/assumedBands.ts — Shared assumed screening bands & heuristic bounds.
 *
 * Parity-locked against climate_engine/science/assumed_bands.json.
 * Status: "assumed" — unchanged from Phase 1; pending Phase 3 scientific review.
 */

export const ASSUMED_BANDS = {
  status: 'assumed' as const,
  mortality_display_band_pct: 15,
  economic_display_band_pct: 8,
  heatwave_days_display_band_pct: 18,
  peak_txx_display_band_c: 0.8,
  mortality_dt_saturation_c: 6.0,
  mortality_af_cap: 0.35,
  economics_macro_acute_blend_weight: 0.35,
  hw_days_per_cooling_c: 3.5,
  wbt_danger_threshold_c: 28.0,
  wbt_critical_threshold_c: 31.0,
  wbt_survivability_cap_c: 35.0,
  lat_sky_multiplier_min: 0.55,
  lat_sky_multiplier_max: 1.5,
} as const;
