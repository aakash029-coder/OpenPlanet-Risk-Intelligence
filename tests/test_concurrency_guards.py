"""
tests/test_concurrency_guards.py — Verify 10-concurrent-user crash protection.

Tests:
1. Single-flight coalescing executes factory() exactly ONCE for 5 concurrent
   identical requests and delivers the same result to all 5 callers.
2. Failed single-flight leader propagates the error cleanly and clears registry
   so a subsequent retry succeeds.
3. PDF export semaphore strictly caps concurrent WeasyPrint renders at <= 2.
"""
from __future__ import annotations

import asyncio

import pytest

from climate_engine.api.routers import export as export_router
from climate_engine.api.single_flight import _IN_FLIGHT, single_flight_run


@pytest.mark.asyncio
async def test_single_flight_coalesces_concurrent_identical_requests():
    calls = 0

    async def slow_upstream() -> dict:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return {"city": "Cairo", "calls": calls}

    results = await asyncio.gather(
        *[single_flight_run("compute:cairo:30.044:31.236:SSP2-4.5:2050:0.0:0.0", slow_upstream) for _ in range(5)]
    )
    assert calls == 1
    assert all(r == {"city": "Cairo", "calls": 1} for r in results)
    assert not _IN_FLIGHT


@pytest.mark.asyncio
async def test_single_flight_cleans_up_after_error_so_retry_succeeds():
    attempts = 0

    async def flaky() -> str:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(0.02)
        if attempts == 1:
            raise RuntimeError("transient upstream 429")
        return "recovered"

    outcomes = await asyncio.gather(
        single_flight_run("compute:flaky", flaky),
        single_flight_run("compute:flaky", flaky),
        return_exceptions=True,
    )
    assert all(isinstance(o, RuntimeError) for o in outcomes)
    assert attempts == 1
    assert not _IN_FLIGHT

    retried = await single_flight_run("compute:flaky", flaky)
    assert retried == "recovered"
    assert attempts == 2


@pytest.mark.asyncio
async def test_pdf_semaphore_bounds_concurrency_to_two():
    sem = export_router._get_pdf_semaphore()
    active = 0
    peak = 0

    async def fake_render() -> None:
        nonlocal active, peak
        await sem.acquire()
        try:
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.03)
        finally:
            active -= 1
            sem.release()

    await asyncio.gather(*[fake_render() for _ in range(6)])
    assert peak == 2
