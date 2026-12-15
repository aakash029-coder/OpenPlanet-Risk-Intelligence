#!/usr/bin/env python3
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

CITIES = [
    ("Singapore, Singapore", 1.3521, 103.8198, "A_TROPICAL"),
    ("Mumbai, India", 19.0760, 72.8777, "A_TROPICAL"),
    ("Kolkata, India", 22.5726, 88.3639, "A_TROPICAL"),
    ("Dhaka, Bangladesh", 23.8103, 90.4125, "A_TROPICAL"),
    ("Bangkok, Thailand", 13.7563, 100.5018, "A_TROPICAL"),
    ("Jakarta, Indonesia", -6.2088, 106.8456, "A_TROPICAL"),
    ("Manila, Philippines", 14.5995, 120.9842, "A_TROPICAL"),
    ("Ho Chi Minh City, Vietnam", 10.8231, 106.6297, "A_TROPICAL"),
    ("Kuala Lumpur, Malaysia", 3.1390, 101.6869, "A_TROPICAL"),
    ("Lagos, Nigeria", 6.5244, 3.3792, "A_TROPICAL"),
    ("Kinshasa, DR Congo", -4.4419, 15.2663, "A_TROPICAL"),
    ("Manaus, Brazil", -3.1190, -60.0217, "A_TROPICAL"),
    ("Belem, Brazil", -1.4558, -48.4902, "A_TROPICAL"),
    ("Miami, USA", 25.7617, -80.1918, "A_TROPICAL"),
    ("Panama City, Panama", 8.9824, -79.5199, "A_TROPICAL"),
    ("Chennai, India", 13.0827, 80.2707, "A_TROPICAL"),
    ("Colombo, Sri Lanka", 6.9271, 79.8612, "A_TROPICAL"),
    ("Dar es Salaam, Tanzania", -6.7924, 39.2083, "A_TROPICAL"),
    ("Recife, Brazil", -8.0476, -34.8770, "A_TROPICAL"),
    ("Abidjan, Ivory Coast", 5.3600, -4.0083, "A_TROPICAL"),
    ("New Delhi, India", 28.6139, 77.2090, "B_ARID"),
    ("Cairo, Egypt", 30.0444, 31.2357, "B_ARID"),
    ("Riyadh, Saudi Arabia", 24.7136, 46.6753, "B_ARID"),
    ("Dubai, UAE", 25.2048, 55.2708, "B_ARID"),
    ("Doha, Qatar", 25.2854, 51.5310, "B_ARID"),
    ("Kuwait City, Kuwait", 29.3759, 47.9774, "B_ARID"),
    ("Baghdad, Iraq", 33.3152, 44.3661, "B_ARID"),
    ("Karachi, Pakistan", 24.8607, 67.0011, "B_ARID"),
    ("Phoenix, USA", 33.4484, -112.0740, "B_ARID"),
    ("Las Vegas, USA", 36.1699, -115.1398, "B_ARID"),
    ("Khartoum, Sudan", 15.5007, 32.5599, "B_ARID"),
    ("Muscat, Oman", 23.5880, 58.3829, "B_ARID"),
    ("Ahmedabad, India", 23.0225, 72.5714, "B_ARID"),
    ("Jaipur, India", 26.9124, 75.7873, "B_ARID"),
    ("Tehran, Iran", 35.6892, 51.3890, "B_ARID"),
    ("Tashkent, Uzbekistan", 41.2995, 69.2401, "B_ARID"),
    ("Lima, Peru", -12.0464, -77.0428, "B_ARID"),
    ("Antofagasta, Chile", -23.6509, -70.3975, "B_ARID"),
    ("Windhoek, Namibia", -22.5609, 17.0658, "B_ARID"),
    ("Alice Springs, Australia", -23.6980, 133.8807, "B_ARID"),
    ("Tokyo, Japan", 35.6762, 139.6503, "C_TEMPERATE"),
    ("Paris, France", 48.8566, 2.3522, "C_TEMPERATE"),
    ("London, UK", 51.5074, -0.1278, "C_TEMPERATE"),
    ("Dublin, Ireland", 53.3498, -6.2603, "C_TEMPERATE"),
    ("Sydney, Australia", -33.8688, 151.2093, "C_TEMPERATE"),
    ("Melbourne, Australia", -37.8136, 144.9631, "C_TEMPERATE"),
    ("Auckland, New Zealand", -36.8485, 174.7633, "C_TEMPERATE"),
    ("Rome, Italy", 41.9028, 12.4964, "C_TEMPERATE"),
    ("Athens, Greece", 37.9838, 23.7275, "C_TEMPERATE"),
    ("Madrid, Spain", 40.4168, -3.7038, "C_TEMPERATE"),
    ("Lisbon, Portugal", 38.7223, -9.1393, "C_TEMPERATE"),
    ("Istanbul, Turkey", 41.0082, 28.9784, "C_TEMPERATE"),
    ("Shanghai, China", 31.2304, 121.4737, "C_TEMPERATE"),
    ("Hong Kong, China", 22.3193, 114.1694, "C_TEMPERATE"),
    ("Seoul, South Korea", 37.5665, 126.9780, "C_TEMPERATE"),
    ("Los Angeles, USA", 34.0522, -118.2437, "C_TEMPERATE"),
    ("San Francisco, USA", 37.7749, -122.4194, "C_TEMPERATE"),
    ("Cape Town, South Africa", -33.9249, 18.4241, "C_TEMPERATE"),
    ("Buenos Aires, Argentina", -34.6037, -58.3816, "C_TEMPERATE"),
    ("Sao Paulo, Brazil", -23.5505, -46.6333, "C_TEMPERATE"),
    ("New York, USA", 40.7128, -74.0060, "D_CONTINENTAL"),
    ("Chicago, USA", 41.8781, -87.6298, "D_CONTINENTAL"),
    ("Toronto, Canada", 43.6532, -79.3832, "D_CONTINENTAL"),
    ("Montreal, Canada", 45.5017, -73.5673, "D_CONTINENTAL"),
    ("Moscow, Russia", 55.7558, 37.6173, "D_CONTINENTAL"),
    ("Berlin, Germany", 52.5200, 13.4050, "D_CONTINENTAL"),
    ("Warsaw, Poland", 52.2297, 21.0122, "D_CONTINENTAL"),
    ("Stockholm, Sweden", 59.3293, 18.0686, "D_CONTINENTAL"),
    ("Helsinki, Finland", 60.1699, 24.9384, "D_CONTINENTAL"),
    ("Oslo, Norway", 59.9139, 10.7522, "D_CONTINENTAL"),
    ("Beijing, China", 39.9042, 116.4074, "D_CONTINENTAL"),
    ("Sapporo, Japan", 43.0618, 141.3545, "D_CONTINENTAL"),
    ("Almaty, Kazakhstan", 43.2220, 76.8512, "D_CONTINENTAL"),
    ("Ulaanbaatar, Mongolia", 47.8864, 106.9057, "D_CONTINENTAL"),
    ("Yakutsk, Russia", 62.0355, 129.6755, "D_CONTINENTAL"),
    ("Reykjavik, Iceland", 64.1466, -21.9426, "E_POLAR"),
    ("Nuuk, Greenland", 64.1814, -51.7216, "E_POLAR"),
    ("Tromso, Norway", 69.6492, 18.9553, "E_POLAR"),
    ("Utqiagvik, USA", 71.2906, -156.7886, "E_POLAR"),
    ("Longyearbyen, Norway", 78.2232, 15.6267, "E_POLAR"),
    ("Ushuaia, Argentina", -54.8019, -68.3030, "E_POLAR"),
    ("Anchorage, USA", 61.2181, -149.9003, "E_POLAR"),
    ("La Paz, Bolivia", -16.4897, -68.1193, "E_HIGH_ALT"),
    ("Quito, Ecuador", -0.1807, -78.4678, "E_HIGH_ALT"),
    ("Bogota, Colombia", 4.7110, -74.0721, "E_HIGH_ALT"),
    ("Lhasa, China", 29.6500, 91.1000, "E_HIGH_ALT"),
    ("Addis Ababa, Ethiopia", 9.0320, 38.7469, "E_HIGH_ALT"),
    ("Jodhpur, India", 26.2389, 73.0243, "F_EDGE"),
    ("Surat, India", 21.1702, 72.8311, "F_EDGE"),
    ("Pune, India", 18.5204, 73.8567, "F_EDGE"),
    ("Varanasi, India", 25.3176, 82.9739, "F_EDGE"),
    ("Leh, India", 34.1526, 77.5771, "E_HIGH_ALT"),
    ("Timbuktu, Mali", 16.7666, -3.0026, "F_EDGE"),
    ("Male, Maldives", 4.1755, 73.5093, "F_EDGE"),
    ("Honolulu, USA", 21.3069, -157.8583, "F_EDGE"),
    ("Cusco, Peru", -13.5319, -71.9675, "E_HIGH_ALT"),
    ("Oaxaca, Mexico", 17.0732, -96.7266, "F_EDGE"),
    ("Bergen, Norway", 60.3913, 5.3221, "F_EDGE"),
    ("Hobart, Australia", -42.8821, 147.3272, "F_EDGE"),
    ("Ponta Delgada, Portugal", 37.7412, -25.6756, "F_EDGE"),
]

SSP85_SUBSET = {
    "Singapore, Singapore", "Mumbai, India", "New Delhi, India", "Dubai, UAE",
    "Phoenix, USA", "Lima, Peru", "Tokyo, Japan", "Paris, France",
    "Dublin, Ireland", "Sydney, Australia", "Cape Town, South Africa",
    "New York, USA", "Moscow, Russia", "Reykjavik, Iceland", "Nuuk, Greenland",
    "La Paz, Bolivia", "Quito, Ecuador", "Leh, India", "Male, Maldives", "Timbuktu, Mali",
}


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def parse_num(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return None if (math.isnan(val) or math.isinf(val)) else float(val)
    s = str(val).strip().replace(",", "").replace("$", "")
    mult = 1.0
    if s.endswith("T"):
        mult, s = 1e12, s[:-1]
    elif s.endswith("B"):
        mult, s = 1e9, s[:-1]
    elif s.endswith("M"):
        mult, s = 1e6, s[:-1]
    elif s.endswith("K"):
        mult, s = 1e3, s[:-1]
    try:
        f = float(s) * mult
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def http_post(url, payload, timeout=50, retries=2):
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            if e.code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return e.code, {"error": body[:300]}
        except Exception as e:
            return 0, {"error": str(e)}
    return 0, {"error": "exhausted"}


def call_city(url, name, lat, lng, year="2050", ssp="SSP2-4.5", timeout=50):
    return http_post(url, {
        "city": name, "lat": lat, "lng": lng,
        "ssp": ssp, "year": str(year), "canopy": 0, "coolRoof": 0,
    }, timeout=timeout)


def audit_payload(name, lat, lng, cohort, d):
    issues = []
    metrics = d.get("metrics") or {}
    audit = d.get("auditTrail") or {}
    mort = audit.get("mortality") or {}
    econ = audit.get("economics") or {}
    mort_vars = mort.get("variables") or {}
    econ_vars = econ.get("variables") or {}
    ci = d.get("climateIntelligence") or {}
    eras = d.get("historicalEras") or {}
    md = d.get("metadata") or {}
    loc = d.get("resolvedLocation") or {}
    hexes = d.get("hexGrid") or []

    txx = parse_num(metrics.get("peak_txx")) or parse_num(metrics.get("temp")) or parse_num(econ_vars.get("TXx"))
    tx5d = parse_num(metrics.get("tx5d")) or parse_num(econ_vars.get("Tx5d"))
    tx5d_base = parse_num(metrics.get("tx5d_baseline"))
    t_mean = parse_num(econ_vars.get("T_mean"))
    wbt = parse_num(metrics.get("wbt"))
    hw = parse_num(mort_vars.get("HW")) or parse_num(metrics.get("heatwave"))
    deaths = parse_num(metrics.get("deaths"))
    mort_result = parse_num(mort.get("result"))
    econ_loss = parse_num(econ.get("result")) or parse_num(metrics.get("loss"))
    pop = parse_num(mort_vars.get("Pop"))
    gdp = parse_num(econ_vars.get("GDP"))
    elev = parse_num(loc.get("elevation"))
    koppen = ci.get("koppen_class")
    cov = md.get("coverage_method")
    uhi = parse_num(metrics.get("uhi")) or parse_num(metrics.get("surface_uhi")) or parse_num(metrics.get("uhi_intensity_c"))
    peak_season = str(metrics.get("peak_heat_season") or ci.get("peak_heat_season") or "")

    meta = {
        "koppen": koppen, "elev": elev, "cov": cov,
        "txx": txx, "tx5d": tx5d, "t_mean": t_mean, "wbt": wbt, "hw": hw,
        "uhi": uhi, "peak_season": peak_season or None,
        "deaths": deaths, "econ_loss": econ_loss, "pop": pop, "gdp": gdp,
        "hex_count": len(hexes),
    }

    # 1. Core presence
    for label, val in [("TXx", txx), ("Tx5d", tx5d), ("deaths", deaths), ("econ_loss", econ_loss)]:
        if val is None:
            issues.append(f"MISSING_{label.upper()}")

    # 2. Thermal physics
    if txx is not None and tx5d is not None and txx < tx5d - 0.15:
        issues.append(f"THERMAL_INVERSION(TXx={txx:.1f}<Tx5d={tx5d:.1f})")
    if tx5d is not None and t_mean is not None and tx5d <= t_mean:
        issues.append(f"THERMAL_INVERSION(Tx5d={tx5d:.1f}<=Tmean={t_mean:.1f})")
    if wbt is not None and txx is not None and wbt > txx + 0.5:
        issues.append(f"WETBULB_GT_TXX(WB={wbt:.1f}>TXx={txx:.1f})")
    if tx5d is not None and tx5d_base is not None and tx5d < tx5d_base - 0.2:
        issues.append(f"FUTURE_COOLER_THAN_BASE(Tx5d={tx5d:.1f}<base={tx5d_base:.1f})")
    if cohort == "E_HIGH_ALT" and txx is not None and txx > 33.5:
        issues.append(f"HIGH_ALT_TOO_HOT(TXx={txx:.1f},elev={elev})")
    if cohort == "E_POLAR":
        if txx is not None and txx > 30.0:
            issues.append(f"POLAR_TOO_HOT(TXx={txx:.1f})")
        if deaths is not None and deaths > 500:
            issues.append(f"POLAR_EXCESS_DEATHS({deaths:.0f})")
    if lat <= -15.0:
        if not peak_season:
            issues.append("SOUTH_HEMI_MISSING_SEASON")
        elif any(tok in peak_season for tok in ("JJA", "Jun", "Jul", "Aug")):
            issues.append(f"SOUTH_HEMI_WRONG_SEASON({peak_season})")
    if uhi is None:
        issues.append("MISSING_UHI")
    elif uhi < 0.0 or uhi > 7.0:
        issues.append(f"UHI_UNREALISTIC({uhi:+.1f}C)")

    # 3. Spatial & H3 checks
    if len(hexes) < 5:
        issues.append(f"HEX_TOO_FEW({len(hexes)})")
    else:
        r_lat = parse_num(loc.get("lat")) or lat
        r_lng = parse_num(loc.get("lng")) or lng
        dists, temps = [], []
        for h in hexes:
            pos = h.get("position")
            if isinstance(pos, list) and len(pos) == 2:
                dists.append(haversine_km(r_lat, r_lng, float(pos[1]), float(pos[0])))
            t = parse_num(h.get("temp_c"))
            if t is not None:
                temps.append(t)
        if dists:
            max_d = max(dists)
            meta["max_hex_dist_km"] = round(max_d, 1)
            if max_d > 65.0:
                issues.append(f"OFFSHORE_OR_SPRAWL_HEX(max={max_d:.0f}km)")
        domain = md.get("color_scale_domain")
        if temps and isinstance(domain, list) and len(domain) == 2:
            d0, d1 = parse_num(domain[0]), parse_num(domain[1])
            if d0 is not None and d1 is not None:
                if max(temps) > d1 + 1.0 or min(temps) < d0 - 1.0:
                    issues.append(f"LEGEND_DOMAIN_MISMATCH(hex={min(temps):.1f}-{max(temps):.1f},dom={d0:.1f}-{d1:.1f})")
        if temps and txx is not None and abs(max(temps) - txx) > 3.0:
            issues.append(f"HEX_VS_HEADLINE_TXX_GAP(hex_max={max(temps):.1f},TXx={txx:.1f})")

    # 4. Mortality exact arithmetic parity
    comp = str(mort.get("computation") or "")
    if deaths is not None and mort_result is not None and abs(deaths - mort_result) >= 1.0:
        issues.append(f"MORT_HEAD_VS_AUDIT_MISMATCH(metrics={deaths:.0f},audit={mort_result:.0f})")
    m_lhs = re.match(r"^\s*([\d,]+(?:\.\d+)?)\s*=", comp)
    if m_lhs and deaths is not None:
        lhs = float(m_lhs.group(1).replace(",", ""))
        if abs(lhs - deaths) >= 1.0:
            issues.append(f"MORT_LHS_MISMATCH(head={deaths:.0f},lhs={lhs:.0f})")
    v_pop, v_dr, v_hw, v_af, v_v = (
        parse_num(mort_vars.get("Pop")), parse_num(mort_vars.get("DR")),
        parse_num(mort_vars.get("HW")), parse_num(mort_vars.get("AF")), parse_num(mort_vars.get("V")),
    )
    if all(x is not None for x in (v_pop, v_dr, v_hw, v_af, v_v)) and deaths is not None:
        calc_exact = v_pop * (v_dr / 1000.0) * (v_hw / 365.0) * v_af * v_v
        if abs(calc_exact - deaths) > max(2.0, 0.015 * deaths):
            issues.append(f"MORT_VAR_MATH_MISMATCH(head={deaths:.0f},calc={calc_exact:.0f})")
        m_hw = re.search(r"\((\d+(?:\.\d+)?)\s*/\s*365\)", comp)
        if m_hw and abs(float(m_hw.group(1)) - v_hw) >= 0.15:
            issues.append(f"MORT_FORMULA_HW_TRUNCATED(str={m_hw.group(1)},var={v_hw})")
    if v_af is not None and (v_af < 0 or v_af > 0.351):
        issues.append(f"MORT_AF_OUT_OF_BOUNDS({v_af:.3f})")
    if deaths is not None and pop and pop > 0:
        dr_eff = v_dr or 8.0
        all_cause = pop * (dr_eff / 1000.0)
        if all_cause > 0 and deaths > 0.15 * all_cause:
            issues.append(f"MORT_GT_15PCT_ALL_CAUSE({deaths:.0f}/{all_cause:.0f})")

    # 5. Economics & GDP/capita
    e_comp = str(econ.get("computation") or "")
    if "Baseline Allocation + Extreme Shock Allocation" in e_comp:
        issues.append("ECON_PLACEHOLDER_FORMULA")
    if econ_loss is not None and gdp and gdp > 0:
        if econ_loss < 0 or econ_loss > 0.25 * gdp:
            issues.append(f"ECON_LOSS_GT_25PCT_GDP({econ_loss/gdp*100:.1f}%)")
    if gdp and pop and pop > 0:
        gdp_pc = gdp / pop
        meta["gdp_pc"] = round(gdp_pc, 0)
        if gdp_pc < 350 or gdp_pc > 250000:
            issues.append(f"GDP_PER_CAPITA_EXTREME(${gdp_pc:,.0f})")

    # 6. Historical eras
    era_vals = [eras.get("era1"), eras.get("era2"), eras.get("era3")]
    if not all(isinstance(e, dict) for e in era_vals):
        issues.append("ERAS_INCOMPLETE")
    else:
        if not any("peak_txx" in e or "txx" in e for e in era_vals):
            issues.append("ERAS_MISSING_TXX_FOR_PARITY")
        e1_peak = parse_num(era_vals[0].get("peak_temp"))
        e3_peak = parse_num(era_vals[2].get("peak_temp"))
        if e1_peak is not None and e3_peak is not None and e3_peak < e1_peak - 0.5:
            meta["era_delta_1_to_3"] = round(e3_peak - e1_peak, 2)
        if e1_peak is not None and txx is not None and txx < e1_peak - 0.5:
            issues.append(f"FUTURE_TXX_LT_1995(2050={txx:.1f}<1995={e1_peak:.1f})")

    # 7. Geo/climate metadata sanity
    ar6 = str(ci.get("ipcc_ar6_region") or "")
    if 5 < lat <= 37.5 and 65 <= lng <= 98 and "South Asia" not in ar6 and "SAS" not in ar6 and ar6:
        issues.append(f"AR6_REGION_MISMATCH({ar6})")
    if loc.get("city") and abs((parse_num(loc.get("lat")) or lat) - lat) > 1.5:
        issues.append(f"GEOCODE_DRIFT({loc.get('lat')},{loc.get('lng')})")

    return issues, meta


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:7860")
    parser.add_argument("--delay", type=float, default=0.15)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=50.0)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()

    url = args.base_url.rstrip("/") + "/api/predict"
    subset = CITIES[:args.limit]
    print(f"Auditing {len(subset)} global cities against POST {url} (workers={args.workers}, timeout={args.timeout}s) ...\n")

    lock = threading.Lock()
    results_map = {}

    def run_one(idx_item):
        idx, (name, lat, lng, cohort) = idx_item
        with lock:
            if args.delay > 0:
                time.sleep(args.delay)
        t0 = time.time()
        status, data = call_city(url, name, lat, lng, year="2050", ssp="SSP2-4.5", timeout=args.timeout)
        dt = time.time() - t0

        if status != 200 or not isinstance(data, dict) or "metrics" not in data:
            issues = [f"HTTP_{status}"]
            meta = {"error": str(data)[:160]}
        else:
            issues, meta = audit_payload(name, lat, lng, cohort, data)
            if name in SSP85_SUBSET and meta.get("txx") is not None:
                st85, d85 = call_city(url, name, lat, lng, year="2050", ssp="SSP5-8.5", timeout=args.timeout)
                if st85 == 200 and isinstance(d85, dict) and "metrics" in d85:
                    _, m85 = audit_payload(name, lat, lng, cohort, d85)
                    if m85.get("txx") is not None and m85["txx"] < meta["txx"] - 0.1:
                        issues.append(f"SSP85_COOLER_THAN_SSP45(85={m85['txx']:.1f}<45={meta['txx']:.1f})")
        if dt > 12.0 and status == 200:
            issues.append(f"SLOW_API({dt:.1f}s)")
        return idx, name, lat, lng, cohort, status, dt, issues, meta

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(run_one, (i, item)) for i, item in enumerate(subset, 1)]
        for fut in as_completed(futs):
            idx, name, lat, lng, cohort, status, dt, issues, meta = fut.result()
            results_map[idx] = {
                "city": name, "lat": lat, "lng": lng, "cohort": cohort,
                "status": status, "elapsed_s": round(dt, 2), "issues": issues, "meta": meta,
            }
            tag = "PASS" if not issues else f"FAIL ({len(issues)})"
            txx_s = f"{meta['txx']:.1f}C" if meta.get("txx") is not None else "n/a"
            d_s = f"{meta['deaths']:.0f}" if meta.get("deaths") is not None else "n/a"
            gpc_s = f"${meta['gdp_pc']:,.0f}" if meta.get("gdp_pc") else "n/a"
            hx_s = str(meta.get("hex_count", 0))
            kp_s = str(meta.get("koppen") or "?")
            with lock:
                print(f"[{idx:3d}/{len(subset)}] {tag:9s} | {kp_s:3s} | {name:25s} | TXx={txx_s:6s} | D={d_s:6s} | GDP/c={gpc_s:8s} | H3={hx_s:4s} | {dt:.1f}s", flush=True)
                if issues:
                    print(f"          -> {', '.join(issues)}", flush=True)

    results = [results_map[i] for i in sorted(results_map)]
    root_counts = Counter()
    root_examples = defaultdict(list)
    for r in results:
        for iss in r["issues"]:
            cat = iss.split("(")[0]
            root_counts[cat] += 1
            if len(root_examples[cat]) < 6:
                root_examples[cat].append(f"{r['city']}: {iss}")

    passed = sum(1 for r in results if not r["issues"])
    print("\n" + "=" * 84)
    print(f"SUMMARY: {passed}/{len(results)} cities passed all invariants")
    print("=" * 84)
    print("\nROOT CAUSES (sorted by frequency):")
    for cat, cnt in root_counts.most_common():
        print(f"  - {cat:34s}: {cnt:3d} cities")
        for ex in root_examples[cat][:5]:
            print(f"      * {ex}")

    with open("scripts/audit_100_cities_report.json", "w", encoding="utf-8") as f:
        json.dump({
            "endpoint": url, "tested": len(results), "passed": passed,
            "root_cause_counts": dict(root_counts), "results": results,
        }, f, indent=2)
    print("\nSaved full report to scripts/audit_100_cities_report.json")


if __name__ == "__main__":
    main()
