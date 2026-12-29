# OpenPlanet Risk Intelligence — DPGA Pre-Submission Readiness Report

**Prepared for:** Digital Public Goods Alliance (DPGA) DPG Standard Eligibility & Nomination Review  
**Owner & Accountable Steward:** Aakash Goswami (`aakash@openplanetrisk.com`)  
**Production URL:** `https://www.openplanetrisk.com`  
**Repository:** Open-Source Software (`MIT License`) & Open Data/Documentation (`CC-BY-4.0`)  

---

## Executive Readiness Summary

All **9 indicators** of the **DPG Standard** have been audited across `climate_engine/`, `frontend/`, `hf_space/`, governance files, and deployment manifests. The platform compiles cleanly, runs 100% of core climate analysis without any proprietary API keys or external cloud lock-in, exports non-proprietary open formats (`JSON`, `CSV`, `RFC 7946 GeoJSON`), and passes automated backend, historical backtest, Hugging Face sync, frontend unit tests, TypeScript checks, production build, and multi-viewport headless Chromium checks.

---

## 9-Indicator Compliance Matrix

| # | DPG Standard Indicator | Status | Evidence & Exact Implementation |
|---|------------------------|--------|---------------------------------|
| **1** | **Relevance to Sustainable Development Goals (SDGs)** | **PASS** | Aligned with **SDG 13.1** (resilience and adaptive capacity to climate-related hazards), **SDG 13.3** (climate education, early warning, and institutional capacity), **SDG 11.b** (integrated urban adaptation planning), and **SDG 3.d** (health risk early warning and management). Documented in `README.md` and `https://www.openplanetrisk.com/about`. |
| **2** | **Use of Approved Open Licenses** | **PASS** | • Code: **MIT License** (`LICENSE`, OSI-approved)<br>• Documentation & Derived Outputs: **CC-BY-4.0** (`DATA_LICENSE.md`, export schemas)<br>• Upstream Datasets Attributed: Copernicus ERA5 (Copernicus License), CMIP6/WCRP (`CC-BY-4.0`), OpenStreetMap (`ODbL 1.0`), World Bank (`CC-BY-4.0`), NASA POWER (Public Domain), Zenodo DOI `10.5281/zenodo.19341384`. Verified `frontend/public/` visual assets are watermark-free. |
| **3** | **Clear Ownership** | **PASS** | Consistently declared across `LICENSE`, `README.md`, `DATA_LICENSE.md`, `SECURITY.md`, `/about`, `/terms`, and `/privacy`: **Aakash Goswami** (`aakash@openplanetrisk.com`, GitHub security advisories & stewardship channel). |
| **4** | **Platform Independence** | **PASS** | • **Zero mandatory lock-in:** Runs locally and in Docker with `GROQ_API_KEY`, `LLM_API_KEY`, `VERCEL_TUNNEL_URL`, `SUPABASE_*`, and `NEXT_PUBLIC_GA_ID` all unset (verified live via `uvicorn` + `next start` HTTP `200` on `/api/predict`).<br>• **Configurable Open Alternatives:** OpenAI-compatible `LLM_BASE_URL` (e.g., Ollama / vLLM) + deterministic fallback; `NEXT_PUBLIC_MAP_STYLE_URL` supports OpenFreeMap (`https://tiles.openfreemap.org/styles/dark`), Protomaps PMTiles, and self-hosted OSM vector tiles.<br>• **One-Command Self-Hosting:** `docker-compose.yml` + `Dockerfile` + `frontend/Dockerfile` + `.env.example` (zero cloud SaaS requirements). |
| **5** | **Documentation & Non-Proprietary Open Data Extraction** | **PASS** | • Full technical documentation in `README.md`, `CONTRIBUTING.md`, `docs/PLATFORM_INDEPENDENCE.md`, FastAPI OpenAPI docs, and `https://www.openplanetrisk.com/methodology`.<br>• **Live Open Data Export:** `frontend/src/lib/exportOpenData.ts` + `Export data` menu on `/dashboard` downloads **JSON (`openplanet-climate-export/v1`)**, **RFC 4180 CSV**, and **RFC 7946 GeoJSON Polygon FeatureCollection** (Uber H3 r9 cells in WGS84), alongside `.xlsx` workbook export in `/methodology`. |
| **6** | **Mechanism for Extracting Data** | **PASS** | Automated client-side open extraction from `/dashboard` (`Export data` -> `.json`, `.csv`, `.geojson` with `CC-BY-4.0` & CRS metadata) and server-side HTTP JSON endpoints (`/api/predict`, `/api/climate/risk`, `/health`). Verified live downloads in headless Chromium (Paris `1,118` H3 polygon features cleanly exported). |
| **7** | **Adherence to Privacy & Applicable Laws** | **PASS** | • Core climate intelligence and open exports work **without authentication, accounts, or PII**.<br>• Strict opt-in analytics (`AnalyticsConsent.tsx`, disabled by default; `NEXT_PUBLIC_GA_ID` empty = no script loaded).<br>• Coordinate/location inputs are disassociated from identities; bounded TTL cache (`climate_engine/data/cache/`).<br>• GDPR & India DPDP Act 2023 alignment documented on `/privacy`. |
| **8** | **Adherence to Standards & Best Practices** | **PASS** | • **Spatial & Climate Standards:** WGS84 (`EPSG:4326`), RFC 7946 GeoJSON, Uber H3 (`r9`), RFC 4180 CSV, OpenAPI 3.0, IPCC AR6 SSPs (`SSP2-4.5` / `SSP5-8.5`), Copernicus ERA5, CMIP6.<br>• **Accessibility & Engineering:** WCAG 2.1 AA contrast & keyboard navigation (`Escape`, ARIA menus/labels), `0` horizontal overflow across `390×844` / `1280×800` / `1440×900`, `449` pytest unit tests + `5/5` historical backtests within 2× + `42` frontend unit tests + TypeScript strict check. |
| **9** | **Do No Harm by Design** | **PASS** | • **Security & Governance:** `SECURITY.md` (48h ack / 7d triage SLA), `CODE_OF_CONDUCT.md`, Pydantic v2 input validation, SlowAPI rate limiting, SSRF host allowlists, security headers (HSTS, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).<br>• **Scientific Boundaries:** Explicit non-clinical, non-actuarial, pre-2050 scenario-only disclaimers in UI (`/dashboard`, `/methodology`, `/about`, `/terms`) plus confidence intervals (`±15%` mortality, `±8%` economics) and documented acute-shock residuals.<br>• **Zero Minors / UGC Exposure:** No user-generated content social feeds, user directories, or child-targeted data collection. |

---

## Copy-Paste Answers for DPGA Eligibility Tool & Nomination Form

### 1. Project Name & Summary
- **Name:** OpenPlanet Risk Intelligence
- **Tagline:** Open-source physical urban climate risk intelligence engine combining Copernicus ERA5 historical baselines, CMIP6 ensembles, and peer-reviewed heat-mortality/economic impact models at Uber H3 resolution.
- **Website:** `https://www.openplanetrisk.com`

### 2. Primary SDG Alignment
- **Primary:** SDG 13 (*Climate Action*) — Targets **13.1** (Strengthen resilience and adaptive capacity to climate-related hazards) and **13.3** (Improve education, awareness-raising and human and institutional capacity on climate change mitigation, adaptation, impact reduction and early warning).
- **Secondary:** SDG 11 (*Sustainable Cities and Communities*, Target **11.b**) and SDG 3 (*Good Health and Well-Being*, Target **3.d**).

### 3. Licensing & Content Disclosure
- **Software License:** MIT License (`https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/blob/main/LICENSE` / root `LICENSE`)
- **Documentation & Exported Open Data License:** Creative Commons Attribution 4.0 International (`CC-BY-4.0`, `DATA_LICENSE.md`)
- **Upstream Datasets & Attributions:** Copernicus C3S ERA5 (Copernicus License), WCRP CMIP6 (`CC-BY-4.0`), OpenStreetMap (`ODbL 1.0`), World Bank Development Indicators (`CC-BY-4.0`), NASA POWER (Public Domain), Zenodo calibration archive DOI `10.5281/zenodo.19341384`.

### 4. Platform Independence Declaration
OpenPlanet has zero mandatory proprietary dependencies. Both the FastAPI physics backend (`uvicorn climate_engine.api.main:app`) and Next.js frontend run standalone via `docker compose up --build` (or bare Node.js + Python) with all optional cloud/LLM/analytics keys unset (`LLM_API_KEY=""`, `GROQ_API_KEY=""`, `NEXT_PUBLIC_GA_ID=""`, `VERCEL_TUNNEL_URL=""`). Optional LLM synthesis supports any OpenAI-compatible open endpoint via `LLM_BASE_URL` (e.g., Ollama/vLLM) and falls back deterministically in under 3s if unset or unreachable. Map styles are overridable via `NEXT_PUBLIC_MAP_STYLE_URL` to use OpenFreeMap, Protomaps PMTiles, or self-hosted OSM vector tiles.

### 5. Privacy, Illegal Content, & Child Protection Disclosure (Do No Harm)
OpenPlanet processes only city names/coordinates and climate scenario parameters (`year`, `ssp`) to query meteorological archives; it requires **no user account, login, or personally identifiable information (PII)** for core analysis or open data downloads (`JSON`, `CSV`, `GeoJSON`). Optional Google Analytics is disabled by default (`AnalyticsConsent.tsx`) and omitted unless explicitly configured and opted in. OpenPlanet does **not** host user-generated content (UGC) feeds, public user profiles, or features directed at minors (`<18`). Vulnerabilities are handled via `SECURITY.md` (`aakash@openplanetrisk.com` / GitHub Security Advisories), and explicit scientific disclaimers clarify that model estimates (capped at 2050) are not emergency alerts, clinical advice, or actuarial underwriting.

### 6. Open Standards & Data Portability
All outputs conform to open geospatial and data interchange standards (`WGS84 / EPSG:4326`, `RFC 7946 GeoJSON`, `Uber H3 r9`, `RFC 4180 CSV`, `JSON`, `OpenAPI 3.0`, `IPCC AR6 / CMIP6 / ERA5`). Users can inspect exact derivations inside the UI (`Show derivation`) and download complete metrics and per-hexagon spatial geometries in one click without registration or API paywalls.
