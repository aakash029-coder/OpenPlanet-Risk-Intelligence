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

OpenPlanet translates continental-scale atmospheric reanalysis and forward-projection datasets into city-scale physical climate risk indicators and human survival thresholds. It converts raw ERA5 climatology (2011–2020 analytical baseline with 1995–2024 decadal trend context) and CMIP6 ensemble projections into directly actionable screening metrics: heat-attributable mortality estimates, GDP-denominated direct economic damage proxies, and wet-bulb survivability assessments — rendered on Adaptive Uber H3 hex grids (Resolutions 7–9 by urban footprint) across 11,117 verified global urban centres (GHS-UCDB R2024A).

The system is designed for climate risk researchers, portfolio screening teams, and urban resilience analysts who require transparent, auditable, and reproducible directional calculations. Every output is traceable to a peer-reviewed source, a public dataset API, and an explicit formula. All outputs are macro-scale directional proxies and do not constitute certified financial instruments, engineering assessments, or regulatory filings.

---

## Three Core Views

### 1. Interactive Risk Dashboard

The primary interface presents an H3 hex-grid thermal risk map overlaid on a MapLibre vector basemap. Risk intensity is computed from the CMIP6 ensemble projection for the selected SSP and target year. The left panel provides:

- **Location search** with strict `"City, Country"` dropdown enforcement — the Generate Projection button is locked until an explicit dropdown selection is made, preventing free-text coordinate guessing.
- **Target year selector** (2030 · 2050). Projections are strictly capped at the validated CMIP6 horizon of 2050 — we do not extrapolate to 2075 or 2100.
- **Emission scenario selector** (SSP2-4.5 · SSP5-8.5).
- **Theoretical Mitigation Simulator** — directional canopy expansion and albedo (cool-roof) sliders that apply deterministic cooling offsets derived from Bowler et al. (2010) urban greening studies.

The right panel displays live risk metrics drawn exclusively from `ClimateDataContext` — the single source of truth populated by a single `/api/climate-risk` call:

| Metric | Formula source | Uncertainty display |
|--------|---------------|---------------------|
| Attributable Deaths | Gasparrini et al. (2017) AF = (RR−1)/RR · OP-CVI | Assumed screening bands (±15% deaths) |
| Economic Impact | Burke et al. (2018) + Dunne (2013)/Kjellstrom (2018) WBGT hybrid | Assumed screening bands (±8% direct economic loss) |
| Heatwave Days | ERA5 P95 threshold exceedance | — |
| Peak Tx5d | CMIP6 ensemble 5-day maximum temperature | — |

### 2. Deep Dive Research Tab

Full projection breakdown across the validated CMIP6 horizons (2030 and 2050) for the active city. Surfaces:

- Year-by-year projection table with survivability status classification (STABLE / DANGER / CRITICAL).
- Wet-bulb temperature trajectory with Sherwood & Huber (2010) 35 °C physiological ceiling annotation.
- Urban Heat Island intensity and grid stress factor trends.
- SSP scenario and mitigation parameter re-configuration without page navigation — context re-fetches and re-populates all metrics from the same global state.
- Optional AI narrative analysis (any OpenAI-compatible provider via `LLM_BASE_URL` — e.g. Ollama, vLLM, OpenAI, Groq — or deterministic zero-LLM scientific synthesis when unset).
- One-click Excel export of the full 4-sheet actuarial model.
- **One-click research-grade PDF report** — an academic-styled (Times-Roman) document with abstract, baseline climatology, projection tables, **vector charts** (heatwave-days bars, temperature/wet-bulb trajectory), the live hex-map figure, mortality/economic/wet-bulb sections, methodology, and numbered references. Generated client-side; **only verified fields are rendered** — missing data is omitted, never fabricated, and the map figure is included only when a real canvas capture succeeds.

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

**Source:** CMIP6 high-resolution two-model ensemble via the Open-Meteo Climate API.

| Horizon | Model | Resolution | Method |
|---------|-------|-----------|--------|
| 2030 | MRI-AGCM3-2-S + MPI-ESM1-2-XR | ~20–50 km | Bias-corrected CMIP6 delta downscaling |
| 2050 | MRI-AGCM3-2-S + MPI-ESM1-2-XR | ~20–50 km | Bias-corrected CMIP6 delta downscaling |

The two-model ensemble weight is equal (0.5 / 0.5). MRI-AGCM3-2-S is selected for its superior resolution in tropical and monsoon-affected urban biomes. MPI-ESM1-2-XR provides the broader ensemble anchor for mid-latitude regions.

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
Deaths = Pop × (DR / 1000) × (HW / 365) × AF × OP-CVI

where:
  Pop    = scaled metropolitan population (GeoNames + UN Population Division)
  DR     = crude death rate per 1,000 (World Bank WDI API; WHO fallback)
  HW     = projected heatwave days for target year
  AF     = attributable fraction = (RR − 1) / RR
  RR     = relative risk = exp(β × ΔT)
  β      = 0.0801  [Gasparrini et al. 2017 global pooled mean — applied as a
           cross-city macro-benchmarking constant; city-specific ERFs not computed]
  ΔT     = peak_Tx5d − ERA5_P95_threshold
  OP-CVI = OpenPlanet Composite Vulnerability Index (see below)
```

**OpenPlanet Composite Vulnerability Index (OP-CVI)** is a cross-city macro-benchmarking proxy constructed from three independent socioeconomic axes:
- **Wealth proxy** — inverse of GDP per capita (AC adoption and cooling infrastructure access).
- **Age structure** — cohorts aged 65+ carry a **3.2× physiological sensitivity weight** derived from Gasparrini et al. (2017) age-stratified supplementary analysis.
- **Health system capacity** — physicians per 1,000 persons (World Bank SH.MED.PHYS.ZS).

The OP-CVI multiplicative composite is an original OpenPlanet cross-city normalization index designed for comparative portfolio screening. It is not a direct reproduction of any single published vulnerability index. All three dimensions are pulled live from the World Bank API at query time, with the pre-computed `socio_vault.json` as the structured fallback.

### Step 5 — Econometrics

**Source:** Burke, Hsiang & Miguel (2018), *Nature* + International Labour Organization (2019).

The engine implements a **bipartite economic damage model** that separately addresses two distinct loss channels:

**Channel A — Macro growth penalty (Burke et al. 2018):**
```
Burke_penalty = 0.0127 × (T_mean − 13.0)² / 100
```
Applied to the full GDP stock. The 13 °C global optimal temperature and the 0.0127 quadratic coefficient are taken directly from Burke et al. (2018) Table S3 (global sample, all-year model).

**Channel B — Heat-shock labour productivity loss (ILO 2019):**
```
ILO_fraction = (HW_days / 365) × 0.40 × 0.20
```
The 0.40 outdoor labour share and 0.20 per-day productivity loss floor are from ILO (2019) Annex Table A4, applied strictly during projected heatwave days.

**Combined loss:**
```
Total_Loss = GDP × (Burke_penalty + ILO_fraction)
```

Metropolitan GDP is estimated as national GDP per capita × urban population × urban productivity ratio. This is a directional actuarial proxy, not audited financial reporting.

### Step 6 — Spatial Architecture

**Source:** Uber H3 geospatial indexing library at Resolution 9.

The city boundary is polyfilled using Adaptive Uber H3 hex grids (Resolutions 7–9 scaled dynamically by urban footprint; r9 avg. hexagon area ≈ 0.1053 km², r8 ≈ 0.737 km², r7 ≈ 5.16 km²). Each hex cell is assigned a thermal risk weight derived from the ERA5 P95 temperature relative to global baselines, the CMIP6 projected anomaly, and a distance-decay urban heat island function anchored at the geocoded city centroid.

**Spatial scope note:** Risk calculations are computed at the city centroid and projected outward via a spatial decay model. The hex grid provides a city-scale risk surface for visual orientation; it does not represent independent sub-cell temperature measurements. ERA5 native resolution is ~31 km and CMIP6 native resolution is ~20–50 km — H3 Resolutions 7–9 exceed the source data resolution and should be understood as a spatial indexing framework, not a measurement grid.

The resulting hex grid is rendered client-side via DeckGL `H3HexagonLayer` with a continuous green → yellow → orange → red colour ramp mapped to [0.0, 1.0] normalized risk. When mitigation sliders are active, hex risk weights are scaled by `max(0.1, 1 − cooling_factor × 0.08)` — display-only approximation, does not feed mortality or economic calculations.

---

## Quickstart

### Prerequisites

| Tool | Required Version |
|------|-----------------|
| Python | ≥ 3.11 |
| Node.js | ≥ 20 LTS |
| Git | any recent version |

### Platform Independence & Configuration
- **LLM (optional):** Configure via `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (OpenAI-compatible; supports Ollama/vLLM/OpenRouter/Groq). Core calculations work without AI.
- **Historical weather:** Providers configurable via env; falls back across Open-Meteo/Weatherstack/Meteostat/Visual Crossing/NASA POWER.
- **Maps:** Set `NEXT_PUBLIC_MAP_STYLE_URL` for custom/self-hosted MapLibre styles (Protomaps/PMTiles supported). Attribution is shown.
- **Analytics:** Set `NEXT_PUBLIC_GA_ID` and require explicit consent (disabled by default).
- **Auth:** Configure Google/Keycloak/Authentik/generic OIDC via env vars (optional).
- **Contact:** Use `/api/contact` with configurable delivery (webhook/Resend/Formspree); no secrets exposed to frontend.
- **Docker:** Generic containerization available; no hard dependency on Vercel or Hugging Face. See [docs/PLATFORM_INDEPENDENCE.md](docs/PLATFORM_INDEPENDENCE.md).

---

### 1. Clone the repository

```bash
git clone https://github.com/aakash029-coder/openplanet-climate.git
cd openplanet-climate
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
openplanet-climate/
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
| `POST` | `/api/climate-risk` | Full CMIP6 projection set for a coordinate — the canonical data source for all UI tabs |
| `POST` | `/api/predict` | Dashboard simulation — hex grid, charts, AI analysis, historical eras |
| `POST` | `/api/research-analysis` | Optional LLM or deterministic narrative risk analysis (`LLM_BASE_URL` / zero-key fallback) |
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
| Burke M. et al. (2018). *Nature.* | Macroeconomic damage function, T_optimal = 13 °C |
| ILO (2019). *Working on a Warmer Planet.* | Labour productivity heat-stress loss |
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
> The back-test below isolates the **near-threshold, un-saturated** Gasparrini
> response (`RR = exp(β·ΔT)`, no ΔT saturation, no attributable-fraction cap) to
> validate the raw β coefficient against single acute events. The **production
> engine** (`physics._gasparrini_mortality`, used by the live API and UI) extends
> this with a saturating ΔT (6 °C asymptote) and an AF cap of 0.35, because an
> unbounded per-day relative risk applied across a whole projected season is not
> physical. **For the same large ΔT, the production engine returns a *lower, more
> conservative* number than the table below** — this invariant is enforced by
> `tests/test_science_formulas.py`. The two regimes (single acute event vs.
> chronic annual projection) are intentionally distinct, not a discrepancy.

### Full Benchmark — 5 Historical Heatwave Events

```
python -m climate_engine.validation.run_all
```

| Event | Duration | Observed | Unsaturated Acute Benchmark | Production Saturated Model |
|-------|----------|----------|-----------------------------|----------------------------|
| Andhra Pradesh, India 2015 | 12 days | ~4,620† | 5,075 (**+9.8%**) | **3,533 (−23.5%)** |
| England, UK 2022 | 5 days | ~3,271 | 2,725 (**−16.7%**) | **1,788 (−45.3%)** |
| Moscow, Russia 2010 | 44 days | ~11,300 | 8,104 (**−28.3%**) | **5,105 (−54.8%)** |
| Paris, France 2003 | 9 days | ~4,500 | 1,196 (**−73.4%**) | **680 (−84.9%)** |
| Chicago, USA 1995 | 5 days | ~739 | 184 (**−75.1%**) | **126 (−82.9%)** |

† ICMR excess mortality estimate. Official NDMA attributed count: ~2,500 (significant undercount due to cause-of-death attribution gap in India's civil registration system).

**Production saturated model: 2 of 5 events stay within 2× of observed** (Andhra Pradesh 2015, England 2022); Moscow 2010 (−54.8%), Paris 2003 (−84.9%), and Chicago 1995 (−82.9%) undershoot by more than 50%. The unsaturated acute benchmark stays within ±30% on 3 of 5 events (mean absolute error: 41%).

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

## Relevance to UN Sustainable Development Goals (SDGs)

OpenPlanet is designed as a digital public good directly advancing two core United Nations Sustainable Development Goals:

### SDG 13: Climate Action
- **Target 13.1 — Strengthen resilience and adaptive capacity to climate-related hazards:** Provides city-scale physical climate risk projections, wet-bulb survivability indexes ($T_{wb} \ge 35^\circ\text{C}$ caps), and extreme heat exposure metrics (WMO Tx5d / ETCCDI TXx) across any global coordinate, allowing decision-makers to identify compound heat vulnerabilities before crisis events occur.
- **Target 13.2 — Integrate climate change measures into policies, strategies, and planning:** Delivers auditable 4-sheet analytical models and intervention simulations (urban tree canopy expansion and surface albedo modification) to evaluate the cooling efficacy and mortality reduction of municipal adaptation plans.
- **Target 13.3 — Improve education, awareness-raising and human and institutional capacity:** Exposes every equation, input parameter, and confidence interval transparently inside the UI, with open academic methodology documentation and direct JSON/CSV/GeoJSON downloads for universities, journalists, and planners.

### SDG 11: Sustainable Cities and Communities
- **Target 11.5 — Reduce mortality and economic losses from disasters, protecting vulnerable populations:** Translates raw climate data (ERA5 reanalysis and CMIP6 ensembles) into localized epidemiological mortality estimates (Gasparrini et al. 2017) and labor productivity impacts (Burke et al. 2018 / ILO 2019) weighted by the OpenPlanet Composite Vulnerability Index (OP-CVI).
- **Target 11.b — Implement integrated adaptation and resilience policies in human settlements:** Provides an open-source, keyless, and platform-independent intelligence platform freely available to municipal planners, researchers, and civil society without subscription costs or vendor lock-in.

### SDG 3: Good Health and Well-Being
- **Target 3.d — Strengthen early warning, risk reduction and management of national and global health risks:** Quantifies heat-attributable excess mortality risk and lethal wet-bulb temperature exceedance (`≥31°C–35°C`) alongside healthcare capacity normalization (`OP-CVI`) across developing and developed cities alike.

### Demonstrated Capabilities vs Real-World Deployment Status
- **Empirical Validation:** 422 automated engine tests, 21 frontend validation tests, 25 reference cities across all major Köppen climate zones (221/221 field checks passed in [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md)), and 5 historical heatwave back-tests (Paris 2003, Chicago 1995, Moscow 2010, India 2015, England 2022).
- **Prospective Public Sector Use Cases:** Climate resilience screening for municipal heat action plans, academic spatial vulnerability mapping, and regional climate adaptation prioritization.
- **Transparent Adoption Disclosure:** OpenPlanet is an open-source screening and research platform. The project does **not** claim completed formal municipal pilots, sovereign government partnerships, or verified population-level mortality reductions in live field operations. All outputs remain non-binding directional research proxies.

---

## Engineering Quality & Quality Gates

Every push and pull request runs the CI pipeline (`.github/workflows/main.yml`, free GitHub Actions):

| Gate | What it enforces |
|------|------------------|
| `pytest tests/` | Offline unit tests for geocoding, climate-zone detection, and H3 spatial helpers |
| `tests/test_science_formulas.py` | **Pins the scientific formulas** — β, AF cap, ΔT saturation, OP-CVI bounds, wet-bulb < dry-bulb, Burke optimum at 13 °C, and the invariant that production mortality ≤ the un-saturated back-test at high ΔT |
| `validation/run_all` | Re-reproduces all 5 historical heatwave back-tests on every run |
| `scripts/check_hf_sync.py` | Fails CI if the **shared scientific core** drifts between `climate_engine/` and the `hf_space/` deployment mirror, so the live Space can never report different numbers than the audited repo |
| Frontend `tsc --noEmit` + `eslint` + `next build` | Typecheck, lint, and production build of the Next.js app |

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

**2 — Methodology Transparency & Known Constraints.** The mortality model applies the Gasparrini et al. (2017) global pooled β = 0.0801 coefficient as a cross-city macro-benchmarking constant; city-specific Exposure-Response Functions are not computed. The OpenPlanet Composite Vulnerability Index (OP-CVI) is an original cross-city normalization proxy — not a reproduction of any certified vulnerability index. Assumed screening bands (±15% deaths, ±8% direct economic loss) are scaling constants for directional range display, not statistically derived confidence intervals. The 2011–2020 ERA5 Contemporary Non-Stationary Baseline is a deliberate design choice; outputs will differ from analyses using the WMO 30-year standard normal (1991–2020).

**3 — Data Lineage Transparency.** Every API response carries a `metadata.data_lineage` field. When this reads `"statistical_fallback"`, a latitude-based piecewise regression was substituted for one or more upstream API calls (Copernicus C3S ERA5 or Open-Meteo CMIP6) that timed out or returned an error. Fallback outputs carry materially higher uncertainty and must be treated as indicative order-of-magnitude estimates only.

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

- **Security Policy:** See [`SECURITY.md`](SECURITY.md) — report vulnerabilities privately to [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com) or [GitHub Security Advisories](https://github.com/aakash029-coder/openplanet-climate/security/advisories).
- **Code of Conduct:** [Contributor Covenant Code of Conduct v2.1](CODE_OF_CONDUCT.md) — report incidents privately to [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com).
- **Contributing:** See [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Privacy Policy:** See [`PRIVACY.md`](PRIVACY.md) and [`/privacy`](https://www.openplanetrisk.com/privacy).
- **Child & User-Generated Content Safety:** OpenPlanet hosts **zero** user-generated public messaging, comments, or profiles, and collects no personal data from minors.

---

## Licensing, Ownership & Data Attribution

- **Accountable Owner & Maintainer:** **Aakash Goswami** (*OpenPlanet Risk Intelligence*) — [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)
- **Software Code:** [MIT License](LICENSE) (`Copyright (c) 2026 Aakash Goswami`)
- **Documentation & Derived Open Outputs:** [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) (see [`DATA_LICENSE.md`](DATA_LICENSE.md))
- **Upstream Data Sources:** Copernicus C3S ERA5 (Copernicus License), WCRP CMIP6 (`CC-BY-4.0`), OpenStreetMap (`ODbL 1.0`), World Bank & UN Population Division (`CC-BY-4.0`), NASA POWER (Public Domain), Zenodo DOI [`10.5281/zenodo.19340991`](https://doi.org/10.5281/zenodo.19340991) (`CC-BY-4.0`).
