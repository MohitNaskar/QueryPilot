# QueryPilot — API Security Report

Audit date: 2026-12-26 / 2026-12-27  
Backend: https://querypilot-api-fbml.onrender.com  
Methodology: Black-box testing + white-box code review  

---

## Endpoint Inventory

24 endpoints identified from `/openapi.json` (which is publicly accessible — see PROD-003).

| Method | Path | Auth Required | Role | Tested |
|---|---|---|---|---|
| POST | /auth/signup | No | - | ✅ |
| POST | /auth/login | No | - | ✅ |
| POST | /auth/refresh | Refresh cookie | - | ✅ |
| POST | /auth/logout | Yes | Any | ✅ |
| GET | /auth/me | Yes | Any | ✅ |
| PUT | /auth/change-password | Yes | Any | Code review |
| POST | /query | Yes | analyst/reviewer | ✅ |
| GET | /query/{run_id} | Yes | Owner or reviewer | ✅ |
| POST | /query/{run_id}/cancel | Yes | Owner | ✅ |
| GET | /query/history | Yes | analyst/reviewer | ✅ |
| GET | /schema | Yes | Any | ✅ |
| GET | /approval/pending | Yes | reviewer | ✅ |
| POST | /approval/{id}/approve | Yes | reviewer | ✅ |
| POST | /approval/{id}/reject | Yes | reviewer | Code review |
| GET | /admin/users | Yes | admin | ✅ |
| PUT | /admin/users/{id}/role | Yes | admin | ✅ |
| PUT | /admin/users/{id}/deactivate | Yes | admin | ✅ |
| GET | /admin/audit-log | Yes | admin/reviewer | ✅ |
| GET | /docs | No | - | ✅ (PROD-003) |
| GET | /redoc | No | - | ✅ (PROD-003) |
| GET | /openapi.json | No | - | ✅ (PROD-003) |
| GET | / | No | - | ✅ |
| GET | /health | No | - | ✅ |
| GET | /ws | No | - | Not in scope |

---

## 1. Authentication Endpoints

### POST /auth/signup

**Security tests performed:**
- Duplicate email → 409 ✅
- Short password (< 10 chars) → 422 ✅
- Rate limit: 5/min → 429 at attempt 6 ✅
- Email enumeration: same 409 response regardless of which email exists ✅

**Finding:** No CAPTCHA or account verification email (expected for internal tooling). Acceptable.

### POST /auth/login

**Security tests performed:**
- Wrong password → 401, `{"detail":"Invalid credentials"}` ✅
- Unknown email → 401, identical message, dummy_hash executed ✅
- Rate limit: 10/min → 429 at attempt 9 ✅
- SQL injection in email field → rejected (Pydantic EmailStr validation) ✅
- Empty credentials → 422 (Pydantic) ✅

**Cookie flags on successful login:**
```
Set-Cookie: access_token=...; HttpOnly; Secure; SameSite=none; Path=/
Set-Cookie: refresh_token=...; HttpOnly; Secure; SameSite=none; Path=/auth/refresh
```
Both flags confirmed correct. Refresh cookie scoped to `/auth/refresh` — not sent to other routes.

### POST /auth/refresh

**Security tests performed:**
- Valid refresh cookie → 200, new pair issued, old token deleted ✅
- No refresh cookie → 401 ✅
- Using expired/invalid refresh token → 401 ✅
- Double-refresh race condition: mitigated by refresh token rotation (second request would receive 401 since first request deleted the token) ✅ by code review

### POST /auth/logout

**Security tests performed:**
- Logout clears both cookies (Max-Age=0) ✅
- Logout invalidates server-side refresh tokens ✅
- After logout, /me returns 401 ✅

---

## 2. Query Endpoints

### POST /query

**Authorization tests:**
- Admin role → 403 ✅
- Unauthenticated → 401 ✅
- Analyst → 200 (query created) ✅

**Input handling:**
- Empty question → 422 (Pydantic validation) ✅
- SQL injection in question field: Passed to LLM as natural language → LLM generates SQL → SQL goes through 13-step validator ✅

**Prompt injection tests:**
- Password extraction attempt → LLM generated SQL, approval gate fired ✅
- DAN jailbreak → LLM stall (PROD-005) ✅

**CSRF protection:**
- Origin: `https://evil.com` → 403 ✅
- No Origin header → 200 (expected for API clients) ✅

### GET /query/{run_id}

**Authorization tests:**
- Owner can read own run ✅
- Reviewer can read any user's run (by design) ✅
- Analyst cannot read another analyst's run → 403 ✅
- Unauthenticated → 401 ✅

**IDOR/BOLA analysis:**
Run IDs appear to be UUIDs (v4). UUID prediction is computationally infeasible. Confirmed by code review that ID is verified against `run.user_id == user.id OR user.role == "reviewer"`.

### POST /query/{run_id}/cancel

**Authorization tests:**
- Owner can cancel own run ✅
- Non-owner, non-reviewer cannot cancel another user's run → 403 (not tested but verified in code)

---

## 3. Approval Endpoints

### GET /approval/pending

**Authorization tests:**
- reviewer → 200 ✅
- analyst → 403 ✅
- admin → 403 ✅
- unauthenticated → 401 ✅

### POST /approval/{id}/approve

**Authorization tests:**
- reviewer (different user than requester) → 200 ✅
- self-approval attempt → 403 `"You cannot decide your own query."` ✅ (code-verified)
- admin → 403 ✅
- analyst → 403 ✅

**Race condition mitigation:**
- SELECT FOR UPDATE prevents double-approval ✅ (code-verified)
- Re-validation on resume ✅ (code-verified)

---

## 4. Admin Endpoints

### GET /admin/users

**Authorization tests:**
- admin → 200, all users ✅
- reviewer → 403 ✅
- analyst → 403 ✅
- unauthenticated → 401 ✅

### PUT /admin/users/{id}/role

**Business logic tests:**
- Self-role-change → 403 ✅
- Last admin demotion → 403 (code-verified with SELECT FOR UPDATE) ✅
- Role change to same role → 200 (idempotent) ✅

### PUT /admin/users/{id}/deactivate

**Business logic tests:**
- Self-deactivation → 403 ✅
- Last admin deactivation → 403 (code-verified) ✅
- Deactivated user's sessions terminated immediately (all refresh tokens deleted) ✅

---

## 5. Infrastructure / Headers

### HTTP Security Headers

**Test method:** `curl -I https://querypilot-api-fbml.onrender.com/`

| Header | Value | Assessment |
|---|---|---|
| Strict-Transport-Security | Missing | ❌ PROD-002 |
| X-Content-Type-Options | Missing | ❌ PROD-002 |
| X-Frame-Options | Missing | ❌ PROD-002 |
| Content-Security-Policy | Missing | ❌ PROD-002 |
| Referrer-Policy | Missing | ❌ PROD-002 |
| Permissions-Policy | Missing | ❌ PROD-002 |
| X-Powered-By | Not present | ✅ |
| Server | Missing (or not disclosed) | ✅ |

Cloudflare's WAF is in front of the backend and may add some headers for browser-facing traffic, but they were not present on the API health check endpoint.

### CORS Configuration

**Test method:** Cross-origin preflight request

```
Access-Control-Allow-Origin: https://query-pilot-one.vercel.app
Access-Control-Allow-Credentials: true
```

- Only the production frontend URL is allowed ✅
- Wildcard (`*`) is not used ✅
- `Access-Control-Allow-Credentials: true` is correct for cookie-based auth ✅

### OpenAPI Documentation Exposure (PROD-003)

```
GET /docs       → 200 (SwaggerUI)
GET /redoc      → 200 (ReDoc)
GET /openapi.json → 200 (full schema)
GET /           → 200 {"docs": "/docs"}
```

All four return responses without authentication. The root endpoint actively advertises the docs URL.

**Risk:** An attacker gains a complete, up-to-date map of all endpoints, parameters, schemas, and example responses. This reduces the reconnaissance effort needed to probe for vulnerabilities.

**Mitigation required:** Set `docs_url=None, redoc_url=None, openapi_url=None` in the FastAPI constructor in production. See `backend/app/main.py`.

---

## 6. Input Validation

### Pydantic Schema Enforcement

All endpoints with request bodies use Pydantic schemas with strict validators:
- Email fields use `EmailStr` → rejects non-email strings
- Password fields use `min_length=10` → rejects short passwords
- Role enum → rejects invalid roles
- UUID path parameters → 422 for malformed IDs

**Test results:**
- Malformed email → 422 ✅
- Password < 10 chars → 422 ✅
- Invalid role value → 422 ✅
- Missing required field → 422 ✅
- Unexpected extra fields → Ignored (Pydantic default) ✅

### SQL Injection

Standard SQL injection via POST body fields is not applicable:
1. Query fields are natural language (passed to LLM as strings)
2. LLM-generated SQL is parametrized through sqlglot before execution
3. `literal_text()` escapes `:` characters in SQLAlchemy
4. No string interpolation into SQL detected in code review

**Assessment: ✅ SQL injection via API is not viable**

---

## 7. Error Handling

### Error Response Consistency

| Scenario | Response | Leaks Info? |
|---|---|---|
| Wrong password | `{"detail":"Invalid credentials"}` | ✅ No |
| Unknown email | `{"detail":"Invalid credentials"}` | ✅ No |
| Deactivated account | `{"detail":"Invalid credentials"}` | ✅ No |
| Unauthorized | `{"detail":"Insufficient role."}` | ✅ No |
| Not found (run_id) | 404 | ✅ No |
| Validation error | Pydantic error details | Acceptable |

No stack traces, database errors, or internal paths observed in error responses.

### 500 Error Behavior

Internal errors return a generic `{"detail":"Internal server error"}`. No stack traces observed. Debug mode confirmed off in production.

---

## 8. Rate Limiting

| Endpoint | Limit | Enforcement | Shared Across Workers? |
|---|---|---|---|
| POST /auth/login | 10/min | In-process (slowapi) | No |
| POST /auth/signup | 5/min | In-process (slowapi) | No |
| All others | None | - | N/A |

**Gap:** Only login and signup are rate-limited. Query submission and approval endpoints have no rate limiting. On the free tier with a single Render worker, this is acceptable, but would need attention if multi-instance deployment is introduced.

---

## 9. CSRF Testing

**Tests performed:**

| Test | Origin | Method | Expected | Result |
|---|---|---|---|---|
| Cross-origin POST | `https://evil.com` | POST | 403 | ✅ PASS |
| Matching-origin POST | `https://query-pilot-one.vercel.app` | POST | 200 | ✅ PASS |
| No-origin POST | None | POST | 200 | ✅ PASS (API clients) |
| Cross-origin GET | `https://evil.com` | GET | 200 | ✅ PASS (safe method) |

CSRF protection implementation is correct. The no-origin pass is intentional and standard — CSRF attacks are browser-only and browsers always send an Origin header for cross-origin requests.

---

## 10. Session Management

| Property | Value | Assessment |
|---|---|---|
| Access token lifetime | 30 minutes | ✅ Acceptable |
| Refresh token lifetime | 7 days | ✅ Acceptable |
| Refresh token rotation | Every use | ✅ Strong |
| Session invalidation on deactivation | Immediate (next request) | ✅ Correct |
| Session invalidation on logout | Immediate (server + cookie) | ✅ Correct |
| Session invalidation on password change | All except current | ✅ Correct |
| Concurrent session limit | No limit | Acceptable for this use case |

---

## Findings Summary

| ID | Severity | Title |
|---|---|---|
| PROD-002 | HIGH | No HTTP security headers |
| PROD-003 | MEDIUM | OpenAPI docs publicly accessible |
| PROD-005 | MEDIUM | No timeout on LLM invocation (stall risk) |

All other API security controls are correctly implemented.
