"""
climate_engine/reporting/svg_charts.py
Pure-Python inline SVG chart generators for the OpenPlanet City Climate Risk Dossier.

Design principles (Economist / Nature / Swiss Re aesthetic):
- Clean left/bottom spines only (zero top/right box clutter)
- Subtle dashed horizontal gridlines (#E2E8F0)
- Generous left/right margins and smart label offsets so text NEVER collides
  with axes, threshold lines, or neighbouring series points
- 100% vector output — infinitely crisp at any print DPI, zero raster chart blur
"""
from __future__ import annotations

import html
import io
import math
from typing import Optional

import segno

NAVY = "#0F172A"
INK = "#1E293B"
MUTED = "#64748B"
GRID = "#E2E8F0"
SPINE = "#94A3B8"
CRIMSON = "#E11D48"
AMBER = "#D97706"
TEAL = "#0D9488"
SKY = "#0284C7"
LIMIT_RED = "#7F1D1D"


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


def _fmt_usd_short(v: float) -> str:
    if v <= 0:
        return "$0"
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.0f}K"
    return f"${v:,.0f}"


def _wrap_svg(width: float, height: float, body: str, aria_label: str = "Chart") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
        f'width="100%" role="img" aria-label="{_esc(aria_label)}" '
        f'style="display:block;font-family:Inter,sans-serif;overflow:visible;">{body}</svg>'
    )


def render_historical_eras_svg(
    eras: list[dict],
    width: float = 520,
    height: float = 178,
) -> str:
    """1995-2024 decadal observed Peak 5-day Tx5d vs Decadal Mean Temp."""
    valid = [e for e in eras if e.get("peak") is not None or e.get("mean") is not None]
    if not valid:
        return ""

    pad_l, pad_r, pad_t, pad_b = 44, 18, 22, 42
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [float(v) for e in valid for v in (e.get("peak"), e.get("mean")) if isinstance(v, (int, float))]
    min_v = math.floor(min(vals) / 5.0) * 5.0 - 2.0
    max_v = math.ceil(max(vals) / 5.0) * 5.0 + 3.0
    span = max(8.0, max_v - min_v)
    n = len(valid)
    slot = pw / max(1, n)
    bar_w = min(36.0, slot * 0.28)

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = []
    for i in range(4):
        f = i / 3.0
        yv = min_v + f * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.8" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 3:.1f}" font-size="8.2" fill="{MUTED}" text-anchor="end">{yv:.0f}°</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{NAVY}" stroke-width="1"/>')

    for i, e in enumerate(valid):
        cx = pad_l + slot * (i + 0.5)
        peak = e.get("peak")
        mean = e.get("mean")
        if isinstance(peak, (int, float)):
            y = y_of(peak)
            x = cx - bar_w - 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="{CRIMSON}" rx="2"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" font-size="8.5" font-weight="600" fill="{CRIMSON}" text-anchor="middle">{peak:.1f}°C</text>')
        if isinstance(mean, (int, float)):
            y = y_of(mean)
            x = cx + 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="#475569" rx="2"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" font-size="8.5" font-weight="600" fill="{INK}" text-anchor="middle">{mean:.1f}°C</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 15:.1f}" font-size="8.8" font-weight="600" fill="{INK}" text-anchor="middle">{_esc(e.get("label", ""))}</text>')

    ly = height - 10
    parts.append(f'<rect x="{pad_l}" y="{ly - 6}" width="10" height="6" fill="{CRIMSON}" rx="1"/>')
    parts.append(f'<text x="{pad_l + 14}" y="{ly}" font-size="8" fill="{INK}">Peak 5-day Tx5d (°C)</text>')
    parts.append(f'<rect x="{pad_l + 128}" y="{ly - 6}" width="10" height="6" fill="#475569" rx="1"/>')
    parts.append(f'<text x="{pad_l + 142}" y="{ly}" font-size="8" fill="{INK}">Decadal Mean Temp (°C)</text>')
    return _wrap_svg(width, height, "".join(parts), "Historical Decadal Temperature Trend")


def render_dual_ssp_svg(
    years: list[int],
    primary_pts: list[Optional[float]],
    comp_pts: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    unit: str = "Peak Annual TXx (°C)",
    width: float = 520,
    height: float = 192,
) -> str:
    """2030-2050 SSP2-4.5 vs SSP5-8.5 line chart with collision-free above/below labels."""
    if not years:
        return ""
    all_v = [float(v) for v in (*primary_pts, *comp_pts) if isinstance(v, (int, float))]
    if not all_v:
        return ""

    pad_l, pad_r, pad_t, pad_b = 50, 36, 26, 44
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    min_v = math.floor(min(all_v) - 1.5)
    max_v = math.ceil(max(all_v) + 1.8)
    span = max(3.0, max_v - min_v)
    n = len(years)
    # Extra inner horizontal padding keeps leftmost data labels away from Y-axis
    inner_x = 24.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [
        f'<text x="{pad_l}" y="12" font-size="8" font-weight="600" fill="{MUTED}">{_esc(unit)}</text>'
    ]
    for i in range(5):
        f = i / 4.0
        yv = min_v + f * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.8" stroke-dasharray="3,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 3:.1f}" font-size="8" fill="{MUTED}" text-anchor="end">{yv:.1f}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{NAVY}" stroke-width="1"/>')

    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 15:.1f}" font-size="8.8" font-weight="600" fill="{INK}" text-anchor="middle">{yr}</text>')

    def draw_series(pts: list[Optional[float]], color: str, dashed: bool, is_upper_bias: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            dash_attr = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2.1"{dash_attr}/>')
        for x, y, idx, v in coords:
            other = (primary_pts if dashed else comp_pts)[idx] if idx < len(primary_pts) and idx < len(comp_pts) else None
            if isinstance(other, (int, float)):
                # Higher value always places label above; lower value places label below
                place_above = (v >= other) if abs(v - other) > 0.05 else is_upper_bias
            else:
                place_above = is_upper_bias
            ly = y - 8 if place_above else y + 14
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.4" fill="#FFFFFF" stroke="{color}" stroke-width="2"/>')
            parts.append(f'<text x="{x:.1f}" y="{ly:.1f}" font-size="8.3" font-weight="700" fill="{color}" text-anchor="middle">{v:.1f}°C</text>')

    has_comp = any(isinstance(v, (int, float)) for v in comp_pts)
    draw_series(primary_pts, SKY, False, False)
    if has_comp:
        draw_series(comp_pts, CRIMSON, True, True)

    leg_y = height - 10
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{SKY}" stroke-width="2.2"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 150}" y1="{leg_y - 3}" x2="{pad_l + 168}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="2.2" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 173}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(comp_label)}</text>')

    return _wrap_svg(width, height, "".join(parts), "Dual SSP Temperature Trajectory")


def render_wbt_ladder_svg(
    years: list[int],
    primary_wbt: list[Optional[float]],
    comp_wbt: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    width: float = 520,
    height: float = 205,
) -> str:
    """Wet-bulb trajectory with dedicated right-margin threshold labels (zero overlap)."""
    all_v = [float(v) for v in (*primary_wbt, *comp_wbt) if isinstance(v, (int, float))]
    if not years or not all_v:
        return ""

    # Dedicated right margin for 28°C / 31°C / 35°C labels so they NEVER overlap curves
    pad_l, pad_r, pad_t, pad_b = 46, 122, 22, 42
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    min_v = math.floor(min(min(all_v), 25.0) - 1.5)
    max_v = math.ceil(max(max(all_v), 35.5) + 1.0)
    span = max(8.0, max_v - min_v)
    n = len(years)
    inner_x = 20.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [
        f'<text x="{pad_l}" y="12" font-size="8" font-weight="600" fill="{MUTED}">Peak Wet-Bulb Temperature (°C)</text>'
    ]
    # Soft danger band shading (31-35°C)
    y35 = y_of(35.0)
    y31 = y_of(31.0)
    if y31 > y35:
        parts.append(f'<rect x="{pad_l}" y="{y35:.1f}" width="{pw:.1f}" height="{y31 - y35:.1f}" fill="#FFF1F2" opacity="0.85"/>')

    step = 2.0 if span <= 16 else 4.0
    tick = math.ceil(min_v / step) * step
    while tick <= max_v:
        y = y_of(tick)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.7" stroke-dasharray="2,3"/>')
        parts.append(f'<text x="{pad_l - 8}" y="{y + 3:.1f}" font-size="7.8" fill="{MUTED}" text-anchor="end">{tick:.0f}°</text>')
        tick += step

    thresholds = [
        (28.0, "28°C · Danger", AMBER),
        (31.0, "31°C · Lethal Risk", CRIMSON),
        (35.0, "35°C · Phys. Limit", LIMIT_RED),
    ]
    for tv, label, color in thresholds:
        ty = y_of(tv)
        if pad_t <= ty <= pad_t + ph:
            parts.append(f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{pad_l + pw + 4}" y2="{ty:.1f}" stroke="{color}" stroke-width="1" stroke-dasharray="4,3"/>')
            parts.append(f'<text x="{pad_l + pw + 8}" y="{ty + 3:.1f}" font-size="7.5" font-weight="700" fill="{color}">{_esc(label)}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="{NAVY}" stroke-width="1"/>')
    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 15:.1f}" font-size="8.6" font-weight="600" fill="{INK}" text-anchor="middle">{yr}</text>')

    def draw_curve(pts: list[Optional[float]], color: str, dashed: bool, bias_up: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            da = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2.1"{da}/>')
        for x, y, idx, v in coords:
            other = (primary_wbt if dashed else comp_wbt)[idx] if idx < len(primary_wbt) and idx < len(comp_wbt) else None
            above = (v >= other) if (isinstance(other, (int, float)) and abs(v - other) > 0.05) else bias_up
            ly = y - 7 if above else y + 13
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="#FFFFFF" stroke="{color}" stroke-width="1.9"/>')
            parts.append(f'<text x="{x:.1f}" y="{ly:.1f}" font-size="7.9" font-weight="700" fill="{color}" text-anchor="middle">{v:.1f}°</text>')

    has_comp = any(isinstance(v, (int, float)) for v in comp_wbt)
    draw_curve(primary_wbt, SKY, False, False)
    if has_comp:
        draw_curve(comp_wbt, CRIMSON, True, True)

    leg_y = height - 10
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{SKY}" stroke-width="2.2"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="7.8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 138}" y1="{leg_y - 3}" x2="{pad_l + 156}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="2.2" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 161}" y="{leg_y}" font-size="7.8" fill="{INK}">{_esc(comp_label)}</text>')

    return _wrap_svg(width, height, "".join(parts), "Wet-Bulb Survivability Trajectory")


def render_mortality_economic_svg(
    years: list[int],
    deaths: list[float],
    macro_usd: float,
    acute_usd: float,
    blended_usd: float,
    active_year: int,
    active_deaths_mit: Optional[float] = None,
    width: float = 520,
    height: float = 165,
) -> str:
    """Side-by-side 2-panel SVG: 2030-2050 Mortality bars + L_macro/L_acute/Blended economic bars."""
    parts: list[str] = []

    # Left panel: Mortality bars
    lw = 248.0
    pad_l, pad_r, pad_t, pad_b = 40, 12, 24, 34
    pw, ph = lw - pad_l - pad_r, height - pad_t - pad_b
    max_d = _nice_max(max(1.0, *deaths, active_deaths_mit or 0.0))
    slot = pw / max(1, len(years))
    bw = min(28.0, slot * 0.34 if active_deaths_mit is not None else slot * 0.5)

    def yd(v: float) -> float:
        return pad_t + ph - (max(0.0, v) / max_d) * ph

    parts.append(f'<text x="{pad_l}" y="12" font-size="8.2" font-weight="700" fill="{NAVY}">A. Attributable Deaths / yr</text>')
    for f in (0.0, 0.5, 1.0):
        y = pad_t + ph - f * ph
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{lw - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.7" stroke-dasharray="2,3"/>')
        parts.append(f'<text x="{pad_l - 6}" y="{y + 3:.1f}" font-size="7.2" fill="{MUTED}" text-anchor="end">{round(max_d * f):,}</text>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{lw - pad_r}" y2="{pad_t + ph}" stroke="{NAVY}" stroke-width="0.9"/>')

    for i, (yr, d) in enumerate(zip(years, deaths)):
        cx = pad_l + slot * (i + 0.5)
        has_pair = active_deaths_mit is not None and yr == active_year
        x1 = cx - bw - 1.5 if has_pair else cx - bw / 2
        y1 = yd(d)
        parts.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y1):.1f}" fill="{CRIMSON}" rx="1.5"/>')
        parts.append(f'<text x="{x1 + bw / 2:.1f}" y="{y1 - 4:.1f}" font-size="7.2" font-weight="700" fill="{INK}" text-anchor="middle">{round(d):,}</text>')
        if has_pair and active_deaths_mit is not None:
            y2 = yd(active_deaths_mit)
            x2 = cx + 1.5
            parts.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y2):.1f}" fill="{TEAL}" rx="1.5"/>')
            parts.append(f'<text x="{x2 + bw / 2:.1f}" y="{y2 - 4:.1f}" font-size="7.2" font-weight="700" fill="{TEAL}" text-anchor="middle">{round(active_deaths_mit):,}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 13:.1f}" font-size="8" font-weight="600" fill="{INK}" text-anchor="middle">{yr}</text>')

    # Subtle divider
    parts.append(f'<line x1="258" y1="8" x2="258" y2="{height - 10}" stroke="{GRID}" stroke-width="1"/>')

    # Right panel: Economic channel breakdown (horizontal bars)
    rx = 272.0
    parts.append(f'<text x="{rx}" y="12" font-size="8.2" font-weight="700" fill="{NAVY}">B. Economic Channel Blend ({active_year})</text>')
    rows = [
        ("L_macro (Burke proxy)", macro_usd, SKY),
        ("L_acute (WBGT labor)", acute_usd, AMBER),
        ("Blended (w = 0.35)", blended_usd, CRIMSON),
    ]
    max_e = max(1.0, *(r[1] for r in rows))
    track_x = rx
    track_w = width - rx - 66
    for i, (lbl, val, col) in enumerate(rows):
        gy = 38 + i * 36
        bar_w = max(3.0, (val / max_e) * track_w) if val > 0 else 0.0
        parts.append(f'<text x="{rx}" y="{gy - 5:.1f}" font-size="7.6" font-weight="600" fill="{INK}">{_esc(lbl)}</text>')
        parts.append(f'<rect x="{track_x:.1f}" y="{gy:.1f}" width="{track_w:.1f}" height="15" fill="#F1F5F9" rx="2"/>')
        if bar_w > 0:
            parts.append(f'<rect x="{track_x:.1f}" y="{gy:.1f}" width="{bar_w:.1f}" height="15" fill="{col}" rx="2"/>')
        parts.append(f'<text x="{width - 6}" y="{gy + 11:.1f}" font-size="7.8" font-weight="700" fill="{NAVY}" text-anchor="end">{_fmt_usd_short(val)}</text>')

    return _wrap_svg(width, height, "".join(parts), "Mortality Trajectory and Economic Channel Blend")


def render_adaptation_comparison_svg(
    scenarios: list[dict],
    width: float = 520,
    height: float = 162,
) -> str:
    """Horizontal grouped bar comparison of annual direct loss across scenarios."""
    if not scenarios:
        return ""
    pad_l, pad_r, pad_t = 128, 86, 22
    pw = width - pad_l - pad_r
    max_loss = max(1.0, *(float(s.get("loss_usd", 0.0)) for s in scenarios))

    parts: list[str] = [
        f'<text x="0" y="12" font-size="8.2" font-weight="700" fill="{NAVY}">Annual Direct Economic Loss by Scenario (USD / yr)</text>'
    ]
    step_y = min(30.0, (height - pad_t - 10) / max(1, len(scenarios)))
    for i, sc in enumerate(scenarios):
        y = pad_t + i * step_y + 4
        val = float(sc.get("loss_usd", 0.0))
        bw = max(3.0, (val / max_loss) * pw) if val > 0 else 0.0
        col = "#94A3B8" if sc.get("is_baseline") else (TEAL if sc.get("is_active") else SKY)
        pct = float(sc.get("loss_pct_change_num", 0.0))
        delta_txt = "" if sc.get("is_baseline") or pct == 0 else f" ({pct:+.1f}%)"
        parts.append(f'<text x="{pad_l - 8}" y="{y + 11:.1f}" font-size="7.8" font-weight="600" fill="{INK}" text-anchor="end">{_esc(sc.get("short_label", sc.get("label", "")))}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y:.1f}" width="{pw:.1f}" height="15" fill="#F1F5F9" rx="2"/>')
        if bw > 0:
            parts.append(f'<rect x="{pad_l}" y="{y:.1f}" width="{bw:.1f}" height="15" fill="{col}" rx="2"/>')
        parts.append(f'<text x="{pad_l + pw + 6}" y="{y + 11:.1f}" font-size="7.7" font-weight="700" fill="{col if not sc.get("is_baseline") else NAVY}">{_fmt_usd_short(val)}{delta_txt}</text>')

    return _wrap_svg(width, height, "".join(parts), "Adaptation Scenario Loss Comparison")


def render_thermal_colorbar_svg(
    d_min: float,
    d_max: float,
    width: float = 490,
    height: float = 34,
) -> str:
    """Synced 4-stop scientific thermal ramp colorbar (#2DD4BF -> #FACC15 -> #FB7185 -> #E11D48)."""
    bar_x = 8.0
    bar_w = width - 16.0
    span = max(1.5, d_max - d_min)
    ticks = [d_min + (span * i) / 4.0 for i in range(5)]
    tick_svg = []
    for i, tv in enumerate(ticks):
        x = bar_x + (bar_w * i) / 4.0
        anc = "start" if i == 0 else "end" if i == 4 else "middle"
        tick_svg.append(f'<line x1="{x:.1f}" y1="15" x2="{x:.1f}" y2="19" stroke="{NAVY}" stroke-width="0.9"/>')
        tick_svg.append(f'<text x="{x:.1f}" y="30" font-size="7.8" font-weight="600" fill="{NAVY}" text-anchor="{anc}" font-family="JetBrains Mono,monospace">{tv:.1f}°C</text>')

    body = (
        '<defs><linearGradient id="opThermRamp" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#2DD4BF"/>'
        '<stop offset="35%" stop-color="#FACC15"/>'
        '<stop offset="70%" stop-color="#FB7185"/>'
        '<stop offset="100%" stop-color="#E11D48"/>'
        '</linearGradient></defs>'
        f'<rect x="{bar_x}" y="3" width="{bar_w}" height="12" rx="2.5" fill="url(#opThermRamp)" stroke="#CBD5E1" stroke-width="0.6"/>'
        + "".join(tick_svg)
    )
    return _wrap_svg(width, height, body, "Thermal Color Scale")


def render_world_locator_svg(lat: float, lng: float, width: float = 152, height: float = 82) -> str:
    """Minimalist offline vector world silhouette with crimson pin at (lat, lng)."""
    # Equirectangular projection into [0..360, 0..180]
    px = max(4.0, min(356.0, lng + 180.0))
    py = max(4.0, min(176.0, 90.0 - lat))

    # Simplified low-vertex landmass polygons (Natural-Earth inspired offline paths)
    continents = (
        # North & Central America
        "M 14,34 L 46,20 L 92,16 L 122,22 L 128,44 L 112,56 L 98,66 L 84,82 L 74,78 L 66,68 L 54,58 L 36,48 Z "
        # Greenland
        "M 132,12 L 164,10 L 170,24 L 146,32 L 130,22 Z "
        # South America
        "M 86,84 L 106,82 L 128,96 L 138,116 L 126,136 L 112,158 L 102,160 L 96,138 L 88,112 Z "
        # Europe
        "M 168,28 L 208,22 L 228,32 L 220,48 L 198,54 L 176,56 L 168,42 Z "
        # Africa
        "M 166,60 L 210,58 L 234,76 L 230,98 L 218,128 L 200,144 L 186,126 L 172,96 L 158,82 Z "
        # Asia
        "M 218,22 L 278,18 L 328,26 L 344,44 L 316,58 L 298,74 L 278,86 L 258,82 L 244,90 L 232,74 L 218,52 Z "
        # SE Asia / Indonesia hint
        "M 282,92 L 314,92 L 316,102 L 284,102 Z "
        # Australia
        "M 292,116 L 328,114 L 342,130 L 330,146 L 298,142 L 286,130 Z "
        # UK / Japan hints
        "M 166,34 L 172,32 L 172,40 L 166,40 Z M 318,46 L 324,42 L 326,56 L 320,58 Z"
    )
    body = (
        f'<rect x="0" y="0" width="360" height="180" rx="8" fill="#F8FAFC" stroke="#CBD5E1" stroke-width="1.5"/>'
        f'<line x1="0" y1="90" x2="360" y2="90" stroke="#E2E8F0" stroke-width="1" stroke-dasharray="4,4"/>'
        f'<path d="{continents}" fill="#CBD5E1" stroke="#94A3B8" stroke-width="0.8"/>'
        f'<line x1="{px:.1f}" y1="4" x2="{px:.1f}" y2="176" stroke="{CRIMSON}" stroke-width="0.7" opacity="0.35" stroke-dasharray="3,3"/>'
        f'<line x1="4" y1="{py:.1f}" x2="356" y2="{py:.1f}" stroke="{CRIMSON}" stroke-width="0.7" opacity="0.35" stroke-dasharray="3,3"/>'
        f'<circle cx="{px:.1f}" cy="{py:.1f}" r="9.5" fill="{CRIMSON}" opacity="0.22"/>'
        f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="{CRIMSON}" stroke="#FFFFFF" stroke-width="1.5"/>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 180" '
        f'width="{width:g}" height="{height:g}" role="img" aria-label="World locator map" '
        f'style="display:block;">{body}</svg>'
    )


def render_qr_svg(url: str) -> str:
    """Crisp inline vector QR code via segno (zero rasterization, zero watermarks)."""
    qr = segno.make(url, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=3, border=2, dark=NAVY, light="#FFFFFF")
    return buf.getvalue().decode("utf-8")
