"""Regression tests for OpenPlanet Science v2.4 scientific consistency pass."""

from __future__ import annotations

from pathlib import Path

import pytest

from climate_engine.api.physics.climate_intelligence import (
    classify_climate_intelligence,
    compute_biome_cooling,
)
from climate_engine.reporting.pdf_service import (
    _build_provenance_box,
    _format_dem_provider,
    _sanitize_methodology_for_pdf,
    _sanitize_reason,
    load_canonical_methodology,
)
from climate_engine.services.climate_cube_store import (
    check_txx_median_crossover,
    get_climate_cube_store,
    get_cube_baseline_full,
    get_cube_cmip6_projection,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DOSSIER_HTML = REPO_ROOT / "climate_engine" / "reporting" / "templates" / "dossier.html"
SOURCES_SHEET = REPO_ROOT / "frontend" / "src" / "components" / "SourcesSheet.tsx"
MAP_PANELS = REPO_ROOT / "frontend" / "src" / "components" / "MapPanels.tsx"
ADAPT_TS = REPO_ROOT / "frontend" / "src" / "lib" / "adaptationPhysics.ts"


def test_canonical_methodology_has_nex_gddp_thrasher_cc0_and_clean_econ_scope():
    meth = load_canonical_methodology()
    ds_names = [d["dataset"] for d in meth["upstream_datasets"]]
    assert "NASA NEX-GDDP-CMIP6 v2.0" in ds_names
    nex_row = next(d for d in meth["upstream_datasets"] if d["dataset"] == "NASA NEX-GDDP-CMIP6 v2.0")
    assert "CC0-1.0" in nex_row["license"]
    assert "0.25° (~25–28 km)" in nex_row["scope"]
    assert "1950–2100" in nex_row["scope"]
    assert "60°S–90°N" in nex_row["scope"]

    om_row = next(d for d in meth["upstream_datasets"] if "Open-Meteo" in d["dataset"])
    assert "fallback" in om_row["scope"].lower()

    refs_text = "\n".join(meth["references"])
    assert "Thrasher B." in refs_text
    assert "10.1038/s41597-022-01393-4" in refs_text
    assert "10.7917/OFSG3345" in refs_text

    sec3 = next(s for s in meth["sections"] if s["num"] == "03")
    sec3_text = " ".join(sec3["paragraphs"])
    assert "excluding insured infrastructure damage" not in sec3_text.lower()
    assert "excl. infrastructure" not in sec3_text.lower()
    assert "infrastructure-stress shock" in sec3_text.lower()

    cleaned = _sanitize_methodology_for_pdf(meth)
    sec1 = next(s for s in cleaned["sections"] if s["num"] == "01")
    assert "Fallback pathway only:" in sec1["equation_html"]


def test_provenance_box_and_sources_sheet_exact_not_covered_and_dem_labels():
    expected_not_covered = (
        "Coastal storm surge, flood-depth inundation modelling (Rx1day shown as rainfall context only), "
        "indoor cooling and AC adoption dynamics, insured physical asset losses and bankable capex "
        "underwriting (Table 11 is illustrative only), and climate forcing finer than ~25 km."
    )
    box = _build_provenance_box(
        short_city="Ahmedabad",
        country_name="India",
        ucdb_id=6143,
        lat=23.0225,
        lng=72.5714,
        ssp="SSP2-4.5",
        year=2050,
        base_proj={"source": "openplanet_cube_cmip6_v2_12models", "ensemble_size": 12, "ensemble_total": 12},
        primary={"baseline": {"_lineage": "empirical_api"}, "metadata": {}},
        elevation_src="open_meteo_copernicus_dem",
        txx_crossover_note=None,
        engine_version="OpenPlanet Science v2.4",
    )
    assert box["not_covered"] == expected_not_covered
    assert box["rows"][0]["resolution"] == "0.25° (~25–28 km)"
    assert box["rows"][1]["resolution"] == "0.25° (~25–28 km)"
    assert "NEX-GDDP-CMIP6 v2.0" in box["rows"][1]["source"]
    assert "HighResMIP" not in box["rows"][1]["source"]
    assert box["rows"][2]["source"] == "Copernicus DEM GLO-90 (via Open-Meteo)"
    assert _format_dem_provider("opentopodata_srtm30m")[0] == "SRTM30m (via OpenTopoData fallback)"

    ss_text = SOURCES_SHEET.read_text(encoding="utf-8")
    assert "flood-depth inundation modelling (Rx1day shown as rainfall context only)" in ss_text
    assert "bankable capex" in ss_text
    assert "Table 11 is illustrative only" in ss_text
    assert "CC0-1.0" in ss_text
    assert "0.25° (~25–28 km)" in ss_text


def test_dossier_html_branches_on_is_cube_and_has_no_stale_excl_infra():
    html = DOSSIER_HTML.read_text(encoding="utf-8")
    # Ensure cover, Table 1, Table 2, Section 4 branch on is_cube
    assert "{% if is_cube %}NASA NEX-GDDP-CMIP6 v2.0" in html
    assert "{{ ensemble_family }} inter-model ensemble spread" in html
    assert "Undiscounted capex / 30-yr lives" in html
    assert "{{ page12_license_line }}" in html
    assert "{{ dem_provider_label }}" in html
    # Zero hardcoded "excl. infrastructure" or "Insured infrastructure damage" contradiction
    assert "excl. infrastructure" not in html.lower()
    assert "insured infrastructure damage" not in html.lower()
    assert "excl. infrastructure/health" not in MAP_PANELS.read_text(encoding="utf-8").lower()


def test_ahmedabad_aqueduct_5_sanitized_to_extremely_high():
    raw = "Baseline water stress is high (5.0/5) and surface albedo is 0.160."
    sanitized = _sanitize_reason(raw, 5.0, "available")
    assert sanitized is not None
    assert "extremely high (5.0/5)" in sanitized
    assert "is high (5.0/5)" not in sanitized


def test_adaptation_physics_ts_rounds_cooling_to_3_decimals_like_python():
    src = ADAPT_TS.read_text(encoding="utf-8")
    assert "Math.round(Math.min(3.5, canopyCool + albedoCool) * 1000) / 1000" in src
    assert "Math.round((canopyCool * canopyWbtEff + albedoCool * albedoWbtEff) * 1000) / 1000" in src

    # Verify Python reference cooling calculation is deterministic at 3 decimals
    ci = classify_climate_intelligence(23.0225, 27.4, 65.0, 41.0)
    bc = compute_biome_cooling(ci, 10.0, 15.0, rh_p95=65.0, max_feasible_canopy_increase_pct=10.0, paintable_roof_fraction_cap=0.15)
    assert bc["dry_cooling_c"] == round(bc["dry_cooling_c"], 3)


@pytest.mark.skipif(
    not get_climate_cube_store().available,
    reason="Offline climate_cube_11k.parquet not present on this runner",
)
def test_anlong_veng_crossover_note_has_no_duplicate_prefix_and_unclamped_values(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    b = get_cube_baseline_full(14.2333, 104.0933, target_elevation_m=405)
    assert b is not None
    p245_2040 = get_cube_cmip6_projection(14.2333, 104.0933, "ssp245", 2040, b, 0.0, 1.0, 0.0, "p10_p90")
    p585_2040 = get_cube_cmip6_projection(14.2333, 104.0933, "ssp585", 2040, b, 0.0, 1.0, 0.0, "p10_p90")
    p585_2050 = get_cube_cmip6_projection(14.2333, 104.0933, "ssp585", 2050, b, 0.0, 1.0, 0.0, "p10_p90")
    assert p245_2040 and p585_2040 and p585_2050
    # Unclamped native cube values (4-dec precision): 2040 SSP5-8.5 > 2040 SSP2-4.5 (no false flip to 41.0!)
    assert round(p245_2040["txx_raw_c"], 2) == 40.47
    assert round(p585_2040["txx_raw_c"], 2) == 40.74
    assert p585_2040["txx_raw_c"] > p245_2040["txx_raw_c"]
    assert round(p585_2050["txx_raw_c"], 2) == 40.45

    # Double-rounding eliminated: Ahmedabad 2050 SSP5-8.5 raw 44.1507 -> 44.2 °C (not 44.1 °C)
    ba = get_cube_baseline_full(23.0225, 72.5714, target_elevation_m=49)
    assert ba is not None
    a585_2050 = get_cube_cmip6_projection(23.0225, 72.5714, "ssp585", 2050, ba, 0.0, 1.0, 0.0, "p10_p90")
    assert a585_2050 is not None
    assert f"{a585_2050['txx_raw_c']:.1f}" == "44.2"
    assert f"{a585_2050['txx_raw_c']:.2f}" == "44.15"
    assert a585_2050["spread_method"] == "nex_gddp_cmip6_v2_intermodel_p10_p90"

    # Ahmedabad 2050 parity note appends "(both round to 44.2 °C at 1 decimal)"
    ahm_note = check_txx_median_crossover(23.0225, 72.5714, 2050, target_elevation_m=49)
    assert ahm_note is not None
    assert "(both round to 44.2 °C at 1 decimal)" in ahm_note["text"]

    note = check_txx_median_crossover(14.2333, 104.0933, 2050, target_elevation_m=405)
    assert note is not None
    assert note["tier"] == "wide_spread"
    assert not note["text"].startswith("Wide inter-model spread")
    assert "40.45 °C" in note["text"]
    assert "Wide inter-model spread. Wide inter-model spread" not in (
        f"Wide inter-model spread. {note['text']}"
    )


def test_bsh_diagnostic_flags_and_south_asian_peak_heat_season():
    from climate_engine.api.physics.climate_intelligence import resolve_peak_heat_season
    from climate_engine.api.physics.climate_zone import detect_climate_archetype

    zc = detect_climate_archetype(
        mean_temp=28.5, p95_rh=87.0, tx5d=43.2, true_wbt=28.9, koppen_code="BSh"
    )
    flag_txt = " ".join(zc.diagnostic_flags).lower()
    assert "humid/monsoon" not in flag_txt
    assert "semi-arid" in flag_txt
    assert "non-co-occurring" in flag_txt

    assert "Pre-Monsoon" in resolve_peak_heat_season(23.0225, lng=72.5714, koppen_code="BSh")
    assert "JJA" in resolve_peak_heat_season(51.5074, lng=-0.1278, koppen_code="Cfb")
