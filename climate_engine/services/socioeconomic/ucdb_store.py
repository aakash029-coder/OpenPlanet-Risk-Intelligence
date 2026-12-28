"""
climate_engine/services/socioeconomic/ucdb_store.py
───────────────────────────────────────────────────
R2-backed thread-safe singleton loader, search index, and exact percentile engine
for the 11,422 GHS-UCDB R2024A urban centres (`cities_11k.parquet`).
"""
from __future__ import annotations

import logging
import math
import os
import re
import struct
import threading
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

_DEFAULT_R2_URL = "https://pub-f6f5eba8665a48199b74a75c3bb5f290.r2.dev/v1/cities_11k.parquet"
_LOCAL_PARQUET_PATH = Path(__file__).resolve().parents[2] / "data" / "cities_11k.parquet"
_TMP_PARQUET_PATH = Path("/tmp/openplanet_cities_11k.parquet")

KOPPEN_LABELS: Dict[str, str] = {
    "Af": "Tropical Rainforest",
    "Am": "Tropical Monsoon",
    "Aw": "Tropical Savanna",
    "As": "Tropical Savanna (Dry Summer)",
    "BWh": "Hot Desert",
    "BWk": "Cold Desert",
    "BSh": "Hot Semi-Arid",
    "BSk": "Cold Semi-Arid",
    "Csa": "Hot-Summer Mediterranean",
    "Csb": "Warm-Summer Mediterranean",
    "Csc": "Cold-Summer Mediterranean",
    "Cwa": "Monsoon Humid Subtropical",
    "Cwb": "Subtropical Highland",
    "Cwc": "Cold Subtropical Highland",
    "Cfa": "Humid Subtropical",
    "Cfb": "Temperate Oceanic",
    "Cfc": "Subpolar Oceanic",
    "Dsa": "Hot-Summer Continental",
    "Dsb": "Warm-Summer Continental",
    "Dsc": "Subarctic (Dry Summer)",
    "Dsd": "Extremely Cold Subarctic",
    "Dwa": "Monsoon Hot-Summer Continental",
    "Dwb": "Monsoon Warm-Summer Continental",
    "Dwc": "Monsoon Subarctic",
    "Dwd": "Extremely Cold Monsoon Subarctic",
    "Dfa": "Hot-Summer Humid Continental",
    "Dfb": "Warm-Summer Humid Continental",
    "Dfc": "Subarctic",
    "Dfd": "Extremely Cold Subarctic",
    "ET": "Alpine / Polar Tundra",
    "EF": "Ice Cap",
}

LCZ_LABELS: Dict[int, str] = {
    1: "Compact High-Rise",
    2: "Compact Mid-Rise",
    3: "Compact Low-Rise",
    4: "Open High-Rise",
    5: "Open Mid-Rise",
    6: "Open Low-Rise",
    7: "Lightweight Low-Rise",
    8: "Large Low-Rise",
    9: "Sparsely Built",
    10: "Heavy Industry",
    11: "Dense Trees",
    12: "Scattered Trees",
    13: "Bush / Scrub",
    14: "Low Plants",
    15: "Bare Rock / Paved",
    16: "Bare Soil / Sand",
    17: "Water",
}


def _fold_text(text: str) -> str:
    """Unicode NFKD accent-folding, apostrophe-stripping, and lowercase normalization."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(
        ch for ch in decomposed
        if unicodedata.category(ch) != "Mn" and ch not in ("'", "’", "`")
    )
    return " ".join(stripped.lower().strip().split())


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any) -> Optional[int]:
    f = _safe_float(val)
    return int(round(f)) if f is not None else None


_FLOOD_LIST_PATTERN = re.compile(
    r"\b(?:pluvial|riverine|coastal)(?:(?:\s*(?:&|/|,)\s*|\s+and\s+)"
    r"(?:pluvial|riverine|coastal))+\b",
    re.IGNORECASE,
)


def _join_prose(items: List[str]) -> str:
    if len(items) < 2:
        return items[0] if items else ""
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def _format_flood_types(raw: str) -> str:
    parts = [
        part.strip().lower()
        for part in re.split(r"\s*(?:&|/|,|\band\b)\s*", raw, flags=re.IGNORECASE)
        if part.strip()
    ]
    return _join_prose(parts) or raw.lower()


def _format_flood_mentions(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return _FLOOD_LIST_PATTERN.sub(lambda match: _format_flood_types(match.group()), text)


def _koppen_label(code: Optional[str]) -> str:
    if not code:
        return "Unclassified"
    c = str(code).strip()
    return KOPPEN_LABELS.get(c, c)


def _lcz_label(code: Optional[int]) -> str:
    if code is None:
        return "Unclassified"
    if 11 <= code <= 17:
        return LCZ_LABELS.get(code, "Natural / Vegetated Cover")
    return LCZ_LABELS.get(code, f"LCZ {code}")


def _hdi_tier(hdi: Optional[float]) -> Optional[str]:
    if hdi is None:
        return None
    if hdi >= 0.80:
        return "Very High"
    if hdi >= 0.70:
        return "High"
    if hdi >= 0.55:
        return "Medium"
    return "Low"


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _resolve_parquet_path() -> Optional[Path]:
    if _LOCAL_PARQUET_PATH.exists() and _LOCAL_PARQUET_PATH.stat().st_size > 100_000:
        return _LOCAL_PARQUET_PATH
    if _TMP_PARQUET_PATH.exists() and _TMP_PARQUET_PATH.stat().st_size > 100_000:
        return _TMP_PARQUET_PATH

    url = os.getenv("UCDB_PARQUET_URL", _DEFAULT_R2_URL).strip() or _DEFAULT_R2_URL
    tmp_part = Path(f"{_TMP_PARQUET_PATH}.tmp")
    try:
        logger.info("[ucdb_store] Downloading cities_11k.parquet from %s", url)
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            if len(resp.content) < 100_000:
                raise ValueError(f"Downloaded parquet unexpectedly small ({len(resp.content)} bytes)")
            tmp_part.write_bytes(resp.content)
            os.replace(tmp_part, _TMP_PARQUET_PATH)
        return _TMP_PARQUET_PATH
    except Exception as exc:
        logger.warning("[ucdb_store] Could not download cities_11k.parquet (%s); running without UCDB", exc)
        if tmp_part.exists():
            try:
                tmp_part.unlink()
            except OSError:
                pass
        return None


class UcdbStore:
    """In-memory indexed store of all 11,422 GHS-UCDB R2024A urban centres."""

    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self.rows = rows
        self._by_name: Dict[str, List[int]] = {}
        self._by_city_country: Dict[Tuple[str, str], int] = {}

        n = len(rows)
        if n == 0:
            return

        # Precompute exact ranks and percentiles across all rows
        pop_order = sorted(range(n), key=lambda i: rows[i]["pop_2025"], reverse=True)
        for rank_idx, row_idx in enumerate(pop_order, start=1):
            rows[row_idx]["global_pop_rank"] = rank_idx

        by_country: Dict[str, List[int]] = {}
        for idx, r in enumerate(rows):
            ckey = _fold_text(r["country_name"])
            by_country.setdefault(ckey, []).append(idx)

        for _, idxs in by_country.items():
            idxs.sort(key=lambda i: rows[i]["pop_2025"], reverse=True)
            cnt = len(idxs)
            for c_rank, row_idx in enumerate(idxs, start=1):
                rows[row_idx]["country_pop_rank"] = c_rank
                rows[row_idx]["country_city_count"] = cnt

        dens_order = sorted(range(n), key=lambda i: rows[i]["pop_density_per_km2"])
        for pos, row_idx in enumerate(dens_order):
            rows[row_idx]["global_density_percentile"] = min(99.9, round((pos / max(1, n - 1)) * 100.0, 1))

        built_order = sorted(range(n), key=lambda i: rows[i]["built_frac_2025"] or 0.0)
        for pos, row_idx in enumerate(built_order):
            rows[row_idx]["global_built_percentile"] = min(99.9, round((pos / max(1, n - 1)) * 100.0, 1))

        for idx, r in enumerate(rows):
            cf = _fold_text(r["city_name"])
            cntf = _fold_text(r["country_name"])
            r["_city_fold"] = cf
            r["_country_fold"] = cntf
            r["_full_fold"] = f"{cf}, {cntf}" if cntf else cf
            self._by_name.setdefault(cf, []).append(idx)
            if (cf, cntf) not in self._by_city_country:
                self._by_city_country[(cf, cntf)] = idx

    @classmethod
    def load_from_parquet(cls) -> "UcdbStore":
        path = _resolve_parquet_path()
        if path is None:
            return cls([])
        try:
            table = pq.read_table(path)
            cols = {name: table[name].to_pylist() for name in table.schema.names}
            n = table.num_rows
            rows: List[Dict[str, Any]] = []
            for i in range(n):
                city_name = str(cols["city_name"][i] or "").strip()
                country_name = str(cols["country_name"][i] or "").strip()
                pop_2025 = _safe_float(cols["pop_2025"][i]) or 0.0
                area_km2 = _safe_float(cols["area_km2"][i]) or 1.0
                lat = _safe_float(cols["lat"][i])
                lng = _safe_float(cols["lng"][i])
                if not city_name or lat is None or lng is None:
                    continue
                built_frac = _safe_float(cols["built_frac_2025"][i])
                gdp_nom = _safe_float(cols["gdp_latest_nominal_usd"][i])
                gdp_pc_nom = _safe_float(cols["gdp_per_capita_nominal_usd"][i])
                hosp_cnt = _safe_int(cols["hospitals_count_2024"][i])
                hosp_pc = _safe_float(cols["hospitals_per_capita_2025"][i])
                lcz_code = _safe_int(cols["lcz_dominant_2025"][i])
                koppen_code = str(cols["koppen_code"][i] or "").strip() or None
                koppen_245 = str(cols.get("koppen_ssp245_2070", [None] * n)[i] or "").strip() or None
                koppen_585 = str(cols.get("koppen_ssp585_2070", [None] * n)[i] or "").strip() or None
                utci_1970 = _safe_int(cols.get("utci_hot_days_1970", [None] * n)[i])
                utci_1990 = _safe_int(cols.get("utci_hot_days_1990", [None] * n)[i])
                utci_2020 = _safe_int(cols.get("utci_hot_days_2020", [None] * n)[i])
                utci_delta = _safe_int(cols.get("utci_hot_days_delta_50yr", [None] * n)[i])
                water_stress = _safe_float(cols.get("water_stress_score", [None] * n)[i])
                ws_status_col = cols.get("water_stress_status", [None] * n)[i]
                water_stress_status = (
                    str(ws_status_col).strip().lower()
                    if ws_status_col is not None and str(ws_status_col).strip()
                    else ("known" if water_stress is not None else "unknown")
                )
                raw_canopy_warn = cols.get("canopy_water_warning", [None] * n)[i]
                if water_stress is None:
                    canopy_warn: Optional[bool] = None
                elif raw_canopy_warn is not None:
                    canopy_warn = bool(raw_canopy_warn)
                else:
                    canopy_warn = water_stress >= 3.0
                raw_ws_label = cols.get("water_stress_label", [None] * n)[i]
                ws_label_str = str(raw_ws_label or "").strip()
                if water_stress is None or ws_label_str == "No Data" or not ws_label_str:
                    water_stress_label: Optional[str] = "Unknown / No Aqueduct Coverage" if water_stress is None else None
                else:
                    water_stress_label = ws_label_str
                raw_density_flag = cols.get("density_anomaly_flag", [None] * n)[i]
                density_anomaly_flag = bool(raw_density_flag) if raw_density_flag is not None else False
                raw_export_slug = cols.get("export_slug", [None] * n)[i]
                export_slug = str(raw_export_slug or "").strip() or None

                def _opt_str(col_name: str) -> Optional[str]:
                    v = cols.get(col_name, [None] * n)[i]
                    s = str(v or "").strip()
                    return s or None

                raw_rx1day = _safe_float(cols.get("rx1day_mm", [None] * n)[i])
                raw_riv_score = _safe_float(cols.get("riverine_flood_risk_score", [None] * n)[i])
                raw_mit_primary = _opt_str("mitigation_primary_action")
                raw_mit_reason = _opt_str("mitigation_reason")
                if water_stress is None and raw_mit_reason and "1.5/5" in raw_mit_reason:
                    raw_mit_reason = re.sub(
                        r"\b(?:while|and|with)\s+(?:baseline\s+)?(?:manageable\s+)?water stress\s+(?:is\s+(?:manageable\s+)?)?\(?\s*1\.5/5\s*\)?",
                        "— Aqueduct 4.0 water-stress coverage is unavailable for this area",
                        raw_mit_reason,
                        flags=re.IGNORECASE,
                    ).replace("(1.5/5)", "").replace("1.5/5", "unavailable").strip()
                elif water_stress is not None and water_stress >= 4.0 and raw_mit_reason:
                    raw_mit_reason = re.sub(
                        r"\b(water stress is)\s+high\s*(\()",
                        r"\1 extremely high \2",
                        raw_mit_reason,
                        flags=re.IGNORECASE,
                    )
                # Guardrail: low 1-day extreme rainfall (Rx1day < 50 mm) must never route to
                # Sponge-City / pluvial stormwater drainage or conflate basin flood with Rx1day.
                if raw_rx1day is not None and raw_rx1day < 50.0:
                    rx_int = round(raw_rx1day)
                    p_low = (raw_mit_primary or "").lower()
                    r_low = (raw_mit_reason or "").lower()
                    if any(tok in p_low for tok in ("sponge", "permeable", "drainage", "stormwater")):
                        raw_mit_primary = "Urban Shade Trees & Reflective Cool Surfaces"
                    if any(tok in r_low for tok in ("sponge", "pluvial", "bioswale", "stormwater")) or (
                        "riverine" in r_low and "rx1day" in r_low
                    ):
                        if raw_riv_score is not None and raw_riv_score >= 2.5:
                            raw_mit_reason = (
                                f"Elevated riverine basin flood index (Aqueduct 4.0); "
                                f"local 1-day rainfall is low (Rx1day {rx_int} mm), so shade trees "
                                f"and reflective cool surfaces are prioritized over stormwater drainage."
                            )
                        else:
                            raw_mit_reason = (
                                f"Local 1-day extreme rainfall is low (Rx1day {rx_int} mm); "
                                f"urban shade trees and reflective cool surfaces are prioritized for heat mitigation."
                            )

                rows.append({
                    "ucdb_id": int(cols["ucdb_id"][i]),
                    "city_name": city_name,
                    "country_name": country_name,
                    "iso3": str(cols["iso3"][i] or "").strip().upper(),
                    "pop_2025": pop_2025,
                    "area_km2": area_km2,
                    "pop_density_per_km2": pop_2025 / max(area_km2, 0.1),
                    "lat": lat,
                    "lng": lng,
                    "built_frac_2025": built_frac,
                    "building_height_avg_m": _safe_float(cols["building_height_avg_m"][i]),
                    "lcz_code": lcz_code,
                    "koppen_code": koppen_code,
                    "koppen_ssp245_2070": koppen_245,
                    "koppen_ssp585_2070": koppen_585,
                    "utci_hot_days_1970": utci_1970,
                    "utci_hot_days_1990": utci_1990,
                    "utci_hot_days_2020": utci_2020,
                    "utci_hot_days_delta_50yr": utci_delta,
                    "hdi_2020": _safe_float(cols["hdi_2020"][i]),
                    "life_expectancy_2020": _safe_float(cols["life_expectancy_2020"][i]),
                    "hospitals_count": hosp_cnt,
                    "hospitals_per_100k": round(hosp_pc * 100_000.0, 2) if hosp_pc is not None else None,
                    "gdp_nominal_usd": gdp_nom if (gdp_nom is not None and gdp_nom > 0) else None,
                    "gdp_per_capita_usd": gdp_pc_nom if (gdp_pc_nom is not None and gdp_pc_nom > 0) else None,
                    "gdp_year": _safe_int(cols["wb_nom_year"][i]),
                    "current_tree_canopy_pct": _safe_float(cols.get("current_tree_canopy_pct", [None] * n)[i]),
                    "current_surface_albedo": _safe_float(cols.get("current_surface_albedo", [None] * n)[i]),
                    "water_stress_score": water_stress,
                    "water_stress_status": water_stress_status,
                    "water_stress_label": water_stress_label,
                    "density_anomaly_flag": density_anomaly_flag,
                    "export_slug": export_slug,
                    "water_depletion_score": _safe_float(cols.get("water_depletion_score", [None] * n)[i]),
                    "drought_risk_score": _safe_float(cols.get("drought_risk_score", [None] * n)[i]),
                    "riverine_flood_risk_score": _safe_float(cols.get("riverine_flood_risk_score", [None] * n)[i]),
                    "coastal_flood_risk_score": _safe_float(cols.get("coastal_flood_risk_score", [None] * n)[i]),
                    "pluvial_flood_risk_score": _safe_float(cols.get("pluvial_flood_risk_score", [None] * n)[i]),
                    "overall_water_risk_score": _safe_float(cols.get("overall_water_risk_score", [None] * n)[i]),
                    "rx1day_mm": _safe_float(cols.get("rx1day_mm", [None] * n)[i]),
                    "dominant_flood_type": _opt_str("dominant_flood_type"),
                    "mitigation_primary_action": raw_mit_primary,
                    "mitigation_secondary_action": _opt_str("mitigation_secondary_action"),
                    "mitigation_priority": _opt_str("mitigation_priority"),
                    "mitigation_reason": raw_mit_reason,
                    "max_feasible_canopy_increase_pct": _safe_float(cols.get("max_feasible_canopy_increase_pct", [None] * n)[i]),
                    "canopy_water_warning": canopy_warn,
                    "paintable_roof_fraction_cap": _safe_float(cols.get("paintable_roof_fraction_cap", [None] * n)[i]),
                })
            logger.info("[ucdb_store] Loaded %d GHS-UCDB R2024A urban centres from %s", len(rows), path)
            return cls(rows)
        except Exception as exc:
            logger.error("[ucdb_store] Failed loading parquet (%s): %s", path, exc)
            return cls([])

    def lookup_by_name(self, city_name: str, country_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self.rows:
            return None
        cf = _fold_text(city_name)
        if not cf:
            return None
        if country_name:
            cntf = _fold_text(country_name)
            idx = self._by_city_country.get((cf, cntf))
            if idx is not None:
                return self.rows[idx]
        idxs = self._by_name.get(cf)
        if idxs:
            best_idx = max(idxs, key=lambda i: self.rows[i]["pop_2025"])
            return self.rows[best_idx]
        return None

    def lookup_by_coords(self, lat: float, lng: float, max_km: float = 35.0) -> Optional[Dict[str, Any]]:
        if not self.rows:
            return None
        # Expand pre-filter box up to max megacity footprint cap (60 km) so queries
        # inside large agglomerations (e.g. Dhaka 6,611 km²) never get pruned before
        # haversine extent matching.
        search_km = max(max_km, 60.0)
        deg_lat = search_km / 111.0
        cos_lat = max(0.15, abs(math.cos(math.radians(lat))))
        deg_lng = search_km / (111.0 * cos_lat)
        within_extent: List[Tuple[float, Dict[str, Any]]] = []
        best_row: Optional[Dict[str, Any]] = None
        best_dist = max_km + 1.0
        for r in self.rows:
            if abs(r["lat"] - lat) > deg_lat or abs(r["lng"] - lng) > deg_lng:
                continue
            d = _haversine_km(lat, lng, r["lat"], r["lng"])
            area_km2 = float(r.get("area_km2") or 0.0)
            r_equiv_km = math.sqrt(max(0.0, area_km2) / math.pi)
            footprint_radius_km = max(25.0, min(60.0, r_equiv_km * 1.25))
            if d <= footprint_radius_km:
                within_extent.append((d, r))
            if d <= max_km and d < best_dist:
                best_dist = d
                best_row = r
        if within_extent:
            return max(within_extent, key=lambda item: (item[1]["pop_2025"], -item[0]))[1]
        return best_row

    def search_cities(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        if not self.rows:
            return []
        q = _fold_text(query)
        if not q:
            return []
        lim = max(1, min(50, int(limit)))
        matches: List[Tuple[int, float, Dict[str, Any]]] = []
        for r in self.rows:
            if r["pop_2025"] <= 0 or r["gdp_nominal_usd"] is None or r["gdp_nominal_usd"] <= 0:
                continue
            cf = r["_city_fold"]
            ff = r["_full_fold"]
            if cf == q or ff == q:
                tier = 0
            elif cf.startswith(q) or ff.startswith(q):
                tier = 1
            elif q in ff:
                tier = 2
            else:
                continue
            matches.append((tier, -r["pop_2025"], r))

        matches.sort(key=lambda item: (item[0], item[1]))
        out: List[Dict[str, Any]] = []
        for _, _, r in matches[:lim]:
            out.append({
                "ucdb_id": r["ucdb_id"],
                "name": f"{r['city_name']}, {r['country_name']}",
                "city_name": r["city_name"],
                "country_name": r["country_name"],
                "iso3": r["iso3"],
                "lat": round(r["lat"], 5),
                "lng": round(r["lng"], 5),
                "pop_2025": round(r["pop_2025"]),
                "has_nominal_gdp": r["gdp_nominal_usd"] is not None,
            })
        return out

    @staticmethod
    def build_urban_profile(r: Dict[str, Any]) -> Dict[str, Any]:
        built_frac = r.get("built_frac_2025")
        b_height = r.get("building_height_avg_m")
        lcz_code_val = r.get("lcz_code")
        if b_height is not None and b_height >= 15.0 and lcz_code_val in (11, 12, 13, 14):
            lcz_label = "Compact High-Rise"
        else:
            lcz_label = _lcz_label(lcz_code_val)
        return {
            "ucdb_id": r["ucdb_id"],
            "city_name": r["city_name"],
            "country_name": r["country_name"],
            "iso3": r["iso3"],
            "pop_2025": round(r["pop_2025"]),
            "area_km2": round(r["area_km2"], 1),
            "pop_density_per_km2": round(r["pop_density_per_km2"]),
            "global_pop_rank": r["global_pop_rank"],
            "country_pop_rank": r["country_pop_rank"],
            "country_city_count": r["country_city_count"],
            "global_density_percentile": r["global_density_percentile"],
            "built_pct": round(built_frac * 100.0, 1) if built_frac is not None else None,
            "global_built_percentile": r["global_built_percentile"],
            "building_height_avg_m": (
                round(r["building_height_avg_m"], 1)
                if r.get("building_height_avg_m") is not None
                else None
            ),
            "lcz_code": lcz_code_val,
            "lcz_label": lcz_label,
            "koppen_code": r.get("koppen_code"),
            "koppen_label": _koppen_label(r.get("koppen_code")),
            "koppen_ssp245_2070": r.get("koppen_ssp245_2070"),
            "koppen_ssp245_2070_label": _koppen_label(r.get("koppen_ssp245_2070")) if r.get("koppen_ssp245_2070") else None,
            "koppen_ssp585_2070": r.get("koppen_ssp585_2070"),
            "koppen_ssp585_2070_label": _koppen_label(r.get("koppen_ssp585_2070")) if r.get("koppen_ssp585_2070") else None,
            "utci_hot_days_1970": r.get("utci_hot_days_1970"),
            "utci_hot_days_1990": r.get("utci_hot_days_1990"),
            "utci_hot_days_2020": r.get("utci_hot_days_2020"),
            "utci_hot_days_delta_50yr": r.get("utci_hot_days_delta_50yr"),
            "gdp_nominal_usd": round(r["gdp_nominal_usd"]) if r.get("gdp_nominal_usd") is not None else None,
            "gdp_per_capita_usd": round(r["gdp_per_capita_usd"]) if r.get("gdp_per_capita_usd") is not None else None,
            "gdp_year": r.get("gdp_year"),
            "hdi_2020": round(r["hdi_2020"], 3) if r.get("hdi_2020") is not None else None,
            "hdi_tier": _hdi_tier(r.get("hdi_2020")),
            "life_expectancy_2020": (
                round(r["life_expectancy_2020"], 1)
                if r.get("life_expectancy_2020") is not None
                else None
            ),
            "hospitals_count": r.get("hospitals_count"),
            "hospitals_per_100k": r.get("hospitals_per_100k"),
            "current_tree_canopy_pct": r.get("current_tree_canopy_pct"),
            "current_surface_albedo": r.get("current_surface_albedo"),
            "water_stress_score": r.get("water_stress_score"),
            "water_stress_status": r.get("water_stress_status") or ("known" if r.get("water_stress_score") is not None else "unknown"),
            "water_stress_label": r.get("water_stress_label"),
            "density_anomaly_flag": bool(r.get("density_anomaly_flag", False)),
            "export_slug": r.get("export_slug"),
            "water_depletion_score": r.get("water_depletion_score"),
            "drought_risk_score": r.get("drought_risk_score"),
            "riverine_flood_risk_score": r.get("riverine_flood_risk_score"),
            "coastal_flood_risk_score": r.get("coastal_flood_risk_score"),
            "pluvial_flood_risk_score": r.get("pluvial_flood_risk_score"),
            "overall_water_risk_score": r.get("overall_water_risk_score"),
            "rx1day_mm": r.get("rx1day_mm"),
            "dominant_flood_type": r.get("dominant_flood_type"),
            "mitigation_primary_action": r.get("mitigation_primary_action"),
            "mitigation_secondary_action": r.get("mitigation_secondary_action"),
            "mitigation_priority": r.get("mitigation_priority"),
            "mitigation_reason": _format_flood_mentions(r.get("mitigation_reason")),
            "max_feasible_canopy_increase_pct": r.get("max_feasible_canopy_increase_pct"),
            "canopy_water_warning": r.get("canopy_water_warning"),
            "paintable_roof_fraction_cap": r.get("paintable_roof_fraction_cap"),
            "source": "GHS-UCDB R2024A (EC JRC) + World Bank WDI Nominal USD",
        }


_LOCK = threading.Lock()
_STORE: Optional[UcdbStore] = None


def get_ucdb_store() -> UcdbStore:
    global _STORE
    if _STORE is not None:
        return _STORE
    with _LOCK:
        if _STORE is None:
            _STORE = UcdbStore.load_from_parquet()
    return _STORE


# ── Offline EC JRC GHS-UCDB R2024A Polygon Store (zero-dependency WKB) ────────

_LOCAL_POLYGONS_PATH = Path(__file__).resolve().parents[2] / "data" / "ucdb_polygons.parquet"


def decode_wkb_geojson(wkb: bytes) -> Dict[str, Any]:
    """Zero-dependency pure-Python 2D WKB decoder for Polygon (3) and MultiPolygon (6)."""
    if not wkb or len(wkb) < 9:
        raise ValueError("Invalid WKB buffer")
    mv = memoryview(wkb)

    def _read_ring(pos: int, endian: str) -> Tuple[List[List[float]], int]:
        (n_pts,) = struct.unpack_from(endian + "I", mv, pos)
        pos += 4
        coords = struct.unpack_from(endian + ("d" * (n_pts * 2)), mv, pos)
        pos += n_pts * 16
        ring = [[coords[i], coords[i + 1]] for i in range(0, len(coords), 2)]
        return ring, pos

    def _read_geom(pos: int) -> Tuple[Dict[str, Any], int]:
        endian = "<" if mv[pos] == 1 else ">"
        pos += 1
        (gtype,) = struct.unpack_from(endian + "I", mv, pos)
        pos += 4
        # Strip ISO Z/M/SRID flags if present
        has_srid = bool(gtype & 0x20000000)
        if has_srid:
            pos += 4
        base_type = (gtype & 0xFF) if gtype > 100 else gtype
        if base_type == 3:  # Polygon
            (n_rings,) = struct.unpack_from(endian + "I", mv, pos)
            pos += 4
            rings: List[List[List[float]]] = []
            for _ in range(n_rings):
                ring, pos = _read_ring(pos, endian)
                rings.append(ring)
            return {"type": "Polygon", "coordinates": rings}, pos
        if base_type == 6:  # MultiPolygon
            (n_polys,) = struct.unpack_from(endian + "I", mv, pos)
            pos += 4
            polys: List[List[List[List[float]]]] = []
            for _ in range(n_polys):
                sub, pos = _read_geom(pos)
                if sub["type"] == "Polygon":
                    polys.append(sub["coordinates"])
            return {"type": "MultiPolygon", "coordinates": polys}, pos
        raise ValueError(f"Unsupported WKB geometry type: {gtype}")

    geom, _ = _read_geom(0)
    return geom


class UcdbPolygonStore:
    """Lazy-loaded O(1) ID + bbox lookup over `climate_engine/data/ucdb_polygons.parquet`."""

    def __init__(self, rows_by_id: Dict[int, Dict[str, Any]]) -> None:
        self._by_id = rows_by_id
        self._bboxes: List[Tuple[int, float, float, float, float, float]] = [
            (uid, r["min_lng"], r["min_lat"], r["max_lng"], r["max_lat"], r["area_km2"])
            for uid, r in rows_by_id.items()
        ]

    @classmethod
    def load_from_parquet(cls, path: Path = _LOCAL_POLYGONS_PATH) -> "UcdbPolygonStore":
        if not path.exists():
            logger.warning("[ucdb_polygons] Parquet not found at %s", path)
            return cls({})
        tbl = pq.read_table(path)
        cols = {name: tbl.column(name).to_pylist() for name in tbl.column_names}
        n = tbl.num_rows
        by_id: Dict[int, Dict[str, Any]] = {}
        for i in range(n):
            uid = int(cols["id_uc_g0"][i])
            by_id[uid] = {
                "id_uc_g0": uid,
                "geom_wkb": cols["geom_wkb"][i],
                "min_lng": float(cols["min_lng"][i]),
                "min_lat": float(cols["min_lat"][i]),
                "max_lng": float(cols["max_lng"][i]),
                "max_lat": float(cols["max_lat"][i]),
                "area_km2": float(cols["area_km2"][i] or 0.0),
                "alt_names": cols["alt_names"][i] or "",
                "income_group": cols["income_group"][i] or "",
                "sdg_region": cols["sdg_region"][i] or "",
                "is_capital": bool(cols["is_capital"][i]),
                "plausibility": cols["plausibility"][i] or "",
                "year_of_birth": cols["year_of_birth"][i],
            }
        logger.info("[ucdb_polygons] Loaded %d GHS-UCDB R2024A polygons from %s", len(by_id), path)
        return cls(by_id)

    def _materialize(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id_uc_g0": raw["id_uc_g0"],
            "geojson": decode_wkb_geojson(raw["geom_wkb"]),
            "bounds": [raw["min_lng"], raw["min_lat"], raw["max_lng"], raw["max_lat"]],
            "area_km2": raw["area_km2"],
            "alt_names": raw["alt_names"],
            "income_group": raw["income_group"],
            "sdg_region": raw["sdg_region"],
            "is_capital": raw["is_capital"],
            "plausibility": raw["plausibility"],
            "year_of_birth": raw["year_of_birth"],
        }

    def get_by_id(self, id_uc_g0: int | str) -> Optional[Dict[str, Any]]:
        try:
            uid = int(round(float(id_uc_g0)))
        except Exception:
            return None
        raw = self._by_id.get(uid)
        return self._materialize(raw) if raw is not None else None

    def get_by_coords(self, lat: float, lng: float, max_km: float = 25.0) -> Optional[Dict[str, Any]]:
        # Fast bbox containment check (preferring largest overlapping urban centre)
        containing: List[Tuple[float, int]] = []
        for uid, x0, y0, x1, y1, area in self._bboxes:
            if x0 <= lng <= x1 and y0 <= lat <= y1:
                containing.append((area, uid))
        if containing:
            containing.sort(reverse=True)
            return self.get_by_id(containing[0][1])

        # Fallback: nearest polygon bbox center within max_km
        cos_lat = max(0.15, math.cos(math.radians(lat)))
        best_uid: Optional[int] = None
        best_km = max_km
        for uid, x0, y0, x1, y1, _area in self._bboxes:
            cy = 0.5 * (y0 + y1)
            cx = 0.5 * (x0 + x1)
            if abs(cy - lat) > 0.4 or abs(cx - lng) > 0.5:
                continue
            d_km = math.hypot(cy - lat, (cx - lng) * cos_lat) * 111.0
            if d_km <= best_km:
                best_km = d_km
                best_uid = uid
        return self.get_by_id(best_uid) if best_uid is not None else None


_POLY_LOCK = threading.Lock()
_POLY_STORE: Optional[UcdbPolygonStore] = None


def get_ucdb_polygon_store() -> UcdbPolygonStore:
    global _POLY_STORE
    if _POLY_STORE is not None:
        return _POLY_STORE
    with _POLY_LOCK:
        if _POLY_STORE is None:
            _POLY_STORE = UcdbPolygonStore.load_from_parquet()
    return _POLY_STORE


def get_ucdb_polygon(
    city_name: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    id_uc_g0: Optional[int | str] = None,
) -> Optional[Dict[str, Any]]:
    """Fast lazy-loaded (<1 ms) lookup of official GHS-UCDB R2024A urban-centre boundary."""
    pstore = get_ucdb_polygon_store()
    if not pstore._by_id:
        return None
    if id_uc_g0 is not None:
        hit = pstore.get_by_id(id_uc_g0)
        if hit is not None:
            return hit

    has_coords = (
        lat is not None
        and lng is not None
        and (abs(float(lat)) >= 0.001 or abs(float(lng)) >= 0.001)
    )
    if has_coords:
        # Resolve megacity-aware ucdb_id via cities_11k.parquet first (O(1) dict hit)
        try:
            row = get_ucdb_store().lookup_by_coords(float(lat), float(lng))
            if row and row.get("ucdb_id") is not None:
                hit = pstore.get_by_id(row["ucdb_id"])
                if hit is not None:
                    return hit
        except Exception:
            pass
        hit = pstore.get_by_coords(float(lat), float(lng))
        if hit is not None:
            return hit

    if city_name:
        try:
            row = get_ucdb_store().lookup(city_name)
            if row and row.get("ucdb_id") is not None:
                return pstore.get_by_id(row["ucdb_id"])
        except Exception:
            pass
    return None
