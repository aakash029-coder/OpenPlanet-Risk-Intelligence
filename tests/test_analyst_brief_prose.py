from climate_engine.api.physics.audit import _build_audit_trail
from climate_engine.services.llm_service import (
    _ANALYST_SYSTEM_PROMPT,
    build_deterministic_analyst_brief,
)


def test_analyst_brief_uses_prose_economic_pathway_labels():
    for koppen, branch, expected_label in (
        ("Cfb", "science_v2_hybrid", "hybrid chronic–acute"),
        ("Cfb", "temperate_acute_shock", "temperate acute-shock"),
        ("BWh", "temperate_acute_shock", "acute-shock"),
    ):
        brief = build_deterministic_analyst_brief({
            "city_name": "Test City",
            "koppen_code": koppen,
            "economic_branch": branch,
        })
        summary = " ".join(brief.values())

        assert expected_label in summary
        assert branch not in summary
        if koppen == "BWh":
            assert "temperate" not in summary.lower()
            assert "modest annual mean temperatures" not in summary.lower()

    assert "Never print raw snake_case internal identifiers" in _ANALYST_SYSTEM_PROMPT
    assert "unmitigated baseline (0% canopy, 0% roof albedo)" in _ANALYST_SYSTEM_PROMPT


def test_analyst_brief_zero_slider_water_warning_and_data_lineage():
    brief = build_deterministic_analyst_brief({
        "city_name": "Cairo",
        "koppen_code": "BWh",
        "water_stress_score": 5.0,
        "water_stress_label": "Extremely High (>80%)",
        "canopy_water_warning": True,
        "max_feasible_canopy_increase_pct": 10.0,
        "canopy_offset": 0,
        "albedo_offset": 0,
    })

    assert "under current intervention caps" not in brief["scope_and_caveats"].lower()
    assert "unmitigated baseline (0% canopy, 0% roof albedo)" in brief["scope_and_caveats"]
    assert "limiting traditional high-irrigation canopy offsets" in brief["constrained_adaptation"]
    assert "limits canopy-driven cooling to 0°C" not in brief["constrained_adaptation"]
    assert ".." not in " ".join(brief.values())
    assert "((" not in " ".join(brief.values())
    for src in ("ERA5-HEAT", "UN WPP", "WHO", "OSM", "Open-Meteo"):
        assert src in brief["scope_and_caveats"]


def test_analyst_brief_active_sliders_update_scope_and_caveats():
    brief = build_deterministic_analyst_brief({
        "city_name": "London",
        "koppen_code": "Cfb",
        "canopy_offset": 15,
        "albedo_offset": 25,
        "cooling_c": 0.45,
        "lives_saved": 42,
        "gdp_saved_formatted": "$3.2M",
    })
    assert "mitigated scenario (+15% canopy, +25% albedo)" in brief["scope_and_caveats"]
    assert "unmitigated baseline" not in brief["scope_and_caveats"]


def test_audit_trail_econ_sum_v_formula_and_t_adapt():
    audit = _build_audit_trail(
        pop=10_000_000,
        death_rate=7.5,
        hw_days=30.0,
        temp_excess=4.0,
        vuln=1.112,
        gdp=500e9,
        mean_temp=27.0,
        tx5d=40.0,
        rh=55.0,
        koppen_code="BSh",
        built_up_pct=45.0,
    )
    assert "V_formula" in audit["mortality"]["variables"]
    econ_vars = audit["economics"]["variables"]
    assert econ_vars["branch"] == "science_v2_hybrid"
    assert "T_adapt" not in econ_vars
    assert abs((econ_vars["baseline_loss_usd"] + econ_vars["shock_loss_usd"]) - audit["economics"]["result"]) <= 2


def test_analyst_brief_uses_grammatical_morphology_and_flood_lists():
    brief = build_deterministic_analyst_brief({
        "city_name": "Test City",
        "lcz_label": "Compact midrise",
        "built_pct": 60,
        "current_tree_canopy_pct": 20,
        "current_surface_albedo": 0.2,
        "dominant_flood_type": "pluvial & riverine & coastal",
        "rx1day_mm": 125,
    })

    assert ", and 0.200 surface albedo" in brief["causal_chain"]
    assert "pluvial, riverine, and coastal flood exposure" in brief["causal_chain"]
    assert "never join flood types with ampersands" in _ANALYST_SYSTEM_PROMPT.lower()


def test_analyst_brief_separates_mitigation_reason_sentence():
    brief = build_deterministic_analyst_brief({
        "city_name": "Test City",
        "mitigation_reason": "Elevated pluvial & riverine & coastal flood risk limits shade.",
    })

    assert ": Elevated pluvial, riverine, and coastal flood risk limits shade. Implementation is bounded by " in brief["constrained_adaptation"]
