"""
climate_engine/api/physics — Physics engine package.

Re-exports every public symbol so that existing importers using
    from climate_engine.api.physics import X
continue to work unchanged after the module was split.
"""

# ISO3 map (kept from original physics.py — used in main.py)
ISO3_MAP = {
    "IN": "IND", "CN": "CHN", "US": "USA", "GB": "GBR", "JP": "JPN",
    "DE": "DEU", "FR": "FRA", "AU": "AUS", "BR": "BRA", "MX": "MEX",
    "SG": "SGP", "ID": "IDN", "TH": "THA", "PK": "PAK", "BD": "BGD",
    "UN": "WLD", "ZA": "ZAF", "NG": "NGA", "KE": "KEN", "EG": "EGY",
    "TR": "TUR", "SA": "SAU", "AE": "ARE", "PH": "PHL", "VN": "VNM",
    "MY": "MYS", "RU": "RUS", "CA": "CAN", "KR": "KOR", "AR": "ARG",
    "CL": "CHL", "CO": "COL", "IT": "ITA", "ES": "ESP", "NL": "NLD",
    "SE": "SWE", "NO": "NOR", "FI": "FIN", "DK": "DNK", "PL": "POL",
}

from .audit import _build_audit_trail
from .climate_intelligence import (
    ClimateIntelligence,
    KoppenMacro,
    classify_climate_intelligence,
    climate_intelligence_to_dict,
    compute_biome_cooling,
    resolve_peak_heat_season,
)
from .climate_zone import ClimateZone, ZoneClassification, detect_climate_archetype
from .economics import (
    BURKE_BETA2_MAG,
    BURKE_T_OPT_C,
    apply_burke_formula,
    compute_hybrid_economic_loss,
    describe_economic_scope,
)
from .hex_grid import (
    _H3_CELL_AREA_KM2,
    H3CoverageResult,
    _cap_hexagons,
    _estimate_polygon_area_km2,
    get_city_hexagons,
)
from .mortality import (
    _AF_MAX,
    _DT_SATURATION_C,
    _HEAT_BETA,
    _fetch_worldbank_death_rate,
    _gasparrini_mortality,
    _saturating_temp_excess,
    mortality_confidence_level,
)
from .wetbulb import (
    WetBulbResult,
    _fetch_era5_humidity_p95,
    _fetch_relative_humidity_live,
    _stull_wetbulb,
    estimate_afternoon_rh,
    stull_wetbulb_exact,
    stull_wetbulb_simple,
)

__all__ = [
    "ISO3_MAP",
    "ClimateZone",
    "ZoneClassification",
    "detect_climate_archetype",
    "KoppenMacro",
    "ClimateIntelligence",
    "classify_climate_intelligence",
    "climate_intelligence_to_dict",
    "compute_biome_cooling",
    "resolve_peak_heat_season",
    "WetBulbResult",
    "_stull_wetbulb",
    "estimate_afternoon_rh",
    "stull_wetbulb_exact",
    "stull_wetbulb_simple",
    "_fetch_era5_humidity_p95",
    "_fetch_relative_humidity_live",
    "_fetch_worldbank_death_rate",
    "_gasparrini_mortality",
    "mortality_confidence_level",
    "_HEAT_BETA",
    "_AF_MAX",
    "_DT_SATURATION_C",
    "_saturating_temp_excess",
    "BURKE_BETA2_MAG",
    "BURKE_T_OPT_C",
    "apply_burke_formula",
    "compute_hybrid_economic_loss",
    "describe_economic_scope",
    "H3CoverageResult",
    "get_city_hexagons",
    "_H3_CELL_AREA_KM2",
    "_cap_hexagons",
    "_estimate_polygon_area_km2",
    "_build_audit_trail",
]
