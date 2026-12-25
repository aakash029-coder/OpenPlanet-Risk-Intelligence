"""Unit tests for morphological + topographic DEM H3 UHI thermal field."""
from __future__ import annotations

import math

import h3

from climate_engine.api.physics.uhi_field import (
    compute_core_color_domain,
    compute_morphological_uhi_temps,
)


def _elongated_corridor_cells(center_lat: float = 55.75, center_lng: float = 37.62) -> list[tuple[str, float, float]]:
    """Build an irregular east-west elongated polygon of H3 res-8 cells with a southern lobe."""
    c = h3.latlng_to_cell(center_lat, center_lng, 8)
    cells = set(h3.grid_disk(c, 5))
    # Remove north-south corners to elongate east-west and attach a thin southern rural lobe
    filtered: list[tuple[str, float, float]] = []
    for hx in sorted(cells):
        la, lo = h3.cell_to_latlng(hx)
        dy_km = (la - center_lat) * 111.0
        dx_km = (lo - center_lng) * math.cos(math.radians(center_lat)) * 111.0
        if (abs(dy_km) <= 2.4 and abs(dx_km) <= 7.0) or (dy_km < -2.4 and dy_km >= -6.0 and abs(dx_km) <= 1.6):
            filtered.append((hx, la, lo))
    return filtered


def test_morphological_uhi_peak_anchor_and_determinism() -> None:
    cells = _elongated_corridor_cells()
    assert len(cells) >= 30

    r1 = compute_morphological_uhi_temps(
        cells, center_lat=55.75, center_lng=37.62, peak_temp_c=31.4, uhi_drop_max_c=3.2
    )
    r2 = compute_morphological_uhi_temps(
        cells, center_lat=55.75, center_lng=37.62, peak_temp_c=31.4, uhi_drop_max_c=3.2
    )
    assert [x["temp_c"] for x in r1] == [x["temp_c"] for x in r2]
    assert max(float(x["temp_c"]) for x in r1) == 31.4
    assert min(float(x["temp_c"]) for x in r1) <= 31.4 - 2.5


def test_interior_warmer_than_boundary_and_rural_lobe() -> None:
    cells = _elongated_corridor_cells()
    res = compute_morphological_uhi_temps(
        cells, center_lat=55.75, center_lng=37.62, peak_temp_c=32.0, uhi_drop_max_c=3.0
    )
    interior = [float(x["temp_c"]) for x in res if float(x["interiority"]) >= 0.7]
    edges = [float(x["temp_c"]) for x in res if float(x["interiority"]) == 0.0]
    assert interior and edges
    assert (sum(interior) / len(interior)) > (sum(edges) / len(edges)) + 0.8


def test_dem_elevation_cools_high_ground_vs_valley() -> None:
    cells = _elongated_corridor_cells()
    # Make eastern side +300m higher than western valley floor
    dem_pts = [
        (55.70, 37.50, 120.0),
        (55.80, 37.50, 120.0),
        (55.70, 37.75, 420.0),
        (55.80, 37.75, 420.0),
    ]
    res = compute_morphological_uhi_temps(
        cells, center_lat=55.75, center_lng=37.62, peak_temp_c=30.0, uhi_drop_max_c=3.0, dem_points=dem_pts
    )
    west = [float(x["temp_c"]) for x in res if float(x["lng"]) < 37.59]
    east = [float(x["temp_c"]) for x in res if float(x["lng"]) > 37.65]
    assert west and east
    assert (sum(west) / len(west)) > (sum(east) / len(east)) + 0.6


def test_core_color_domain_clips_rural_outliers() -> None:
    temps = [20.0, 20.2, 20.4] + [26.0 + 0.08 * i for i in range(60)]
    dom = compute_core_color_domain(temps, min_span_c=1.5, clip_low_pct=0.05)
    assert dom is not None
    assert dom[0] >= 25.5
    assert dom[1] == round(max(temps), 2)


def test_pdf_adaptation_parity_honors_ci_params_and_half_up_rounding() -> None:
    """Moscow regression: PDF must honor compute.py adaptation_params and JS half-up Partial rounding."""
    import math

    from climate_engine.reporting.pdf_service import _compute_scenario

    # JS Math.round(9 * 0.5) === 5 (NOT Python banker's rounding round(4.5) === 4)
    assert max(1, int(math.floor(9 * 0.5 + 0.5))) == 5
    assert max(1, int(math.floor(10 * 0.5 + 0.5))) == 5

    base_proj = {
        "year": 2050,
        "peak_txx_c": 32.8,
        "peak_tx5d_c": 30.1,
        "mean_temp_c": 7.0,  # < 8.0°C at lat 55.75 triggers Boreal Dfc if baseline isn't honored!
        "heatwave_days": 24,
        "heatwave_days_exact": 24.0,
        "wbt_max_c": 22.1,
        "attributable_deaths": 1995,
        "economic_decay_usd": 1.18e9,
    }
    up = {
        "max_feasible_canopy_increase_pct": 10.0,
        "paintable_roof_fraction_cap": 0.09,
        "water_stress_score": 4.56,
        "built_pct": None,
    }
    # Passing Dashboard's Temperate/Continental adaptation_params (1.2 / 0.8) must produce 0.192°C, NOT 0.131°C
    sc_with_params = _compute_scenario(
        label="Active",
        short_label="Active",
        canopy_pct=10,
        albedo_pct=9,
        base_proj=base_proj,
        p95=26.5,
        pop=14_384_082,
        death_rate=12.0,
        vuln=1.0,
        gdp=300e9,
        koppen="Dfb",
        rh_p95=65.0,
        built_pct=None,
        lat=55.7558,
        up=up,
        ci_params={"canopy_max_c": 1.2, "albedo_max_c": 0.8, "wbt_efficiency": 0.75},
        baseline_mean_c=5.8,
    )
    assert abs(float(sc_with_params["cooling_c"]) - 0.192) < 1e-4
    assert sc_with_params["peak_txx"] == "32.6 °C"
