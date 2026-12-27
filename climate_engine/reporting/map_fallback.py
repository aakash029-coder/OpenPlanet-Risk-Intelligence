"""
climate_engine/reporting/map_fallback.py
Zero-API-key server-side raster map renderer for the unified academic PDF plates.

Both plates share ONE restrained research-publication cartographic identity
(clean label-free Esri World_Light_Gray_Base canvas, zero API key, zero
watermarks, zero clipped edge labels; graceful fallback to OSM Standard):
  1. Figure 1 (Cover — Clean Study-Area Map, NO H3 Inset):
     Clean label-free light basemap + subtle crimson-tinted UCDB polygon +
     anti-aliased #1E293B outline + centroid dot + clamped city label.
  2. Figure 4 (Section 5 — 5-Class Discrete Academic H3 Heat-Risk Map):
     Identical label-free light basemap overlaid with five equal-interval
     intra-city classes anchored to Table 1 Peak TXx:
       Very low (#CFEAE2) · Low (#8ACAB7) · Moderate (#F4CF65) ·
       High (#E47D4B) · Very high (#B52B38)
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import math
import os
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

import h3
import httpx
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

logger = logging.getLogger(__name__)

_TILE_CACHE_DIR = Path(os.environ.get("OPENPLANET_TILE_CACHE_DIR", "/tmp/tile_cache"))

_HEADERS = {"User-Agent": "OpenPlanetRiskIntelligence/2.4 (+https://openplanetrisk.com)"}
_OUT_W = 1100
_OUT_H = 680
_TILE_PX = 256
_TILE_TIMEOUT_S = 2.5
_MIN_DOMAIN_SPAN_C = 1.5

# Higher-contrast 5-class academic thermal palette (publication-grade, never neon)
DISCRETE_5CLASS_PALETTE: tuple[tuple[str, str, tuple[int, int, int]], ...] = (
    ("Very low",  "#CFEAE2", (207, 234, 226)),  # Cool Seafoam Mint
    ("Low",       "#8ACAB7", (138, 202, 183)),  # Rich Sage Teal
    ("Moderate",  "#F4CF65", (244, 207, 101)),  # Publication Amber Gold
    ("High",      "#E47D4B", (228, 125, 75)),   # Warm Terracotta Orange
    ("Very high", "#B52B38", (181, 43, 56)),    # Deep Academic Crimson
)

_TILE_MEM_CACHE: "OrderedDict[str, bytes]" = OrderedDict()
_TILE_MEM_CACHE_MAX = 256
_SHARED_TILE_CLIENT: Optional[httpx.AsyncClient] = None
_SHARED_TILE_LOOP_ID: Optional[int] = None


def _get_tile_client() -> httpx.AsyncClient:
    """Reuse a persistent httpx.AsyncClient pool per event loop for fast tile fetches."""
    global _SHARED_TILE_CLIENT, _SHARED_TILE_LOOP_ID
    loop_id = id(asyncio.get_running_loop())
    if _SHARED_TILE_CLIENT is None or _SHARED_TILE_CLIENT.is_closed or _SHARED_TILE_LOOP_ID != loop_id:
        _SHARED_TILE_CLIENT = httpx.AsyncClient(
            headers=_HEADERS,
            trust_env=False,
            limits=httpx.Limits(max_connections=24, max_keepalive_connections=16),
            timeout=_TILE_TIMEOUT_S,
        )
        _SHARED_TILE_LOOP_ID = loop_id
    return _SHARED_TILE_CLIENT


def _extract_hex_id(item: dict[str, Any]) -> Optional[str]:
    hx = item.get("hex_id") or item.get("hex")
    return str(hx) if isinstance(hx, str) and hx else None


def _extract_hex_temp(item: dict[str, Any]) -> Optional[float]:
    for key in ("temp_c", "temperature", "peak_temp", "value"):
        v = item.get(key)
        if isinstance(v, (int, float)) and math.isfinite(float(v)):
            return float(v)
    return None


def compute_h3_temp_domain(
    hex_grid: list[dict[str, Any]],
    cooling_c: float = 0.0,
    fallback_peak_c: float = 30.0,
    anchor_max_c: Optional[float] = None,
) -> tuple[float, float]:
    """Return core-aware [P5, max] intra-city domain anchored to Table 1 Peak TXx."""
    cool = max(0.0, float(cooling_c))
    vals = sorted(t - cool for item in hex_grid if (t := _extract_hex_temp(item)) is not None)
    if not vals:
        top = float(anchor_max_c) if anchor_max_c is not None else float(fallback_peak_c) - cool
        return (top - 2.4, top)
    # Clip distant rural exclave outliers below P5 so urban core displays rich 5-class contrast
    low_idx = min(len(vals) - 1, int(len(vals) * 0.05)) if len(vals) >= 40 else 0
    lo, hi = vals[low_idx], vals[-1]
    if anchor_max_c is not None and math.isfinite(float(anchor_max_c)):
        shift = float(anchor_max_c) - hi
        lo += shift
        hi = float(anchor_max_c)
    if hi - lo < _MIN_DOMAIN_SPAN_C:
        lo = hi - _MIN_DOMAIN_SPAN_C
    return (lo, hi)


def classify_5class_rgba(
    temp_c: float,
    min_c: float,
    max_c: float,
    alpha: int = 215,
) -> tuple[int, int, int, int]:
    """Map temperature into one of 5 equal-interval academic thermal classes."""
    span = max(_MIN_DOMAIN_SPAN_C, max_c - min_c)
    frac = max(0.0, min(0.999999, (temp_c - min_c) / span))
    idx = min(4, int(frac * 5.0))
    r, g, b = DISCRETE_5CLASS_PALETTE[idx][2]
    return (r, g, b, alpha)


def temp_to_thermal_rgba(
    temp_c: float,
    min_c: float,
    max_c: float,
    alpha: int = 215,
) -> tuple[int, int, int, int]:
    """Alias for backward compatibility — delegates to 5-class academic palette."""
    return classify_5class_rgba(temp_c, min_c, max_c, alpha=alpha)


def _lnglat_to_world_px(lng: float, lat: float, zoom: int) -> tuple[float, float]:
    lat_c = max(-85.05112878, min(85.05112878, lat))
    n = (2 ** zoom) * _TILE_PX
    x = (lng + 180.0) / 360.0 * n
    rad = math.radians(lat_c)
    y = (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * n
    return x, y


def _choose_zoom(
    min_lng: float,
    min_lat: float,
    max_lng: float,
    max_lat: float,
    pad_frac: float = 0.11,
    max_zoom: int = 14,
) -> int:
    avail_w = _OUT_W * (1.0 - 2.0 * pad_frac)
    avail_h = _OUT_H * (1.0 - 2.0 * pad_frac)
    for z in range(max_zoom, 7, -1):
        x0, y0 = _lnglat_to_world_px(min_lng, max_lat, z)
        x1, y1 = _lnglat_to_world_px(max_lng, min_lat, z)
        if abs(x1 - x0) <= avail_w and abs(y1 - y0) <= avail_h:
            return z
    return 10


def _hex_bounds(hex_grid: list[dict[str, Any]], lat: float, lng: float) -> tuple[float, float, float, float]:
    lngs: list[float] = []
    lats: list[float] = []
    for item in hex_grid:
        hx = _extract_hex_id(item)
        if hx:
            try:
                for b_lat, b_lng in h3.cell_to_boundary(hx):
                    lats.append(float(b_lat))
                    lngs.append(float(b_lng))
                continue
            except Exception:
                pass
        pos = item.get("position")
        if isinstance(pos, (list, tuple)) and len(pos) == 2:
            lngs.append(float(pos[0]))
            lats.append(float(pos[1]))
    if lngs and lats:
        return min(lngs), min(lats), max(lngs), max(lats)
    d_lat = 0.08
    d_lng = 0.08 / max(0.25, math.cos(math.radians(lat)))
    return lng - d_lng, lat - d_lat, lng + d_lng, lat + d_lat


async def _fetch_tile_from_url(
    client: httpx.AsyncClient,
    cache_prefix: str,
    url: str,
    z: int,
    x_wrap: int,
    y: int,
) -> Optional[Image.Image]:
    mem_key = f"{cache_prefix}_{z}_{x_wrap}_{y}"
    cached_bytes = _TILE_MEM_CACHE.get(mem_key)
    if cached_bytes is not None:
        _TILE_MEM_CACHE.move_to_end(mem_key)
        try:
            return Image.open(io.BytesIO(cached_bytes)).convert("RGBA")
        except Exception:
            _TILE_MEM_CACHE.pop(mem_key, None)

    cache_file = _TILE_CACHE_DIR / f"{mem_key}.png"
    try:
        if cache_file.exists():
            raw = cache_file.read_bytes()
            _TILE_MEM_CACHE[mem_key] = raw
            if len(_TILE_MEM_CACHE) > _TILE_MEM_CACHE_MAX:
                _TILE_MEM_CACHE.popitem(last=False)
            return Image.open(io.BytesIO(raw)).convert("RGBA")
    except Exception:
        pass

    try:
        resp = await client.get(url, timeout=_TILE_TIMEOUT_S)
        is_image = resp.status_code == 200 and (
            resp.content[:4] == b"\x89PNG" or resp.content[:3] == b"\xff\xd8\xff"
        )
        if is_image:
            _TILE_MEM_CACHE[mem_key] = resp.content
            if len(_TILE_MEM_CACHE) > _TILE_MEM_CACHE_MAX:
                _TILE_MEM_CACHE.popitem(last=False)
            try:
                _TILE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(resp.content)
            except Exception:
                pass
            return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception as exc:
        logger.debug("[map_fallback] %s tile %d/%d/%d failed: %s", cache_prefix, z, x_wrap, y, exc)
    return None


async def _fetch_single_tile(
    client: httpx.AsyncClient,
    provider: str,
    z: int,
    x: int,
    y: int,
) -> Optional[Image.Image]:
    n = 2 ** z
    if y < 0 or y >= n:
        return None
    x_wrap = x % n
    _ = provider
    # Primary: free keyless Esri World_Light_Gray_Base (label-free minimalist light canvas,
    # zero watermarks, zero clipped edge labels). Namespaced separately from legacy tiles.
    esri_gray_url = (
        f"https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x_wrap}"
    )
    img = await _fetch_tile_from_url(client, "esri_light_gray", esri_gray_url, z, x_wrap, y)
    if img is not None:
        return img
    # Graceful fallback to standard OSM tiles if Esri times out or errors.
    osm_url = f"https://tile.openstreetmap.org/{z}/{x_wrap}/{y}.png"
    return await _fetch_tile_from_url(client, "osm_fb", osm_url, z, x_wrap, y)


async def _stitch_basemap(
    min_lng: float,
    min_lat: float,
    max_lng: float,
    max_lat: float,
    provider: str = "esri_light_gray",
    pad_frac: float = 0.20,
) -> tuple[Image.Image, int, float, float]:
    """Return (RGBA canvas 1100x680, zoom, top_left_world_x, top_left_world_y)."""
    z = _choose_zoom(min_lng, min_lat, max_lng, max_lat, pad_frac=pad_frac, max_zoom=14)
    cx, cy = _lnglat_to_world_px((min_lng + max_lng) / 2.0, (min_lat + max_lat) / 2.0, z)
    tl_x = cx - _OUT_W / 2.0
    tl_y = cy - _OUT_H / 2.0

    tx0 = math.floor(tl_x / _TILE_PX)
    tx1 = math.floor((tl_x + _OUT_W) / _TILE_PX)
    ty0 = math.floor(tl_y / _TILE_PX)
    ty1 = math.floor((tl_y + _OUT_H) / _TILE_PX)

    canvas = Image.new("RGBA", (_OUT_W, _OUT_H), (246, 247, 248, 255))
    coords = [(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)][:25]

    tiles: list[Optional[Image.Image]] = [None] * len(coords)
    try:
        client = _get_tile_client()
        tiles = await asyncio.gather(
            *[_fetch_single_tile(client, provider, z, tx, ty) for tx, ty in coords],
            return_exceptions=False,
        )
    except Exception:
        pass

    any_tile = False
    for (tx, ty), img in zip(coords, tiles):
        if img is not None:
            any_tile = True
            px = round(tx * _TILE_PX - tl_x)
            py = round(ty * _TILE_PX - tl_y)
            canvas.paste(img, (px, py))

    if not any_tile:
        draw = ImageDraw.Draw(canvas)
        for gx in range(0, _OUT_W, 110):
            draw.line([(gx, 0), (gx, _OUT_H)], fill=(228, 232, 236, 255), width=1)
        for gy in range(0, _OUT_H, 110):
            draw.line([(0, gy), (_OUT_W, gy)], fill=(228, 232, 236, 255), width=1)

    return canvas, z, tl_x, tl_y


def _soften_light_neutral(img: Image.Image) -> Image.Image:
    """
    Minimalist IPCC / Financial Times light academic canvas grading for Esri
    World_Light_Gray_Base: warm ivory land, clean cool-slate water, crisp white
    arterial hairlines, zero text clutter.
    """
    rgb = img.convert("RGB")
    rgb = ImageEnhance.Contrast(rgb).enhance(1.08)
    rgb = ImageEnhance.Brightness(rgb).enhance(1.04)
    paper_tint = Image.new("RGB", rgb.size, (246, 245, 241))
    return Image.blend(rgb, paper_tint, 0.14).convert("RGBA")


def _soften_h3_underlay(img: Image.Image) -> Image.Image:
    """Ultra-clean pale underlay beneath 5-class H3 polygons so thermal tones pop."""
    rgb = img.convert("RGB")
    rgb = ImageEnhance.Contrast(rgb).enhance(1.04)
    rgb = ImageEnhance.Brightness(rgb).enhance(1.06)
    paper_tint = Image.new("RGB", rgb.size, (249, 248, 246))
    return Image.blend(rgb, paper_tint, 0.22).convert("RGBA")


def _load_label_font(size: int = 22) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    font_path = Path(__file__).resolve().parent / "fonts" / "STIXTwoText-SemiBold.ttf"
    if font_path.exists():
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _extract_boundary_rings(hex_grid: list[dict[str, Any]]) -> list[list[tuple[float, float]]]:
    hex_ids = [hx for item in hex_grid if (hx := _extract_hex_id(item))]
    if not hex_ids:
        return []
    rings: list[list[tuple[float, float]]] = []
    try:
        shape = h3.cells_to_h3shape(hex_ids)
        if hasattr(shape, "outer") and getattr(shape, "outer", None):
            rings.append([(float(lng), float(lat)) for lat, lng in shape.outer])
        elif hasattr(shape, "geoms"):
            for poly in shape.geoms:
                if hasattr(poly, "outer") and getattr(poly, "outer", None):
                    rings.append([(float(lng), float(lat)) for lat, lng in poly.outer])
        elif hasattr(shape, "polys"):
            for poly in shape.polys:
                if hasattr(poly, "outer") and getattr(poly, "outer", None):
                    rings.append([(float(lng), float(lat)) for lat, lng in poly.outer])
    except Exception:
        pass
    if rings:
        return rings
    try:
        pts: list[tuple[float, float]] = []
        for hx in hex_ids:
            for b_lat, b_lng in h3.cell_to_boundary(hx):
                pts.append((float(b_lng), float(b_lat)))
        if len(pts) >= 3:
            pts = sorted(set(pts))

            def _cross(o, a, b):
                return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

            lower, upper = [], []
            for p in pts:
                while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
                    lower.pop()
                lower.append(p)
            for p in reversed(pts):
                while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
                    upper.pop()
                upper.append(p)
            hull = lower[:-1] + upper[:-1]
            if len(hull) >= 3:
                return [hull]
    except Exception:
        pass
    return []


def _crop_and_fit_tight(
    canvas: Image.Image,
    min_lng: float,
    min_lat: float,
    max_lng: float,
    max_lat: float,
    z: int,
    tl_x: float,
    tl_y: float,
    pad_frac: float = 0.11,
) -> tuple[Image.Image, Any]:
    x0 = _lnglat_to_world_px(min_lng, max_lat, z)[0] - tl_x
    x1 = _lnglat_to_world_px(max_lng, min_lat, z)[0] - tl_x
    y0 = _lnglat_to_world_px(min_lng, max_lat, z)[1] - tl_y
    y1 = _lnglat_to_world_px(max_lng, min_lat, z)[1] - tl_y

    bw = max(20.0, x1 - x0)
    bh = max(20.0, y1 - y0)
    target_w = bw * (1.0 + 2.0 * pad_frac)
    target_h = bh * (1.0 + 2.0 * pad_frac)
    aspect = _OUT_W / _OUT_H
    if target_w / target_h < aspect:
        target_w = target_h * aspect
    else:
        target_h = target_w / aspect

    if target_w < _OUT_W * 0.85:
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        c_left = max(0.0, min(_OUT_W - target_w, cx - target_w / 2.0))
        c_top = max(0.0, min(_OUT_H - target_h, cy - target_h / 2.0))
        cropped = canvas.crop((c_left, c_top, c_left + target_w, c_top + target_h)).resize(
            (_OUT_W, _OUT_H), Image.Resampling.LANCZOS
        )
        sx = _OUT_W / target_w
        sy = _OUT_H / target_h

        def proj_crop(p_lng: float, p_lat: float) -> tuple[float, float]:
            wx, wy = _lnglat_to_world_px(p_lng, p_lat, z)
            return ((wx - tl_x - c_left) * sx, (wy - tl_y - c_top) * sy)

        return cropped, proj_crop

    def proj_plain(p_lng: float, p_lat: float) -> tuple[float, float]:
        wx, wy = _lnglat_to_world_px(p_lng, p_lat, z)
        return (wx - tl_x, wy - tl_y)

    return canvas, proj_plain


def _to_jpeg_data_url(img: Image.Image, quality: int = 90) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, subsampling=0, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _draw_frame(canvas: Image.Image) -> None:
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([(0, 0), (_OUT_W - 1, _OUT_H - 1)], outline=(203, 213, 225, 255), width=2)


def _render_h3_overlay(
    base: Image.Image,
    *,
    hex_grid: list[dict[str, Any]],
    boundary_rings: list[list[tuple[float, float]]],
    cooling_c: float,
    domain_min: float,
    domain_max: float,
    temp_shift: float = 0.0,
    proj,
) -> Image.Image:
    hmap = base.copy()
    overlay = Image.new("RGBA", hmap.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for item in hex_grid:
        hx = _extract_hex_id(item)
        if not hx:
            continue
        raw_temp = _extract_hex_temp(item)
        if raw_temp is None:
            continue
        temp = raw_temp - max(0.0, cooling_c) + temp_shift
        try:
            pts = [proj(float(b_lng), float(b_lat)) for b_lat, b_lng in h3.cell_to_boundary(hx)]
            if len(pts) >= 3:
                odraw.polygon(
                    pts,
                    fill=classify_5class_rgba(temp, domain_min, domain_max, alpha=215),
                    outline=(255, 255, 255, 230),
                    width=1,
                )
        except Exception:
            continue
    for ring in boundary_rings:
        pts = [proj(pl, pa) for pl, pa in ring]
        if len(pts) >= 3:
            odraw.line(pts + [pts[0]], fill=(31, 41, 55, 235), width=2)
    hmap = Image.alpha_composite(hmap, overlay)
    _draw_frame(hmap)
    return hmap


def _render_cover_clean(
    light_base: Image.Image,
    *,
    boundary_rings: list[list[tuple[float, float]]],
    lng: float,
    lat: float,
    city_label: str,
    proj,
) -> Image.Image:
    """Clean unobstructed light academic cover plate with 2x anti-aliased vector overlay."""
    scale = 2
    ow, oh = _OUT_W * scale, _OUT_H * scale
    overlay_hi = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay_hi)
    for ring in boundary_rings:
        pts = [(proj(pl, pa)[0] * scale, proj(pl, pa)[1] * scale) for pl, pa in ring]
        if len(pts) >= 3:
            # Subtle editorial tint rgba(181, 43, 56, 0.08) + crisp anti-aliased #1E293B outline
            odraw.polygon(pts, fill=(181, 43, 56, 20))
            odraw.line(pts + [pts[0]], fill=(255, 255, 255, 190), width=5)
            odraw.line(pts + [pts[0]], fill=(30, 41, 59, 238), width=3)
    cx_raw, cy_raw = proj(lng, lat)
    cx, cy = cx_raw * scale, cy_raw * scale
    # Soft outer halo + crisp crimson centroid dot with thin white halo
    odraw.ellipse(
        [(cx - 22, cy - 22), (cx + 22, cy + 22)],
        fill=(181, 43, 56, 44),
        outline=(181, 43, 56, 200),
        width=2,
    )
    odraw.ellipse(
        [(cx - 10.5, cy - 10.5), (cx + 10.5, cy + 10.5)],
        fill=(181, 43, 56, 255),
        outline=(255, 255, 255, 255),
        width=4,
    )
    font = _load_label_font(20 * scale)
    bbox = odraw.textbbox((0, 0), city_label, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 9 * scale, 5 * scale
    safe_margin = 20 * scale
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2

    # Offset cleanly northeast; flip if near right/top edge, then clamp strictly inside safe margin
    bx0 = cx + 14 * scale
    by1 = cy - 16 * scale
    by0 = by1 - box_h
    if bx0 + box_w > ow - safe_margin:
        bx0 = cx - 14 * scale - box_w
    if by0 < safe_margin:
        by0 = cy + 18 * scale
    bx0 = max(safe_margin, min(ow - safe_margin - box_w, bx0))
    by0 = max(safe_margin, min(oh - safe_margin - box_h, by0))
    bx1 = bx0 + box_w
    by1 = by0 + box_h

    odraw.rounded_rectangle(
        [(bx0, by0), (bx1, by1)],
        radius=5 * scale,
        fill=(255, 255, 255, 246),
        outline=(148, 163, 184, 210),
        width=2,
    )
    odraw.text(
        (bx0 + pad_x - bbox[0], by0 + pad_y - bbox[1]),
        city_label,
        font=font,
        fill=(15, 23, 42, 255),
    )
    overlay = overlay_hi.resize((_OUT_W, _OUT_H), Image.Resampling.LANCZOS)
    cov = Image.alpha_composite(light_base.copy(), overlay)
    _draw_frame(cov)
    return cov


async def render_fallback_maps(
    *,
    lat: float,
    lng: float,
    city_label: str,
    hex_grid: list[dict[str, Any]],
    cooling_c: float = 0.0,
    fallback_peak_c: float = 30.0,
    anchor_max_c: Optional[float] = None,
    need_cover: bool = True,
    need_h3: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """
    Generate ONE unified light English-label basemap canvas and render both:
      - Figure 1: clean light academic study-area map (no H3 inset)
      - Figure 4: 5-class discrete academic H3 heat-risk map
    """
    if not need_cover and not need_h3:
        return None, None

    min_lng, min_lat, max_lng, max_lat = _hex_bounds(hex_grid, lat, lng)
    boundary_rings = _extract_boundary_rings(hex_grid)
    domain_min, domain_max = compute_h3_temp_domain(hex_grid, cooling_c, fallback_peak_c, anchor_max_c=anchor_max_c)
    raw_vals = [t - max(0.0, cooling_c) for item in hex_grid if (t := _extract_hex_temp(item)) is not None]
    temp_shift = (float(anchor_max_c) - max(raw_vals)) if (raw_vals and anchor_max_c is not None and math.isfinite(float(anchor_max_c))) else 0.0

    raw_base, z, tl_x, tl_y = await _stitch_basemap(
        min_lng, min_lat, max_lng, max_lat, provider="esri_light_gray"
    )
    tight_cover_raw, proj_cover = _crop_and_fit_tight(
        raw_base, min_lng, min_lat, max_lng, max_lat, z, tl_x, tl_y, pad_frac=0.20
    )
    tight_h3_raw, proj_h3 = _crop_and_fit_tight(
        raw_base, min_lng, min_lat, max_lng, max_lat, z, tl_x, tl_y, pad_frac=0.14
    )
    light_base = _soften_light_neutral(tight_cover_raw)
    h3_underlay = _soften_h3_underlay(tight_h3_raw)

    cover_url: Optional[str] = None
    h3_url: Optional[str] = None
    if need_cover:
        cov_img = _render_cover_clean(
            light_base,
            boundary_rings=boundary_rings,
            lng=lng,
            lat=lat,
            city_label=city_label,
            proj=proj_cover,
        )
        cover_url = _to_jpeg_data_url(cov_img)
    if need_h3:
        h3_img = _render_h3_overlay(
            h3_underlay,
            hex_grid=hex_grid,
            boundary_rings=boundary_rings,
            cooling_c=cooling_c,
            domain_min=domain_min,
            domain_max=domain_max,
            temp_shift=temp_shift,
            proj=proj_h3,
        )
        h3_url = _to_jpeg_data_url(h3_img)

    return cover_url, h3_url
