# Architecture — OpenPlanet Risk Intelligence

OpenPlanet is a single-source-of-truth physical climate risk platform combining a Python/FastAPI physics engine with a Next.js App Router frontend, MapLibre GL H3 mapping, and auditable PDF/Excel exports.

## System Data Flow

```text
+-------------------------------------------------------------------------+
| Upstream Scientific & Spatial Data                                      |
|  - Copernicus ERA5 (2011-2020 baseline; 1995-2024 historical eras)      |
|  - CMIP6 HighResMIP 2-model mean (MRI-AGCM3-2-S, MPI-ESM1-2-XR)         |
|  - EC JRC GHS-UCDB R2024A (11,117 cities, R2 parquet)                   |
|  - WRI Aqueduct 4.0 | World Bank WDI | UN WPP | WHO GHO | OSM (ODbL)    |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
| Canonical Backend Engine  (climate_engine/api/compute.py)               |
|  compute_city_projection()                                              |
|   ├── physics/climate_intelligence.py  (Koppen biome & cooling caps)    |
|   ├── physics/mortality.py             (Gasparrini 2017, sat. 6°C/35%)  |
|   ├── physics/economics.py             (Burke 2018 + WBGT erf blend)    |
|   ├── physics/wetbulb.py               (Co-occurring Stull 2011 + dWBT) |
|   ├── physics/hex_grid.py              (OSM polygon -> Uber H3 r7-r9)   |
|   └── physics/audit.py                 (Formula & variable audit trail) |
+------------------------------------+------------------------------------+
                                     |
                 FastAPI Routes (/api/compute, /api/predict,
                 /api/climate-risk, /api/analyst-summary, /api/geocode-search)
                                     |
                                     v
+-------------------------------------------------------------------------+
| Next.js App Router Frontend  (frontend/src/)                            |
|  - /api/engine server proxy (AbortController + in-memory cache)         |
|  - ClimateDataContext (shared city state & adaptation sliders)          |
|  - Shared parity libs: adaptationPhysics.ts, assumedBands.ts,           |
|    statusThresholds.ts, urlState.ts                                     |
|  - Views: Dashboard (MapLibre H3), Deep Dive, Compare, Methodology      |
|  - Exports: JSON / CSV / GeoJSON / PDF / Excel (canonical backend vals) |
+-------------------------------------------------------------------------+
```

## Repository Layout

```text
openplanet-climate/
├── climate_engine/           # Canonical Python scientific & API package
│   ├── api/
│   │   ├── compute.py        # Single source of truth: compute_city_projection()
│   │   ├── errors.py         # ScientificDataUnavailableError (strict HTTP 503)
│   │   ├── main.py           # FastAPI app factory & OpenAPI metadata (/docs)
│   │   ├── schemas.py        # Pydantic request/response contracts
│   │   ├── physics/          # Pure, testable scientific equations
│   │   └── routers/          # HTTP route handlers (predict, climate, analysis, asi)
│   ├── science/              # Assumed bands JSON/loader & 5-regime lookup
│   ├── services/             # ERA5/CMIP6 fetchers, UCDB store, optional LLM narrative
│   ├── data/                 # Tracked vaults (socio_vault.json) & local parquet
│   └── validation/           # 5 historical heatwave backtest scripts
├── hf_space/                 # Exact mirror of climate_engine/ for HF Spaces deploy
├── frontend/                 # Next.js 16 + TypeScript + Tailwind + MapLibre GL
│   ├── src/app/              # App Router pages (/, /discover, /dashboard, /methodology,
│   │                         #   /about, /support, /privacy, /terms, error, not-found)
│   ├── src/components/       # Dashboard, Deep Dive, Compare, Methodology, PDF & Excel
│   ├── src/context/          # ClimateDataContext (shared state & AbortController guards)
│   ├── src/lib/              # Shared physics parity, URL state, formatting, thresholds
│   └── tests/                # Node test runner suites (parity, URL, search, exports)
├── scripts/                  # Audit, sync, deploy, and offline replay utilities
├── tests/                    # Offline pytest suite + recorded upstream fixtures
├── Makefile                  # Developer shortcuts (make help)
└── pyproject.toml            # Python packaging, pytest, and ruff configuration
```

## Single-Source-of-Truth Parity Contract

Every headline metric MUST stay aligned across all four layers:

| Concern | Python Source of Truth | Frontend Mirror | Enforcing Test |
|---|---|---|---|
| City projection | `climate_engine/api/compute.py` | Hydrated via `/api/compute` | `tests/test_compute_parity.py` |
| Adaptation cooling & impact deltas | `climate_intelligence.py`, `mortality.py`, `economics.py` | `frontend/src/lib/adaptationPhysics.ts` | `frontend/tests/ts_python_parity.test.mjs` |
| Assumed screening bands | `climate_engine/science/assumed_bands.json` | `frontend/src/lib/assumedBands.ts` | `frontend/tests/ts_python_parity.test.mjs` |
| Excel workbook values | Backend projection output | `frontend/src/components/export/` | `frontend/tests/excel_parity.test.mjs` |
| HF Space mirror | `climate_engine/` | `hf_space/climate_engine/` | `scripts/check_hf_sync.py` |

### `hf_space/` Mirror Rule
Never edit `hf_space/climate_engine/` directly. Edit `climate_engine/` and run:

```bash
make sync
```

## Extension Guides

### How to add a new climate hazard
1. Add the pure hazard physics module under `climate_engine/api/physics/<hazard>.py` with verified primary citations (DOIs) and strict `ScientificDataUnavailableError` handling (no silent fallbacks).
2. Wire the computation inside `climate_engine/api/compute.py` and expose typed fields in `climate_engine/api/schemas.py`.
3. Add matching audit trail entries in `climate_engine/api/physics/audit.py`.
4. Add unit tests under `tests/` and sync `hf_space/` with `make sync`.
5. Render the metric in the frontend using `frontend/src/lib/statusThresholds.ts` and `DerivationModal.tsx`.

### How to add a new adaptation lever
1. Define the lever ceiling/feasibility fields in `climate_engine/services/socioeconomic/ucdb_store.py` and `climate_engine/api/physics/climate_intelligence.py`.
2. Mirror the exact math inside `frontend/src/lib/adaptationPhysics.ts` (keeping `compute_biome_cooling()` and `computeMitigatedImpacts()` identical).
3. Add a URL query key in `frontend/src/lib/urlState.ts` and verify round-trip serialization in `frontend/tests/url_state.test.mjs`.
4. Extend `frontend/tests/ts_python_parity.test.mjs` with Chennai, Cairo, and Pune assertions.

### How to update city datasets
1. Rebuild the parquet artifact via `etl/` with versioned provenance notes in `README.md` and `DATA_LICENSE.md`.
2. Run `make audit` (`scripts/audit_dataset.py`) and ensure `0` critical errors across all rows (`NaN`, `Infinity`, Null Island, duplicates, ISO3 coverage).
3. Verify offline parity tests (`make test`) before opening a PR.
