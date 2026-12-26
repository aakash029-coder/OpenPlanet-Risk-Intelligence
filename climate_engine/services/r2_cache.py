"""
climate_engine/services/r2_cache.py
Optional rebuild-proof persistent climate cache backed by Cloudflare R2.

Stores immutable ERA5 (2011–2020) and CMIP6 (2011–2050) grid-cell bundles as
compact gzipped JSON objects:
  - cache/era5_v1/{cell_key}.json.gz
  - cache/cmip6_v1/{cell_key}.json.gz

Zero extra dependencies — uses pure-stdlib AWS SigV4 signing over httpx.
Strictly optional & non-breaking: when R2 env vars are absent or unreachable,
every read returns None and every write is silently skipped.

Supported env vars (all optional):
  - R2_PUBLIC_CACHE_URL : optional public read base URL (e.g. https://pub-xxx.r2.dev)
  - R2_ACCOUNT_ID       : Cloudflare account ID (for S3 endpoint construction)
  - R2_ENDPOINT_URL     : optional explicit S3 endpoint override
  - R2_BUCKET_NAME      : R2 bucket name
  - R2_ACCESS_KEY_ID    : R2 S3 API token access key ID
  - R2_SECRET_ACCESS_KEY: R2 S3 API token secret access key
"""
from __future__ import annotations

import asyncio
import datetime as dt
import gzip
import hashlib
import hmac
import json
import logging
import os
from typing import Any, Optional
from urllib.parse import quote, urlparse

import httpx

logger = logging.getLogger(__name__)

_READ_TIMEOUT_S = 2.0
_WRITE_TIMEOUT_S = 8.0
_BG_TASKS: set[asyncio.Task] = set()
_STATUS_LOGGED = False


def _log_startup_status_once(cfg: dict[str, str]) -> None:
    global _STATUS_LOGGED
    if _STATUS_LOGGED:
        return
    _STATUS_LOGGED = True
    read_on = bool(
        cfg["public_url"]
        or (cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"])
    )
    write_on = bool(cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"])
    bucket = cfg["bucket"] or "(none)"
    logger.info("[r2_cache] initialized read=%s write=%s bucket=%s", read_on, write_on, bucket)


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(
    *,
    method: str,
    url: str,
    body: bytes,
    access_key: str,
    secret_key: str,
    region: str = "auto",
    service: str = "s3",
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    parsed = urlparse(url)
    host = parsed.netloc
    canonical_uri = quote(parsed.path or "/", safe="/-_.~")
    now = dt.datetime.now(dt.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()

    headers = {
        "Host": host,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
    }
    if extra_headers:
        headers.update(extra_headers)

    lower_items = sorted((k.lower(), " ".join(v.strip().split())) for k, v in headers.items())
    canonical_headers = "".join(f"{k}:{v}\n" for k, v in lower_items)
    signed_headers = ";".join(k for k, _ in lower_items)
    canonical_request = "\n".join(
        [method.upper(), canonical_uri, "", canonical_headers, signed_headers, payload_hash]
    )
    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    out = {k: v for k, v in headers.items() if k.lower() != "host"}
    out["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return out


def _get_r2_config() -> dict[str, str]:
    account_id = os.getenv("R2_ACCOUNT_ID", "").strip()
    endpoint = os.getenv("R2_ENDPOINT_URL", "").strip().rstrip("/")
    if not endpoint and account_id:
        endpoint = f"https://{account_id}.r2.cloudflarestorage.com"
    return {
        "public_url": os.getenv("R2_PUBLIC_CACHE_URL", "").strip().rstrip("/"),
        "endpoint": endpoint,
        "bucket": os.getenv("R2_BUCKET_NAME", "").strip(),
        "access_key": os.getenv("R2_ACCESS_KEY_ID", "").strip(),
        "secret_key": os.getenv("R2_SECRET_ACCESS_KEY", "").strip(),
    }


def is_r2_read_enabled() -> bool:
    cfg = _get_r2_config()
    return bool(
        cfg["public_url"]
        or (cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"])
    )


def is_r2_write_enabled() -> bool:
    cfg = _get_r2_config()
    return bool(cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"])


def _decode_r2_json_payload(raw: bytes) -> Any:
    """Decode either gzip-compressed (.json.gz) or already-decompressed JSON bytes."""
    body = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    return json.loads(body.decode("utf-8"))


async def r2_get_json(object_key: str) -> Optional[Any]:
    """Read and decode a JSON bundle from Cloudflare R2. Never raises."""
    cfg = _get_r2_config()
    _log_startup_status_once(cfg)
    clean_key = object_key.lstrip("/")
    try:
        if cfg["public_url"]:
            url = f"{cfg['public_url']}/{clean_key}"
            async with httpx.AsyncClient(timeout=_READ_TIMEOUT_S, trust_env=False) as client:
                resp = await client.get(url)
            if resp.status_code == 200:
                return _decode_r2_json_payload(resp.content)
            if resp.status_code != 404:
                logger.warning("[r2_cache] public GET %s -> HTTP %d", clean_key, resp.status_code)
            return None

        if not (cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"]):
            return None

        url = f"{cfg['endpoint']}/{cfg['bucket']}/{clean_key}"
        headers = _sigv4_headers(
            method="GET",
            url=url,
            body=b"",
            access_key=cfg["access_key"],
            secret_key=cfg["secret_key"],
        )
        async with httpx.AsyncClient(timeout=_READ_TIMEOUT_S, trust_env=False) as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code == 200:
            return _decode_r2_json_payload(resp.content)
        if resp.status_code != 404:
            logger.warning("[r2_cache] GET %s -> HTTP %d", clean_key, resp.status_code)
        return None
    except Exception as exc:
        logger.warning("[r2_cache] read failed for %s: %s", clean_key, exc)
        return None


async def r2_put_json(object_key: str, data: Any) -> bool:
    """Compress and upload a raw .json.gz bundle to Cloudflare R2. Never raises."""
    cfg = _get_r2_config()
    _log_startup_status_once(cfg)
    if not (cfg["endpoint"] and cfg["bucket"] and cfg["access_key"] and cfg["secret_key"]):
        return False
    clean_key = object_key.lstrip("/")
    try:
        payload = gzip.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"), compresslevel=6)
        url = f"{cfg['endpoint']}/{cfg['bucket']}/{clean_key}"
        headers = _sigv4_headers(
            method="PUT",
            url=url,
            body=payload,
            access_key=cfg["access_key"],
            secret_key=cfg["secret_key"],
            extra_headers={
                # Store raw gzip bytes WITHOUT Content-Encoding so HTTP clients never auto-decode twice
                "Content-Type": "application/gzip",
            },
        )
        async with httpx.AsyncClient(timeout=_WRITE_TIMEOUT_S, trust_env=False) as client:
            resp = await client.put(url, content=payload, headers=headers)
        ok = 200 <= resp.status_code < 300
        if not ok:
            logger.warning("[r2_cache] PUT %s -> HTTP %d", clean_key, resp.status_code)
        return ok
    except Exception as exc:
        logger.warning("[r2_cache] write failed for %s: %s", clean_key, exc)
        return False


def r2_schedule_put(object_key: str, data: Any) -> None:
    """Fire-and-forget background write-through to R2 when write credentials exist."""
    if not is_r2_write_enabled():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(r2_put_json(object_key, data))
    _BG_TASKS.add(task)

    def _on_done(t: asyncio.Task) -> None:
        _BG_TASKS.discard(t)
        if not t.cancelled():
            exc = t.exception()
            if exc is not None:
                logger.warning("[r2_cache] background write task failed for %s: %s", object_key, exc)

    task.add_done_callback(_on_done)
