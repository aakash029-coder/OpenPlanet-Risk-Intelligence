# OpenPlanet — Climate Risk Intelligence Engine

[![CI](https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-blue.svg)](https://www.typescriptlang.org/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black.svg)](https://nextjs.org/)

> **5-Minute Quickstart:** Run `make setup`, copy `.env.example` to `.env` / `frontend/.env.local`, then launch `make dev-backend` and `make dev-frontend`. See [ARCHITECTURE.md](ARCHITECTURE.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [ROADMAP.md](ROADMAP.md) · [CITATION.cff](CITATION.cff) · [SECURITY.md](SECURITY.md).
>
> **Upstream Licensing:** OpenPlanet software is MIT-licensed; third-party datasets (`ERA5`, `CMIP6`, `GHS-UCDB R2024A`, `Open-Meteo` free tier, `WHO GHO CC BY-NC-SA 3.0 IGO`, `© OpenStreetMap contributors ODbL 1.0`) retain their respective upstream licenses (see [DATA_LICENSE.md](DATA_LICENSE.md) and Commercial Launch Blockers below).

---

## Executive Summary

OpenPlanet (`v2.4`) translates continental-scale atmospheric reanalysis and forward-projection datasets into city-scale physical climate risk indicators and human survival thresholds. It converts raw Copernicus ERA5 climatology (`2011–2020` analytical baseline with `1995–2024` decadal trend context), the **offline 12-model NASA NEX-GDDP-CMIP6 v2.0 daily downscaled ensemble** (`0.25°` / ~25–28 km, BCSD, native SSP2-4.5 / SSP5-8.5, P50 median with true inter-model P10–P90 spread; **7-model Open-Meteo CMIP6 HighResMIP live fallback only** for >25 km, >2050, or SSP1-2.6), and an offline ~218-economy empirical vault (World Bank WDI / ILOSTAT `CC BY 4.0`, ICP PPP ratios, and IEA / Pavanello et al. 2021 AC anchors) into directly actionable screening metrics: heat-attributable mortality estimates (**20-event all-cause LOOCV backtest: `54.3%` MAPE / `54.0%` MdAPE, `S = ∞`, `AF_max = 0.65`**), GDP-denominated direct economic damage proxies, and wet-bulb survivability assessments. Spatial risk maps render on adaptive Uber H3 hex grids (`r7–r9` scaled by urban footprint) over **11,117 offline EC JRC GHS-UCDB R2024A urban footprints** with **ESA WorldCover 10 m** permanent-water masking, an optional live **NASA/USGS Landsat 8 & 9 (`lwir11`) 100 m LST layer** (greedy multi-swath WRS-2 coverage), and a **12-page auditable WeasyPrint PDF dossier** (`Esri World_Light_Gray_Base` + `STIX Two`).

The system is designed for climate risk researchers, portfolio screening teams, and urban resilience analysts who require transparent, auditable, and reproducible directional calculations. Every output is traceable to a peer-reviewed source, a public dataset API, and an explicit formula. All outputs are macro-scale directional proxies and do not constitute certified financial instruments, engineering assessments, or regulatory filings.

---

## Three Core Views

### 1. Interactive Risk Dashboard

The primary interface presents an H3 hex-grid thermal risk map overlaid on a MapLibre vector basemap. Risk intensity is computed from the CMIP6 ensemble projection for the selected SSP and target year. The left panel provides:

- **Location search** with strict `"City, Country"` dropdown enforcement — the Generate Projection button is locked until an explicit dropdown selection is made, preventing free-text coordinate guessing.
- **Target year selector** (2030 · 2040 · 2050). Real CMIP6 horizons are evaluated individually (never linearly interpolated for 2040) and strictly capped at the validated CMIP6 horizon of 2050 — we do not extrapolate to 2075 or 2100.
- **Emission scenario selector** (SSP2-4.5 · SSP5-8.5; native scenarios served directly from the 12-model NEX-GDDP-CMIP6 v2.0 cube with 7-model HighResMIP pattern-scaled fallback only for non-cube queries).
- **Adaptation Simulator** — constraint-aware canopy expansion and albedo (cool-roof) sliders bounded by city open-land and roof-fraction caps (plus WRI Aqueduct 4.0 water-stress status) that apply biome-calibrated dry-bulb cooling directly to model temperature inputs before re-evaluating mortality, economics, and wet-bulb.

The right panel displays live risk metrics drawn exclusively from `ClimateDataContext` — the single source of truth populated by a single `/api/compute` call:

| Metric | Formula source | Uncertainty display |
|--------|---------------|---------------------|
| Attributable Deaths | Gasparrini et al. (2017) LOOCV-calibrated (`S = ∞`, `AF_max = 0.65`) × `V` | 12-model NEX-GDDP-CMIP6 v2.0 P10–P90 spread (7-model HighResMIP fallback) |
| Economic Impact | Science v2: Burke, Hsiang & Miguel (2015) incremental Δg + Dunne (2013) / Kjellstrom (2018) / Parsons (2022) WBGT blend (`w=0.35`) | 12-model NEX-GDDP-CMIP6 v2.0 P10–P90 spread (7-model HighResMIP fallback) |
| Heatwave Days | ERA5 2011–2020 P95 threshold exceedance | 12-model NEX-GDDP-CMIP6 v2.0 P10–P90 spread (7-model HighResMIP fallback) |
| Peak TXx | 12-model NEX-GDDP-CMIP6 v2.0 ensemble median annual max daily Tmax (ETCCDI TXx; `Tx5d` drives Gasparrini & WBGT) | P10–P90 inter-model spread |

### 2. Deep Dive Research Tab

Full projection breakdown across the validated CMIP6 horizons (2030 and 2050) for the active city. Surfaces:

- Year-by-year projection table with survivability status classification (STABLE / DANGER / CRITICAL).
- Wet-bulb temperature trajectory with Sherwood & Huber (2010) 35 °C physiological ceiling annotation.
- Urban Heat Island intensity and grid stress factor trends.
- SSP scenario and mitigation parameter re-configuration without page navigation — context re-fetches and re-populates all metrics from the same global state.
- Optional AI narrative analysis (any OpenAI-compatible provider via `LLM_BASE_URL` — e.g. Ollama, vLLM, OpenAI, Groq — or deterministic zero-LLM scientific synthesis when unset).
- One-click Excel export of the full 4-sheet actuarial model.
- **One-click 12-page auditable PDF dossier** — a server-side WeasyPrint A4 publication typeset in `STIX Two Text`/`Math` with abstract, baseline climatology, projection tables, vector SVG charts, label-free `Esri World_Light_Gray_Base` + ESA WorldCover 10 m permanent-water-masked H3 plates, mortality/economic/wet-bulb sections, methodology, `&albedo=` deep-link QR code, and numbered references. Generated strictly from canonical backend parity outputs — missing data is omitted, never fabricated.

### 3. Side-by-Side Comparative Matrix

Simultaneous projection of any two cities across identical time horizons and SSP pathways. City A is pre-populated from the Dashboard's active context — zero redundant API calls. City B is independently geocoded and fetched. Renders delta columns for mortality, economic loss, heatwave exposure, and wet-bulb limits.

---

## Scientific Data Pipeline

All projections are deterministic functions of public datasets. No proprietary models, no synthetic training data.

### Step 1 — Climatology Baseline

**Source:** Copernicus Climate Change Service (C3S) ERA5 global reanalysis via the Open-Meteo Historical API.

#### Contemporary Non-Stationary Baseline Calibration

The engine uses a dual-layer baseline architecture:

**Layer A — Macroclimatic Context (display only):** The frontend overview surfaces a long-term decadal retrospective trend spanning approximately 1995–2024 for macro-climatic orientation. This gives analysts a sense of the long-run temperature trajectory at a location.

**Layer B — Analytical Calculation Baseline (canonical):** All mortality, economic, and wet-bulb calculations are anchored to the most recent complete decade — **2011–2020** (~3,650 daily maximum temperature observations per coordinate). This is a deliberate design choice termed *Contemporary Non-Stationary Baseline Calibration*: under accelerating anthropogenic forcing, the most recent decade captures observed extreme heat velocity far more accurately than a 30-year average that dilutes current thermal regimes with pre-acceleration climatology from the 1990s. It also ensures reliable upstream API throughput without triggering rate limits on the Copernicus historical archive.

From the 2011–2020 ERA5 series the engine computes:

- **Tx5d baseline** — rolling 5-day maximum temperature mean at the 95th percentile (WMO heatwave definition). This is the site-specific heatwave onset threshold.
- **ERA5 P95** — absolute 95th percentile of daily maximum temperature over the baseline window. Used as the mortality dose-response reference temperature.
- **ERA5 humidity P95** — afternoon-corrected relative humidity at P95 events (see Step 3).
- **Cooling offset** — applied algebraically to projected temperatures when mitigation sliders are active.

### Step 2 — Forward Projections

**Primary Source:** Offline **12-model NASA NEX-GDDP-CMIP6 v2.0** daily downscaled ensemble (`CC0-1.0`, BCSD, `0.25°` / ~25–28 km, native SSP2-4.5 and SSP5-8.5, 9-year averaging windows, P50 median with true inter-model P10–P90 spread) for all 11,117 GHS-UCDB R2024A urban centres.  
**Live Fallback Source:** 7-model CMIP6 HighResMIP ensemble via the Open-Meteo Climate API (`CMCC-CM2-VHR4`, `FGOALS-f3-H`, `HiRAM-SIT-HR`, `MRI-AGCM3-2-S`, `EC-Earth3P-HR`, `MPI-ESM1-2-XR`, `NICAM16-8S`; `≥ 5/7` quorum; used only for coordinates >25 km from cube centres, >2050, or `SSP1-2.6`).

| Horizon | Primary Ensemble | Resolution | Method |
|---------|-----------------|------------|--------|
| 2030 | 12-model NASA NEX-GDDP-CMIP6 v2.0 (2026–2034 window) | ~25–28 km (0.25°) | Native SSP2-4.5 / SSP5-8.5 BCSD delta (P50 median + P10–P90 spread) |
| 2040 | 12-model NASA NEX-GDDP-CMIP6 v2.0 (2036–2044 window) | ~25–28 km (0.25°) | Native SSP2-4.5 / SSP5-8.5 BCSD delta (P50 median + P10–P90 spread) |
| 2050 | 12-model NASA NEX-GDDP-CMIP6 v2.0 (2046–2054 window) | ~25–28 km (0.25°) | Native SSP2-4.5 / SSP5-8.5 BCSD delta (P50 median + P10–P90 spread) |

Headline outputs use the ensemble median (P50) with true inter-model P10–P90 spread propagated through the mortality and economic equations. Native SSP2-4.5 and SSP5-8.5 deltas require no pattern-scaling on the primary cube path (pattern-scaling applies only to the live HighResMIP fallback).

SSP2-4.5 (moderate mitigation pathway) is the default scenario. SSP5-8.5 (high-emission baseline) is available as a stress-test configuration.

### Step 3 — Humid Dynamics (Wet-Bulb Temperature)

**Source:** Stull (2011) empirical wet-bulb equation with Clausius-Clapeyron diurnal correction.

ERA5 reports daily maximum relative humidity at the coolest part of the diurnal cycle (typically early morning), while daily maximum temperature (Tmax) occurs in the afternoon. Combining raw ERA5 P95 humidity with Tmax directly produces inflated wet-bulb estimates in arid and semi-arid climates.

The engine applies a Clausius-Clapeyron saturation vapour pressure correction to derive co-occurring afternoon relative humidity before applying the Stull (2011) formula:

```
WBT = T × atan(0.151977 × (RH + 8.313659)^0.5)
    + atan(T + RH) − atan(RH − 1.676331)
    + 0.00391838 × RH^1.5 × atan(0.023101 × RH) − 4.686035
```

The 35 °C WBT ceiling per Sherwood & Huber (2010) is enforced as a hard display cap — model outputs above this threshold are flagged as "Critical Physiological Limit" and not rendered as continuous values.

### Step 4 — Mortality Calculus

**Source:** Gasparrini et al. (2017), *Lancet Planetary Health* — "Projections of temperature-related excess mortality under climate change scenarios."

```
Deaths = Pop × (DR / 1000) × (HW / 365) × AF × V

where:
  Pop    = GHS-UCDB R2024A urban-centre population (11,117 verified cities with World Bank nominal GDP)
  DR     = country/territory crude death rate per 1,000 (World Bank WDI / INSEE for French DOMs; strict HTTP 503 if missing)
  HW     = projected heatwave days (>2011–2020 ERA5 P95) for target year (2030 / 2040 / 2050)
  ΔT     = max(0, peak_Tx5d − ERA5_P95_threshold)
  ΔT_eff = ΔT                            [unsaturated excess heat, S = ∞ (20-event LOOCV)]
  RR     = exp(β × ΔT_eff), β = 0.0801   [Gasparrini et al. 2017 global pooled mean]
  AF     = min((RR − 1) / RR, 0.65)      [LOOCV-calibrated attributable-fraction cap]
  V      = (AC × Age × Health)^(1/3) × Regime_Acclim × HDI_Capacity_Mod
```

The composite vulnerability multiplier `V` combines wealth/AC proxy, age structure, and health capacity with Science v2 **5-regime Köppen acclimatization** and **HDI/healthcare capacity modulation** (`climate_engine/science/climate_regimes.py`, `climate_engine/api/physics/mortality.py`). Missing baseline death rates fail closed with HTTP `503` rather than substituting hardcoded constants.

### Step 5 — Econometrics (Science v2)

**Sources:** Burke, Hsiang & Miguel (2015) / Burke, Davis & Diffenbaugh (2018), *Nature* + Dunne, Stouffer & John (2013), *Nature Climate Change* + Kjellstrom et al. (2018), *Int. J. Biometeorology* + Parsons et al. (2022), *Environ. Res. Lett.*

The engine executes a **Science v2 5-regime bipartite economic damage model** (`climate_engine/api/physics/economics.py`) with income- and regime-stratified AC shielding (`ac_shield`) and outdoor labor share (`s_outdoor`):

**Channel A — Reduced-form macroeconomic proxy (Burke et al. 2015, 2018):**
```
L_macro = normal_GDP_share × 0.000487 × max(0, max(0, T_mean − 13.04)² − max(0, T_base − 13.04)²) × (1 − 0.65 × ac_shield)
```
Applied on non-heatwave days when annual `T_mean > 13 °C`.

**Channel B — Acute WBGT labor productivity & exceedance shock (Dunne 2013 + Kjellstrom 2018 / Parsons 2022):**
```
WBGT_shade = 0.7 × Tw + 0.3 × Tx5d                  [Dunne et al. 2013 shaded approximation]
loss_frac  = 0.5 × (1 + erf((WBGT_shade − μ) / (σ√2)))  [Heavy μ=32.47/σ=4.16, Mod 33.49/3.94, Light 35.33/3.94]
L_labor    = extreme_GDP_share × blended_loss_frac × s_outdoor × (1 − 0.50 × ac_shield)
L_acute    = max(L_labor, infra_shock)
```

**Anti-double-counting blend (`w = 0.35`, calibrated assumption):**
```
Total_Loss = max(L_macro, L_acute) + 0.35 × min(L_macro, L_acute)
```
*(For cool/high-altitude cities where `Tx5d < 26 °C` and `HW > 0`, a P95 anomaly disruption floor `GDP × 0.00015 × (HW / 365)` applies. The legacy `ILO (2019)` `0.40 × 0.20` flat fraction was removed in Science v2 / Phase 1.)*

Urban GDP comes from GHS-UCDB R2024A Kummu PPP downscaling scaled to World Bank WDI nominal USD (`cities_11k.parquet`). Outputs represent **direct labor productivity & reduced-form macro loss only** (excluding insured infrastructure damage and public healthcare outlays).

### Step 6 — Spatial Architecture

**Source:** Uber H3 geospatial indexing library (adaptive `r7`/`r8`/`r9` resolution) + offline EC JRC GHS-UCDB R2024A urban footprints (11,117 cities) + ESA WorldCover 10 m (2021 v200) land cover + Open-Meteo DEM elevation.

Each city boundary is loaded directly from the offline EC JRC GHS-UCDB R2024A polygon store (`ucdb_polygons.parquet`, zero external geocoding) and polyfilled using adaptive Uber H3 hex grids (Resolutions 7–9 scaled dynamically by urban footprint; r9 avg. hexagon area ≈ 0.1053 km², r8 ≈ 0.737 km², r7 ≈ 5.16 km²). Small interior holes (≤ 60 km², such as urban parks or airports) are filled before polyfilling so ESA WorldCover 10 m classifies them naturally while permanent water bodies (rivers, lakes, bays, oceans) are strictly masked out. Each land hex cell's thermal intensity reflects its real satellite land-cover fractions (built-up, tree cover, vegetation, bare ground, water-edge proximity) and DEM elevation anchored to the city's ERA5/CMIP6 projection.

**Spatial scope note:** Headline mortality and economic risk calculations are computed at the city centroid and distributed across land H3 cells via the ESA WorldCover 10 m + DEM morphological urban heat island surface. The hex grid provides a city-scale spatial surface for visual orientation; ERA5 native resolution is ~31 km and CMIP6 native resolution is ~20–50 km, so H3 Resolutions 7–9 should be understood as a downscaled spatial indexing framework rather than station-level air-temperature measurements.

The resulting hex grid is rendered client-side via a **native MapLibre GL H3 polygon layer** with zoom-aware translucent fill opacity and the 4-stop scientific thermal ramp (`#2DD4BF` teal → `#FACC15` warm gold → `#FB7185` bright coral → `#E11D48` crisp crimson) interpolated across each city's active hex temperature range (minimum 1.5 °C span).

---

## Quickstart

### Prerequisites

| Tool | Required Version |
|------|-----------------|
| Python | ≥ 3.11 |
| Node.js | ≥ 20 LTS |
| Git | any recent version |

**System libraries for WeasyPrint PDF dossier generation** (also installed in `.github/workflows/ci.yml`):
- **Ubuntu / Debian:** `sudo apt-get update && sudo apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig`
- **macOS (Homebrew):** `brew install pango`

### Platform Independence & Configuration
- **LLM (optional):** Configure via `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (OpenAI-compatible; supports Ollama/vLLM/OpenRouter/Groq). Core calculations work without AI.
- **Historical weather:** Providers configurable via env; falls back across Open-Meteo/Weatherstack/Meteostat/Visual Crossing/NASA POWER.
- **Maps:** Set `NEXT_PUBLIC_MAP_STYLE_URL` for custom/self-hosted MapLibre styles (Protomaps/PMTiles supported). Attribution is shown.
- **Analytics:** Set `NEXT_PUBLIC_GA_ID` and require explicit consent (disabled by default).
- **Auth:** Configure Google/Keycloak/Authentik/generic OIDC via env vars (optional).
- **Contact:** Use `/api/contact` with configurable delivery (webhook/Resend/Formspree); no secrets exposed to frontend.
- **Docker:** Generic containerization available; no hard dependency on Vercel or Hugging Face. See [docs/PLATFORM_INDEPENDENCE.md](docs/PLATFORM_INDEPENDENCE.md).

---

### 0. Offline Reproducible Demo (No API Keys / No Hosted URL Required)

Reviewers can clone the repository and execute the **real production `compute_city_projection()` engine** completely offline against bundled real ERA5/CMIP6/elevation recordings (`tests/fixtures/phase1b_upstream_recordings.json`) for 3 reference cities (Chennai, Cairo, Pune; unmitigated vs `+10%/+11%` adaptation):

```bash
git clone https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence.git
cd OpenPlanet-Risk-Intelligence
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
make demo
# Or customize horizon/scenario/adaptation:
python examples/run_local_demo.py --year 2050 --ssp SSP2-4.5 --canopy 10 --albedo 11 --out /tmp/demo.json --check
```

For runtime-only library usage without test/lint tooling, use `pip install -e .`. For optional satellite land-cover & Landsat LST raster dependencies (`rasterio`, `pyproj`), install `pip install -e ".[geospatial]"`.

### 1. Clone the repository

```bash
git clone https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence.git
cd OpenPlanet-Risk-Intelligence
```

### 2. Start the FastAPI engine

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env
# Edit .env — optionally set LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL for AI analysis features

uvicorn climate_engine.api.main:app --reload --port 7860
```

API documentation is available at `http://localhost:7860/docs`.

> ### Edge Proxy / Reverse Proxy Anti-Throttling Pipeline Pattern
>
> **Why a proxy layer is required in shared-hosting production environments:**
> Shared-cloud hosting platforms — including Hugging Face Spaces free tiers, Render, Railway, and similar infrastructure — operate from dense IP ranges that are aggressively rate-limited and in some cases firewall-blocked by upstream public data APIs (Open-Meteo ERA5 archive, CMIP6 climate API, Nominatim geocoder). Direct API calls from these shared IP pools routinely receive HTTP 429 / 403 responses regardless of per-key rate limits, because the upstream provider blocks the hosting provider's egress IP block entirely.
>
> **The solution — serverless edge proxy:** The engine routes all upstream ERA5 / CMIP6 / Nominatim requests through a serverless edge function deployed at a clean, non-shared IP. This is a canonical reverse-proxy anti-throttling pattern, not a Vercel-specific lock-in. `VERCEL_TUNNEL_URL` points to the active proxy adapter endpoint.
>
> **Deployment modes — auto-detected at runtime:**
>
> | Mode | Condition | Behavior |
> |------|-----------|----------|
> | **Edge Proxy (production)** | `VERCEL_TUNNEL_URL` is set | All upstream API requests POST through the configured serverless proxy |
> | **Direct (local / Docker)** | `VERCEL_TUNNEL_URL` is unset | Upstream APIs called directly via HTTP GET — suitable for dedicated IP environments |
>
> **DPGA Platform Independence:** Vercel Functions is the reference implementation of the proxy adapter, but the interface contract is a simple `POST { target_url }` → proxied `GET` response. Any of the following can serve as a drop-in replacement with no engine code changes:
> - **Cloudflare Workers** — deploy `infra/tunnel-worker.js` (edge runtime, zero cold-start)
> - **AWS Lambda + API Gateway** — standard serverless function behind an API Gateway endpoint
> - **Nginx reverse proxy** — `proxy_pass` configuration on a VPS or dedicated server
> - **Any HTTP relay function** that accepts `{ "target_url": "..." }` and returns the upstream JSON response
>
> This architecture satisfies DPGA's platform-independence criterion: the engine is not coupled to Vercel's infrastructure — Vercel is the *default* anti-throttling adapter, replaceable by any conforming proxy implementation.

### 3. Start the Next.js frontend

```bash
cd frontend
npm install

# Create frontend/.env.local
cp ../.env.example .env.local
# For self-hosting, run the engine on port 7860 and the frontend with the default ENGINE_URL (http://localhost:7860).
# Hosted deployments should set server-side ENGINE_URL to their own engine URL.

npm run dev
```

Open `http://localhost:3000`.

### 4. Full stack via Docker Compose (zero external platform dependencies)

```bash
docker compose up --build
```

Starts both the FastAPI climate engine (`:7860`) and Next.js frontend (`:3000`) cleanly on localhost without requiring Vercel, Hugging Face, Supabase, or any commercial API keys.

---

## Repository Structure

```
OpenPlanet-Risk-Intelligence/
├── climate_engine/
│   ├── api/
│   │   ├── routers/        # predict.py, climate.py, analysis.py, asi.py
│   │   ├── physics/        # mortality.py, economics.py, wetbulb.py, hex_grid.py, utils.py, audit.py, climate_zone.py
│   │   ├── main.py         # FastAPI app factory + uvicorn entry point
│   │   ├── schemas.py
│   │   └── security.py
│   ├── services/
│   │   ├── socioeconomic/  # worldbank.py, population.py, vulnerability.py, fallback.py, geocoding.py
│   │   ├── cmip6_service.py
│   │   ├── historical_service.py
│   │   └── llm_service.py
│   ├── data/
│   ├── validation/
│   └── settings.py
├── frontend/src/
│   ├── app/
│   ├── components/
│   │   ├── map/            # MapCanvas.tsx, HistoricalErasPanel.tsx
│   │   ├── pdf/            # styles.ts, Sections.tsx, Charts.tsx
│   │   ├── export/         # projectionSheet.ts, methodologySheet.ts, rawDataSheet.ts, summarySheet.ts, sheetHelpers.ts
│   │   ├── dashboard/
│   │   └── [other components]
│   ├── context/
│   ├── types/              # climate.ts
│   ├── hooks/
│   └── lib/
├── hf_space/                # Hugging Face Spaces deployment mirror
├── infra/                   # Docker Compose, Nginx, production Dockerfiles
├── scripts/                 # Operational utilities
│   ├── build_socio_vault.py # Rebuild socio_vault.json from World Bank API
│   └── deploy_hf.py         # Push engine files to Hugging Face Space
├── tests/                   # Python integration tests (geocoding, pipeline)
├── docs/                    # Extended scientific methodology documentation
├── .env.example             # Environment variable reference (no real secrets)
├── CODE_OF_CONDUCT.md       # Contributor Covenant Code of Conduct
├── CONTRIBUTING.md          # Contribution guidelines
└── LICENSE                  # MIT License
```

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/compute` | Canonical unified simulation endpoint — projections, H3 grid, adaptation presets, and display contract |
| `POST` | `/api/predict` | Dashboard simulation — hex grid, charts, AI analysis, historical eras |
| `POST` | `/api/climate-risk` | Full CMIP6 projection set for a coordinate |
| `GET`  | `/api/spatial-grid` | ESA WorldCover 10 m water-masked adaptive H3 thermal grid |
| `GET`  | `/api/thermal-lst` | Optional live NASA/USGS Landsat 8 & 9 (`lwir11`) 100 m LST layer |
| `POST` | `/api/export/pdf` | Server-side WeasyPrint 12-page auditable A4 PDF dossier |
| `POST` | `/api/analyst-summary` | Executive briefing summary (LLM or deterministic fallback) |
| `POST` | `/api/research-analysis` | Optional LLM or deterministic narrative risk analysis (`LLM_BASE_URL` / zero-key fallback) |
| `POST` | `/api/compare-analysis` | Side-by-side comparative narrative synthesis |
| `GET`  | `/api/cities/search` | Offline GHS-UCDB R2024A city autocomplete search |
| `GET`  | `/health` | Engine liveness probe |
| `GET`  | `/docs` | OpenAPI interactive documentation |

All `/api/*` routes are proxied through the Next.js `/api/engine` route handler to avoid exposing the engine URL client-side and to enforce the ALLOWED endpoint allowlist.

**Full API reference:** [`docs/API.md`](docs/API.md) — request/response schemas, the `data_lineage` contract, rate-limit headers, and examples. Interactive docs are served at `/docs` (Swagger), `/redoc`, and `/openapi.json`.

**Shareable deep links:** the dashboard encodes the active view in the URL — e.g. `/dashboard?city=Delhi,India&lat=28.61&lng=77.21&year=2050&ssp=SSP5-8.5`. Opening the link auto-runs the projection and reproduces the exact scenario; a **Copy link** button is shown once a city is locked.

---

## Scientific Citations

| Reference | Used for |
|-----------|---------|
| Gasparrini A. et al. (2017). *Lancet Planetary Health.* | Mortality dose-response, AF formula, β = 0.0801 (global pooled mean); age-stratified sensitivity weights in OP-CVI |
| Burke M., Hsiang S.M. & Miguel E. (2015). *Nature* 527(7577): 235–239. | Reduced-form macroeconomic damage proxy, T_optimal = 13 °C (`10.1038/nature15725`) |
| Burke M., Davis W.M. & Diffenbaugh N.S. (2018). *Nature* 557(7706): 549–553. | Follow-on economic damages under UN mitigation targets (`10.1038/s41586-018-0071-9`) |
| Dunne J.P. et al. (2013). *Nature Climate Change.* | Shaded WBGT approximation (`0.7·Tw + 0.3·Ta`) |
| Kjellstrom T. et al. (2018). *Int. J. Biometeorology.* | Sectoral cumulative normal (`erf`) work-capacity loss curves |
| Parsons L.A. et al. (2022). *Environ. Res. Lett.* 17(1): 014050. | Heavy/moderate/light metabolic WBGT exposure parameters (`10.1088/1748-9326/ac3dae`) |
| EC JRC GHS-UCDB R2024A (2024). | 11,117 verified global urban centres, built form, population, LCZ, Köppen |
| WRI Aqueduct 4.0 (2023). | Baseline water stress, drought, riverine & coastal flood indicators |
| Stull R. (2011). *J. Applied Meteorology and Climatology.* | Wet-bulb temperature calculation |
| Sherwood S.C. & Huber M. (2010). *PNAS.* | 35 °C WBT physiological survivability ceiling |
| Hersbach H. et al. (2020). *Q. J. R. Meteorol. Soc.* | ERA5 global reanalysis baseline |
| IPCC AR6 WG1 (2021). *Cambridge University Press.* | CMIP6 delta-rate extrapolation, SSP pathways |
| World Bank WDI (2024). | Death rates, GDP, age structure, health capacity |
| UN Population Division (2024). | Metropolitan population scaling |
| Bowler D.E. et al. (2010). *Landscape and Urban Planning.* | Urban canopy cooling coefficient |

---

## Empirical Validation

**No parameters were tuned to match any observed figure.** The Gasparrini (2017)
mortality formula and OP-CVI index are applied identically to all events.

> **Which formula these numbers use — read this first.**
> The **production engine** (`physics._gasparrini_mortality`, used by the live API, UI, and PDF) uses the **20-event all-cause LOOCV-calibrated response** (`S = ∞`, `AF_max = 0.65`, `β = 0.0801`: out-of-sample MAPE **`54.3%`**, MdAPE **`54.0%`**, `9/20` within 2×). The 5-event table below is retained strictly as a **historical comparison** showing the superseded legacy saturated configuration (`S = 6.0 °C`, `0.35` AF cap) against the unsaturated benchmark.

### Historical Comparison — 5-Event Legacy Slice

```
python -m climate_engine.validation.run_all
```

| Event | Duration | Observed | Unsaturated Acute Benchmark | Legacy Saturated (`S=6°C, 0.35` cap) |
|-------|----------|----------|-----------------------------|--------------------------------------|
| Andhra Pradesh, India 2015 | 12 days | ~4,620† | 5,075 (**+9.8%**) | **3,533 (−23.5%)** |
| England, UK 2022 | 5 days | ~3,271 | 2,725 (**−16.7%**) | **1,788 (−45.3%)** |
| Moscow, Russia 2010 | 44 days | ~11,300 | 8,104 (**−28.3%**) | **5,105 (−54.8%)** |
| Paris, France 2003 | 9 days | ~4,500 | 1,196 (**−73.4%**) | **680 (−84.9%)** |
| Chicago, USA 1995 | 5 days | ~739 | 184 (**−75.1%**) | **126 (−82.9%)** |

† ICMR excess mortality estimate. Official NDMA attributed count: ~2,500 (significant undercount due to cause-of-death attribution gap in India's civil registration system).

**Reproducible backtest (`python scripts/calibrate_mortality_model.py` / `scripts/backtest_production_model.py` → [`docs/production_backtest_report.json`](docs/production_backtest_report.json)):**
- **20-event all-cause LOOCV (calibrated production: `S = ∞`, `AF_max = 0.65`):** out-of-sample **MAPE `54.3%`** · **MdAPE `54.0%`** · mean log-bias `−0.615` · **`9/20` within 2×** (vs. legacy `S = 6.0 °C`, `0.35` AF cap: MAPE `60.4%`, MdAPE `59.8%`, log-bias `−0.921`, `8/20` within 2×; rejected in 20/21 folds).
- **Historical 5-event legacy slice (`S = 6.0 °C`, `0.35` cap; superseded):** MAPE `58.3%` · Mean bias `−58.3%` · MAE `2,639.6` deaths · `2/5` within 2×.

Headline uncertainty bands propagate true **12-model NASA NEX-GDDP-CMIP6 v2.0 P10–P90** inter-model climate forcing (**7-model CMIP6 HighResMIP fallback**) through the mortality and economic equations (distinct from structural epidemiological/economic parameter uncertainty). Spatial H3 layers use **ESA WorldCover 10 m (2021 v200)** permanent-water-masked land cover + Open-Meteo DEM elevation cached via Cloudflare R2. Urban GDP uses GHS-UCDB R2024A Kummu 2020 PPP × `(wb_nom_gdp_usd / wb_ppp_2020_2017int)` ÷ `pop_2025`. 30-year ROI defaults to `0%` discount rate (undiscounted nominal) with `3%` (`19.60×`) / `5%` (`15.37×`) social discount sensitivity toggles in Deep Dive.

### Commercial Launch Blockers

OpenPlanet currently operates on a **non-commercial / research tier**. Before any commercial monetization:
1. **Open-Meteo API:** The free Open-Meteo endpoint prohibits commercial use. Upgrade to a paid Open-Meteo commercial plan or self-host an Open-Meteo instance.
2. **WHO GHO Schedules:** Age-specific baseline mortality schedules derived from WHO Global Health Observatory carry `CC BY-NC-SA 3.0 IGO` (non-commercial share-alike). Swap to **UN WPP 2022 (`CC BY 3.0 IGO`)** before commercial deployment.
3. **OpenStreetMap Boundaries:** Redistributed administrative boundary and spatial exports derived from OSM require `© OpenStreetMap contributors, ODbL 1.0` attribution and share-alike compliance for modified databases.

### Key Finding — Duration Governs Accuracy

The model's error correlates strongly with event duration:

| Duration class | Events | Typical error | Root cause |
|---|---|---|---|
| ≤ 9 days (acute shock) | Paris 2003, Chicago 1995 | −73 to −75% | Chronic β mis-calibrated for nocturnal heat retention |
| 5 days, dry heat | Chicago 1995, England 2022 | −17 to −75% | Humidity component absent from Tx5d formula |
| 12 days, hot-dry | India 2015 | +10% | Longer duration aligns with chronic β; attribution gap narrows |
| 44 days (sustained) | Moscow 2010 | −28% | Chronic β appropriate; wildfire smoke not modelled |

**β = 0.0801 is a chronic pooled coefficient** derived from seasonal mortality
regression across multi-year periods (Gasparrini et al. 2017, Lancet Planet
Health). It is not calibrated for 5-day acute events where consecutive nocturnal
heat (T_min > 25 °C) prevents physiological recovery. Gasparrini et al.
Appendix S4 documents a 3–10× acute event multiplier for sustained extreme
episodes.

**Intended use:** comparative city-level risk *triage* under future SSP scenarios
and relative ranking. Not for point-prediction of individual acute event death
tolls.

### Individual Event Scripts

Each event is independently reproducible:

```bash
python -m climate_engine.validation.paris_2003_backtest
python -m climate_engine.validation.india_2015_backtest
python -m climate_engine.validation.chicago_1995_backtest
python -m climate_engine.validation.moscow_2010_backtest
python -m climate_engine.validation.england_2022_backtest
```

Sources: Hémon & Jougla (2003) InVS/INSEE; ICMR/NDMA (2015); Whitman et al.
(1997) Am J Public Health 87(9); Revich & Shaposhnikov (2012) Eur J Epidemiol
27(2); UKHSA (2022) Technical Report on Heat Mortality.

### UHI Spatial Decay — Köppen Calibration

The Urban Heat Island distance-decay model replaces the previous single-slope
heuristic with a climate-zone lookup table grounded in two peer-reviewed sources:

| Climate Zone | Core offset | Decay slope | Physical basis |
|---|---|---|---|
| HYPER_ARID | +0.14 | 0.018 /km | High daytime storage heat, low moisture → strong, slow-decaying UHI |
| LETHAL_HUMID | +0.06 | 0.025 /km | High latent heat flux dampens sensible heat release |
| EXTREME_CONTINENTAL | +0.10 | 0.024 /km | Strong summer UHI, moderate surface ventilation |
| PERMAFROST | +0.04 | 0.038 /km | Weak UHI, high turbulent mixing at high latitudes |
| STANDARD (temperate) | +0.08 | 0.028 /km | Oke (1982) prototypical mid-latitude city |

*Sources: Oke TR (1982) Q J R Meteorol Soc 108(455):1–24 Table 2;
Arnfield AJ (2003) Int J Climatol 23(1):1–26 §4.2;
Roth M (2007) Q J R Meteorol Soc 133(629):1551–1563 Fig. 3.*

---

## Reproducible Case Studies

Both case studies run **100% offline** in a fresh clone with zero API keys, zero R2 parquets, and zero outbound network calls.

### Case Study 1 — Cross-Climate 2050 Urban Heat & Adaptation Comparison

Replays committed real ERA5, 7-model CMIP6 HighResMIP fallback, and elevation recordings (`tests/fixtures/phase1b_upstream_recordings.json`) through the exact production `compute_city_projection()` engine under `SSP2-4.5` at `2050` comparing unmitigated baseline (`0% / 0%`) against **`+10%` canopy / `+11%` cool-roof albedo**:

```bash
python examples/run_local_demo.py --year 2050 --ssp SSP2-4.5 --canopy 10 --albedo 11 --out /tmp/demo.json --check
```

| City (Köppen) | Baseline TXx | Adapted TXx (ΔT) | Baseline Deaths | Adapted Deaths | Baseline Loss (USD/yr) | Adapted Loss (USD/yr) |
|---------------|--------------|------------------|-----------------|----------------|------------------------|-----------------------|
| Chennai, India (`Aw`) | `41.40 °C` | `41.19 °C` (`−0.21 °C`) | `788` | `712` (`−9.6%`) | `$811.6M` | `$619.4M` (`−23.7%`) |
| Cairo, Egypt (`BWh`) | `44.78 °C` | `44.55 °C` (`−0.23 °C`) | `2,050` | `1,859` (`−9.3%`) | `$1.09B` | `$1.03B` (`−5.7%`) |
| Pune, India (`BSh`) | `41.51 °C` | `41.28 °C` (`−0.23 °C`) | `481` | `426` (`−11.4%`) | `$572.2M` | `$448.7M` (`−21.6%`) |

*(Note: outputs above use the committed 7-model HighResMIP offline fixture recordings and post-Phase-1 Burke 2015 incremental drag + exact Stull 2011 Eq. 1 physics; live production queries for covered cities use the offline 12-model NEX-GDDP-CMIP6 v2.0 cube.)*

### Case Study 2 — Historical 20-Event All-Cause Heatwave LOOCV Benchmark

Reproduces the Leave-One-Out Cross-Validation (LOOCV) calibration and writes `docs/production_backtest_report.json` deterministically from `climate_engine/data/heatwave_benchmark.json`:

```bash
python scripts/calibrate_mortality_model.py
```

- **Headline (20 all-cause events, Model A: `S = ∞`, `AF_max = 0.65`):** **`54.3%` MAPE** · **`54.0%` MdAPE** · **`9/20` (`45.0%`) within 2×** · mean log-bias `−0.615` *(vs. legacy `S = 6.0 °C, AF_max = 0.35`: `60.4%` MAPE, `59.8%` MdAPE, `8/20` within 2×, mean log-bias `−0.921`).*

| Illustrative Event | Duration | Observed | LOOCV-A Modeled | Error |
|--------------------|----------|----------|-----------------|-------|
| Andhra Pradesh, India (2015) | 12 d | `4,620` | `4,416` | `−4.4%` |
| England, UK (2022) | 5 d | `3,271` | `2,591` | `−20.8%` |
| Moscow, Russia (2010) | 44 d | `11,300` | `8,374` | `−25.9%` |
| Paris, France (2003) | 9 d | `4,500` | `1,123` | `−75.0%` |

*(The full 21-event bounded table—including the non-all-cause Japan 2018 heat-stroke outlier reported separately—is recorded in [`docs/production_backtest_report.json`](docs/production_backtest_report.json).)*

---

## Relevance to UN Sustainable Development Goals (SDGs)

OpenPlanet is designed as a digital public good directly advancing two core United Nations Sustainable Development Goals:

### SDG 13: Climate Action
- **Target 13.1 — Strengthen resilience and adaptive capacity to climate-related hazards:** Provides city-scale physical climate risk projections, wet-bulb survivability indexes ($T_{wb} \ge 35^\circ\text{C}$ caps), and extreme heat exposure metrics (WMO Tx5d / ETCCDI TXx) across any global coordinate, allowing decision-makers to identify compound heat vulnerabilities before crisis events occur.
- **Target 13.2 — Integrate climate change measures into policies, strategies, and planning:** Delivers auditable 4-sheet analytical models and intervention simulations (urban tree canopy expansion and surface albedo modification) to evaluate the cooling efficacy and mortality reduction of municipal adaptation plans.
- **Target 13.3 — Improve education, awareness-raising and human and institutional capacity:** Exposes every equation, input parameter, and confidence interval transparently inside the UI, with open academic methodology documentation and direct JSON/CSV/GeoJSON downloads for universities, journalists, and planners.

### SDG 11: Sustainable Cities and Communities
- **Target 11.5 — Reduce mortality and economic losses from disasters, protecting vulnerable populations:** Translates raw climate data (ERA5 reanalysis and the offline 12-model NASA NEX-GDDP-CMIP6 v2.0 ensemble, with 7-model CMIP6 HighResMIP live fallback) into localized epidemiological mortality estimates (Gasparrini et al. 2017, LOOCV-calibrated `S = ∞ / AF_max = 0.65`) and Science v2 labor/macroeconomic impacts (Burke et al. 2015, 2018 + Dunne 2013 / Kjellstrom 2018 / Parsons 2022 WBGT) weighted by 5-regime vulnerability and healthcare capacity.
- **Target 11.b — Implement integrated adaptation and resilience policies in human settlements:** Provides an open-source, keyless, and platform-independent intelligence platform freely available to municipal planners, researchers, and civil society without subscription costs or vendor lock-in.

### SDG 3: Good Health and Well-Being
- **Target 3.d — Strengthen early warning, risk reduction and management of national and global health risks:** Quantifies heat-attributable excess mortality risk and lethal wet-bulb temperature exceedance (`≥31°C–35°C`) alongside healthcare capacity normalization (`OP-CVI`) across developing and developed cities alike.

### Demonstrated Capabilities vs Real-World Deployment Status
- **Empirical Validation:** `635` collected backend pytest tests (`635` passed locally with R2 parquets; parquet-gated tests skip cleanly on a fresh clone without R2 parquets), `86` frontend unit & TS↔Python parity tests, a strictly offline reproducible demo (`make demo`), 11,117-city dataset integrity checks (`tests/test_dataset_integrity.py` & `scripts/audit_dataset.py`), a 20-event all-cause LOOCV mortality backtest (`54.3%` MAPE / `54.0%` MdAPE, `S = ∞`, `AF_max = 0.65`), and `4/4` deterministic PDF QA checks (`make qa-pdf`).
- **Prospective Public Sector Use Cases:** Climate resilience screening for municipal heat action plans, academic spatial vulnerability mapping, and regional climate adaptation prioritization.
- **Transparent Adoption Disclosure:** OpenPlanet is an open-source screening and research platform. The project does **not** claim completed formal municipal pilots, sovereign government partnerships, or verified population-level mortality reductions in live field operations. All outputs remain non-binding directional research proxies.

---

## Where We Need Pull Requests (Open Areas)

OpenPlanet welcomes focused, reproducible PRs from climate scientists, epidemiologists, geospatial engineers, and frontend developers. High-value open areas:

- **Science / Epidemiology:** Nocturnal $T_{min}$ heat-stress modeling, city-specific acute (`<10`-day) mortality slope calibration, and additional peer-reviewed regional heatwave validation events for the LOOCV benchmark.
- **Geospatial / EO:** Additional satellite thermal/albedo indices (e.g., Sentinel-3 / MODIS nighttime LST, NDVI cooling sensitivity) and street-canyon / microclimate downscaling layers.
- **Data & Licensing:** Pluggable commercial-safe adapters (e.g., direct Copernicus CDS / ERA5 & national health / UN WPP feeds) alongside existing open research feeds.
- **Frontend & Hygiene:** Clearing remaining ESLint warnings, accessibility polish, and new comparative visualizations.

### Run Checks Locally (Under 5 Minutes)

```bash
# Backend unit tests (offline, zero API keys required)
.venv/bin/pytest tests/ -q

# Keep hf_space/ mirror synced with climate_engine/
make sync

# Frontend typecheck, unit & TS↔Python parity tests
cd frontend && npx tsc --noEmit && npm test
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [`.github/PULL_REQUEST_TEMPLATE.md`](.github/PULL_REQUEST_TEMPLATE.md) before opening a PR.

---

## Engineering Quality & Quality Gates

Every push and pull request runs the CI pipeline (`.github/workflows/ci.yml`, GitHub Actions):

| Gate | What it enforces |
|------|------------------|
| `pytest tests/` (`635` collected tests) | Offline unit tests for mortality, WBGT/Burke blend, exact Stull (2011) wet-bulb, adaptation offsets, Landsat multi-swath WRS-2 selection, geocoding, dataset integrity, PDF generation, and replay parity (parquet-gated tests skip cleanly if R2 parquets are absent locally) |
| `examples/run_local_demo.py --check` | Runs the production `compute_city_projection()` engine offline on bundled real ERA5/CMIP6 fixtures and asserts physical invariants |
| `tests/test_science_formulas.py` | **Pins the scientific formulas** — β, AF cap, ΔT saturation, `V` bounds, wet-bulb < dry-bulb, Burke optimum at 13 °C, and the invariant that production mortality ≤ the un-saturated back-test at high ΔT |
| `scripts/check_hf_sync.py` | Fails CI if the **shared scientific core** drifts between `climate_engine/` and the `hf_space/` deployment mirror, so the live Space can never report different numbers than the audited repo |
| Frontend `tsc --noEmit` + `eslint` + `npm test` (`86` tests) + `next build` | Typecheck, lint, TS↔Python parity, MapLibre style-spec validation, P5–P95 LST scaling, URL/export tests, and production Next.js build |

> The `hf_space/` mirror is intentionally a **superset** of the root package — it
> adds the Agentverse/uAgents integration. Only the physics/services/validation
> files that produce published numbers are required to be byte-identical; the sync
> guard checks exactly that set.

## Accessibility

- **`prefers-reduced-motion`** fully respected — all CSS keyframe motion and the JS-driven auto-rotating hero are disabled for users who request reduced motion (`usePrefersReducedMotion` + a global media query).
- **Accessible dialogs** — auth modals use `role="dialog"`, `aria-modal`, labelled headings, **Escape-to-close, focus trap, and focus restoration** (`useModalA11y`).
- **Pause/stop/hide** — the rotating hero pauses on hover and keyboard focus (WCAG 2.2.2).
- **Labelled controls** — icon-only buttons carry `aria-label`; decorative SVGs are `aria-hidden`; the mobile nav exposes `aria-expanded`/`aria-controls`.
- **Contrast** — secondary/muted text colours raised toward WCAG AA on the near-black canvas.

## Regulatory Compliance, Limitation of Liability & Legal Disclaimer

**1 — Non-Binding Directional Screening Tool.** All outputs produced by the OpenPlanet Climate Risk Intelligence Engine — including but not limited to heat-attributable mortality estimates, economic damage projections, wet-bulb temperature trajectories, heatwave day counts, and H3 hex-grid risk scores — are *directional macro-scale proxies* derived from public scientific datasets and open APIs. They are not certified weather forecasts, audited engineering assessments, actuarial certifications, insurance underwriting opinions, credit ratings, or financial instruments of any kind. No output constitutes investment advice or a binding recommendation under any applicable jurisdiction.

**2 — Methodology Transparency & Known Constraints.** The mortality model applies the Gasparrini et al. (2017) global pooled β = 0.0801 coefficient as a cross-city macro-benchmarking constant (LOOCV-calibrated `S = ∞`, `AF_max = 0.65` across 20 all-cause events); city-specific Exposure-Response Functions are not computed. The OpenPlanet Composite Vulnerability Index (OP-CVI) is an original cross-city normalization proxy — not a reproduction of any certified vulnerability index. Headline ranges propagate 12-model NASA NEX-GDDP-CMIP6 v2.0 P10–P90 inter-model climate forcing (7-model CMIP6 HighResMIP live fallback only outside the cube); structural epidemiological and economic parameter uncertainty remains distinct. The 2011–2020 ERA5 Contemporary Non-Stationary Baseline is a deliberate design choice; outputs will differ from analyses using the WMO 30-year standard normal (1991–2020).

**3 — Data Lineage Transparency.** Every API response carries a `metadata.data_lineage` field recording whether values come from the verified offline cube (`openplanet_cube_cmip6_v2_12models` / `openplanet_cube_era5_wbt`) or live upstream APIs (`empirical_api`). When upstream climate or baseline data are unavailable and not present in the offline cube or R2 cache, the engine **fails closed with HTTP `503` (`ScientificDataUnavailableError`)** rather than substituting fabricated latitude-regression climate values.

**4 — Platform Independence.** The engine is deployable as a fully standalone Python/Docker service. `VERCEL_TUNNEL_URL` configures the Edge Proxy Anti-Throttling adapter required in shared-cloud production environments to bypass upstream API IP-range blocks. The proxy interface (`POST { target_url }`) is implementation-agnostic: Vercel Functions is the reference adapter, with Cloudflare Workers, AWS Lambda, and Nginx reverse proxy all serving as conforming drop-in replacements. Local and dedicated-IP deployments operate in direct mode without any proxy.

**5 — Zero Liability.** To the maximum extent permitted by applicable law, the authors and contributors accept zero civil or commercial liability for capital allocation decisions, portfolio actions, insurance pricing changes, public policy choices, or any consequential action taken in reliance on this engine's outputs. Users assume full responsibility for independent validation before any operational deployment.

**Open-Source Licensing:** MIT License. No warranty express or implied. See [LICENSE](LICENSE).

---

## Standards Compliance & Best Practices

OpenPlanet adheres to open geospatial, API, security, and accessibility standards:
- **Spatial & Data Formats:** `WGS84 / EPSG:4326`, `RFC 7946 GeoJSON`, `Uber H3` hexagonal spatial indexing, UTF-8 CSV, and `OpenAPI 3.0` (`/docs`, `/openapi.json`).
- **Climate Standards:** Copernicus `ERA5`, `WCRP CMIP6`, and `IPCC AR6` SSP2-4.5 / SSP5-8.5 reference pathways.
- **Web Accessibility & Security:** `WCAG 2.1` keyboard navigation, focus traps, `aria-label` controls, and `prefers-reduced-motion` support; `OWASP`-aligned Pydantic input validation, CORS/SSRF allowlisting, and rate limiting.
- **Principles for Digital Development:** Designed for openness, reuse, privacy-by-design (zero PII required), and equitable Global North/South precision.

---

## Security & Responsible Governance

- **Security Policy:** See [`SECURITY.md`](SECURITY.md) — report vulnerabilities privately to [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com) or [GitHub Security Advisories](https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/security/advisories).
- **Code of Conduct:** [Contributor Covenant Code of Conduct v2.1](CODE_OF_CONDUCT.md) — report incidents privately to [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com).
- **Contributing:** See [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Privacy Policy:** See [`PRIVACY.md`](PRIVACY.md) and [`/privacy`](https://www.openplanetrisk.com/privacy).
- **Child & User-Generated Content Safety:** OpenPlanet hosts **zero** user-generated public messaging, comments, or profiles, and collects no personal data from minors.

---

## How to Cite

If you use OpenPlanet Risk Intelligence in research, policy analysis, or software, please cite the repository via [`CITATION.cff`](CITATION.cff) or the reference technical report archived on Zenodo:

```bibtex
@misc{Goswami2026,
  author       = {Goswami, Aakash},
  title        = {{OpenPlanet Risk Intelligence} Urban Climate Risk Assessment: {Kolkata, India (SSP2-4.5, 2050 Baseline)}},
  year         = {2026},
  howpublished = {Zenodo},
  type         = {Report},
  doi          = {10.5281/zenodo.19341384}
}
```

## Licensing, Ownership & Data Attribution

- **Accountable Owner & Maintainer:** **Aakash Goswami** (*OpenPlanet Risk Intelligence*) — [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)
- **Software Code:** [MIT License](LICENSE) (`Copyright (c) 2026 Aakash Goswami`)
- **Documentation & Derived Open Outputs:** [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) (see [`DATA_LICENSE.md`](DATA_LICENSE.md))
- **Upstream Data Sources:** Copernicus C3S ERA5 (Copernicus License), WCRP CMIP6 (`CC-BY-4.0`), OpenStreetMap (`ODbL 1.0`), World Bank & UN Population Division (`CC-BY-4.0`), NASA POWER (Public Domain), Zenodo DOI [`10.5281/zenodo.19341384`](https://doi.org/10.5281/zenodo.19341384) (`CC-BY-4.0`).
