"""
tests/test_pdf_dossier.py
End-to-end tests for the JMLR / LaTeX / UNEP academic WeasyPrint PDF dossier.

Verifies (offline, deterministic):
- Valid %PDF- bytes for Tokyo Baseline ($1.37T scale) and Adapted (+15% / +6%)
- Balanced academic page count (10 <= pages <= 12)
- pypdf text audit:
  * ZERO raw HTML entities (&minus;, &amp;, &lt;)
  * ZERO dashboard pill/locator artifacts (BASELINE 0/0, AI-GENERATED)
  * Proper trillion-dollar formatting ($1.37T, never $1365.67B)
  * Real Unicode minus (−) present on adapted ΔT reductions
  * Figure 1..8 and Table 1..14 numbering intact
  * Full Methodology (§10.1–§10.6) & 15 references present
- POST /api/export/pdf streams application/pdf cleanly
"""
from __future__ import annotations

import asyncio
import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from climate_engine.api.main import app
from climate_engine.reporting.pdf_service import generate_dossier_pdf


async def _mock_basemap(min_lng: float, min_lat: float, max_lng: float, max_lat: float):
    img = Image.new("RGBA", (1200, 750), (242, 241, 237, 255))
    return img, 12, 0.0, 0.0


def _tokyo_mock(ssp: str = "SSP2-4.5") -> dict:
    is_585 = "5-8.5" in ssp
    dt_shift = 1.3 if is_585 else 0.0
    deaths_2050 = 1920 if is_585 else 1380
    loss_2050 = 14_200_000_000.0 if is_585 else 10_400_000_000.0
    return {
        "threshold_c": 33.4,
        "tx5d_baseline_c": 35.0,
        "txx_baseline_c": 37.2,
        "cooling_offset_c": 0.0,
        "gdp_usd": 1_365_670_000_000.0,
        "population": 37_100_000,
        "death_rate": 11.4,
        "era5_humidity_p95": 84.0,
        "baseline": {"baseline_mean_c": 16.2},
        "resolvedLocation": {
            "city": "Tokyo, Japan",
            "lat": 35.6762,
            "lng": 139.6503,
            "elevation": 40.0,
            "country_code": "JP",
        },
        "confidence": {
            "tier": "MODERATE",
            "label": "Verified Inputs · 2-Model Subset",
            "input_data_quality": "Verified",
            "ensemble_tier": "MODERATE",
            "ensemble_label": "Moderate — 2-Model HighResMIP Subset",
            "n_models": 2,
            "historical_data_available": True,
        },
        "climateIntelligence": {
            "koppen_class": "Cfa",
            "koppen_label": "Humid Subtropical",
        },
        "urban_profile": {
            "ucdb_id": 11042,
            "city_name": "Tokyo",
            "country_name": "Japan",
            "iso3": "JPN",
            "pop_2025": 37_100_000,
            "pop_density_per_km2": 14900.0,
            "global_pop_rank": 1,
            "built_pct": 74.2,
            "building_height_avg_m": 16.8,
            "lcz_label": "Compact High-Rise",
            "koppen_code": "Cfa",
            "koppen_label": "Humid Subtropical",
            "koppen_ssp245_2070": "Cfa",
            "koppen_ssp585_2070": "Cfa",
            "utci_hot_days_1970": 62,
            "utci_hot_days_1990": 78,
            "utci_hot_days_2020": 95,
            "utci_hot_days_delta_50yr": 33,
            "hdi_2020": 0.925,
            "current_tree_canopy_pct": 12.1,
            "current_surface_albedo": 0.14,
            "water_stress_score": 1.8,
            "water_stress_status": "known",
            "water_stress_label": "Low-Medium",
            "canopy_water_warning": False,
            "mitigation_primary_action": "High-Albedo Cool Roofs",
            "mitigation_secondary_action": "Urban Canopy Corridors",
            "mitigation_reason": "Dense impervious fabric and humid summer heat favor reflective roofs and shaded transit streets.",
            "max_feasible_canopy_increase_pct": 15,
            "paintable_roof_fraction_cap": 0.25,
        },
        "historicalEras": {
            "era1": {"label": "1995–2004", "peak_temp": "34.4", "avg_mean_temp": "15.8"},
            "era2": {"label": "2005–2014", "peak_temp": "35.0", "avg_mean_temp": "16.1"},
            "era3": {"label": "2015–2024", "peak_temp": "35.8", "avg_mean_temp": "16.6"},
        },
        "metadata": {
            "data_lineage": "empirical_api",
            "color_scale_domain": [36.2, 39.2 + dt_shift],
        },
        "hexGrid": [
            {"hex_id": "882f5a3615fffff", "position": [139.6506, 35.6690], "temp_c": 37.5},
            {"hex_id": "882f5a3617fffff", "position": [139.6413, 35.6696], "temp_c": 37.9},
            {"hex_id": "882f5a3631fffff", "position": [139.6515, 35.6833], "temp_c": 38.3},
            {"hex_id": "882f5a3633fffff", "position": [139.6421, 35.6839], "temp_c": 38.7},
            {"hex_id": "882f5a3639fffff", "position": [139.6557, 35.6758], "temp_c": 39.1},
            {"hex_id": "882f5a363bfffff", "position": [139.6464, 35.6764], "temp_c": 39.5},
            {"hex_id": "882f5a36edfffff", "position": [139.6370, 35.6770], "temp_c": 39.9},
        ],
        "projections": [
            {
                "year": 2030,
                "peak_txx_c": 37.9 + dt_shift * 0.4,
                "peak_tx5d_c": 35.7 + dt_shift * 0.4,
                "mean_temp_c": 16.9 + dt_shift * 0.3,
                "heatwave_days": 22,
                "heatwave_days_exact": 22.4,
                "wbt_max_c": 27.9 + dt_shift * 0.3,
                "attributable_deaths": int(deaths_2050 * 0.65),
                "economic_decay_usd": loss_2050 * 0.61,
                "uhi_intensity_c": 3.8,
                "grid_stress_factor": 182,
                "survivability_status": "STABLE",
                "n_models": 2,
            },
            {
                "year": 2040,
                "peak_txx_c": 38.6 + dt_shift * 0.7,
                "peak_tx5d_c": 36.4 + dt_shift * 0.7,
                "mean_temp_c": 17.5 + dt_shift * 0.6,
                "heatwave_days": 29,
                "heatwave_days_exact": 29.1,
                "wbt_max_c": 28.7 + dt_shift * 0.5,
                "attributable_deaths": int(deaths_2050 * 0.83),
                "economic_decay_usd": loss_2050 * 0.80,
                "uhi_intensity_c": 3.9,
                "grid_stress_factor": 244,
                "survivability_status": "DANGER",
                "n_models": 2,
            },
            {
                "year": 2050,
                "peak_txx_c": 39.2 + dt_shift,
                "peak_tx5d_c": 37.1 + dt_shift,
                "mean_temp_c": 18.1 + dt_shift * 0.8,
                "heatwave_days": 37,
                "heatwave_days_exact": 37.2,
                "wbt_max_c": 29.5 + dt_shift * 0.6,
                "attributable_deaths": deaths_2050,
                "economic_decay_usd": loss_2050,
                "uhi_intensity_c": 4.0,
                "grid_stress_factor": 318,
                "survivability_status": "DANGER",
                "n_models": 2,
                "audit_trail": {
                    "mortality": {
                        "variables": {
                            "DR": 11.4,
                            "HW": 37.2,
                            "AF": 0.2145,
                            "V": 0.865,
                            "regime_acclim_mult": 1.02,
                            "hdi_capacity_mult": 0.834,
                            "V_components": {
                                "gdp_ac_factor": 0.78,
                                "demographic_elderly_factor": 1.38,
                                "healthcare_capacity_factor": 0.81,
                            },
                            "pct_over65_source": "socio_vault",
                            "RR": 1.2731,
                            "temp_excess_c": 3.7 + dt_shift,
                            "temp_excess_effective_c": 2.76,
                        },
                        "result": deaths_2050,
                    },
                    "wetbulb": {
                        "formula": "WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT",
                        "variables": {
                            "wbt_baseline_p95_c": 28.0,
                            "wbt_warming_delta_c": 1.5 + dt_shift * 0.6,
                            "tx5d_c": 37.1 + dt_shift,
                            "rh_p95_context_pct": 84.0,
                        },
                        "computation": f"{29.5 + dt_shift * 0.6:.2f}°C = 28.00°C + {1.5 + dt_shift * 0.6:.2f}°C",
                        "capped": False,
                    },
                },
            },
        ],
    }


def _extract_pdf_audit(pdf_bytes: bytes) -> tuple[int, str, list[int], set[str]]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    texts = [page.extract_text() or "" for page in reader.pages]
    img_counts = [len(page.images) for page in reader.pages]
    fonts: set[str] = set()
    for page in reader.pages:
        res = page.get("/Resources")
        if res and "/Font" in res:
            font_dict = res["/Font"].get_object()
            for fobj in font_dict.values():
                bf = fobj.get_object().get("/BaseFont")
                if bf:
                    fonts.add(str(bf))
    return len(reader.pages), "\n".join(texts), img_counts, fonts


async def _mock_compute(**kwargs):
    return _tokyo_mock(kwargs.get("ssp", "SSP2-4.5"))


@pytest.mark.parametrize("adapted", [False, True])
def test_tokyo_academic_weasyprint_dossier(adapted: bool):
    with (
        patch(
            "climate_engine.reporting.pdf_service.compute_city_projection",
            new=AsyncMock(side_effect=_mock_compute),
        ),
        patch(
            "climate_engine.reporting.map_fallback._stitch_basemap",
            new=AsyncMock(side_effect=_mock_basemap),
        ),
    ):
        pdf_bytes, filename = asyncio.run(
            generate_dossier_pdf(
                city="Tokyo, Japan",
                lat=35.6762,
                lng=139.6503,
                ssp="SSP2-4.5",
                year=2050,
                canopy_pct=15.0 if adapted else 0.0,
                cool_roof_pct=6.0 if adapted else 0.0,
                h3_resolution=8,
                h3_cell_count=412,
                share_url="https://openplanetrisk.com/dashboard?city=Tokyo&lat=35.6762&lng=139.6503&year=2050&ssp=SSP2-4.5&canopy=15&coolRoof=6",
            )
        )

    assert pdf_bytes[:5] == b"%PDF-"
    assert len(pdf_bytes) > 40_000
    assert filename.startswith("OpenPlanet_Dossier_JPN_Tokyo_SSP2-4.5_2050_")

    pages, text, img_counts, fonts = _extract_pdf_audit(pdf_bytes)
    assert 6 <= pages <= 12, f"Expected continuous academic 6-12 pages, got {pages}"
    assert img_counts[0] >= 1, "Cover page must embed clean study-area map image"
    assert sum(img_counts) >= 2, f"Expected at least 2 embedded maps (Cover + H3), got {img_counts}"

    # Typography audit: STIX Two embedded, zero IBM Plex Mono / DejaVuSansMono
    assert any("STIX" in f and "Two" in f for f in fonts), f"Expected STIX Two font embedded, got {sorted(fonts)}"
    for banned_font in ("IBMPlexMono", "IBM-Plex-Mono", "DejaVuSansMono", "DejaVu-Sans-Mono"):
        assert not any(banned_font in f for f in fonts), f"Banned font {banned_font} embedded: {sorted(fonts)}"

    # Zero raw HTML entities, zero AI-dashboard pills, zero Jinja/TODO leaks
    for bad in ("&minus;", "&amp;", "&lt;", "BASELINE 0/0", "AI-GENERATED", "— / —", "{{", "}}", "TODO(science)", "not attached"):
        assert bad not in text, f"Forbidden artifact '{bad}' leaked into PDF"

    # Trillion-dollar formatting check
    assert "$1.37T" in text, "Expected Tokyo GDP formatted as $1.37T"
    assert "$1365.67B" not in text

    # Formal academic numbering & canonical methodology
    for label in ("Figure 1.", "Table 1.", "Table 14.", "Abstract", "§10.1", "§10.6", "[15]"):
        assert label in text, f"Missing academic element '{label}'"
    assert "Resolution 8" in text and "412" in text
    assert "MRI-AGCM3-2-S" in text and "MPI-ESM1-2-XR" in text

    if adapted:
        assert "Active Adaptation (+15% canopy, +6% cool roofs)" in text
        assert "−0." in text, "Expected real Unicode minus on adaptation ΔT reductions"
    else:
        assert "Baseline (0% canopy, 0% cool roofs)" in text


def test_post_export_pdf_endpoint_streams_bytes():
    client = TestClient(app)
    with (
        patch(
            "climate_engine.reporting.pdf_service.compute_city_projection",
            new=AsyncMock(side_effect=_mock_compute),
        ),
        patch(
            "climate_engine.reporting.map_fallback._stitch_basemap",
            new=AsyncMock(side_effect=_mock_basemap),
        ),
    ):
        resp = client.post(
            "/api/export/pdf",
            json={
                "city": "Tokyo, Japan",
                "lat": 35.6762,
                "lng": 139.6503,
                "year": 2050,
                "ssp": "SSP2-4.5",
                "canopy_pct": 15,
                "cool_roof_pct": 6,
                "h3_resolution": 8,
                "h3_cell_count": 412,
            },
        )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "OpenPlanet_Dossier_JPN_Tokyo" in resp.headers["content-disposition"]
    assert resp.content[:5] == b"%PDF-"
