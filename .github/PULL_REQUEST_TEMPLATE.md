## Summary
<!-- Briefly explain what this PR changes and why. -->

## Type of Change
- [ ] Bug fix (non-breaking)
- [ ] Science / physics update (verified DOIs required)
- [ ] UI / UX / accessibility improvement
- [ ] Refactor / documentation / tooling / CI

## Mandatory Pre-PR Checklist
- [ ] Offline tests pass (`make test`: `pytest tests/ -q`, `npx tsc --noEmit`, `npm test`).
- [ ] Linting passes (`make lint`: `ruff check`, `npm run lint` — zero errors).
- [ ] `hf_space/` mirror is synced (`python scripts/check_hf_sync.py` reports 0 drift).
- [ ] Dataset audit passes (`python scripts/audit_dataset.py` — 0 critical errors).
- [ ] Zero silent fallbacks added (missing scientific inputs raise `ScientificDataUnavailableError`).
- [ ] Any new constant/equation cites a verified primary DOI **or** is labeled `assumed` + `TODO(science)`.
- [ ] TS ↔ Python ↔ Excel parity preserved (if math/inputs changed, report Old vs New for Chennai, Cairo, Pune).
- [ ] Zero secrets, `.env` files, or hardcoded local paths (`/Users/...`) committed.
- [ ] UI changes include screenshots or viewport notes (`375px`, `768px`, `1440px`).
