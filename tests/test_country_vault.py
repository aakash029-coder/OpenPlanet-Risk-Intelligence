"""Unit tests for the ~218-country empirical vault (Upgrade 2)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.science.climate_regimes import get_climate_regime
from climate_engine.services.country_vault import (
    compute_adaptation_capex_usd,
    get_city_ac_estimate,
    get_country_entry,
    get_ppp_price_level_ratio,
    get_urban_outdoor_labor_share,
    get_vault_metadata,
)

ROOT = Path(__file__).resolve().parents[1]
VAULT_PATH = ROOT / "climate_engine" / "data" / "country_vault.json"


def test_country_vault_coverage_and_years() -> None:
    assert VAULT_PATH.exists(), "country_vault.json must exist offline"
    raw = json.loads(VAULT_PATH.read_text(encoding="utf-8"))
    countries = raw["countries"]
    assert len(countries) >= 170, f"Expected >=170 ISO3 countries, got {len(countries)}"

    n_ilostat = sum(1 for r in countries.values() if r.get("urban_outdoor_labor_share") is not None)
    n_ppp = sum(1 for r in countries.values() if r.get("ppp_price_level_ratio") is not None)
    n_ac = sum(1 for r in countries.values() if r.get("ac_national_pct") is not None)
    assert n_ilostat >= 170
    assert n_ppp >= 170
    assert n_ac >= 50

    for iso3, rec in countries.items():
        if rec.get("urban_outdoor_labor_share") is not None:
            assert isinstance(rec.get("emp_year"), int) and rec["emp_year"] >= 2015, iso3
            assert 0.06 <= rec["urban_outdoor_labor_share"] <= 0.48, iso3
        if rec.get("ppp_price_level_ratio") is not None:
            assert isinstance(rec.get("ppp_year"), int) and rec["ppp_year"] >= 2015, iso3
            assert rec["ppp_price_level_ratio"] > 0, iso3
        if rec.get("ac_national_pct") is None:
            assert rec.get("ac_source") == "modelled_income_regime", iso3

    meta = get_vault_metadata()
    assert meta["coverage"]["total_countries"] == len(countries)


def test_rural_agriculture_trap_avoided_for_india() -> None:
    ind = get_country_entry("IND")
    assert ind is not None
    assert ind["emp_agriculture_pct"] > 35.0
    share, src, yr = get_urban_outdoor_labor_share("IND", gdp_per_capita=2700.0)
    assert 0.15 <= share <= 0.32, f"India urban labor share {share} outside [0.15, 0.32]"
    assert "ILOSTAT/WDI" in src
    assert isinstance(yr, int) and yr >= 2015

    # Developed service economies stay cleanly below India
    usa_share, _, _ = get_urban_outdoor_labor_share("USA", gdp_per_capita=82000.0)
    swe_share, _, _ = get_urban_outdoor_labor_share("SWE", gdp_per_capita=56000.0)
    assert 0.12 <= usa_share <= 0.25
    assert 0.12 <= swe_share <= 0.25
    assert usa_share < share and swe_share < share


def test_metro_ac_scaling_mumbai_vs_smaller_indian_city() -> None:
    regime = get_climate_regime("Am")
    mumbai = get_city_ac_estimate("IND", city_gdp_per_capita=7500.0, regime=regime)
    small_city = get_city_ac_estimate("IND", city_gdp_per_capita=1800.0, regime=regime)

    assert mumbai["ac_source"] == "iea_pavanello_city_gdp"
    assert mumbai["ac_source_label"] == "IEA/Pavanello Country + City GDP"
    assert mumbai["ac_ownership_est"] > small_city["ac_ownership_est"]
    assert 0.02 <= small_city["ac_ownership_est"] <= 0.95
    assert 0.02 <= mumbai["ac_ownership_est"] <= 0.95

    # Country without published IEA/Pavanello anchor falls back honestly
    unanchored = get_city_ac_estimate("NPL", city_gdp_per_capita=1500.0, regime=regime)
    assert unanchored["ac_source"] == "modelled_income_regime"
    assert unanchored["ac_national_pct"] is None


def test_economics_breakdown_wires_country_vault_provenance() -> None:
    bd = compute_hybrid_economic_breakdown(
        city_gdp=120e9,
        t_mean=27.8,
        tx5d=38.5,
        hw_days=24.0,
        gdp_per_capita=8000.0,
        wbt_max_c=29.2,
        koppen_code="Am",
        built_up_pct=65.0,
        iso3="IND",
    )
    assert "ILOSTAT/WDI" in str(bd["outdoor_labor_source"])
    assert bd["ac_source"] == "iea_pavanello_city_gdp"
    assert 0.15 <= float(bd["s_outdoor"]) <= 0.32
    assert float(bd["total_loss_usd"]) > 0


def test_ppp_price_level_ratios_and_python_ts_capex_parity() -> None:
    ind_ppp, ind_yr, _, ind_fb = get_ppp_price_level_ratio("IND")
    usa_ppp, usa_yr, _, usa_fb = get_ppp_price_level_ratio("USA")
    deu_ppp, deu_yr, _, deu_fb = get_ppp_price_level_ratio("DEU")
    miss_ppp, miss_yr, _, miss_fb = get_ppp_price_level_ratio("ZZZ")

    assert not ind_fb and ind_yr is not None and 0.22 <= ind_ppp < 0.50
    assert not usa_fb and usa_yr is not None and 0.95 <= usa_ppp <= 1.05
    assert not deu_fb and deu_yr is not None and 0.70 <= deu_ppp <= 1.15
    assert miss_fb and miss_yr is None and miss_ppp == 1.0

    # Clamping safety on extreme low-ratio countries (e.g. EGY/NGA)
    egy_ppp, _, _, _ = get_ppp_price_level_ratio("EGY")
    assert egy_ppp >= 0.22

    # Exact parity with frontend/src/lib/adaptationPhysics.ts (when frontend deps are installed)
    py_capex = compute_adaptation_capex_usd(
        canopy_pct=15.0,
        albedo_pct=20.0,
        population=12_000_000,
        gdp_usd=100e9,
        ppp_price_level_ratio=ind_ppp,
    )
    expected_capex = (15.0 * 12_000_000 * 2.5 * 0.5 + 0.20 * 100e9 * 0.08 * 0.3) * ind_ppp
    assert abs(py_capex - expected_capex) < 1e-4

    if (ROOT / "frontend" / "node_modules" / "typescript").exists():
        script = (
            "import fs from 'node:fs'; import ts from 'typescript';"
            "const src = fs.readFileSync('src/lib/adaptationPhysics.ts', 'utf8');"
            "const js = ts.transpileModule(src, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;"
            "const mod = {}; new Function('exports', js)(mod);"
            f"console.log(mod.computeAdaptationCapexUsd({{canopyPct:15,albedoPct:20,population:12000000,gdpUsd:100e9,pppPriceLevelRatio:{ind_ppp}}}).totalCapexUsd);"
        )
        out = subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=ROOT / "frontend", text=True).strip()
        ts_capex = float(out)
        assert abs(py_capex - ts_capex) < 1e-4, f"Python capex {py_capex} != TS capex {ts_capex}"
