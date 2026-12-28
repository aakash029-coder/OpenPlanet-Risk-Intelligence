'use client';

import React from 'react';
import type { UrbanProfileData } from '@/types/climate';

function fmtCompactPop(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `${Math.round(n / 1e3)}k`;
  return n.toLocaleString('en-US');
}

function fmtDensity(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k / km²`;
  return `${Math.round(n).toLocaleString('en-US')} / km²`;
}

function fmtCompactUsd(usd: number | null): string {
  if (usd == null || !Number.isFinite(usd) || usd <= 0) return 'Not reported (Proxy)';
  if (usd >= 1e12) return `$${(usd / 1e12).toFixed(2)}T`;
  if (usd >= 1e9) return `$${(usd / 1e9).toFixed(2)}B`;
  if (usd >= 1e6) return `$${(usd / 1e6).toFixed(1)}M`;
  return `$${Math.round(usd).toLocaleString('en-US')}`;
}

function fmtPercentile(p: number): string {
  if (!Number.isFinite(p)) return '—';
  if (p >= 99.5) return `${Math.min(99.9, p).toFixed(1)}%`;
  return `${Math.round(p)}%`;
}

export default function CityUrbanProfile({ profile }: { profile: UrbanProfileData | null | undefined }) {
  if (!profile) return null;

  const densityBetterThan = fmtPercentile(profile.global_density_percentile);
  const builtBetterThan = fmtPercentile(profile.global_built_percentile);

  return (
    <section
      aria-label="City Urban Profile"
      className="bg-[#0D1117] border border-white/[0.08] rounded-xl p-4 sm:p-5"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pb-3 mb-3 border-b border-white/[0.08]">
        <div>
          <h3 className="text-[15px] sm:text-[16px] font-sans font-semibold text-[#F3F6FA]">
            Urban Profile · #{profile.country_pop_rank.toLocaleString('en-US')} of{' '}
            {profile.country_city_count.toLocaleString('en-US')} cities in {profile.country_name}
          </h3>
          <p className="text-[12px] font-sans text-[#9AA5B4] mt-0.5 tabular-nums">
            Global rank #{profile.global_pop_rank.toLocaleString('en-US')} of 11,117 urban centres · {profile.area_km2.toLocaleString('en-US')} km² urban footprint
          </p>
        </div>
        <span className="font-sans text-[11px] font-medium px-2.5 py-1 rounded-md border border-white/[0.08] bg-[#131922] text-[#9AA5B4] self-start sm:self-auto shrink-0">
          EC JRC GHS-UCDB R2024A · World Bank
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {/* 1. People & Density */}
        <div
          className="bg-[#131922] border border-white/[0.08] rounded-xl p-3.5 flex flex-col justify-start gap-2"
          title="Higher population density concentrates heat-exposed residents and raises nighttime indoor heat retention."
        >
          <div>
            <p className="text-[11.5px] font-sans font-medium text-[#9AA5B4]">People &amp; Density</p>
            <p className="text-[22px] sm:text-[24px] font-sans font-semibold tabular-nums text-[#F3F6FA] mt-1 leading-tight">
              {fmtCompactPop(profile.pop_2025)}
            </p>
          </div>
          <p className="text-[12px] font-sans tabular-nums text-[#CBD5E1] leading-snug">
            {fmtDensity(profile.pop_density_per_km2)} · Denser than {densityBetterThan} of global cities
          </p>
          {profile.density_anomaly_flag && (
            <p className="text-[10.5px] font-sans text-amber-300/85 leading-snug">
              Boundary/area flag: verify GHS-UCDB urban footprint before street-level density comparisons.
            </p>
          )}
        </div>

        {/* 2. Urban Heat Form */}
        <div
          className="bg-[#131922] border border-white/[0.08] rounded-xl p-3.5 flex flex-col justify-start gap-1.5"
          title="Impervious concrete and building morphology amplify daytime sensible heat and nocturnal urban heat island intensity."
        >
          <div>
            <p className="text-[11.5px] font-sans font-medium text-[#9AA5B4]">Urban Heat Form</p>
            <p className="text-[22px] sm:text-[24px] font-sans font-semibold tabular-nums text-[#E89B3C] mt-1 leading-tight">
              {profile.built_pct != null ? `${profile.built_pct.toFixed(1)}%` : '—'}{' '}
              <span className="text-[13px] font-normal text-[#9AA5B4]">
                built · {profile.building_height_avg_m != null ? `${profile.building_height_avg_m.toFixed(1)}m avg` : 'height —'}
              </span>
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <span
              className="text-[11px] font-sans font-medium px-2 py-0.5 rounded bg-[#0D1117] border border-white/[0.08] text-[#CBD5E1]"
              title="WUDAPT / GHS-UCDB R2024A modal Local Climate Zone class for the urban footprint"
            >
              {profile.lcz_label} <span className="text-[#8B95A5] font-normal">(WUDAPT modal class)</span>
            </span>
            <span className="text-[11px] font-sans font-medium px-2 py-0.5 rounded bg-[#0D1117] border border-white/[0.08] text-[#CBD5E1]">
              {profile.koppen_label}
            </span>
          </div>
          <p className="text-[11px] font-sans text-[#8B95A5]">
            More built-up than {builtBetterThan} of global cities
          </p>
          {profile.utci_hot_days_2020 != null && (
            <div className="mt-1 pt-1.5 border-t border-white/[0.06] text-[11.5px] font-sans tabular-nums">
              <p className="text-[#CBD5E1] font-medium">
                Strong Heat-Stress (UTCI &gt; 32°C): {profile.utci_hot_days_2020} days/yr
              </p>
              {profile.utci_hot_days_delta_50yr != null && (
                <p className="text-[#8B95A5] text-[11px]">
                  {profile.utci_hot_days_delta_50yr > 0
                    ? `+${profile.utci_hot_days_delta_50yr} days since 1970 (ERA5-HEAT)`
                    : profile.utci_hot_days_delta_50yr === 0
                      ? 'Stable since 1970 (ERA5-HEAT)'
                      : `${profile.utci_hot_days_delta_50yr} days since 1970 (ERA5-HEAT)`}
                </p>
              )}
            </div>
          )}
          {profile.koppen_ssp585_2070 && (
            <p className="text-[11px] font-sans text-[#9AA5B4]">
              {profile.koppen_ssp585_2070 !== profile.koppen_code
                ? `→ 2070: ${profile.koppen_ssp585_2070_label ?? profile.koppen_ssp585_2070} (${profile.koppen_ssp585_2070})`
                : 'Stable climate zone through 2070'}
            </p>
          )}
          {(profile.water_stress_status === 'unknown' || profile.water_stress_score == null) && (
            <p className="text-[10.5px] font-sans text-[#8B95A5]">
              Water stress: Unknown / No Aqueduct Coverage
            </p>
          )}
        </div>

        {/* 3. Economy & Development */}
        <div
          className="bg-[#131922] border border-white/[0.08] rounded-xl p-3.5 flex flex-col justify-start gap-2"
          title="Nominal GDP per capita and Human Development Index gauge household cooling affordability and adaptive capacity."
        >
          <div>
            <p className="text-[11.5px] font-sans font-medium text-[#9AA5B4]">Economy &amp; Development</p>
            <p className="text-[22px] sm:text-[24px] font-sans font-semibold tabular-nums text-[#F3F6FA] mt-1 leading-tight">
              {fmtCompactUsd(profile.gdp_nominal_usd)}
            </p>
          </div>
          <div className="text-[12px] font-sans tabular-nums text-[#CBD5E1] space-y-0.5 leading-snug">
            <p>
              {profile.gdp_per_capita_usd != null
                ? `$${profile.gdp_per_capita_usd.toLocaleString('en-US')}/person`
                : 'GDP/capita not reported (Proxy)'}
            </p>
            <p className="text-[#9AA5B4]">
              HDI {profile.hdi_2020 != null ? `${profile.hdi_2020.toFixed(3)} · ${profile.hdi_tier ?? ''}` : '—'}
              {profile.life_expectancy_2020 != null ? ` · ${profile.life_expectancy_2020.toFixed(1)} yrs` : ''}
            </p>
          </div>
        </div>

        {/* 4. Healthcare Capacity */}
        <div
          className="bg-[#131922] border border-white/[0.08] rounded-xl p-3.5 flex flex-col justify-start gap-2"
          title="Normalized hospital density indicates emergency triage capacity (mortality vulnerability uses national World Bank/HDI capacity to avoid OSM mapping caps)."
        >
          <div>
            <p className="text-[11.5px] font-sans font-medium text-[#9AA5B4]">Healthcare Capacity</p>
            <p className="text-[22px] sm:text-[24px] font-sans font-semibold tabular-nums text-[#4B9CD3] mt-1 leading-tight">
              {profile.hospitals_per_100k != null
                ? `${profile.hospitals_per_100k.toFixed(2)}${profile.hospitals_count === 200 ? '+' : ''} / 100k`
                : 'Not reported'}
            </p>
          </div>
          <p className="text-[12px] font-sans tabular-nums text-[#CBD5E1] leading-snug">
            {profile.hospitals_count != null
              ? profile.hospitals_count === 200
                ? '200+ mapped (OSM) · lower bound (cap)'
                : `${profile.hospitals_count.toLocaleString('en-US')} mapped (OSM)`
              : 'Hospital facility count unavailable for this urban boundary'}
          </p>
        </div>
      </div>
    </section>
  );
}
