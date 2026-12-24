"""
tests/test_resilience_503.py
Targeted regression tests for the post-deploy HF Space 503/429 resilience fixes:
  1. ERA5 429 -> NASA POWER MERRA-2 (T2M, T2M_MAX, RH2M) supplies baseline + P95 RH + Stull WBT
  2. Single-request combined CMIP6 fetch (models=MRI_AGCM3_2_S,MPI_ESM1_2_XR) + single-flight coalescing
  3. Optional Cloudflare R2 gzipped JSON cache helper degrades silently & round-trips cleanly
  4. llm_service validator accepts rounded $B/$M (3.83 for 3,825,232,667) & 2025 while blocking hallucinations
"""
from __future__ import annotations

import asyncio
import gzip
import json
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from climate_engine.api.physics import wetbulb
from climate_engine.services import cmip6_service, llm_service, r2_cache


def _nasa_sample_payload() -> dict:
    # 20 warm-season days in July 2020 + one -999 fill sentinel
    t2m = {}
    t2m_max = {}
    rh2m = {}
    for d in range(1, 22):
        k = f"202007{d:02d}"
        if d == 21:
            t2m[k] = -999.0
            t2m_max[k] = -999.0
            rh2m[k] = -999.0
        else:
            t2m[k] = 19.0 + (d % 5)
            t2m_max[k] = 26.0 + (d % 7)
            rh2m[k] = 58.0 + (d % 15)
    return {
        "geometry": {"coordinates": [11.58, 48.14, 520.0]},
        "properties": {"parameter": {"T2M": t2m, "T2M_MAX": t2m_max, "RH2M": rh2m}},
    }


def test_era5_429_falls_back_to_nasa_power_rh2m_without_503():
    lat, lng = 48.14, 11.58  # Munich
    nasa_calls = 0

    class _FakeResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return _nasa_sample_payload()

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, *args, **kwargs):
            nonlocal nasa_calls
            assert "parameters=T2M,T2M_MAX,RH2M" in url
            nasa_calls += 1
            return _FakeResp()

    with (
        patch.object(cmip6_service, "disk_get", return_value=None),
        patch.object(cmip6_service, "disk_set", return_value=None),
        patch.object(cmip6_service, "fetch_era5_bundle", new=AsyncMock(side_effect=ValueError("HTTP 429 Too Many Requests"))),
        patch.object(cmip6_service.httpx, "AsyncClient", _FakeClient),
        patch.object(wetbulb, "_ERA5_CACHE", {}),
    ):
        cmip6_service._CACHE._cache.clear()
        baseline = asyncio.run(cmip6_service.fetch_historical_baseline_full(lat, lng))
        p95_rh = asyncio.run(wetbulb._fetch_era5_humidity_p95(lat, lng))
        nasa_bundle = asyncio.run(cmip6_service.fetch_nasa_power_bundle(lat, lng))

    assert nasa_calls == 1, f"Expected 1 shared NASA POWER request, got {nasa_calls}"
    assert baseline["_lineage"] == "nasa_power_merra2"
    assert 58.0 <= p95_rh <= 73.0
    # -999 sentinel MUST be filtered to None
    assert nasa_bundle["temperature_2m_max"][-1] is None
    assert nasa_bundle["relative_humidity_2m_mean"][-1] is None
    assert nasa_bundle["wet_bulb_temperature_2m_max"][0] is not None


def test_combined_cmip6_fetch_parses_both_models_in_one_call_and_coalesces():
    lat, lng = 35.68, 139.65  # Tokyo
    times = [f"2011-07-{d:02d}" for d in range(1, 15)] + [f"2050-07-{d:02d}" for d in range(1, 15)]
    combined_payload = {
        "daily": {
            "time": times,
            "temperature_2m_max_MRI_AGCM3_2_S": [30.0] * 14 + [32.0] * 14,
            "temperature_2m_mean_MRI_AGCM3_2_S": [25.0] * 14 + [27.0] * 14,
            "dew_point_2m_mean_MRI_AGCM3_2_S": [20.0] * 28,
            "temperature_2m_max_MPI_ESM1_2_XR": [29.5] * 14 + [31.5] * 14,
            "temperature_2m_mean_MPI_ESM1_2_XR": [24.5] * 14 + [26.5] * 14,
            "dew_point_2m_mean_MPI_ESM1_2_XR": [19.5] * 28,
        }
    }

    http_calls: list[str] = []

    async def _fake_tunnel_get(url, client, timeout=45.0, max_attempts=3):
        http_calls.append(url)
        await asyncio.sleep(0.03)
        return combined_payload

    async def _run():
        client = MagicMock()
        return await asyncio.gather(
            cmip6_service._fetch_cmip6_models_combined(lat, lng, ["MRI_AGCM3_2_S", "MPI_ESM1_2_XR"], client),
            cmip6_service._fetch_cmip6_models_combined(lat, lng, ["MRI_AGCM3_2_S", "MPI_ESM1_2_XR"], client),
        )

    with (
        patch.object(cmip6_service, "disk_get", return_value=None),
        patch.object(cmip6_service, "disk_set", return_value=None),
        patch.object(cmip6_service, "r2_get_json", new=AsyncMock(return_value=None)),
        patch.object(cmip6_service, "r2_schedule_put", return_value=None),
        patch.object(cmip6_service, "_tunnel_get", side_effect=_fake_tunnel_get),
    ):
        cmip6_service._CACHE._cache.clear()
        cmip6_service._CMIP6_FAIL_CACHE.clear()
        r1, r2 = asyncio.run(_run())

    assert len(http_calls) == 1, f"Expected single coalesced combined HTTP call, got {len(http_calls)}"
    assert "models=MRI_AGCM3_2_S,MPI_ESM1_2_XR" in http_calls[0]
    for res in (r1, r2):
        assert "MRI_AGCM3_2_S" in res and res["MRI_AGCM3_2_S"] is not None
        assert "MPI_ESM1_2_XR" in res and res["MPI_ESM1_2_XR"] is not None
        assert res["MRI_AGCM3_2_S"]["temperature_2m_max"][0] == 30.0
        assert res["MPI_ESM1_2_XR"]["temperature_2m_max"][-1] == 31.5


def test_r2_cache_degrades_silently_and_round_trips_gzipped_json(monkeypatch):
    for k in ("R2_PUBLIC_CACHE_URL", "R2_ACCOUNT_ID", "R2_ENDPOINT_URL", "R2_BUCKET_NAME", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(k, raising=False)

    assert not r2_cache.is_r2_read_enabled()
    assert not r2_cache.is_r2_write_enabled()
    assert asyncio.run(r2_cache.r2_get_json("cache/era5_v1/19.00_72.75.json.gz")) is None
    assert asyncio.run(r2_cache.r2_put_json("cache/era5_v1/19.00_72.75.json.gz", {"ok": True})) is False

    # Enable R2 S3 creds and verify gzip round-trip via mocked httpx
    monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("R2_BUCKET_NAME", "openplanet-cache")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "AKIA_TEST")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "SECRET_TEST")
    stored: dict[str, bytes] = {}

    class _MockResp:
        def __init__(self, code: int, content: bytes = b""):
            self.status_code = code
            self.content = content

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def put(self, url, content=b"", headers=None):
            assert headers and "AWS4-HMAC-SHA256" in headers["Authorization"]
            stored[url] = content
            return _MockResp(200)

        async def get(self, url, headers=None):
            if url in stored:
                return _MockResp(200, stored[url])
            return _MockResp(404)

    with patch.object(r2_cache.httpx, "AsyncClient", _MockClient):
        ok = asyncio.run(r2_cache.r2_put_json("cache/era5_v1/19.00_72.75.json.gz", {"mean": 27.6}))
        got = asyncio.run(r2_cache.r2_get_json("cache/era5_v1/19.00_72.75.json.gz"))

    assert ok is True
    assert got == {"mean": 27.6}
    # Confirm stored bytes are real gzipped JSON
    raw_bytes = next(iter(stored.values()))
    assert json.loads(gzip.decompress(raw_bytes).decode("utf-8")) == {"mean": 27.6}


def test_llm_validator_allows_rounded_billions_and_2025_but_blocks_hallucinations():
    payload = llm_service.build_analyst_brief_payload(
        city_name="Mumbai",
        country_name="India",
        lat=19.076,
        lon=72.8777,
        pop_2025=21_700_000,
        koppen_code="Am",
        koppen_label="Tropical Monsoon",
        ssp="SSP2-4.5",
        year="2050",
        peak_txx_c=39.8,
        heatwave_days=42,
        attributable_deaths=1120,
        total_loss_usd=3_825_232_667.0,
        total_pct_gdp=1.23,
    )
    allowed = llm_service._allowed_analyst_numbers(payload)
    assert Decimal("3.83") in allowed, "Rounded $3.83B from $3,825,232,667 must be allowed"
    assert Decimal("2025") in allowed, "Population reference year 2025 must be allowed"

    valid_json = json.dumps({
        "executive_thesis": "Mumbai (2025 population) faces $3.83B in direct annual heat loss by 2050 under SSP2-4.5.",
        "causal_chain": "Peak TXx reaches 39.8°C with 42 heatwave days/yr driving 1,120 attributable deaths.",
        "constrained_adaptation": "Reflective roofs and targeted shade mitigate daytime sensible loading.",
        "scope_and_caveats": "Screening proxy figures reflect direct labor and macro loss only.",
    })
    validated = llm_service._validated_analyst_brief(valid_json, payload)
    assert "3.83" in validated["executive_thesis"]

    bad_json = json.dumps({
        "executive_thesis": "Mumbai faces $84.73B in hallucinated damages by 2050.",
        "causal_chain": "Peak TXx reaches 39.8°C.",
        "constrained_adaptation": "Cool roofs help.",
        "scope_and_caveats": "Screening proxy.",
    })
    with pytest.raises(ValueError, match="unsupported number"):
        llm_service._validated_analyst_brief(bad_json, payload)
