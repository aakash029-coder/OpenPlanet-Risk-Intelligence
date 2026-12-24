"""
climate_engine/reporting/svg_charts.py
Restrained JMLR / Nature / UNEP academic inline SVG chart generators.

Palette (data only — zero UI decoration):
- Primary ink / charcoal: #1F2937
- Pathway high / risk:    #B91C1C (muted crimson)
- Pathway moderate:       #1D4ED8 (slate blue)
- Adaptation / mitigated: #0F766E (muted teal)
- Caution threshold:      #B45309 (ochre)
- Gridlines / axes:       #E5E7EB / #202124 (0.75pt left & bottom spines only)

World locator SVG intentionally removed per academic monograph specification.
"""
from __future__ import annotations

import html
import io
import math
from typing import Optional

import segno

INK = "#202124"
CHARCOAL = "#1F2937"
MUTED = "#5F6368"
GRID = "#E5E7EB"
CRIMSON = "#B91C1C"
BLUE = "#1D4ED8"
TEAL = "#0F766E"
AMBER = "#B45309"
LIMIT_DARK = "#7F1D1D"

# Fixed global 5-tier ColorBrewer YlOrRd heat-risk palette (identical across all 11,117 cities)
GLOBAL_H3_TIERS: tuple[tuple[str, str, str], ...] = (
    ("#FEF0D9", "Low", "< 28.0°C"),
    ("#FDCC8A", "Moderate", "28.0–31.9°C"),
    ("#FC8D59", "High", "32.0–35.9°C"),
    ("#E34A33", "Very High", "36.0–39.9°C"),
    ("#B30000", "Extreme", "≥ 40.0°C"),
)


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def _nice_max(v: float) -> float:
    if not math.isfinite(v) or v <= 0:
        return 1.0
    exp = math.floor(math.log10(v))
    base = 10.0 ** exp
    n = v / base
    step = 1.0 if n <= 1 else 2.0 if n <= 2 else 5.0 if n <= 5 else 10.0
    return step * base


def fmt_usd_compact(v: float) -> str:
    if v <= 0:
        return "$0"
    if v >= 1e12:
        return f"${v / 1e12:.2f}T"
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.0f}K"
    return f"${v:,.0f}"


def _wrap_svg(width: float, height: float, body: str, aria_label: str = "Figure") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
        f'width="100%" role="img" aria-label="{_esc(aria_label)}" '
        f'style="display:block;font-family:\'Source Sans 3\',sans-serif;overflow:visible;">{body}</svg>'
    )


def render_global_h3_legend_svg(width: float = 520, height: float = 34) -> str:
    """Discrete 5-swatch ColorBrewer YlOrRd academic legend (fixed global scale)."""
    slot = width / len(GLOBAL_H3_TIERS)
    parts: list[str] = []
    for i, (color, label, rng) in enumerate(GLOBAL_H3_TIERS):
        x = i * slot + 4
        sw = 20
        parts.append(
            f'<rect x="{x:.1f}" y="6" width="{sw}" height="10" fill="{color}" '
            f'stroke="#4B5563" stroke-width="0.5"/>'
        )
        parts.append(
            f'<text x="{x + sw + 5:.1f}" y="14" font-size="8" font-weight="600" fill="{INK}">{_esc(label)}</text>'
        )
        parts.append(
            f'<text x="{x + sw + 5:.1f}" y="25" font-size="7.1" fill="{MUTED}" '
            f'font-family="\'IBM Plex Mono\',monospace">{_esc(rng)}</text>'
        )
    return _wrap_svg(width, height, "".join(parts), "Global 5-tier Peak TXx heat-risk legend")


def render_historical_eras_svg(
    eras: list[dict],
    width: float = 520,
    height: float = 175,
) -> str:
    """Figure 2: Observed decadal ERA5 Tx5d and Mean Temp (1995-2024)."""
    valid = [e for e in eras if e.get("peak") is not None or e.get("mean") is not None]
    if not valid:
        return ""

    pad_l, pad_r, pad_t, pad_b = 46, 20, 22, 42
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [float(v) for e in valid for v in (e.get("peak"), e.get("mean")) if isinstance(v, (int, float))]
    min_v = math.floor(min(vals) / 5.0) * 5.0 - 2.0
    max_v = math.ceil(max(vals) / 5.0) * 5.0 + 3.0
    span = max(8.0, max_v - min_v)
    slot = pw / max(1, len(valid))
    bar_w = min(34.0, slot * 0.27)

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [
        f'<text x="{pad_l}" y="11" font-size="7.8" fill="{MUTED}">Temperature (°C)</text>'
    ]
    for i in range(4):
        yv = min_v + (i / 3.0) * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.65" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 2.8:.1f}" font-size="8" fill="{MUTED}" text-anchor="end">{yv:.0f}°</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, e in enumerate(valid):
        cx = pad_l + slot * (i + 0.5)
        peak, mean = e.get("peak"), e.get("mean")
        if isinstance(peak, (int, float)):
            y = y_of(peak)
            x = cx - bar_w - 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="{CRIMSON}"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" font-size="8.2" font-weight="600" fill="{INK}" text-anchor="middle">{peak:.1f}°</text>')
        if isinstance(mean, (int, float)):
            y = y_of(mean)
            x = cx + 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="{CHARCOAL}" opacity="0.72"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" font-size="8.2" font-weight="600" fill="{INK}" text-anchor="middle">{mean:.1f}°</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 14:.1f}" font-size="8.5" fill="{INK}" text-anchor="middle">{_esc(e.get("label", ""))}</text>')

    ly = height - 9
    parts.append(f'<rect x="{pad_l}" y="{ly - 6}" width="10" height="6" fill="{CRIMSON}"/>')
    parts.append(f'<text x="{pad_l + 14}" y="{ly}" font-size="8" fill="{INK}">Peak 5-day Tx5d (°C)</text>')
    parts.append(f'<rect x="{pad_l + 126}" y="{ly - 6}" width="10" height="6" fill="{CHARCOAL}" opacity="0.72"/>')
    parts.append(f'<text x="{pad_l + 140}" y="{ly}" font-size="8" fill="{INK}">Decadal mean temperature (°C)</text>')
    return _wrap_svg(width, height, "".join(parts), "Observed Decadal ERA5 Temperature Record")


def render_dual_ssp_svg(
    years: list[int],
    primary_pts: list[Optional[float]],
    comp_pts: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    unit: str = "Peak annual daily maximum, TXx (°C)",
    width: float = 520,
    height: float = 185,
) -> str:
    """Figure 3: Projected Peak TXx under SSP2-4.5 vs SSP5-8.5 (collision-free labels)."""
    all_v = [float(v) for v in (*primary_pts, *comp_pts) if isinstance(v, (int, float))]
    if not years or not all_v:
        return ""

    pad_l, pad_r, pad_t, pad_b = 50, 34, 24, 42
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    min_v = math.floor(min(all_v) - 1.5)
    max_v = math.ceil(max(all_v) + 1.8)
    span = max(3.0, max_v - min_v)
    n = len(years)
    inner_x = 26.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="7.8" fill="{MUTED}">{_esc(unit)}</text>']
    for i in range(5):
        yv = min_v + (i / 4.0) * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.65" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 2.8:.1f}" font-size="8" fill="{MUTED}" text-anchor="end">{yv:.1f}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 14:.1f}" font-size="8.6" fill="{INK}" text-anchor="middle">{yr}</text>')

    def draw_series(pts: list[Optional[float]], color: str, dashed: bool, upper_bias: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            da = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="1.8"{da}/>')
        for x, y, idx, v in coords:
            other = (primary_pts if dashed else comp_pts)[idx] if idx < len(primary_pts) and idx < len(comp_pts) else None
            above = (v >= other) if (isinstance(other, (int, float)) and abs(v - other) > 0.05) else upper_bias
            ly = y - 8 if above else y + 14
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#FFFFFF" stroke="{color}" stroke-width="1.7"/>')
            parts.append(f'<text x="{x:.1f}" y="{ly:.1f}" font-size="8.1" font-weight="600" fill="{color}" text-anchor="middle">{v:.1f}°C</text>')

    has_comp = any(isinstance(v, (int, float)) for v in comp_pts)
    draw_series(primary_pts, BLUE, False, False)
    if has_comp:
        draw_series(comp_pts, CRIMSON, True, True)

    leg_y = height - 9
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{BLUE}" stroke-width="1.9"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 152}" y1="{leg_y - 3}" x2="{pad_l + 170}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="1.9" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 175}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(comp_label)}</text>')
    return _wrap_svg(width, height, "".join(parts), "Projected Peak TXx Dual Pathway Comparison")


def render_wbt_ladder_svg(
    years: list[int],
    primary_wbt: list[Optional[float]],
    comp_wbt: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    width: float = 520,
    height: float = 200,
) -> str:
    """Figure 5: Peak wet-bulb vs physiological limits (non-overlapping right-margin labels)."""
    all_v = [float(v) for v in (*primary_wbt, *comp_wbt) if isinstance(v, (int, float))]
    if not years or not all_v:
        return ""

    pad_l, pad_r, pad_t, pad_b = 46, 128, 22, 42
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    min_v = math.floor(min(min(all_v), 24.0) - 1.0)
    max_v = math.ceil(max(max(all_v), 35.5) + 1.0)
    span = max(8.0, max_v - min_v)
    n = len(years)
    inner_x = 22.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="7.8" fill="{MUTED}">Peak wet-bulb temperature (°C)</text>']
    step = 2.0 if span <= 16 else 4.0
    tick = math.ceil(min_v / step) * step
    while tick <= max_v:
        y = y_of(tick)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.6" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 2.8:.1f}" font-size="7.8" fill="{MUTED}" text-anchor="end">{tick:.0f}°</text>')
        tick += step

    for tv, label, color in (
        (28.0, "28°C  Danger (labor stress)", AMBER),
        (31.0, "31°C  Lethal risk (Vecellio 2022)", CRIMSON),
        (35.0, "35°C  Physiological limit", LIMIT_DARK),
    ):
        ty = y_of(tv)
        if pad_t <= ty <= pad_t + ph:
            parts.append(f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{pad_l + pw + 4}" y2="{ty:.1f}" stroke="{color}" stroke-width="0.85" stroke-dasharray="3.5,2.5"/>')
            parts.append(f'<text x="{pad_l + pw + 8}" y="{ty + 2.8:.1f}" font-size="7.2" fill="{color}" font-weight="600">{_esc(label)}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 14:.1f}" font-size="8.4" fill="{INK}" text-anchor="middle">{yr}</text>')

    def draw_curve(pts: list[Optional[float]], color: str, dashed: bool, bias_up: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            da = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="1.8"{da}/>')
        for x, y, idx, v in coords:
            other = (primary_wbt if dashed else comp_wbt)[idx] if idx < len(primary_wbt) and idx < len(comp_wbt) else None
            above = (v >= other) if (isinstance(other, (int, float)) and abs(v - other) > 0.05) else bias_up
            ly = y - 7 if above else y + 13
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.9" fill="#FFFFFF" stroke="{color}" stroke-width="1.7"/>')
            parts.append(f'<text x="{x:.1f}" y="{ly:.1f}" font-size="7.8" font-weight="600" fill="{color}" text-anchor="middle">{v:.1f}°</text>')

    has_comp = any(isinstance(v, (int, float)) for v in comp_wbt)
    draw_curve(primary_wbt, BLUE, False, False)
    if has_comp:
        draw_curve(comp_wbt, CRIMSON, True, True)

    leg_y = height - 9
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{BLUE}" stroke-width="1.9"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="7.8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 138}" y1="{leg_y - 3}" x2="{pad_l + 156}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="1.9" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 161}" y="{leg_y}" font-size="7.8" fill="{INK}">{_esc(comp_label)}</text>')
    return _wrap_svg(width, height, "".join(parts), "Peak Wet-Bulb Temperature vs Physiological Thresholds")


def render_mortality_bars_svg(
    years: list[int],
    deaths: list[float],
    active_year: int,
    active_deaths_mit: Optional[float] = None,
    width: float = 520,
    height: float = 162,
) -> str:
    """Figure 6: Projected attributable deaths/yr (2030-2050)."""
    if not years or not deaths:
        return ""
    pad_l, pad_r, pad_t, pad_b = 48, 22, 22, 38
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    max_d = _nice_max(max(1.0, *deaths, active_deaths_mit or 0.0))
    slot = pw / max(1, len(years))
    bw = min(36.0, slot * (0.26 if active_deaths_mit is not None else 0.42))

    def y_of(v: float) -> float:
        return pad_t + ph - (max(0.0, v) / max_d) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="7.8" fill="{MUTED}">Attributable deaths per year (&gt;P95 heatwave days)</text>']
    for f in (0.0, 0.5, 1.0):
        y = pad_t + ph - f * ph
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.65" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 2.8:.1f}" font-size="7.8" fill="{MUTED}" text-anchor="end">{round(max_d * f):,}</text>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, (yr, d) in enumerate(zip(years, deaths)):
        cx = pad_l + slot * (i + 0.5)
        has_pair = active_deaths_mit is not None and yr == active_year
        x1 = cx - bw - 2 if has_pair else cx - bw / 2
        y1 = y_of(d)
        parts.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y1):.1f}" fill="{CRIMSON}"/>')
        parts.append(f'<text x="{x1 + bw / 2:.1f}" y="{y1 - 5:.1f}" font-size="8" font-weight="600" fill="{INK}" text-anchor="middle">{round(d):,}</text>')
        if has_pair and active_deaths_mit is not None:
            y2 = y_of(active_deaths_mit)
            x2 = cx + 2
            parts.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y2):.1f}" fill="{TEAL}"/>')
            parts.append(f'<text x="{x2 + bw / 2:.1f}" y="{y2 - 5:.1f}" font-size="8" font-weight="600" fill="{TEAL}" text-anchor="middle">{round(active_deaths_mit):,}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 14:.1f}" font-size="8.5" fill="{INK}" text-anchor="middle">{yr}</text>')

    ly = height - 8
    parts.append(f'<rect x="{pad_l}" y="{ly - 6}" width="10" height="6" fill="{CRIMSON}"/>')
    parts.append(f'<text x="{pad_l + 14}" y="{ly}" font-size="7.8" fill="{INK}">Unmitigated baseline</text>')
    if active_deaths_mit is not None:
        parts.append(f'<rect x="{pad_l + 126}" y="{ly - 6}" width="10" height="6" fill="{TEAL}"/>')
        parts.append(f'<text x="{pad_l + 140}" y="{ly}" font-size="7.8" fill="{INK}">Active adaptation ({active_year})</text>')
    return _wrap_svg(width, height, "".join(parts), "Projected Attributable Mortality")


def render_economic_channels_svg(
    macro_usd: float,
    acute_usd: float,
    blended_usd: float,
    width: float = 520,
    height: float = 112,
) -> str:
    """Figure 7: Direct economic loss channel decomposition."""
    rows = [
        ("L_macro (Burke 2018 proxy)", macro_usd, BLUE),
        ("L_acute (WBGT labor / infra)", acute_usd, AMBER),
        ("Blended total (w = 0.35)", blended_usd, CHARCOAL),
    ]
    max_e = max(1.0, *(r[1] for r in rows))
    label_w, val_w = 166.0, 82.0
    track_w = width - label_w - val_w - 8.0
    parts: list[str] = []
    for i, (lbl, val, col) in enumerate(rows):
        y = 14 + i * 31
        bw = max(2.0, (val / max_e) * track_w) if val > 0 else 0.0
        parts.append(f'<text x="0" y="{y + 11}" font-size="8.2" font-weight="{"600" if i == 2 else "400"}" fill="{INK}">{_esc(lbl)}</text>')
        parts.append(f'<line x1="{label_w}" y1="{y}" x2="{label_w}" y2="{y + 16}" stroke="{INK}" stroke-width="0.65"/>')
        if bw > 0:
            parts.append(f'<rect x="{label_w}" y="{y + 1}" width="{bw:.1f}" height="14" fill="{col}"/>')
        parts.append(f'<text x="{width - 2}" y="{y + 11}" font-size="8.2" font-weight="600" fill="{INK}" text-anchor="end" font-family="\'IBM Plex Mono\',monospace">{fmt_usd_compact(val)}</text>')
    return _wrap_svg(width, height, "".join(parts), "Direct Economic Loss Channel Decomposition")


def render_adaptation_comparison_svg(
    scenarios: list[dict],
    width: float = 520,
    height: float = 140,
) -> str:
    """Figure 8: Annual direct loss across simulated adaptation scenarios."""
    if not scenarios:
        return ""
    pad_l, pad_r, pad_t = 146.0, 96.0, 12.0
    pw = width - pad_l - pad_r
    max_loss = max(1.0, *(float(s.get("loss_usd", 0.0)) for s in scenarios))
    step_y = min(29.0, (height - pad_t - 8.0) / max(1, len(scenarios)))

    parts: list[str] = []
    for i, sc in enumerate(scenarios):
        y = pad_t + i * step_y + 2
        val = float(sc.get("loss_usd", 0.0))
        bw = max(2.0, (val / max_loss) * pw) if val > 0 else 0.0
        col = "#64748B" if sc.get("is_baseline") else (TEAL if sc.get("is_active") else CHARCOAL)
        pct = float(sc.get("loss_pct_change_num", 0.0))
        delta_txt = "" if sc.get("is_baseline") or abs(pct) < 0.05 else f" ({pct:+.1f}%)"
        parts.append(f'<text x="{pad_l - 8}" y="{y + 11}" font-size="8" fill="{INK}" text-anchor="end">{_esc(sc.get("short_label", sc.get("label", "")))}</text>')
        parts.append(f'<line x1="{pad_l}" y1="{y}" x2="{pad_l}" y2="{y + 16}" stroke="{INK}" stroke-width="0.65"/>')
        if bw > 0:
            parts.append(f'<rect x="{pad_l}" y="{y + 1}" width="{bw:.1f}" height="14" fill="{col}"/>')
        parts.append(f'<text x="{pad_l + pw + 7}" y="{y + 11}" font-size="7.8" font-weight="600" fill="{INK}" font-family="\'IBM Plex Mono\',monospace">{fmt_usd_compact(val)}{delta_txt}</text>')
    return _wrap_svg(width, height, "".join(parts), "Annual Direct Loss Across Adaptation Scenarios")


def render_qr_svg(url: str) -> str:
    """Crisp black-and-white vector QR code via segno."""
    qr = segno.make(url, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=3, border=2, dark=INK, light="#FFFFFF")
    return buf.getvalue().decode("utf-8")
