# OpenPlanet Risk Intelligence — Pre-Launch Red-Team Audit & Scorecard

**Audit Date:** 2026-12-26  
**Scope:** Backend (`climate_engine/`, `hf_space/`), Next.js Frontend (`frontend/`), Data Vaults (`cities_11k.parquet`, `country_vault.json`, `heatwave_benchmark.json`), Scripts, Security, Rate Limits, and WeasyPrint PDF / Excel Exports.  
**Verdict:** **CONDITIONAL GO** (production-ready for open-source academic/screening launch; verify R2 persistent cache env vars on Hugging Face Space before driving public traffic).

---

## 1. Bugs & Vulnerabilities Found & Fixed

| Severity | Location | Finding | Fix & Verification |
|---|---|---|---|
| **HIGH** | `climate_engine/reporting/pdf_service.py:617` | WeasyPrint `HTML(...).write_pdf(...)` ran without a custom `url_fetcher`, exposing potential local `file://` read or external SSRF if any asset URL ever bypassed sanitization. Follow-up review flagged `data:image/svg+xml` and substring MIME matching. | Added native `URLFetcher` subclass restricting fetches strictly to exact raster image `data:` MIME types (`png`/`jpeg`/`jpg`/`webp`, blocking `image/svg+xml` and MIME confusion) and bundled assets verified via `Path.is_relative_to(allowed_root)` (blocking `../../.env` and `%2e%2e`). Verified by `tests/test_prelaunch_security.py`. |
| **HIGH** | `frontend/src/app/api/tunnel/route.ts` | Prefix-only allowlist (`startsWith`), no `redirect: 'error'`, no response size cap, no timeout, and no per-IP rate limiting. | Hardened with `new URL()` validation (`https:` only, exact hostname allowlist, no credentials/non-443 ports), `redirect: 'error'`, `AbortSignal.timeout(25s)`, `8 MB` cap, and `60 req/min` per-IP sliding-window limiter returning `429` + `Retry-After`. Verified via `tsc`, `eslint`, `next build`. |
| **HIGH** | `climate_engine/api/routers/export.py` | CPU-heavy `POST /api/export/pdf` shared the generic `100/min` limit; `year` allowed `2025..2050`, `discount_rate` allowed `0..10`, and `share_url` lacked scheme validation. | Tightened rate limit to `12/minute`, restricted `year: Literal[2030, 2040, 2050]`, `discount_rate: Literal[0, 3, 5]`, and validated `share_url` (`https://` or localhost dev only). Verified by `tests/test_prelaunch_security.py`. |
| **MEDIUM** | `climate_engine/api/main.py:87` | `CORSMiddleware` paired `allow_credentials=True` with wildcard `CORS_ORIGINS="*"` in dev mode. | Changed to `allow_credentials="*" not in settings.cors_origin_list`. |
| **MEDIUM** | `climate_engine/api/security.py:35` & `frontend/src/app/api/tunnel/route.ts` | SlowAPI `get_remote_address` behind reverse proxies risked bucketing users under one proxy IP, and a naive leftmost `X-Forwarded-For` hop can be spoofed by attackers. | Updated `client_ip_key()` and `getClientIp()` to prefer trusted edge headers (`CF-Connecting-IP`, `X-Vercel-Forwarded-For`) and otherwise select the rightmost non-private/non-proxy `X-Forwarded-For` IP (ignoring spoofable leftmost hops). Verified by `tests/test_prelaunch_security.py`. |
| **MEDIUM** | `climate_engine/api/physics/economics.py` & `frontend/src/lib/adaptationPhysics.ts` | Cooling `tx5d` from `26.0 °C` to `25.9 °C` jumped discontinuously upward (up to `+$9.15M` in warm-mild synthetic cases where `burke(t_mean) > labor(26°C)`, or up to `cool_anomaly_floor` when `t_mean <= 13°C`). Earlier test/compute clamps masked the branch jump. | Fixed root discontinuity: for `tx5d >= 26°C`, `extreme_loss_raw = max(burke_extreme, labor_loss)`; `anomaly_floor` applies continuously whenever `hw_days > 0`. Removed fake clamps from `compute.py` and `tests/test_prelaunch_11k_audit.py`. Added strict `26.6 → 25.2 °C` monotonicity sweep tests in Python & TS. |
| **MEDIUM** | `frontend/src/app/support/page.tsx`, `SiteFooter.tsx`, `MapCharts.tsx`, `MapPanels.tsx`, `ResearchModule.tsx`, `MethodologyModule.tsx`, `export/{summary,projection,rawData}Sheet.ts` | Stale `"CMIP6 2-model mean"` / `"MRI-AGCM3-2-S · MPI-ESM1-2-XR"` strings remained in live UI & Excel exports after upgrading to the 7-model HighResMIP ensemble. | Updated all 9 files to accurately reflect **7-model CMIP6 HighResMIP ensemble** (`>=5/7` quorum, P50 median & P10–P90 spread). Verified by `tsc`, `eslint`, `73/73` frontend tests, and `next build`. |
| **INFO** | `tests/test_prelaunch_11k_audit.py` | Full scan of 11,117 GHS-UCDB R2024A cities + 20+ extreme archetypes using real `country_vault` CDR and `regime × healthcare` vulnerability (no hardcoded `DR=8.0, V=1.0`, no clamp). Skips cleanly when `cities_11k.parquet` is absent in clean-room CI. | **0** invalid coords, **0** invalid pop/GDP, **0** bad canopy/roof caps, **0** unknown Aqueduct imputed non-null, **100%** strict `Max ≤ Partial ≤ Baseline` monotonicity (including across `26 °C`) & `WBT ≤ 35°C`. |

### Verified Already Clean (No Bugs Found)
- **Zero hardcoded secrets** (`git grep` scan for API keys, AWS keys, HF tokens, private keys returned clean).
- **Jinja2 `autoescape=select_autoescape(["html", "xml"])`** enabled in `pdf_service.py`.
- **Next.js OWASP headers** (`HSTS`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `poweredByHeader: false`, `productionBrowserSourceMaps: false`) all active in `frontend/next.config.ts`.
- **Frontend race-condition guards** (`AbortController`) already wired across `ClimateDataContext.tsx`, `MapModule.tsx`, and `CompareModule.tsx`.
- **R2 cache** only writes validated `200 OK` payloads (never `429`/timeouts) and degrades silently when credentials are unset.

---

## 2. Brutally Honest Domain Readiness Scorecard

| Audit Domain | Score | Unvarnished Assessment |
|---|---:|---|
| Engine Physics & Canopy/Adaptation Parity | **9.0 / 10** | Strong physical input mitigation, strict `Max ≤ Partial ≤ Baseline` monotonicity, exact Python/TS/Excel/PDF parity, and LOOCV-calibrated `S=∞, AF_max=0.65`. Remaining honest limit: `0.50`/`0.30` unit Capex scaling and `w=0.35` macro/acute blend remain uncalibrated screening assumptions. |
| 11,117-City Data Integrity | **9.5 / 10** | Zero corrupt coordinates, populations, GDP, or caps across all 11,117 GHS-UCDB R2024A cities; 218-country ILOSTAT/ICP/IEA empirical vault cleanly wired; unknown Aqueduct stays honestly `unknown`. |
| Security & Abuse Protection | **9.0 / 10** | Hardened WeasyPrint `url_fetcher`, strict SSRF-safe `/api/tunnel` with rate limiting & byte cap, `12/min` PDF rate limit, strict Pydantic literals, proxy-safe IP keying, safe CORS credentials, 5 OWASP headers, zero secrets. Note: in-memory per-process rate limiters reset on container restart (acceptable for single-worker free tier; use Redis/Upstash if scaling multi-replica). |
| Rate-Limit (`429`/`503`) & R2 Cache Resilience | **8.0 / 10** | Single-flight coalescing, `Semaphore(2)`, NASA POWER Tier-2 (`T2M,T2M_MAX,RH2M`), disk + R2 cache, and `>=5/7` quorum handle transient faults cleanly. **Real operational risk:** free-tier Open-Meteo throttles back-to-back uncached 7-model requests (~62s cooldown observed), so cold bursts without warm R2 cache can still return `503`. |
| Frontend UI/UX & Mobile Polish | **8.5 / 10** | Fast, clean Matte Slate UX, `AbortController` race guards, stale 2-model copy cleared, clean `"Export PDF"` / `"Generating PDF..."` labels, `73/73` tests green. Minor existing ESLint warnings remain (`set-state-in-effect`, `<img>` in `BrandLogo.tsx`, `MapCharts` `any` types — non-blocking). |
| Academic PDF Monograph & QA Gate | **9.5 / 10** | Unified light academic Figure 1 (+ H3 inset) & 5-class discrete Figure 4, STIX Two Text + Math typography, zero forbidden fonts, 11 balanced pages (`p11` fill ~`94%`), `1.3–3.0s` cold / `0.6ms` warm LRU hit, `4/4` zero-AI `qa_pdf_gate.py` green. |

---

## 3. Exact Pre-Deploy Checklist (Hugging Face Space + Vercel)

Before running `.venv/bin/python scripts/deploy_hf.py`, verify these **Hugging Face Space Secrets/Variables**:
1. `ENV_MODE=production`
2. `SECRET_KEY=<random >= 32 chars>` (required — production startup fails closed if left default)
3. `CORS_ORIGINS=https://www.openplanetrisk.com,https://openplanetrisk.com` (required — `*` fails closed in production)
4. **Optional but strongly recommended (rebuild-proof R2 persistent cache):**
   - `R2_PUBLIC_CACHE_URL` *(or private read/write below)*
   - `R2_ACCOUNT_ID`
   - `R2_BUCKET_NAME`
   - `R2_ACCESS_KEY_ID`
   - `R2_SECRET_ACCESS_KEY`
5. **Optional LLM narrative:** `GROQ_API_KEY` (or leave unset for deterministic zero-LLM analyst summaries).

Then deploy backend:
```bash
.venv/bin/python scripts/deploy_hf.py
```

---

## 4. Honest Launch Verdict: **CONDITIONAL GO**
- **Codebase, Science Transparency, Security, and PDF Quality:** **READY TO LAUNCH** publicly as an open-source research & urban heat-risk screening platform.
- **Unfixable Free-Tier Constraints (Disclosed Honestly):**
  1. **Open-Meteo Free Tier Rate Limits:** Cold uncached bursts of 7-model HighResMIP queries can trigger `HTTP 429` (`503` surfaced honestly — never fabricated). Configuring the R2 cache env vars above dramatically mitigates this after first visit per 0.25° grid cell.
  2. **Commercial Licensing Boundary:** Free Open-Meteo API tier and WHO GHO schedules (`CC BY-NC-SA 3.0 IGO`) restrict free-tier use to non-commercial research.
  3. **Reduced-Form Screening Accuracy:** Even after 20-event LOOCV calibration (`S=∞, AF_max=0.65`), heatwave mortality remains an *exploratory screening estimate* (`MAPE 54.3%`, `MdAPE 54.0%`, `9/20` within 2×) — not an actuarial or clinical forecast.
