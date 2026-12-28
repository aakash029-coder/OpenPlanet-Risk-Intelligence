"""12-archetype end-to-end single-source-of-truth parity test (API <-> PDF).

Covers extreme global urban archetypes offline via climate_cube_11k.parquet:
- Hot semi-arid with TXx overlap (Ahmedabad)
- Tropical overlap case (Anlong Veng)
- Mid-altitude subtropical (Kathmandu)
- Cold high-altitude low-Rx1day (Lhasa)
- Subarctic continental (Yakutsk)
- Equatorial humid island (Singapore)
- Temperate maritime (London)
- Coastal tropical megacity (Lagos)
- Hot desert (Phoenix)
- Southern-hemisphere subtropical (Sao Paulo)
- Coastal high-density megacity (Mumbai)
- Small/low-GDP city with missing Aqueduct water-stress coverage (picked dynamically)
"""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader

from climate_engine.api.compute import compute_city_projection
from climate_engine.reporting.pdf_service import generate_dossier_pdf
from climate_engine.services.socioeconomic.ucdb_store import get_ucdb_store

DATA_DIR = Path(__file__).resolve().parent.parent / "climate_engine" / "data"
CUBE_PATH = DATA_DIR / "climate_cube_11k.parquet"
CITIES_PATH = DATA_DIR / "cities_11k.parquet"


def _pick_missing_aqueduct_city() -> tuple[str, float, float]:
    store = get_ucdb_store()
    assert store.rows
    candidates = [
        r for r in store.rows
        if r.get("water_stress_status") == "unknown" or r.get("water_stress_score") is None
    ]
    assert candidates, "Expected at least one city without Aqueduct coverage"
    candidates.sort(key=lambda r: float(r.get("pop_2025") or 1e9))
    c = candidates[0]
    return str(c["city_name"]), float(c["lat"]), float(c["lng"])


ARCHETYPES = [
    ("Ahmedabad", 23.0225, 72.5714),
    ("Anlong Veng", 14.2333, 104.0833),
    ("Kathmandu", 27.7172, 85.3240),
    ("Lhasa", 29.6525, 91.1721),
    ("Yakutsk", 62.0355, 129.6755),
    ("Singapore", 1.3521, 103.8198),
    ("London", 51.5074, -0.1278),
    ("Lagos", 6.5244, 3.3792),
    ("Phoenix", 33.4484, -112.0740),
    ("Sao Paulo", -23.5505, -46.6333),
    ("Mumbai", 19.0760, 72.8777),
]


@pytest.mark.skipif(
    not (CUBE_PATH.exists() and CITIES_PATH.exists()),
    reason="local 11k parquet files not present",
)
def test_12_archetypes_contract_and_monotonicity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    all_archetypes = [*ARCHETYPES, _pick_missing_aqueduct_city()]

    async def _run() -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for name, lat, lng in all_archetypes:
            res = await compute_city_projection(
                city=name, lat=lat, lng=lng, ssp="SSP2-4.5", year=2050,
                canopy=0, cool_roof=0, include_hex=False, include_eras=False, include_ai=False,
            )
            out[name] = res
        return out

    results = asyncio.run(_run())
    assert len(results) == 12

    for name, res in results.items():
        ap = res.get("adaptation_presets")
        dc = res.get("display_contract")
        assert isinstance(ap, dict) and {"baseline", "partial", "max_feasible"} <= set(ap.keys()), f"{name}: missing adaptation_presets"
        assert isinstance(dc, dict), f"{name}: missing display_contract"
        for k in ("economic_scope_short", "economic_scope_long", "adaptation_strategy_title", "ceiling_remaining_risk_note"):
            assert str(dc.get(k) or "").strip(), f"{name}: blank display_contract.{k}"
        assert isinstance(dc.get("has_txx_overlap"), bool), f"{name}: non-bool has_txx_overlap"
        assert isinstance(dc.get("infra_only_proxy"), bool), f"{name}: non-bool infra_only_proxy"

        b, p, m = ap["baseline"], ap["partial"], ap["max_feasible"]
        assert m["peak_txx_c"] <= p["peak_txx_c"] <= b["peak_txx_c"] + 1e-6, f"{name}: TXx non-monotonic"
        assert m["wbt_max_c"] <= p["wbt_max_c"] <= b["wbt_max_c"] + 1e-6, f"{name}: WBT non-monotonic"
        assert m["hw_days"] <= p["hw_days"] <= b["hw_days"] + 1e-6, f"{name}: HW non-monotonic"
        assert m["deaths"] <= p["deaths"] <= b["deaths"], f"{name}: deaths non-monotonic"
        assert m["economic_loss_usd"] <= p["economic_loss_usd"] <= b["economic_loss_usd"] + 1e-2, f"{name}: loss non-monotonic"

        # Zero stale 7-model / HighResMIP labels on cube-backed runs
        tgt = next(r for r in res["projections"] if r["year"] == 2050)
        if str(tgt.get("source", "")).startswith("openplanet_cube_"):
            assert "HighResMIP" not in str(res["confidence"]["label"]), f"{name}: stale HighResMIP label"
            assert "7-Model" not in str(res["confidence"]["label"]), f"{name}: stale 7-Model label"
            assert res["ensemble_spread"]["spread_method"] == "nex_gddp_cmip6_v2_intermodel_p10_p90"

    # Specific Lhasa checks (cold high-altitude, low Rx1day)
    lhasa = results["Lhasa"]
    assert float(lhasa["country_vault"]["ac_ownership_est"]) <= 0.12 + 1e-9
    assert "sponge" not in lhasa["display_contract"]["adaptation_strategy_title"].lower()
    assert "passive ventilation" in lhasa["display_contract"]["ceiling_remaining_risk_note"].lower()
    assert lhasa["display_contract"]["infra_only_proxy"] is True

    # Verify preset max_feasible matches direct compute(max_c, max_r) for Lhasa & Ahmedabad
    async def _check_direct(city: str, lat: float, lng: float) -> None:
        base = results[city]
        mf = base["adaptation_presets"]["max_feasible"]
        direct = await compute_city_projection(
            city=city, lat=lat, lng=lng, ssp="SSP2-4.5", year=2050,
            canopy=mf["canopy_pct"], cool_roof=mf["albedo_pct"],
            include_hex=False, include_eras=False, include_ai=False,
        )
        dt = next(r for r in direct["projections"] if r["year"] == 2050)
        assert dt["attributable_deaths"] == mf["deaths"], f"{city}: direct deaths {dt['attributable_deaths']} != preset {mf['deaths']}"
        assert abs(float(direct["cooling_offset_c"]) - float(mf["cooling_c"])) <= 0.011

    asyncio.run(_check_direct("Lhasa", 29.6525, 91.1721))
    asyncio.run(_check_direct("Ahmedabad", 23.0225, 72.5714))


@pytest.mark.skipif(
    not (CUBE_PATH.exists() and CITIES_PATH.exists()),
    reason="local 11k parquet files not present",
)
def test_sampled_pdf_parity_lhasa_and_ahmedabad(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIMATE_CUBE_ENABLED", "1")
    # Use a tiny valid 1x1 PNG data URL so PDF renders cleanly & fast with zero network fetches
    tiny_png = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
    )

    async def _render_city(name: str, lat: float, lng: float) -> tuple[dict[str, Any], list[str]]:
        res = await compute_city_projection(
            city=name, lat=lat, lng=lng, ssp="SSP2-4.5", year=2050,
            canopy=0, cool_roof=0, include_hex=False, include_eras=False, include_ai=False,
        )
        pdf_bytes, _filename = await generate_dossier_pdf(
            city=name,
            lat=lat,
            lng=lng,
            ssp="SSP2-4.5",
            year=2050,
            canopy_pct=0.0,
            cool_roof_pct=0.0,
            cover_map_data_url=tiny_png,
            h3_map_data_url=tiny_png,
        )
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [(p.extract_text() or "") for p in reader.pages]
        return res, pages

    os.environ["CLIMATE_CUBE_ENABLED"] = "1"
    lhasa_res, lhasa_pages = asyncio.run(_render_city("Lhasa", 29.6525, 91.1721))
    ahm_res, ahm_pages = asyncio.run(_render_city("Ahmedabad", 23.0225, 72.5714))

    assert len(lhasa_pages) <= 12, f"Lhasa PDF overflowed to {len(lhasa_pages)} pages"
    assert len(ahm_pages) <= 12, f"Ahmedabad PDF overflowed to {len(ahm_pages)} pages"

    lhasa_all = "\n".join(lhasa_pages)
    ahm_all = "\n".join(ahm_pages)

    # Table 1 wording reflects infra_only_proxy on Lhasa vs direct labor/macro on Ahmedabad
    assert "infra-stress proxy" in lhasa_all.lower()
    assert "Direct labor & acute/macro economic loss" in ahm_all

    # Conditional Page 5 overlap sentence (note: Page 10 Methodology carries general disclosure)
    overlap_phrase = "Single-day TXx medians can overlap at 2030 and 2050"
    assert lhasa_res["display_contract"]["has_txx_overlap"] is False
    assert all(overlap_phrase not in pg for pg in lhasa_pages)
    assert ahm_res["display_contract"]["has_txx_overlap"] is True
    assert any(overlap_phrase in pg for pg in ahm_pages)

    # Lhasa PDF carries max_feasible deaths avoided from single-source contract
    mf = lhasa_res["adaptation_presets"]["max_feasible"]
    assert f"{mf['deaths_avoided_pct']:.1f}%" in lhasa_all
