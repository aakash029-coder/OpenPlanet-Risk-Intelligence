#!/usr/bin/env python3
"""
examples/run_local_demo.py — Offline reproducible OpenPlanet Science v2 demo.

Runs the canonical production projection engine (`compute_city_projection`)
entirely locally with ZERO network calls, ZERO API keys, and ZERO hosted URLs
by replaying committed recorded upstream ERA5, CMIP6 (7-model HighResMIP
fallback fixtures; production uses the offline 12-model NEX-GDDP-CMIP6 v2.0 cube),
and elevation payloads from `tests/fixtures/phase1b_upstream_recordings.json`
together with bundled sample socioeconomic records for 3 reference cities
(Chennai, Cairo, Pune).

Usage:
    python examples/run_local_demo.py
    python examples/run_local_demo.py --year 2050 --ssp SSP2-4.5 --canopy 10 --albedo 11
    python examples/run_local_demo.py --out /tmp/openplanet_demo.json --check
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

# Guarantee strictly offline execution before any climate_engine module loads.
os.environ["CLIMATE_CUBE_ENABLED"] = "0"

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURE_PATH = ROOT / "tests" / "fixtures" / "phase1b_upstream_recordings.json"

# Bundled sample metadata for the 3 recorded offline cities (works in a fresh clone
# even without downloading the full 11,117-city R2 parquet file).
SAMPLE_CITIES: list[dict[str, Any]] = [
    {
        "city": "Chennai, India",
        "city_name": "Chennai",
        "country_name": "India",
        "iso2": "IN",
        "iso3": "IND",
        "lat": 13.0399,
        "lng": 80.1949,
        "elevation": 16.0,
        "pop": 11_466_400,
        "gdp_usd": 66_655_019_077.0,
        "death_rate": 6.644,
        "koppen": "Aw",
        "koppen_label": "Tropical Savanna",
        "built_pct": 68.0,
        "water_stress_score": 4.2,
        "water_stress_label": "Extremely High (>80%)",
        "max_canopy_cap": 10.0,
        "roof_cap": 0.11,
        "hospitals_per_100k": 2.4,
        "hdi_2020": 0.692,
        "ucdb_id": 8500,
    },
    {
        "city": "Cairo, Egypt",
        "city_name": "Cairo",
        "country_name": "Egypt",
        "iso2": "EG",
        "iso3": "EGY",
        "lat": 30.0690,
        "lng": 31.2552,
        "elevation": 23.0,
        "pop": 25_230_324,
        "gdp_usd": 58_678_261_715.0,
        "death_rate": 5.31,
        "koppen": "BWh",
        "koppen_label": "Hot Desert",
        "built_pct": 54.0,
        "water_stress_score": 4.9,
        "water_stress_label": "Extremely High (>80%)",
        "max_canopy_cap": 10.0,
        "roof_cap": 0.27,
        "hospitals_per_100k": 1.3,
        "hdi_2020": 0.728,
        "ucdb_id": 4605,
    },
    {
        "city": "Pune, India",
        "city_name": "Pune",
        "country_name": "India",
        "iso2": "IN",
        "iso3": "IND",
        "lat": 18.5204,
        "lng": 73.8567,
        "elevation": 560.0,
        "pop": 7_450_000,
        "gdp_usd": 49_200_000_000.0,
        "death_rate": 6.644,
        "koppen": "BSh",
        "koppen_label": "Hot Semi-Arid",
        "built_pct": 46.0,
        "water_stress_score": 3.6,
        "water_stress_label": "High (40-80%)",
        "max_canopy_cap": 15.0,
        "roof_cap": 0.23,
        "hospitals_per_100k": 2.9,
        "hdi_2020": 0.701,
        "ucdb_id": 8911,
    },
]


from urllib.parse import parse_qsl, urlsplit


def _canonical_url_key(raw_url: str) -> tuple[str, str, str, tuple[tuple[str, str], ...]]:
    parts = urlsplit(raw_url)
    norm_pairs = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        if k in ("latitude", "longitude"):
            try:
                v = f"{float(v):.4f}"
            except ValueError:
                pass
        norm_pairs.append((k, v))
    return (parts.scheme, parts.netloc, parts.path, tuple(sorted(norm_pairs)))


def _build_replay_transport(recordings: dict[str, dict[str, Any]]) -> httpx.MockTransport:
    indexed = {_canonical_url_key(k): v for k, v in recordings.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        hit = indexed.get(_canonical_url_key(url))
        if hit is not None:
            raw_body = hit["body"]
            content = raw_body.encode("utf-8") if isinstance(raw_body, str) else json.dumps(raw_body).encode("utf-8")
            return httpx.Response(
                status_code=int(hit.get("status_code", 200)),
                headers={"content-type": hit.get("content_type", "application/json")},
                content=content,
            )
        raise RuntimeError(f"Offline demo blocked unexpected live HTTP call: {url}")

    return httpx.MockTransport(handler)


def _sample_socio(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "population": cfg["pop"],
        "city_gdp_usd": cfg["gdp_usd"],
        "gdp_per_capita": cfg["gdp_usd"] / cfg["pop"],
        "country_code": cfg["iso2"],
        "vulnerability_multiplier": 1.0,
        "vulnerability_components": {
            "gdp_ac_factor": 1.0,
            "demographic_elderly_factor": 1.0,
            "healthcare_capacity_factor": 1.0,
        },
        "_geocoder_source": "ghs_ucdb_r2024a",
        "_gdp_is_proxy": False,
        "urban_profile": {
            "ucdb_id": cfg["ucdb_id"],
            "city_name": cfg["city_name"],
            "country_name": cfg["country_name"],
            "iso3": cfg["iso3"],
            "pop_2025": cfg["pop"],
            "built_pct": cfg["built_pct"],
            "koppen_code": cfg["koppen"],
            "koppen_label": cfg["koppen_label"],
            "water_stress_score": cfg["water_stress_score"],
            "water_stress_status": "known",
            "water_stress_label": cfg["water_stress_label"],
            "max_feasible_canopy_increase_pct": cfg["max_canopy_cap"],
            "paintable_roof_fraction_cap": cfg["roof_cap"],
            "canopy_water_warning": cfg["water_stress_score"] >= 3.0,
            "hospitals_per_100k": cfg["hospitals_per_100k"],
            "hdi_2020": cfg["hdi_2020"],
        },
    }


async def run_demo(year: int, ssp: str, canopy: float, albedo: float) -> list[dict[str, Any]]:
    from climate_engine.api.compute import compute_city_projection
    from climate_engine.services.socioeconomic.geocoding import GeocodingResult

    recordings = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    transport = _build_replay_transport(recordings)
    real_async_client = httpx.AsyncClient

    def offline_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        kwargs.pop("trust_env", None)
        return real_async_client(*args, **kwargs)

    class _OfflineUcdbStub:
        """Prevents any R2 download of cities_11k.parquet during offline demo runs."""

        def lookup_by_coords(self, _lat: float, _lng: float, **_kwargs: Any) -> None:
            return None

    rows: list[dict[str, Any]] = []
    with (
        patch("httpx.AsyncClient", side_effect=offline_client),
        patch("climate_engine.services.cmip6_service.disk_get", return_value=None),
        patch("climate_engine.services.cmip6_service.disk_set", return_value=None),
        patch("climate_engine.services.historical_service.disk_get", return_value=None),
        patch("climate_engine.services.historical_service.disk_set", return_value=None),
        patch(
            "climate_engine.services.socioeconomic.ucdb_store.get_ucdb_store",
            return_value=_OfflineUcdbStub(),
        ),
    ):
        for cfg in SAMPLE_CITIES:
            geo = GeocodingResult(
                city_population=cfg["pop"],
                country_code=cfg["iso2"],
                latitude=cfg["lat"],
                longitude=cfg["lng"],
                elevation=cfg["elevation"],
                elevation_source="sample_fixture",
                source="city_coords_vault",
            )
            socio = _sample_socio(cfg)
            with (
                patch("climate_engine.api.compute.geocode_city", new=AsyncMock(return_value=geo)),
                patch("climate_engine.api.compute.fetch_live_socioeconomics", new=AsyncMock(return_value=socio)),
                patch("climate_engine.api.compute._fetch_worldbank_death_rate", new=AsyncMock(return_value=cfg["death_rate"])),
            ):
                base = await compute_city_projection(
                    city=cfg["city"],
                    lat=cfg["lat"],
                    lng=cfg["lng"],
                    ssp=ssp,
                    year=year,
                    canopy=0.0,
                    cool_roof=0.0,
                    elevation=cfg["elevation"],
                    include_hex=False,
                    include_ai=False,
                    include_eras=True,
                )
                mit = await compute_city_projection(
                    city=cfg["city"],
                    lat=cfg["lat"],
                    lng=cfg["lng"],
                    ssp=ssp,
                    year=year,
                    canopy=canopy,
                    cool_roof=albedo,
                    elevation=cfg["elevation"],
                    include_hex=False,
                    include_ai=False,
                    include_eras=True,
                )

            bp = next(p for p in base["projections"] if p["year"] == year)
            mp = next(p for p in mit["projections"] if p["year"] == year)
            rows.append({
                "city": cfg["city"],
                "year": year,
                "ssp": ssp,
                "koppen": cfg["koppen"],
                "baseline": {
                    "peak_txx_c": bp["peak_txx_c"],
                    "peak_tx5d_c": bp["peak_tx5d_c"],
                    "wbt_max_c": bp["wbt_max_c"],
                    "heatwave_days": bp["heatwave_days"],
                    "attributable_deaths": bp["attributable_deaths"],
                    "economic_loss_usd": round(bp["economic_decay_usd"]),
                    "loss_label": bp["loss_label"],
                },
                "mitigated": {
                    "canopy_pct": canopy,
                    "albedo_pct": albedo,
                    "cooling_c": mit["cooling_offset_c"],
                    "peak_txx_c": mp["peak_txx_c"],
                    "wbt_max_c": mp["wbt_max_c"],
                    "heatwave_days": mp["heatwave_days"],
                    "attributable_deaths": mp["attributable_deaths"],
                    "economic_loss_usd": round(mp["economic_decay_usd"]),
                },
                "data_lineage": base["metadata"]["data_lineage"],
            })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Run OpenPlanet Science v2 offline using bundled real ERA5/CMIP6 fixtures.")
    parser.add_argument("--year", type=int, default=2050, choices=[2030, 2040, 2050])
    parser.add_argument("--ssp", type=str, default="SSP2-4.5")
    parser.add_argument("--canopy", type=float, default=10.0)
    parser.add_argument("--albedo", type=float, default=11.0)
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path")
    parser.add_argument("--check", action="store_true", help="Assert physical invariants (for CI)")
    args = parser.parse_args()

    if not FIXTURE_PATH.exists():
        raise SystemExit(f"Sample fixture missing: {FIXTURE_PATH}")

    rows = asyncio.run(run_demo(args.year, args.ssp, args.canopy, args.albedo))

    print(f"OpenPlanet Science v2 — Offline Reproducible Demo ({args.year} · {args.ssp} · +{args.canopy:g}% canopy / +{args.albedo:g}% albedo)")
    print("Source: tests/fixtures/phase1b_upstream_recordings.json (zero network calls, zero API keys)")
    print("-" * 108)
    print(f"{'City':<18} {'TXx (°C)':>13} {'WBT (°C)':>13} {'HW d/yr':>10} {'Deaths/yr':>14} {'Loss ($M/yr)':>16} {'Cool':>7}")
    print("-" * 108)
    for r in rows:
        b, m = r["baseline"], r["mitigated"]
        print(
            f"{r['city']:<18} "
            f"{b['peak_txx_c']:>5.1f}->{m['peak_txx_c']:<5.1f} "
            f"{b['wbt_max_c']:>5.1f}->{m['wbt_max_c']:<5.1f} "
            f"{b['heatwave_days']:>4}->{m['heatwave_days']:<4} "
            f"{b['attributable_deaths']:>6,}->{m['attributable_deaths']:<6,} "
            f"{b['economic_loss_usd']/1e6:>7.1f}->{m['economic_loss_usd']/1e6:<7.1f} "
            f"{m['cooling_c']:>5.2f}°"
        )
    print("-" * 108)

    if args.check:
        for r in rows:
            b, m = r["baseline"], r["mitigated"]
            assert r["data_lineage"] == "empirical_api", f"Expected empirical_api lineage for {r['city']}"
            assert b["peak_txx_c"] >= b["peak_tx5d_c"] >= b["wbt_max_c"]
            assert m["peak_txx_c"] <= b["peak_txx_c"]
            assert m["wbt_max_c"] <= b["wbt_max_c"]
            assert m["attributable_deaths"] <= b["attributable_deaths"]
            assert m["economic_loss_usd"] <= b["economic_loss_usd"]
        print("OK: All offline demo physical invariants passed.")

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote JSON output to {args.out}")


if __name__ == "__main__":
    main()
