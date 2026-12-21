import json

import pytest

from climate_engine.services import llm_service
from climate_engine.services.climate_phenomena import get_local_climate_phenomena


@pytest.mark.parametrize(
    ("city", "lat", "lon", "country_code", "koppen_code", "expected_name"),
    [
        ("Mumbai", 19.076, 72.878, "IN", "Am", "Southwest Monsoon orographic rainfall"),
        ("Kolkata", 22.573, 88.364, "IN", "Cwa", "Kalbaisakhi (Nor'westers)"),
        ("Dhaka", 23.810, 90.413, "BD", "Am", "Kalbaisakhi (Nor'westers)"),
        ("Ahmedabad", 23.023, 72.571, "IN", "BWh", "Loo"),
        ("Delhi", 28.614, 77.209, "IN", "Cwa", "Loo"),
        ("London", 51.507, -0.128, "GB", "Cfb", "Omega-block atmospheric heat domes"),
        ("Los Angeles", 34.052, -118.244, "US", "Csa", "Santa Ana / Diablo offshore Foehn winds"),
    ],
)
def test_city_resolves_to_regional_phenomena(
    city, lat, lon, country_code, koppen_code, expected_name
):
    phenomena = get_local_climate_phenomena(lat, lon, country_code, koppen_code)

    assert 1 <= len(phenomena) <= 2, city
    assert expected_name in {item["name"] for item in phenomena}
    assert all(item["mechanism"].endswith(".") for item in phenomena)


def test_nonregional_city_uses_a_koppen_based_fallback():
    phenomena = get_local_climate_phenomena(-33.9, 151.2, "AU", "Cfa")

    assert len(phenomena) == 1
    assert "Cfa" in phenomena[0]["name"]
    assert phenomena[0]["mechanism"]


def _analyst_payload():
    return llm_service.build_analyst_brief_payload(
        ucdb_id=1234,
        city_name="Mumbai",
        country_name="India",
        lat=19.076,
        lon=72.878,
        country_code="IN",
        koppen_code="Am",
        peak_txx_c=39.2,
        heatwave_days=12,
        attributable_deaths=120,
    )


def test_deterministic_brief_weaves_local_phenomena_into_causal_chain():
    payload = _analyst_payload()

    assert payload["local_phenomena"][0]["name"] == "Southwest Monsoon orographic rainfall"
    brief = llm_service.build_deterministic_analyst_brief(payload)
    assert "Southwest Monsoon orographic rainfall" in brief["causal_chain"]
    assert "Arabian Sea coastal humidity trapping" in brief["causal_chain"]


@pytest.mark.asyncio
async def test_analyst_summary_uses_deterministic_fallback_without_provider_keys(monkeypatch):
    llm_service._ANALYST_BRIEF_CACHE.clear()
    payload = _analyst_payload()
    called = []
    monkeypatch.setattr(llm_service, "_provider_api_key", lambda _name: "")

    async def unexpected_request(*_args):
        called.append(True)
        raise AssertionError("A provider was called without an API key.")

    monkeypatch.setattr(llm_service, "_request_gemini_brief", unexpected_request)
    monkeypatch.setattr(llm_service, "_request_groq_brief", unexpected_request)

    result = await llm_service.generate_strategic_analysis(
        "Mumbai", "SSP2-4.5", "2050", 0, 0, 39.2, 12, 120, 0, brief_payload=payload
    )

    assert result == llm_service.build_deterministic_analyst_brief(payload)
    assert not called


def test_analyst_llm_validator_rejects_unprovided_numbers():
    payload = _analyst_payload()
    response = {
        "executive_thesis": "The scenario adds 99999% risk.",
        "causal_chain": "Local circulation shapes heat.",
        "constrained_adaptation": "Actions remain bounded.",
        "scope_and_caveats": "Results use the supplied scenario.",
    }

    with pytest.raises(ValueError, match="introduced a number"):
        llm_service._validated_analyst_brief(json.dumps(response), payload)


@pytest.mark.asyncio
async def test_analyst_summary_falls_through_failed_providers_and_caches(monkeypatch):
    llm_service._ANALYST_BRIEF_CACHE.clear()
    payload = _analyst_payload()
    payload["canopy_offset"] = 1.04
    payload["albedo_offset"] = 2.04
    nearby_payload = {**payload, "canopy_offset": 1.03, "albedo_offset": 2.03}
    attempted = []
    keys = {"GEMINI_API_KEY": "test-gemini-key", "GROQ_API_KEY": "test-groq-key"}
    monkeypatch.setattr(llm_service, "_provider_api_key", lambda name: keys[name])

    async def fail_gemini(_payload, _api_key):
        attempted.append("gemini")
        raise TimeoutError("simulated Gemini timeout")

    async def fail_groq(_payload, _api_key):
        attempted.append("groq")
        raise RuntimeError("simulated Groq failure")

    monkeypatch.setattr(llm_service, "_request_gemini_brief", fail_gemini)
    monkeypatch.setattr(llm_service, "_request_groq_brief", fail_groq)

    result = await llm_service.generate_strategic_analysis(
        "Mumbai", "SSP2-4.5", "2050", 0, 0, 39.2, 12, 120, 0, brief_payload=payload
    )
    second_result = await llm_service.generate_strategic_analysis(
        "Mumbai", "SSP2-4.5", "2050", 0, 0, 39.2, 12, 120, 0, brief_payload=nearby_payload
    )

    assert attempted == ["gemini", "groq"]
    assert result == second_result
