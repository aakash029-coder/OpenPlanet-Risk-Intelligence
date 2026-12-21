"""Deterministic regional climate-phenomena labels for Analyst Summary prose."""

from __future__ import annotations

import math
from typing import TypedDict


class ClimatePhenomenon(TypedDict):
    name: str
    mechanism: str


def _phenomena(*items: tuple[str, str]) -> list[ClimatePhenomenon]:
    return [{"name": name, "mechanism": mechanism} for name, mechanism in items]


def get_local_climate_phenomena(
    lat: float | None,
    lon: float | None,
    country_code: str | None,
    koppen_code: str | None,
) -> list[ClimatePhenomenon]:
    """Resolve one or two regional synoptic drivers without network lookups."""
    country = (country_code or "").strip().upper()
    koppen = (koppen_code or "").strip().upper()
    try:
        latitude = float(lat) if lat is not None else math.nan
        longitude = float(lon) if lon is not None else math.nan
    except (TypeError, ValueError):
        latitude = longitude = math.nan

    coordinates_valid = (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )

    if coordinates_valid and country == "IN":
        if (
            21 <= latitude <= 32
            and 68 <= longitude <= 84
            and koppen in {"BSH", "BWH", "CWA"}
        ):
            return _phenomena(
                (
                    "Loo",
                    "Hot, dry westerly advection raises afternoon heat before monsoon onset.",
                ),
                (
                    "Pre-monsoon anticyclonic subsidence",
                    "Sinking air suppresses cloud formation and prolongs clear-sky surface heating.",
                ),
            )
        if (
            8 <= latitude <= 21
            and 72 <= longitude <= 77
            and koppen in {"AM", "AW"}
        ):
            return _phenomena(
                (
                    "Southwest Monsoon orographic rainfall",
                    "Moist Arabian Sea flow rises over the Western Ghats and concentrates rainfall along the coast.",
                ),
                (
                    "Arabian Sea coastal humidity trapping",
                    "Persistent marine moisture limits evaporative cooling and slows nighttime heat release.",
                ),
            )
        if 8 <= latitude <= 20 and 77 <= longitude <= 85:
            return _phenomena(
                (
                    "Northeast/Southwest monsoon variability",
                    "Seasonal wind reversals shift rainfall timing and the duration of humid heat.",
                ),
                (
                    "Deccan/coastal heat-island persistence",
                    "Stored heat in built surfaces sustains warm nights between monsoon rain events.",
                ),
            )

    if (
        coordinates_valid
        and country in {"IN", "BD"}
        and 20 <= latitude <= 27
        and 84 <= longitude <= 93
    ):
        return _phenomena(
            (
                "Kalbaisakhi (Nor'westers)",
                "Pre-monsoon instability triggers intense convective squalls and thunderstorms.",
            ),
            (
                "Bay of Bengal pre-monsoon surge",
                "Moist onshore flow raises humidity and can strengthen coastal cyclone impacts.",
            ),
        )

    if (
        coordinates_valid
        and 32 <= latitude <= 40
        and -124 <= longitude <= -114
        and country in {"", "US", "USA"}
    ):
        return _phenomena(
            (
                "Santa Ana / Diablo offshore Foehn winds",
                "Dry downslope flow warms rapidly and can intensify heat and fire weather.",
            ),
            (
                "Wildfire-smoke co-exposure",
                "Smoke particles can compound heat-related respiratory and cardiovascular stress.",
            ),
        )

    if coordinates_valid and 5 <= latitude <= 20 and -18 <= longitude <= 15:
        return _phenomena(
            (
                "Harmattan dry trade winds",
                "Dry, dusty northeasterly flow increases desiccation and daytime heat exposure.",
            ),
            (
                "Monsoon-onset wet-bulb spikes",
                "The arrival of humid southwesterly flow raises heat stress before seasonal conditions stabilize.",
            ),
        )

    if coordinates_valid and 20 <= latitude <= 40 and 105 <= longitude <= 145:
        return _phenomena(
            (
                "Western Pacific Subtropical High (WPSH) stagnation",
                "Persistent high pressure suppresses ventilation and sustains hot conditions.",
            ),
            (
                "Mei-yu / Baiu humid heatwaves",
                "A moisture-rich frontal belt combines high humidity with prolonged heat exposure.",
            ),
        )

    if coordinates_valid and 28 <= latitude <= 42 and -10 <= longitude <= 35:
        return _phenomena(
            (
                "Sirocco / Khamsin Saharan dust-heat advection",
                "Hot, dry southerly flow transports Saharan heat and dust into Mediterranean cities.",
            ),
        )

    if coordinates_valid and 36 <= latitude <= 60 and -10 <= longitude <= 30:
        return _phenomena(
            (
                "Omega-block atmospheric heat domes",
                "A quasi-stationary ridge traps clear, hot air and slows synoptic cooling.",
            ),
            (
                "Urban nocturnal heat retention",
                "Low-AC building stock and stored urban heat limit overnight physiological recovery.",
            ),
        )

    if koppen.startswith("A"):
        return _phenomena(
            (
                f"Tropical convection ({koppen_code})",
                "High moisture and convective cloud systems maintain warm nights and humid heat stress.",
            ),
        )
    if koppen.startswith("B"):
        return _phenomena(
            (
                f"Arid subsidence ({koppen_code})",
                "Dry descending air and limited soil moisture amplify daytime heating and suppress evaporative relief.",
            ),
        )
    if koppen.startswith("C"):
        if koppen.startswith(("CSA", "CSB")):
            return _phenomena(
                (
                    f"Dry-summer subtropical ridging ({koppen_code})",
                    "Seasonal subsidence suppresses rainfall and allows persistent clear-sky heat to build.",
                ),
            )
        return _phenomena(
            (
                f"Temperate westerly-flow variability ({koppen_code})",
                "Passing fronts alternate with warm ridges, while built surfaces can prolong heat into the night.",
            ),
        )
    if koppen.startswith("D"):
        return _phenomena(
            (
                f"Continental blocking ({koppen_code})",
                "Persistent summer ridges reduce ventilation and allow heat to accumulate across urban areas.",
            ),
        )
    if koppen.startswith("E"):
        return _phenomena(
            (
                f"High-latitude seasonal amplification ({koppen_code})",
                "Long summer daylight and amplified regional warming can produce abrupt heat exposure.",
            ),
        )

    if coordinates_valid and abs(latitude) < 23.5:
        return _phenomena(
            (
                "Tropical seasonal convection",
                "Moisture-driven cloud and rainfall cycles govern daytime heat and nighttime humidity.",
            ),
        )
    if coordinates_valid and abs(latitude) >= 60:
        return _phenomena(
            (
                "High-latitude blocking variability",
                "Persistent summer circulation and long daylight can extend regional heat episodes.",
            ),
        )
    return _phenomena(
        (
            "Midlatitude ridge and frontal variability",
            "Alternating high-pressure ridges and passing fronts regulate heat build-up and overnight relief.",
        ),
    )
