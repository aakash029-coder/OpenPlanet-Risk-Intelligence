/**
 * lib/statusThresholds.ts — Single shared threshold helper for Wet-Bulb,
 * Physiological Limit Monitor, and Infrastructure Fragility badges.
 *
 * Documented thresholds:
 *   - >= 31°C: Critical / empirical uncompensable limit (Vecellio et al. 2022, J. Appl. Physiol., PSU HEAT)
 *   - 35°C:    Theoretical survivability cap (Sherwood & Huber 2010, PNAS; Raymond et al. 2020, Sci. Adv.)
 *
 * Assumed thresholds:
 *   - 28°C WBT "Danger" buffer (assumed operational warning threshold below 31°C).
 *   - 200 / 500 °C·days ΔCDD cutoffs (assumed grid-stress thresholds).
 */

import { ASSUMED_BANDS } from './assumedBands';

export const WBT_THRESHOLDS = {
  dangerC: ASSUMED_BANDS.wbt_danger_threshold_c,         // 28.0°C (assumed buffer)
  criticalC: ASSUMED_BANDS.wbt_critical_threshold_c,     // 31.0°C (Vecellio et al. 2022)
  survivabilityCapC: ASSUMED_BANDS.wbt_survivability_cap_c, // 35.0°C (Sherwood & Huber 2010; Raymond et al. 2020)
} as const;

export const CDD_THRESHOLDS = {
  elevated: 200, // assumed ΔCDD threshold (base 18°C)
  exceeded: 500, // assumed ΔCDD threshold (base 18°C)
} as const;

export interface StatusDescriptor {
  level: 'stable' | 'danger' | 'critical';
  label: string;
  color: string;
  bg: string;
  border: string;
  dotColor: string;
  isAssumedCutoff: boolean;
}

export function getWetBulbStatus(wbt: number): StatusDescriptor {
  if (wbt >= WBT_THRESHOLDS.survivabilityCapC) {
    return {
      level: 'critical',
      label: '> 35°C · Critical Physiological Limit',
      color: 'text-[#E05252]',
      bg: 'bg-[#E05252]/10',
      border: 'border-[#E05252]/30',
      dotColor: 'bg-[#E05252]',
      isAssumedCutoff: false,
    };
  }
  if (wbt >= WBT_THRESHOLDS.criticalC) {
    return {
      level: 'critical',
      label: 'Critical',
      color: 'text-[#E05252]',
      bg: 'bg-[#E05252]/10',
      border: 'border-[#E05252]/30',
      dotColor: 'bg-[#E05252]',
      isAssumedCutoff: false,
    };
  }
  if (wbt >= WBT_THRESHOLDS.dangerC) {
    return {
      level: 'danger',
      label: 'Danger (assumed ≥28°C)',
      color: 'text-[#E89B3C]',
      bg: 'bg-[#E89B3C]/10',
      border: 'border-[#E89B3C]/30',
      dotColor: 'bg-[#E89B3C]',
      isAssumedCutoff: true,
    };
  }
  return {
    level: 'stable',
    label: 'Stable',
    color: 'text-[#34B37E]',
    bg: 'bg-[#34B37E]/10',
    border: 'border-[#34B37E]/30',
    dotColor: 'bg-[#34B37E]',
    isAssumedCutoff: false,
  };
}

export function getGridStressStatus(cdd: number): {
  level: 'stable' | 'elevated' | 'exceeded';
  label: string;
  dotColor: string;
} {
  if (cdd > CDD_THRESHOLDS.exceeded) {
    return { level: 'exceeded', label: 'Exceeded (assumed)', dotColor: 'bg-[#E05252]' };
  }
  if (cdd > CDD_THRESHOLDS.elevated) {
    return { level: 'elevated', label: 'Elevated (assumed)', dotColor: 'bg-[#E89B3C]' };
  }
  return { level: 'stable', label: 'Within Bounds', dotColor: 'bg-[#34B37E]' };
}

/**
 * Combined infrastructure thermal-overload badge ensuring we never show green
 * "Within Bounds / Stable" whenever wet-bulb has entered Danger or Critical.
 */
export function getInfrastructureStatus(
  wbt: number,
  cdd: number,
): {
  thermalOverloadLabel: string;
  thermalOverloadDot: string;
  survivabilityMarginLabel: string;
  survivabilityMarginDot: string;
} {
  const wb = getWetBulbStatus(wbt);
  const grid = getGridStressStatus(cdd);
  const overloadEscalated = wb.level !== 'stable' && grid.level === 'stable';

  return {
    thermalOverloadLabel: overloadEscalated
      ? wb.level === 'critical'
        ? 'Critical (wet-bulb override)'
        : 'Elevated (wet-bulb override)'
      : grid.label,
    thermalOverloadDot: overloadEscalated ? wb.dotColor : grid.dotColor,
    survivabilityMarginLabel:
      wb.level === 'critical'
        ? 'Critical'
        : wb.level === 'danger'
        ? 'Danger (assumed ≥28°C)'
        : 'Stable',
    survivabilityMarginDot: wb.dotColor,
  };
}
