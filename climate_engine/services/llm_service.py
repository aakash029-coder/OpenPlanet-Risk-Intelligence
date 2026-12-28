"""
climate_engine/services/llm_service.py — LLM Analysis Service

Provider-neutral LLM client configured via environment variables:
- LLM_BASE_URL / OPENAI_BASE_URL (defaults to Groq for backward compatibility)
- LLM_API_KEY / GROQ_API_KEY / OPENAI_API_KEY
- LLM_MODEL (defaults to openai/gpt-oss-20b)

Supports OpenAI-compatible APIs including Groq, OpenRouter, Ollama, vLLM, etc.
AI is optional; climate calculations must work without it.
Analyst Summary uses Gemini Flash, then Groq, then deterministic synthesis.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable, Dict, Optional

import httpx

try:
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover
    AsyncOpenAI = None  # type: ignore

from climate_engine.services.climate_phenomena import get_local_climate_phenomena

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Client factory (provider-neutral)
# ─────────────────────────────────────────────────────────────────────────────

def _get_llm_client() -> AsyncOpenAI:
    """Create an OpenAI-compatible async client from env vars."""
    if AsyncOpenAI is None:
        raise ValueError("openai package not installed. Install 'openai' for LLM support.")

    api_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("GROQ_API_KEY")
        or ""
    )
    if not api_key:
        try:
            from climate_engine.settings import settings

            # Try known keys if available
            for attr in ("GROQ_API_KEY", "LLM_API_KEY", "OPENAI_API_KEY"):
                if hasattr(settings, attr):
                    try:
                        val = getattr(settings, attr)
                        if hasattr(val, "get_secret_value"):
                            api_key = val.get_secret_value()
                        elif isinstance(val, str) and val:
                            api_key = val
                        if api_key:
                            break
                    except InvalidOperation:
                        continue
        except Exception:
            pass

    base_url = (
        os.environ.get("LLM_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or os.environ.get("GROQ_BASE_URL")
        or "https://api.groq.com/openai/v1"
    )

    # For local providers like Ollama that may not require a real key
    if not api_key and ("localhost" in base_url or "127.0.0.1" in base_url or ":11434" in base_url):
        api_key = "ollama"

    if not api_key:
        raise ValueError("LLM API key missing from environment variables (set LLM_API_KEY/GROQ_API_KEY/OPENAI_API_KEY).")

    return AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=3.0, max_retries=0)


def _get_default_model() -> str:
    return (
        os.environ.get("LLM_MODEL")
        or os.environ.get("OPENAI_MODEL")
        or os.environ.get("GROQ_MODEL")
        or "openai/gpt-oss-20b"
    )


# Backward compatibility alias
_get_groq_client = _get_llm_client


# ─────────────────────────────────────────────────────────────────────────────
# Shared utilities
# ─────────────────────────────────────────────────────────────────────────────

def _fmt_loss(usd: float) -> str:
    if usd >= 1_000_000_000:
        return f"${usd / 1_000_000_000:.2f}B"
    return f"${usd / 1_000_000:.1f}M"


def _fallback_error(cause: str, effect: str) -> dict:
    """
    Hard fallback returned when the LLM call fails entirely.
    Uses the same 4-key structure as a successful response so the
    frontend never has to handle a shape mismatch.
    """
    return {
        "mortality": (
            f"CAUSE: {cause} "
            f"EFFECT: {effect} "
            "SOLUTION: Check server logs or unset LLM_API_KEY to use deterministic scientific synthesis."
        ),
        "economic": "CAUSE: data not specified EFFECT: data not specified SOLUTION: data not specified",
        "infrastructure": "CAUSE: data not specified EFFECT: data not specified SOLUTION: data not specified",
        "mitigation": "CAUSE: data not specified EFFECT: data not specified SOLUTION: data not specified",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Zero-hallucination system prompt (shared base)
# ─────────────────────────────────────────────────────────────────────────────

_DETERMINISTIC_SYSTEM_CORE = """You are a deterministic climate risk analysis engine. \
You are NOT allowed to generate, assume, infer, or imagine any information beyond \
the exact input provided.

STRICT NON-NEGOTIABLE RULES:
1. USE ONLY the exact numerical values provided in the input. No rounding, no reformatting.
2. DO NOT:
   - add any new numbers not present in the input
   - estimate, approximate, or interpolate any value
   - mention any studies, research papers, or external sources
   - assume geography, elevation, coastal status, or urban design unless explicitly provided
   - assume infrastructure, economy, or demographics unless explicitly provided
   - use any country name — refer ONLY to the city name given
3. If any detail is not explicitly provided in the input, write exactly: "data not specified"
4. DO NOT exaggerate, use dramatic language, or use storytelling.
5. DO NOT contradict the provided data.
6. POINT ESTIMATES ONLY. Never write ranges (e.g. "3,000 – 4,000"). Use the exact figure given.
7. OUTPUT must be strict JSON only. No text, explanation, or markdown outside the JSON object.

TONE:
- Factual, minimal, and causal.
- Focus only on physics and direct impact relationships.
- No narrative. No adjectives beyond what the data requires."""



# ─────────────────────────────────────────────────────────────────────────────
# 1. Analyst Summary Brief (4-section deterministic + LLM parity)
# ─────────────────────────────────────────────────────────────────────────────

_ANALYST_BRIEF_CACHE: OrderedDict[
    tuple, tuple[float, Dict[str, str], str, str]
] = OrderedDict()
_MAX_BRIEF_CACHE = 256
_ANALYST_BRIEF_CACHE_TTL_SECONDS = 86400 * 30  # 30 days (L1 RAM + disk + R2)
_ANALYST_PROVIDER_TIMEOUT_SECONDS = 15.0
PROMPT_VERSION = "v2.0"
_DEFAULT_GEMINI_ANALYST_MODEL = "gemini-3.5-flash-lite"
_DEFAULT_GROQ_ANALYST_MODEL = "openai/gpt-oss-120b"
_NUMBER_PATTERN = re.compile(
    r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?%?(?=(?:[KMBTkmbt]\b)?(?![\w.]))"
)
_SNAKE_CASE_PATTERN = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")

_ANALYST_SYSTEM_PROMPT = """You are a senior climate-economics analyst writing an executive urban heat risk brief.
STRICT RULES:
1. Return a valid JSON object with EXACTLY 4 string keys:
   "executive_thesis", "causal_chain", "constrained_adaptation", "scope_and_caveats".
2. Each section must be 2–3 dense, concrete, publication-grade sentences in crisp authoritative prose (no fluff, no filler, no bullet lists).
3. USE ONLY the exact numbers, metrics, city attributes, constraints, and data sources present in the supplied JSON payload.
4. NEVER invent numbers, percentages, citations, or cooling rates not in the payload. If a metric is null, omit it cleanly rather than guessing.
5. Never print raw snake_case internal identifiers. Render economic_branch using clean prose labels: "science_v2_hybrid" as "hybrid chronic–acute", and "temperate_acute_shock" as "acute-shock" for tropical/arid (A*/B* Köppen) cities or "temperate acute-shock" only for temperate/continental (C*/D* Köppen) cities. Never call arid or tropical cities "temperate" or claim they have modest annual mean temperatures.
6. Format multi-flood lists with an Oxford comma, such as "pluvial, riverine, and coastal"; never join flood types with ampersands.
7. In causal_chain, weave the local_phenomena names and physical mechanisms naturally into the prose.
8. When canopy_offset == 0 and albedo_offset == 0, state "under the unmitigated baseline (0% canopy, 0% roof albedo)"—NEVER say "under current intervention caps".
9. Never say water stress "limits canopy-driven cooling to 0°C"; frame water stress as "limiting traditional high-irrigation canopy offsets" and keep active slider offset separate from the feasible xeriscape cap.
10. Output strict JSON only—no markdown fences or extra commentary."""


_BRANCH_LABELS: Dict[str, str] = {
    "science_v2_hybrid": "hybrid chronic–acute",
    "temperate_acute_shock": "temperate acute-shock",
    "cool_anomaly_floor": "cool-anomaly disruption floor",
}


def _resolve_branch_label(branch: str, koppen_code: Optional[str]) -> str:
    if branch == "temperate_acute_shock":
        grp = str(koppen_code or "").strip().upper()[:1]
        return "acute-shock" if grp in ("A", "B") else "temperate acute-shock"
    return _BRANCH_LABELS.get(branch, branch.replace("_", " "))


def _clean_prose_text(text: str) -> str:
    cleaned = re.sub(r"\.\.+", ".", text)
    cleaned = re.sub(r"\(([^()]*)\(([^()]*)\)([^()]*)\)", r"(\1\2\3)", cleaned)
    return cleaned.strip()


def _join_prose(items: list[str]) -> str:
    cleaned_items = [item.strip().rstrip(".") for item in items if item and item.strip()]
    if not cleaned_items:
        return ""
    if len(cleaned_items) == 1:
        return cleaned_items[0]
    if len(cleaned_items) == 2:
        return f"{cleaned_items[0]} and {cleaned_items[1]}"
    return f"{', '.join(cleaned_items[:-1])}, and {cleaned_items[-1]}"


def _fmt_compact_pop(pop: float | int) -> str:
    val = float(pop)
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{round(val / 1_000):,}K"
    return f"{int(round(val)):,}"


def _format_flood_types(raw: str) -> str:
    parts = [
        part.strip().lower()
        for part in re.split(r"\s*(?:&|/|,|\band\b)\s*", raw, flags=re.IGNORECASE)
        if part.strip()
    ]
    return _join_prose(parts) or raw.lower()


_FLOOD_LIST_PATTERN = re.compile(
    r"\b(?:pluvial|riverine|coastal)(?:(?:\s*(?:&|/|,)\s*|\s+and\s+)"
    r"(?:pluvial|riverine|coastal))+\b",
    re.IGNORECASE,
)


def _format_flood_mentions(text: str) -> str:
    return _FLOOD_LIST_PATTERN.sub(lambda match: _format_flood_types(match.group()), text)


def build_analyst_brief_payload(
    *,
    ucdb_id: Optional[int] = None,
    city_name: str,
    country_name: str = "",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    country_code: Optional[str] = None,
    pop_2025: float = 0,
    pop_density_per_km2: Optional[float] = None,
    koppen_code: Optional[str] = None,
    koppen_label: Optional[str] = None,
    lcz_label: Optional[str] = None,
    built_pct: Optional[float] = None,
    building_height_avg_m: Optional[float] = None,
    current_tree_canopy_pct: Optional[float] = None,
    current_surface_albedo: Optional[float] = None,
    water_stress_score: Optional[float] = None,
    water_stress_label: Optional[str] = None,
    drought_risk_score: Optional[float] = None,
    dominant_flood_type: Optional[str] = None,
    rx1day_mm: Optional[float] = None,
    ssp: str = "SSP2-4.5",
    year: str | int = "2050",
    peak_txx_c: float = 0.0,
    heatwave_days: int = 0,
    attributable_deaths: int = 0,
    total_loss_usd: float = 0.0,
    total_pct_gdp: float = 0.0,
    economic_branch: str = "science_v2_hybrid",
    mitigation_primary_action: Optional[str] = None,
    mitigation_secondary_action: Optional[str] = None,
    mitigation_reason: Optional[str] = None,
    max_feasible_canopy_increase_pct: Optional[float] = None,
    paintable_roof_fraction_cap: Optional[float] = None,
    canopy_water_warning: Optional[bool] = None,
    canopy_max_c: Optional[float] = None,
    albedo_max_c: Optional[float] = None,
    canopy_offset: int = 0,
    albedo_offset: int = 0,
    cooling_c: float = 0.0,
    lives_saved: int = 0,
    gdp_saved: float = 0.0,
) -> Dict[str, Any]:
    """Assemble verified live metrics for the active city Analyst Summary brief."""
    return {
        "ucdb_id": ucdb_id,
        "city_name": city_name,
        "country_name": country_name,
        "local_phenomena": get_local_climate_phenomena(lat, lon, country_code, koppen_code),
        "pop_2025": round(float(pop_2025)) if pop_2025 else 0,
        "pop_density_per_km2": round(float(pop_density_per_km2)) if pop_density_per_km2 is not None else None,
        "koppen_code": koppen_code,
        "koppen_label": koppen_label,
        "lcz_label": lcz_label,
        "built_pct": round(float(built_pct), 1) if built_pct is not None else None,
        "building_height_avg_m": round(float(building_height_avg_m), 1) if building_height_avg_m is not None else None,
        "current_tree_canopy_pct": round(float(current_tree_canopy_pct), 1) if current_tree_canopy_pct is not None else None,
        "current_surface_albedo": round(float(current_surface_albedo), 3) if current_surface_albedo is not None else None,
        "water_stress_score": round(float(water_stress_score), 2) if water_stress_score is not None else None,
        "water_stress_label": water_stress_label,
        "drought_risk_score": round(float(drought_risk_score), 2) if drought_risk_score is not None else None,
        "dominant_flood_type": dominant_flood_type,
        "rx1day_mm": round(float(rx1day_mm), 1) if rx1day_mm is not None else None,
        "ssp": str(ssp),
        "year": str(year),
        "peak_txx_c": round(float(peak_txx_c), 1),
        "heatwave_days": int(heatwave_days),
        "attributable_deaths": int(attributable_deaths),
        "total_loss_usd": round(float(total_loss_usd)),
        "total_loss_formatted": _fmt_loss(float(total_loss_usd)),
        "total_pct_gdp": round(float(total_pct_gdp), 2),
        "economic_branch": economic_branch,
        "mitigation_primary_action": mitigation_primary_action,
        "mitigation_secondary_action": mitigation_secondary_action,
        "mitigation_reason": mitigation_reason,
        "max_feasible_canopy_increase_pct": round(float(max_feasible_canopy_increase_pct), 1) if max_feasible_canopy_increase_pct is not None else None,
        "paintable_roof_fraction_cap": round(float(paintable_roof_fraction_cap), 2) if paintable_roof_fraction_cap is not None else None,
        "canopy_water_warning": (bool(canopy_water_warning) if canopy_water_warning is not None else None),
        "canopy_max_c": round(float(canopy_max_c), 2) if canopy_max_c is not None else None,
        "albedo_max_c": round(float(albedo_max_c), 2) if albedo_max_c is not None else None,
        "canopy_offset": int(canopy_offset),
        "albedo_offset": int(albedo_offset),
        "cooling_c": round(float(cooling_c), 2),
        "lives_saved": int(lives_saved),
        "gdp_saved": round(float(gdp_saved)),
        "gdp_saved_formatted": _fmt_loss(float(gdp_saved)) if gdp_saved > 0 else "$0.0M",
    }


def _attach_legacy_aliases(brief: Dict[str, str]) -> Dict[str, str]:
    """Attach legacy keys so existing PDF/consumers keep working seamlessly."""
    return {
        **brief,
        "mortality": brief["executive_thesis"],
        "economic": brief["causal_chain"],
        "infrastructure": brief["constrained_adaptation"],
        "mitigation": brief["scope_and_caveats"],
    }


def _provider_api_key(setting_name: str) -> str:
    key = os.environ.get(setting_name, "").strip()
    if key:
        return key
    try:
        from climate_engine.settings import settings

        value = getattr(settings, setting_name, "")
        if hasattr(value, "get_secret_value"):
            return value.get_secret_value()
        return value.strip() if isinstance(value, str) else ""
    except Exception as exc:
        logger.debug("[llm_service] Could not load %s from settings (%s).", setting_name, type(exc).__name__)
        return ""


def _numeric_values(text: str) -> set[Decimal]:
    values = set()
    for match in _NUMBER_PATTERN.finditer(text):
        try:
            values.add(Decimal(match.group().replace(",", "").rstrip("%")))
        except Exception:
            continue
    return values


def _extract_json_object(raw_text: str) -> str:
    cleaned = re.sub(r"```(?:\s*json)?", "", raw_text, flags=re.IGNORECASE).strip()
    decoder = json.JSONDecoder()
    for start, char in enumerate(cleaned):
        if char != "{":
            continue
        try:
            parsed, end = decoder.raw_decode(cleaned[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return cleaned[start : start + end]
    raise ValueError("No valid JSON object found in provider response.")


def _allowed_analyst_numbers(payload: Dict[str, Any]) -> set[Decimal]:
    deterministic_brief = build_deterministic_analyst_brief(payload)
    rendered_sections = (
        "executive_thesis",
        "causal_chain",
        "constrained_adaptation",
        "scope_and_caveats",
    )
    allowed = (
        _numeric_values(json.dumps(payload, ensure_ascii=False))
        | _numeric_values("\n".join(deterministic_brief[key] for key in rendered_sections))
        | _numeric_values(_ANALYST_SYSTEM_PROMPT)
        | {
            Decimal("0.25"),
            Decimal("4.0"),
            Decimal("95"),
            Decimal("2050"),
            Decimal("2030"),
            Decimal("4.5"),
            Decimal("8.5"),
            Decimal("5"),
            Decimal("6"),
            Decimal("100"),
            Decimal("30"),
            Decimal("2025"),
            Decimal("2024"),
            Decimal("2022"),
            Decimal("2020"),
            Decimal("2015"),
            Decimal("1995"),
            Decimal("1990"),
            Decimal("1973"),
            Decimal("1970"),
            Decimal("2017"),
            Decimal("2018"),
            Decimal("2019"),
            Decimal("2013"),
            Decimal("2011"),
            Decimal("1982"),
        }
    )
    # Include scaled display variants ($T, $B, $M, $K rounded to 0–3 decimals) so truthful
    # summaries like "$3.83B" for "$3,825,232,667" pass strict hallucination checks.
    scaled_extras: set[Decimal] = set()
    for value in tuple(allowed):
        abs_v = abs(value)
        if abs_v >= Decimal("1000"):
            for divisor in (Decimal("1000"), Decimal("1000000"), Decimal("1000000000"), Decimal("1000000000000")):
                if abs_v >= divisor:
                    scaled = value / divisor
                    for dp in range(4):
                        q = Decimal(1).scaleb(-dp)
                        try:
                            scaled_extras.add(scaled.quantize(q, rounding=ROUND_HALF_UP))
                        except InvalidOperation:
                            continue
    allowed |= scaled_extras
    for value in tuple(allowed):
        for decimal_places in range(4):
            quantum = Decimal(1).scaleb(-decimal_places)
            try:
                allowed.add(value.quantize(quantum, rounding=ROUND_HALF_UP))
            except InvalidOperation:
                continue
    return allowed


def _validated_analyst_brief(raw_text: str, payload: Dict[str, Any]) -> Dict[str, str]:
    parsed = json.loads(_extract_json_object(raw_text))
    required_keys = {
        "executive_thesis",
        "causal_chain",
        "constrained_adaptation",
        "scope_and_caveats",
    }
    if not isinstance(parsed, dict) or set(parsed) != required_keys:
        raise ValueError("LLM response did not contain exactly the required brief sections.")

    values = [parsed[key].strip() for key in required_keys if isinstance(parsed[key], str)]
    if len(values) != len(required_keys) or any(not value for value in values):
        raise ValueError("LLM response contained missing or non-string brief sections.")
    if any(_SNAKE_CASE_PATTERN.search(value) for value in values):
        raise ValueError("LLM response contained an internal snake_case identifier.")

    allowed_numbers = _allowed_analyst_numbers(payload)
    response_numbers = set().union(*(_numeric_values(value) for value in values))
    unsupported = {
        number
        for number in response_numbers
        if not any(
            number == allowed
            or (
                allowed != allowed.to_integral_value()
                and abs(number - allowed) <= Decimal("0.15")
            )
            for allowed in allowed_numbers
        )
    }
    if unsupported:
        raise ValueError(
            f"LLM response introduced unsupported number(s): {sorted(unsupported)[:5]}"
        )

    return _attach_legacy_aliases({
        key: _clean_prose_text(_format_flood_mentions(parsed[key].strip()))
        for key in required_keys
    })


def _raise_for_provider_response(
    response: httpx.Response,
    provider_name: str,
    api_key: str,
) -> None:
    if response.status_code != 200:
        error_body = response.text.replace(api_key, "[redacted]")
        error_body = re.sub(
            r"(?i)\bBearer\s+[^\s\"']+",
            "Bearer [redacted]",
            error_body,
        )
        logger.warning(
            "[llm_service] %s Analyst Summary HTTP %d: %s",
            provider_name,
            response.status_code,
            error_body[:200],
        )
        response.raise_for_status()


def _configured_gemini_model() -> str:
    from climate_engine.settings import settings

    return settings.GEMINI_MODEL or _DEFAULT_GEMINI_ANALYST_MODEL


def _configured_groq_model() -> str:
    from climate_engine.settings import settings

    return settings.GROQ_MODEL or _DEFAULT_GROQ_ANALYST_MODEL


async def _request_gemini_brief(payload: Dict[str, Any], api_key: str) -> Dict[str, str]:
    model_name = _configured_gemini_model()
    request_body = {
        "systemInstruction": {"parts": [{"text": _ANALYST_SYSTEM_PROMPT}]},
        "contents": [{
            "role": "user",
            "parts": [{"text": json.dumps(payload, ensure_ascii=False)}],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.15,
            "maxOutputTokens": 1500,
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
    }
    async with httpx.AsyncClient(timeout=_ANALYST_PROVIDER_TIMEOUT_SECONDS, trust_env=False) as client:
        response = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
            headers={"x-goog-api-key": api_key},
            json=request_body,
        )
    _raise_for_provider_response(response, "Gemini", api_key)
    response_body = response.json()
    raw_text = response_body["candidates"][0]["content"]["parts"][0]["text"].strip()
    return _validated_analyst_brief(raw_text, payload)


async def _request_groq_brief(payload: Dict[str, Any], api_key: str) -> Dict[str, str]:
    request_body = {
        "model": _configured_groq_model(),
        "messages": [
            {"role": "system", "content": _ANALYST_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        "temperature": 0.15,
        "max_tokens": 1500,
        "reasoning_effort": "low",
    }
    async with httpx.AsyncClient(timeout=_ANALYST_PROVIDER_TIMEOUT_SECONDS, trust_env=False) as client:
        response = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=request_body,
        )
    _raise_for_provider_response(response, "Groq", api_key)
    response_body = response.json()
    raw_text = response_body["choices"][0]["message"]["content"].strip()
    return _validated_analyst_brief(raw_text, payload)


def _cached_analyst_brief(
    cache_key: tuple,
) -> Optional[tuple[Dict[str, str], str, str]]:
    cached = _ANALYST_BRIEF_CACHE.get(cache_key)
    if cached is None:
        return None
    expires_at, brief, provider_name, model_name = cached
    if expires_at <= time.monotonic():
        del _ANALYST_BRIEF_CACHE[cache_key]
        return None
    _ANALYST_BRIEF_CACHE.move_to_end(cache_key)
    return brief, provider_name, model_name


def _store_analyst_brief(
    cache_key: tuple,
    brief: Dict[str, str],
    provider_name: str,
    model_name: str,
) -> None:
    now = time.monotonic()
    for key, (expires_at, _, _, _) in list(_ANALYST_BRIEF_CACHE.items()):
        if expires_at <= now:
            del _ANALYST_BRIEF_CACHE[key]
    _ANALYST_BRIEF_CACHE[cache_key] = (
        now + _ANALYST_BRIEF_CACHE_TTL_SECONDS,
        brief,
        provider_name,
        model_name,
    )
    _ANALYST_BRIEF_CACHE.move_to_end(cache_key)
    while len(_ANALYST_BRIEF_CACHE) > _MAX_BRIEF_CACHE:
        _ANALYST_BRIEF_CACHE.popitem(last=False)


def build_deterministic_analyst_brief(payload: Dict[str, Any]) -> Dict[str, str]:
    """Build a publication-grade 4-section Analyst Summary brief without an LLM."""
    city = payload.get("city_name") or "Target City"
    country = payload.get("country_name")
    place = f"{city}, {country}" if country and country.lower() not in city.lower() else city
    ssp = payload.get("ssp", "SSP2-4.5")
    year = payload.get("year", "2050")
    txx = payload.get("peak_txx_c", 0.0)
    hw = payload.get("heatwave_days", 0)
    deaths = payload.get("attributable_deaths", 0)
    loss_str = payload.get("total_loss_formatted") or _fmt_loss(float(payload.get("total_loss_usd", 0.0)))
    pct_gdp = payload.get("total_pct_gdp", 0.0)
    branch = str(payload.get("economic_branch") or "science_v2_hybrid")
    kop_code = payload.get("koppen_code")
    kop_grp = str(kop_code or "").strip().upper()[:1]
    branch_label = _resolve_branch_label(branch, kop_code)

    if branch == "temperate_acute_shock":
        if kop_grp in ("A", "B"):
            mech_phrase = (
                f"under the {branch_label} pathway, where acute extreme-heat spikes disrupt grid load, "
                "hospital capacity, and unadapted urban infrastructure"
            )
        else:
            mech_phrase = (
                f"under the {branch_label} pathway, where acute heat-dome spikes disrupt grid load, "
                "hospital capacity, and unacclimatized indoor environments despite modest annual mean temperatures"
            )
    elif branch == "cool_anomaly_floor":
        mech_phrase = (
            f"under the {branch_label} pathway, capturing localized P95 heatwave disruption "
            "in high-altitude or cool-climate urban systems"
        )
    else:
        mech_phrase = (
            f"under the {branch_label} pathway, combining chronic Burke macroeconomic drag with "
            "acute Dunne–Kjellstrom WBGT labor productivity losses attenuated by income-linked AC adoption"
        )

    pop_val = payload.get("pop_2025") or 0
    pop_str = f"across {_fmt_compact_pop(pop_val)} residents " if pop_val > 0 else ""
    exec_thesis = (
        f"Under {ssp} at {year}, {place} faces a projected annual peak temperature (Peak TXx) of {txx}°C "
        f"and {hw} extreme-heat days/yr above the local 95th-percentile threshold. "
        f"Acute thermal exposure {pop_str}drives an estimated {deaths:,} heat-attributable deaths/yr and "
        f"{loss_str}/yr in direct economic output loss ({pct_gdp:.2f}% of city GDP) {mech_phrase}."
    )

    morph_bits = []
    if payload.get("lcz_label"):
        morph_bits.append(f"{payload['lcz_label']} morphology")
    if payload.get("built_pct") is not None:
        morph_bits.append(f"{payload['built_pct']:.1f}% impervious built surface")
    if payload.get("building_height_avg_m") is not None:
        morph_bits.append(f"{payload['building_height_avg_m']:.1f} m mean building height")
    if payload.get("current_tree_canopy_pct") is not None:
        morph_bits.append(f"{payload['current_tree_canopy_pct']:.1f}% baseline tree canopy")
    if payload.get("current_surface_albedo") is not None:
        morph_bits.append(f"{payload['current_surface_albedo']:.3f} surface albedo")
    morph_clause = _join_prose(morph_bits) if morph_bits else "dense urban surface geometry"

    hydro_bits = []
    if payload.get("koppen_label") and payload.get("koppen_code"):
        hydro_bits.append(f"{payload['koppen_label']} ({payload['koppen_code']}) climate regime")
    elif payload.get("koppen_code"):
        hydro_bits.append(f"{payload['koppen_code']} climate regime")
    if payload.get("water_stress_score") is not None:
        raw_ws_lbl = str(payload.get("water_stress_label") or "").strip()
        clean_ws_lbl = raw_ws_lbl.replace("(", "").replace(")", "").strip()
        ws_lbl = f" ({clean_ws_lbl})" if clean_ws_lbl else ""
        hydro_bits.append(f"baseline water stress of {payload['water_stress_score']:.1f}/5{ws_lbl}")
    elif payload.get("ucdb_id") is not None:
        hydro_bits.append("baseline water stress unknown (no Aqueduct 4.0 coverage)")
    if payload.get("dominant_flood_type") and payload.get("rx1day_mm") is not None:
        flood_prose = _format_flood_types(str(payload["dominant_flood_type"]))
        unreg_note = (
            ", unregulated Aqueduct 4.0 baseline (excludes local dam/levee control)"
            if "riverine" in flood_prose.lower()
            else ""
        )
        hydro_bits.append(
            f"dominant {flood_prose} flood exposure (Rx1day (annual max 1-day rainfall) {payload['rx1day_mm']:.0f} mm{unreg_note})"
        )
    hydro_clause = " and ".join(hydro_bits) if hydro_bits else "regional hydro-climatic forcing"

    local_phenomena = payload.get("local_phenomena")
    if not isinstance(local_phenomena, list) or not local_phenomena:
        local_phenomena = get_local_climate_phenomena(
            None, None, None, payload.get("koppen_code")
        )
    def _lc_mech(m: str) -> str:
        s = m.strip()
        if len(s) >= 2 and s[0].isupper() and s[1].islower():
            return s[0].lower() + s[1:]
        return s

    phenomena_bits = [
        f"{item['name']}—{_lc_mech(item['mechanism'])}"
        for item in local_phenomena
        if isinstance(item, dict) and item.get("name") and item.get("mechanism")
    ]
    if not phenomena_bits:
        phenomena_bits = [
            f"{item['name']}—{_lc_mech(item['mechanism'])}"
            for item in get_local_climate_phenomena(
                None, None, None, payload.get("koppen_code")
            )
        ]
    phenomena_clause = _join_prose(phenomena_bits)

    causal_chain = (
        f"Urban thermal amplification in {city} is governed by {morph_clause}, which elevates daytime sensible "
        f"heat storage and slows nocturnal cooling within a {hydro_clause}. "
        f"Regional forcing includes {phenomena_clause}. When multi-day >P95 heatwaves coincide with elevated humidity and peak grid demand, rising shaded WBGT "
        f"compresses outdoor and industrial work capacity while compounding cardiovascular mortality among older and medically vulnerable cohorts."
    )

    primary_act = payload.get("mitigation_primary_action") or "High-Albedo Cool Roofs & Targeted Shade"
    secondary_act = payload.get("mitigation_secondary_action") or "Heat-Health Early Warning Systems"
    reason = str(payload.get("mitigation_reason") or (
        "reflective surfaces and targeted vegetative shade reduce peak radiative load where urban geometry permits"
    ))
    reason = _format_flood_mentions(reason)
    cap_parts = []
    if payload.get("max_feasible_canopy_increase_pct") is not None:
        cap_parts.append(f"a feasible canopy expansion cap of +{payload['max_feasible_canopy_increase_pct']:.0f}%")
    if payload.get("paintable_roof_fraction_cap") is not None:
        roof_pct = round(float(payload["paintable_roof_fraction_cap"]) * 100.0)
        cap_parts.append(f"a paintable roof albedo cap of +{roof_pct}%")
    caps_clause = " and ".join(cap_parts) if cap_parts else "city-specific land-cover limits"

    c_off = payload.get("canopy_offset", 0)
    a_off = payload.get("albedo_offset", 0)
    canopy_cap_val = payload.get("max_feasible_canopy_increase_pct")
    cap_str = f"+{canopy_cap_val:.0f}%" if canopy_cap_val is not None else "city-feasible"

    water_clause = (
        f" Because water stress reaches >=3.0/5, mass irrigation-dependent tree planting faces acute hydrological "
        f"trade-offs, limiting traditional high-irrigation canopy offsets and prioritizing drought-tolerant species "
        f"and cool roofs (active canopy slider +{c_off}%; feasible xeriscape cap {cap_str})."
        if payload.get("canopy_water_warning") is True
        else (
            f" Aqueduct 4.0 water-stress coverage is unavailable for this coordinate; local irrigation feasibility "
            f"should be verified before mass tree planting (active canopy slider +{c_off}%; open-land cap {cap_str})."
            if payload.get("water_stress_score") is None and payload.get("ucdb_id") is not None
            else ""
        )
    )

    canopy_max_c = payload.get("canopy_max_c")
    albedo_max_c = payload.get("albedo_max_c")
    sens_bits = []
    if canopy_max_c is not None:
        sens_bits.append(f"biome canopy ceiling of {canopy_max_c:.2f}°C")
    if albedo_max_c is not None:
        sens_bits.append(f"albedo ceiling of {albedo_max_c:.2f}°C")
    if (c_off > 0 or a_off > 0) and canopy_max_c is not None and albedo_max_c is not None:
        c_est = (c_off / 100.0) * float(canopy_max_c)
        a_est = (a_off / 100.0) * float(albedo_max_c)
        sens_clause = (
            f" City-scale cooling scales linearly with slider share of the biome ceiling: "
            f"+{c_off}% of {canopy_max_c:.2f}°C ≈ {c_est:.2f}°C canopy + "
            f"+{a_off}% of {albedo_max_c:.2f}°C ≈ {a_est:.2f}°C albedo."
        )
    elif sens_bits:
        sens_clause = (
            f" City-scale area-averaged cooling sensitivity scales linearly with slider share against a {' and '.join(sens_bits)}."
        )
    else:
        sens_clause = ""

    sim_clause = ""
    if c_off > 0 or a_off > 0:
        sim_clause = (
            f" Active simulation (+{c_off}% canopy, +{a_off}% albedo) yields {payload.get('cooling_c', 0.0):.2f}°C "
            f"area-averaged cooling, preventing ~{payload.get('lives_saved', 0):,} deaths/yr and saving {payload.get('gdp_saved_formatted', '$0.0M')}/yr."
        )

    reason_clean = reason.strip().rstrip(".") + "."
    constrained_adapt = (
        f"Priority interventions pair {primary_act} with {secondary_act}: {reason_clean} "
        f"Implementation is bounded by {caps_clause}.{water_clause}{sens_clause}{sim_clause}"
    )

    state_label = (
        f"mitigated scenario (+{c_off}% canopy, +{a_off}% albedo)"
        if (c_off > 0 or a_off > 0)
        else "unmitigated baseline (0% canopy, 0% roof albedo)"
    )
    scope_prefix = (
        f"Baseline figures above represent unmitigated {year} forcing; the active mitigated scenario "
        f"(+{c_off}% canopy, +{a_off}% albedo) is reflected in the impact cards below."
        if (c_off > 0 or a_off > 0)
        else f"Figures represent the {state_label} under {ssp} at {year};"
    )
    scope_caveats = (
        f"{scope_prefix} {'E' if (c_off > 0 or a_off > 0) else 'e'}conomic totals combine reduced-form macroeconomic "
        f"drag with acute shaded-WBGT labor and grid/infrastructure-stress proxies (excluding insured physical asset "
        f"damage, supply-chain cascades, VSL mortality valuation, and public healthcare outlays). "
        f"Cooling offsets are city-scale area-averaged estimates rather than localized street-level shade or land-surface temperature (LST). "
        f"Data lineage: EC JRC GHS-UCDB R2024A, Copernicus ERA5 & ERA5-HEAT, NEX-GDDP-CMIP6 v2.0 offline cube (Open-Meteo HighResMIP fallback), "
        f"WRI Aqueduct 4.0, OpenStreetMap (OSM), UN WPP 2022, WHO, and World Bank."
    )

    return _attach_legacy_aliases({
        "executive_thesis": _clean_prose_text(exec_thesis),
        "causal_chain": _clean_prose_text(causal_chain),
        "constrained_adaptation": _clean_prose_text(constrained_adapt),
        "scope_and_caveats": _clean_prose_text(scope_caveats),
    })


def _analyst_brief_cache_key(payload: Dict[str, Any], city: str, ssp: str, year: str, canopy: int, coolRoof: int) -> tuple:
    import hashlib

    ucdb_id = payload.get("ucdb_id")
    cache_location = (
        str(ucdb_id)
        if ucdb_id is not None
        else f"city:{str(payload.get('city_name', city)).casefold()}"
    )
    metrics_sig_src = json.dumps(
        {
            "txx": round(float(payload.get("peak_txx_c", 0.0)), 1),
            "hw": int(round(float(payload.get("heatwave_days", 0)))),
            "deaths": int(round(float(payload.get("attributable_deaths", 0)))),
            "loss": round(float(payload.get("total_loss_usd", 0.0)) / 1e6, 2),
        },
        sort_keys=True,
    )
    metrics_hash = hashlib.sha256(metrics_sig_src.encode("utf-8")).hexdigest()[:12]
    return (
        PROMPT_VERSION,
        cache_location,
        str(payload.get("ssp", ssp)),
        str(payload.get("year", year)),
        round(float(payload.get("canopy_offset", canopy)), 1),
        round(float(payload.get("albedo_offset", coolRoof)), 1),
        metrics_hash,
    )


def _analyst_brief_storage_key(cache_key: tuple) -> str:
    import hashlib

    digest = hashlib.sha256("|".join(str(x) for x in cache_key).encode("utf-8")).hexdigest()[:24]
    return f"analyst_brief_{PROMPT_VERSION}_{digest}"


async def generate_strategic_analysis(
    city: str,
    ssp: str,
    year: str,
    canopy: int,
    coolRoof: int,
    calc_temp: float,
    calc_heatwaves: int,
    calc_deaths: int,
    calc_loss_usd: float,
    brief_payload: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Generate a 4-section Analyst Summary brief using the verified live payload.
    Checks L1 RAM -> local disk -> Cloudflare R2 (30-day TTL), then Gemini -> Groq
    -> deterministic builder. Persists ONLY successful LLM outputs (never fallback).
    """
    from climate_engine.services.disk_cache import disk_get, disk_set
    from climate_engine.services.r2_cache import r2_get_json, r2_schedule_put

    payload = brief_payload or build_analyst_brief_payload(
        city_name=city,
        ssp=ssp,
        year=year,
        canopy_offset=canopy,
        albedo_offset=coolRoof,
        peak_txx_c=calc_temp,
        heatwave_days=calc_heatwaves,
        attributable_deaths=calc_deaths,
        total_loss_usd=calc_loss_usd,
    )

    cache_key = _analyst_brief_cache_key(payload, city, ssp, year, canopy, coolRoof)
    disk_key = _analyst_brief_storage_key(cache_key)
    r2_key = f"cache/analyst_brief_v2/{PROMPT_VERSION}/{disk_key}.json.gz"

    cached = _cached_analyst_brief(cache_key)
    if cached is not None:
        brief, provider_name, model_name = cached
        logger.info(
            "[llm_service] Analyst Summary served by provider=%s model=%s",
            provider_name,
            model_name,
        )
        return brief

    on_disk = disk_get(disk_key, ttl=_ANALYST_BRIEF_CACHE_TTL_SECONDS)
    if isinstance(on_disk, dict) and isinstance(on_disk.get("brief"), dict) and on_disk.get("provider") in ("gemini", "groq"):
        brief, prov, model = on_disk["brief"], str(on_disk["provider"]), str(on_disk.get("model") or "")
        _store_analyst_brief(cache_key, brief, prov, model)
        logger.info(
            "[llm_service] Analyst Summary served by provider=%s model=%s",
            prov,
            model,
        )
        return brief

    from_r2 = await r2_get_json(r2_key)
    if isinstance(from_r2, dict) and isinstance(from_r2.get("brief"), dict) and from_r2.get("provider") in ("gemini", "groq"):
        brief, prov, model = from_r2["brief"], str(from_r2["provider"]), str(from_r2.get("model") or "")
        _store_analyst_brief(cache_key, brief, prov, model)
        disk_set(disk_key, {"brief": brief, "provider": prov, "model": model})
        logger.info(
            "[llm_service] Analyst Summary served by provider=%s model=%s",
            prov,
            model,
        )
        return brief

    providers: tuple[
        tuple[str, str, Callable[[Dict[str, Any], str], Any], Callable[[], str]],
        ...,
    ] = (
        ("gemini", "GEMINI_API_KEY", _request_gemini_brief, _configured_gemini_model),
        ("groq", "GROQ_API_KEY", _request_groq_brief, _configured_groq_model),
    )
    for provider_name, setting_name, request, model_getter in providers:
        api_key = _provider_api_key(setting_name)
        if not api_key:
            continue
        try:
            model_name = model_getter()
            result = await asyncio.wait_for(
                request(payload, api_key),
                timeout=_ANALYST_PROVIDER_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.warning(
                "[llm_service] %s failed (%s): %s",
                provider_name,
                type(exc).__name__,
                str(exc)[:200],
            )
            continue
        _store_analyst_brief(cache_key, result, provider_name, model_name)
        record = {"brief": result, "provider": provider_name, "model": model_name}
        disk_set(disk_key, record)
        r2_schedule_put(r2_key, record)
        logger.info(
            "[llm_service] Analyst Summary served by provider=%s model=%s",
            provider_name,
            model_name,
        )
        return result

    deterministic = build_deterministic_analyst_brief(payload)
    # Cache deterministic fallback in L1 RAM only — NEVER persist fallback prose to disk or R2.
    _store_analyst_brief(cache_key, deterministic, "deterministic", "deterministic")
    logger.info(
        "[llm_service] Analyst Summary served by provider=%s model=%s",
        "deterministic",
        "deterministic",
    )
    return deterministic

# ─────────────────────────────────────────────────────────────────────────────
# 2. Research narrative (single paragraph, plain text)
# ─────────────────────────────────────────────────────────────────────────────

def generate_deterministic_research_narrative(
    city_name: str,
    metrics: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Zero-hallucination deterministic research narrative synthesized directly
    from peer-reviewed empirical metrics (ERA5 + CMIP6 + World Bank).
    Ensures publication-grade scientific output even when no LLM API key is configured.
    """
    m = metrics or {}
    temp = m.get("temp") or "elevated baseline levels"
    elevation = m.get("elevation") or "0m"
    heatwave = m.get("heatwave") or "extended intervals"
    loss = m.get("loss") or "material economic output"

    temp_label = (
        "annual peak temperatures (Peak TXx)"
        if "|" in str(temp)
        else "peak 5-day maximum temperatures"
    )
    return (
        f"Under projected climate forcing, {city_name} exhibits acute thermal exposure with {temp_label} "
        f"reaching {temp} across {heatwave} of annual heat-stress conditions. Situated at an elevation of {elevation}, the local "
        f"geological and topographical profile compounds urban heat accumulation, driving estimated economic disruption of {loss} "
        f"via labor productivity suppression and infrastructure stress. Coordinated urban canopy expansion and surface albedo mitigation "
        f"remain critical interventions to attenuate localized microclimate amplification."
    )


def _deterministic_narrative_from_prompt(
    prompt: str,
    city_name: Optional[str] = None,
    metrics: Optional[Dict[str, Any]] = None,
) -> str:
    """Synthesize deterministic narrative by extracting metrics from the prompt if not explicitly passed."""
    if city_name and metrics:
        return generate_deterministic_research_narrative(city_name, metrics)

    c_match = re.search(r"summary for ([^\n\.\,]+(?:,\s*[^\n\.\,]+)?)", prompt, re.IGNORECASE)
    parsed_city = city_name or (c_match.group(1).strip() if c_match else "the target metropolitan area")

    t_match = re.search(r"Peak Tx5d:\s*([^\n]+)", prompt)
    e_match = re.search(r"Elevation:\s*([^\n]+)", prompt)
    h_match = re.search(r"Annual heatwave[^\:]*:\s*([^\n]+)", prompt)
    l_match = re.search(r"Economic loss:\s*([^\n]+)", prompt)

    parsed_metrics = {
        "temp": t_match.group(1).strip() if t_match else "elevated peak levels",
        "elevation": e_match.group(1).strip() if e_match else "unresolved elevation",
        "heatwave": h_match.group(1).strip() if h_match else "projected heatwave days",
        "loss": l_match.group(1).strip() if l_match else "measurable capital decay",
    }
    return generate_deterministic_research_narrative(parsed_city, parsed_metrics)


async def generate_strategic_analysis_raw(
    prompt: str,
    city_name: Optional[str] = None,
    metrics: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Single-city research narrative — one tight paragraph.

    The caller is responsible for injecting all metric values into `prompt`.
    The model must use only those values and must not infer anything beyond them.
    Falls back gracefully to a deterministic scientific synthesis if no LLM key is set.
    """
    try:
        client = _get_llm_client()
    except ValueError as e:
        logger.info("[llm_service] LLM client unavailable (%s); using deterministic scientific synthesis.", e)
        return _deterministic_narrative_from_prompt(prompt, city_name, metrics)

    system_msg = (
        _DETERMINISTIC_SYSTEM_CORE
        + "\n\nFOR THIS CALL SPECIFICALLY:\n"
        "- Output exactly ONE paragraph (3–4 sentences). No lists, no bullets, no newlines.\n"
        "- No markdown of any kind.\n"
        "- Output PLAIN TEXT ONLY. Do NOT wrap your answer in JSON, quotes, or code fences.\n"
        "- Connect temperature, heatwave days, mortality, and economic loss causally "
        "using only the values given.\n"
        "- If a metric is absent from the input, write 'data not specified' in its place.\n"
        "- Do not introduce any external context, city descriptions, or assumed geography."
    )

    try:
        response = await asyncio.wait_for(
            client.chat.completions.create(
                model=_get_default_model(),
                messages=[
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                max_tokens=1024,
            ),
            timeout=3.0,
        )
        content = getattr(response.choices[0].message, "content", None) or ""
        if content.strip():
            return content.strip()
    except Exception as e:
        logger.warning("[llm_service] generate_strategic_analysis_raw failed (%s); using deterministic fallback.", e)

    return _deterministic_narrative_from_prompt(prompt, city_name, metrics)


# ─────────────────────────────────────────────────────────────────────────────
# 3. Two-city comparison (single paragraph, plain text)
# ─────────────────────────────────────────────────────────────────────────────

def generate_deterministic_compare_narrative(
    city_a: str,
    city_b: str,
    data_a: dict,
    data_b: dict,
) -> str:
    """Zero-hallucination comparative analysis synthesized directly from peer-reviewed metrics."""
    temp_a = float(data_a.get("peak_tx5d_c") or 0.0)
    temp_b = float(data_b.get("peak_tx5d_c") or 0.0)
    hw_a = int(data_a.get("heatwave_days") or 0)
    hw_b = int(data_b.get("heatwave_days") or 0)
    deaths_a = int(data_a.get("attributable_deaths") or 0)
    deaths_b = int(data_b.get("attributable_deaths") or 0)
    loss_a = float(data_a.get("economic_decay_usd") or 0.0)
    loss_b = float(data_b.get("economic_decay_usd") or 0.0)

    if deaths_a >= deaths_b:
        higher_city, lower_city = city_a, city_b
        higher_d, lower_d = deaths_a, deaths_b
        d_diff = deaths_a - deaths_b
    else:
        higher_city, lower_city = city_b, city_a
        higher_d, lower_d = deaths_b, deaths_a
        d_diff = deaths_b - deaths_a

    diff_str = f"a differential of {d_diff:,} excess deaths" if d_diff > 0 else "comparable mortality exposure"

    return (
        f"Comparative climate analysis indicates higher aggregate heat vulnerability in {higher_city} relative to {lower_city}, "
        f"with {higher_d:,} projected attributable deaths compared to {lower_d:,} ({diff_str}). "
        f"{city_a} experiences peak 5-day maximum temperatures of {temp_a:.1f}°C across {hw_a} heatwave days with {_fmt_loss(loss_a)} in economic disruption, "
        f"while {city_b} projects {temp_b:.1f}°C across {hw_b} heatwave days with {_fmt_loss(loss_b)} in economic decay. "
        f"Both metropolitan areas face compounding heat exposure requiring prioritized urban cooling and heat-health action protocols."
    )


async def generate_compare_analysis(
    city_a: str,
    city_b: str,
    data_a: dict,
    data_b: dict,
) -> str:
    """
    Side-by-side comparison of two cities.

    Model must use only the metrics provided for each city and must
    state which city has higher risk using the exact provided numbers.
    Falls back gracefully to a deterministic comparative narrative if no LLM key is set.
    """
    try:
        client = _get_llm_client()
    except ValueError as e:
        logger.info("[llm_service] LLM client unavailable for comparison (%s); using deterministic fallback.", e)
        return generate_deterministic_compare_narrative(city_a, city_b, data_a, data_b)

    def _fmt_city_block(name: str, d: dict) -> str:
        loss = d.get("economic_decay_usd", 0)
        deaths = d.get("attributable_deaths", 0)
        return (
            f"City: {name}\n"
            f"  Peak Tx5d Temperature: {d.get('peak_tx5d_c', 'data not specified')}°C\n"
            f"  Annual Heatwave Days: {d.get('heatwave_days', 'data not specified')}\n"
            f"  Attributable Deaths: {deaths:,}\n"
            f"  Economic Loss: {_fmt_loss(loss)}\n"
            f"  Max Wet-Bulb Temperature: {d.get('wbt_max_c', 'data not specified')}°C"
        )

    system_msg = (
        _DETERMINISTIC_SYSTEM_CORE
        + "\n\nFOR THIS CALL SPECIFICALLY:\n"
        "- Output exactly ONE paragraph (3–4 sentences). No lists, no bullets, no newlines.\n"
        "- No markdown of any kind.\n"
        "- Output PLAIN TEXT ONLY. Do NOT wrap your answer in JSON, quotes, or code fences.\n"
        "- State clearly which city has higher absolute climate risk.\n"
        "- Quantify the difference using the exact numbers provided (e.g. delta in deaths, "
        "delta in temperature, delta in economic loss).\n"
        "- Do NOT infer any geographic, demographic, or economic reason not present in the data.\n"
        "- If a metric is absent from a city's data block, write 'data not specified'."
    )

    user_msg = (
        "Compare the climate heat risk for these two cities using ONLY the data below.\n\n"
        f"{_fmt_city_block(city_a, data_a)}\n\n"
        f"{_fmt_city_block(city_b, data_b)}\n\n"
        "State which city has higher absolute risk, quantify the difference using the exact "
        "numbers above, and explain the causal relationship between temperature, heatwave days, "
        "deaths, and economic loss — using only the values provided."
    )

    try:
        response = await asyncio.wait_for(
            client.chat.completions.create(
                model=_get_default_model(),
                messages=[
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.0,
                max_tokens=1536,
            ),
            timeout=3.0,
        )
        content = getattr(response.choices[0].message, "content", None) or ""
        if content.strip():
            return content.strip()
    except Exception as e:
        logger.warning("[llm_service] generate_compare_analysis failed (%s); using deterministic fallback.", e)

    return generate_deterministic_compare_narrative(city_a, city_b, data_a, data_b)
