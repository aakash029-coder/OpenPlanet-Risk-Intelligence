/**
 * lib/adaptationPhysics.ts — Climate-aware global adaptation cooling & physics-input mitigation.
 *
 * Mirrors the canonical Python backend modules:
 *   - `climate_engine/api/physics/climate_intelligence.py` (`compute_biome_cooling`, identity 1.0 multipliers)
 *   - `climate_engine/api/physics/mortality.py` (`_gasparrini_mortality`, saturated β = 0.0801)
 *   - `climate_engine/api/physics/economics.py` (`compute_hybrid_economic_breakdown`, Burke 2015 Δg + Dunne 2013/Kjellstrom 2018/Parsons 2022)
 *
 * Units: temperatures in °C, percentages in 0–100, economic losses in nominal USD/yr,
 * mortality in attributable deaths/yr. Shared by Dashboard, Deep Dive, ROI Engine, Charts,
 * and Compare so every tab outputs identical reductions.
 */

export function getAdaptationMultipliers(
  _lat: number,
  _koppen?: string,
): { canopyMultiplier: number; albedoMultiplier: number } {
  // Phase 3 Item 9: dropped unsourced latFactor * skyFactor heuristic.
  // Cooling scales directly by biome canopyMax / albedoMax ceilings.
  return { canopyMultiplier: 1.0, albedoMultiplier: 1.0 };
}

export function computeAdaptationCooling(params: {
  canopy: number;
  albedo: number;
  canopyMax?: number;
  albedoMax?: number;
  lat?: number;
  koppen?: string;
}): { canopyCool: number; albedoCool: number; totalCooling: number } {
  const {
    canopy,
    albedo,
    canopyMax = 1.2,
    albedoMax = 0.8,
    lat = 0,
    koppen,
  } = params;
  const { canopyMultiplier, albedoMultiplier } = getAdaptationMultipliers(lat, koppen);
  const canopyCool = (canopy / 100) * canopyMax * canopyMultiplier;
  const albedoCool = (albedo / 100) * albedoMax * albedoMultiplier;
  // Match Python climate_intelligence.py: round(min(3.5, canopy_delta + albedo_delta), 3)
  const totalCooling = Math.round(Math.min(3.5, canopyCool + albedoCool) * 1000) / 1000;
  return { canopyCool, albedoCool, totalCooling };
}

/** Error function approximation (Abramowitz & Stegun 7.1.26, max err < 1.5e-7). */
function erf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const ax = Math.abs(x);
  const t = 1.0 / (1.0 + 0.3275911 * ax);
  const y =
    1.0 -
    ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
      t *
      Math.exp(-ax * ax);
  return sign * y;
}

function kjellstromLossFrac(wbgt: number, mu: number, sigma: number): number {
  return 0.5 * (1.0 + erf((wbgt - mu) / (sigma * Math.SQRT2)));
}

function gasparriniAf(tempExcessC: number): number {
  const dt = Math.max(0, tempExcessC);
  // LOOCV-calibrated across 20 all-cause historical heatwaves: unsaturated ΔT (S=inf), AF_max=0.65
  const rr = Math.exp(0.0801 * dt);
  return rr > 1 ? Math.min((rr - 1) / rr, 0.65) : 0;
}

function getBiomeRegimeParams(koppen?: string): {
  acMaxShield: number;
  acMidpointGdp: number;
  udiWbtFactor: number;
  udiWbtCap: number;
} {
  const k = (koppen || '').trim().toLowerCase();
  if (k.startsWith('b')) {
    return { acMaxShield: 0.72, acMidpointGdp: 18000, udiWbtFactor: -0.015, udiWbtCap: -1.2 };
  }
  if (k.startsWith('a')) {
    return { acMaxShield: 0.58, acMidpointGdp: 22000, udiWbtFactor: 0, udiWbtCap: 0 };
  }
  if (['cfa', 'cwa', 'csa', 'cwb'].includes(k)) {
    return { acMaxShield: 0.65, acMidpointGdp: 20000, udiWbtFactor: -0.005, udiWbtCap: -0.4 };
  }
  if (['dfc', 'dfd', 'dsc', 'dsd', 'dwc', 'dwd', 'et', 'ef', 'cwc'].includes(k)) {
    return { acMaxShield: 0.30, acMidpointGdp: 40000, udiWbtFactor: 0, udiWbtCap: 0 };
  }
  return { acMaxShield: 0.45, acMidpointGdp: 35000, udiWbtFactor: 0, udiWbtCap: 0 };
}

// Burke, Hsiang & Miguel (2015, Nature 527:235–239, doi:10.1038/nature15725)
// g(T) = beta_1*T + beta_2*T^2 => T* = 13.04°C, |beta_2| = 0.000487 / °C²
const BURKE_T_OPT_C = 13.04;
const BURKE_BETA2_MAG = 0.000487;

function burkeLoss(gdpShare: number, tMean: number, baselineMeanC?: number): number {
  const projExcess = Math.max(0, tMean - BURKE_T_OPT_C);
  if (baselineMeanC != null && Number.isFinite(baselineMeanC)) {
    const baseExcess = Math.max(0, baselineMeanC - BURKE_T_OPT_C);
    const deltaG = BURKE_BETA2_MAG * Math.max(0, projExcess * projExcess - baseExcess * baseExcess);
    return gdpShare * deltaG;
  }
  return gdpShare * (BURKE_BETA2_MAG * projExcess * projExcess);
}

function computeHybridEconCore(params: {
  cityGdp: number;
  tMean: number;
  tx5d: number;
  hwDays: number;
  wbtMaxC: number;
  gdpPerCapita: number;
  koppen?: string;
  builtUpPct?: number | null;
  baselineMeanC?: number;
}): number {
  const { cityGdp, tMean, tx5d, hwDays, wbtMaxC, gdpPerCapita, koppen, builtUpPct, baselineMeanC } = params;
  const totalDays = 365;
  const hw = Math.min(365, Math.max(0, hwDays));
  const normalDays = Math.max(0, totalDays - hw);
  const gdp = Math.max(1, cityGdp);
  const gdpPc = Math.max(500, gdpPerCapita > 0 ? gdpPerCapita : 12000);

  const regime = getBiomeRegimeParams(koppen);
  const udiOffset =
    regime.udiWbtFactor < 0 && builtUpPct != null
      ? Math.max(regime.udiWbtCap, Math.max(0, builtUpPct - 20) * regime.udiWbtFactor)
      : 0;
  const sOutdoor = 0.12 + 0.43 / (1 + Math.pow(gdpPc / 12000, 1.35));
  const acShield = regime.acMaxShield / (1 + Math.pow(regime.acMidpointGdp / gdpPc, 1.8));

  const normalShare = (normalDays / totalDays) * gdp;
  const extremeShare = (hw / totalDays) * gdp;
  const baseLossRaw = burkeLoss(normalShare, tMean, baselineMeanC);

  const tw = Math.min(tx5d, wbtMaxC + udiOffset);
  const wbgt = 0.7 * tw + 0.3 * tx5d;
  const heavy = kjellstromLossFrac(wbgt, 32.47, 4.16);
  const mod = kjellstromLossFrac(wbgt, 33.49, 3.94);
  const light = kjellstromLossFrac(wbgt, 35.33, 3.94);
  const [wH, wM, wL] = gdpPc >= 20000 ? [0.08, 0.22, 0.70] : gdpPc >= 4000 ? [0.25, 0.35, 0.40] : [0.45, 0.30, 0.25];
  const blendedFrac = wH * heavy + wM * mod + wL * light;

  const burkeExtreme = burkeLoss(extremeShare, tMean, baselineMeanC);
  const extremeLossRaw = tx5d >= 26 && hw > 0 ? Math.max(burkeExtreme, extremeShare * blendedFrac) : burkeExtreme;

  const adaptThresh = Math.min(34, Math.max(26, tMean + 8));
  let infraShock = 0;
  if (hw > 0 && tx5d > adaptThresh) {
    const exceed = tx5d - adaptThresh;
    const unadapted = Math.max(0.25, 1 - 0.70 * acShield);
    infraShock = extremeShare * Math.min(0.18, 0.008 * Math.pow(exceed, 1.35)) * unadapted;
  }

  const lLabor = extremeLossRaw * sOutdoor * (1 - 0.5 * acShield);
  const lAcute = Math.max(lLabor, infraShock);
  const lMacro = baseLossRaw * (1 - 0.65 * acShield);
  let total = Math.max(lMacro, lAcute) + 0.35 * Math.min(lMacro, lAcute);

  // Applied continuously whenever hw > 0 so cooling across tx5d=26°C cannot jump upward.
  if (hw > 0) {
    const floor = gdp * 0.00015 * (hw / totalDays);
    if (floor > total) total = floor;
  }
  return Math.max(0, total);
}

/**
 * Compute biome-aware wet-bulb cooling efficiency.
 * Canopy evapotranspiration dampens wet-bulb cooling in humid Af/Am/Cfa/Cwa biomes
 * relative to dry-bulb reduction (rather than a 1:1 drop).
 */
export function computeBiomeWbtCooling(params: {
  canopyCool: number;
  albedoCool: number;
  koppen?: string;
  rhP95?: number;
  baseWbtEff?: number;
}): { wbtCooling: number; wbtEff: number } {
  const { canopyCool, albedoCool, koppen, rhP95 = 65, baseWbtEff = 0.75 } = params;
  const totalCooling = canopyCool + albedoCool;
  if (totalCooling <= 0) return { wbtCooling: 0, wbtEff: baseWbtEff };

  const k = (koppen || '').trim();
  const isHumid = k === 'Af' || k === 'Am' || k === 'Cfa' || k === 'Cwa' || (k.startsWith('A') && rhP95 >= 75);
  let dampener = 1.0;
  if ((k === 'Af' || k === 'Am') && rhP95 >= 75) dampener = 0.72;
  else if (k === 'Cfa' && rhP95 >= 70) dampener = 0.75;
  else if (isHumid) dampener = 0.85;

  const effBase = baseWbtEff * dampener;
  const canopyWbtEff = effBase * (isHumid ? 0.75 : 0.90);
  const albedoWbtEff = Math.min(1.0, effBase * 1.05);
  // Match Python climate_intelligence.py: round(..., 3)
  const wbtCooling = Math.round((canopyCool * canopyWbtEff + albedoCool * albedoWbtEff) * 1000) / 1000;
  return { wbtCooling, wbtEff: wbtCooling / totalCooling };
}

export interface PhysicsMitigationInputs {
  canopy: number;
  albedo: number;
  canopyMax?: number;
  albedoMax?: number;
  lat?: number;
  koppen?: string;
  rhP95?: number;
  baseWbtEff?: number;
  baseTxx: number;
  baseTx5d: number;
  baseTmean: number;
  baseEra5Mean?: number;
  baseP95?: number;
  baseHwDays: number;
  heatwave_days_exact?: number;
  baseWbt: number;
  baseDeaths: number;
  baseLossUsd: number;
  baseUhi?: number;
  gdpUsd?: number | null;
  population?: number | null;
  builtUpPct?: number | null;
}

export interface PhysicsMitigationResult {
  canopyCool: number;
  albedoCool: number;
  cooling: number;
  wbtCooling: number;
  wbtEff: number;
  mitTxx: number;
  mitTx5d: number;
  mitTmean: number;
  mitHwDays: number;
  mitWbt: number;
  mitUhi: number;
  mitDeaths: number;
  savedDeaths: number;
  deathRatio: number;
  mitLossUsd: number;
  savedLossUsd: number;
  econRatio: number;
}

export interface CityCapProfile {
  max_feasible_canopy_increase_pct?: number | null;
  paintable_roof_fraction_cap?: number | null;
}

/**
 * Resolve city-specific feasible slider caps so Dashboard, Deep Dive, ROI Engine,
 * and Compare clamp canopy and roof-albedo sliders identically.
 */
export function resolveCityMitigationCaps(profile?: CityCapProfile | null): {
  maxCanopyCap: number;
  maxRoofCap: number;
} {
  const maxCanopyCap =
    profile?.max_feasible_canopy_increase_pct != null
      ? Math.min(50, Math.max(0, Math.round(profile.max_feasible_canopy_increase_pct)))
      : 50;
  const maxRoofCap =
    profile?.paintable_roof_fraction_cap != null
      ? Math.min(
          100,
          Math.max(
            0,
            Math.round(
              profile.paintable_roof_fraction_cap <= 1
                ? profile.paintable_roof_fraction_cap * 100
                : profile.paintable_roof_fraction_cap,
            ),
          ),
        )
      : 100;
  return { maxCanopyCap, maxRoofCap };
}

export const PPP_MIN_CLAMP = 0.22;
export const PPP_MAX_CLAMP = 1.45;

/**
 * Clamp a World Bank ICP PPP price level ratio (US = 1.00) safely to [0.22, 1.45].
 * Falls back to 1.0 only when missing or non-finite.
 */
export function clampPppRatio(raw?: number | null): number {
  if (typeof raw !== 'number' || !Number.isFinite(raw) || raw <= 0) return 1.0;
  return Math.max(PPP_MIN_CLAMP, Math.min(PPP_MAX_CLAMP, raw));
}

/**
 * Compute PPP-adjusted 30-year illustrative urban adaptation Capex (USD).
 * Matches Python `climate_engine.services.country_vault.compute_adaptation_capex_usd` verbatim.
 */
export function computeAdaptationCapexUsd(params: {
  canopyPct: number;
  albedoPct: number;
  population: number;
  gdpUsd: number;
  pppPriceLevelRatio?: number | null;
}): {
  canopyCapexUsd: number;
  albedoCapexUsd: number;
  totalCapexUsd: number;
  pppMultiplier: number;
} {
  const pppMultiplier = clampPppRatio(params.pppPriceLevelRatio);
  const canopyCapexUsd =
    Math.max(0, params.canopyPct) * Math.max(0, params.population) * 2.5 * 0.5 * pppMultiplier;
  const albedoCapexUsd =
    (Math.max(0, params.albedoPct) / 100) * Math.max(0, params.gdpUsd) * 0.08 * 0.3 * pppMultiplier;
  return {
    canopyCapexUsd,
    albedoCapexUsd,
    totalCapexUsd: canopyCapexUsd + albedoCapexUsd,
    pppMultiplier,
  };
}

/**
 * Apply dry-bulb cooling directly to temperature inputs (TXx, Tx5d, T_mean, HW_days)
 * and biome-attenuated cooling to wet-bulb, then re-evaluate Gasparrini mortality and
 * Burke/WBGT economic loss on the cooled inputs.
 */
export function computeMitigatedImpacts(input: PhysicsMitigationInputs): PhysicsMitigationResult {
  const { canopyCool, albedoCool, totalCooling: cooling } = computeAdaptationCooling({
    canopy: input.canopy,
    albedo: input.albedo,
    canopyMax: input.canopyMax,
    albedoMax: input.albedoMax,
    lat: input.lat,
    koppen: input.koppen,
  });

  const baseHw =
    typeof input.heatwave_days_exact === 'number' && Number.isFinite(input.heatwave_days_exact)
      ? input.heatwave_days_exact
      : input.baseHwDays;

  if (cooling <= 0) {
    return {
      canopyCool: 0,
      albedoCool: 0,
      cooling: 0,
      wbtCooling: 0,
      wbtEff: input.baseWbtEff ?? 0.75,
      mitTxx: input.baseTxx,
      mitTx5d: input.baseTx5d,
      mitTmean: input.baseTmean,
      mitHwDays: baseHw,
      mitWbt: input.baseWbt,
      mitUhi: input.baseUhi ?? 0,
      mitDeaths: Math.round(input.baseDeaths),
      savedDeaths: 0,
      deathRatio: 1,
      mitLossUsd: input.baseLossUsd,
      savedLossUsd: 0,
      econRatio: 1,
    };
  }

  const { wbtCooling, wbtEff } = computeBiomeWbtCooling({
    canopyCool,
    albedoCool,
    koppen: input.koppen,
    rhP95: input.rhP95,
    baseWbtEff: input.baseWbtEff,
  });

  const mitTxx = Math.max(0, input.baseTxx - cooling);
  const mitTx5d = Math.max(0, input.baseTx5d - cooling);
  const mitTmean = input.baseTmean - cooling;
  const mitHwDays = Math.max(0, baseHw - cooling * 3.5);
  const mitWbt = Math.min(35, Math.min(mitTxx, Math.max(0, input.baseWbt - wbtCooling)));
  const mitUhi = Math.max(0, Math.min(8, (input.baseUhi ?? 2.1) - cooling));

  // Re-run Gasparrini (2017) mortality on cooled (tx5d, hwDays) inputs
  const p95 =
    typeof input.baseP95 === 'number' && Number.isFinite(input.baseP95)
      ? input.baseP95
      : input.baseTx5d - 3.5;
  const afBase = gasparriniAf(input.baseTx5d - p95);
  const afMit = gasparriniAf(mitTx5d - p95);
  const hwRatio = baseHw > 0 ? mitHwDays / baseHw : 1;
  const afRatio = afBase > 0 ? afMit / afBase : 1;
  const deathRatio = Math.max(0, Math.min(1, hwRatio * afRatio));
  const mitDeaths = Math.round(input.baseDeaths * deathRatio);
  const savedDeaths = Math.max(0, Math.round(input.baseDeaths) - mitDeaths);

  // Re-run Burke (2015) incremental Δg + Dunne (2013)/Kjellstrom (2018)/Parsons (2022) WBGT economics on cooled inputs
  const gdp = input.gdpUsd && input.gdpUsd > 0 ? input.gdpUsd : 50e9;
  const pop = input.population && input.population > 0 ? input.population : 2e6;
  const gdpPc = gdp / pop;
  const econBase = computeHybridEconCore({
    cityGdp: gdp,
    tMean: input.baseTmean,
    tx5d: input.baseTx5d,
    hwDays: baseHw,
    wbtMaxC: input.baseWbt,
    gdpPerCapita: gdpPc,
    koppen: input.koppen,
    builtUpPct: input.builtUpPct,
    baselineMeanC: input.baseEra5Mean,
  });
  const econMit = computeHybridEconCore({
    cityGdp: gdp,
    tMean: mitTmean,
    tx5d: mitTx5d,
    hwDays: mitHwDays,
    wbtMaxC: mitWbt,
    gdpPerCapita: gdpPc,
    koppen: input.koppen,
    builtUpPct: input.builtUpPct,
    baselineMeanC: input.baseEra5Mean,
  });
  const econRatio = econBase > 0 ? Math.max(0, Math.min(1, econMit / econBase)) : Math.min(1, hwRatio);
  const mitLossUsd = input.baseLossUsd * econRatio;
  const savedLossUsd = Math.max(0, input.baseLossUsd - mitLossUsd);

  return {
    canopyCool,
    albedoCool,
    cooling,
    wbtCooling,
    wbtEff,
    mitTxx,
    mitTx5d,
    mitTmean,
    mitHwDays,
    mitWbt,
    mitUhi,
    mitDeaths,
    savedDeaths,
    deathRatio,
    mitLossUsd,
    savedLossUsd,
    econRatio,
  };
}
