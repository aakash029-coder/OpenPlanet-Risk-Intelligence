"""Focused tests for the dynamic mid-century TXx median crossover note."""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from climate_engine.services.climate_cube_store import (
    check_txx_median_crossover,
    evaluate_txx_crossover,
    get_climate_cube_store,
)

_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "climate_engine" / "reporting" / "templates"


def _render_crossover_snippet(note: dict | None) -> str:
    env = Environment(loader=FileSystemLoader(str(_TEMPLATES_DIR)), autoescape=True)
    snippet = (
        "{% if provenance_box.crossover_note %}"
        '<div class="prov-section">'
        "{% if provenance_box.crossover_note.tier == 'wide_spread' %}<strong>Wide inter-model spread.</strong> "
        "{% else %}<strong>Pathway variance note.</strong> {% endif %}"
        "{{ provenance_box.crossover_note.text }}"
        "</div>"
        "{% endif %}"
    )
    html_src = (_TEMPLATES_DIR / "dossier.html").read_text(encoding="utf-8")
    assert "provenance_box.crossover_note" in html_src
    return env.from_string(snippet).render(provenance_box={"crossover_note": note})


@pytest.mark.skipif(
    not get_climate_cube_store().available,
    reason="Offline climate_cube_11k.parquet not present on this runner",
)
def test_ahmedabad_2050_triggers_crossover_note_with_exact_2dec(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    note = check_txx_median_crossover(23.0225, 72.5714, 2050)
    assert note is not None
    assert note["triggered"] is True
    assert note["tier"] == "parity"
    assert note["is_tie"] is False
    assert "44.15 °C" in note["text"]
    assert "44.17 °C" in note["text"]
    assert "Tx5d" in note["text"]
    assert "TXx P90" in note["text"]
    assert ">P95 exceedance days" in note["text"]

    rendered = _render_crossover_snippet(note)
    assert "Pathway variance note." in rendered
    assert "44.15 °C" in rendered
    assert "44.17 °C" in rendered


@pytest.mark.skipif(
    not get_climate_cube_store().available,
    reason="Offline climate_cube_11k.parquet not present on this runner",
)
def test_kathmandu_2050_omits_crossover_note(monkeypatch):
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    note = check_txx_median_crossover(27.7172, 85.3240, 2050)
    assert note is None
    assert _render_crossover_snippet(note) == ""


def test_synthetic_large_inversion_and_non_monotonic_mean_do_not_trigger():
    # -0.5 °C inversion with NO P10–P90 overlap -> must NOT trigger
    big_inv = evaluate_txx_crossover(
        {"txx_p50": 40.5, "txx_p10": 40.4, "txx_p90": 40.6, "mean_p50": 25.0, "tx5d_p50": 38.0, "hw_days": 30.0},
        {"txx_p50": 40.0, "txx_p10": 39.8, "txx_p90": 40.2, "mean_p50": 25.4, "tx5d_p50": 38.4, "hw_days": 35.0},
        year=2050,
    )
    assert big_inv is None

    # Non-monotonic annual mean (SSP5-8.5 <= SSP2-4.5) -> must NOT trigger
    bad_mean = evaluate_txx_crossover(
        {"txx_p50": 44.17, "txx_p90": 44.64, "mean_p50": 28.80, "tx5d_p50": 43.20, "hw_days": 33.4},
        {"txx_p50": 44.15, "txx_p90": 44.94, "mean_p50": 28.80, "tx5d_p50": 43.54, "hw_days": 37.9},
        year=2050,
    )
    assert bad_mean is None

    # Exact 0.00 °C tie -> triggers with tie wording (not "below")
    tie = evaluate_txx_crossover(
        {"txx_p50": 41.00, "txx_p90": 42.00, "mean_p50": 26.00, "tx5d_p50": 39.00, "hw_days": 30.0},
        {"txx_p50": 41.00, "txx_p90": 42.40, "mean_p50": 26.35, "tx5d_p50": 39.25, "hw_days": 34.0},
        year=2050,
    )
    assert tie is not None
    assert tie["is_tie"] is True
    assert "match exactly" in tie["text"]
    assert "below" not in tie["text"]
