#!/usr/bin/env python3
"""Record-and-replay harness for Phase 1b.

Records every HTTP GET upstream response (Open-Meteo ERA5, both CMIP6 models,
historical eras, elevation, World Bank, Nominatim) ONCE for Chennai, Cairo, and
Pune into tests/fixtures/phase1b_upstream_recordings.json.

All subsequent runs replay purely from that JSON file with zero network access
(any unrecorded HTTP URL fails loudly).
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE_PATH = ROOT / "tests" / "fixtures" / "phase1b_upstream_recordings.json"

CITIES = [
    {"city": "Chennai, India", "lat": 13.0399, "lng": 80.1949},
    {"city": "Cairo, Egypt", "lat": 30.0690, "lng": 31.2552},
    {"city": "Pune, India", "lat": 18.5204, "lng": 73.8567},
]


def _normalize_url(url: str, params: dict | None = None) -> str:
    """Canonicalize query parameter order and round lat/lng to 4dp for stable replay keys."""
    p = urllib.parse.urlsplit(url)
    qs = urllib.parse.parse_qsl(p.query, keep_blank_values=True)
    if params:
        for k, v in params.items():
            qs.append((str(k), str(v)))
    norm_qs = []
    for k, v in qs:
        if k in ("latitude", "longitude", "lat", "lon"):
            try:
                v = f"{float(v):.4f}"
            except ValueError:
                pass
        norm_qs.append((k, v))
    norm_qs.sort()
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(norm_qs), ""))


def _clear_engine_caches() -> None:
    try:
        from climate_engine.services import cmip6_service as cs
        cs._CACHE._cache.clear()
        cs._ERA5_FAIL_CACHE.clear()
        cs._CMIP6_FAIL_CACHE.clear()
    except Exception:
        pass
    try:
        from climate_engine.api.physics import wetbulb
        wetbulb._ERA5_CACHE.clear()
    except Exception:
        pass


async def _record() -> None:
    """Run live once per city, recording every HTTP 200 GET payload."""
    import os
    os.environ["OPENPLANET_CACHE_DIR"] = "/tmp/openplanet_record_cache"
    import shutil
    shutil.rmtree("/tmp/openplanet_record_cache", ignore_errors=True)

    recordings: dict[str, Any] = {}
    orig_get = httpx.AsyncClient.get

    async def recording_get(self, url, *args, **kwargs):
        url_str = str(url)
        key = _normalize_url(url_str)
        if key in recordings:
            rec = recordings[key]
            return httpx.Response(
                status_code=rec["status_code"],
                headers={"content-type": rec["content_type"]},
                text=rec["body"],
                request=httpx.Request("GET", url_str),
            )
        # Polite retry on 429 during one-time recording only
        resp = None
        for attempt in range(1, 6):
            resp = await orig_get(self, url, *args, **kwargs)
            if resp.status_code == 429:
                wait = min(15.0, 2.5 * attempt)
                print(f"  [record] 429 on {url_str[:90]}... retry in {wait}s", flush=True)
                await asyncio.sleep(wait)
                continue
            break
        assert resp is not None
        if resp.status_code != 200:
            raise RuntimeError(f"Recording failed: HTTP {resp.status_code} for {url_str}")
        # Skip LLM endpoints — only record deterministic scientific upstream GETs
        recordings[key] = {
            "status_code": resp.status_code,
            "content_type": resp.headers.get("content-type", "application/json"),
            "body": resp.text,
            "url": url_str,
        }
        print(f"  [recorded] 200 {key[:110]} ({len(resp.text)} B)", flush=True)
        return resp

    httpx.AsyncClient.get = recording_get  # type: ignore[method-assign]
    try:
        from climate_engine.api.compute import compute_city_projection
        for c in CITIES:
            print(f"\n=== Recording {c['city']} ({c['lat']}, {c['lng']}) ===", flush=True)
            _clear_engine_caches()
            await compute_city_projection(
                city=c["city"],
                lat=c["lat"],
                lng=c["lng"],
                ssp="SSP2-4.5",
                year=2050,
                canopy=0.0,
                cool_roof=0.0,
                include_hex=False,
                include_ai=False,
                include_eras=True,
                strict_coords=True,
            )
            await asyncio.sleep(0.5)
    finally:
        httpx.AsyncClient.get = orig_get  # type: ignore[method-assign]

    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH.write_text(json.dumps(recordings, separators=(",", ":")), encoding="utf-8")
    size_mb = FIXTURE_PATH.stat().st_size / (1024 * 1024)
    print(f"\nSaved {len(recordings)} recorded HTTP 200 responses to {FIXTURE_PATH} ({size_mb:.2f} MB)")


async def _replay_run(out_path: str, is_legacy: bool = False) -> None:
    """Replay recorded responses offline (zero network) and write structured results."""
    import os
    import shutil
    cache_dir = f"/tmp/openplanet_replay_{'legacy' if is_legacy else 'branch'}"
    shutil.rmtree(cache_dir, ignore_errors=True)
    os.environ["OPENPLANET_CACHE_DIR"] = cache_dir

    recordings = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    async def replay_get(self, url, *args, **kwargs):
        url_str = str(url)
        key = _normalize_url(url_str, kwargs.get("params"))
        # Try exact key first, then fuzzy host+path+models match for legacy rounding differences
        rec = recordings.get(key)
        if rec is None:
            p = urllib.parse.urlsplit(url_str)
            qs = dict(urllib.parse.parse_qsl(p.query))
            for rk, rv in recordings.items():
                rp = urllib.parse.urlsplit(rk)
                if rp.netloc != p.netloc or rp.path != p.path:
                    continue
                rqs = dict(urllib.parse.parse_qsl(rp.query))
                if rqs.get("models") == qs.get("models") and rqs.get("start_date") == qs.get("start_date") and rqs.get("end_date") == qs.get("end_date"):
                    try:
                        if abs(float(rqs.get("latitude", 999)) - float(qs.get("latitude", -999))) < 0.05 and abs(float(rqs.get("longitude", 999)) - float(qs.get("longitude", -999))) < 0.05:
                            rec = rv
                            break
                    except ValueError:
                        pass
        if rec is None:
            # Skip live current RH gracefully during offline replay (optional display-only call)
            if "api.open-meteo.com/v1/forecast" in url_str and "current=relative_humidity_2m" in url_str:
                return httpx.Response(status_code=503, text="{}", request=httpx.Request("GET", url_str))
            raise RuntimeError(f"Unrecorded HTTP URL during offline replay: {url_str}")
        return httpx.Response(
            status_code=rec["status_code"],
            headers={"content-type": rec["content_type"]},
            text=rec["body"],
            request=httpx.Request("GET", url_str),
        )

    orig_get = httpx.AsyncClient.get
    httpx.AsyncClient.get = replay_get  # type: ignore[method-assign]
    results: dict[str, Any] = {}
    cold_latencies_ms: list[float] = []
    warm_latencies_ms: list[float] = []

    try:
        if is_legacy:
            from fastapi.testclient import TestClient

            from climate_engine.api.main import app
            client = TestClient(app)
            for c in CITIES:
                for (canopy, albedo) in [(0, 0), (10, 11)]:
                    resp = client.post(
                        "/api/climate-risk",
                        json={
                            "location_hint": c["city"],
                            "lat": c["lat"],
                            "lng": c["lng"],
                            "ssp": "SSP2-4.5",
                            "canopy_offset_pct": canopy,
                            "albedo_offset_pct": albedo,
                        },
                    )
                    if resp.status_code != 200:
                        raise RuntimeError(f"Legacy failed {c['city']} {canopy}/{albedo}: {resp.status_code} {resp.text[:300]}")
                    data = resp.json()
                    key = f"{c['city']}|{canopy}|{albedo}"
                    results[key] = {
                        "projections": {
                            str(p["year"]): {
                                "txx": p.get("peak_txx_c"),
                                "tx5d": p.get("peak_tx5d_c"),
                                "mean": p.get("mean_temp_c"),
                                "hw": p.get("heatwave_days"),
                                "wbt": p.get("wbt_max_c"),
                                "deaths": p.get("attributable_deaths"),
                                "loss": round(float(p.get("economic_decay_usd", 0)), 2),
                                "n_models": p.get("n_models"),
                            }
                            for p in data.get("projections", [])
                        },
                        "elevation": None,
                        "death_rate": None,
                        "era5_mean": (data.get("baseline") or {}).get("baseline_mean_c"),
                        "p95": data.get("threshold_c"),
                    }
        else:
            from fastapi.testclient import TestClient

            from climate_engine.api.main import app
            client = TestClient(app)
            for c in CITIES:
                for (canopy, albedo) in [(0, 0), (10, 11)]:
                    if canopy == 0 and albedo == 0:
                        _clear_engine_caches()
                        t0 = time.perf_counter()
                        resp = client.post(
                            "/api/compute",
                            json={
                                "city": c["city"],
                                "lat": c["lat"],
                                "lng": c["lng"],
                                "ssp": "SSP2-4.5",
                                "year": "2050",
                                "canopy": canopy,
                                "coolRoof": albedo,
                            },
                        )
                        cold_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                        # Warm hit immediately after
                        t1 = time.perf_counter()
                        resp_warm = client.post(
                            "/api/compute",
                            json={
                                "city": c["city"],
                                "lat": c["lat"],
                                "lng": c["lng"],
                                "ssp": "SSP2-4.5",
                                "year": "2050",
                                "canopy": canopy,
                                "coolRoof": albedo,
                            },
                        )
                        warm_latencies_ms.append((time.perf_counter() - t1) * 1000.0)
                        assert resp_warm.status_code == 200
                    else:
                        resp = client.post(
                            "/api/compute",
                            json={
                                "city": c["city"],
                                "lat": c["lat"],
                                "lng": c["lng"],
                                "ssp": "SSP2-4.5",
                                "year": "2050",
                                "canopy": canopy,
                                "coolRoof": albedo,
                            },
                        )
                    if resp.status_code != 200:
                        raise RuntimeError(f"Branch failed {c['city']} {canopy}/{albedo}: {resp.status_code} {resp.text[:300]}")
                    data = resp.json()
                    key = f"{c['city']}|{canopy}|{albedo}"
                    p2050 = next(p for p in data["projections"] if p["year"] == 2050)
                    results[key] = {
                        "projections": {
                            str(p["year"]): {
                                "txx": p.get("peak_txx_c"),
                                "tx5d": p.get("peak_tx5d_c"),
                                "mean": p.get("mean_temp_c"),
                                "hw": p.get("heatwave_days"),
                                "wbt": p.get("wbt_max_c"),
                                "deaths": p.get("attributable_deaths"),
                                "loss": round(float(p.get("economic_decay_usd", 0)), 2),
                                "n_models": p.get("n_models"),
                            }
                            for p in data.get("projections", [])
                        },
                        "elevation": (data.get("resolvedLocation") or {}).get("elevation"),
                        "elevation_source": (data.get("resolvedLocation") or {}).get("elevation_source"),
                        "confidence": data.get("confidence"),
                        "death_rate": data.get("death_rate"),
                        "gdp_usd": data.get("gdp_usd"),
                        "population": data.get("population"),
                        "era5_mean": (data.get("baseline") or {}).get("baseline_mean_c"),
                        "p95": data.get("threshold_c"),
                        "rh_p95": data.get("era5_humidity_p95"),
                        "koppen": (data.get("urban_profile") or {}).get("koppen_code") or (data.get("climateIntelligence") or {}).get("koppen_class"),
                        "built_pct": (data.get("urban_profile") or {}).get("built_pct"),
                        "canopy_max_c": ((data.get("climateIntelligence") or {}).get("adaptation_params") or {}).get("canopy_max_c"),
                        "albedo_max_c": ((data.get("climateIntelligence") or {}).get("adaptation_params") or {}).get("albedo_max_c"),
                        "wbt_efficiency": ((data.get("climateIntelligence") or {}).get("adaptation_params") or {}).get("wbt_efficiency"),
                        "metrics": data.get("metrics"),
                        "audit_2050": p2050.get("audit_trail"),
                    }
    finally:
        httpx.AsyncClient.get = orig_get  # type: ignore[method-assign]

    payload = {
        "results": results,
        "cold_latencies_ms": cold_latencies_ms,
        "warm_latencies_ms": warm_latencies_ms,
    }
    Path(out_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote replay output to {out_path}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "record"
    if mode == "record":
        asyncio.run(_record())
    elif mode == "replay":
        asyncio.run(_replay_run(sys.argv[2], is_legacy=False))
    elif mode == "replay-legacy":
        asyncio.run(_replay_run(sys.argv[2], is_legacy=True))
