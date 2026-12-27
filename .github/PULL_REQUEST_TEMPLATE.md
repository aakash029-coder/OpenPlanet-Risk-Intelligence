## Summary
<!-- Briefly describe what this PR changes and why. -->

## Type of Change
- [ ] **Science / Epidemiology** (equations, mortality/economic calibration, validation events)
- [ ] **Geospatial / EO** (H3 grids, UCDB, WorldCover, Landsat LST, basemaps)
- [ ] **Frontend / UX / Accessibility** (UI, charts, MapLibre, ESLint, tests)
- [ ] **Docs / Data / Tooling / CI**

## Tests Run
- [ ] Backend offline tests pass (`.venv/bin/pytest tests/ -q` and `.venv/bin/ruff check climate_engine/ scripts/ tests/`)
- [ ] Deployment mirror in sync (`make sync` reports 0 drift, if `climate_engine/` changed)
- [ ] Frontend checks pass (`cd frontend && npx tsc --noEmit && npm run lint && npm test`)
- [ ] UI changes verified across desktop & mobile viewports (attach screenshot if visual)

## Scientific / Data Provenance Note
<!-- Required if touching equations, constants, backtests, or upstream datasets. -->
- [ ] N/A — does not modify equations, coefficients, or datasets
- [ ] Primary source / DOI cited in PR description (or constant marked `assumed` + `TODO(science)`)
- [ ] Zero silent fallbacks added (missing scientific inputs raise `ScientificDataUnavailableError`)
- [ ] No secrets, `.env` files, or hardcoded local paths committed
