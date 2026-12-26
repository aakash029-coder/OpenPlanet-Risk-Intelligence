"""
climate_engine/reporting/svg_charts.py
Publication-grade inline SVG figures sized explicitly in true print points (pt).

Width matches the exact A4 printable text block (210mm - 44mm = 166mm ≈ 468pt), so
`font-size="8.5"` inside SVG renders at genuine 8.5pt — ZERO shrunken micro-text.
Uses `Source Sans 3` for crisp axis labels and `STIX Two Text` for numeric data.
"""
from __future__ import annotations

import html
import io
import math
from typing import Optional

import segno

INK = "#1A1A1A"
CHARCOAL = "#1F2937"
MUTED = "#555A60"
GRID = "#E2E8F0"
CRIMSON = "#B91C1C"
BLUE = "#1D4ED8"
TEAL = "#0F766E"
AMBER = "#B45309"
LIMIT_DARK = "#7F1D1D"

COL_W = 468.0  # Exact printable text width (166 mm) in pt

GLOBAL_H3_TIERS: tuple[tuple[str, str, str], ...] = (
    ("#CFEAE2", "Very low", "Bin 1"),
    ("#8ACAB7", "Low", "Bin 2"),
    ("#F4CF65", "Moderate", "Bin 3"),
    ("#E47D4B", "High", "Bin 4"),
    ("#B52B38", "Very high", "Bin 5"),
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
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}pt" height="{height:g}pt" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="{_esc(aria_label)}" '
        f'style="display:block;margin:0 auto;font-family:\'STIX Two Text\',\'STIX Two Math\',serif;">{body}</svg>'
    )


def render_thermal_colorbar_svg(
    min_c: float,
    max_c: float,
    width: float = COL_W,
    height: float = 34.0,
) -> str:
    """5-swatch discrete academic legend with exact equal-interval °C bounds."""
    span = max(1.5, max_c - min_c)
    step = span / 5.0
    t1 = min_c + step
    t2 = min_c + 2.0 * step
    t3 = min_c + 3.0 * step
    t4 = min_c + 4.0 * step

    bins = (
        ("#CFEAE2", "Very low",  f"<{t1:.1f}\u00a0°C"),
        ("#8ACAB7", "Low",       f"{t1:.1f}–{t2:.1f}\u00a0°C"),
        ("#F4CF65", "Moderate",  f"{t2:.1f}–{t3:.1f}\u00a0°C"),
        ("#E47D4B", "High",      f"{t3:.1f}–{t4:.1f}\u00a0°C"),
        ("#B52B38", "Very high", f"≥{t4:.1f}\u00a0°C"),
    )
    slot = width / 5.0
    sw = 14.0
    parts: list[str] = []
    for i, (color, label, rng) in enumerate(bins):
        x = i * slot + 2.0
        parts.append(
            f'<rect x="{x:.1f}" y="6" width="{sw:.1f}" height="10" fill="{color}" '
            f'stroke="#4B5563" stroke-width="0.5"/>'
        )
        parts.append(
            f'<text x="{x + sw + 5:.1f}" y="14" font-size="8.0" font-weight="600" '
            f'font-family="\'STIX Two Text\',\'STIX Two Math\',serif" fill="{INK}">{_esc(label)}</text>'
        )
        parts.append(
            f'<text x="{x + sw + 5:.1f}" y="25" font-size="7.4" '
            f'font-family="\'STIX Two Text\',\'STIX Two Math\',serif" fill="{MUTED}">{_esc(rng)}</text>'
        )
    return _wrap_svg(width, height, "".join(parts), "5-class discrete academic H3 thermal legend")


def render_global_h3_legend_svg(width: float = COL_W, height: float = 34.0) -> str:
    return render_thermal_colorbar_svg(26.0, 32.0, width=width, height=height)


def render_historical_eras_svg(
    eras: list[dict],
    width: float = COL_W,
    height: float = 152.0,
) -> str:
    """Figure 2: Observed decadal ERA5 Tx5d and Mean Temp (1995-2024)."""
    valid = [e for e in eras if e.get("peak") is not None or e.get("mean") is not None]
    if not valid:
        return ""

    pad_l, pad_r, pad_t, pad_b = 42, 16, 20, 38
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    vals = [float(v) for e in valid for v in (e.get("peak"), e.get("mean")) if isinstance(v, (int, float))]
    min_v = math.floor(min(vals) / 5.0) * 5.0 - 2.0
    max_v = math.ceil(max(vals) / 5.0) * 5.0 + 3.0
    span = max(8.0, max_v - min_v)
    slot = pw / max(1, len(valid))
    bar_w = min(32.0, slot * 0.28)

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="8" fill="{MUTED}">Temperature (°C)</text>']
    for i in range(4):
        yv = min_v + (i / 3.0) * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.65" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 7}" y="{y + 2.8:.1f}" font-size="8" fill="{MUTED}" text-anchor="end">{yv:.0f}°</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, e in enumerate(valid):
        cx = pad_l + slot * (i + 0.5)
        peak, mean = e.get("peak"), e.get("mean")
        if isinstance(peak, (int, float)):
            y = y_of(peak)
            x = cx - bar_w - 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="{CRIMSON}"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 7:.1f}" font-size="8.2" font-family="\'STIX Two Text\',serif" fill="{INK}" text-anchor="middle">{peak:.1f}°</text>')
        if isinstance(mean, (int, float)):
            y = y_of(mean)
            x = cx + 3
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(1, pad_t + ph - y):.1f}" fill="{CHARCOAL}" opacity="0.72"/>')
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 7:.1f}" font-size="8.2" font-family="\'STIX Two Text\',serif" fill="{INK}" text-anchor="middle">{mean:.1f}°</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 13:.1f}" font-size="8.2" fill="{INK}" text-anchor="middle">{_esc(e.get("label", ""))}</text>')

    ly = height - 8
    parts.append(f'<rect x="{pad_l}" y="{ly - 6}" width="10" height="6" fill="{CRIMSON}"/>')
    parts.append(f'<text x="{pad_l + 14}" y="{ly}" font-size="8" fill="{INK}">Peak 5-day Tx5d (°C)</text>')
    parts.append(f'<rect x="{pad_l + 128}" y="{ly - 6}" width="10" height="6" fill="{CHARCOAL}" opacity="0.72"/>')
    parts.append(f'<text x="{pad_l + 142}" y="{ly}" font-size="8" fill="{INK}">Decadal mean temperature (°C)</text>')
    return _wrap_svg(width, height, "".join(parts), "Observed Decadal ERA5 Temperature Record")


def render_dual_ssp_svg(
    years: list[int],
    primary_pts: list[Optional[float]],
    comp_pts: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    unit: str = "Peak annual daily maximum, TXx (°C)",
    low_pts: Optional[list[Optional[float]]] = None,
    high_pts: Optional[list[Optional[float]]] = None,
    width: float = COL_W,
    height: float = 158.0,
) -> str:
    """Figure 3: Projected Peak TXx under SSP2-4.5 vs SSP5-8.5 with P10–P90 spread ribbon."""
    all_v = [
        float(v)
        for v in (*primary_pts, *comp_pts, *(low_pts or ()), *(high_pts or ()))
        if isinstance(v, (int, float))
    ]
    if not years or not all_v:
        return ""

    pad_l, pad_r, pad_t, pad_b = 44, 108, 22, 38
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    min_v = math.floor(min(all_v) - 2.0)
    max_v = math.ceil(max(all_v) + 2.0)
    span = max(4.0, max_v - min_v)
    n = len(years)
    inner_x = 24.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="8" fill="{MUTED}">{_esc(unit)}</text>']
    for i in range(5):
        yv = min_v + (i / 4.0) * span
        y = y_of(yv)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.7" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 7}" y="{y + 2.8:.1f}" font-size="8" fill="{MUTED}" text-anchor="end">{yv:.1f}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 13:.1f}" font-size="8.4" fill="{INK}" text-anchor="middle">{yr}</text>')

    def draw_series(pts: list[Optional[float]], color: str, dashed: bool, upper_bias: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            da = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="1.75"{da}/>')
        for x, y, idx, v in coords:
            other = (primary_pts if dashed else comp_pts)[idx] if idx < len(primary_pts) and idx < len(comp_pts) else None
            above = (v >= other) if (isinstance(other, (int, float)) and abs(v - other) > 0.05) else upper_bias
            ly = y - 10.5 if above else y + 15.5
            lbl_txt = f"{v:.1f}°C"
            rw = len(lbl_txt) * 4.4 + 3.0
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.9" fill="#FFFFFF" stroke="{color}" stroke-width="1.6"/>')
            parts.append(f'<rect x="{x - rw / 2:.1f}" y="{ly - 7.8:.1f}" width="{rw:.1f}" height="9.4" rx="1.5" fill="#FFFFFF" opacity="0.92"/>')
            parts.append(
                f'<text x="{x:.1f}" y="{ly:.1f}" font-size="8.2" font-family="\'STIX Two Text\',serif" '
                f'font-weight="600" fill="{color}" text-anchor="middle">{lbl_txt}</text>'
            )

    has_comp = any(isinstance(v, (int, float)) for v in comp_pts)
    if low_pts and high_pts:
        up_poly = [(x_of(i), y_of(v)) for i, v in enumerate(high_pts) if isinstance(v, (int, float))]
        lo_poly = [(x_of(i), y_of(v)) for i, v in enumerate(low_pts) if isinstance(v, (int, float))]
        if len(up_poly) >= 2 and len(lo_poly) >= 2:
            ribbon = " ".join(f"{x:.1f},{y:.1f}" for x, y in (*up_poly, *reversed(lo_poly)))
            parts.append(f'<polygon points="{ribbon}" fill="{BLUE}" opacity="0.14"/>')
    draw_series(primary_pts, BLUE, False, False)
    if has_comp:
        draw_series(comp_pts, CRIMSON, True, True)
        p_last = primary_pts[-1]
        c_last = comp_pts[-1]
        if isinstance(p_last, (int, float)) and isinstance(c_last, (int, float)):
            gap = c_last - p_last
            if abs(gap) >= 0.05:
                gx = pad_l + pw + 8
                gy = 0.5 * (y_of(p_last) + y_of(c_last))
                gap_s = f"{gap:+.1f} °C".replace("-", "\u2212")
                parts.append(f'<line x1="{x_of(n - 1) + 5:.1f}" y1="{y_of(p_last):.1f}" x2="{gx - 3:.1f}" y2="{y_of(p_last):.1f}" stroke="{MUTED}" stroke-width="0.6" stroke-dasharray="1.5,1.5"/>')
                parts.append(f'<line x1="{x_of(n - 1) + 5:.1f}" y1="{y_of(c_last):.1f}" x2="{gx - 3:.1f}" y2="{y_of(c_last):.1f}" stroke="{MUTED}" stroke-width="0.6" stroke-dasharray="1.5,1.5"/>')
                parts.append(f'<text x="{gx:.1f}" y="{gy + 1:.1f}" font-size="7.6" font-weight="600" fill="{CRIMSON if gap > 0 else BLUE}">{gap_s}</text>')
                parts.append(f'<text x="{gx:.1f}" y="{gy + 10.5:.1f}" font-size="7.2" fill="{MUTED}">SSP5-8.5 vs SSP2-4.5</text>')

    leg_y = height - 8
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{BLUE}" stroke-width="1.8"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 150}" y1="{leg_y - 3}" x2="{pad_l + 168}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="1.8" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 173}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(comp_label)}</text>')
    return _wrap_svg(width, height, "".join(parts), "Projected Peak TXx Dual Pathway Comparison")


def render_wbt_ladder_svg(
    years: list[int],
    primary_wbt: list[Optional[float]],
    comp_wbt: list[Optional[float]],
    primary_label: str,
    comp_label: str,
    low_pts: Optional[list[Optional[float]]] = None,
    high_pts: Optional[list[Optional[float]]] = None,
    width: float = COL_W,
    height: float = 172.0,
) -> str:
    """Figure 5: Peak wet-bulb vs physiological limits with P10–P90 uncertainty ribbon."""
    all_v = [
        float(v)
        for v in (*primary_wbt, *comp_wbt, *(low_pts or ()), *(high_pts or ()))
        if isinstance(v, (int, float))
    ]
    if not years or not all_v:
        return ""

    pad_l, pad_r, pad_t, pad_b = 38, 134, 22, 38
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    # Explicit >= 2.8°C padding BELOW min data point so lower labels NEVER hit X-axis!
    min_v = math.floor(min(all_v) - 2.8)
    max_v = math.ceil(max(max(all_v), 35.5) + 1.2)
    span = max(8.0, max_v - min_v)
    n = len(years)
    inner_x = 24.0
    usable_w = max(10.0, pw - 2 * inner_x)

    def x_of(i: int) -> float:
        return pad_l + inner_x + (usable_w / 2.0 if n == 1 else usable_w * i / (n - 1))

    def y_of(v: float) -> float:
        return pad_t + ph - ((v - min_v) / span) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="8" fill="{MUTED}">Peak wet-bulb temperature (°C)</text>']
    step = 2.0 if span <= 16 else 4.0
    tick = math.ceil(min_v / step) * step
    while tick <= max_v:
        y = y_of(tick)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.7" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 7}" y="{y + 2.8:.1f}" font-size="7.8" fill="{MUTED}" text-anchor="end">{tick:.0f}°</text>')
        tick += step

    for tv, label, color in (
        (28.0, "28°C · Danger (labor stress)", AMBER),
        (31.0, "31°C · Lethal risk (Vecellio 2022)", CRIMSON),
        (35.0, "35°C · Physiological limit", LIMIT_DARK),
    ):
        ty = y_of(tv)
        if pad_t <= ty <= pad_t + ph:
            parts.append(f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{pad_l + pw + 4}" y2="{ty:.1f}" stroke="{color}" stroke-width="0.85" stroke-dasharray="3.5,2.5"/>')
            parts.append(f'<text x="{pad_l + pw + 8}" y="{ty + 2.8:.1f}" font-size="7.6" fill="{color}" font-weight="600">{_esc(label)}</text>')

    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{pad_l + pw}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    for i, yr in enumerate(years):
        parts.append(f'<text x="{x_of(i):.1f}" y="{pad_t + ph + 13:.1f}" font-size="8.2" fill="{INK}" text-anchor="middle">{yr}</text>')

    threshold_ys = [
        y_of(tv) for tv in (28.0, 31.0, 35.0) if pad_t <= y_of(tv) <= pad_t + ph
    ]

    def _nudge_clear_of_thresholds(ly: float, above: bool) -> float:
        # Keep label bounding box (height ~9px, baseline at ly) >= 6px clear of every horizontal threshold line
        candidate = ly
        for _ in range(4):
            bumped = False
            for ty in threshold_ys:
                top_y = candidate - 7.5
                bot_y = candidate + 2.0
                if top_y < ty + 6.0 and bot_y > ty - 6.0:
                    candidate = (ty - 8.5) if above else (ty + 13.5)
                    bumped = True
            if not bumped:
                break
        return max(pad_t + 8.0, min(pad_t + ph - 2.0, candidate))

    def draw_curve(pts: list[Optional[float]], color: str, dashed: bool, bias_up: bool) -> None:
        coords = [(x_of(i), y_of(v), i, v) for i, v in enumerate(pts) if isinstance(v, (int, float))]
        if len(coords) >= 2:
            poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
            da = ' stroke-dasharray="5,3"' if dashed else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="1.75"{da}/>')
        for x, y, idx, v in coords:
            other = (primary_wbt if dashed else comp_wbt)[idx] if idx < len(primary_wbt) and idx < len(comp_wbt) else None
            above = (v >= other) if (isinstance(other, (int, float)) and abs(v - other) > 0.05) else bias_up
            # Avoid crowding 28/31/35°C threshold lines: nudge clear by >=6px and add white halo
            if not dashed and any(abs(v - th) <= 0.8 for th in (28.0, 31.0, 35.0)):
                above = False
            ly = _nudge_clear_of_thresholds(y - 10.5 if above else y + 15.5, above)
            lbl_txt = f"{v:.1f}°"
            rw = len(lbl_txt) * 4.3 + 3.0
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.8" fill="#FFFFFF" stroke="{color}" stroke-width="1.6"/>')
            parts.append(f'<rect x="{x - rw / 2:.1f}" y="{ly - 7.6:.1f}" width="{rw:.1f}" height="9.2" rx="1.5" fill="#FFFFFF" opacity="0.94"/>')
            parts.append(
                f'<text x="{x:.1f}" y="{ly:.1f}" font-size="8" font-family="\'STIX Two Text\',serif" '
                f'font-weight="600" fill="{color}" text-anchor="middle">{lbl_txt}</text>'
            )

    has_comp = any(isinstance(v, (int, float)) for v in comp_wbt)
    if low_pts and high_pts:
        up_poly = [(x_of(i), y_of(v)) for i, v in enumerate(high_pts) if isinstance(v, (int, float))]
        lo_poly = [(x_of(i), y_of(v)) for i, v in enumerate(low_pts) if isinstance(v, (int, float))]
        if len(up_poly) >= 2 and len(lo_poly) >= 2:
            ribbon = " ".join(f"{x:.1f},{y:.1f}" for x, y in (*up_poly, *reversed(lo_poly)))
            parts.append(f'<polygon points="{ribbon}" fill="{BLUE}" opacity="0.14"/>')
    draw_curve(primary_wbt, BLUE, False, False)
    if has_comp:
        draw_curve(comp_wbt, CRIMSON, True, True)

    leg_y = height - 8
    parts.append(f'<line x1="{pad_l}" y1="{leg_y - 3}" x2="{pad_l + 18}" y2="{leg_y - 3}" stroke="{BLUE}" stroke-width="1.8"/>')
    parts.append(f'<text x="{pad_l + 23}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(primary_label)}</text>')
    if has_comp:
        parts.append(f'<line x1="{pad_l + 132}" y1="{leg_y - 3}" x2="{pad_l + 150}" y2="{leg_y - 3}" stroke="{CRIMSON}" stroke-width="1.8" stroke-dasharray="4,2"/>')
        parts.append(f'<text x="{pad_l + 155}" y="{leg_y}" font-size="8" fill="{INK}">{_esc(comp_label)}</text>')
    return _wrap_svg(width, height, "".join(parts), "Peak Wet-Bulb Temperature vs Physiological Thresholds")


def render_mortality_bars_svg(
    years: list[int],
    deaths: list[float],
    active_year: int,
    active_deaths_mit: Optional[float] = None,
    width: float = COL_W,
    height: float = 148.0,
) -> str:
    """Figure 6: Projected attributable deaths/yr (2030-2050)."""
    if not years or not deaths:
        return ""
    pad_l, pad_r, pad_t, pad_b = 46, 18, 22, 36
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    max_d = _nice_max(max(1.0, *deaths, active_deaths_mit or 0.0))
    slot = pw / max(1, len(years))
    bw = min(34.0, slot * (0.26 if active_deaths_mit is not None else 0.40))

    def y_of(v: float) -> float:
        return pad_t + ph - (max(0.0, v) / max_d) * ph

    parts: list[str] = [f'<text x="{pad_l}" y="11" font-size="8" fill="{MUTED}">Attributable deaths per year (&gt;P95 heatwave days)</text>']
    for f in (0.0, 0.5, 1.0):
        y = pad_t + ph - f * ph
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="{GRID}" stroke-width="0.65" stroke-dasharray="2.5,2.5"/>')
        parts.append(f'<text x="{pad_l - 7}" y="{y + 2.8:.1f}" font-size="7.8" fill="{MUTED}" text-anchor="end">{round(max_d * f):,}</text>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')
    parts.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{INK}" stroke-width="0.75"/>')

    for i, (yr, d) in enumerate(zip(years, deaths)):
        cx = pad_l + slot * (i + 0.5)
        has_pair = active_deaths_mit is not None and yr == active_year
        x1 = cx - bw - 2 if has_pair else cx - bw / 2
        y1 = y_of(d)
        parts.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y1):.1f}" fill="{CRIMSON}"/>')
        parts.append(f'<text x="{x1 + bw / 2:.1f}" y="{y1 - 7:.1f}" font-size="8.2" font-family="\'STIX Two Text\',serif" fill="{INK}" text-anchor="middle">{round(d):,}</text>')
        if has_pair and active_deaths_mit is not None:
            y2 = y_of(active_deaths_mit)
            x2 = cx + 2
            pct_d = ((active_deaths_mit - d) / d * 100.0) if d > 0 else 0.0
            mit_lbl = f"{round(active_deaths_mit):,}" + (f" ({f'{pct_d:+.1f}%'.replace('-', chr(0x2212))})" if abs(pct_d) >= 0.05 else "")
            parts.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw:.1f}" height="{max(1, pad_t + ph - y2):.1f}" fill="{TEAL}"/>')
            parts.append(f'<text x="{x2 + bw / 2:.1f}" y="{y2 - 7:.1f}" font-size="8.0" font-family="\'STIX Two Text\',serif" font-weight="600" fill="{TEAL}" text-anchor="middle">{mit_lbl}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t + ph + 13:.1f}" font-size="8.4" fill="{INK}" text-anchor="middle">{yr}</text>')

    ly = height - 8
    parts.append(f'<rect x="{pad_l}" y="{ly - 6}" width="10" height="6" fill="{CRIMSON}"/>')
    parts.append(f'<text x="{pad_l + 14}" y="{ly}" font-size="8" fill="{INK}">Unmitigated baseline</text>')
    if active_deaths_mit is not None:
        parts.append(f'<rect x="{pad_l + 124}" y="{ly - 6}" width="10" height="6" fill="{TEAL}"/>')
        parts.append(f'<text x="{pad_l + 138}" y="{ly}" font-size="8" fill="{INK}">Active adaptation ({active_year})</text>')
    return _wrap_svg(width, height, "".join(parts), "Projected Attributable Mortality")


def render_economic_channels_svg(
    macro_usd: float,
    acute_usd: float,
    blended_usd: float,
    width: float = COL_W,
    height: float = 96.0,
) -> str:
    """Figure 7: Direct economic loss channel decomposition (single clean $0 label)."""
    rows = [
        ("L", "macro", " (Burke 2018 proxy)", macro_usd, BLUE),
        ("L", "acute", " (WBGT labor / infra)", acute_usd, AMBER),
        ("Blended total (w = 0.35)", "", "", blended_usd, CHARCOAL),
    ]
    max_e = max(1.0, *(r[3] for r in rows))
    label_w, val_w = 154.0, 96.0
    track_w = width - label_w - val_w - 8.0
    parts: list[str] = []
    for i, (prefix, sub, suffix, val, col) in enumerate(rows):
        y = 9 + i * 28
        bw = max(2.0, (val / max_e) * track_w) if val > 0 else 0.0
        if sub:
            lbl_svg = (
                f'<text x="0" y="{y + 11}" font-size="8.2" font-family="\'STIX Two Text\',serif" fill="{INK}">'
                f'<tspan font-style="italic">{_esc(prefix)}</tspan>'
                f'<tspan dy="2" font-size="6.3">{_esc(sub)}</tspan>'
                f'<tspan dy="-2" font-family="\'Source Sans 3\',sans-serif">{_esc(suffix)}</tspan></text>'
            )
        else:
            lbl_svg = f'<text x="0" y="{y + 11}" font-size="8.2" font-weight="600" fill="{INK}">{_esc(prefix)}</text>'
        parts.append(lbl_svg)
        parts.append(f'<line x1="{label_w}" y1="{y}" x2="{label_w}" y2="{y + 15}" stroke="{INK}" stroke-width="0.65"/>')
        if bw > 0:
            parts.append(f'<rect x="{label_w}" y="{y + 1}" width="{bw:.1f}" height="13" fill="{col}"/>')
            val_label = fmt_usd_compact(val)
            parts.append(f'<text x="{width - 2}" y="{y + 11}" font-size="8.2" font-family="\'STIX Two Text\',serif" font-weight="600" fill="{INK}" text-anchor="end">{val_label}</text>')
        elif i == 0:
            parts.append(f'<text x="{label_w + 6}" y="{y + 11}" font-size="7.9" fill="{MUTED}" font-family="\'STIX Two Text\',serif" font-style="italic">$0 (annual mean &lt; 13 °C optimum)</text>')
        else:
            parts.append(f'<text x="{width - 2}" y="{y + 11}" font-size="8.2" font-family="\'STIX Two Text\',serif" font-weight="600" fill="{INK}" text-anchor="end">$0</text>')
    return _wrap_svg(width, height, "".join(parts), "Direct Economic Loss Channel Decomposition")


def render_adaptation_comparison_svg(
    scenarios: list[dict],
    width: float = COL_W,
    height: float = 128.0,
) -> str:
    """Figure 8: Annual direct loss across simulated adaptation scenarios."""
    if not scenarios:
        return ""
    pad_l, pad_r, pad_t = 136.0, 96.0, 10.0
    pw = width - pad_l - pad_r
    max_loss = max(1.0, *(float(s.get("loss_usd", 0.0)) for s in scenarios))
    step_y = min(27.0, (height - pad_t - 6.0) / max(1, len(scenarios)))

    parts: list[str] = []
    for i, sc in enumerate(scenarios):
        y = pad_t + i * step_y + 2
        val = float(sc.get("loss_usd", 0.0))
        bw = max(2.0, (val / max_loss) * pw) if val > 0 else 0.0
        col = "#64748B" if sc.get("is_baseline") else (TEAL if sc.get("is_active") else CHARCOAL)
        pct = float(sc.get("loss_pct_change_num", 0.0))
        delta_txt = "" if sc.get("is_baseline") or abs(pct) < 0.05 else f" ({f'{pct:+.1f}%'.replace('-', chr(0x2212))})"
        parts.append(f'<text x="{pad_l - 8}" y="{y + 11}" font-size="8" fill="{INK}" text-anchor="end">{_esc(sc.get("short_label", sc.get("label", "")))}</text>')
        parts.append(f'<line x1="{pad_l}" y1="{y}" x2="{pad_l}" y2="{y + 15}" stroke="{INK}" stroke-width="0.65"/>')
        if bw > 0:
            parts.append(f'<rect x="{pad_l}" y="{y + 1}" width="{bw:.1f}" height="13" fill="{col}"/>')
        parts.append(f'<text x="{pad_l + pw + 6}" y="{y + 11}" font-size="8" font-family="\'STIX Two Text\',serif" font-weight="600" fill="{INK}">{fmt_usd_compact(val)}{delta_txt}</text>')
    return _wrap_svg(width, height, "".join(parts), "Annual Direct Loss Across Adaptation Scenarios")


def render_qr_svg(url: str) -> str:
    """Crisp black-and-white vector QR code via segno."""
    qr = segno.make(url, error="m", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=3, border=2, dark=INK, light="#FFFFFF")
    return buf.getvalue().decode("utf-8")
