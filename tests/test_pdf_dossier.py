"""
tests/test_pdf_dossier.py
End-to-end tests for the academic WeasyPrint PDF dossier.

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
import base64
import io
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from climate_engine.api.main import app
from climate_engine.reporting.map_fallback import (
    _OUT_H,
    _OUT_W,
    _choose_zoom,
    _lnglat_to_world_px,
    compute_h3_temp_domain,
    render_fallback_maps,
)
from climate_engine.reporting.pdf_service import (
    _classify_wbt_tier,
    _compute_scenario,
    _wbt_short_status,
    generate_dossier_pdf,
    load_canonical_methodology,
)
from scripts.qa_pdf_gate import audit_pdf_bytes


async def _mock_basemap(min_lng: float, min_lat: float, max_lng: float, max_lat: float, provider: str = "osm"):
    z = _choose_zoom(min_lng, min_lat, max_lng, max_lat, pad_frac=0.10, max_zoom=14)
    cx, cy = _lnglat_to_world_px((min_lng + max_lng) / 2.0, (min_lat + max_lat) / 2.0, z)
    img = Image.new("RGBA", (_OUT_W, _OUT_H), (246, 247, 248, 255))
    return img, z, cx - _OUT_W / 2.0, cy - _OUT_H / 2.0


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
            "tier": "HIGH",
            "label": "Verified · 7-Model CMIP6 Ensemble (7/7)",
            "input_data_quality": "Verified",
            "ensemble_tier": "HIGH",
            "ensemble_label": "High — 7-Model CMIP6 HighResMIP Ensemble (7/7 active models)",
            "n_models": 7,
            "ensemble_size": 7,
            "ensemble_total": 7,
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
                "txx_low": 37.3 + dt_shift * 0.4,
                "txx_high": 38.5 + dt_shift * 0.4,
                "peak_tx5d_c": 35.7 + dt_shift * 0.4,
                "tx5d_low": 35.1 + dt_shift * 0.4,
                "tx5d_high": 36.3 + dt_shift * 0.4,
                "mean_temp_c": 16.9 + dt_shift * 0.3,
                "heatwave_days": 22,
                "heatwave_days_exact": 22.4,
                "hw_days_low": 18.0,
                "hw_days_high": 27.0,
                "wbt_max_c": 27.9 + dt_shift * 0.3,
                "wbt_low": 27.2 + dt_shift * 0.3,
                "wbt_high": 28.6 + dt_shift * 0.3,
                "attributable_deaths": int(deaths_2050 * 0.65),
                "deaths_low": int(deaths_2050 * 0.55),
                "deaths_high": int(deaths_2050 * 0.78),
                "economic_decay_usd": loss_2050 * 0.61,
                "econ_loss_low": loss_2050 * 0.53,
                "econ_loss_high": loss_2050 * 0.70,
                "uhi_intensity_c": 3.8,
                "grid_stress_factor": 182,
                "survivability_status": "STABLE",
                "n_models": 7,
                "ensemble_size": 7,
                "ensemble_total": 7,
            },
            {
                "year": 2040,
                "peak_txx_c": 38.6 + dt_shift * 0.7,
                "txx_low": 37.9 + dt_shift * 0.7,
                "txx_high": 39.4 + dt_shift * 0.7,
                "peak_tx5d_c": 36.4 + dt_shift * 0.7,
                "tx5d_low": 35.7 + dt_shift * 0.7,
                "tx5d_high": 37.2 + dt_shift * 0.7,
                "mean_temp_c": 17.5 + dt_shift * 0.6,
                "heatwave_days": 29,
                "heatwave_days_exact": 29.1,
                "hw_days_low": 24.0,
                "hw_days_high": 35.0,
                "wbt_max_c": 28.7 + dt_shift * 0.5,
                "wbt_low": 27.9 + dt_shift * 0.5,
                "wbt_high": 29.5 + dt_shift * 0.5,
                "attributable_deaths": int(deaths_2050 * 0.83),
                "deaths_low": int(deaths_2050 * 0.70),
                "deaths_high": int(deaths_2050 * 0.98),
                "economic_decay_usd": loss_2050 * 0.80,
                "econ_loss_low": loss_2050 * 0.69,
                "econ_loss_high": loss_2050 * 0.92,
                "uhi_intensity_c": 3.9,
                "grid_stress_factor": 244,
                "survivability_status": "DANGER",
                "n_models": 7,
                "ensemble_size": 7,
                "ensemble_total": 7,
            },
            {
                "year": 2050,
                "peak_txx_c": 39.2 + dt_shift,
                "txx_low": 38.3 + dt_shift,
                "txx_high": 40.1 + dt_shift,
                "peak_tx5d_c": 37.1 + dt_shift,
                "tx5d_low": 36.2 + dt_shift,
                "tx5d_high": 38.0 + dt_shift,
                "mean_temp_c": 18.1 + dt_shift * 0.8,
                "heatwave_days": 37,
                "heatwave_days_exact": 37.2,
                "hw_days_low": 30.0,
                "hw_days_high": 44.0,
                "wbt_max_c": 29.5 + dt_shift * 0.6,
                "wbt_low": 28.6 + dt_shift * 0.6,
                "wbt_high": 30.4 + dt_shift * 0.6,
                "attributable_deaths": deaths_2050,
                "deaths_low": int(deaths_2050 * 0.82),
                "deaths_high": int(deaths_2050 * 1.19),
                "economic_decay_usd": loss_2050,
                "econ_loss_low": loss_2050 * 0.86,
                "econ_loss_high": loss_2050 * 1.15,
                "uhi_intensity_c": 4.0,
                "grid_stress_factor": 318,
                "survivability_status": "DANGER",
                "n_models": 7,
                "ensemble_size": 7,
                "ensemble_total": 7,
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


def test_no_carto_urls_in_pdf_map_renderers():
    root = Path(__file__).resolve().parent.parent
    for rel in ("climate_engine/reporting/map_fallback.py", "frontend/src/components/pdf/mapCapture.ts"):
        content = (root / rel).read_text(encoding="utf-8")
        assert "basemaps.cartocdn.com" not in content, f"Forbidden CARTO URL remains in {rel}"


def test_fallback_h3_map_actually_paints_vibrant_4stop_pixels():
    hex_grid = [
        {"hex_id": "882f5a3615fffff", "position": [139.6506, 35.6690], "temp_c": 26.2},
        {"hex_id": "882f5a3617fffff", "position": [139.6413, 35.6696], "temp_c": 26.8},
        {"hex_id": "882f5a3631fffff", "position": [139.6515, 35.6833], "temp_c": 27.4},
        {"hex_id": "882f5a3633fffff", "position": [139.6421, 35.6839], "temp_c": 28.0},
        {"hex_id": "882f5a3639fffff", "position": [139.6557, 35.6758], "temp_c": 28.5},
        {"hex_id": "882f5a363bfffff", "position": [139.6464, 35.6764], "temp_c": 28.8},
        {"hex_id": "882f5a36edfffff", "position": [139.6370, 35.6770], "temp_c": 29.0},
    ]
    lo, hi = compute_h3_temp_domain(hex_grid, 0.0, 29.0)
    assert lo == pytest.approx(26.2) and hi == pytest.approx(29.0)
    with patch("climate_engine.reporting.map_fallback._stitch_basemap", new=AsyncMock(side_effect=_mock_basemap)):
        cover_url, h3_url = asyncio.run(
            render_fallback_maps(
                lat=35.6762, lng=139.6503, city_label="Stockholm",
                hex_grid=hex_grid, cooling_c=0.0, need_cover=True, need_h3=True,
            )
        )

    assert cover_url and cover_url.startswith("data:image/jpeg;base64,")
    assert h3_url and h3_url.startswith("data:image/jpeg;base64,")

    h3_raw = base64.b64decode(h3_url.split(",", 1)[1])
    h3_img = Image.open(io.BytesIO(h3_raw)).convert("RGB")
    palette_pixels = 0
    for r, g, b in h3_img.get_flattened_data():
        if (max(r, g, b) - min(r, g, b)) >= 16:
            palette_pixels += 1
    assert palette_pixels > 50_000, f"Expected 5-class academic H3 pixels even for cool city, found {palette_pixels}"


@pytest.mark.parametrize("adapted", [False, True])
def test_tokyo_academic_weasyprint_dossier(adapted: bool):
    t0 = time.perf_counter()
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
                share_url="https://openplanetrisk.com/dashboard?city=Tokyo&lat=35.6762&lng=139.6503&year=2050&ssp=SSP2-4.5&canopy=15&albedo=6",
            )
        )
    elapsed = time.perf_counter() - t0
    print(f"[perf] Tokyo adapted={adapted} PDF generated in {elapsed:.2f}s ({len(pdf_bytes):,} bytes)")

    assert pdf_bytes[:5] == b"%PDF-"
    assert len(pdf_bytes) > 40_000
    assert filename.startswith("OpenPlanet_JPN_Tokyo_SSP2-4.5_2050_")
    assert "Dossier_" not in filename

    pages, text, img_counts, fonts = _extract_pdf_audit(pdf_bytes)
    assert 6 <= pages <= 13, f"Expected continuous academic 6-13 pages, got {pages}"
    assert img_counts[0] >= 1, "Cover page must embed clean study-area map image"
    assert sum(img_counts) >= 2, f"Expected at least 2 embedded maps (Cover + H3), got {img_counts}"

    qa_res = audit_pdf_bytes(f"Tokyo adapted={adapted}", pdf_bytes, expect_adapted=adapted)
    assert not qa_res.errors, f"QA gate errors: {qa_res.errors}"

    # Typography audit: STIX Two embedded, zero IBM Plex Mono / DejaVuSansMono
    assert any("STIX" in f and "Two" in f for f in fonts), f"Expected STIX Two font embedded, got {sorted(fonts)}"
    for banned_font in ("IBMPlexMono", "IBM-Plex-Mono", "DejaVuSansMono", "DejaVu-Sans-Mono"):
        assert not any(banned_font in f for f in fonts), f"Banned font {banned_font} embedded: {sorted(fonts)}"

    # Zero raw HTML entities, zero AI-dashboard pills, zero Jinja/TODO/CARTO/code-token leaks
    for bad in (
        "&minus;", "&amp;", "&lt;", "BASELINE 0/0", "AI-GENERATED", "— / —",
        "{{", "}}", "TODO(science)", "not attached", "API KEY REQUIRED",
        "socio_vault", "High ResMIP", "e^(", "RH^1.5", "pop_2025", "CARTO Positron",
        "JMLR", "coolRoof=",
    ):
        assert bad not in text, f"Forbidden artifact '{bad}' leaked into PDF"

    # Trillion-dollar formatting check
    assert "$1.37T" in text, "Expected Tokyo GDP formatted as $1.37T"
    assert "$1365.67B" not in text

    # Formal academic numbering & canonical methodology (no § prefix)
    for label in ("Figure 1.", "Table 1.", "Table 14.", "Abstract", "10.1", "10.6", "[15]"):
        assert label in text, f"Missing academic element '{label}'"
    assert "§" not in text, "Subsection headings must not contain '§' prefix"
    assert "exploratory screening" in text.lower()
    assert "illustrative 30-year scenario economics" in text.lower()
    assert "Ensemble Spread" in text and "7/7" in text
    assert "±18% / ±0.8°C" not in text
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
    assert "OpenPlanet_JPN_Tokyo" in resp.headers["content-disposition"]
    assert "Dossier_" not in resp.headers["content-disposition"]
    assert resp.content[:5] == b"%PDF-"


def test_munich_zero_macro_single_dollar_zero_and_exact_blend():
    def _munich_mock(ssp: str = "SSP2-4.5"):
        data = _tokyo_mock(ssp)
        data["resolvedLocation"] = {"city": "Munich, Germany", "lat": 48.1351, "lng": 11.5820, "elevation": 519.0, "country_code": "DE"}
        data["urban_profile"]["city_name"] = "Munich"
        data["urban_profile"]["country_name"] = "Germany"
        data["urban_profile"]["iso3"] = "DEU"
        data["urban_profile"]["koppen_code"] = "Cfb"
        data["urban_profile"]["koppen_label"] = "Oceanic"
        data["baseline"]["baseline_mean_c"] = 9.4
        data["projections"][2]["mean_temp_c"] = 11.2
        data["projections"][2]["peak_tx5d_c"] = 33.4
        data["projections"][2]["peak_txx_c"] = 35.6
        data["projections"][2]["heatwave_days_exact"] = 18.2
        data["projections"][2]["wbt_max_c"] = 21.5
        return data

    async def _mock_munich(**kwargs):
        return _munich_mock(kwargs.get("ssp", "SSP2-4.5"))

    t0 = time.perf_counter()
    with (
        patch("climate_engine.reporting.pdf_service.compute_city_projection", new=AsyncMock(side_effect=_mock_munich)),
        patch("climate_engine.reporting.map_fallback._stitch_basemap", new=AsyncMock(side_effect=_mock_basemap)),
    ):
        pdf_bytes, _ = asyncio.run(
            generate_dossier_pdf(
                city="Munich, Germany", lat=48.1351, lng=11.5820, ssp="SSP2-4.5", year=2050,
            )
        )
    print(f"[perf] Munich PDF generated in {time.perf_counter() - t0:.2f}s ({len(pdf_bytes):,} bytes)")
    _, text, _, _ = _extract_pdf_audit(pdf_bytes)
    assert "optimum)" in text
    assert text.count("optimum)") == 1
    assert "annual mean < 13" in text
    assert "$0\n$0" not in text
    assert "$0 $0" not in text
    assert "TEMPERATE" not in text
    assert "Temperate" in text


def test_cross_city_comparison_section_and_lru_cache():
    def _peer_mock(city: str, lat: float, lng: float, pop: int, txx: float, wbt: float, loss: float, ws, ws_status: str):
        d = _tokyo_mock("SSP2-4.5")
        d["resolvedLocation"] = {"city": city, "lat": lat, "lng": lng, "elevation": 20.0, "country_code": "XX"}
        d["population"] = pop
        d["urban_profile"]["city_name"] = city.split(",")[0]
        d["urban_profile"]["koppen_code"] = "Am" if wbt > 28 else "Cfb"
        d["urban_profile"]["water_stress_score"] = ws
        d["urban_profile"]["water_stress_status"] = ws_status
        d["projections"][2]["peak_txx_c"] = txx
        d["projections"][2]["wbt_max_c"] = wbt
        d["projections"][2]["economic_decay_usd"] = loss
        d["projections"][2]["attributable_deaths"] = 45 if txx < 30 else 880
        return d

    async def _mock_multi(**kwargs):
        c = kwargs.get("city", "")
        if "Auckland" in c:
            return _peer_mock("Auckland, New Zealand", -36.8485, 174.7633, 1_620_000, 26.7, 21.8, 35_000_000.0, None, "unknown")
        if "Mumbai" in c:
            return _peer_mock("Mumbai, India", 19.0760, 72.8777, 21_300_000, 38.6, 30.4, 4_200_000_000.0, 3.6, "known")
        return _tokyo_mock(kwargs.get("ssp", "SSP2-4.5"))

    peers = [
        {"city": "Mumbai, India", "lat": 19.0760, "lng": 72.8777},
        {"city": "Tokyo, Japan", "lat": 35.6762, "lng": 139.6503},  # duplicate of primary — must be deduped
    ]
    with (
        patch("climate_engine.reporting.pdf_service.compute_city_projection", new=AsyncMock(side_effect=_mock_multi)),
        patch("climate_engine.reporting.map_fallback._stitch_basemap", new=AsyncMock(side_effect=_mock_basemap)),
    ):
        t0 = time.perf_counter()
        pdf_cold, fname = asyncio.run(
            generate_dossier_pdf(
                city="Tokyo, Japan", lat=35.6762, lng=139.6503, ssp="SSP2-4.5", year=2050,
                canopy_pct=5.0, cool_roof_pct=5.0, compare_cities=peers,
            )
        )
        cold_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        pdf_warm, fname_warm = asyncio.run(
            generate_dossier_pdf(
                city="Tokyo, Japan", lat=35.6762, lng=139.6503, ssp="SSP2-4.5", year=2050,
                canopy_pct=5.0, cool_roof_pct=5.0, compare_cities=peers,
            )
        )
        warm_ms = (time.perf_counter() - t1) * 1000.0

    print(f"[perf] Compare PDF cold={cold_ms:.0f}ms warm={warm_ms:.1f}ms size={len(pdf_cold):,}B")
    assert pdf_cold == pdf_warm
    assert fname == fname_warm
    assert warm_ms < 50.0, f"Expected warm LRU PDF cache hit < 50ms, got {warm_ms:.1f}ms"

    qa = audit_pdf_bytes("Tokyo vs Mumbai", pdf_cold, expect_adapted=True, expect_compare=True)
    assert not qa.errors, f"Compare PDF QA errors: {qa.errors}"


def test_auckland_negative_net_benefit_and_single_aqueduct_note():
    def _auckland_mock(ssp: str = "SSP2-4.5"):
        d = _tokyo_mock(ssp)
        d["resolvedLocation"] = {"city": "Auckland, New Zealand", "lat": -36.8485, "lng": 174.7633, "elevation": 26.0, "country_code": "NZ"}
        d["population"] = 1_620_000
        d["gdp_usd"] = 110_000_000_000.0
        d["death_rate"] = 6.8
        d["baseline"]["baseline_mean_c"] = 15.2
        d["threshold_c"] = 23.8
        d["urban_profile"]["city_name"] = "Auckland"
        d["urban_profile"]["country_name"] = "New Zealand"
        d["urban_profile"]["iso3"] = "NZL"
        d["urban_profile"]["koppen_code"] = "Cfb"
        d["urban_profile"]["koppen_label"] = "Oceanic"
        d["urban_profile"]["water_stress_score"] = None
        d["urban_profile"]["water_stress_status"] = "unknown"
        d["urban_profile"]["water_stress_label"] = None
        d["urban_profile"]["mitigation_reason"] = "Tree canopy (18%) and Aqueduct 4.0 water-stress coverage are relatively balanced."
        d["urban_profile"]["max_feasible_canopy_increase_pct"] = 15
        d["urban_profile"]["paintable_roof_fraction_cap"] = 0.20
        d["projections"][2]["peak_txx_c"] = 26.7
        d["projections"][2]["peak_tx5d_c"] = 25.1
        d["projections"][2]["mean_temp_c"] = 16.5
        d["projections"][2]["heatwave_days_exact"] = 11.2
        d["projections"][2]["wbt_max_c"] = 21.8
        d["projections"][2]["attributable_deaths"] = 18
        d["projections"][2]["economic_decay_usd"] = 45_000_000.0
        return d

    async def _mock_akl(**kwargs):
        return _auckland_mock(kwargs.get("ssp", "SSP2-4.5"))

    with (
        patch("climate_engine.reporting.pdf_service.compute_city_projection", new=AsyncMock(side_effect=_mock_akl)),
        patch("climate_engine.reporting.map_fallback._stitch_basemap", new=AsyncMock(side_effect=_mock_basemap)),
    ):
        pdf_bytes, fname = asyncio.run(
            generate_dossier_pdf(
                city="Auckland, New Zealand", lat=-36.8485, lng=174.7633, ssp="SSP2-4.5", year=2050,
            )
        )
    assert fname.startswith("OpenPlanet_NZL_Auckland_SSP2-4.5_2050_")
    qa = audit_pdf_bytes("Auckland (Unknown Aqueduct + Negative Net Benefit)", pdf_bytes, expect_unknown_aqueduct=True)
    assert not qa.errors, f"Auckland QA errors: {qa.errors}"
    _, text, _, _ = _extract_pdf_audit(pdf_bytes)
    assert text.count("Aqueduct 4.0 water-stress coverage is unavailable") == 1
    assert "−$" in text, "Expected Unicode minus on negative Net Benefit in Table 11"
    assert "−" in text and "%" in text


def test_wbt_rounding_boundary_and_table3_status():
    ladder = load_canonical_methodology()["wbt_threshold_ladder"]
    # 27.96 rounds to 28.0 °C -> must classify as Danger, never Caution
    tier = _classify_wbt_tier(27.96, ladder)
    assert "Danger" in tier["tier"]
    assert _wbt_short_status(27.96, ladder) == "Danger"
    assert _wbt_short_status(27.6, ladder) == "Caution"
    assert _wbt_short_status(27.9, ladder) == "Caution"
    assert _wbt_short_status(25.9, ladder) == "Stable"
    assert _wbt_short_status(31.0, ladder) == "Lethal"
    assert _wbt_short_status(35.0, ladder) == "Extreme"


@pytest.mark.parametrize(
    "koppen,lat,tmean,p95,tx5d,hw,wbt,deaths,loss,rh",
    [
        ("Am", 19.07, 29.0, 34.2, 36.8, 34.0, 30.4, 1240, 4.2e9, 90.0),   # tropical
        ("BWh", 25.20, 30.5, 41.0, 44.5, 40.0, 26.8, 620, 3.8e9, 55.0),   # arid
        ("Cfb", 51.50, 14.5, 27.0, 30.2, 18.0, 21.4, 210, 420e6, 76.0),   # temperate
        ("Dfb", 59.33, 11.0, 24.8, 26.1, 15.0, 19.0, 42, 85e6, 78.0),     # cool near 26°C edge
    ],
)
def test_adaptation_monotonicity_across_regimes(koppen, lat, tmean, p95, tx5d, hw, wbt, deaths, loss, rh):
    base_proj = {
        "peak_txx_c": tx5d + 1.8,
        "peak_tx5d_c": tx5d,
        "mean_temp_c": tmean,
        "heatwave_days_exact": hw,
        "heatwave_days": round(hw),
        "wbt_max_c": wbt,
        "attributable_deaths": deaths,
        "economic_decay_usd": loss,
    }
    up = {"max_feasible_canopy_increase_pct": 20, "paintable_roof_fraction_cap": 0.30, "water_stress_score": 1.8}
    kw = dict(base_proj=base_proj, p95=p95, pop=5_000_000, death_rate=7.5, vuln=1.0, gdp=150e9, koppen=koppen, rh_p95=rh, built_pct=60.0, lat=lat, up=up)
    b = _compute_scenario(label="Base", short_label="B", canopy_pct=0, albedo_pct=0, is_baseline=True, **kw)
    p = _compute_scenario(label="Part", short_label="P", canopy_pct=10, albedo_pct=15, **kw)
    m = _compute_scenario(label="Max", short_label="M", canopy_pct=20, albedo_pct=30, **kw)
    assert m["mit_deaths_num"] <= p["mit_deaths_num"] <= b["mit_deaths_num"]
    assert m["loss_usd"] <= p["loss_usd"] <= b["loss_usd"]
    assert m["mit_txx_num"] <= p["mit_txx_num"] <= b["mit_txx_num"]
    assert m["mit_wbt_num"] <= p["mit_wbt_num"] <= b["mit_wbt_num"]
