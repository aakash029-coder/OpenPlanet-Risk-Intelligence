#!/usr/bin/env python3
"""
scripts/qa_pdf_gate.py — 100% zero-AI, zero-token, offline deterministic PDF QA gate.

Runs 6 strict automated audits via `pdfplumber` + `Pillow` (zero LLM calls, zero
network flakiness, $0 forever):
  1. Font & Size Whitelist (no DejaVu / IBM-Plex / Helvetica; no non-sub/sup < 7.0pt)
  2. Smart Text/Label Collision Detector (overlapping word bboxes)
  3. Pagination & Dead-Space Audit (interior >= 62%, final >= 45%, no orphan headings)
  4. Offline Grammar, Punctuation & Code-Leak Linter
  5. Math & Scientific Parity Check (adapted <= baseline, no 1.5/5, §10.1–§10.6, [15])
  6. Map Image & OpenPlanet 4-Stop Thermal Pixel Check (Cover + tight H3 Figure 4)

Usage:
  .venv/bin/python scripts/qa_pdf_gate.py                  # 4-archetype offline matrix
  .venv/bin/python scripts/qa_pdf_gate.py --pdf path.pdf   # audit any exported PDF
"""
from __future__ import annotations

import argparse
import asyncio
import io
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ensure macOS Homebrew Pango/Cairo resolves cleanly before importing WeasyPrint
if os.name == "posix" and Path("/opt/homebrew/lib/libpango-1.0.0.dylib").exists():
    cur_dyld = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
    if "/opt/homebrew/lib" not in cur_dyld:
        os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = (
            f"/opt/homebrew/lib:{cur_dyld}" if cur_dyld else "/opt/homebrew/lib"
        )

import h3  # noqa: E402
import pdfplumber  # noqa: E402
from PIL import Image  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from climate_engine.reporting.map_fallback import (  # noqa: E402
    _OUT_H,
    _OUT_W,
    _choose_zoom,
    _lnglat_to_world_px,
)
from climate_engine.reporting.pdf_service import generate_dossier_pdf  # noqa: E402

FORBIDDEN_FONTS = ("DejaVu", "IBM-Plex", "IBMPlex", "Helvetica")

THERMAL_SAMPLES: tuple[tuple[int, int, int], ...] = (
    (207, 234, 226),  # #CFEAE2 Very low (Cool Seafoam Mint)
    (138, 202, 183),  # #8ACAB7 Low (Rich Sage Teal)
    (244, 207, 101),  # #F4CF65 Moderate (Publication Amber Gold)
    (228, 125, 75),   # #E47D4B High (Warm Terracotta Orange)
    (181, 43, 56),    # #B52B38 Very high (Deep Academic Crimson)
)


@dataclass
class AuditResult:
    name: str
    pages: int
    size_bytes: int
    elapsed_s: float
    page_fills: list[float]
    errors: list[str]


def _make_hex_grid(lat: float, lng: float, base_min: float, base_max: float, ring_k: int = 3) -> list[dict[str, Any]]:
    center = h3.latlng_to_cell(lat, lng, 8)
    cells = sorted(h3.grid_disk(center, ring_k))
    n = max(1, len(cells) - 1)
    out: list[dict[str, Any]] = []
    for i, hx in enumerate(cells):
        c_lat, c_lng = h3.cell_to_latlng(hx)
        # Smooth radial UHI gradient from cool edges to hot core
        d = h3.grid_distance(center, hx)
        frac = max(0.0, min(1.0, 1.0 - (d / max(1, ring_k)) * 0.85))
        t = base_min + frac * (base_max - base_min) + (i % 3) * 0.05
        out.append({"hex_id": hx, "position": [c_lng, c_lat], "temp_c": round(t, 2)})
    _ = n
    return out


def _archetype_payload(
    *,
    city: str,
    country: str,
    iso3: str,
    cc: str,
    lat: float,
    lng: float,
    elev: float,
    pop: int,
    gdp: float,
    dr: float,
    hdi: float,
    koppen: str,
    koppen_label: str,
    tmean_base: float,
    p95: float,
    tx5d_2050: float,
    txx_2050: float,
    wbt_2050: float,
    hw_2050: float,
    deaths_2050: int,
    loss_2050: float,
    rh_p95: float,
    ws_score: Optional[float],
    ws_status: str,
    ws_label: Optional[str],
    max_canopy: int,
    roof_cap: float,
    ssp: str,
) -> dict[str, Any]:
    is_585 = "5-8.5" in ssp
    dt = 1.2 if is_585 else 0.0
    tmean_2050 = tmean_base + 1.6 + dt * 0.7
    hex_grid = _make_hex_grid(lat, lng, txx_2050 - 2.8, txx_2050 + dt, ring_k=3)
    return {
        "threshold_c": p95,
        "tx5d_baseline_c": tx5d_2050 - 1.5,
        "txx_baseline_c": txx_2050 - 1.5,
        "cooling_offset_c": 0.0,
        "gdp_usd": gdp,
        "population": pop,
        "death_rate": dr,
        "era5_humidity_p95": rh_p95,
        "baseline": {"baseline_mean_c": tmean_base},
        "resolvedLocation": {"city": f"{city}, {country}", "lat": lat, "lng": lng, "elevation": elev, "country_code": cc},
        "confidence": {
            "tier": "HIGH",
            "label": "Verified · 7-Model CMIP6 Ensemble (7/7)",
            "input_data_quality": "Verified",
            "ensemble_tier": "HIGH",
            "ensemble_label": "High — 7-Model CMIP6 HighResMIP Ensemble (7/7 active models)",
            "n_models": 7,
            "ensemble_size": 7,
            "ensemble_total": 7,
            "historical_data_available": True,
        },
        "climateIntelligence": {"koppen_class": koppen, "koppen_label": koppen_label},
        "urban_profile": {
            "ucdb_id": 10001 + (pop % 9000),
            "city_name": city,
            "country_name": country,
            "iso3": iso3,
            "pop_2025": pop,
            "pop_density_per_km2": round(pop / 280.0, 1),
            "global_pop_rank": max(1, min(9000, int(1e9 / max(1, pop)))),
            "built_pct": 62.5,
            "building_height_avg_m": 12.4,
            "lcz_label": "Compact Midrise",
            "koppen_code": koppen,
            "koppen_label": koppen_label,
            "koppen_ssp245_2070": koppen,
            "koppen_ssp585_2070": koppen,
            "utci_hot_days_1970": 18,
            "utci_hot_days_1990": 24,
            "utci_hot_days_2020": 32,
            "utci_hot_days_delta_50yr": 14,
            "hdi_2020": hdi,
            "current_tree_canopy_pct": 14.5,
            "current_surface_albedo": 0.16,
            "water_stress_score": ws_score,
            "water_stress_status": ws_status,
            "water_stress_label": ws_label,
            "canopy_water_warning": bool(ws_score is not None and ws_score >= 3.5),
            "mitigation_primary_action": "High-Albedo Cool Roofs",
            "mitigation_secondary_action": "Shaded Urban Corridors",
            "mitigation_reason": (
                "Tree canopy (14.5%) and Aqueduct 4.0 water-stress coverage are relatively balanced."
                if ws_status == "known"
                else "Impervious urban morphology favors reflective cool roofs and targeted tree planting."
            ),
            "max_feasible_canopy_increase_pct": max_canopy,
            "paintable_roof_fraction_cap": roof_cap,
        },
        "historicalEras": {
            "era1": {"label": "1995–2004", "peak_temp": f"{tx5d_2050 - 2.3:.1f}", "avg_mean_temp": f"{tmean_base - 0.5:.1f}"},
            "era2": {"label": "2005–2014", "peak_temp": f"{tx5d_2050 - 1.9:.1f}", "avg_mean_temp": f"{tmean_base - 0.2:.1f}"},
            "era3": {"label": "2015–2024", "peak_temp": f"{tx5d_2050 - 1.4:.1f}", "avg_mean_temp": f"{tmean_base + 0.3:.1f}"},
        },
        "metadata": {"data_lineage": "empirical_api", "color_scale_domain": [txx_2050 - 2.8, txx_2050 + dt]},
        "hexGrid": hex_grid,
        "projections": [
            {
                "year": 2030,
                "peak_txx_c": txx_2050 - 1.1 + dt * 0.4,
                "peak_tx5d_c": tx5d_2050 - 1.1 + dt * 0.4,
                "mean_temp_c": tmean_2050 - 0.7,
                "heatwave_days": max(1, round(hw_2050 * 0.65)),
                "heatwave_days_exact": round(hw_2050 * 0.65, 2),
                "wbt_max_c": wbt_2050 - 0.9 + dt * 0.3,
                "attributable_deaths": max(0, round(deaths_2050 * 0.65)),
                "economic_decay_usd": round(loss_2050 * 0.60, 2),
                "uhi_intensity_c": 2.9,
                "grid_stress_factor": 120,
                "survivability_status": "STABLE" if wbt_2050 - 0.9 < 26.0 else "CAUTION",
                "n_models": 2,
            },
            {
                "year": 2040,
                "peak_txx_c": txx_2050 - 0.5 + dt * 0.7,
                "peak_tx5d_c": tx5d_2050 - 0.5 + dt * 0.7,
                "mean_temp_c": tmean_2050 - 0.3,
                "heatwave_days": max(1, round(hw_2050 * 0.83)),
                "heatwave_days_exact": round(hw_2050 * 0.83, 2),
                "wbt_max_c": wbt_2050 - 0.4 + dt * 0.5,
                "attributable_deaths": max(0, round(deaths_2050 * 0.83)),
                "economic_decay_usd": round(loss_2050 * 0.80, 2),
                "uhi_intensity_c": 3.0,
                "grid_stress_factor": 165,
                "survivability_status": "DANGER" if wbt_2050 - 0.4 >= 28.0 else "STABLE",
                "n_models": 2,
            },
            {
                "year": 2050,
                "peak_txx_c": txx_2050 + dt,
                "txx_low": txx_2050 - 0.8 + dt,
                "txx_high": txx_2050 + 0.9 + dt,
                "peak_tx5d_c": tx5d_2050 + dt,
                "tx5d_low": tx5d_2050 - 0.7 + dt,
                "tx5d_high": tx5d_2050 + 0.8 + dt,
                "mean_temp_c": tmean_2050,
                "heatwave_days": max(1, round(hw_2050)),
                "heatwave_days_exact": round(hw_2050, 2),
                "hw_days_low": max(1.0, round(hw_2050 * 0.82, 1)),
                "hw_days_high": round(hw_2050 * 1.21, 1),
                "wbt_max_c": wbt_2050 + dt * 0.6,
                "wbt_low": wbt_2050 - 0.7 + dt * 0.6,
                "wbt_high": min(35.0, wbt_2050 + 0.8 + dt * 0.6),
                "attributable_deaths": deaths_2050,
                "deaths_low": max(0, round(deaths_2050 * 0.80)),
                "deaths_high": round(deaths_2050 * 1.22),
                "economic_decay_usd": round(loss_2050, 2),
                "econ_loss_low": round(loss_2050 * 0.85, 2),
                "econ_loss_high": round(loss_2050 * 1.18, 2),
                "uhi_intensity_c": 3.1,
                "grid_stress_factor": 210,
                "survivability_status": "DANGER" if wbt_2050 >= 28.0 else "STABLE",
                "n_models": 7,
                "ensemble_size": 7,
                "ensemble_total": 7,
                "audit_trail": {
                    "mortality": {
                        "variables": {
                            "DR": dr,
                            "HW": hw_2050,
                            "AF": 0.145,
                            "V": 0.92,
                            "regime_acclim_mult": 1.0,
                            "hdi_capacity_mult": 0.86,
                            "V_components": {
                                "gdp_ac_factor": 0.82,
                                "demographic_elderly_factor": 1.15,
                                "healthcare_capacity_factor": 0.84,
                            },
                            "pct_over65_source": "socio_vault",
                            "RR": 1.17,
                            "temp_excess_c": max(0.0, tx5d_2050 - p95),
                            "temp_excess_effective_c": 1.95,
                        },
                        "result": deaths_2050,
                    },
                    "wetbulb": {
                        "formula": "WBT = ERA5_WBT_p95 (co-occurring Stull 2011) + CMIP6_ΔWBT",
                        "variables": {
                            "wbt_baseline_p95_c": wbt_2050 - 1.1,
                            "wbt_warming_delta_c": 1.1 + dt * 0.6,
                            "tx5d_c": tx5d_2050 + dt,
                            "rh_p95_context_pct": rh_p95,
                        },
                        "computation": f"{wbt_2050 + dt * 0.6:.2f}°C = {wbt_2050 - 1.1:.2f}°C + {1.1 + dt * 0.6:.2f}°C",
                        "capped": False,
                    },
                },
            },
        ],
    }


def _offline_basemap_mock(min_lng: float, min_lat: float, max_lng: float, max_lat: float, provider: str = "osm"):
    pad_frac = 0.14 if provider == "opentopo" else 0.10
    z = _choose_zoom(min_lng, min_lat, max_lng, max_lat, pad_frac=pad_frac, max_zoom=13 if provider == "opentopo" else 14)
    cx, cy = _lnglat_to_world_px((min_lng + max_lng) / 2.0, (min_lat + max_lat) / 2.0, z)
    img = Image.new("RGBA", (_OUT_W, _OUT_H), (242, 245, 248, 255))
    return img, z, cx - _OUT_W / 2.0, cy - _OUT_H / 2.0


def _color_distance_sq(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _check_thermal_h3_image(img: Image.Image) -> tuple[bool, float, str]:
    w, h = img.size
    if w < 800 or h < 450:
        return False, 0.0, f"image too small ({w}×{h}, require >= 800×450)"
    rgb = img.convert("RGB")
    # Sample every 3rd pixel for speed (<15ms per plate)
    total = 0
    thermal = 0
    center_thermal = 0
    center_total = 0
    x_lo, x_hi = int(w * 0.2), int(w * 0.8)
    y_lo, y_hi = int(h * 0.2), int(h * 0.8)
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            r, g, b = rgb.getpixel((x, y))
            total += 1
            in_center = x_lo <= x <= x_hi and y_lo <= y <= y_hi
            if in_center:
                center_total += 1
            sat = max(r, g, b) - min(r, g, b)
            # Tolerance 45 accounts for alpha=215 compositing over light off-white basemap
            is_thermal = sat >= 14 and any(_color_distance_sq((r, g, b), ref) <= 45 ** 2 for ref in THERMAL_SAMPLES)
            if is_thermal:
                thermal += 1
                if in_center:
                    center_thermal += 1
    frac = thermal / max(1, total)
    c_frac = center_thermal / max(1, center_total)
    if frac < 0.06 or c_frac < 0.10:
        return False, frac, f"insufficient 5-class academic H3 coverage (total={frac:.1%}, center={c_frac:.1%})"
    return True, frac, f"OK ({w}×{h}, thermal={frac:.1%}, center={c_frac:.1%})"


def audit_pdf_bytes(
    name: str,
    pdf_bytes: bytes,
    *,
    elapsed_s: float = 0.0,
    expect_unknown_aqueduct: bool = False,
    expect_adapted: bool = False,
    expect_compare: bool = False,
) -> AuditResult:
    errors: list[str] = []
    reader = PdfReader(io.BytesIO(pdf_bytes))
    n_pages = len(reader.pages)

    # Check 1a: embedded fonts whitelist
    fonts: set[str] = set()
    for p in reader.pages:
        res = p.get("/Resources")
        if res and "/Font" in res:
            for fobj in res["/Font"].get_object().values():
                bf = fobj.get_object().get("/BaseFont")
                if bf:
                    fonts.add(str(bf))
    for bf in sorted(fonts):
        for banned in FORBIDDEN_FONTS:
            if banned in bf:
                errors.append(f"[Check 1: Font] Forbidden fallback font embedded: {bf}")

    full_text_pages: list[str] = []
    page_fills: list[float] = []

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            ph = float(page.height)
            txt = page.extract_text() or ""
            full_text_pages.append(txt)

            # Check 1b: minimum font size (exclude intentional sub/sup shifted vertically)
            chars = page.chars or []
            sizes = [round(float(c["size"]), 1) for c in chars if c.get("text", "").strip()]
            modal_size = Counter(sizes).most_common(1)[0][0] if sizes else 9.0
            tiny_hits: list[str] = []
            for ci, c in enumerate(chars):
                ch = c.get("text", "")
                if not ch.strip():
                    continue
                sz = float(c.get("size", 9.0))
                if sz < 6.95:
                    # Check if character is a sub/sup relative to neighbor
                    is_script = False
                    for nb in (chars[ci - 1] if ci > 0 else None, chars[ci + 1] if ci + 1 < len(chars) else None):
                        if nb and float(nb.get("size", 0)) >= sz + 0.9:
                            if abs(float(nb.get("top", 0)) - float(c.get("top", 0))) >= 0.6:
                                is_script = True
                                break
                    # Also allow SVG subscript tspans near normal-size baseline
                    if not is_script and sz >= 5.5 and modal_size >= 7.5:
                        line_neighbors = [
                            n for n in chars[max(0, ci - 6): min(len(chars), ci + 6)]
                            if float(n.get("size", 0)) >= sz + 1.0 and abs(float(n.get("top", 0)) - float(c.get("top", 0))) <= 5.0
                        ]
                        if line_neighbors:
                            is_script = True
                    if not is_script:
                        tiny_hits.append(f"'{ch}'@{sz:.1f}pt")
            if len(tiny_hits) >= 3:
                errors.append(f"[Check 1: FontSize] Page {idx} has text < 7.0pt: {', '.join(tiny_hits[:6])}")

            # Check 2: smart text/label collision detector
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False) or []
            overlaps = 0
            overlap_samples: list[str] = []
            for i in range(len(words)):
                wa = words[i]
                ta = wa.get("text", "").strip()
                if len(ta) < 2:
                    continue
                ax0, ax1, ay0, ay1 = float(wa["x0"]), float(wa["x1"]), float(wa["top"]), float(wa["bottom"])
                for j in range(i + 1, min(len(words), i + 25)):
                    wb = words[j]
                    tb = wb.get("text", "").strip()
                    if len(tb) < 2:
                        continue
                    bx0, bx1, by0, by1 = float(wb["x0"]), float(wb["x1"]), float(wb["top"]), float(wb["bottom"])
                    ov_x = min(ax1, bx1) - max(ax0, bx0)
                    ov_y = min(ay1, by1) - max(ay0, by0)
                    if ov_x > 2.0 and ov_y > 3.0:
                        # Ignore deliberate identical baseline sub/sup overlap
                        min_h = min(ay1 - ay0, by1 - by0)
                        if ov_y > min_h * 0.45:
                            overlaps += 1
                            if len(overlap_samples) < 3:
                                overlap_samples.append(f"'{ta}' vs '{tb}'")
            if overlaps > 0:
                errors.append(f"[Check 2: Collision] Page {idx} has {overlaps} overlapping label(s): {', '.join(overlap_samples)}")

            # Check 3: pagination & dead-space audit (exact 17mm = 48.2pt @page margins)
            body_top_lim = 48.0
            body_bot_lim = ph - 48.0
            usable_h = body_bot_lim - body_top_lim
            body_boxes = [
                (float(w["top"]), float(w["bottom"]), w.get("text", ""))
                for w in words
                if float(w["top"]) >= body_top_lim - 4.0 and float(w["bottom"]) <= body_bot_lim + 4.0
            ]
            # Include images drawn inside body span
            for im in page.images or []:
                it, ib = float(im.get("top", 0)), float(im.get("bottom", 0))
                if ib > body_top_lim and it < body_bot_lim:
                    body_boxes.append((max(body_top_lim, it), min(body_bot_lim, ib), "<IMG>"))

            if body_boxes:
                max_y = min(body_bot_lim, max(b[1] for b in body_boxes))
                fill = max(0.0, min(1.0, (max_y - body_top_lim) / usable_h))
            else:
                fill = 0.0
            page_fills.append(fill)

            if idx == 1:
                pass
            elif idx < n_pages and fill < 0.62:
                errors.append(f"[Check 3: DeadSpace] Interior page {idx}/{n_pages} fill is {fill:.1%} (< 62%)")
            elif idx == n_pages and fill < 0.45:
                errors.append(f"[Check 3: DeadSpace] Final page {idx}/{n_pages} fill is {fill:.1%} (< 45%)")

            # Orphan numbered section heading check (bottom 12% of usable page)
            orphan_lim = body_bot_lim - usable_h * 0.12
            if idx < n_pages and body_boxes:
                page_lines = txt.splitlines()
                tail_text = "\n".join(page_lines[-3:])
                if re.search(r"^\d{1,2}\.\s+[A-Z][A-Za-z]", tail_text, re.M):
                    # Verify its actual y-position is in bottom 12%
                    for top_y, _, wt in body_boxes:
                        if re.match(r"^\d{1,2}\.$", wt) and top_y >= orphan_lim:
                            errors.append(f"[Check 3: OrphanHeading] Page {idx} has numbered heading near bottom ({top_y:.0f}pt)")
                            break

    if n_pages > 12:
        errors.append(f"[Check 3: PageBudget] Expected <= 12 pages, got {n_pages}")

    full_text = "\n".join(full_text_pages)

    # Check 4: offline grammar, punctuation & code-leak linter
    literal_bans = [
        "&minus;", "&amp;", "&lt;", "pop_2025", "T_adapt", "socio_vault",
        "TODO(science)", "fallback_estimated", "reproducible backtest script (",
        "High ResMIP", "\u0304", "API KEY REQUIRED", "map image was not attached",
        "CARTO Positron", "TEMPERATE", "five-event backtest", "Five-event backtest",
        "JMLR", "coolRoof=", "Prod. Saturated",
    ]
    for tok in literal_bans:
        if tok in full_text:
            errors.append(f"[Check 4: TextLeak] Forbidden token found: {tok!r}")

    regex_bans = [
        (r"§\d+\.\d+", "disallowed '§' prefix in subsection heading"),
        (r"#[1-3] of [23]\b", "meaningless small-set ranking for < 4 cities"),
        (r"Caution\s*\(Active:\s*(?:28|29|30|31|32|33|34|35)\.\d", "WBT rounding/tier mismatch (Caution at >=28.0°C)"),
        (r"\b2[67]\.\d\s*°C\s+[\d,]+\s+\$[\d.]+[KMBT]?\s+Stable\b", "Table 3 labeled 26.0–27.9°C WBT as Stable instead of Caution"),
        (r" —[a-z]", "stray space before em-dash"),
        (r"Report ID:OP-", "missing space after 'Report ID:'"),
        (r"Publication Date:[A-Z]", "missing space after 'Publication Date:'"),
        (r"Engine:[A-Z]", "missing space after 'Engine:'"),
        (r"\bcool Roof=", "mid-parameter break '&cool Roof='"),
        (r"\(\([^)]", "nested double parenthesis '(('"),
        (r"\b([A-Za-z]{3,})[ \t]+\1\b", "repeated adjacent word"),
    ]
    for pat, desc in regex_bans:
        m = re.search(pat, full_text)
        if m:
            snippet = m.group(0)
            # Allow genuine math like min((exp(
            if pat.startswith(r"\(\(") and "min((exp" in full_text[max(0, m.start() - 4): m.end() + 6]:
                continue
            errors.append(f"[Check 4: Lint] {desc}: {snippet!r}")

    # Check 5: math, structure & scientific parity
    required_markers = (
        ("Figure 1.", "Figure 4.", "Table 1.", "10. Cross-City Comparative Summary", "Table 12.", "11.1", "11.6", "Table 15.", "[15]")
        if expect_compare
        else ("Figure 1.", "Figure 4.", "Table 1.", "10.1", "10.6", "Table 14.", "[15]")
    )
    for marker in required_markers:
        if marker not in full_text:
            errors.append(f"[Check 5: Structure] Missing required element: {marker!r}")
    if not expect_compare and "Cross-City Comparative Summary" in full_text:
        errors.append("[Check 5: Structure] Cross-City Comparative Summary rendered when compare_cities is empty!")

    # Guard: Legacy Eq. (3) saturation / 0.35 cap leak
    if "ΔT_eff = 6(1" in full_text or re.search(r",\s*0\.35\)\s*·\s*V", full_text):
        errors.append("[Check 5: Eq3] Legacy Eq. (3) (0.35 cap / S=6 asymptote) still present!")

    # Guard: Duplicate Active + Max Feasible / Partial rows in Table 10
    act_pair = re.search(r"Active\s*\(\+(\d+)%\s*/\s*\+(\d+)%", full_text)
    if act_pair:
        c_p, r_p = act_pair.group(1), act_pair.group(2)
        if re.search(rf"(?:Max Feasible|Partial)\s*\(\+{c_p}%\s*/\s*\+{r_p}%", full_text):
            errors.append(f"[Check 5: Table10] Duplicate Active and Max/Partial row for (+{c_p}% / +{r_p}%)!")

    # Guard: Table 12 stale 3,075 saturated value or legacy 'Science v2' column header
    t12_slice = full_text[full_text.find("Representative 5-event slice") : full_text.find("Active model parameter")] if "Representative 5-event slice" in full_text else ""
    if "3,075" in t12_slice or re.search(r"Science v2(?!\.\d)", t12_slice):
        errors.append("[Check 5: Table12] Stale Science v2 column or '3,075' found in backtest table!")

    # Guard: Table 13 caption + single row orphaned at bottom of a page
    for i, pg_txt in enumerate(full_text_pages[:-1]):
        if "Active model parameter and assumption registry" in pg_txt and "Excess-heat asymptote" not in pg_txt:
            errors.append(f"[Check 3: Table13Orphan] Table 13 caption orphaned on p{i + 1} without body rows!")

    # Guard: Table 11 caption & body split across different pages
    t11_cap_pg = next((i for i, t in enumerate(full_text_pages) if "Table 11." in t), None)
    t11_body_pg = next((i for i, t in enumerate(full_text_pages) if "PV Factor" in t and "Cost / Life" in t), None)
    if t11_cap_pg is not None and t11_body_pg is not None and t11_cap_pg != t11_body_pg:
        errors.append(f"[Check 3: Table11Split] Table 11 caption on p{t11_cap_pg + 1} split from body on p{t11_body_pg + 1}!")

    # Guard: Table 11 negative ROI alongside $0 Net Benefit (Auckland audit bug)
    if re.search(r"\$0\s+[\u2212-]\d+%", full_text):
        errors.append("[Check 5: ROI] Negative ROI rendered alongside '$0' Net Benefit in Table 11!")

    # Guard: Duplicate unknown Aqueduct sentence in Section 9
    aq_unavail_count = full_text.count("Aqueduct 4.0 water-stress coverage is unavailable")
    if aq_unavail_count > 1:
        errors.append(f"[Check 5: Aqueduct] Duplicate unavailable sentence ({aq_unavail_count}×) in Section 9!")

    if expect_unknown_aqueduct:
        # Allow the explicit methodology disclaimer "never imputed as 1.5/5", forbid anywhere else
        scrubbed = full_text.replace("never imputed as 1.5/5", "")
        if "1.5/5" in scrubbed:
            errors.append("[Check 5: Aqueduct] Unknown water-stress PDF leaked '1.5/5' outside methodology disclaimer!")
    if expect_adapted and "\u2212" not in full_text:
        errors.append("[Check 5: Adapted] Active adaptation PDF missing Unicode minus reductions!")

    # Check 6: map image resolution & Figure 4 thermal pixel check
    # Note: WeasyPrint shares /Resources /XObject across pages, so inspect via
    # pdfplumber page.images names (only images actually painted on each page).
    all_xobj_imgs: dict[str, bytes] = {}
    for pg in reader.pages:
        for im in pg.images:
            stem = im.name.split(".")[0]
            if stem not in all_xobj_imgs:
                all_xobj_imgs[stem] = im.data

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf_im:
        p1_names = {str(im.get("name", "")).lstrip("/").split(".")[0] for im in (pdf_im.pages[0].images or [])}
        fig4_page_idx: Optional[int] = None
        for i, t in enumerate(full_text_pages):
            if "Figure 4." in t:
                fig4_page_idx = i
                break
        f4_names = (
            {str(im.get("name", "")).lstrip("/").split(".")[0] for im in (pdf_im.pages[fig4_page_idx].images or [])}
            if fig4_page_idx is not None
            else set()
        )

    cover_imgs = [Image.open(io.BytesIO(all_xobj_imgs[n])) for n in p1_names if n in all_xobj_imgs]
    if not cover_imgs:
        errors.append("[Check 6: CoverMap] Cover page (p1) has no embedded image!")
    else:
        best_cov = max(cover_imgs, key=lambda im: im.size[0] * im.size[1])
        if best_cov.size[0] < 800 or best_cov.size[1] < 450:
            errors.append(f"[Check 6: CoverMap] Cover image too small: {best_cov.size}")

    if fig4_page_idx is None:
        errors.append("[Check 6: Fig4] Could not find page containing 'Figure 4.'")
    else:
        f4_imgs = [Image.open(io.BytesIO(all_xobj_imgs[n])) for n in f4_names if n in all_xobj_imgs]
        if not f4_imgs:
            errors.append(f"[Check 6: Fig4] Page {fig4_page_idx + 1} (Figure 4) has no embedded image!")
        else:
            best_ok, best_frac, best_msg = False, -1.0, "no decodable image"
            for im in f4_imgs:
                ok, frac, msg = _check_thermal_h3_image(im)
                if frac > best_frac:
                    best_ok, best_frac, best_msg = ok, frac, msg
            if not best_ok:
                errors.append(f"[Check 6: Fig4Thermal] Page {fig4_page_idx + 1}: {best_msg}")

    return AuditResult(
        name=name,
        pages=n_pages,
        size_bytes=len(pdf_bytes),
        elapsed_s=elapsed_s,
        page_fills=page_fills,
        errors=errors,
    )


async def _run_matrix() -> list[AuditResult]:
    cases = [
        (
            "Stockholm (Cool · Baseline)",
            dict(
                city="Stockholm", country="Sweden", iso3="SWE", cc="SE",
                lat=59.3293, lng=18.0686, elev=28.0, pop=1_650_000, gdp=145e9, dr=9.1, hdi=0.952,
                koppen="Dfb", koppen_label="Warm-Summer Humid Continental",
                tmean_base=7.4, p95=24.8, tx5d_2050=26.9, txx_2050=28.9, wbt_2050=19.4,
                hw_2050=14.0, deaths_2050=48, loss_2050=92e6, rh_p95=78.0,
                ws_score=1.4, ws_status="known", ws_label="Low-Medium", max_canopy=20, roof_cap=0.25,
            ),
            0.0, 0.0, False, False,
        ),
        (
            "Mumbai (Tropical · Adapted +15/+5%)",
            dict(
                city="Mumbai", country="India", iso3="IND", cc="IN",
                lat=19.0760, lng=72.8777, elev=14.0, pop=21_300_000, gdp=280e9, dr=7.2, hdi=0.644,
                koppen="Am", koppen_label="Tropical Monsoon",
                tmean_base=27.5, p95=34.2, tx5d_2050=36.8, txx_2050=38.6, wbt_2050=30.4,
                hw_2050=34.0, deaths_2050=1240, loss_2050=4.2e9, rh_p95=90.0,
                ws_score=3.6, ws_status="known", ws_label="High", max_canopy=15, roof_cap=0.20,
            ),
            15.0, 5.0, False, True,
        ),
        (
            "Munich (Temperate · $0 Macro)",
            dict(
                city="Munich", country="Germany", iso3="DEU", cc="DE",
                lat=48.1351, lng=11.5820, elev=519.0, pop=1_580_000, gdp=195e9, dr=10.6, hdi=0.942,
                koppen="Cfb", koppen_label="Oceanic",
                tmean_base=9.2, p95=29.8, tx5d_2050=33.4, txx_2050=35.6, wbt_2050=21.5,
                hw_2050=18.2, deaths_2050=132, loss_2050=875e6, rh_p95=76.0,
                ws_score=1.2, ws_status="known", ws_label="Low", max_canopy=20, roof_cap=0.25,
            ),
            0.0, 0.0, False, False,
        ),
        (
            "Dublin (Unknown Aqueduct)",
            dict(
                city="Dublin", country="Ireland", iso3="IRL", cc="IE",
                lat=53.3498, lng=-6.2603, elev=20.0, pop=1_420_000, gdp=152e9, dr=6.9, hdi=0.945,
                koppen="Cfb", koppen_label="Oceanic",
                tmean_base=9.8, p95=22.0, tx5d_2050=24.8, txx_2050=26.9, wbt_2050=18.8,
                hw_2050=12.0, deaths_2050=22, loss_2050=28e6, rh_p95=85.0,
                ws_score=None, ws_status="unknown", ws_label=None, max_canopy=15, roof_cap=0.20,
            ),
            0.0, 0.0, True, False,
        ),
    ]

    results: list[AuditResult] = []
    for label, cfg, canopy, roof, unk_aq, is_ad in cases:
        async def _fake_compute(**kwargs):
            return _archetype_payload(ssp=kwargs.get("ssp", "SSP2-4.5"), **cfg)

        t0 = time.perf_counter()
        with (
            patch("climate_engine.reporting.pdf_service.compute_city_projection", new=AsyncMock(side_effect=_fake_compute)),
            patch("climate_engine.reporting.map_fallback._stitch_basemap", new=AsyncMock(side_effect=_offline_basemap_mock)),
        ):
            pdf_bytes, _ = await generate_dossier_pdf(
                city=f"{cfg['city']}, {cfg['country']}",
                lat=cfg["lat"],
                lng=cfg["lng"],
                ssp="SSP2-4.5",
                year=2050,
                canopy_pct=canopy,
                cool_roof_pct=roof,
            )
        elapsed = time.perf_counter() - t0
        results.append(
            audit_pdf_bytes(
                label,
                pdf_bytes,
                elapsed_s=elapsed,
                expect_unknown_aqueduct=unk_aq,
                expect_adapted=is_ad,
            )
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-AI offline deterministic PDF QA gate.")
    parser.add_argument("--pdf", type=str, help="Audit a single PDF file path instead of 4-archetype matrix.")
    args = parser.parse_args()

    if args.pdf:
        p = Path(args.pdf)
        if not p.exists():
            print(f"ERROR: PDF not found: {p}", file=sys.stderr)
            return 2
        res_list = [audit_pdf_bytes(p.name, p.read_bytes())]
    else:
        res_list = asyncio.run(_run_matrix())

    total_errs = 0
    for r in res_list:
        status = "PASS" if not r.errors else f"FAIL ({len(r.errors)} issue(s))"
        fills_str = " ".join(f"p{i}:{f:.0%}" for i, f in enumerate(r.page_fills, 1))
        print(f"[{status}] {r.name} — {r.pages}p, {r.size_bytes:,}B, {r.elapsed_s:.2f}s")
        print(f"  fills: {fills_str}")
        for err in r.errors:
            print(f"  ✗ {err}")
        total_errs += len(r.errors)

    if total_errs:
        print(f"\nQA PDF Gate FAILED with {total_errs} total error(s).")
        return 1
    print(f"\n✓ QA PDF Gate PASSED ({len(res_list)}/{len(res_list)} PDFs clean, 0 errors).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
