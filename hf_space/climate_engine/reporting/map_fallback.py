"""
climate_engine/reporting/map_fallback.py
Guaranteed zero-cost server-side raster map renderer for the two-map PDF system.

Uses free CARTO Positron @2x PNG tiles stitched with Pillow (with a clean
light-mode offline fallback grid when external tiles are unreachable, e.g. in CI)
so a blank "map image was not attached" placeholder box can NEVER appear.

Two distinct plates:
  1. render_cover_map_png() -> clean light-mode study-area map WITHOUT hexes,
     thin charcoal urban boundary outline + crisp centroid marker + city label.
  2. render_h3_map_png()    -> identical light-mode base WITH fixed global
     5-tier ColorBrewer YlOrRd H3 heat-risk hexagons + charcoal boundary.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import math
import os
from pathlib import Path
from typing import Any, Optional

import h3
import httpx
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

_TILE_CACHE_DIR = Path(
    os.environ.get("OPENPLANET_CACHE_DIR", str(Path(__file__).resolve().parent.parent / "data" / "cache"))
) / "tiles"

_HEADERS = {"User-Agent": "OpenPlanet-Risk-Engine/2.0 (Academic Research PDF)"}
_OUT_W = 1200
_OUT_H = 750
_TILE_PX = 512  # CARTO @2x tiles are 512×512 PNG


def _temp_to_ylorrd_rgba(temp_c: float, alpha: int = 199) -> tuple[int, int, int, int]:
    """Fixed global 5-tier ColorBrewer YlOrRd scale (fill-opacity ~0.78)."""
    if temp_c < 28.0:
        return (254, 240, 217, alpha)  # #FEF0D9 Low
    if temp_c < 32.0:
        return (253, 204, 138, alpha)  # #FDCC8A Moderate
    if temp_c < 36.0:
        return (252, 141, 89, alpha)   # #FC8D59 High
    if temp_c < 40.0:
        return (227, 74, 51, alpha)    # #E34A33 Very High
    return (179, 0, 0, alpha)          # #B30000 Extreme


def _lnglat_to_world_px(lng: float, lat: float, zoom: int) -> tuple[float, float]:
    lat_c = max(-85.05112878, min(85.05112878, lat))
    n = (2 ** zoom) * _TILE_PX
    x = (lng + 180.0) / 360.0 * n
    rad = math.radians(lat_c)
    y = (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * n
    return x, y


def _choose_zoom(min_lng: float, min_lat: float, max_lng: float, max_lat: float, pad_px: int = 72) -> int:
    avail_w = max(200.0, _OUT_W - 2 * pad_px)
    avail_h = max(200.0, _OUT_H - 2 * pad_px)
    for z in range(13, 7, -1):
        x0, y0 = _lnglat_to_world_px(min_lng, max_lat, z)
        x1, y1 = _lnglat_to_world_px(max_lng, min_lat, z)
        if abs(x1 - x0) <= avail_w and abs(y1 - y0) <= avail_h:
            return z
    return 10


def _hex_bounds(hex_grid: list[dict[str, Any]], lat: float, lng: float) -> tuple[float, float, float, float]:
    lngs: list[float] = []
    lats: list[float] = []
    for item in hex_grid:
        hx = item.get("hex_id") or item.get("hex")
        if hx and isinstance(hx, str):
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
    # Default ~14 km viewport around centroid when no hex grid is supplied
    d_lat = 0.08
    d_lng = 0.08 / max(0.25, math.cos(math.radians(lat)))
    return lng - d_lng, lat - d_lat, lng + d_lng, lat + d_lat


async def _fetch_single_tile(client: httpx.AsyncClient, z: int, x: int, y: int) -> Optional[Image.Image]:
    n = 2 ** z
    if y < 0 or y >= n:
        return None
    x_wrap = x % n
    cache_file = _TILE_CACHE_DIR / f"carto_light_{z}_{x_wrap}_{y}.png"
    try:
        if cache_file.exists():
            return Image.open(cache_file).convert("RGBA")
    except Exception:
        pass

    sub = ("a", "b", "c")[(x_wrap + y) % 3]
    url = f"https://{sub}.basemaps.cartocdn.com/light_all/{z}/{x_wrap}/{y}@2x.png"
    try:
        resp = await client.get(url, timeout=4.5)
        if resp.status_code == 200 and resp.content[:4] == b"\x89PNG":
            try:
                _TILE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(resp.content)
            except Exception:
                pass
            return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception as exc:
        logger.debug("[map_fallback] tile %d/%d/%d failed: %s", z, x_wrap, y, exc)
    return None


async def _stitch_basemap(
    min_lng: float, min_lat: float, max_lng: float, max_lat: float
) -> tuple[Image.Image, int, float, float]:
    """Return (RGBA canvas 1200x750, zoom, top_left_world_x, top_left_world_y)."""
    z = _choose_zoom(min_lng, min_lat, max_lng, max_lat)
    cx, cy = _lnglat_to_world_px((min_lng + max_lng) / 2.0, (min_lat + max_lat) / 2.0, z)
    tl_x = cx - _OUT_W / 2.0
    tl_y = cy - _OUT_H / 2.0

    tx0 = math.floor(tl_x / _TILE_PX)
    tx1 = math.floor((tl_x + _OUT_W) / _TILE_PX)
    ty0 = math.floor(tl_y / _TILE_PX)
    ty1 = math.floor((tl_y + _OUT_H) / _TILE_PX)

    canvas = Image.new("RGBA", (_OUT_W, _OUT_H), (244, 246, 248, 255))
    coords = [(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)]
    # Cap tile burst to stay polite and fast
    coords = coords[:20]

    tiles: list[Optional[Image.Image]] = [None] * len(coords)
    try:
        async with httpx.AsyncClient(headers=_HEADERS, trust_env=False) as client:
            tiles = await asyncio.gather(
                *[_fetch_single_tile(client, z, tx, ty) for tx, ty in coords],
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

    # Subtle cartographic graticule if offline tiles could not load (e.g. sandboxed CI)
    if not any_tile:
        draw = ImageDraw.Draw(canvas)
        for gx in range(0, _OUT_W, 120):
            draw.line([(gx, 0), (gx, _OUT_H)], fill=(226, 232, 240, 255), width=1)
        for gy in range(0, _OUT_H, 120):
            draw.line([(0, gy), (_OUT_W, gy)], fill=(226, 232, 240, 255), width=1)

    return canvas, z, tl_x, tl_y


def _load_label_font(size: int = 24) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    font_path = Path(__file__).resolve().parent / "fonts" / "STIXTwoText-SemiBold.ttf"
    if font_path.exists():
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _extract_boundary_rings(hex_grid: list[dict[str, Any]]) -> list[list[tuple[float, float]]]:
    hex_ids = [
        str(item.get("hex_id") or item.get("hex"))
        for item in hex_grid
        if (item.get("hex_id") or item.get("hex"))
    ]
    if not hex_ids:
        return []
    try:
        shape = h3.cells_to_h3shape(hex_ids)
        rings: list[list[tuple[float, float]]] = []
        if hasattr(shape, "outer") and hasattr(shape, "holes"):
            rings.append([(float(lng), float(lat)) for lat, lng in shape.outer])
        elif hasattr(shape, "geoms"):
            for poly in shape.geoms:
                rings.append([(float(lng), float(lat)) for lat, lng in poly.outer])
        return rings
    except Exception:
        return []


def _to_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _draw_scale_and_frame(canvas: Image.Image) -> None:
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([(0, 0), (_OUT_W - 1, _OUT_H - 1)], outline=(148, 163, 184, 255), width=2)


async def render_fallback_maps(
    *,
    lat: float,
    lng: float,
    city_label: str,
    hex_grid: list[dict[str, Any]],
    cooling_c: float = 0.0,
    need_cover: bool = True,
    need_h3: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """
    Generate missing cover (NO hexes) and/or H3 heat-risk (WITH hexes) light-mode
    PNG data URLs from one stitched Carto Positron tile canvas.
    """
    if not need_cover and not need_h3:
        return None, None

    min_lng, min_lat, max_lng, max_lat = _hex_bounds(hex_grid, lat, lng)
    base, z, tl_x, tl_y = await _stitch_basemap(min_lng, min_lat, max_lng, max_lat)
    boundary_rings = _extract_boundary_rings(hex_grid)

    def proj(p_lng: float, p_lat: float) -> tuple[float, float]:
        wx, wy = _lnglat_to_world_px(p_lng, p_lat, z)
        return (wx - tl_x, wy - tl_y)

    cover_url: Optional[str] = None
    h3_url: Optional[str] = None

    if need_cover:
        cov = base.copy()
        overlay = Image.new("RGBA", cov.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for ring in boundary_rings:
            pts = [proj(pl, pa) for pl, pa in ring]
            if len(pts) >= 3:
                odraw.polygon(pts, fill=(31, 41, 55, 16), outline=(31, 41, 55, 235), width=3)
        # Centroid marker + readable city label with white halo
        cx, cy = proj(lng, lat)
        odraw.ellipse([(cx - 14, cy - 14), (cx + 14, cy + 14)], fill=(185, 28, 28, 45), outline=(185, 28, 28, 200), width=2)
        odraw.ellipse([(cx - 5.5, cy - 5.5), (cx + 5.5, cy + 5.5)], fill=(185, 28, 28, 255), outline=(255, 255, 255, 255), width=2)
        font = _load_label_font(22)
        tx, ty = cx + 18, cy - 14
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            odraw.text((tx + dx, ty + dy), city_label, font=font, fill=(255, 255, 255, 240))
        odraw.text((tx, ty), city_label, font=font, fill=(26, 26, 26, 255))
        cov = Image.alpha_composite(cov, overlay)
        _draw_scale_and_frame(cov)
        cover_url = _to_data_url(cov)

    if need_h3:
        hmap = base.copy()
        overlay = Image.new("RGBA", hmap.size, (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for item in hex_grid:
            hx = item.get("hex_id") or item.get("hex")
            if not hx:
                continue
            temp = float(item.get("temp_c") or 0.0) - max(0.0, cooling_c)
            try:
                pts = [proj(float(b_lng), float(b_lat)) for b_lat, b_lng in h3.cell_to_boundary(str(hx))]
                if len(pts) >= 3:
                    odraw.polygon(pts, fill=_temp_to_ylorrd_rgba(temp), outline=(255, 255, 255, 210), width=1)
            except Exception:
                continue
        for ring in boundary_rings:
            pts = [proj(pl, pa) for pl, pa in ring]
            if len(pts) >= 3:
                odraw.line(pts + [pts[0]], fill=(31, 41, 55, 235), width=3)
        hmap = Image.alpha_composite(hmap, overlay)
        _draw_scale_and_frame(hmap)
        h3_url = _to_data_url(hmap)

    return cover_url, h3_url
