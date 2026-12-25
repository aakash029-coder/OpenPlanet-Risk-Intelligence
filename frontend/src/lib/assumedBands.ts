/**
 * lib/assumedBands.ts — Shared assumed screening bands & heuristic bounds.
 *
 * Parity-locked against `climate_engine/science/assumed_bands.json` and
 * `climate_engine/science/assumed_bands.py` (enforced by `tests/ts_python_parity.test.mjs`).
 *
 * Units: `*_pct` in 0–100%, `*_c` in °C, `hw_days_per_cooling_c` in days/°C,
 * `*_weight` / `*_cap` dimensionless fractions.
 */

export const ASSUMED_BANDS = {
  status: 'loocv_calibrated_mortality' as const,
  mortality_display_band_pct: 15,
  economic_display_band_pct: 8,
  heatwave_days_display_band_pct: 18,
  peak_txx_display_band_c: 0.8,
  mortality_dt_saturation_c: null,
  mortality_af_cap: 0.65,
  economics_macro_acute_blend_weight: 0.35,
  hw_days_per_cooling_c: 3.5,
  wbt_danger_threshold_c: 28.0,
  wbt_critical_threshold_c: 31.0,
  wbt_survivability_cap_c: 35.0,
} as const;
