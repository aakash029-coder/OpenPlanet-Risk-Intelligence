"""
climate_engine/reporting/pdf_service.py
Canonical WeasyPrint + Jinja2 academic PDF dossier generator.

Guarantees Dashboard === Excel === PDF parity by invoking `compute_city_projection()`
and exact backend mortality/economics/biome-cooling physics for both active and
counterpart SSPs and all simulated adaptation portfolios.
"""
from __future__ import annotations

import asyncio
import copy
import datetime as dt
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from climate_engine.api.compute import compute_city_projection
from climate_engine.api.physics.climate_intelligence import compute_biome_cooling
from climate_engine.api.physics.economics import compute_hybrid_economic_breakdown
from climate_engine.api.physics.koppen import koppen_to_macro
from climate_engine.api.physics.mortality import _gasparrini_mortality
from climate_engine.reporting.map_fallback import compute_h3_temp_domain, render_fallback_maps
from climate_engine.reporting.svg_charts import (
    fmt_usd_compact,
    render_adaptation_comparison_svg,
    render_dual_ssp_svg,
    render_economic_channels_svg,
    render_historical_eras_svg,
    render_mortality_bars_svg,
    render_qr_svg,
    render_thermal_colorbar_svg,
    render_wbt_ladder_svg,
)
from climate_engine.services.country_vault import (
    compute_adaptation_capex_usd,
    get_ppp_price_level_ratio,
)

logger = logging.getLogger(__name__)

_REPORTING_DIR = Path(__file__).resolve().parent
_TEMPLATE_DIR = _REPORTING_DIR / "templates"
_FONT_DIR = _REPORTING_DIR / "fonts"
_METHODOLOGY_PATH = _REPORTING_DIR / "methodology_canonical.json"

_JINJA_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

_CANONICAL_METHODOLOGY_CACHE: Optional[dict[str, Any]] = None
_PDF_CACHE_LOCK = threading.Lock()
_PDF_CACHE: "OrderedDict[tuple[Any, ...], tuple[float, bytes, str]]" = OrderedDict()
_PDF_CACHE_MAX = 24
_PDF_CACHE_TTL_S = 900.0  # 15 min

_WP_INIT_LOCK = threading.Lock()
_WP_FONT_CONFIG: Any = None
_WP_STATIC_CSS: Any = None

COVERAGE_METHOD_LABELS: dict[str, str] = {
    "ucdb_r2024a_polygon": "EC JRC GHS-UCDB R2024A Urban Footprint",
    "satellite_worldcover_footprint": "ESA WorldCover 10m Urban Footprint",
    "nominatim_polygon": "OpenStreetMap Municipal Boundary",
    "polygon": "OpenStreetMap Municipal Boundary",
    "multipolygon": "OpenStreetMap Municipal Boundary",
    "verified_city_polygon": "Verified Metropolitan Boundary",
    "metro_bounds_expansion": "Verified Metropolitan Bounds",
    "verified_metro_bounds": "Verified Metropolitan Bounds",
    "official_bounding_box": "Municipal Bounding Box",
    "nominatim_bbox": "Municipal Bounding Box",
    "ucdb_urban_footprint_disk": "GHS-UCDB Urban Footprint Grid",
    "dynamic_hex_mesh_generation": "GHS-UCDB Urban Footprint Grid",
}


def format_coverage_label(raw: Optional[str]) -> str:
    """Map internal hex coverage identifiers to clean publication labels (zero snake_case leaks)."""
    if not raw:
        return "Adaptive Urban Footprint"
    key = str(raw).strip().lower()
    if key in COVERAGE_METHOD_LABELS:
        return COVERAGE_METHOD_LABELS[key]
    return key.replace("_", " ").title()


def _strip_at_page_blocks(css: str) -> str:
    """Linear O(n) brace-depth stripper removing @page blocks (zero regex backtracking)."""
    out: list[str] = []
    i, n = 0, len(css)
    while i < n:
        if css.startswith("@page", i):
            brace = css.find("{", i)
            if brace != -1:
                depth = 1
                j = brace + 1
                while j < n and depth > 0:
                    if css[j] == "{":
                        depth += 1
                    elif css[j] == "}":
                        depth -= 1
                    j += 1
                i = j
                continue
        out.append(css[i])
        i += 1
    return "".join(out)

if os.name == "posix" and Path("/opt/homebrew/lib/libpango-1.0.0.dylib").exists():
    cur_dyld = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
    if "/opt/homebrew/lib" not in cur_dyld:
        os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = (
            f"/opt/homebrew/lib:{cur_dyld}" if cur_dyld else "/opt/homebrew/lib"
        )


def _get_weasyprint_singletons() -> tuple[Any, Any]:
    """Initialize FontConfiguration and static base CSS once per worker process."""
    global _WP_FONT_CONFIG, _WP_STATIC_CSS
    if _WP_FONT_CONFIG is not None and _WP_STATIC_CSS is not None:
        return _WP_FONT_CONFIG, _WP_STATIC_CSS
    with _WP_INIT_LOCK:
        if _WP_FONT_CONFIG is None or _WP_STATIC_CSS is None:
            from weasyprint import CSS
            from weasyprint.text.fonts import FontConfiguration

            raw_css = (_TEMPLATE_DIR / "dossier.css").read_text(encoding="utf-8")
            static_css = _strip_at_page_blocks(raw_css)
            static_css = static_css.replace("{{ font_dir }}", _FONT_DIR.resolve().as_uri())
            fc = FontConfiguration()
            _WP_STATIC_CSS = CSS(string=static_css, font_config=fc)
            _WP_FONT_CONFIG = fc
    return _WP_FONT_CONFIG, _WP_STATIC_CSS


def _build_dynamic_page_css(header_city: str, report_id: str) -> str:
    esc_city = header_city.replace("\\", "\\\\").replace('"', '\\"')
    esc_id = report_id.replace("\\", "\\\\").replace('"', '\\"')
    return (
        "@page {"
        "  size: A4 portrait;"
        "  margin: 15.5mm 18mm 15.5mm 18mm;"
        "  @top-left {"
        '    content: "OpenPlanet Risk Intelligence  ·  Urban Climate Risk Assessment";'
        '    font-family: "STIX Two Text", "STIX Two Math", serif;'
        "    font-size: 7.8pt; color: #555A60; border-bottom: 0.5pt solid #DADDE1;"
        "    padding-bottom: 2.5pt; margin-bottom: 5pt; vertical-align: bottom; width: 100%;"
        "  }"
        "  @top-right {"
        f'    content: "{esc_city}";'
        '    font-family: "STIX Two Text", "STIX Two Math", serif;'
        "    font-size: 7.8pt; font-style: italic; color: #555A60;"
        "    border-bottom: 0.5pt solid #DADDE1; padding-bottom: 2.5pt;"
        "    margin-bottom: 5pt; vertical-align: bottom; white-space: nowrap;"
        "  }"
        "  @bottom-left {"
        f'    content: "{esc_id}";'
        '    font-family: "STIX Two Text", "Source Sans 3", sans-serif;'
        "    font-size: 7.4pt; color: #555A60; border-top: 0.5pt solid #DADDE1;"
        "    padding-top: 2.5pt; vertical-align: top; white-space: nowrap;"
        "  }"
        "  @bottom-right {"
        '    content: "Page " counter(page) " of " counter(pages);'
        '    font-family: "STIX Two Text", "STIX Two Math", serif;'
        "    font-size: 7.8pt; color: #1A1A1A; border-top: 0.5pt solid #DADDE1;"
        "    padding-top: 2.5pt; vertical-align: top; white-space: nowrap;"
        "  }"
        "}"
        "@page :first {"
        "  margin: 17mm 19mm 16mm 19mm;"
        "  @top-left { content: none; border: none; }"
        "  @top-right { content: none; border: none; }"
        "  @bottom-left { content: none; border: none; }"
        "  @bottom-right { content: none; border: none; }"
        "}"
    )


def _fmt_usd_signed(v: Optional[float]) -> str:
    """Format signed USD with true Unicode minus (\u2212) — never clamps negative to $0."""
    if v is None or not math.isfinite(v):
        return "N/A"
    if v < -0.5:
        return "\u2212" + fmt_usd_compact(abs(v))
    return fmt_usd_compact(v)


def _fmt_pct_signed(v: float, decimals: int = 0) -> str:
    """Format signed percentage with true Unicode minus (\u2212)."""
    s = f"{v:+.{decimals}f}%"
    return s.replace("-", "\u2212")


def _fmt_pop_compact(pop: int) -> str:
    if pop >= 1_000_000:
        return f"{pop / 1_000_000:.2f}M"
    if pop >= 1_000:
        return f"{pop / 1_000:.0f}K"
    return f"{pop:,}"


def _format_dem_provider(elevation_src: str) -> tuple[str, str]:
    src = str(elevation_src or "").strip().lower()
    if "opentopodata" in src or "srtm" in src:
        return "SRTM30m (via OpenTopoData fallback)", "30 m"
    if "open_meteo" in src or "copernicus" in src or "dem" in src:
        return "Copernicus DEM GLO-90 (via Open-Meteo)", "90 m"
    return (str(elevation_src or "Unresolved"), "—")


def _build_provenance_box(
    *,
    short_city: str,
    country_name: str,
    ucdb_id: Any,
    lat: float,
    lng: float,
    ssp: str,
    year: int,
    base_proj: dict[str, Any],
    primary: dict[str, Any],
    elevation_src: str,
    txx_crossover_note: Optional[dict[str, Any]],
    engine_version: str,
) -> dict[str, Any]:
    from datetime import datetime, timezone

    proj_source = str(base_proj.get("source") or "")
    is_cube = proj_source.startswith("openplanet_cube_")
    n_models = int(base_proj.get("ensemble_size") or base_proj.get("n_models") or 0)
    ens_total = int(base_proj.get("ensemble_total") or n_models or 7)
    base_lineage = str((primary.get("baseline") or {}).get("_lineage") or "")
    base_is_fallback = base_lineage not in ("", "empirical_api")
    elev_is_fallback = elevation_src in ("opentopodata_srtm30m", "unresolved", "")
    dem_label, dem_res = _format_dem_provider(elevation_src)
    ai_provider = str(
        ((primary.get("metadata") or {}).get("ai_provider"))
        or "rule-based (detached from /api/compute)"
    )
    if ai_provider.lower() == "gemini":
        narrative_src = "Gemini (bound to compute payload)"
    elif ai_provider.lower() == "groq":
        narrative_src = "Groq (bound to compute payload)"
    else:
        narrative_src = "Rule-based (bound to compute payload)"

    rows = [
        {
            "layer": "Baseline climate",
            "source": "NASA POWER MERRA-2" if "nasa" in base_lineage.lower() else "ERA5 reanalysis (2011–2020 baseline; 1995–2024 decades)",
            "resolution": "0.5° × 0.625°" if "nasa" in base_lineage.lower() else "0.25° (~25–28 km)",
            "mode": "Fallback" if base_is_fallback else ("Offline cube" if is_cube else "Live API"),
        },
        {
            "layer": "Projections",
            "source": (
                f"NEX-GDDP-CMIP6 v2.0 ({n_models}/{ens_total} models, native {ssp}; 9-yr windows)"
                if is_cube
                else f"CMIP6 HighResMIP ({n_models}/{ens_total} models; live fallback)"
            ),
            "resolution": "0.25° (~25–28 km)",
            "mode": "Offline cube" if is_cube else "Fallback",
        },
        {
            "layer": "Elevation",
            "source": dem_label,
            "resolution": dem_res,
            "mode": "Fallback" if elev_is_fallback else "Cached DEM",
        },
        {
            "layer": "Land cover / LST",
            "source": "GHS-UCDB R2024A + ESA WorldCover 2021 v200; optional Landsat 8/9 C2 L2",
            "resolution": "10 m / 100 m (H3 r7–r9)",
            "mode": "Offline + R2 cache",
        },
        {
            "layer": "Socioeconomics",
            "source": "GHS-UCDB R2024A, World Bank WDI / ILOSTAT / ICP PPP, IEA / Pavanello (2021)",
            "resolution": "Urban centre / National",
            "mode": "Offline vault",
        },
        {
            "layer": "Narrative brief",
            "source": narrative_src,
            "resolution": "City synthesis",
            "mode": "Deterministic" if "Rule-based" in narrative_src else "Cached LLM",
        },
    ]

    utc_stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ucdb_str = f"UCDB {ucdb_id}" if ucdb_id is not None else "Off-grid"
    subhead = (
        f"{ucdb_str} · {short_city}, {country_name} · {lat:.4f}, {lng:.4f} · "
        f"{ssp} · {year} · {'Cube v2.0' if is_cube else 'HighResMIP'} · {n_models}/{ens_total} models"
    )
    footer = (
        f"Generated {utc_stamp} · Engine {engine_version} · "
        f"{'Cube v2.0 (11,117 cities · windows 2026–2034 / 2036–2044 / 2046–2054)' if is_cube else 'HighResMIP live fallback'}"
    )
    return {
        "subhead": subhead,
        "rows": rows,
        "crossover_note": txx_crossover_note,
        "not_covered": (
            "Coastal storm surge, flood-depth inundation modelling (Rx1day shown as rainfall context only), "
            "indoor cooling and AC adoption dynamics, insured physical asset losses and bankable capex "
            "underwriting (Table 11 is illustrative only), and climate forcing finer than ~25 km."
        ),
        "footer": footer,
    }


def _compute_txx_crossover_note(
    lat: float,
    lng: float,
    year: int,
    elevation_m: Any = None,
) -> Optional[dict[str, Any]]:
    try:
        from climate_engine.services.climate_cube_store import check_txx_median_crossover

        elev = float(elevation_m) if isinstance(elevation_m, (int, float)) else None
        return check_txx_median_crossover(lat, lng, int(year), target_elevation_m=elev)
    except Exception:
        return None


def _dedupe_compare_cities(
    primary_city: str,
    primary_lat: float,
    primary_lng: float,
    compare_cities: Optional[list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    if not compare_cities:
        return []
    prim_norm = primary_city.split(",")[0].strip().lower()
    seen_names = {prim_norm}
    seen_coords: list[tuple[float, float]] = [(primary_lat, primary_lng)]
    out: list[dict[str, Any]] = []
    for item in compare_cities:
        cname = str(item.get("city") or "").strip()
        try:
            clat = float(item["lat"])
            clng = float(item["lng"])
        except Exception:
            continue
        if not cname or not (math.isfinite(clat) and math.isfinite(clng)):
            continue
        cnorm = cname.split(",")[0].strip().lower()
        if cnorm in seen_names:
            continue
        if any(abs(clat - sl) < 0.02 and abs(clng - sn) < 0.02 for sl, sn in seen_coords):
            continue
        seen_names.add(cnorm)
        seen_coords.append((clat, clng))
        out.append({"city": cname, "lat": clat, "lng": clng})
        if len(out) >= 4:
            break
    return out


def _pdf_cache_get(key: tuple[Any, ...]) -> Optional[tuple[bytes, str]]:
    now = time.monotonic()
    with _PDF_CACHE_LOCK:
        entry = _PDF_CACHE.get(key)
        if not entry:
            return None
        ts, data, fname = entry
        if now - ts > _PDF_CACHE_TTL_S:
            _PDF_CACHE.pop(key, None)
            return None
        _PDF_CACHE.move_to_end(key)
        return data, fname


def _pdf_cache_put(key: tuple[Any, ...], data: bytes, fname: str) -> None:
    with _PDF_CACHE_LOCK:
        _PDF_CACHE[key] = (time.monotonic(), data, fname)
        _PDF_CACHE.move_to_end(key)
        while len(_PDF_CACHE) > _PDF_CACHE_MAX:
            _PDF_CACHE.popitem(last=False)


def load_canonical_methodology() -> dict[str, Any]:
    global _CANONICAL_METHODOLOGY_CACHE
    if _CANONICAL_METHODOLOGY_CACHE is None:
        _CANONICAL_METHODOLOGY_CACHE = json.loads(_METHODOLOGY_PATH.read_text(encoding="utf-8"))
    return _CANONICAL_METHODOLOGY_CACHE


def _sanitize_methodology_for_pdf(methodology: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy methodology and apply authentic academic HTML math + clean prose."""
    cleaned = copy.deepcopy(methodology)

    for row in cleaned.get("model_parameters") or []:
        status = str(row.get("status") or "")
        if "TODO(science)" in status:
            tail = status.replace("assumed · TODO(science)", "").replace("TODO(science)", "").strip(" ·—-")
            row["status"] = (
                f"Assumed parameter (calibration pending — {tail})"
                if tail
                else "Assumed parameter (calibration pending)"
            )
        param = str(row.get("param") or "")
        if "T_adapt" in param:
            row["param"] = param.replace("T_adapt", "<i>T</i><sub>adapt</sub>")
        val = str(row.get("value") or "")
        if "T_mean" in val:
            row["value"] = val.replace("T_mean", "<i>T</i><sub>mean</sub>")
        row["value"] = row["value"].replace("8°C", "8 °C").replace("6°C", "6 °C")

    # Authentic HTML academic equations (zero raw ASCII ^ or _)
    eq_map = {
        "01": (
            "<span class='rm' style='font-size:8pt;color:#555A60;'>Fallback pathway only: </span>"
            "Δ<i>T</i><sub class='rm'>SSP</sub>(<i>y</i>) = "
            "Δ<i>T</i><sub class='rm'>HighResMIP</sub>(<i>y</i>) · "
            "(Δ<i>T</i><sub class='rm'>global,SSP</sub> / Δ<i>T</i><sub class='rm'>global,SSP5-8.5</sub>)"
        ),
        "02": (
            "<span class='eq-line'><i>D</i> = <i>P</i> · (<i>DR</i> / 1000) · (<i>HW</i> / 365) · "
            "min((exp(0.0801 · Δ<i>T</i>) − 1) / <i>RR</i>, 0.65) · <i>V</i></span>"
            "<span class='eq-line eq-sub'>where Δ<i>T</i> = max(0, <i>T</i><sub>x5d</sub> − P95), <i>S</i> = ∞ (20-event LOOCV)</span>"
        ),
        "03": (
            "<i>L</i> = max(<i>L</i><sub>macro</sub>, <i>L</i><sub>acute</sub>) "
            "+ 0.35 · min(<i>L</i><sub>macro</sub>, <i>L</i><sub>acute</sub>)"
        ),
        "04": (
            "<span class='eq-line'><i>T</i><sub>w</sub> = <i>T</i> · atan(0.151977√(<i>RH</i> + 8.313659)) "
            "+ atan(<i>T</i> + <i>RH</i>) − atan(<i>RH</i> − 1.676331)</span>"
            "<span class='eq-line eq-sub'>+ 0.00391838 · <i>RH</i><sup>3/2</sup> · "
            "atan(0.023101 · <i>RH</i>) − 4.686035</span>"
        ),
    }

    prose_replacements: tuple[tuple[str, str], ...] = (
        ("ΔT_SSP / ΔT_SSP5-8.5", "Δ<i>T</i><sub class='rm'>SSP</sub> / Δ<i>T</i><sub class='rm'>SSP5-8.5</sub>"),
        ("socio_vault.json pct_over65", "UN WPP / Socioeconomic Vault age-65+ share"),
        ("fallback_estimated", "demographic fallback estimate"),
        ("wb_nom_gdp_usd / wb_ppp_2020_2017int", "World Bank nominal USD / 2020 PPP ratio"),
        ("pop_2025", "2025 urban population"),
        ("T_mean", "<i>T</i><sub>mean</sub>"),
        ("T_min", "<i>T</i><sub>min</sub>"),
        ("HW_days", "<i>HW</i>"),
        ("WBGT_shade", "WBGT<sub>shade</sub>"),
        ("L_macro", "<i>L</i><sub>macro</sub>"),
        ("L_acute", "<i>L</i><sub>acute</sub>"),
        (
            "scripts/backtest_production_model.py → docs/production_backtest_report.json",
            "open-source 20-event LOOCV validation suite",
        ),
        ("ΔWBT —avoiding", "ΔWBT—avoiding"),
        (" —avoiding", "—avoiding"),
        ("High ResMIP", "HighResMIP"),
    )

    for sec in cleaned.get("sections") or []:
        sec_num = str(sec.get("num") or "")
        if sec_num in eq_map:
            sec["equation_html"] = eq_map[sec_num]
        new_ps: list[str] = []
        for p in sec.get("paragraphs") or []:
            txt = str(p)
            for old, new in prose_replacements:
                txt = txt.replace(old, new)
            new_ps.append(txt)
        sec["paragraphs"] = new_ps

    # Clean backtest signed percentages with true Unicode minus (\u2212)
    for b in cleaned.get("backtests") or []:
        for k in ("legacyErr", "calErr", "unsatErr", "prodErr", "sciV2Err"):
            v = b.get(k)
            if isinstance(v, (int, float)):
                s = f"{v:+.1f}%"
                b[f"{k}_str"] = s.replace("-", "\u2212")

    # Ensure Table 14 accurately credits Esri World_Light_Gray_Base + OpenStreetMap + Uber H3
    for ds in cleaned.get("upstream_datasets") or []:
        if "OpenStreetMap" in str(ds.get("dataset") or ""):
            ds["scope"] = "Fallback boundaries, light basemap, hex spatial index"
            ds["license"] = "Esri Light Gray Base / OSM ODbL 1.0 / Apache-2.0 (H3)"

    return cleaned


def _format_share_url_html(url: str) -> Markup:
    """Break cleanly before '?' and '&' without mid-parameter wrapping."""
    from html import escape

    if "?" not in url:
        return Markup(escape(url))
    base, query = url.split("?", 1)
    parts = [f"<span class='nowrap'>{escape(seg)}</span>" for seg in query.split("&")]
    query_html = ("<wbr />&amp;").join(parts)
    return Markup(f"{escape(base)}<br />?{query_html}")


def _valid_map_data_url(val: Optional[str]) -> Optional[str]:
    if not isinstance(val, str) or len(val) <= 2000:
        return None
    if val.startswith("data:image/jpeg;base64,") or val.startswith("data:image/png;base64,"):
        return val
    return None


def _infer_hex_meta(hex_grid: list[dict[str, Any]]) -> tuple[Optional[int], Optional[int]]:
    if not hex_grid:
        return None, None
    count = len(hex_grid)
    res: Optional[int] = None
    first_id = hex_grid[0].get("hex_id") or hex_grid[0].get("hex")
    if isinstance(first_id, str) and first_id:
        try:
            import h3

            res = int(h3.get_resolution(first_id))
        except Exception:
            res = None
    return res, count


def _fmt_usd_short(v: Optional[float]) -> str:
    if v is None or not math.isfinite(v):
        return "N/A"
    return fmt_usd_compact(v)


def _fmt_coord(lat: float, lng: float) -> str:
    return f"{abs(lat):.4f}° {'N' if lat >= 0 else 'S'}, {abs(lng):.4f}° {'E' if lng >= 0 else 'W'}"


def _sanitize_reason(reason: Optional[str], ws_score: Optional[float], ws_status: Optional[str]) -> Optional[str]:
    if not reason:
        return None
    if ws_status != "unknown" and ws_score is not None:
        if float(ws_score) >= 4.0:
            return re.sub(
                r"\b(water stress is)\s+high\s*(\()",
                r"\1 extremely high \2",
                reason,
                flags=re.IGNORECASE,
            )
        return reason
    cleaned = re.sub(
        r"Tree canopy\s*\(([^)]+)\)\s*and\s*(?:baseline\s+)?(?:manageable\s+)?(?:water stress|Aqueduct 4\.0 water-stress coverage).*?\bare\s+relatively\s+balanced\.",
        r"Tree canopy is \1 (Aqueduct 4.0 water-stress coverage unavailable).",
        reason,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s*\(\s*1\.5/5\s*\)", "", cleaned)
    cleaned = re.sub(r"\b1\.5/5\b", "unavailable", cleaned)
    return re.sub(r"\s+([,.;])", r"\1", cleaned).strip()


def _resolve_caps(up: dict[str, Any]) -> tuple[int, int]:
    raw_c = up.get("max_feasible_canopy_increase_pct")
    max_c = min(50, max(0, round(float(raw_c)))) if isinstance(raw_c, (int, float)) else 50
    raw_r = up.get("paintable_roof_fraction_cap")
    if isinstance(raw_r, (int, float)):
        val = float(raw_r) * 100.0 if float(raw_r) <= 1.0 else float(raw_r)
        max_r = min(100, max(0, round(val)))
    else:
        max_r = 100
    return max_c, max_r


def _detect_preset(c: int, r: int, max_c: int, max_r: int) -> str:
    if c == 0 and r == 0:
        return "Baseline"
    pc = max(1, round(max_c * 0.5)) if max_c > 0 else 0
    pr = max(1, round(max_r * 0.5)) if max_r > 0 else 0
    if c == pc and r == pr:
        return "Partial"
    if c == max_c and r == max_r:
        return "Max Feasible"
    return "Custom"


def _classify_wbt_tier(wbt_c: float, ladder: list[dict[str, Any]]) -> dict[str, Any]:
    """Classify strictly from 1-decimal rounded WBT matching Tables 1, 3, and 6."""
    wbt_r = round(float(wbt_c), 1)
    for row in ladder:
        lo, hi = row.get("min_c"), row.get("max_c")
        if (lo is None or wbt_r >= float(lo)) and (hi is None or wbt_r < float(hi)):
            return row
    return ladder[-1]


def _wbt_short_status(wbt_c: float, ladder: list[dict[str, Any]]) -> str:
    tier_name = str(_classify_wbt_tier(wbt_c, ladder).get("tier") or "Stable")
    if "Sherwood" in tier_name or "Extreme" in tier_name:
        return "Extreme"
    if "Lethal" in tier_name:
        return "Lethal"
    if "Danger" in tier_name:
        return "Danger"
    if "Caution" in tier_name:
        return "Caution"
    return "Stable"


def _compute_scenario(
    *,
    label: str,
    short_label: str,
    canopy_pct: int,
    albedo_pct: int,
    base_proj: dict[str, Any],
    p95: float,
    pop: int,
    death_rate: float,
    vuln: float,
    gdp: float,
    koppen: str,
    rh_p95: float,
    built_pct: Optional[float],
    lat: float,
    up: dict[str, Any],
    iso3: Optional[str] = None,
    ci_params: Optional[dict[str, Any]] = None,
    baseline_mean_c: Optional[float] = None,
    is_baseline: bool = False,
    is_active: bool = False,
) -> dict[str, Any]:
    from dataclasses import replace

    ref_mean_c = float(baseline_mean_c) if baseline_mean_c is not None else float(base_proj.get("mean_temp_c") or 20.0)
    _ = ref_mean_c
    ci_obj = koppen_to_macro(koppen or "Cfb")
    # Single source of truth: honor exact adaptation_params emitted by compute.py / Dashboard
    if isinstance(ci_params, dict):
        overrides: dict[str, float] = {}
        if isinstance(ci_params.get("canopy_max_c"), (int, float)):
            overrides["canopy_cooling_max_c"] = float(ci_params["canopy_max_c"])
        if isinstance(ci_params.get("albedo_max_c"), (int, float)):
            overrides["albedo_cooling_max_c"] = float(ci_params["albedo_max_c"])
        if isinstance(ci_params.get("wbt_efficiency"), (int, float)):
            overrides["wbt_cooling_efficiency"] = float(ci_params["wbt_efficiency"])
        if overrides:
            ci_obj = replace(ci_obj, **overrides)
    bc = compute_biome_cooling(
        ci_obj,
        float(canopy_pct),
        float(albedo_pct),
        rh_p95=rh_p95,
        max_feasible_canopy_increase_pct=up.get("max_feasible_canopy_increase_pct"),
        paintable_roof_fraction_cap=up.get("paintable_roof_fraction_cap"),
        water_stress_score=up.get("water_stress_score"),
        precise_koppen_code=koppen,
        lat=lat,
    )
    dry_cool = float(bc.get("dry_cooling_c", 0.0))
    wbt_cool = float(bc.get("wbt_cooling_c", 0.0))

    base_txx = float(base_proj.get("peak_txx_c") or base_proj.get("peak_tx5d_c") or 0.0)
    base_tx5d = float(base_proj.get("peak_tx5d_c") or base_txx)
    base_tmean = float(base_proj.get("mean_temp_c") or 0.0)
    base_hw = float(base_proj.get("heatwave_days_exact") or base_proj.get("heatwave_days") or 0.0)
    base_wbt = float(base_proj.get("wbt_max_c") or 0.0)
    base_deaths = int(base_proj.get("attributable_deaths") or 0)
    base_loss = float(base_proj.get("economic_decay_usd") or 0.0)

    mit_txx = max(0.0, base_txx - dry_cool)
    mit_tx5d = max(0.0, base_tx5d - dry_cool)
    mit_tmean = base_tmean - dry_cool
    mit_hw = max(0.0, base_hw - dry_cool * 3.5)
    mit_wbt = min(35.0, min(mit_txx, max(0.0, base_wbt - wbt_cool)))

    if dry_cool <= 0.0:
        mit_deaths = base_deaths
        mit_loss = base_loss
    else:
        mort_base = float(_gasparrini_mortality(pop, death_rate, max(0.0, base_tx5d - p95), base_hw, vuln))
        mort_mit = float(_gasparrini_mortality(pop, death_rate, max(0.0, mit_tx5d - p95), mit_hw, vuln))
        mort_ratio = max(0.0, min(1.0, mort_mit / mort_base)) if mort_base > 0 else 1.0
        mit_deaths = round(base_deaths * mort_ratio)
        econ_base = compute_hybrid_economic_breakdown(
            gdp, base_tmean, base_tx5d, base_hw, gdp / max(1, pop), base_wbt, koppen, built_pct, iso3=iso3,
            utci_hot_days=up.get("utci_hot_days_2020"),
            baseline_mean_c=baseline_mean_c,
        )["total_loss_usd"]
        econ_mit = compute_hybrid_economic_breakdown(
            gdp, mit_tmean, mit_tx5d, mit_hw, gdp / max(1, pop), mit_wbt, koppen, built_pct, iso3=iso3,
            utci_hot_days=up.get("utci_hot_days_2020"),
            baseline_mean_c=baseline_mean_c,
        )["total_loss_usd"]
        ratio = max(0.0, min(1.0, econ_mit / econ_base)) if econ_base > 0 else 1.0
        mit_loss = base_loss * ratio

    saved_deaths = max(0, base_deaths - mit_deaths)
    saved_loss = max(0.0, base_loss - mit_loss)
    deaths_pct = ((mit_deaths - base_deaths) / base_deaths * 100.0) if base_deaths > 0 else 0.0
    loss_pct = ((mit_loss - base_loss) / base_loss * 100.0) if base_loss > 0 else 0.0

    # Real Unicode minus (\u2212) — NEVER raw '&minus;' or ASCII '-' on reductions
    cooling_display = f"\u2212{dry_cool:.2f} °C" if dry_cool > 0 else "0.00 °C"
    deaths_pct_s = f"{deaths_pct:+.1f}%".replace("-", "\u2212")
    loss_pct_s = f"{loss_pct:+.1f}%".replace("-", "\u2212")

    # Propagate true CMIP6 inter-model P10–P90 spread scaled by adaptation response ratio
    # (never replace baseline P10–P90 with hardcoded ±15% / ±8% bands).
    raw_d_lo = base_proj.get("deaths_low")
    raw_d_hi = base_proj.get("deaths_high")
    raw_l_lo = base_proj.get("econ_loss_low")
    raw_l_hi = base_proj.get("econ_loss_high")
    d_scale = (float(mit_deaths) / float(base_deaths)) if (not is_baseline and base_deaths > 0) else 1.0
    l_scale = (float(mit_loss) / float(base_loss)) if (not is_baseline and base_loss > 0) else 1.0
    if isinstance(raw_d_lo, (int, float)) and isinstance(raw_d_hi, (int, float)):
        d_lo_sc = min(mit_deaths, max(0, round(float(raw_d_lo) * d_scale)))
        d_hi_sc = max(mit_deaths, max(0, round(float(raw_d_hi) * d_scale)))
        deaths_range_str = f"{d_lo_sc:,} – {d_hi_sc:,}"
    else:
        deaths_range_str = f"{mit_deaths:,}"
    if isinstance(raw_l_lo, (int, float)) and isinstance(raw_l_hi, (int, float)):
        l_lo_sc = min(mit_loss, max(0.0, float(raw_l_lo) * l_scale))
        l_hi_sc = max(mit_loss, max(0.0, float(raw_l_hi) * l_scale))
        econ_range_str = f"{_fmt_usd_short(l_lo_sc)} – {_fmt_usd_short(l_hi_sc)}"
    else:
        econ_range_str = _fmt_usd_short(mit_loss)

    return {
        "label": label,
        "short_label": short_label,
        "canopy_pct": canopy_pct,
        "albedo_pct": albedo_pct,
        "cooling_c": dry_cool,
        "cooling_c_str": f"{dry_cool:.2f}",
        "cooling_display": cooling_display,
        "wbt_cooling_c": wbt_cool,
        "wbt_cooling_c_str": f"{wbt_cool:.2f}",
        "mit_txx_num": mit_txx,
        "mit_wbt_num": mit_wbt,
        "mit_deaths_num": mit_deaths,
        "loss_usd": mit_loss,
        "loss_pct_change_num": loss_pct,
        "saved_deaths_num": saved_deaths,
        "saved_loss_num": saved_loss,
        "peak_txx": f"{mit_txx:.1f} °C",
        "peak_tx5d": f"{mit_tx5d:.1f} °C",
        "wbt": f"{mit_wbt:.1f} °C",
        "hw_days": f"{round(mit_hw):,}",
        "deaths": f"{mit_deaths:,}",
        "deaths_range": deaths_range_str,
        "deaths_str": f"{mit_deaths:,}" if is_baseline or saved_deaths == 0 else f"{mit_deaths:,} ({deaths_pct_s})",
        "saved_deaths": f"{saved_deaths:,}",
        "deaths_pct_change": deaths_pct_s,
        "loss_short": _fmt_usd_short(mit_loss),
        "saved_loss_short": _fmt_usd_short(saved_loss),
        "loss_pct_change": loss_pct_s,
        "loss_str": _fmt_usd_short(mit_loss) if is_baseline or saved_loss <= 0 else f"{_fmt_usd_short(mit_loss)} ({loss_pct_s})",
        "econ_range": econ_range_str,
        "is_baseline": is_baseline,
        "is_active": is_active,
    }


def _make_report_id(short_city: str, year: int, ssp: str, now_iso: str) -> str:
    clean = re.sub(r"[^A-Z0-9]", "", short_city.upper())[:6] or "CITY"
    ssp_tag = "585" if "5-8.5" in ssp else "245"
    date_tag = now_iso[:10].replace("-", "")
    digest = hashlib.sha256(f"{clean}-{year}-{ssp_tag}-{now_iso}".encode()).hexdigest()[:4].upper()
    return f"OP-{clean}-{year}-{ssp_tag}-{date_tag}-{digest}"


def build_dossier_filename(
    short_city: str,
    iso3: Optional[str],
    ssp: str,
    year: int,
    is_adapted: bool,
    canopy_pct: int,
    albedo_pct: int,
) -> str:
    safe_city = re.sub(r"[^a-zA-Z0-9]+", "_", short_city).strip("_") or "City"
    iso_part = f"{iso3.upper()}_" if iso3 else ""
    ssp_part = re.sub(r"[^0-9A-Za-z.-]", "", ssp)
    scen = f"Adapted_C{canopy_pct}_A{albedo_pct}" if is_adapted else "Baseline"
    return f"OpenPlanet_{iso_part}{safe_city}_{ssp_part}_{year}_{scen}.pdf"


_ALLOWED_IMAGE_DATA_MIMES = frozenset({"image/png", "image/jpeg", "image/jpg", "image/webp"})


def _validate_weasyprint_url(url: str) -> None:
    """Validate that a WeasyPrint asset URL is strictly a raster image data URI or bundled file."""
    from urllib.parse import unquote, urlparse

    raw = str(url or "").strip()
    if raw.startswith("data:"):
        header = raw.split(",", 1)[0].strip().lower()
        mime = header[5:].split(";", 1)[0].strip()
        if mime in _ALLOWED_IMAGE_DATA_MIMES:
            return
        raise ValueError(f"Blocked disallowed data URI media type in WeasyPrint: {header[:48]}")

    parsed = urlparse(raw)
    if parsed.scheme == "file":
        target = Path(unquote(parsed.path)).resolve()
        allowed_root = Path(__file__).resolve().parent
        if target.is_relative_to(allowed_root):
            return
        raise ValueError(f"Blocked WeasyPrint file read outside reporting/: {target}")

    raise ValueError(f"Blocked external/disallowed URL scheme in WeasyPrint: {parsed.scheme or 'unknown'}")


def _build_safe_url_fetcher() -> Any:
    """Build native WeasyPrint URLFetcher restricted to image data: URIs and reporting/ assets."""
    from weasyprint.urls import URLFetcher

    class _SafeReportingURLFetcher(URLFetcher):
        def fetch(self, url: str, headers: Optional[dict[str, str]] = None) -> Any:
            _validate_weasyprint_url(url)
            return super().fetch(url, headers=headers)

    return _SafeReportingURLFetcher(
        allowed_protocols=("data", "file"),
        allow_redirects=False,
        fail_on_errors=False,
    )


def _safe_weasyprint_url_fetcher(url: str, *args: Any, **kwargs: Any) -> Any:
    """Public helper for tests & direct validation using the native safe URLFetcher."""
    return _build_safe_url_fetcher().fetch(url)


def _render_pdf_sync(html_str: str, header_city: str, report_id: str) -> bytes:
    from weasyprint import CSS, HTML

    fc, static_css = _get_weasyprint_singletons()
    safe_fetcher = _build_safe_url_fetcher()
    dyn_css = CSS(
        string=_build_dynamic_page_css(header_city, report_id),
        font_config=fc,
        url_fetcher=safe_fetcher,
    )
    return HTML(
        string=html_str,
        base_url=str(_TEMPLATE_DIR),
        url_fetcher=safe_fetcher,
    ).write_pdf(
        stylesheets=[static_css, dyn_css],
        font_config=fc,
    )


def _format_audit_tables(
    *,
    base_proj: dict[str, Any],
    fallback_audit: dict[str, Any],
    pop: int,
    gdp: float,
    death_rate: float,
    p95: float,
    koppen: str,
    built_pct: Optional[float],
    rh_p95: float,
    iso3: Optional[str] = None,
    utci_hot_days: Optional[float] = None,
    baseline_mean_c: Optional[float] = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    at = base_proj.get("audit_trail") or fallback_audit or {}
    m = at.get("mortality") or {}
    mv = m.get("variables") or {}
    vc = mv.get("V_components") or {}

    raw_age_src = str(mv.get("pct_over65_source") or "").strip()
    age_src_map = {
        "socio_vault": "UN WPP / Socioeconomic Vault",
        "fallback_estimated": "Demographic Fallback Estimate",
    }
    age_src_display = age_src_map.get(raw_age_src, raw_age_src)

    mort_rows: list[tuple[str, str]] = [
        ("Population (<i>P</i>)", f"{pop:,}"),
        ("Crude death rate (<i>DR</i> / 1,000)", f"{float(mv.get('DR', death_rate)):.3f}"),
        ("Heatwave days (<i>HW</i> exact)", f"{float(base_proj.get('heatwave_days_exact') or mv.get('HW') or base_proj.get('heatwave_days') or 0):.2f} d/yr"),
        ("Raw excess Δ<i>T</i> above P95", f"{float(mv.get('temp_excess_c', max(0.0, float(base_proj.get('peak_tx5d_c', 0)) - p95))):.2f} °C"),
        ("Effective excess Δ<i>T</i><sub>eff</sub> (<i>S</i> = ∞, LOOCV)", f"{float(mv.get('temp_excess_effective_c', max(0.0, float(base_proj.get('peak_tx5d_c', 0)) - p95))):.3f} °C"),
        ("Relative risk (<i>RR</i>, β = 0.0801)", f"{float(mv.get('RR', 1.0)):.4f}"),
        ("Attributable fraction (<i>AF</i>)", f"{float(mv.get('AF', 0.0)):.4f} ({float(mv.get('AF', 0.0)) * 100:.2f}%)"),
        ("Composite vulnerability (<i>V</i>)", f"{float(mv.get('V', 1.0)):.4f}"),
    ]
    if mv.get("regime_acclim_mult") is not None:
        mort_rows.append(("Regime acclimatization multiplier", f"{float(mv['regime_acclim_mult']):.3f}×"))
    if mv.get("hdi_capacity_mult") is not None:
        mort_rows.append(("HDI capacity modifier", f"{float(mv['hdi_capacity_mult']):.3f}×"))
    if vc.get("gdp_ac_factor") is not None:
        mort_rows.append(("<i>V</i> component: AC / wealth", f"{float(vc['gdp_ac_factor']):.3f}"))
    if vc.get("demographic_elderly_factor") is not None:
        mort_rows.append(("<i>V</i> component: elderly share", f"{float(vc['demographic_elderly_factor']):.3f}"))
    if vc.get("healthcare_capacity_factor") is not None:
        mort_rows.append(("<i>V</i> component: healthcare capacity", f"{float(vc['healthcare_capacity_factor']):.3f}"))
    if age_src_display:
        mort_rows.append(("Age 65+ source", age_src_display))
    mort_rows.append(("Engine attributable deaths", f"{int(m.get('result', base_proj.get('attributable_deaths', 0))):,} / yr"))

    t_mean = float(base_proj.get("mean_temp_c") or 0.0)
    tx5d = float(base_proj.get("peak_tx5d_c") or 0.0)
    hw_exact = float(base_proj.get("heatwave_days_exact") or base_proj.get("heatwave_days") or 0.0)
    wbt_c = float(base_proj.get("wbt_max_c") or 0.0)
    gdp_pc = gdp / max(1, pop)
    eb = compute_hybrid_economic_breakdown(
        gdp, t_mean, tx5d, hw_exact, gdp_pc, wbt_c, koppen, built_pct, iso3=iso3,
        utci_hot_days=utci_hot_days,
        baseline_mean_c=baseline_mean_c,
    )
    branch_raw = str(eb.get("branch", "science_v2_hybrid"))
    if branch_raw == "temperate_acute_shock" and koppen.upper().startswith(("A", "B")):
        branch_lbl = "Acute-shock proxy (Burke + WBGT)"
    elif branch_raw == "temperate_acute_shock":
        branch_lbl = "Temperate acute-shock (Burke + WBGT)"
    elif branch_raw == "cool_anomaly_floor":
        branch_lbl = "Cool-anomaly disruption floor"
    else:
        branch_lbl = "Science v2 hybrid (Burke + WBGT)"

    regime_raw = str(eb.get("regime", "TEMPERATE"))
    regime_display = regime_raw.replace("_", " ").title()

    # Exact-dollar reconciliation: display L_macro, L_acute, and Blended total from the SAME evaluation
    l_macro_exact = float(eb["l_macro_usd"])
    l_acute_exact = float(eb["l_acute_raw_usd"])
    w_blend = float(eb["blend_weight"])
    blended_exact = float(eb["total_loss_usd"])

    econ_rows: list[tuple[str, str]] = [
        ("Active economic branch", branch_lbl),
        ("Climate regime", regime_display),
        ("<i>L</i><sub>macro</sub> (Burke 2015 Δ<i>g</i> proxy)", f"${round(l_macro_exact):,}"),
        ("<i>L</i><sub>acute</sub> (WBGT / infra max)", f"${round(l_acute_exact):,}"),
        ("<i>L</i><sub>labor</sub> (Dunne/Kjellstrom)", f"${round(float(eb['l_labor_usd'])):,}"),
        ("Infrastructure shock sub-term", f"${round(float(eb['l_infra_usd'])):,}"),
        ("Anti-double-counting weight (<i>w</i>)", f"{w_blend:.2f} (assumed)"),
        ("Blended total loss (USD/yr)", f"${round(blended_exact):,}"),
        ("Share of total city GDP", f"{float(eb['total_pct_gdp']):.3f}%"),
        ("Shaded WBGT (0.7·<i>T</i><sub>w</sub> + 0.3·<i>T</i><sub>a</sub>)", f"{float(eb['wbgt_shade_c']):.2f} °C"),
        ("Kjellstrom loss (H / M / L)", f"{eb['heavy_loss_pct']:.1f}% / {eb['moderate_loss_pct']:.1f}% / {eb['light_loss_pct']:.1f}%"),
        ("AC shield / outdoor labor share", f"{float(eb['ac_shield']) * 100:.1f}% / {float(eb['s_outdoor']) * 100:.1f}%"),
        ("Urban labor provenance", str(eb.get("outdoor_labor_source") or "Modelled Fallback")),
        ("AC penetration provenance", str(eb.get("ac_source_label") or "Modelled Income-Regime Curve")),
        ("GDP per capita basis", f"${round(gdp_pc):,}"),
    ]

    wb = at.get("wetbulb") or {}
    wbv = wb.get("variables") or {}
    wb_rows: list[tuple[str, str]] = []
    if wbv.get("wbt_baseline_p95_c") is not None:
        wb_rows.append(("ERA5 baseline WBT (P95 co-occurring)", f"{float(wbv['wbt_baseline_p95_c']):.2f} °C"))
    if wbv.get("wbt_warming_delta_c") is not None:
        wb_rows.append(("CMIP6 ΔWBT warming delta", f"{float(wbv['wbt_warming_delta_c']):+.2f} °C"))
    wb_rows.extend([
        ("Projected Tx5d reference", f"{float(wbv.get('tx5d_c', tx5d)):.2f} °C"),
        ("ERA5 P95 RH (context only)", f"{float(wbv.get('rh_p95_context_pct', rh_p95)):.1f}% (not paired with Tx5d)"),
        ("Survivability cap status", f"Capped at 35.0 °C: {'Yes' if wb.get('capped') else 'No'}"),
    ])
    if wb.get("computation"):
        wb_rows.append(("Audit expression", str(wb["computation"])))

    return (
        {"rows": mort_rows, "eb": eb},
        {"rows": econ_rows, "eb": eb},
        {"formula": str(wb.get("formula") or "WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT"), "rows": wb_rows},
    )


async def generate_dossier_pdf(
    *,
    city: str,
    lat: float,
    lng: float,
    ssp: str = "SSP2-4.5",
    year: int = 2050,
    canopy_pct: float = 0.0,
    cool_roof_pct: float = 0.0,
    discount_rate: int = 0,
    cover_map_data_url: Optional[str] = None,
    h3_map_data_url: Optional[str] = None,
    map_image_data_url: Optional[str] = None,
    share_url: Optional[str] = None,
    h3_resolution: Optional[int] = None,
    h3_cell_count: Optional[int] = None,
    compare_cities: Optional[list[dict[str, Any]]] = None,
) -> tuple[bytes, str]:
    """Generate the academic PDF report and filename."""
    t_start = time.perf_counter()
    methodology = _sanitize_methodology_for_pdf(load_canonical_methodology())
    comp_ssp = "SSP2-4.5" if "5-8.5" in ssp else "SSP5-8.5"

    deduped_peers = _dedupe_compare_cities(city, lat, lng, compare_cities)
    valid_cover = _valid_map_data_url(cover_map_data_url)
    valid_h3 = _valid_map_data_url(h3_map_data_url) or _valid_map_data_url(map_image_data_url)
    need_fallback = not (valid_cover and valid_h3)

    # Check bounded in-memory LRU PDF cache (only when caller didn't pass custom map PNGs)
    cache_key: Optional[tuple[Any, ...]] = None
    if need_fallback:
        peer_key = tuple((p["city"].lower().strip(), round(p["lat"], 3), round(p["lng"], 3)) for p in deduped_peers)
        cache_key = (
            city.lower().strip(),
            round(float(lat), 4),
            round(float(lng), 4),
            int(year),
            ssp,
            round(float(canopy_pct), 2),
            round(float(cool_roof_pct), 2),
            int(discount_rate),
            peer_key,
        )
        cached = _pdf_cache_get(cache_key)
        if cached is not None:
            logger.info("[pdf] cache HIT for %s (%s, %d) in %.1fms", city, ssp, year, (time.perf_counter() - t_start) * 1000)
            return cached

    t_compute = time.perf_counter()
    primary_task = compute_city_projection(
        city=city, lat=lat, lng=lng, ssp=ssp, year=year,
        canopy=0.0, cool_roof=0.0, include_hex=need_fallback, include_ai=False,
        include_eras=True, strict_coords=True,
    )
    comp_task = compute_city_projection(
        city=city, lat=lat, lng=lng, ssp=comp_ssp, year=year,
        canopy=0.0, cool_roof=0.0, include_hex=False, include_ai=False,
        include_eras=False, strict_coords=True,
    )

    async def _fetch_peer(peer: dict[str, Any]) -> Optional[dict[str, Any]]:
        try:
            return await asyncio.wait_for(
                compute_city_projection(
                    city=peer["city"], lat=peer["lat"], lng=peer["lng"],
                    ssp=ssp, year=year, canopy=0.0, cool_roof=0.0,
                    include_hex=False, include_ai=False, include_eras=False,
                    strict_coords=True,
                ),
                timeout=15.0,
            )
        except Exception as exc:
            logger.warning("[pdf] peer compare city %s skipped: %s", peer.get("city"), exc)
            return None

    peer_tasks = [_fetch_peer(p) for p in deduped_peers]
    results = await asyncio.gather(primary_task, comp_task, *peer_tasks, return_exceptions=True)
    compute_ms = (time.perf_counter() - t_compute) * 1000.0
    if isinstance(results[0], Exception):
        raise results[0]
    primary: dict[str, Any] = results[0]
    comp: Optional[dict[str, Any]] = None if isinstance(results[1], Exception) else results[1]
    peer_payloads: list[dict[str, Any]] = [
        res for res in results[2:] if isinstance(res, dict) and (res.get("projections") or [])
    ]

    up = primary.get("urban_profile") or {}
    ci = primary.get("climateIntelligence") or {}
    projections = sorted(primary.get("projections") or [], key=lambda r: int(r["year"]))
    base_proj = next((r for r in projections if int(r["year"]) == int(year)), projections[-1])

    short_city = str(up.get("city_name") or city.split(",")[0].strip() or city)
    country_name = str(up.get("country_name") or (city.split(",", 1)[1].strip() if "," in city else "Global"))
    iso3 = str(up.get("iso3")).upper() if up.get("iso3") else None
    pop = int(primary.get("population") or up.get("pop_2025") or 1_000_000)
    gdp = float(primary.get("gdp_usd") or up.get("gdp_nominal_usd") or 10e9)
    death_rate = float(primary.get("death_rate") or 7.5)
    p95 = float(primary.get("threshold_c") or 30.0)
    rh_p95 = float(primary.get("era5_humidity_p95") or 65.0)
    koppen_code = str(up.get("koppen_code") or ci.get("koppen_class") or "").strip()
    koppen_label = str(up.get("koppen_label") or ci.get("koppen_label") or "")
    built_pct = float(up["built_pct"]) if up.get("built_pct") is not None else None
    vuln = float(((base_proj.get("audit_trail") or {}).get("mortality") or {}).get("variables", {}).get("V", 1.0))

    max_c, max_r = _resolve_caps(up)
    eff_c = min(max_c, max(0, round(float(canopy_pct))))
    eff_r = min(max_r, max(0, round(float(cool_roof_pct))))
    is_adapted = eff_c > 0 or eff_r > 0
    preset_name = _detect_preset(eff_c, eff_r, max_c, max_r)
    # Half-up rounding matches JS Math.round(max * 0.5) so Partial presets agree identically (e.g. +5/+5%)
    part_c = max(1, int(math.floor(max_c * 0.5 + 0.5))) if max_c > 0 else 0
    part_r = max(1, int(math.floor(max_r * 0.5 + 0.5))) if max_r > 0 else 0

    ci_adapt_params = ci.get("adaptation_params") if isinstance(ci.get("adaptation_params"), dict) else None
    base_mean_raw = (primary.get("baseline") or {}).get("baseline_mean_c")
    baseline_mean_c = float(base_mean_raw) if isinstance(base_mean_raw, (int, float)) else None

    sc_common = dict(
        base_proj=base_proj, p95=p95, pop=pop, death_rate=death_rate, vuln=vuln,
        gdp=gdp, koppen=koppen_code or "Cfb", rh_p95=rh_p95, built_pct=built_pct, lat=lat, up=up, iso3=iso3,
        ci_params=ci_adapt_params, baseline_mean_c=baseline_mean_c,
    )
    baseline_sc = _compute_scenario(label="Baseline (0% / 0%)", short_label="Baseline (0/0)", canopy_pct=0, albedo_pct=0, is_baseline=True, **sc_common)
    active_sc = _compute_scenario(
        label=f"Active (+{eff_c}% / +{eff_r}%, {preset_name})" if is_adapted else "Baseline (0% / 0%)",
        short_label=f"Active (+{eff_c}/+{eff_r}%)" if is_adapted else "Baseline (0/0)",
        canopy_pct=eff_c, albedo_pct=eff_r, is_active=is_adapted, **sc_common,
    )
    partial_sc = _compute_scenario(label=f"Partial (+{part_c}% / +{part_r}%)", short_label=f"Partial (+{part_c}/+{part_r}%)", canopy_pct=part_c, albedo_pct=part_r, **sc_common)
    max_sc = _compute_scenario(label=f"Max Feasible (+{max_c}% / +{max_r}%)", short_label=f"Max (+{max_c}/+{max_r}%)", canopy_pct=max_c, albedo_pct=max_r, **sc_common)

    # Deduplicate by (canopy_pct, albedo_pct) so identical Active/Max or Active/Partial merge cleanly
    scenarios = [baseline_sc]
    seen_pairs: dict[tuple[int, int], dict[str, Any]] = {(0, 0): baseline_sc}
    for cand in sorted((partial_sc, max_sc, active_sc), key=lambda s: (float(s["cooling_c"]), bool(s["is_active"]))):
        pair = (int(cand["canopy_pct"]), int(cand["albedo_pct"]))
        if pair in seen_pairs:
            existing = seen_pairs[pair]
            if cand["is_active"] and not existing["is_active"] and not existing["is_baseline"]:
                existing["is_active"] = True
                if "Max Feasible" in existing["label"]:
                    existing["label"] = f"Max Feasible (+{pair[0]}% / +{pair[1]}%, Active)"
                    existing["short_label"] = f"Max (+{pair[0]}/+{pair[1]}%, Active)"
                elif "Partial" in existing["label"]:
                    existing["label"] = f"Partial (+{pair[0]}% / +{pair[1]}%, Active)"
                    existing["short_label"] = f"Partial (+{pair[0]}/+{pair[1]}%, Active)"
            continue
        scenarios.append(cand)
        seen_pairs[pair] = cand

    # Strict monotonicity guard: increasing cooling never increases TXx, WBT, HW days, deaths, or loss
    base_d_val = int(baseline_sc["mit_deaths_num"])
    base_l_val = float(baseline_sc["loss_usd"])
    prev_d, prev_l, prev_txx, prev_wbt = base_d_val, base_l_val, float(baseline_sc["mit_txx_num"]), float(baseline_sc["mit_wbt_num"])
    for sc in scenarios[1:]:
        if sc["mit_txx_num"] > prev_txx:
            sc["mit_txx_num"] = prev_txx
            sc["peak_txx"] = f"{prev_txx:.1f} °C"
        if sc["mit_wbt_num"] > prev_wbt:
            sc["mit_wbt_num"] = prev_wbt
            sc["wbt"] = f"{prev_wbt:.1f} °C"
        if sc["mit_deaths_num"] > prev_d:
            sc["mit_deaths_num"] = prev_d
            sc["saved_deaths_num"] = max(0, base_d_val - prev_d)
            sc["saved_deaths"] = f"{sc['saved_deaths_num']:,}"
            dp = ((prev_d - base_d_val) / base_d_val * 100.0) if base_d_val > 0 else 0.0
            sc["deaths_pct_change"] = _fmt_pct_signed(dp, 1)
            sc["deaths"] = f"{prev_d:,}"
            sc["deaths_str"] = f"{prev_d:,}" if sc["saved_deaths_num"] == 0 else f"{prev_d:,} ({sc['deaths_pct_change']})"
        if sc["loss_usd"] > prev_l:
            sc["loss_usd"] = prev_l
            sc["saved_loss_num"] = max(0.0, base_l_val - prev_l)
            sc["saved_loss_short"] = _fmt_usd_short(sc["saved_loss_num"])
            lp = ((prev_l - base_l_val) / base_l_val * 100.0) if base_l_val > 0 else 0.0
            sc["loss_pct_change_num"] = lp
            sc["loss_pct_change"] = _fmt_pct_signed(lp, 1)
            sc["loss_short"] = _fmt_usd_short(prev_l)
            sc["loss_str"] = sc["loss_short"] if sc["saved_loss_num"] <= 0 else f"{sc['loss_short']} ({sc['loss_pct_change']})"
        prev_d, prev_l, prev_txx, prev_wbt = int(sc["mit_deaths_num"]), float(sc["loss_usd"]), float(sc["mit_txx_num"]), float(sc["mit_wbt_num"])

    disp_sc = active_sc if is_adapted else baseline_sc

    # 30-Year ROI Sensitivity (0% / 3% / 5%) — PPP-adjusted via country_vault
    ppp_ratio, ppp_year, ppp_source_label, ppp_is_fallback = get_ppp_price_level_ratio(iso3)
    roi_target = active_sc if is_adapted else max_sc
    capex_usd = compute_adaptation_capex_usd(
        canopy_pct=float(roi_target["canopy_pct"]),
        albedo_pct=float(roi_target["albedo_pct"]),
        population=float(pop),
        gdp_usd=float(gdp),
        ppp_price_level_ratio=ppp_ratio,
    )
    ann_avoided = float(roi_target["saved_loss_num"])
    ann_lives = float(roi_target["saved_deaths_num"])
    sel_rate = discount_rate if discount_rate in (0, 3, 5) else 0
    roi_rows = []
    for r in (0, 3, 5):
        pvf = 30.0 if r == 0 else (1.0 - (1.0 + r / 100.0) ** -30.0) / (r / 100.0)
        pv_avoid = ann_avoided * pvf
        net = pv_avoid - capex_usd
        roi_pct = _fmt_pct_signed((net / capex_usd) * 100.0, 0) if capex_usd > 0 else "N/A"
        cpl = _fmt_usd_short(capex_usd / (ann_lives * 30.0)) if ann_lives > 0 and capex_usd > 0 else "N/A"
        roi_rows.append({
            "rate_pct": r,
            "selected": r == sel_rate,
            "pvf": f"{pvf:.2f}×",
            "capex": _fmt_usd_short(capex_usd),
            "pv_avoided": _fmt_usd_short(pv_avoid),
            "net_benefit": _fmt_usd_signed(net),
            "roi_pct": roi_pct,
            "cost_per_life": cpl,
        })

    conf_raw = primary.get("confidence") or {}
    n_models = int(base_proj.get("ensemble_size") or conf_raw.get("n_models") or base_proj.get("n_models") or 2)
    ens_total = int(base_proj.get("ensemble_total") or conf_raw.get("ensemble_total") or 7)
    _pdf_is_cube = str(base_proj.get("source", "")).startswith("openplanet_cube_")
    _pdf_family = "NEX-GDDP-CMIP6 v2.0" if _pdf_is_cube else "CMIP6 HighResMIP"
    ens_label = (
        f"High — {ens_total}-Model {_pdf_family} Ensemble ({n_models}/{ens_total} active models)"
        if n_models >= 5
        else f"Moderate — {n_models}/{ens_total} {_pdf_family} Models Active"
    )
    confidence = {
        "input_data_quality": conf_raw.get("input_data_quality") or ("Verified" if up else "Partial"),
        "ensemble_label": ens_label,
        "n_models": n_models,
        "ensemble_total": ens_total,
        "input_note": (
            "GHS-UCDB R2024A + World Bank nominal GDP + observed ERA5"
            if up else "regional socioeconomic fallback + observed ERA5"
        ),
    }

    # Build Table 1 real inter-model P10–P90 ensemble spread strings (shifted by active cooling if adapted)
    cool_shift = float(active_sc["cooling_c"]) if is_adapted else 0.0
    wbt_shift = float(active_sc["wbt_cooling_c"]) if is_adapted else 0.0
    hw_shift = cool_shift * 3.5

    def _rng_pair(lo_key: str, hi_key: str, fallback: float) -> tuple[float, float]:
        lo_v = base_proj.get(lo_key)
        hi_v = base_proj.get(hi_key)
        lo_f = float(lo_v) if isinstance(lo_v, (int, float)) else fallback
        hi_f = float(hi_v) if isinstance(hi_v, (int, float)) else fallback
        return (min(lo_f, fallback), max(hi_f, fallback))

    txx_lo, txx_hi = _rng_pair("txx_low", "txx_high", float(baseline_sc["mit_txx_num"]))
    base_tx5d_val = float(base_proj.get("peak_tx5d_c") or baseline_sc["mit_txx_num"])
    tx5d_lo, tx5d_hi = _rng_pair("tx5d_low", "tx5d_high", base_tx5d_val)
    wbt_lo, wbt_hi = _rng_pair("wbt_low", "wbt_high", float(baseline_sc["mit_wbt_num"]))
    hw_lo, hw_hi = _rng_pair("hw_days_low", "hw_days_high", float(base_proj.get("heatwave_days_exact") or base_proj.get("heatwave_days") or 0.0))
    d_lo, d_hi = _rng_pair("deaths_low", "deaths_high", float(baseline_sc["mit_deaths_num"]))
    l_lo, l_hi = _rng_pair("econ_loss_low", "econ_loss_high", float(baseline_sc["loss_usd"]))

    # Ensure displayed active/baseline point value always sits inside [lo, hi] after rounding
    disp_txx_f = float(disp_sc["mit_txx_num"])
    disp_tx5d_f = max(0.0, base_tx5d_val - cool_shift)
    disp_wbt_f = float(disp_sc["mit_wbt_num"])
    disp_hw_f = max(0.0, float(base_proj.get("heatwave_days_exact") or base_proj.get("heatwave_days") or 0.0) - hw_shift)

    d_ratio = (float(disp_sc["mit_deaths_num"]) / max(1.0, float(baseline_sc["mit_deaths_num"]))) if is_adapted else 1.0
    l_ratio = (float(disp_sc["loss_usd"]) / max(1.0, float(baseline_sc["loss_usd"]))) if is_adapted else 1.0

    spread_table = {
        "txx": f"{min(disp_txx_f, max(0.0, txx_lo - cool_shift)):.1f}–{max(disp_txx_f, max(0.0, txx_hi - cool_shift)):.1f} °C",
        "tx5d": f"{min(disp_tx5d_f, max(0.0, tx5d_lo - cool_shift)):.1f}–{max(disp_tx5d_f, max(0.0, tx5d_hi - cool_shift)):.1f} °C",
        "wbt": f"{min(disp_wbt_f, min(35.0, max(0.0, wbt_lo - wbt_shift))):.1f}–{max(disp_wbt_f, min(35.0, max(0.0, wbt_hi - wbt_shift))):.1f} °C",
        "hw": f"{round(min(disp_hw_f, max(0.0, hw_lo - hw_shift))):,}–{round(max(disp_hw_f, max(0.0, hw_hi - hw_shift))):,}",
        "deaths": f"{round(min(float(disp_sc['mit_deaths_num']), max(0.0, d_lo * d_ratio))):,}–{round(max(float(disp_sc['mit_deaths_num']), max(0.0, d_hi * d_ratio))):,}",
        "loss": f"{_fmt_usd_short(min(float(disp_sc['loss_usd']), max(0.0, l_lo * l_ratio)))}–{_fmt_usd_short(max(float(disp_sc['loss_usd']), max(0.0, l_hi * l_ratio)))}",
    }

    mort_audit, econ_audit, wb_audit = _format_audit_tables(
        base_proj=base_proj,
        fallback_audit=primary.get("auditTrail") or {},
        pop=pop,
        gdp=gdp,
        death_rate=death_rate,
        p95=p95,
        koppen=koppen_code or "Cfb",
        built_pct=built_pct,
        rh_p95=rh_p95,
        iso3=iso3,
        utci_hot_days=up.get("utci_hot_days_2020"),
        baseline_mean_c=baseline_mean_c,
    )

    raw_eras = primary.get("historicalEras") or {}
    eras = []
    for k in ("era1", "era2", "era3"):
        e = raw_eras.get(k)
        if isinstance(e, dict):
            pv = float(e["peak_temp"]) if e.get("peak_temp") not in (None, "") else None
            mv = float(e["avg_mean_temp"]) if e.get("avg_mean_temp") not in (None, "") else None
            if pv is not None or mv is not None:
                eras.append({"label": e.get("label") or k.upper(), "peak": pv, "mean": mv})

    def _proj_row(r: dict[str, Any]) -> dict[str, Any]:
        wbt_val = float(r.get("wbt_max_c") or 0)
        st = _wbt_short_status(wbt_val, methodology["wbt_threshold_ladder"])
        return {
            "year": int(r["year"]),
            "txx": f"{float(r.get('peak_txx_c') or r.get('peak_tx5d_c') or 0):.1f} °C",
            "tx5d": f"{float(r.get('peak_tx5d_c') or 0):.1f} °C",
            "tmean": f"{float(r.get('mean_temp_c') or 0):.1f} °C",
            "hw": f"{round(float(r.get('heatwave_days') or 0)):,}",
            "wbt": f"{wbt_val:.1f} °C",
            "deaths": f"{int(r.get('attributable_deaths') or 0):,}",
            "loss_short": _fmt_usd_short(float(r.get("economic_decay_usd") or 0)),
            "status_title": st,
        }

    primary_rows = [_proj_row(r) for r in projections]
    comp_projs = sorted((comp or {}).get("projections") or [], key=lambda r: int(r["year"]))
    comp_map = {int(r["year"]): r for r in comp_projs}
    years_list = [int(r["year"]) for r in projections]
    dual_compare_rows = [
        {
            "year": int(r["year"]),
            "p_txx": f"{float(r.get('peak_txx_c') or r.get('peak_tx5d_c') or 0):.1f} °C",
            "c_txx": f"{float(comp_map[int(r['year'])].get('peak_txx_c') or comp_map[int(r['year'])].get('peak_tx5d_c') or 0):.1f} °C" if int(r["year"]) in comp_map else "N/A",
            "p_deaths": f"{int(r.get('attributable_deaths') or 0):,}",
            "c_deaths": f"{int(comp_map[int(r['year'])].get('attributable_deaths') or 0):,}" if int(r["year"]) in comp_map else "N/A",
            "p_loss": _fmt_usd_short(float(r.get("economic_decay_usd") or 0)),
            "c_loss": _fmt_usd_short(float(comp_map[int(r["year"])].get("economic_decay_usd") or 0)) if int(r["year"]) in comp_map else "N/A",
        }
        for r in projections
    ]

    base_wbt_tier = _classify_wbt_tier(baseline_sc["mit_wbt_num"], methodology["wbt_threshold_ladder"])
    active_tier = _classify_wbt_tier(disp_sc["mit_wbt_num"], methodology["wbt_threshold_ladder"])
    wbt_ladder = [{**t, "is_active": t["tier"] == active_tier["tier"]} for t in methodology["wbt_threshold_ladder"]]

    ws_score = up.get("water_stress_score")
    ws_status = up.get("water_stress_status")
    ws_unknown = ws_status == "unknown" or ws_score is None
    comp_focus = comp_map.get(int(year))

    eb = econ_audit["eb"]
    dc = primary.get("display_contract") if isinstance(primary.get("display_contract"), dict) else {}
    infra_only_proxy = bool(dc.get("infra_only_proxy")) if dc else (
        float(eb.get("l_macro_usd") or 0.0) <= 0.0
        and float(eb.get("l_labor_usd") or 0.0) < 0.05 * max(1.0, float(eb.get("total_loss_usd") or 0.0))
    )
    econ_table1_label = (
        "Acute heat / infra-stress proxy (labor & macro ≈ $0)"
        if infra_only_proxy
        else "Direct labor & acute/macro economic loss"
    )
    econ_table1_basis = (
        "USD/yr (reduced-form proxy; excl. assets/health)"
        if infra_only_proxy
        else "USD/yr (incl. reduced-form infra stress)"
    )
    econ_scope_long = str(dc.get("economic_scope_long") or (
        "Reduced-form acute heat/infrastructure-stress proxy only (chronic Burke macro drag and shaded-WBGT labor loss are ≈ $0 at this temperature regime); insured physical asset damage, supply-chain cascades, mortality valuation (VSL), and public healthcare outlays are excluded."
        if infra_only_proxy
        else "L_acute includes the reduced-form heat/grid/infrastructure-stress shock proxy alongside shaded-WBGT labor losses; insured physical asset damage, supply-chain cascades, mortality valuation (VSL), and public healthcare outlays are excluded."
    ))
    econ_prose_phrase = (
        "in annual reduced-form acute heat/infrastructure-stress proxy loss (labor and macro ≈ $0)"
        if infra_only_proxy
        else "in annual direct labor and reduced-form macroeconomic loss"
    )
    has_txx_overlap = bool(dc.get("has_txx_overlap")) if "has_txx_overlap" in dc else False
    if not dc and comp_projs:
        for _r in projections:
            _cm = comp_map.get(int(_r["year"]))
            if _cm and float(_cm.get("peak_txx_c") or 0) < float(_r.get("peak_txx_c") or 0) - 1e-6:
                has_txx_overlap = True
                break

    abstract_paragraph = (
        f"This assessment evaluates physical heat-risk exposure for {short_city}, {country_name} "
        f"({_fmt_coord(lat, lng)}) over 2030–2050 relative to the Copernicus ERA5 2011–2020 baseline. "
        f"Under {ssp} by {year}, unmitigated peak annual daily maximum temperature (TXx) reaches "
        f"{baseline_sc['peak_txx']} ({baseline_sc['peak_tx5d']} five-day mean), generating {baseline_sc['hw_days']} "
        f"heatwave days per year, {baseline_sc['deaths']} exploratory screening attributable deaths per year "
        f"(20-event LOOCV MAPE 54.3% / MdAPE 54.0%), and {baseline_sc['loss_short']} "
        f"{econ_prose_phrase}. "
        + (
            f"With active adaptation (+{eff_c}% canopy, +{eff_r}% cool roofs), peak TXx declines by "
            f"{active_sc['cooling_display']} to {active_sc['peak_txx']}, avoiding {active_sc['saved_deaths']} deaths/yr "
            f"({active_sc['deaths_pct_change']}) and {active_sc['saved_loss_short']}/yr ({active_sc['loss_pct_change']}). "
            if is_adapted
            else f"Maximum physically feasible local adaptation (+{max_c}% canopy, +{max_r}% cool roofs) avoids "
            f"{max_sc['saved_deaths']} deaths/yr and {max_sc['saved_loss_short']}/yr in screening mode. "
        )
        + (
            f"Input data quality is {confidence['input_data_quality'].lower()}, paired with "
            f"{n_models}/{ens_total} active {_pdf_family} models"
            f"{' (offline cube, native ' + ssp + ')' if _pdf_is_cube else ' (live fallback)'}."
        )
    )

    key_findings = [
        (
            f"Extreme-heat trajectory: By {year} under {ssp}, unmitigated Peak TXx reaches {baseline_sc['peak_txx']} "
            f"with {baseline_sc['hw_days']} heatwave days/yr above the local ERA5 P95 threshold ({p95:.1f} °C), placing "
            f"baseline peak wet-bulb ({baseline_sc['wbt']}) in the “{base_wbt_tier['tier']}” tier."
        ),
        (
            f"Local adaptation effect: Active cooling (+{eff_c}% canopy, +{eff_r}% cool roofs) reduces Peak TXx by "
            f"{active_sc['cooling_display']} and wet-bulb by \u2212{active_sc['wbt_cooling_c_str']} °C (active tier: "
            f"“{active_tier['tier']}”), shifting exploratory screening mortality to {active_sc['deaths']}/yr "
            f"({active_sc['deaths_pct_change']}) and direct economic loss to {active_sc['loss_short']}/yr "
            f"({active_sc['loss_pct_change']})."
            if is_adapted
            else f"Baseline screening burden and ceiling: Unmitigated {year} estimates stand at {baseline_sc['deaths']} deaths/yr "
            f"(ensemble P10–P90: {spread_table['deaths']}) and {baseline_sc['loss_short']}/yr (P10–P90: {spread_table['loss']}). "
            f"Local feasibility caps permit up to {max_sc['cooling_display']} dry-bulb cooling."
        ),
        (
            f"Emissions-pathway sensitivity: Under {comp_ssp} in {year}, Peak TXx shifts to "
            f"{float(comp_focus.get('peak_txx_c') or comp_focus.get('peak_tx5d_c') or 0):.1f} °C with "
            f"{int(comp_focus.get('attributable_deaths') or 0):,} attributable deaths/yr, underscoring the combined value of "
            f"global decarbonization and urban cooling measures."
            if comp_focus
            else f"Adaptation constraints limit feasible dry-bulb cooling to {max_sc['cooling_display']} across combined canopy and cool-roof deployment."
        ),
    ]

    hex_grid = primary.get("hexGrid") or []
    active_cool = active_sc["cooling_c"] if is_adapted else 0.0
    table1_peak_txx = round(float(disp_sc["mit_txx_num"]), 1)
    domain_min_c, domain_max_c = compute_h3_temp_domain(
        hex_grid,
        active_cool,
        float(base_proj.get("peak_txx_c") or base_proj.get("peak_tx5d_c") or 30.0),
        anchor_max_c=table1_peak_txx,
    )
    raw_hex_temps = sorted(
        float(t) - active_cool
        for item in hex_grid
        if isinstance((t := item.get("temp_c") if item.get("temp_c") is not None else item.get("temp")), (int, float))
        and math.isfinite(float(t))
    )
    if raw_hex_temps:
        _raw_lo, _raw_hi = raw_hex_temps[0], raw_hex_temps[-1]
        _shift = float(table1_peak_txx) - _raw_hi
        full_min_c, full_max_c = _raw_lo + _shift, float(table1_peak_txx)
    else:
        full_min_c, full_max_c = domain_min_c, domain_max_c
    thermal_scale_label = (
        f"5th–100th percentile display scale {domain_min_c:.1f}\u00a0°C – {domain_max_c:.1f}\u00a0°C "
        f"(full cell range {full_min_c:.1f}\u00a0°C – {full_max_c:.1f}\u00a0°C)"
        if abs(full_min_c - domain_min_c) >= 0.05
        else f"{domain_min_c:.1f}\u00a0°C – {domain_max_c:.1f}\u00a0°C"
    )
    if h3_resolution is None or h3_cell_count is None:
        inferred_res, inferred_count = _infer_hex_meta(hex_grid)
        h3_resolution = h3_resolution if h3_resolution is not None else inferred_res
        h3_cell_count = h3_cell_count if h3_cell_count is not None else inferred_count

    t_maps = time.perf_counter()
    if need_fallback:
        fb_cover, fb_h3 = await render_fallback_maps(
            lat=lat,
            lng=lng,
            city_label=short_city,
            hex_grid=hex_grid,
            cooling_c=active_cool,
            fallback_peak_c=float(base_proj.get("peak_txx_c") or base_proj.get("peak_tx5d_c") or 30.0),
            anchor_max_c=table1_peak_txx,
            need_cover=valid_cover is None,
            need_h3=valid_h3 is None,
        )
        valid_cover = valid_cover or fb_cover
        valid_h3 = valid_h3 or fb_h3
    maps_ms = (time.perf_counter() - t_maps) * 1000.0

    # Conditional Cross-City Comparative Summary (ONLY when user compared peer cities)
    comparison_rows: list[dict[str, Any]] = []
    comparison_insight = ""
    if peer_payloads:
        def _build_cmp_row(payload: dict[str, Any], is_primary_row: bool = False) -> dict[str, Any]:
            pup = payload.get("urban_profile") or {}
            pci = payload.get("climateIntelligence") or {}
            p_list = sorted(payload.get("projections") or [], key=lambda r: int(r["year"]))
            p_row = next((r for r in p_list if int(r["year"]) == int(year)), p_list[-1])
            p_name = str(pup.get("city_name") or (payload.get("resolvedLocation") or {}).get("city") or "City").split(",")[0].strip()
            p_kop = str(pup.get("koppen_code") or pci.get("koppen_class") or "").strip()
            p_pop = int(payload.get("population") or pup.get("pop_2025") or 0)
            p_txx = float(p_row.get("peak_txx_c") or p_row.get("peak_tx5d_c") or 0.0)
            p_wbt = float(p_row.get("wbt_max_c") or 0.0)
            p_hw = round(float(p_row.get("heatwave_days") or 0))
            p_deaths = int(p_row.get("attributable_deaths") or 0)
            p_loss = float(p_row.get("economic_decay_usd") or 0.0)
            p_ws = pup.get("water_stress_score")
            p_ws_status = pup.get("water_stress_status")
            ws_txt = "Unavailable" if (p_ws_status == "unknown" or p_ws is None) else f"{float(p_ws):.1f}/5"
            return {
                "city": p_name,
                "city_label": f"{p_name} ({p_kop})" if p_kop else p_name,
                "is_primary": is_primary_row,
                "pop_str": _fmt_pop_compact(p_pop) if p_pop > 0 else "N/A",
                "txx_num": p_txx,
                "txx_str": f"{p_txx:.1f}\u00a0°C",
                "wbt_num": p_wbt,
                "wbt_str": f"{p_wbt:.1f}\u00a0°C",
                "hw_str": f"{p_hw:,}",
                "deaths_num": p_deaths,
                "deaths_str": f"{p_deaths:,}",
                "loss_num": p_loss,
                "loss_str": _fmt_usd_short(p_loss),
                "ws_str": ws_txt,
            }

        comparison_rows = [_build_cmp_row(primary, is_primary_row=True)]
        for pp in peer_payloads:
            comparison_rows.append(_build_cmp_row(pp, is_primary_row=False))

        hottest = max(comparison_rows, key=lambda r: r["txx_num"])
        most_humid = max(comparison_rows, key=lambda r: r["wbt_num"])
        costliest = max(comparison_rows, key=lambda r: r["loss_num"])
        n_tot = len(comparison_rows)

        if hottest["city"] == most_humid["city"] == costliest["city"]:
            lead_sentence = (
                f"Across the {n_tot} compared urban centres under {ssp} ({year}, unmitigated baseline), "
                f"{hottest['city']} leads all three headline indicators with Peak TXx {hottest['txx_str']}, "
                f"Peak WBT {hottest['wbt_str']}, and annual direct economic loss of {hottest['loss_str']}."
            )
        else:
            lead_sentence = (
                f"Across the {n_tot} compared urban centres under {ssp} ({year}, unmitigated baseline), "
                f"{hottest['city']} records the highest Peak TXx ({hottest['txx_str']}), "
                f"{most_humid['city']} exhibits the highest Peak WBT ({most_humid['wbt_str']}), and "
                f"{costliest['city']} incurs the largest annual direct economic loss ({costliest['loss_str']})."
            )

        if n_tot >= 4:
            loss_rank = sorted(comparison_rows, key=lambda r: r["loss_num"], reverse=True).index(comparison_rows[0]) + 1
            death_rank = sorted(comparison_rows, key=lambda r: r["deaths_num"], reverse=True).index(comparison_rows[0]) + 1
            tail_sentence = (
                f" {short_city} ranks #{death_rank} of {n_tot} in exploratory screening mortality "
                f"and #{loss_rank} of {n_tot} in direct economic exposure."
            )
        else:
            prim_row = comparison_rows[0]
            tail_sentence = (
                f" {short_city} registers {prim_row['deaths_str']} exploratory screening deaths/yr "
                f"and {prim_row['loss_str']} in direct economic exposure on the shared baseline."
            )
        comparison_insight = lead_sentence + tail_sentence

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    report_id = _make_report_id(short_city, int(year), ssp, now_iso)
    issued_date = dt.datetime.now(dt.timezone.utc).strftime("%B %d, %Y")
    resolved_share = share_url or (
        f"https://openplanetrisk.com/dashboard?city={short_city}&lat={lat:.4f}&lng={lng:.4f}"
        f"&year={year}&ssp={ssp}&canopy={eff_c}&albedo={eff_r}"
    )

    utci_summary = None
    if up.get("utci_hot_days_2020") is not None:
        delta = up.get("utci_hot_days_delta_50yr")
        d_txt = f" ({int(round(delta)):+d} since 1970)" if isinstance(delta, (int, float)) else ""
        utci_summary = f"{int(round(up['utci_hot_days_2020']))} d/yr (2020){d_txt}"

    canopy_cap_note = None
    adaptation_reason = _sanitize_reason(up.get("mitigation_reason"), ws_score, ws_status)
    if up.get("canopy_water_warning"):
        canopy_cap_note = (
            f"High-irrigation canopy expansion is constrained by Aqueduct water stress "
            f"(caps: +{max_c}% canopy, +{max_r}% cool roofs)."
        )
    elif ws_unknown:
        # Single clean, non-contradictory disclosure (suppress duplicate text in adaptation_reason)
        if adaptation_reason and ("aqueduct" in adaptation_reason.lower() or "water-stress" in adaptation_reason.lower()):
            adaptation_reason = None
        canopy_cap_note = (
            f"Aqueduct 4.0 water-stress coverage is unavailable for this coordinate; "
            f"canopy expansion is capped at +{max_c}% and cool roofs at +{max_r}%, "
            f"and local water availability should be verified before irrigation-dependent planting."
        )

    header_city = f"{short_city}, {country_name}"

    h3_res_label = f"Resolution {h3_resolution}" if h3_resolution else "r7–r9 Adaptive"
    def _fig8_bar_desc(sc: dict[str, Any]) -> str:
        lbl = str(sc.get("label") or "")
        if sc.get("is_baseline"):
            return "baseline"
        if "Max Feasible" in lbl:
            return "maximum physically feasible (active)" if sc.get("is_active") else "maximum physically feasible"
        if "Partial" in lbl:
            return "partial (active)" if sc.get("is_active") else "partial"
        if sc.get("is_active"):
            return "active user-selected"
        return lbl.lower()

    _f8_parts = [_fig8_bar_desc(s) for s in scenarios]
    if len(_f8_parts) >= 2:
        _f8_list = ", ".join(_f8_parts[:-1]) + f", and {_f8_parts[-1]}"
    else:
        _f8_list = _f8_parts[0] if _f8_parts else "baseline"
    fig8_caption = f"Annual direct economic loss (USD/yr) across {_f8_list} adaptation portfolios for {short_city} ({year}, {ssp})."

    elev_src_raw = str((primary.get("resolvedLocation") or {}).get("elevation_source") or "")
    dem_provider_label, _ = _format_dem_provider(elev_src_raw)
    raw_lcz_label = str(up.get("lcz_label") or "").strip()
    lcz_display = f"{raw_lcz_label} (WUDAPT modal class)" if raw_lcz_label else "Urban Core"
    page12_license_line = (
        "MIT (code) · CC0-1.0 (NEX-GDDP-CMIP6 v2.0) · Copernicus ERA5 · CC-BY-4.0 (GHS-UCDB/WDI/Aqueduct/WorldCover) · Open-Meteo NC tier fallback-only"
        if _pdf_is_cube
        else "MIT (code) · CC-BY-4.0 (NC API tier — Open-Meteo HighResMIP fallback) · Copernicus ERA5 · GHS-UCDB/WDI/Aqueduct/WorldCover"
    )

    context: dict[str, Any] = {
        "css_content": "",
        "econ_table1_label": econ_table1_label,
        "econ_table1_basis": econ_table1_basis,
        "econ_scope_long": econ_scope_long,
        "has_txx_overlap": has_txx_overlap,
        "is_cube": _pdf_is_cube,
        "ensemble_family": _pdf_family,
        "dem_provider_label": dem_provider_label,
        "page12_license_line": page12_license_line,
        "fig8_caption": fig8_caption,
        "report_id": report_id,
        "issued_date": issued_date,
        "engine_version": methodology["version"]["engine"],
        "short_city": short_city,
        "country_name": country_name,
        "iso3": iso3,
        "ucdb_id": up.get("ucdb_id"),
        "coords_label": _fmt_coord(lat, lng),
        "elevation_label": f"{round(float(primary['resolvedLocation']['elevation']))} m" if (primary.get("resolvedLocation") or {}).get("elevation") is not None else "Unavailable",
        "koppen_code": koppen_code or None,
        "koppen_label": koppen_label,
        "koppen_2070_label": (
            f"SSP2-4.5: {up.get('koppen_ssp245_2070') or 'N/A'} · SSP5-8.5: {up.get('koppen_ssp585_2070') or 'N/A'}"
            if (up.get("koppen_ssp245_2070") or up.get("koppen_ssp585_2070")) else None
        ),
        "lcz_label": lcz_display,
        "population_str": f"{pop:,}",
        "pop_density_str": f"{round(float(up['pop_density_per_km2'])):,} /km² (rank #{up.get('global_pop_rank')})" if up.get("pop_density_per_km2") is not None else "Unavailable",
        "gdp_str": _fmt_usd_short(gdp),
        "gdp_pc_str": f"${round(gdp / max(1, pop)):,}",
        "death_rate_str": f"{death_rate:.2f} / 1,000",
        "urban_labor_str": f"{float(eb['s_outdoor']) * 100:.1f}%",
        "urban_labor_source": str(eb.get("outdoor_labor_source") or "Modelled Fallback"),
        "urban_labor_res": "National Urban Proxy" if eb.get("outdoor_labor_year") else "Modelled",
        "ac_est_str": f"{float(eb.get('ac_ownership_est', eb['ac_shield'])) * 100:.1f}%",
        "ac_source_label": str(eb.get("ac_source_label") or "Modelled Income-Regime Curve"),
        "ppp_ratio_str": f"{ppp_ratio:.2f}× US",
        "ppp_source_label": ppp_source_label,
        "ppp_res": "Default Fallback" if ppp_is_fallback else "National Proxy",
        "ppp_year": ppp_year,
        "hdi_str": f"{float(up['hdi_2020']):.3f}" if up.get("hdi_2020") is not None else "Unavailable",
        "built_pct_str": f"{built_pct:.1f}%" if built_pct is not None else "Unavailable",
        "height_str": f"{float(up['building_height_avg_m']):.1f} m" if up.get("building_height_avg_m") is not None else "Unavailable",
        "canopy_albedo_str": (
            f"{float(up['current_tree_canopy_pct']):.1f}% / {float(up.get('current_surface_albedo') or 0):.2f}"
            if up.get("current_tree_canopy_pct") is not None else "Unavailable"
        ),
        "water_stress_str": "Unknown / No Aqueduct Coverage" if ws_unknown else f"{float(ws_score):.2f} / 5 ({up.get('water_stress_label') or 'Reported'})",
        "water_stress_tag": "Unavailable" if ws_unknown else "City-Specific",
        "ssp": ssp,
        "comp_ssp": comp_ssp,
        "year": int(year),
        "is_adapted": is_adapted,
        "active_canopy_pct": eff_c,
        "active_albedo_pct": eff_r,
        "confidence": confidence,
        "spread_table": spread_table,
        "base": baseline_sc,
        "active": active_sc,
        "disp": disp_sc,
        "abstract_paragraph": abstract_paragraph,
        "key_findings": key_findings,
        "baseline_mean_str": f"{float((primary.get('baseline') or {}).get('baseline_mean_c') or 0):.1f} °C",
        "era5_p95_str": f"{p95:.1f} °C",
        "rh_p95_str": f"{rh_p95:.0f}%",
        "eras": eras,
        "utci_summary": utci_summary,
        "primary_rows": primary_rows,
        "comp_rows": bool(comp_projs),
        "dual_compare_rows": dual_compare_rows,
        "txx_crossover_note": (
            txx_note := _compute_txx_crossover_note(
                lat, lng, int(year), (primary.get("resolvedLocation") or {}).get("elevation")
            )
        ),
        "provenance_box": _build_provenance_box(
            short_city=short_city,
            country_name=country_name,
            ucdb_id=up.get("ucdb_id"),
            lat=lat,
            lng=lng,
            ssp=ssp,
            year=int(year),
            base_proj=base_proj,
            primary=primary,
            elevation_src=str((primary.get("resolvedLocation") or {}).get("elevation_source") or ""),
            txx_crossover_note=txx_note,
            engine_version=methodology["version"]["engine"],
        ),
        "wbt_tier": active_tier,
        "wbt_ladder": wbt_ladder,
        "grid_stress_str": f"{round(float(base_proj.get('grid_stress_factor') or 0)):,}",
        "uhi_str": f"+{float(base_proj.get('uhi_intensity_c') or 0):.1f} °C",
        "h3_resolution_label": h3_res_label,
        "h3_cell_count_str": f"{h3_cell_count:,}" if h3_cell_count else "Adaptive urban grid",
        "coverage_label": format_coverage_label(
            str((primary.get("metadata") or {}).get("coverage_method") or primary.get("coverage_method") or "")
        ),
        "wb_audit": wb_audit,
        "mort_audit": mort_audit,
        "econ_audit": econ_audit,
        "adaptation_primary": up.get("mitigation_primary_action") or "Urban tree canopy expansion and high-albedo reflective roofs",
        "adaptation_reason": adaptation_reason,
        "canopy_cap_note": canopy_cap_note,
        "comparison_rows": comparison_rows,
        "comparison_insight": comparison_insight,
        "scenarios": scenarios,
        "roi_target_label": f"active portfolio (+{eff_c}% canopy, +{eff_r}% cool roofs)" if is_adapted else f"maximum feasible portfolio (+{max_c}% canopy, +{max_r}% cool roofs)",
        "roi_rows": roi_rows,
        "methodology": methodology,
        "cover_map_data_url": valid_cover,
        "h3_map_data_url": valid_h3,
        "map_image_data_url": valid_h3,
        "share_url": resolved_share,
        "share_url_display": _format_share_url_html(resolved_share),
        # Pure academic inline SVGs (NO world locator!)
        "thermal_domain_str": thermal_scale_label,
        "thermal_legend_svg": render_thermal_colorbar_svg(domain_min_c, domain_max_c),
        "global_legend_svg": render_thermal_colorbar_svg(domain_min_c, domain_max_c),
        "historical_eras_svg": render_historical_eras_svg(eras) if eras else "",
        "dual_ssp_svg": render_dual_ssp_svg(
            years_list,
            [float(r.get("peak_txx_c") or r.get("peak_tx5d_c") or 0) for r in projections],
            [float(comp_map[y].get("peak_txx_c") or comp_map[y].get("peak_tx5d_c") or 0) if y in comp_map else None for y in years_list],
            f"{ssp} (P50 median)",
            f"{comp_ssp} (comparison)",
            low_pts=[float(r["txx_low"]) if isinstance(r.get("txx_low"), (int, float)) else None for r in projections],
            high_pts=[float(r["txx_high"]) if isinstance(r.get("txx_high"), (int, float)) else None for r in projections],
        ),
        "wbt_ladder_svg": render_wbt_ladder_svg(
            years_list,
            [float(r.get("wbt_max_c") or 0) for r in projections],
            [float(comp_map[y].get("wbt_max_c") or 0) if y in comp_map else None for y in years_list],
            f"{ssp} wet-bulb",
            f"{comp_ssp} wet-bulb",
            low_pts=[float(r["wbt_low"]) if isinstance(r.get("wbt_low"), (int, float)) else None for r in projections],
            high_pts=[float(r["wbt_high"]) if isinstance(r.get("wbt_high"), (int, float)) else None for r in projections],
        ),
        "mortality_bars_svg": render_mortality_bars_svg(
            years_list,
            [float(r.get("attributable_deaths") or 0) for r in projections],
            int(year),
            float(active_sc["mit_deaths_num"]) if is_adapted else None,
        ),
        "economic_channels_svg": render_economic_channels_svg(
            float(eb["l_macro_usd"]),
            float(eb["l_acute_raw_usd"]),
            float(eb["total_loss_usd"]),
        ),
        "adaptation_svg": render_adaptation_comparison_svg(scenarios),
        "qr_svg": render_qr_svg(resolved_share),
    }

    html_str = _JINJA_ENV.get_template("dossier.html").render(**context)
    t_wp = time.perf_counter()
    pdf_bytes = await asyncio.to_thread(_render_pdf_sync, html_str, header_city, report_id)
    weasyprint_ms = (time.perf_counter() - t_wp) * 1000.0
    filename = build_dossier_filename(short_city, iso3, ssp, int(year), is_adapted, eff_c, eff_r)
    total_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info(
        "[pdf] %s (%s, %d, peers=%d) compute=%.0fms maps=%.0fms weasyprint=%.0fms total=%.0fms size=%dB",
        short_city, ssp, year, len(peer_payloads), compute_ms, maps_ms, weasyprint_ms, total_ms, len(pdf_bytes),
    )
    if cache_key is not None:
        _pdf_cache_put(cache_key, pdf_bytes, filename)
    return pdf_bytes, filename
