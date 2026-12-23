"""
climate_engine/api/physics/utils.py — Shared utilities for the physics layer.
"""
from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

# ── Shared cache store ────────────────────────────────────────────────────────

_ERA5_CACHE: dict = {}
_CACHE_TTL = 86400  # 24 hours

rate_limit_lock = asyncio.Semaphore(5)


def _cache_get(store: dict, key: str):
    entry = store.get(key)
    if entry and (time.time() - entry[1]) < _CACHE_TTL:
        return entry[0]
    return None


def _cache_set(store: dict, key: str, value):
    store[key] = (value, time.time())


# NOTE: Latitude-based temperature/RH fallbacks were moved to
# tests/offline_fallbacks.py in Phase 1b (Rule 4 — production raises
# ScientificDataUnavailableError instead of substituting silent estimates).
