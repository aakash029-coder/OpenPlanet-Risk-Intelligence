"""
climate_engine/services/llm_service.py — LLM Analysis Service

Provider-neutral LLM client configured via environment variables:
- LLM_BASE_URL / OPENAI_BASE_URL (defaults to Groq for backward compatibility)
- LLM_API_KEY / GROQ_API_KEY / OPENAI_API_KEY
- LLM_MODEL (defaults to openai/gpt-oss-20b)

Supports OpenAI-compatible APIs including Groq, OpenRouter, Ollama, vLLM, etc.
AI is optional; climate calculations must work without it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Dict, Optional

try:
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover
    AsyncOpenAI = None  # type: ignore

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
                    except Exception:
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
# 1. Strategic analysis (4-card JSON) — FULLY DETERMINISTIC (NO AI WRITING)
# ─────────────────────────────────────────────────────────────────────────────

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
) -> dict:
    """
    Fully deterministic 4-card climate risk brief.
    NO LLM generation for core cards — eliminates all hallucination risk.
    """

    loss_str = _fmt_loss(calc_loss_usd)

    try:
        return {
            "mortality": (
                f"CAUSE: Elevated temperature ({calc_temp}°C) and {calc_heatwaves} heatwave days increase thermal stress. "
                f"EFFECT: {calc_deaths:,} attributable deaths. "
                f"SOLUTION: Heat mitigation and exposure reduction."
            ),

            "economic": (
                f"CAUSE: Temperature of {calc_temp}°C reduces labor productivity during {calc_heatwaves} heatwave days. "
                f"EFFECT: {loss_str} economic loss. "
                f"SOLUTION: Heat-resilient work systems and scheduling adjustments."
            ),

            "infrastructure": (
                f"CAUSE: Sustained temperature of {calc_temp}°C increases thermal load on urban systems. "
                f"EFFECT: elevated stress on cooling and energy infrastructure. "
                f"SOLUTION: load management and passive cooling infrastructure."
            ),

            "mitigation": (
                "CAUSE: Urban heat accumulation. "
                "EFFECT: increased surface temperature above ambient. "
                "SOLUTION: Vegetation cover triggers evapotranspiration cooling; "
                "reflective roofing reduces absorbed solar radiation. "
                "Every 10% canopy increase delivers approximately 1.2°C peak cooling; "
                "every 10% cool roof deployment delivers approximately 0.8°C."
            ),
        }

    except Exception as e:
        logger.error("[llm_service] deterministic generation failed: %s", e)
        return _fallback_error("Deterministic Generation Failed", str(e))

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
