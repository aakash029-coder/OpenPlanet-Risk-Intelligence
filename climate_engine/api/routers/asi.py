"""
climate_engine/api/routers/asi.py — ASI Agentverse Chat Protocol endpoint.

Mounts:
  POST /submit
"""
from __future__ import annotations

import asyncio
import base64
import datetime
import hashlib
import hmac
import json
import logging
import os
import re
import uuid

import httpx
from fastapi import HTTPException, Request, Response, status
from fastapi.routing import APIRouter
from pydantic import BaseModel

from climate_engine.api._helpers import _CITY_COORDS, _coords_vault_key
from climate_engine.api.physics import (
    _fetch_era5_humidity_p95,
    _stull_wetbulb,
    detect_climate_archetype,
)
from climate_engine.api.security import (
    get_rate_limit_string,
    limiter,
    verify_api_key,
)
from climate_engine.services.cmip6_service import (
    fetch_cmip6_projection,
    fetch_historical_baseline_full,
    fetch_wetbulb_profile,
)
from climate_engine.services.socioeconomic_service import geocode_city
from climate_engine.settings import settings

logger = logging.getLogger(__name__)

router = APIRouter()

_AGENT_ADDRESS = "agent1qdc29zvkgxqsesp0xp76n8qyxjg4pyvd5f4tlqca9t48jrtwe5ntsj69k6y"


class ASIChatPayload(BaseModel):
    version: int = 1
    sender: str = ""
    target: str = ""
    session: str = ""
    schema_digest: str = ""
    protocol_digest: str = ""
    payload: str = ""
    expires: int = 0
    nonce: int = 0
    signature: str = ""


async def _get_asi_climate_summary(city_name: str) -> str:
    """Fetch real ERA5 + CMIP6 data for a city and format as agent-readable text."""
    vault_key = _coords_vault_key(city_name)
    if vault_key:
        cv = _CITY_COORDS[vault_key]
        lat, lng = cv["lat"], cv["lng"]
        logger.info("[asi] vault hit '%s' -> (%.2f, %.2f)", city_name, round(lat, 2), round(lng, 2))
    else:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as geo_client:
            geo = await geocode_city(city_name, geo_client)
        lat, lng = geo.latitude, geo.longitude
        logger.info("[asi] geocoded '%s' -> (%.2f, %.2f)", city_name, round(lat, 2), round(lng, 2))

    baseline, rh_p95 = await asyncio.gather(
        fetch_historical_baseline_full(lat, lng),
        _fetch_era5_humidity_p95(lat, lng),
    )

    proj_2030, proj_2050 = await asyncio.gather(
        fetch_cmip6_projection(lat, lng, "ssp245", 2030, baseline, 0.0),
        fetch_cmip6_projection(lat, lng, "ssp245", 2050, baseline, 0.0),
        return_exceptions=True,
    )

    lines = [f"OpenPlanet Heat Risk Report — {city_name}"]

    for year, proj in [(2030, proj_2030), (2050, proj_2050)]:
        if isinstance(proj, Exception):
            logger.warning("[asi] CMIP6 year=%d failed for '%s': %s", year, city_name, proj)
            continue
        tx5d = proj["tx5d_c"]
        hw_days = int(proj["hw_days"])
        mean_temp = proj["mean_temp_c"]
        try:
            wb_prof = await fetch_wetbulb_profile(lat, lng, "ssp245", year)
            wbt = wb_prof["projected_wb_c"]
        except Exception:
            wbt = None
        zone_obj = detect_climate_archetype(mean_temp=mean_temp, p95_rh=rh_p95, tx5d=tx5d, true_wbt=wbt)
        if wbt is None:
            wbt = _stull_wetbulb(temp_c=tx5d, rh_pct=rh_p95, zone=zone_obj.zone).wbt_celsius
        risk_level = "CRITICAL" if wbt >= 31 else ("DANGER" if wbt >= 28 else "STABLE")
        lines.append(
            f"{year} (SSP2-4.5): Peak Tx5d {tx5d:.1f}°C | {hw_days} heatwave days | "
            f"Wet-bulb {wbt:.1f}°C | Risk: {risk_level}"
        )

    if len(lines) == 1:
        raise ValueError(f"No CMIP6 projection data available for '{city_name}'")

    lines.append("Full interactive analysis: openplanetrisk.com")
    return "\n".join(lines)


def _verify_asi_signature(body: dict, secret: str) -> None:
    """Verify HMAC-SHA256 signature on incoming ASI /submit payload."""
    sig = str(body.get("signature") or "").strip()
    if not sig:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "MISSING_SIGNATURE",
                "detail": "ASI request signature is required when ASI_WEBHOOK_SECRET is configured.",
            },
        )
    sig_clean = sig.removeprefix("sha256=").lower()
    payload_raw = body.get("payload")
    if isinstance(payload_raw, str) and payload_raw:
        canonical = payload_raw.encode("utf-8")
    else:
        unsigned_body = {k: v for k, v in body.items() if k != "signature"}
        canonical = json.dumps(unsigned_body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest().lower()
    if not hmac.compare_digest(sig_clean, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "INVALID_SIGNATURE",
                "detail": "ASI request signature verification failed.",
            },
        )


@router.post("/submit", tags=["ASI Agent"])
@limiter.limit(get_rate_limit_string())
async def agentverse_submit(request: Request, response: Response):
    # Validate API key when API_KEYS is configured (raises 401/403)
    if settings.allowed_api_keys:
        await verify_api_key(request, request.headers.get("X-API-Key"))

    webhook_secret = os.environ.get("ASI_WEBHOOK_SECRET", "").strip()
    is_prod = (
        str(settings.ENV_MODE) == "production"
        or getattr(settings.ENV_MODE, "value", "") == "production"
    )
    if is_prod and not settings.allowed_api_keys and not webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ASI_AUTH_UNCONFIGURED",
                "detail": "Configure API_KEYS or ASI_WEBHOOK_SECRET before enabling /submit in production.",
            },
        )

    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_JSON", "detail": "Request body must be valid JSON."},
        ) from exc

    if not isinstance(body, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_PAYLOAD", "detail": "Request body must be a JSON object."},
        )

    # Verify HMAC signature whenever ASI_WEBHOOK_SECRET is configured
    if webhook_secret:
        _verify_asi_signature(body, webhook_secret)
    elif body.get("signature"):
        logger.warning(
            "[asi/submit] signature provided while ASI_WEBHOOK_SECRET is unset — signature not verified"
        )

    try:
        sender = body.get("sender", "")
        session = body.get("session", str(uuid.uuid4()))
        schema_digest = body.get("schema_digest", "")
        protocol_digest = body.get("protocol_digest", "")
        payload_b64 = body.get("payload", "")

        logger.info("[asi/submit] sender=%r  session=%r", sender, session)

        # Decode the payload envelope
        payload_data: dict = {}
        if payload_b64:
            try:
                padded = payload_b64 + "=" * ((4 - len(payload_b64) % 4) % 4)
                payload_data = json.loads(base64.b64decode(padded).decode("utf-8"))
                logger.info("[asi/submit] payload_keys=%s", list(payload_data.keys()) if isinstance(payload_data, dict) else [])
            except Exception as exc:
                logger.warning("[asi/submit] payload decode failed: %s", exc)

        # ── ChatAcknowledgement — return ack and stop ─────────────────────────
        if "acknowledged_msg_id" in payload_data:
            logger.info("[asi/submit] ChatAcknowledgement received, ack-ing back")
            ack = {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "acknowledged_msg_id": payload_data.get("acknowledged_msg_id", ""),
                "metadata": {},
            }
            return {
                "version": 1,
                "sender": _AGENT_ADDRESS,
                "target": sender,
                "session": session,
                "schema_digest": schema_digest,
                "protocol_digest": protocol_digest,
                "payload": base64.b64encode(json.dumps(ack).encode("utf-8")).decode("ascii"),
                "expires": 0,
                "nonce": 0,
                "signature": "",
            }

        # ── ChatMessage — extract city and return climate data ────────────────
        raw_text = ""

        content = payload_data.get("content", [])
        if content and isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    raw_text = item.get("text", "").strip()
                    break
                elif isinstance(item, dict) and "text" in item:
                    raw_text = item.get("text", "").strip()
                    break

        if not raw_text:
            raw_text = str(payload_data.get("text", "")).strip()

        if not raw_text:
            msg = payload_data.get("message", {})
            if isinstance(msg, dict):
                raw_text = str(msg.get("text", msg.get("content", ""))).strip()
            elif isinstance(msg, str):
                raw_text = msg.strip()

        if not raw_text:
            bc = payload_data.get("content", "")
            if isinstance(bc, str):
                raw_text = bc.strip()

        if not raw_text:
            for key in ["text", "message", "query", "input", "city", "prompt"]:
                val = body.get(key, "")
                if val and isinstance(val, str):
                    raw_text = val.strip()
                    break
                elif val and isinstance(val, dict):
                    raw_text = str(val.get("text", val.get("content", ""))).strip()
                    if raw_text:
                        break

        logger.info("[asi/submit] request received | text_len=%d", len(raw_text) if raw_text else 0)

        city_name = ""
        if raw_text:
            match = re.search(
                r'\bfor\s+([A-Z][a-zA-Z\s\-]+?)(?:\s+including|\s*[,\.?]|$)',
                raw_text,
            )
            city_name = match.group(1).strip() if match else raw_text.strip()

        logger.info("[asi/submit] city_name=%r", city_name)

        if city_name:
            try:
                response_text = await _get_asi_climate_summary(city_name)
            except Exception as exc:
                logger.warning("[asi/submit] climate summary failed for '%s': %s", city_name, exc)
                response_text = (
                    f"Climate data for '{city_name}' is currently unavailable. "
                    "Visit openplanetrisk.com for full heat risk intelligence."
                )
        else:
            response_text = (
                "Please provide a city name in your message. "
                "Example: 'What is the heat risk for Mumbai?' "
                "Visit openplanetrisk.com for full heat risk intelligence."
            )

        response_message = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "msg_id": str(uuid.uuid4()),
            "content": [{"type": "text", "text": response_text}],
        }
        encoded_payload = base64.b64encode(
            json.dumps(response_message).encode("utf-8")
        ).decode("ascii")

        return {
            "version": 1,
            "sender": _AGENT_ADDRESS,
            "target": sender,
            "session": session,
            "schema_digest": schema_digest,
            "protocol_digest": protocol_digest,
            "payload": encoded_payload,
            "expires": 0,
            "nonce": 0,
            "signature": "",
        }

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[asi/submit] unhandled error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "ASI_SERVICE_UNAVAILABLE",
                "detail": "Heat risk data temporarily unavailable.",
            },
        ) from exc
