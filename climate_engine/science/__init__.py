"""Science v2 modules for climate regime stratification and vulnerability."""

from .climate_regimes import (
    CLIMATE_REGIMES,
    ClimateRegime,
    compute_ac_shield,
    compute_healthcare_vuln_mult,
    compute_outdoor_labor_share,
    compute_udi_wbt_offset,
    get_climate_regime,
)

__all__ = [
    "CLIMATE_REGIMES",
    "ClimateRegime",
    "compute_ac_shield",
    "compute_healthcare_vuln_mult",
    "compute_outdoor_labor_share",
    "compute_udi_wbt_offset",
    "get_climate_regime",
]
