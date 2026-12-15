/**
 * lib/adaptationPhysics.ts — Climate-aware global adaptation cooling multipliers.
 *
 * Shared by Dashboard (MapModule / MapCharts) and Compare (CompareTable) so
 * urban canopy and reflective albedo cooling scale with solar geometry (latitude)
 * and Köppen-Geiger cloud/aridity regimes rather than using flat global constants.
 */

export function getAdaptationMultipliers(
  lat: number,
  koppen?: string,
): { canopyMultiplier: number; albedoMultiplier: number } {
  const absLat = Math.abs(lat || 0);
  const latFactor = Math.min(
    1.0,
    Math.max(0.55, Math.cos((Math.max(0, absLat - 23.5) * Math.PI) / 180)),
  );
  const k = (koppen || '').trim();

  let skyFactor = 1.0;
  if (k.startsWith('BW')) skyFactor = 1.45;
  else if (k.startsWith('BS')) skyFactor = 1.30;
  else if (k === 'Csa' || k === 'Csb') skyFactor = 1.20;
  else if (k === 'Af' || k === 'Am') skyFactor = 0.85;
  else if (['Cfb', 'Cfc', 'Dfb', 'Dfc', 'ET', 'EF'].includes(k)) skyFactor = 0.75;

  const albedoMultiplier = Math.min(1.50, Math.max(0.55, latFactor * skyFactor));

  let canopyMultiplier = 1.05;
  if (k.startsWith('BW')) canopyMultiplier = 0.80;
  else if (k === 'Af' || k === 'Am') canopyMultiplier = 0.85;
  else if (['Cfc', 'Dfc', 'Dwc', 'ET', 'EF'].includes(k)) canopyMultiplier = 0.70;
  else if (k.startsWith('BS') || k === 'Aw' || k === 'As') canopyMultiplier = 0.95;

  return { canopyMultiplier, albedoMultiplier };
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
  const totalCooling = Math.min(3.5, canopyCool + albedoCool);
  return { canopyCool, albedoCool, totalCooling };
}
