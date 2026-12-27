/**
 * Dynamic CMIP6 ensemble label helpers driven by backend projection metadata
 * (`source`, `ensemble_total`, `n_models`) so UI badges accurately reflect both
 * the offline 12-model NEX-GDDP-CMIP6 v2.0 cube and the 7-model HighResMIP fallback.
 */

export interface EnsembleLike {
  source?: string | null;
  n_models?: number | null;
  ensemble_size?: number | null;
  ensemble_total?: number | null;
}

export function isCubeProjection(proj?: EnsembleLike | null): boolean {
  return typeof proj?.source === 'string' && proj.source.startsWith('openplanet_cube_');
}

export function formatEnsembleLabel(
  proj?: EnsembleLike | null,
  options?: { short?: boolean },
): string {
  const short = Boolean(options?.short);
  const total = Number(proj?.ensemble_total ?? proj?.n_models ?? proj?.ensemble_size ?? 0);
  const count = Number.isFinite(total) && total > 0 ? Math.round(total) : 0;

  if (isCubeProjection(proj)) {
    const modelStr = count > 0 ? `${count}-model` : 'multi-model';
    return short ? `${modelStr} CMIP6 v2` : `NEX-GDDP-CMIP6 v2.0 ${modelStr} ensemble`;
  }

  if (count > 0) {
    return short ? `${count}-model CMIP6` : `${count}-model CMIP6 HighResMIP ensemble`;
  }

  return short ? 'CMIP6 ensemble' : 'CMIP6 multi-model ensemble';
}
