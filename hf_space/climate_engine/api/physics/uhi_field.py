"""
climate_engine/api/physics/uhi_field.py — Morphological + Topographic UHI Field Generator.

Replaces pure concentric radial Gaussian/linear bullseyes with an irregular,
physically grounded city-scale thermal field ($0 cost, deterministic):
  1. Polygon interiority via exact H3 multi-source BFS from boundary/water-edge cells.
  2. Real topography from Open-Meteo DEM batch API (1 compact 5x5 HTTP request,
     1.5s timeout, memory + disk cache, graceful flat fallback when offline).
  3. Environmental lapse-rate cooling (−0.65 °C / 100 m above P10 valley floor)
     plus subtle urban valley trapping.
  4. Anisotropic PCA principal-axis elongation matching real city shape.
  5. Subtle deterministic multi-scale coherence (±12% of UHI range, H3-hash seeded
     and 1-ring smoothed) so identical cities reproduce identically every time.

Final distribution strictly anchors `max(cells) == round(city_temp, 2)` with
spread ≈ `uhi_drop_max`. Disclosed transparently as a modelled morphological &
topographic UHI gradient (not street-level LST).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from collections import OrderedDict, deque
from pathlib import Path
from typing import Optional

import h3
import httpx

logger = logging.getLogger(__name__)

_DEM_CACHE_DIR = Path(os.environ.get("OPENPLANET_DEM_CACHE_DIR", "/tmp/dem_cache"))
_DEM_MEM_CACHE: "OrderedDict[str, tuple[list[tuple[float, float, float]], bool]]" = OrderedDict()
_DEM_MEM_CACHE_MAX = 256
_DEM_GRID_N = 5  # 5x5 = 25 points in one fast HTTP call
_DEM_TIMEOUT_S = 1.5
_LAPSE_RATE_C_PER_M = 0.0065  # Standard ISA environmental lapse rate (−0.65 °C / 100 m)
_MAX_TOPO_COOL_C = 2.4
_MIN_SPAN_C = 1.5


def _bbox_cache_key(min_lat: float, min_lng: float, max_lat: float, max_lng: float) -> str:
    return f"dem_{min_lat:.3f}_{min_lng:.3f}_{max_lat:.3f}_{max_lng:.3f}_{_DEM_GRID_N}"


def _sample_grid_coords(
    min_lat: float, min_lng: float, max_lat: float, max_lng: float, n: int = _DEM_GRID_N
) -> list[tuple[float, float]]:
    if max_lat - min_lat < 1e-4:
        min_lat -= 0.02
        max_lat += 0.02
    if max_lng - min_lng < 1e-4:
        min_lng -= 0.02
        max_lng += 0.02
    lats = [min_lat + (max_lat - min_lat) * i / (n - 1) for i in range(n)]
    lngs = [min_lng + (max_lng - min_lng) * j / (n - 1) for j in range(n)]
    return [(round(la, 4), round(lo, 4)) for la in lats for lo in lngs]


async def fetch_dem_elevation_grid(
    min_lat: float,
    min_lng: float,
    max_lat: float,
    max_lng: float,
) -> tuple[list[tuple[float, float, float]], bool]:
    """
    Fetch a compact 5x5 DEM elevation sample grid via Open-Meteo Elevation API.
    Returns `(samples[(lat, lng, elev_m), ...], has_real_dem)`.
    Never blocks or raises — returns flat `0.0 m` fallback if offline/timeout.
    """
    key = _bbox_cache_key(min_lat, min_lng, max_lat, max_lng)
    mem = _DEM_MEM_CACHE.get(key)
    if mem is not None:
        _DEM_MEM_CACHE.move_to_end(key)
        return mem

    cache_file = _DEM_CACHE_DIR / f"{key}.json"
    try:
        if cache_file.exists():
            payload = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(payload, list) and len(payload) >= 4:
                pts = [(float(p[0]), float(p[1]), float(p[2])) for p in payload]
                _DEM_MEM_CACHE[key] = (pts, True)
                if len(_DEM_MEM_CACHE) > _DEM_MEM_CACHE_MAX:
                    _DEM_MEM_CACHE.popitem(last=False)
                return pts, True
    except Exception:
        pass

    # Skip live HTTP inside offline pytest runs when explicitly disabled
    if os.environ.get("OPENPLANET_DISABLE_LIVE_DEM") == "1":
        return [], False

    coords = _sample_grid_coords(min_lat, min_lng, max_lat, max_lng)
    lat_str = ",".join(f"{c[0]:.4f}" for c in coords)
    lng_str = ",".join(f"{c[1]:.4f}" for c in coords)
    url = f"https://api.open-meteo.com/v1/elevation?latitude={lat_str}&longitude={lng_str}"
    try:
        async with httpx.AsyncClient(timeout=_DEM_TIMEOUT_S, trust_env=False) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                elevs = resp.json().get("elevation")
                if isinstance(elevs, list) and len(elevs) == len(coords):
                    pts = [
                        (coords[i][0], coords[i][1], float(elevs[i]))
                        for i in range(len(coords))
                        if elevs[i] is not None and math.isfinite(float(elevs[i]))
                    ]
                    if len(pts) >= 4:
                        _DEM_MEM_CACHE[key] = (pts, True)
                        if len(_DEM_MEM_CACHE) > _DEM_MEM_CACHE_MAX:
                            _DEM_MEM_CACHE.popitem(last=False)
                        try:
                            _DEM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                            cache_file.write_text(json.dumps(pts), encoding="utf-8")
                        except Exception:
                            pass
                        return pts, True
    except Exception as exc:
        logger.debug("[uhi_field] DEM elevation batch skipped (%s)", exc)

    return [], False


def _idw_interpolate_elevation(
    lat: float,
    lng: float,
    dem_pts: list[tuple[float, float, float]],
    cos_lat: float,
) -> float:
    """Fast inverse-distance-squared interpolation across the coarse DEM sample grid."""
    num = 0.0
    den = 0.0
    for s_lat, s_lng, s_elev in dem_pts:
        dy = lat - s_lat
        dx = (lng - s_lng) * cos_lat
        d2 = dx * dx + dy * dy
        if d2 < 1e-10:
            return s_elev
        w = 1.0 / d2
        num += w * s_elev
        den += w
    return num / den if den > 0.0 else 0.0


def _compute_morphological_interiority(cell_ids: list[str]) -> dict[str, float]:
    """
    Exact multi-source BFS on the H3 adjacency graph from every boundary/water-edge
    cell (any cell with < 6 neighbors inside the active set).
    Returns normalized smoothstep interiority in [0.0, 1.0].
    """
    cell_set = set(cell_ids)
    dist: dict[str, int] = {}
    queue: deque[str] = deque()

    for hx in cell_ids:
        try:
            nbs = h3.grid_ring(hx, 1)
        except Exception:
            nbs = ()
        # Any missing neighbor marks a coastline, inner hole, or urban boundary edge
        if sum(1 for nb in nbs if nb in cell_set) < 6:
            dist[hx] = 0
            queue.append(hx)

    if not queue:
        return {hx: 1.0 for hx in cell_ids}

    max_d = 0
    while queue:
        cur = queue.popleft()
        cur_d = dist[cur]
        try:
            nbs = h3.grid_ring(cur, 1)
        except Exception:
            continue
        for nb in nbs:
            if nb in cell_set and nb not in dist:
                nd = cur_d + 1
                dist[nb] = nd
                if nd > max_d:
                    max_d = nd
                queue.append(nb)

    if max_d <= 0:
        return {hx: 0.5 for hx in cell_ids}

    # Slight concave power (< 1) lets dense cores stay warm while outer edges drop briskly
    out: dict[str, float] = {}
    for hx in cell_ids:
        t = min(1.0, max(0.0, dist.get(hx, 0) / max_d))
        s = t * t * (3.0 - 2.0 * t)  # smoothstep
        out[hx] = round(s ** 0.78, 4)
    return out


def _pca_anisotropic_scores(
    xy_km: list[tuple[float, float]],
    core_xy: tuple[float, float],
) -> list[float]:
    """
    Compute anisotropic elliptical core intensity aligned to the polygon's real
    2D PCA principal axes so elongated cities produce elongated heat corridors.
    """
    n = len(xy_km)
    if n < 3:
        return [1.0] * n

    cx, cy = core_xy
    mx = sum(p[0] for p in xy_km) / n
    my = sum(p[1] for p in xy_km) / n
    cxx = sum((p[0] - mx) ** 2 for p in xy_km) / n
    cyy = sum((p[1] - my) ** 2 for p in xy_km) / n
    cxy = sum((p[0] - mx) * (p[1] - my) for p in xy_km) / n

    # Analytic 2x2 symmetric eigen-decomposition
    tr = cxx + cyy
    diff = cxx - cyy
    disc = math.sqrt(max(0.0, diff * diff + 4.0 * cxy * cxy))
    lam1 = max(1e-3, 0.5 * (tr + disc))
    lam2 = max(1e-3, 0.5 * (tr - disc))

    if abs(cxy) > 1e-9:
        vx, vy = lam1 - cyy, cxy
    elif cxx >= cyy:
        vx, vy = 1.0, 0.0
    else:
        vx, vy = 0.0, 1.0
    vlen = math.hypot(vx, vy) or 1.0
    u1x, u1y = vx / vlen, vy / vlen
    u2x, u2y = -u1y, u1x

    # Spreads capped softly so extreme peninsulas don't create razor-thin stripes
    s1 = math.sqrt(lam1) * 1.45
    s2 = max(0.35 * s1, math.sqrt(lam2) * 1.45)

    # Blend anchor toward polygon centroid slightly so heat follows built mass
    ax = 0.60 * cx + 0.40 * mx
    ay = 0.60 * cy + 0.40 * my

    scores: list[float] = []
    for px, py in xy_km:
        dx, dy = px - ax, py - ay
        p1 = (dx * u1x + dy * u1y) / s1
        p2 = (dx * u2x + dy * u2y) / s2
        d2 = p1 * p1 + p2 * p2
        scores.append(math.exp(-0.55 * d2))
    return scores


def _cell_hash_noise(hx: str) -> float:
    """Deterministic uniform noise in [-1.0, +1.0] keyed strictly by H3 cell ID."""
    digest = hashlib.blake2b(hx.encode("ascii"), digest_size=4).digest()
    val = int.from_bytes(digest, "big")
    return (val / 0xFFFFFFFF) * 2.0 - 1.0


def _smoothed_coherence(cell_ids: list[str]) -> dict[str, float]:
    """Subtle spatially coherent ±1.0 texture field (no salt-and-pepper noise)."""
    cell_set = set(cell_ids)
    raw = {hx: _cell_hash_noise(hx) for hx in cell_ids}
    # Two light 1-ring neighbor averages produce realistic district-scale patches
    cur = raw
    for _ in range(2):
        nxt: dict[str, float] = {}
        for hx in cell_ids:
            acc = cur[hx] * 2.0
            wt = 2.0
            try:
                for nb in h3.grid_ring(hx, 1):
                    if nb in cell_set:
                        acc += cur[nb]
                        wt += 1.0
            except Exception:
                pass
            nxt[hx] = acc / wt
        cur = nxt

    mx = max((abs(v) for v in cur.values()), default=1.0) or 1.0
    return {hx: v / mx for hx, v in cur.items()}


def compute_morphological_uhi_temps(
    active_cells: list[tuple[str, float, float]],
    *,
    center_lat: float,
    center_lng: float,
    peak_temp_c: float,
    uhi_drop_max_c: float,
    dem_points: Optional[list[tuple[float, float, float]]] = None,
) -> list[dict[str, float | str]]:
    """
    Generate realistic, irregular, deterministic per-cell UHI temperatures anchored
    strictly so `max(temp_c) == round(peak_temp_c, 2)` and spread ≈ `uhi_drop_max_c`.
    """
    if not active_cells:
        return []

    cos_lat = max(0.15, math.cos(math.radians(center_lat)))
    cell_ids = [hx for hx, _, _ in active_cells]
    xy_km = [((lng - center_lng) * cos_lat * 111.0, (lat - center_lat) * 111.0) for _, lat, lng in active_cells]

    # 1. Exact H3 morphological interiority (edges / holes / waterfronts cool faster)
    interiority = _compute_morphological_interiority(cell_ids)

    # 2. Anisotropic PCA core alignment (elongated cities -> elongated corridors)
    pca_scores = _pca_anisotropic_scores(xy_km, (0.0, 0.0))

    # 3. Real topographic elevation lapse-rate & valley trapping (if DEM available)
    topo_cool = [0.0] * len(active_cells)
    valley_trap = [0.5] * len(active_cells)
    has_dem = bool(dem_points and len(dem_points) >= 4)
    if has_dem and dem_points is not None:
        elevs = [_idw_interpolate_elevation(lat, lng, dem_points, cos_lat) for _, lat, lng in active_cells]
        sorted_e = sorted(elevs)
        p10_elev = sorted_e[max(0, int(0.10 * (len(sorted_e) - 1)))]
        p90_elev = sorted_e[min(len(sorted_e) - 1, int(0.90 * (len(sorted_e) - 1)))]
        e_span = max(15.0, p90_elev - p10_elev)
        for i, el in enumerate(elevs):
            dz = max(0.0, el - p10_elev)
            topo_cool[i] = min(_MAX_TOPO_COOL_C, dz * _LAPSE_RATE_C_PER_M)
            valley_trap[i] = max(0.0, min(1.0, 1.0 - dz / e_span))

    # 4. Subtle deterministic multi-scale coherence (±12% of UHI range)
    coherence = _smoothed_coherence(cell_ids)

    # Combine morphological interiority (55%), PCA elongation (30%), valley trapping (15%)
    raw_heat: list[float] = []
    spread = max(_MIN_SPAN_C, float(uhi_drop_max_c))
    for i, hx in enumerate(cell_ids):
        if has_dem:
            h = 0.55 * interiority[hx] + 0.30 * pca_scores[i] + 0.15 * valley_trap[i]
        else:
            h = 0.64 * interiority[hx] + 0.36 * pca_scores[i]
        h = max(0.0, min(1.12, h + 0.12 * coherence[hx]))
        # Apply physical lapse-rate offset normalized relative to UHI spread
        h -= (topo_cool[i] / max(1.5, spread)) * 0.65
        raw_heat.append(h)

    lo_h = min(raw_heat)
    hi_h = max(raw_heat)
    span_h = hi_h - lo_h

    out: list[dict[str, float | str]] = []
    for i, (hx, lat, lng) in enumerate(active_cells):
        if span_h > 1e-6:
            norm = (raw_heat[i] - lo_h) / span_h
        else:
            norm = 1.0
        temp_c = round(float(peak_temp_c) - (1.0 - norm) * spread, 2)
        out.append({
            "hex_id": hx,
            "lat": lat,
            "lng": lng,
            "temp_c": temp_c,
            "norm": round(norm, 4),
            "interiority": interiority[hx],
            "topo_cool_c": round(topo_cool[i], 2),
        })

    # Enforce strict peak anchor: max(temp_c) == round(peak_temp_c, 2)
    target_peak = round(float(peak_temp_c), 2)
    cur_peak = max(float(r["temp_c"]) for r in out)
    if abs(target_peak - cur_peak) > 1e-6:
        shift = target_peak - cur_peak
        for r in out:
            r["temp_c"] = round(float(r["temp_c"]) + shift, 2)

    return out


def compute_core_color_domain(
    hex_temps: list[float],
    *,
    min_span_c: float = _MIN_SPAN_C,
    clip_low_pct: float = 0.05,
) -> Optional[list[float]]:
    """
    Core-aware thermal domain [P5, max] with minimum span enforcement so cities
    with huge rural boundary lobes (e.g. Novaya Moskva) retain vivid urban-core
    contrast instead of compressing into 80% flat mint.
    """
    vals = sorted(float(t) for t in hex_temps if math.isfinite(float(t)))
    if not vals:
        return None
    hi = vals[-1]
    if len(vals) >= 40 and clip_low_pct > 0.0:
        idx = min(len(vals) - 1, max(0, int(len(vals) * clip_low_pct)))
        lo = vals[idx]
    else:
        lo = vals[0]
    if hi - lo < min_span_c:
        mid = (hi + lo) * 0.5
        lo = mid - min_span_c * 0.5
        hi = mid + min_span_c * 0.5
    return [round(lo, 2), round(hi, 2)]
