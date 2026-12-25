.PHONY: help setup dev-backend dev-frontend test lint sync audit demo qa-pdf

PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff

help: ## Show available developer targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup: ## Install Python and frontend dependencies
	python3 -m venv .venv
	$(PYTHON) -m pip install -r requirements.txt
	cd frontend && npm ci

dev-backend: ## Run FastAPI climate engine locally on :7860
	$(PYTHON) -m uvicorn climate_engine.api.main:app --host 127.0.0.1 --port 7860 --reload

dev-frontend: ## Run Next.js frontend dev server on :3000
	cd frontend && ENGINE_URL=http://127.0.0.1:7860 npm run dev

test: ## Run full offline backend + frontend test suites
	$(PYTEST) tests/ -q
	cd frontend && npx tsc --noEmit && npm test

lint: ## Run ruff (Python) and eslint (TypeScript/React)
	$(RUFF) check climate_engine/ scripts/ tests/
	cd frontend && npm run lint

sync: ## Sync canonical climate_engine/ to hf_space/ mirror and verify parity
	$(PYTHON) scripts/check_hf_sync.py --sync
	$(PYTHON) scripts/check_hf_sync.py

audit: ## Run offline 11,117-city dataset integrity & biome stress audit
	$(PYTHON) scripts/audit_dataset.py

demo: ## Run offline Science v2 projection demo with bundled real sample fixtures (no API keys)
	$(PYTHON) examples/run_local_demo.py --check

qa-pdf: ## Run 100% offline zero-AI deterministic PDF QA gate (4-city matrix)
	$(PYTHON) scripts/qa_pdf_gate.py
