# Security Policy — OpenPlanet Risk Intelligence

**Maintainer & Security Steward:** Aakash Goswami  
**Security Contact:** [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com)  
**GitHub Security Advisories:** <https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/security/advisories>

---

## Supported Versions

Security patches are applied continuously to the default `main` branch and released container builds (`Dockerfile`, `frontend/Dockerfile`, and `hf_space/` mirror).

---

## Reporting a Vulnerability

If you discover a security vulnerability in the OpenPlanet Climate Risk Engine (`climate_engine/`), the Next.js web application (`frontend/`), or deployment configurations, **please report it privately** rather than opening a public GitHub issue:

1. Use **GitHub Private Vulnerability Reporting** at <https://github.com/aakash029-coder/OpenPlanet-Risk-Intelligence/security/advisories/new>, **or**
2. Email [aakash@openplanetrisk.com](mailto:aakash@openplanetrisk.com) with subject prefix `[SECURITY] OpenPlanet`.

Please include:
- Affected component, endpoint, or file path
- Steps to reproduce or minimal proof-of-concept
- Potential impact and any suggested remediation

### Response SLA
- **Acknowledgment:** Within **48 hours** of receipt
- **Initial Triage & Assessment:** Within **7 days**
- **Coordinated Disclosure:** We work with reporters to verify and ship a fix cleanly before publishing an advisory and crediting the finder (if desired).

---

## Implemented Security Architecture

- **Strict SSRF & Proxy Allowlisting:** `/api/engine` enforces explicit allowlists — POST: `/api/predict`, `/api/climate-risk`, `/api/compute`, `/api/analyst-summary`; GET: `/health`, `/api/geocode-search`, `/`. `/api/tunnel` restricts target hosts strictly to `climate-api.open-meteo.com`, `archive-api.open-meteo.com`, `geocoding-api.open-meteo.com`, `api.open-meteo.com`, and `nominatim.openstreetmap.org` over HTTPS only.
- **Schema Validation & Bounds:** All API request bodies are validated with strict Pydantic v2 models (`latitude ∈ [-90, 90]`, `longitude ∈ [-180, 180]`, adaptation slider bounds `[0, 100]`).
- **Rate Limiting:** SlowAPI per-IP limits protect engine endpoints; `/api/contact` enforces a 64 KB payload cap and 5 req / 10 min sliding-window throttle.
- **Zero Secrets on Client:** `ENGINE_URL`, `LLM_API_KEY`, `SECRET_KEY`, and webhook credentials remain strictly server-side (`frontend/src/app/api/*` and `climate_engine/`).
- **Minimal Logging & Privacy-by-Design:** Application logs coarsen coordinates to 2 decimal places (`~1.1 km`), redact credentials, and store zero user personal data in engine caches or databases.
- **Container Hardening:** Backend container runs as non-root user (`uid 1000`). Production mode enforces HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy`.
