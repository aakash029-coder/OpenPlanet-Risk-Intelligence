"""
climate_engine/api/single_flight.py — Lightweight per-key single-flight coalescing.

Prevents thundering-herd upstream bursts (ERA5 / CMIP6 / ESA WorldCover) when
multiple concurrent users request the exact same uncached city simultaneously:
only the leader coroutine executes `factory()`; followers await the same Future
and clean up deterministically in `finally:`.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

# Keyed by (event_loop_id, cache_key) so unit tests with separate loops stay isolated.
_IN_FLIGHT: dict[tuple[int, str], asyncio.Future[Any]] = {}


async def single_flight_run(key: str, factory: Callable[[], Awaitable[Any]]) -> Any:
    """Execute `factory()` at most once per active key on the current event loop."""
    loop = asyncio.get_running_loop()
    slot = (id(loop), key)
    existing = _IN_FLIGHT.get(slot)
    if existing is not None:
        return await asyncio.shield(existing)

    fut: asyncio.Future[Any] = loop.create_future()
    _IN_FLIGHT[slot] = fut
    try:
        result = await factory()
    except BaseException as exc:
        if not fut.done():
            fut.set_exception(exc)
            # Mark exception retrieved if no follower awaits it (avoids Future warning).
            fut.exception()
        raise
    else:
        if not fut.done():
            fut.set_result(result)
        return result
    finally:
        _IN_FLIGHT.pop(slot, None)
