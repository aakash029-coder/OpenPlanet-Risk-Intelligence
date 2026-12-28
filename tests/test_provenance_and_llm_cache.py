"""Tests for R2/disk LLM analyst cache, 2-tier TXx variance, and unified PDF provenance box."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest
from jinja2 import Environment, FileSystemLoader

from climate_engine.reporting.pdf_service import _build_provenance_box
from climate_engine.services import llm_service
from climate_engine.services.climate_cube_store import (
    check_txx_median_crossover,
    evaluate_txx_crossover,
    get_climate_cube_store,
)

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "climate_engine" / "reporting" / "templates"


def _sample_brief() -> dict[str, str]:
    return {
        "executive_thesis": "Test thesis.",
        "causal_chain": "Test chain.",
        "constrained_adaptation": "Test adaptation.",
        "scope_and_caveats": "Test caveats.",
    }


def test_llm_r2_cache_hits_invalidates_and_never_persists_fallback(monkeypatch):
    llm_service._ANALYST_BRIEF_CACHE.clear()
    fake_r2: dict[str, dict] = {}
    fake_disk: dict[str, dict] = {}

    async def _r2_get(key: str):
        return fake_r2.get(key)

    def _r2_put(key: str, val: dict):
        fake_r2[key] = val

    gemini_calls = 0

    async def _fake_gemini(payload, api_key):
        nonlocal gemini_calls
        gemini_calls += 1
        return _sample_brief()

    monkeypatch.setattr(llm_service, "_provider_api_key", lambda name: "test-key" if name == "GEMINI_API_KEY" else "")
    monkeypatch.setattr(llm_service, "_request_gemini_brief", _fake_gemini)

    with (
        patch("climate_engine.services.r2_cache.r2_get_json", side_effect=_r2_get),
        patch("climate_engine.services.r2_cache.r2_schedule_put", side_effect=_r2_put),
        patch("climate_engine.services.disk_cache.disk_get", side_effect=lambda k, ttl=0: fake_disk.get(k)),
        patch("climate_engine.services.disk_cache.disk_set", side_effect=lambda k, v: fake_disk.__setitem__(k, v)),
    ):
        # 1. Cold call hits Gemini once and persists to disk + R2
        asyncio.run(llm_service.generate_strategic_analysis("Ahmedabad", "SSP2-4.5", "2050", 0, 0, 44.2, 33, 500, 1e9))
        assert gemini_calls == 1
        assert len(fake_r2) == 1
        assert len(fake_disk) == 1

        # 2. Wipe L1 + disk -> R2 serves repeat request with 0 Gemini calls
        llm_service._ANALYST_BRIEF_CACHE.clear()
        fake_disk.clear()
        asyncio.run(llm_service.generate_strategic_analysis("Ahmedabad", "SSP2-4.5", "2050", 0, 0, 44.2, 33, 500, 1e9))
        assert gemini_calls == 1

        # 3. Slider/scenario change invalidates cache key and calls Gemini again
        asyncio.run(llm_service.generate_strategic_analysis("Ahmedabad", "SSP5-8.5", "2050", 10, 0, 44.2, 33, 500, 1e9))
        assert gemini_calls == 2
        assert len(fake_r2) == 2

        # 4. Deterministic fallback MUST NOT persist to R2 or disk
        llm_service._ANALYST_BRIEF_CACHE.clear()
        monkeypatch.setattr(llm_service, "_provider_api_key", lambda name: "")
        r2_before, disk_before = len(fake_r2), len(fake_disk)
        out = asyncio.run(llm_service.generate_strategic_analysis("Kathmandu", "SSP2-4.5", "2050", 0, 0, 30.4, 46, 100, 33e6))
        assert isinstance(out, dict)
        assert len(fake_r2) == r2_before
        assert len(fake_disk) == disk_before


@pytest.mark.skipif(
    not get_climate_cube_store().available,
    reason="Offline climate_cube_11k.parquet not present on this runner",
)
def test_tier2_wide_spread_triggers_on_anlong_veng_and_renders_provenance_box(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    st = get_climate_cube_store()
    idx = st.lookup_index_by_id("1023")
    assert idx is not None
    lat, lng = float(st.get_scalar(idx, "lat")), float(st.get_scalar(idx, "lng"))
    note = check_txx_median_crossover(lat, lng, 2050)
    assert note is not None
    assert note["tier"] == "wide_spread"
    assert "9-year averaging window" in note["text"]
    assert "P10" in note["text"] and "P90" in note["text"]

    # Suppress completely when tas_mean inverts
    inv = evaluate_txx_crossover(
        {"txx_p50": 41.7, "txx_p10": 39.5, "txx_p90": 42.5, "mean_p50": 28.9, "tx5d_p50": 40.5, "hw_days": 40.0, "wbt_p50": 29.0},
        {"txx_p50": 40.4, "txx_p10": 39.9, "txx_p90": 42.2, "mean_p50": 28.8, "tx5d_p50": 39.6, "hw_days": 44.0, "wbt_p50": 29.1},
        year=2050,
    )
    assert inv is None

    # Render full .provenance-box from dossier.html for Ahmedabad 2050
    ahm_note = check_txx_median_crossover(23.0225, 72.5714, 2050)
    assert ahm_note is not None and ahm_note["tier"] == "parity"
    box = _build_provenance_box(
        short_city="Ahmedabad",
        country_name="India",
        ucdb_id="6143",
        lat=23.0225,
        lng=72.5714,
        ssp="SSP2-4.5",
        year=2050,
        base_proj={"source": "openplanet_cube_cmip6_v2_12models", "ensemble_size": 12, "ensemble_total": 12},
        primary={"baseline": {"_lineage": "empirical_api"}, "metadata": {"ai_provider": "gemini"}},
        elevation_src="open_meteo_copernicus_dem",
        txx_crossover_note=ahm_note,
        engine_version="v2.4",
    )
    html_src = (_TEMPLATES_DIR / "dossier.html").read_text(encoding="utf-8")
    start = html_src.index("{% if provenance_box %}")
    end = html_src.index('<div class="ref-block">')
    env = Environment(loader=FileSystemLoader(str(_TEMPLATES_DIR)), autoescape=True)
    rendered = env.from_string(html_src[start:end]).render(provenance_box=box)
    assert "Model basis and data provenance" in rendered
    assert "Source used in this run" in rendered
    assert "Gemini (bound to compute payload)" in rendered
    assert "Not covered in this assessment:" in rendered
    assert "44.15 °C" in rendered and "44.17 °C" in rendered
