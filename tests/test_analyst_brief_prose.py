from climate_engine.services.llm_service import (
    _ANALYST_SYSTEM_PROMPT,
    build_deterministic_analyst_brief,
)


def test_analyst_brief_uses_prose_economic_pathway_labels():
    for branch, label in (
        ("science_v2_hybrid", "hybrid chronic–acute"),
        ("temperate_acute_shock", "temperate acute-shock"),
    ):
        brief = build_deterministic_analyst_brief({
            "city_name": "Test City",
            "economic_branch": branch,
        })
        summary = " ".join(brief.values())

        assert label in summary
        assert branch not in summary

    assert "Never print raw snake_case internal identifiers" in _ANALYST_SYSTEM_PROMPT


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
