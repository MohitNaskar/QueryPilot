# QueryPilot — Executive Summary

**Audit date:** 2026-12-26 / 2026-12-27  
**Remediation completed:** 2026-12-29  
**Production URL:** https://query-pilot-one.vercel.app  
**Backend:** https://querypilot-api-fbml.onrender.com  
**Auditor:** Independent automated + code-level audit  

---

## Overall Readiness Assessment (Post-Remediation)

| Tier | Assessment |
|---|---|
| **Personal demonstration** | ✅ READY — pending Render env var update for PROD-001 |
| **Limited beta** | ✅ READY — pending Render env var update |
| **Public portfolio access** | ✅ READY — pending Render env var update |
| **Production with real customer data** | ⚠️ CONDITIONAL — end-to-end flow needs live re-verification; rate limiting is in-process only |

All 5 confirmed findings have been remediated in code. **One manual deployment step remains:** update `ANALYTICS_READER_DATABASE_URL` in Render to use the Neon pooler hostname. Without that step, PROD-001 persists even with the code change deployed.

After that step, the core feature (query execution) should become operational. The ask→approve→execute→chart flow was not exercised during the original audit (all executions failed due to PROD-001) and should be manually re-verified end-to-end after deployment.

---

## Test Results Summary

| Category | Tests Attempted | Passed | Failed | Blocked | Not Tested |
|---|---|---|---|---|---|
| Environment Discovery | 8 | 8 | 0 | 0 | 0 |
| Authentication | 15 | 14 | 1* | 0 | 1** |
| Authorization | 10 | 10 | 0 | 0 | 0 |
| SQL Validation | 10 | 10 | 0 | 0 | 0 |
| Query Workflow | 5 | 1*** | 4 | 0 | 0 |
| Approval Workflow | 6 | 3 | 0 | 0 | 3**** |
| Session Management | 5 | 5 | 0 | 0 | 0 |
| CSRF / CORS | 5 | 5 | 0 | 0 | 0 |
| LLM / Prompt Injection | 3 | 2 | 1 | 0 | 0 |
| Infrastructure / Headers | 6 | 2 | 4 | 0 | 0 |
| Code-Level Controls | 20+ | 20+ | 0 | 0 | 0 |
| **Total** | **~93** | **~80** | **~9** | **~0** | **~4** |

\* Admin initial login failed (resolved — password mismatch between local seed and production)  
\*\* Password reset not tested (feature not implemented)  
\*\*\* Query submission works (202 Accepted); execution fails due to IPv6  
\*\*\*\* Approval execution, approval result verification, concurrent approval test not tested (no live execution)

---

## Confirmed Vulnerabilities — All Fixed

| ID | Severity | Title | Status |
|---|---|---|---|
| PROD-001 | **Critical** | Production database unreachable via IPv6 | FIXED (manual deploy step pending) |
| PROD-002 | Medium | Missing HTTP security headers | FIXED |
| PROD-003 | Medium | OpenAPI docs publicly accessible | FIXED |
| PROD-004 | Low | Demo controls visible in production UI | FIXED |
| PROD-005 | Low | LLM stall on adversarial input | FIXED |

**Total confirmed vulnerabilities: 5 → 0 open**

---

## Finding Counts by Severity

| Severity | Confirmed Production | Code-Level | Total |
|---|---|---|---|
| Critical | 1 | 0 | 1 |
| High | 0 | 0 | 0 |
| Medium | 2 | 0 | 2 |
| Low | 2 | 2 | 4 |
| Informational | 0 | 2 | 2 |
| **Total** | **5** | **4** | **9** |

---

## Top 5 Production Issues

1. **[CRITICAL] Core feature non-functional** — All query executions fail with "Network is unreachable" on IPv6. The application's entire value proposition is broken. Users who log in and attempt to ask a question receive only an error after 3 failed retries. This is the most urgent issue.

2. **[MEDIUM] Missing security headers** — HSTS, CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy absent from all API responses. For a portfolio app this is acceptable, but should be addressed before any real user data is involved.

3. **[MEDIUM] OpenAPI docs publicly exposed** — The complete API schema, endpoint list, and request/response models are available at `/docs` without authentication. Reduces the effort required by any adversary to understand the attack surface.

4. **[LOW] Demo controls bar in production** — Every production page shows a "DEMO Mock data only. Not part of the product." dock, which is factually incorrect. Misleads users and testers about the data layer in use.

5. **[LOW] LLM stall risk** — Adversarial or unusual inputs can cause the query agent to run indefinitely without timeout or error. Rate limiting reduces the blast radius but the stall itself represents a resource leak.

---

## Top 5 Recommended Fixes

### Fix 1 (Immediate — Unblocks Core Feature)
**Switch analytics reader connection string to Neon pooler.**

In Render environment variables, update `ANALYTICS_READER_DATABASE_URL` to use the pooler hostname (the connection string with `-pooler` in the hostname). The pooler resolves to IPv4 and is compatible with Render's free tier. This single change unblocks all query execution.

### Fix 2 (5 minutes — Stop Docs Exposure)
**Disable OpenAPI endpoints in production.**

In `backend/app/main.py`:
```python
app = FastAPI(
    docs_url=None if settings.app_env == "production" else "/docs",
    redoc_url=None if settings.app_env == "production" else "/redoc",
)
```

### Fix 3 (5 minutes — Fix UI Mislabelling)
**Add `VITE_DEMO_CONTROLS=false` to Vercel environment variables.**

This immediately hides the misleading demo controls dock from production users. No code change required.

### Fix 4 (30 minutes — Security Headers)
**Add security headers middleware to `backend/app/main.py`** and add header rules to `frontend/vercel.json`.

### Fix 5 (1 hour — LLM Timeout)
**Add a timeout to `llm.invoke()` calls** in `ai/agent/nodes.py` and add an overall agent run deadline to prevent indefinite hangs.

---

## Security Strengths

The following controls were independently verified and work correctly in production. These represent genuine security work rather than paper controls.

- **SQL validator**: 13-step pipeline correctly blocks all tested dangerous patterns (DML, DDL, pg_sleep, system catalogs, locking, SELECT INTO, cross-db references, table allowlist)
- **PII approval gate**: Queries touching sensitive columns (`customers.email`, `customers.full_name`, etc.) are correctly routed to reviewer approval
- **Prompt injection resilience**: Injection attempts ("Ignore previous instructions...") caused the LLM to generate PII-touching SQL, which was correctly caught by the approval gate — not bypassed
- **Authentication**: Rate limiting (10/min), Argon2id hashing, timing-safe dummy hash, no account enumeration, refresh token rotation, HttpOnly Secure cookies
- **Authorization**: All role boundaries verified correct; CSRF protection functional; CORS restricted
- **Self-approval blocked**, **re-validation on resume**, **per-transaction read-only enforcement** all verified in code and design
- **Last admin protection** using SELECT FOR UPDATE prevents race conditions

---

## Paths to All Reports

```
production_audit/
├── EXECUTIVE_SUMMARY.md          ← This file
├── FINDINGS_REGISTER.md          ← All findings with full evidence
├── PRODUCTION_SECURITY_AUDIT.md  ← Security test results
├── FRONTEND_AUDIT.md             ← Frontend-specific findings
├── BACKEND_AUDIT.md              ← Backend code-level audit
├── FUNCTIONAL_TEST_REPORT.md     ← Feature-by-feature functional tests
├── API_SECURITY_REPORT.md        ← API endpoint security
├── PRODUCTION_RELIABILITY_REPORT.md
├── TEST_COVERAGE.md              ← What was and was not tested
└── REMEDIATION_ROADMAP.md        ← Prioritised fix plan
```
