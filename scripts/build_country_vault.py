#!/usr/bin/env python3
"""
scripts/build_country_vault.py — Reproducible builder for climate_engine/data/country_vault.json.

Fetches real country-level series from the free, keyless World Bank v2 API
(CC BY 4.0) covering ~200+ sovereign countries & economies, keeping each country's
most recent non-null observation AND exact indicator year:

  1. Sectoral Employment (ILOSTAT modeled estimates via WDI):
       - SL.IND.EMPL.ZS  Industry (% of total employment)
       - SL.SRV.EMPL.ZS  Services (% of total employment)
       - SL.AGR.EMPL.ZS  Agriculture (% of total employment)
     Derived `urban_outdoor_labor_share` uses ONLY the non-agricultural economy
     (avoiding the rural agriculture trap in metro cities):
       non_agr = max(ind + srv, 1.0)
       urban_outdoor_labor_share = clamp(
           0.55 * (ind / non_agr) + 0.10 * (srv / non_agr), 0.06, 0.48
       )

  2. PPP Price Level Ratio (World Bank ICP / WDI):
       - PA.NUS.PPP / PA.NUS.FCRF (same calendar year, US = 1.0; exact
         definition of archived PA.NUS.PPPC.RF)

  3. Demographic & Healthcare Capacity (WDI, unified with socio_vault.json):
       - SP.POP.65UP.TO.ZS  Population ages 65+ (% of total)
       - SH.MED.PHYS.ZS     Physicians (per 1,000 people)
       - SP.DYN.CDRT.IN     Crude death rate (per 1,000 people)
       - NY.GDP.PCAP.CD     GDP per capita (current USD)

  4. Empirical Residential Air Conditioning Ownership Benchmarks:
     Published national survey anchors from IEA (The Future of Cooling, 2018;
     IEA Tracking Cooling) and Pavanello et al. (2021, Nature Communications).
     Countries without a published survey anchor remain `ac_national_pct: null`
     with `ac_source: "modelled_income_regime"` (no fabricated survey values).

Usage:
    .venv/bin/python scripts/build_country_vault.py
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "climate_engine" / "data" / "country_vault.json"

WB_BASE = "https://api.worldbank.org/v2"
HEADERS = {"User-Agent": "OpenPlanet-Risk-Engine/2.4 (Academic Research; CC-BY-4.0)"}

INDICATORS: dict[str, tuple[str, str]] = {
    "SL.IND.EMPL.ZS": ("emp_industry_pct", "emp_ind_year"),
    "SL.SRV.EMPL.ZS": ("emp_services_pct", "emp_srv_year"),
    "SL.AGR.EMPL.ZS": ("emp_agriculture_pct", "emp_agr_year"),
    "SP.POP.65UP.TO.ZS": ("age_65_plus_pct", "age_65_year"),
    "SH.MED.PHYS.ZS": ("physicians_per_1k", "physicians_year"),
    "SP.DYN.CDRT.IN": ("crude_death_rate", "cdr_year"),
    "NY.GDP.PCAP.CD": ("national_gdp_per_capita_usd", "gdp_year"),
}

# Published national residential AC ownership shares (fraction 0..1) from:
#   - IEA (2018), The Future of Cooling (OECD/IEA) & IEA Tracking Cooling
#   - Pavanello et al. (2021), Nature Communications (doi:10.1038/s41467-021-26592-2)
# Only countries with published national benchmarks are listed here.
# All other countries stay `ac_national_pct: null`, `ac_source: "modelled_income_regime"`.
IEA_PAVANELLO_AC_BENCHMARKS: dict[str, tuple[float, str]] = {
    # East & Southeast Asia
    "JPN": (0.91, "iea_pavanello_national"),
    "KOR": (0.86, "iea_pavanello_national"),
    "TWN": (0.93, "iea_pavanello_national"),
    "SGP": (0.78, "iea_pavanello_national"),
    "HKG": (0.90, "iea_pavanello_national"),
    "CHN": (0.60, "iea_pavanello_national"),
    "MYS": (0.45, "iea_pavanello_national"),
    "THA": (0.28, "iea_pavanello_national"),
    "VNM": (0.21, "iea_pavanello_national"),
    "PHL": (0.14, "iea_pavanello_national"),
    "IDN": (0.09, "iea_pavanello_national"),
    # South Asia
    "IND": (0.08, "iea_pavanello_national"),
    "PAK": (0.06, "iea_pavanello_national"),
    "BGD": (0.04, "iea_pavanello_national"),
    "LKA": (0.05, "iea_pavanello_national"),
    # Middle East & North Africa
    "ARE": (0.92, "iea_pavanello_national"),
    "QAT": (0.93, "iea_pavanello_national"),
    "KWT": (0.90, "iea_pavanello_national"),
    "BHR": (0.88, "iea_pavanello_national"),
    "OMN": (0.82, "iea_pavanello_national"),
    "SAU": (0.63, "iea_pavanello_national"),
    "ISR": (0.92, "iea_pavanello_national"),
    "EGY": (0.13, "iea_pavanello_national"),
    "TUR": (0.22, "iea_pavanello_national"),
    "MAR": (0.12, "iea_pavanello_national"),
    "DZA": (0.22, "iea_pavanello_national"),
    "TUN": (0.22, "iea_pavanello_national"),
    # Americas
    "USA": (0.90, "iea_pavanello_national"),
    "CAN": (0.61, "iea_pavanello_national"),
    "MEX": (0.16, "iea_pavanello_national"),
    "BRA": (0.16, "iea_pavanello_national"),
    "ARG": (0.37, "iea_pavanello_national"),
    "CHL": (0.06, "iea_pavanello_national"),
    "COL": (0.06, "iea_pavanello_national"),
    "PER": (0.04, "iea_pavanello_national"),
    # Europe
    "ITA": (0.40, "iea_pavanello_national"),
    "ESP": (0.35, "iea_pavanello_national"),
    "GRC": (0.62, "iea_pavanello_national"),
    "PRT": (0.18, "iea_pavanello_national"),
    "FRA": (0.25, "iea_pavanello_national"),
    "DEU": (0.13, "iea_pavanello_national"),
    "AUT": (0.08, "iea_pavanello_national"),
    "CHE": (0.08, "iea_pavanello_national"),
    "NLD": (0.09, "iea_pavanello_national"),
    "BEL": (0.08, "iea_pavanello_national"),
    "GBR": (0.05, "iea_pavanello_national"),
    "IRL": (0.03, "iea_pavanello_national"),
    "SWE": (0.06, "iea_pavanello_national"),
    "NOR": (0.06, "iea_pavanello_national"),
    "FIN": (0.07, "iea_pavanello_national"),
    "DNK": (0.05, "iea_pavanello_national"),
    "POL": (0.08, "iea_pavanello_national"),
    "ROU": (0.24, "iea_pavanello_national"),
    "HUN": (0.21, "iea_pavanello_national"),
    "RUS": (0.14, "iea_pavanello_national"),
    # Oceania
    "AUS": (0.74, "iea_pavanello_national"),
    "NZL": (0.22, "iea_pavanello_national"),
    # Sub-Saharan Africa
    "ZAF": (0.06, "iea_pavanello_national"),
    "NGA": (0.05, "iea_pavanello_national"),
    "KEN": (0.03, "iea_pavanello_national"),
    "GHA": (0.05, "iea_pavanello_national"),
    "ETH": (0.01, "iea_pavanello_national"),
}


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def compute_urban_outdoor_labor_share(ind_pct: float, srv_pct: float) -> float:
    """
    Compute non-agricultural urban outdoor/heat-exposed labor share.

    Excludes agricultural employment so national rural farming shares never
    inflate metropolitan WBGT productivity losses.
    """
    non_agr = max(ind_pct + srv_pct, 1.0)
    ind_urban_share = ind_pct / non_agr
    srv_urban_share = srv_pct / non_agr
    raw = 0.55 * ind_urban_share + 0.10 * srv_urban_share
    return round(_clamp(raw, 0.06, 0.48), 4)


def _fetch_json(client: httpx.Client, url: str) -> Any:
    last_exc: Exception | None = None
    for attempt in range(1, 5):
        try:
            resp = client.get(url)
            if resp.status_code in (429, 502, 503, 504):
                wait = 2.0 * attempt
                print(f"  Retry {attempt}/4 HTTP {resp.status_code} for {url[:80]}... ({wait}s)", flush=True)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_exc = exc
            time.sleep(2.0 * attempt)
    raise RuntimeError(f"Failed fetching {url}: {last_exc}")


def fetch_countries(client: httpx.Client) -> dict[str, dict[str, str]]:
    """Return mapping ISO3 -> {name, iso2, region, income_level} for sovereign countries/economies."""
    payload = _fetch_json(client, f"{WB_BASE}/country/all?format=json&per_page=400")
    if not isinstance(payload, list) or len(payload) < 2:
        raise RuntimeError("Unexpected World Bank /country/all response structure.")
    out: dict[str, dict[str, str]] = {}
    for row in payload[1]:
        iso3 = str(row.get("id") or "").strip().upper()
        region_id = str((row.get("region") or {}).get("id") or "").strip().upper()
        if len(iso3) != 3 or region_id == "NA":
            continue
        out[iso3] = {
            "name": str(row.get("name") or "").strip(),
            "iso2": str(row.get("iso2Code") or "").strip().upper(),
            "region": str((row.get("region") or {}).get("value") or "").strip(),
            "income_level": str((row.get("incomeLevel") or {}).get("value") or "").strip(),
        }
    return out


def fetch_indicator_all_years(client: httpx.Client, code: str) -> dict[str, dict[int, float]]:
    """Fetch all non-null observations (mrv=10) keyed by ISO3 -> {year: value}."""
    url = f"{WB_BASE}/country/all/indicator/{code}?format=json&per_page=20000&mrv=10"
    payload = _fetch_json(client, url)
    if not isinstance(payload, list) or len(payload) < 2 or payload[1] is None:
        raise RuntimeError(f"Unexpected World Bank indicator response for {code}")
    meta = payload[0]
    pages = int(meta.get("pages") or 1)
    rows = list(payload[1])
    for pg in range(2, pages + 1):
        p = _fetch_json(client, f"{url}&page={pg}")
        if isinstance(p, list) and len(p) >= 2 and p[1]:
            rows.extend(p[1])

    out: dict[str, dict[int, float]] = {}
    for row in rows:
        iso3 = str(row.get("countryiso3code") or "").strip().upper()
        val = row.get("value")
        date_str = row.get("date")
        if len(iso3) != 3 or val is None or not date_str:
            continue
        try:
            fval = float(val)
            yr = int(date_str)
        except (TypeError, ValueError):
            continue
        out.setdefault(iso3, {})[yr] = fval
    return out


def fetch_indicator_latest(client: httpx.Client, code: str) -> dict[str, tuple[float, int]]:
    """Fetch most recent non-null value + exact year per ISO3 from World Bank v2 API."""
    all_yrs = fetch_indicator_all_years(client, code)
    latest: dict[str, tuple[float, int]] = {}
    for iso3, yr_map in all_yrs.items():
        if not yr_map:
            continue
        yr = max(yr_map.keys())
        latest[iso3] = (yr_map[yr], yr)
    return latest


def compute_ppp_price_level_ratios(
    ppp_by_iso: dict[str, dict[int, float]],
    fx_by_iso: dict[str, dict[int, float]],
) -> dict[str, tuple[float, int]]:
    """Compute same-year PA.NUS.PPP / PA.NUS.FCRF ratio (US = 1.0) per ISO3."""
    out: dict[str, tuple[float, int]] = {}
    for iso3, ppp_yrs in ppp_by_iso.items():
        fx_yrs = fx_by_iso.get(iso3) or {}
        common = sorted(
            (yr for yr in ppp_yrs if yr in fx_yrs and fx_yrs[yr] > 0 and ppp_yrs[yr] > 0),
            reverse=True,
        )
        if not common:
            continue
        best_yr = common[0]
        ratio = ppp_yrs[best_yr] / fx_yrs[best_yr]
        if 0.05 <= ratio <= 5.0:
            out[iso3] = (round(ratio, 4), best_yr)
    return out


def build_vault() -> dict[str, Any]:
    with httpx.Client(timeout=45.0, headers=HEADERS) as client:
        print("Fetching sovereign country metadata from World Bank v2 API...", flush=True)
        countries = fetch_countries(client)
        print(f"  -> {len(countries)} sovereign countries / economies", flush=True)

        series_data: dict[str, dict[str, tuple[float, int]]] = {}
        for code in INDICATORS:
            print(f"Fetching {code}...", flush=True)
            data = fetch_indicator_latest(client, code)
            series_data[code] = data
            print(f"  -> {len(data)} ISO3 observations", flush=True)
            time.sleep(0.35)

        print("Fetching PA.NUS.PPP & PA.NUS.FCRF for same-year PPP price level ratio...", flush=True)
        ppp_raw = fetch_indicator_all_years(client, "PA.NUS.PPP")
        time.sleep(0.35)
        fx_raw = fetch_indicator_all_years(client, "PA.NUS.FCRF")
        ppp_ratios = compute_ppp_price_level_ratios(ppp_raw, fx_raw)
        print(f"  -> {len(ppp_ratios)} ISO3 same-year PPP price level ratios", flush=True)

    entries: dict[str, dict[str, Any]] = {}
    all_iso3 = sorted(set(countries.keys()) | set(IEA_PAVANELLO_AC_BENCHMARKS.keys()))

    for iso3 in all_iso3:
        meta = countries.get(iso3)
        if meta is None and iso3 != "TWN":
            continue
        rec: dict[str, Any] = {
            "iso3": iso3,
            "name": meta["name"] if meta else "Taiwan",
            "iso2": meta["iso2"] if meta else "TW",
        }
        # Populate each indicator with its exact observation year
        ind_years: dict[str, int] = {}
        for code, (val_key, yr_key) in INDICATORS.items():
            obs = series_data[code].get(iso3)
            if obs is not None:
                val, yr = obs
                if code == "NY.GDP.PCAP.CD":
                    rec[val_key] = round(val, 2)
                else:
                    rec[val_key] = round(val, 3)
                rec[yr_key] = yr
                if code.startswith("SL."):
                    ind_years[code] = yr
            else:
                rec[val_key] = None
                rec[yr_key] = None

        # Same-year PPP price level ratio (PA.NUS.PPP / PA.NUS.FCRF)
        ppp_obs = ppp_ratios.get(iso3)
        if ppp_obs is not None:
            rec["ppp_price_level_ratio"] = ppp_obs[0]
            rec["ppp_year"] = ppp_obs[1]
        else:
            rec["ppp_price_level_ratio"] = None
            rec["ppp_year"] = None

        # Derive urban_outdoor_labor_share strictly from non-agricultural shares
        ind_v = rec.get("emp_industry_pct")
        srv_v = rec.get("emp_services_pct")
        if ind_v is not None and srv_v is not None and (ind_v + srv_v) > 0:
            rec["urban_outdoor_labor_share"] = compute_urban_outdoor_labor_share(ind_v, srv_v)
            rec["emp_year"] = min(ind_years.values()) if ind_years else None
        else:
            rec["urban_outdoor_labor_share"] = None
            rec["emp_year"] = None

        # Remove redundant per-sector year keys to keep JSON lean while preserving emp_year
        rec.pop("emp_ind_year", None)
        rec.pop("emp_srv_year", None)
        rec.pop("emp_agr_year", None)

        # Empirical AC baseline (IEA 2018 / Pavanello et al. 2021) — null if no survey anchor
        ac_anchor = IEA_PAVANELLO_AC_BENCHMARKS.get(iso3)
        if ac_anchor is not None:
            rec["ac_national_pct"] = ac_anchor[0]
            rec["ac_source"] = ac_anchor[1]
        else:
            rec["ac_national_pct"] = None
            rec["ac_source"] = "modelled_income_regime"

        entries[iso3] = rec

    n_total = len(entries)
    n_ilostat = sum(1 for r in entries.values() if r["urban_outdoor_labor_share"] is not None)
    n_ppp = sum(1 for r in entries.values() if r["ppp_price_level_ratio"] is not None)
    n_ac = sum(1 for r in entries.values() if r["ac_national_pct"] is not None)
    n_age65 = sum(1 for r in entries.values() if r["age_65_plus_pct"] is not None)
    n_phys = sum(1 for r in entries.values() if r["physicians_per_1k"] is not None)
    n_cdr = sum(1 for r in entries.values() if r["crude_death_rate"] is not None)
    n_gdp = sum(1 for r in entries.values() if r["national_gdp_per_capita_usd"] is not None)

    vault = {
        "metadata": {
            "schema_version": "1.0",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "builder": "scripts/build_country_vault.py",
            "sources": {
                "world_bank_wdi_ilostat": "World Bank v2 API (CC BY 4.0) — SL.IND/SRV/AGR.EMPL.ZS, PA.NUS.PPP/PA.NUS.FCRF (same-year PPP price level ratio, US=1.0), SP.POP.65UP.TO.ZS, SH.MED.PHYS.ZS, SP.DYN.CDRT.IN, NY.GDP.PCAP.CD",
                "ac_benchmarks": "IEA (2018) The Future of Cooling / IEA Tracking Cooling; Pavanello et al. (2021) Nature Communications doi:10.1038/s41467-021-26592-2",
            },
            "coverage": {
                "total_countries": n_total,
                "ilostat_urban_labor": n_ilostat,
                "ppp_price_level_ratio": n_ppp,
                "iea_pavanello_ac_anchors": n_ac,
                "age_65_plus": n_age65,
                "physicians_per_1k": n_phys,
                "crude_death_rate": n_cdr,
                "national_gdp_per_capita": n_gdp,
            },
        },
        "countries": entries,
    }
    return vault


def main() -> int:
    vault = build_vault()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(vault, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    cov = vault["metadata"]["coverage"]
    size_kb = OUT_PATH.stat().st_size / 1024.0
    print("\n=== Country Vault Built ===")
    print(f"Path:    {OUT_PATH} ({size_kb:.1f} KB)")
    print(f"Total:   {cov['total_countries']} ISO3 countries/economies")
    print(f"ILOSTAT: {cov['ilostat_urban_labor']} with urban_outdoor_labor_share")
    print(f"PPP:     {cov['ppp_price_level_ratio']} with ppp_price_level_ratio")
    print(f"IEA AC:  {cov['iea_pavanello_ac_anchors']} with published national AC anchors")
    print(f"Age 65+: {cov['age_65_plus']} | Phys/1k: {cov['physicians_per_1k']} | CDR: {cov['crude_death_rate']} | GDP/cap: {cov['national_gdp_per_capita']}")

    # Quick sanity check printout for key reference countries
    print("\nSanity check:")
    for iso in ("IND", "USA", "DEU", "SWE", "ARE", "BRA", "EGY", "NGA"):
        r = vault["countries"].get(iso)
        if r:
            print(
                f"  {iso}: urban_labor={r['urban_outdoor_labor_share']} ({r['emp_year']}) "
                f"| ind={r['emp_industry_pct']}% agr={r['emp_agriculture_pct']}% "
                f"| ppp={r['ppp_price_level_ratio']} ({r['ppp_year']}) "
                f"| ac={r['ac_national_pct']} [{r['ac_source']}]"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
