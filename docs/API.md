# OpenPlanet Climate Engine — API Reference (`v2.4.0`)

Base URL (local): `http://localhost:7860`  
Interactive docs: `GET /docs` (Swagger UI) · `GET /redoc` (ReDoc) · `GET /openapi.json` (raw OpenAPI 3.0 schema)

> **All outputs are directional macro-scale screening proxies** derived from public datasets and peer-reviewed equations — not certified weather forecasts, actuarial certifications, or financial instruments. See the [Legal Disclaimer](../README.md#regulatory-compliance-limitation-of-liability--legal-disclaimer).

---

## Conventions & Error Contract

- **Content-Type:** `application/json` for all `POST` endpoints.
- **Request tracing:** every response carries `X-Request-ID`.
- **Rate limiting:** per-client limits enforced via `slowapi` (default `100/minute`, tightened to `12/minute` on `/api/export/pdf`). Returns `429` with `Retry-After`.
- **Client-fetch relay (`429`):** on cache misses outside the offline 11,117-city cube when upstream Open-Meteo returns HTTP `429`, `/api/compute` and `/api/predict` return structured JSON containing `code: "CLIENT_FETCH_REQUIRED"` plus the exact `cmip6_url` and `era5_url` so browsers may fetch CORS-enabled Open-Meteo directly and resubmit via `client_climate_payload`.
- **Fail-closed (`503`):** when required upstream climate or baseline mortality data are unavailable and absent from the offline cube or cache, core simulation endpoints raise `ScientificDataUnavailableError` and return **HTTP `503`** rather than substituting fabricated climate regressions.
- **Primary climate ensemble:** offline **12-model NASA NEX-GDDP-CMIP6 v2.0** daily downscaled cube (`0.25°`, native `SSP2-4.5` / `SSP5-8.5`, 2030/2040/2050, P50 median with true inter-model P10–P90 spread). Outside the `25 km` cube snap radius, beyond `2050`, or for `SSP1-2.6`, the engine falls back to the **7-model Open-Meteo CMIP6 HighResMIP** ensemble (`≥ 5/7` quorum).
- **Mitigation inputs:** `canopy` / `coolRoof` (`0–100`) apply biome- and water-stress-constrained dry-bulb and humidity-dampened wet-bulb cooling **directly to physical model inputs** before re-evaluating heatwave days, mortality, economic loss, and survivability.
- **Data lineage:** responses include `metadata.data_lineage` (`empirical_api` for live/cube runs) and per-projection `source` tags (`openplanet_cube_cmip6_v2_12models` or HighResMIP fallback).

---

## Core Endpoints

### `POST /api/compute` *(Canonical Unified Simulation)*

Fast, deterministic numbers-only endpoint powering the Dashboard, Deep Dive, and Compare views (no LLM call; strict coordinate lookup; bounded in-memory LRU cache with single-flight coalescing).

**Request (`PredictionRequest`):**

```json
{
  "city": "Delhi, India",
  "lat": 28.6139,
  "lng": 77.2090,
  "ssp": "SSP2-4.5",
  "year": "2050",
  "canopy": 0,
  "coolRoof": 0
}
```

| Field | Type | Notes |
|-------|------|-------|
| `city` | string | `"City, Country"` label |
| `lat`, `lng` | float | WGS84 decimal degrees (`strict_coords=True`) |
| `ssp` | string | `"SSP2-4.5"` (default) or `"SSP5-8.5"` |
| `year` | string | `"2030"`, `"2040"`, or `"2050"` (validated horizon cap) |
| `canopy`, `coolRoof` | float | Urban canopy & cool-roof albedo offsets (`0–100`, capped by city feasibility) |
| `client_climate_payload` | object (optional) | Browser-fetched Open-Meteo payload for write-through `429` recovery |

**Response (`SimulationResponse`):** includes `resolvedLocation`, `projections[]` (with P10–P90 bounds, `source`, `n_models`, and `audit_trail`), `adaptation_presets` (`baseline` / `partial` / `max_feasible`), `display_contract`, `hexGrid[]`, `charts`, `historicalEras`, and `metadata`.

---

### `POST /api/predict`

Backward-compatible simulation endpoint returning the full `SimulationResponse` payload (same schema as `/api/compute`).

### `POST /api/climate-risk`

Coordinate-first projection endpoint accepting `lat`, `lng`, `ssp`, `canopy_offset_pct`, `albedo_offset_pct`, `elevation` (optional), and `location_hint`. Evaluates `year=2050` with `include_hex=True`, `include_ai=False`, `strict_coords=True`.

---

## Spatial & Earth Observation Endpoints

### `GET /api/spatial-grid`

Query params: `city`, `lat`, `lng`, `res` (`6–9`, default `8`). Returns water-masked, **ESA WorldCover 10 m (2021 v200)** land-cover-scored adaptive Uber H3 cells inside the offline **EC JRC GHS-UCDB R2024A** urban polygon. Cached (`Cache-Control: public, max-age=86400`).

### `GET /api/thermal-lst`

Query params: `city`, `lat`, `lng`, `res` (`6–9`, default `8`). Isolated diagnostic endpoint serving observed **NASA/USGS Landsat 8 & 9 Collection 2 Level-2 (`lwir11`)** Land Surface Temperature (`°C`) per H3 cell via Planetary Computer STAC (greedy multi-swath WRS-2 coverage). Always returns HTTP `200` with `{"available": false, ...}` on cloud cover, timeout, or upstream unavailability.

### `GET /api/cities/search`

Query params: `q`, `limit` (default `10`). Offline autocomplete over all 11,117 GHS-UCDB R2024A urban centres (zero external geocoding).

### `GET /v1/city`

Query params: `name` or (`lat`, `lng`). Returns the full GHS-UCDB R2024A urban profile, multi-hazard indicators, and adaptation slider feasibility caps.

---

## Export & Optional Narrative Analysis Endpoints

### `POST /api/export/pdf`

Generates a 12-page A4 WeasyPrint PDF dossier directly from canonical backend physics (`Dashboard === Excel === PDF` parity). Accepts `city`, `lat`, `lng`, `year` (`2030 | 2040 | 2050`), `ssp`, `canopy_pct`, `cool_roof_pct`, `discount_rate` (`0 | 3 | 5`), optional map data URLs, `share_url` (`https://` or localhost), and up to `4` `compare_cities`. Protected by a `12/minute` rate limit and concurrency semaphore (max `2` concurrent renders).

### `POST /api/analyst-summary`
### `POST /api/research-analysis`
### `POST /api/compare-analysis`

Optional narrative synthesis endpoints configured via provider-neutral OpenAI-compatible env vars:
- `LLM_BASE_URL` (e.g., Ollama, vLLM, OpenAI, OpenRouter, Groq)
- `LLM_API_KEY`
- `LLM_MODEL`

When unset or unreachable, all three degrade cleanly to deterministic zero-LLM scientific prose. Core numerical endpoints never require an LLM.

---

## Health & Schema

- `GET /health` — Liveness probe returning `200 {"status": "ok"}`.
- `GET /docs`, `GET /redoc`, `GET /openapi.json` — Live FastAPI schema documentation.

## Error Shape

```json
{
  "detail": "Scientific Data Unavailable: ...",
  "status_code": 503
}
```
