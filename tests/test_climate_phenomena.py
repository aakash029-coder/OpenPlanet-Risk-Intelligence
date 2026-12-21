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
async def test_analyst_summary_uses_deterministic_fallback_without_provider_keys(
    monkeypatch, caplog
):
    llm_service._ANALYST_BRIEF_CACHE.clear()
    payload = _analyst_payload()
    called = []
    caplog.set_level("INFO", logger="climate_engine.services.llm_service")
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
    assert (
        "[llm_service] Analyst Summary served by provider=deterministic "
        "model=deterministic"
    ) in caplog.text


@pytest.mark.asyncio
async def test_gemini_request_uses_configured_model(monkeypatch):
    from climate_engine.settings import settings

    payload = _analyst_payload()
    captured = {}
    response_text = json.dumps({
        "executive_thesis": "Heat exposure remains material.",
        "causal_chain": "Regional circulation shapes heat.",
        "constrained_adaptation": "Actions remain bounded.",
        "scope_and_caveats": "Results use the supplied scenario.",
    })

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": response_text}]}}]}

    class FakeClient:
        def __init__(self, *, timeout, trust_env):
            captured["timeout"] = timeout
            captured["trust_env"] = trust_env

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, *, headers, json):
            captured.update(url=url, headers=headers, body=json)
            return FakeResponse()

    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-test-flash")
    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)

    await llm_service._request_gemini_brief(payload, "test-gemini-key")

    assert captured["url"].endswith("/models/gemini-test-flash:generateContent")
    assert captured["headers"] == {"x-goog-api-key": "test-gemini-key"}
    assert captured["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert captured["body"]["generationConfig"]["maxOutputTokens"] >= 1200
    assert captured["body"]["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "minimal"
    }
    assert captured["timeout"] == 15.0
    assert captured["trust_env"] is False


@pytest.mark.asyncio
async def test_groq_request_uses_httpx_without_openai_sdk(monkeypatch):
    from climate_engine.settings import settings

    payload = _analyst_payload()
    captured = {}
    response_text = json.dumps({
        "executive_thesis": "Heat exposure remains material.",
        "causal_chain": "Regional circulation shapes heat.",
        "constrained_adaptation": "Actions remain bounded.",
        "scope_and_caveats": "Results use the supplied scenario.",
    })

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": response_text}}]}

    class FakeClient:
        def __init__(self, *, timeout, trust_env):
            captured["timeout"] = timeout
            captured["trust_env"] = trust_env

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, *, headers, json):
            captured.update(url=url, headers=headers, body=json)
            return FakeResponse()

    monkeypatch.setattr(llm_service, "AsyncOpenAI", None)
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)

    await llm_service._request_groq_brief(payload, "test-groq-key")

    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"] == {"Authorization": "Bearer test-groq-key"}
    assert captured["body"]["model"] == "openai/gpt-oss-120b"
    assert captured["body"]["max_tokens"] == 1500
    assert captured["body"]["reasoning_effort"] == "low"
    assert "response_format" not in captured["body"]
    assert captured["timeout"] == 15.0
    assert captured["trust_env"] is False


@pytest.mark.asyncio
async def test_groq_http_errors_log_status_and_redact_keys(monkeypatch, caplog):
    payload = _analyst_payload()
    api_key = "test-groq-secret"

    class ErrorResponse:
        status_code = 404
        text = f'{{"error":"invalid key {api_key} Bearer {api_key}"}}' + ("x" * 250)

        def raise_for_status(self):
            raise RuntimeError("simulated HTTP error")

    class FakeClient:
        def __init__(self, *, timeout, trust_env):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return ErrorResponse()

    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)
    caplog.set_level("WARNING", logger="climate_engine.services.llm_service")

    with pytest.raises(RuntimeError, match="simulated HTTP error"):
        await llm_service._request_groq_brief(payload, api_key)

    error_log = next(record.getMessage() for record in caplog.records if "HTTP 404" in record.getMessage())
    logged_body = error_log.split(": ", 1)[1]
    assert len(logged_body) <= 200
    assert api_key not in error_log


@pytest.mark.asyncio
async def test_analyst_summary_logs_provider_for_fresh_and_cached_results(monkeypatch, caplog):
    from climate_engine.settings import settings

    llm_service._ANALYST_BRIEF_CACHE.clear()
    payload = _analyst_payload()
    caplog.set_level("INFO", logger="climate_engine.services.llm_service")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setattr(
        llm_service,
        "_provider_api_key",
        lambda name: "test-groq-key" if name == "GROQ_API_KEY" else "",
    )

    async def successful_groq(_payload, _api_key):
        return llm_service.build_deterministic_analyst_brief(payload)

    monkeypatch.setattr(llm_service, "_request_groq_brief", successful_groq)

    for _ in range(2):
        await llm_service.generate_strategic_analysis(
            "Mumbai", "SSP2-4.5", "2050", 0, 0, 39.2, 12, 120, 0, brief_payload=payload
        )

    served_log = (
        "[llm_service] Analyst Summary served by provider=groq "
        "model=openai/gpt-oss-120b"
    )
    assert caplog.text.count(served_log) == 2


def test_analyst_llm_validator_rejects_unprovided_numbers():
    payload = _analyst_payload()
    response = {
        "executive_thesis": "The scenario adds 99999% risk.",
        "causal_chain": "Local circulation shapes heat.",
        "constrained_adaptation": "Actions remain bounded.",
        "scope_and_caveats": "Results use the supplied scenario.",
    }

    with pytest.raises(ValueError, match=r"unsupported number\(s\)") as exc:
        llm_service._validated_analyst_brief(json.dumps(response), payload)
    assert "99999" in str(exc.value)


def test_analyst_llm_validator_extracts_fenced_json_and_accepts_benign_rounded_values():
    payload = _analyst_payload()
    payload["built_pct"] = 20.45
    payload["building_height_avg_m"] = 44.78
    payload["total_loss_usd"] = 12_345_678
    payload.pop("total_loss_formatted", None)
    response = {
        "executive_thesis": "By 2050, heat reaches 39 C under SSP2-4.5, with a $12.3M loss.",
        "causal_chain": "The local 95th-percentile threshold remains relevant.",
        "constrained_adaptation": (
            "The built share is 20.5% and average height is 44.8 m; scenario values include "
            "2030, 4.5, 8.5, 5, 6, 100, and 30."
        ),
        "scope_and_caveats": (
            "Provenance includes 0.25, 4.0, 2024, 1995, 2017, 2018, 2019, 2013, 2011, and 1982."
        ),
    }
    raw_text = f"Model response:\n```json\n{json.dumps(response)}\n```\n"

    brief = llm_service._validated_analyst_brief(raw_text, payload)

    assert brief["executive_thesis"] == response["executive_thesis"]
    assert brief["constrained_adaptation"] == response["constrained_adaptation"]


@pytest.mark.asyncio
async def test_provider_value_error_message_is_logged(monkeypatch, caplog):
    llm_service._ANALYST_BRIEF_CACHE.clear()
    payload = _analyst_payload()
    monkeypatch.setattr(
        llm_service,
        "_provider_api_key",
        lambda name: "test-key" if name == "GEMINI_API_KEY" else "",
    )
    caplog.set_level("WARNING", logger="climate_engine.services.llm_service")

    async def invalid_response(_payload, _api_key):
        raise ValueError("No valid JSON object found in provider response.")

    monkeypatch.setattr(llm_service, "_request_gemini_brief", invalid_response)

    await llm_service.generate_strategic_analysis(
        "Mumbai", "SSP2-4.5", "2050", 0, 0, 39.2, 12, 120, 0, brief_payload=payload
    )

    assert (
        "[llm_service] gemini failed (ValueError): "
        "No valid JSON object found in provider response."
    ) in caplog.text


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
