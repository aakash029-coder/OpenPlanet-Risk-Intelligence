# Contributing to OpenPlanet

Thank you for contributing to OpenPlanet Risk Intelligence (`v2.4`). We welcome focused, reproducible Pull Requests from climate scientists, epidemiologists, geospatial engineers, and frontend developers.

---

## Code of Conduct

All participants are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md) (Contributor Covenant v2.1). Report incidents privately to [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com).

---

## Quick Contributor Flow

1. **Fork & clone**
   ```bash
   git clone https://github.com/<your-handle>/OpenPlanet-Risk-Intelligence.git
   cd OpenPlanet-Risk-Intelligence
   git checkout -b feat/your-change
   ```
2. **Setup (Python 3.11+ & Node.js 20 LTS)**
   ```bash
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cd frontend && npm ci && cd ..
   ```
   No API keys are required to run tests or the offline demo.
3. **Verify backend, mirror sync & frontend parity**
   ```bash
   # Backend offline test suite + lint
   .venv/bin/pytest tests/ -q
   .venv/bin/ruff check climate_engine/ scripts/ tests/

   # Sync & verify the hf_space/ deployment mirror (0 drift required)
   make sync

   # Frontend typecheck, lint, unit & TS↔Python parity tests
   cd frontend && npx tsc --noEmit && npm run lint && npm test
   ```
4. **Open a Pull Request** against `main` using [`.github/PULL_REQUEST_TEMPLATE.md`](.github/PULL_REQUEST_TEMPLATE.md). Keep each PR scoped to one logical change with clear commit messages (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`).

---

## Project Layout

```text
climate_engine/   # FastAPI backend, physics, LOOCV validation, Landsat LST, WeasyPrint PDF
frontend/         # Next.js 16 + TypeScript + MapLibre GL dashboard & TS↔Python parity tests
hf_space/         # Synced Hugging Face Space deployment mirror (checked via `make sync`)
scripts/          # Vault builders, QA PDF gate, dataset audit, HF sync check
tests/            # Offline Python unit, replay parity, and dataset integrity tests
docs/             # Methodology and backtest validation reports
```

---

## Scientific & Data Integrity Rules

Any PR modifying model parameters, equations, or reference datasets must cite a peer-reviewed primary source or DOI (or explicitly mark unverified constants as `assumed` with a `TODO(science)` comment):

| Component | Baseline Source |
|-----------|----------------|
| Climatology baseline | Copernicus C3S ERA5 (`2011–2020`) |
| Projections & uncertainty | 12-model NASA NEX-GDDP-CMIP6 v2.0 ensemble (P50 & P10–P90 spread; 7-model HighResMIP fallback) |
| Urban footprints & land cover | EC JRC GHS-UCDB R2024A + ESA WorldCover 10 m (`2021 v200`) |
| Optional observed thermal layer | NASA/USGS Landsat 8 & 9 C2 L2 (`lwir11`) |
| Mortality dose-response | Gasparrini et al. (2017) — *Lancet Planetary Health* (`S = ∞`, `AF_max = 0.65`) |
| Economic & labor productivity | Burke, Hsiang & Miguel (2015) incremental Δg + Dunne (2013) / Kjellstrom (2018) / Parsons (2022) |
| Wet-bulb thermodynamics | Stull (2011) — *J. Applied Meteorology and Climatology* |

- **No silent fallbacks:** missing scientific inputs must raise `ScientificDataUnavailableError` (or return explicit `"available": false` for optional diagnostic overlays like Landsat LST).
- **No secrets or local paths:** never commit `.env` files, keys, or machine-specific absolute paths.

---

## Questions & Security

- Support, questions, and ideas: open a [GitHub Issue](https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/issues) or email [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com) (see [SUPPORT.md](SUPPORT.md)).
- Security vulnerabilities: report privately via [SECURITY.md](SECURITY.md) — never open a public issue.
