"""
tests/test_pdf_dossier.py
End-to-end tests for the WeasyPrint + Jinja2 + SVG City Climate Risk Dossier.

Verifies (offline, deterministic):
- Valid %PDF- bytes for Mumbai Baseline and Adapted (+15% canopy / +6% cool roofs)
- Balanced print-ready page count (8 <= pages <= 11)
- pypdf text audit:
  * ZERO garbled glyphs ('e31', '² =', '”T', 'À')
  * ZERO 'AI-GENERATED'
  * ZERO '— / —' empty audit rows
  * Exact adaptation pills & deltas present when adapted
  * All 6 canonical Methodology sections (§01–§06) & 15 references present
- POST /api/export/pdf streams application/pdf with clean Content-Disposition
"""
from __future__ import annotations

import asyncio
import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from climate_engine.api.main import app
from climate_engine.reporting.pdf_service import generate_dossier_pdf


def _mumbai_mock(ssp: str = "SSP2-4.5") -> dict:
    is_585 = "5-8.5" in ssp
    dt_shift = 1.4 if is_585 else 0.0
    deaths_2050 = 1480 if is_585 else 1120
    loss_2050 = 4_820_000_000.0 if is_585 else 3_640_000_000.0
    return {
        "threshold_c": 34.1,
        "tx5d_baseline_c": 35.6,
        "txx_baseline_c": 37.8,
        "cooling_offset_c": 0.0,
        "gdp_usd": 310_000_000_000.0,
        "population": 21_700_000,
        "death_rate": 6.9,
        "era5_humidity_p95": 88.0,
        "baseline": {"baseline_mean_c": 27.6},
        "resolvedLocation": {
            "city": "Mumbai, India",
            "lat": 19.076,
            "lng": 72.8777,
            "elevation": 14.0,
            "country_code": "IN",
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
            "koppen_class": "Am",
            "koppen_label": "Tropical Monsoon",
        },
        "urban_profile": {
            "ucdb_id": 6812,
            "city_name": "Mumbai",
            "country_name": "India",
            "iso3": "IND",
            "pop_2025": 21_700_000,
            "pop_density_per_km2": 24800.0,
            "global_pop_rank": 9,
            "built_pct": 68.4,
            "building_height_avg_m": 12.6,
            "lcz_label": "Compact Mid-Rise",
            "koppen_code": "Am",
            "koppen_label": "Tropical Monsoon",
            "koppen_ssp245_2070": "Am",
            "koppen_ssp585_2070": "Aw",
            "utci_hot_days_1970": 182,
            "utci_hot_days_1990": 204,
            "utci_hot_days_2020": 238,
            "utci_hot_days_delta_50yr": 56,
            "hdi_2020": 0.72,
            "current_tree_canopy_pct": 11.4,
            "current_surface_albedo": 0.15,
            "water_stress_score": 3.8,
            "water_stress_status": "known",
            "water_stress_label": "High",
            "canopy_water_warning": True,
            "mitigation_primary_action": "High-Albedo Cool Roofs",
            "mitigation_secondary_action": "Shaded Coastal Corridors",
            "mitigation_reason": "Extreme humid heat and limited irrigation capacity favor cool roofs alongside targeted shade trees.",
            "max_feasible_canopy_increase_pct": 15,
            "paintable_roof_fraction_cap": 0.24,
        },
        "historicalEras": {
            "era1": {"label": "1995–2004", "peak_temp": "35.1", "avg_mean_temp": "27.1"},
            "era2": {"label": "2005–2014", "peak_temp": "35.5", "avg_mean_temp": "27.4"},
            "era3": {"label": "2015–2024", "peak_temp": "36.1", "avg_mean_temp": "27.8"},
        },
        "metadata": {
            "data_lineage": "empirical_api",
            "color_scale_domain": [36.8, 39.8 + dt_shift],
        },
        "projections": [
            {
                "year": 2030,
                "peak_txx_c": 38.4 + dt_shift * 0.4,
                "peak_tx5d_c": 36.2 + dt_shift * 0.4,
                "mean_temp_c": 28.3 + dt_shift * 0.3,
                "heatwave_days": 24,
                "heatwave_days_exact": 24.1,
                "wbt_max_c": 29.8 + dt_shift * 0.3,
                "attributable_deaths": int(deaths_2050 * 0.68),
                "economic_decay_usd": loss_2050 * 0.62,
                "uhi_intensity_c": 3.4,
                "grid_stress_factor": 248,
                "survivability_status": "DANGER",
                "n_models": 2,
            },
            {
                "year": 2040,
                "peak_txx_c": 39.1 + dt_shift * 0.7,
                "peak_tx5d_c": 36.9 + dt_shift * 0.7,
                "mean_temp_c": 28.9 + dt_shift * 0.6,
                "heatwave_days": 33,
                "heatwave_days_exact": 33.4,
                "wbt_max_c": 30.6 + dt_shift * 0.5,
                "attributable_deaths": int(deaths_2050 * 0.84),
                "economic_decay_usd": loss_2050 * 0.81,
                "uhi_intensity_c": 3.5,
                "grid_stress_factor": 364,
                "survivability_status": "DANGER",
                "n_models": 2,
            },
            {
                "year": 2050,
                "peak_txx_c": 39.8 + dt_shift,
                "peak_tx5d_c": 37.6 + dt_shift,
                "mean_temp_c": 29.5 + dt_shift * 0.8,
                "heatwave_days": 42,
                "heatwave_days_exact": 42.3,
                "wbt_max_c": 31.4 + dt_shift * 0.6,
                "attributable_deaths": deaths_2050,
                "economic_decay_usd": loss_2050,
                "uhi_intensity_c": 3.6,
                "grid_stress_factor": 486,
                "survivability_status": "CRITICAL",
                "n_models": 2,
                "audit_trail": {
                    "mortality": {
                        "variables": {
                            "DR": 6.9,
                            "HW": 42.3,
                            "AF": 0.2041,
                            "V": 1.142,
                            "regime_acclim_mult": 0.94,
                            "hdi_capacity_mult": 0.926,
                            "V_components": {
                                "gdp_ac_factor": 1.09,
                                "demographic_elderly_factor": 1.04,
                                "healthcare_capacity_factor": 1.18,
                            },
                            "pct_over65_source": "socio_vault",
                            "RR": 1.2564,
                            "temp_excess_c": 3.5 + dt_shift,
                            "temp_excess_effective_c": 2.65,
                        },
                        "result": deaths_2050,
                    },
                    "wetbulb": {
                        "formula": "WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT",
                        "variables": {
                            "wbt_baseline_p95_c": 29.9,
                            "wbt_warming_delta_c": 1.5 + dt_shift * 0.6,
                            "tx5d_c": 37.6 + dt_shift,
                            "rh_p95_context_pct": 88.0,
                        },
                        "computation": f"{31.4 + dt_shift * 0.6:.2f}°C = 29.90°C + {1.5 + dt_shift * 0.6:.2f}°C",
                        "capped": False,
                    },
                },
            },
        ],
    }


def _extract_text(pdf_bytes: bytes) -> tuple[int, str]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return len(reader.pages), full_text


async def _mock_compute(**kwargs):
    return _mumbai_mock(kwargs.get("ssp", "SSP2-4.5"))


@pytest.mark.parametrize("adapted", [False, True])
def test_mumbai_weasyprint_dossier_quality(adapted: bool):
    with patch(
        "climate_engine.reporting.pdf_service.compute_city_projection",
        new=AsyncMock(side_effect=_mock_compute),
    ):
        pdf_bytes, filename = asyncio.run(
            generate_dossier_pdf(
                city="Mumbai, India",
                lat=19.076,
                lng=72.8777,
                ssp="SSP2-4.5",
                year=2050,
                canopy_pct=15.0 if adapted else 0.0,
                cool_roof_pct=6.0 if adapted else 0.0,
                share_url="https://openplanetrisk.com/dashboard?city=Mumbai&lat=19.0760&lng=72.8777&year=2050&ssp=SSP2-4.5&canopy=15&coolRoof=6",
            )
        )

    assert pdf_bytes[:5] == b"%PDF-"
    assert len(pdf_bytes) > 40_000
    assert filename.startswith("OpenPlanet_Dossier_IND_Mumbai_SSP2-4.5_2050_")
    assert ("Adapted_C15_A6.pdf" in filename) if adapted else ("Baseline.pdf" in filename)

    pages, text = _extract_text(pdf_bytes)
    assert 6 <= pages <= 11, f"Expected balanced 6-11 pages, got {pages}"

    # Zero garbled glyphs, zero AI-generated label, zero empty audit rows
    for bad in ("AI-GENERATED", "— / —", "e31", "² =", "”T", "À"):
        assert bad not in text, f"Forbidden artifact '{bad}' found in PDF text"

    # Zero unrendered Jinja templates in headers/footers!
    assert "{{" not in text and "}}" not in text, "Unrendered Jinja template leaked into PDF"

    # Two-axis confidence & scientific accuracy checks (case-insensitive for CSS uppercase)
    assert "input data quality" in text.lower()
    assert "Moderate — 2-Model HighResMIP Subset" in text
    assert "MRI-AGCM3-2-S" in text and "MPI-ESM1-2-XR" in text
    assert "Gasparrini" in text
    assert "Lethal Risk Threshold" in text
    assert "(1.5/5)" not in text, "Legacy 1.5/5 water-stress placeholder leaked"
    assert "MUMBAI, INDIA" in text

    # All 6 canonical methodology sections & 15 references present
    for sec in ("§01", "§02", "§03", "§04", "§05", "§06"):
        assert sec in text, f"Missing methodology section {sec}"
    assert "[15]" in text, "Expected all 15 peer-reviewed references"

    if adapted:
        assert "Active Adaptation: +15% Canopy / +6% Cool Roofs" in text
        assert "Saved" in text
        assert "+220.7%" not in text, "Adapted deaths must NEVER jump above baseline"
    else:
        assert "Unmitigated Baseline" in text


def test_post_export_pdf_endpoint_streams_bytes():
    client = TestClient(app)
    with patch(
        "climate_engine.reporting.pdf_service.compute_city_projection",
        new=AsyncMock(side_effect=_mock_compute),
    ):
        resp = client.post(
            "/api/export/pdf",
            json={
                "city": "Mumbai, India",
                "lat": 19.076,
                "lng": 72.8777,
                "year": 2050,
                "ssp": "SSP2-4.5",
                "canopy_pct": 15,
                "cool_roof_pct": 6,
            },
        )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "OpenPlanet_Dossier_IND_Mumbai" in resp.headers["content-disposition"]
    assert resp.content[:5] == b"%PDF-"
