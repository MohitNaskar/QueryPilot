# QueryPilot — Remediation Roadmap

Audit date: 2026-12-26 / 2026-12-27  
Authored by: Independent Production Audit  

---

## Priority Summary

| ID | Severity | Title | Effort | Priority |
|---|---|---|---|---|
| R-001 | CRITICAL | Fix analytics DB IPv6 connectivity | 5 min | Immediate |
| R-002 | HIGH | Add HTTP security headers | 30 min | This week |
| R-003 | MEDIUM | Disable OpenAPI docs in production | 15 min | This week |
| R-004 | MEDIUM | Add LLM generation timeout | 2 hours | This sprint |
| R-005 | LOW | Remove demo controls dock from production | 15 min | This sprint |
| R-006 | INFO | Deactivated-user error message distinction (optional) | 30 min | Backlog |
| R-007 | INFO | Add cleanup for stale running query runs | 2 hours | Backlog |
| R-008 | INFO | Upgrade rate limiting to Redis-backed | 4 hours | Backlog |

---

## R-001 — Fix Analytics Database IPv6 Connectivity
**Finding:** PROD-001  
**Severity:** CRITICAL  
**Effort:** 5 minutes  
**Owner:** Deployment / DevOps  

### Problem
Neon's direct connection endpoint for `shop_analytics` resolves to an IPv6 address. Render's free tier has no outbound IPv6 route. All analytics query executions fail.

### Fix
In Render dashboard → QueryPilot backend service → Environment Variables:

Change `ANALYTICS_READER_DATABASE_URL` from:
```
postgresql://user:pass@ep-<id>.ap-southeast-1.aws.neon.tech/shop_analytics
```
To:
```
postgresql://user:pass@ep-<id>-pooler.ap-southeast-1.aws.neon.tech/shop_analytics
```

The only change is adding `-pooler` to the hostname. The pooler endpoint resolves to IPv4 and is compatible with Render's networking.

### Verification
1. Update the env var in Render dashboard
2. Trigger a redeploy or restart
3. Submit a test query: `"Show me total sales by product category"`
4. Confirm the query returns data within 10 seconds

### No Code Changes Required
This is a pure configuration fix. The SQLAlchemy engine configuration, SSL settings, and statement timeout are all compatible with the Neon pooler.

---

## R-002 — Add HTTP Security Headers
**Finding:** PROD-002  
**Severity:** HIGH  
**Effort:** 30 minutes  
**Owner:** Backend engineer  

### Problem
Seven security headers are absent from all API responses. These headers are low-effort to add and reduce the attack surface for XSS, clickjacking, and MIME-type confusion attacks.

### Fix

Add a middleware in `backend/app/main.py` after the CORS middleware:

```python
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'"
    )
    return response
```

**Note on HSTS:** Only add HSTS after confirming that ALL traffic to the domain uses HTTPS and that no HTTP fallback is needed. Render enforces HTTPS, so HSTS is safe here.

**Note on CSP:** The API returns JSON, not HTML pages. `default-src 'none'` is appropriate. If Swagger UI is kept (not recommended), CSP would need to allow the UI's inline scripts.

### Verification
```bash
curl -I https://querypilot-api-fbml.onrender.com/health | grep -i strict
```
Should return `Strict-Transport-Security: max-age=31536000; includeSubDomains`.

---

## R-003 — Disable OpenAPI Documentation in Production
**Finding:** PROD-003  
**Severity:** MEDIUM  
**Effort:** 15 minutes  
**Owner:** Backend engineer  

### Problem
`/docs`, `/redoc`, and `/openapi.json` are publicly accessible without authentication. This gives attackers a complete, up-to-date map of all API endpoints and schemas.

### Fix

In `backend/app/main.py`, in the `create_app()` factory (or the `FastAPI()` constructor), conditionally disable docs:

```python
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="QueryPilot API",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url="/redoc" if not settings.is_production else None,
    openapi_url="/openapi.json" if not settings.is_production else None,
)
```

Where `is_production` can be derived from:
```python
@property
def is_production(self) -> bool:
    return self.app_env == "production"
```

Also update the root endpoint to not advertise the docs URL in production:
```python
@app.get("/")
async def root():
    if settings.is_production:
        return {"service": "QueryPilot API"}
    return {"service": "QueryPilot API", "docs": "/docs"}
```

### Verification
```bash
curl -s https://querypilot-api-fbml.onrender.com/docs | head -5
```
Should return 404 or empty after the fix.

---

## R-004 — Add LLM Generation Timeout
**Finding:** PROD-005  
**Severity:** MEDIUM  
**Effort:** 2 hours  
**Owner:** AI engineer  

### Problem
The `llm.invoke()` call in `ai/agent/nodes.py` has no timeout. Adversarial inputs can cause the LLM to stall indefinitely (confirmed: 2+ minute hang during audit). On Render free tier (single worker), this blocks all other requests.

### Fix

**Option A — asyncio timeout (preferred if LangGraph nodes support async):**

```python
import asyncio

async def execute_node(state: AgentState) -> AgentState:
    try:
        response = await asyncio.wait_for(
            llm.ainvoke(messages, config={"callbacks": [cancel_check_callback]}),
            timeout=30.0
        )
    except asyncio.TimeoutError:
        return {**state, "error": "LLM generation timed out. Please rephrase your question.", "status": "failed"}
```

**Option B — langchain timeout (synchronous path):**

```python
llm = ChatGoogleGenerativeAI(
    model="gemini-pro",
    request_timeout=30,  # seconds
)
```

Check the langchain-google-genai documentation for the exact parameter name. Some versions use `timeout` or `request_timeout`.

**Option C — concurrent.futures (fallback):**

```python
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout

with ThreadPoolExecutor() as executor:
    future = executor.submit(llm.invoke, messages, config={"callbacks": [...]})
    try:
        response = future.result(timeout=30)
    except FuturesTimeout:
        future.cancel()
        return {**state, "error": "LLM generation timed out.", "status": "failed"}
```

### Verification
Submit a deliberately ambiguous or adversarial query and confirm it fails with a timeout error within 30 seconds rather than hanging.

---

## R-005 — Remove Demo Controls Dock from Production
**Finding:** PROD-004  
**Severity:** LOW  
**Effort:** 15 minutes  
**Owner:** Frontend / DevOps  

### Problem
The demo controls dock (`DemoControls.tsx`) is rendered in production because `VITE_DEMO_CONTROLS` defaults to `true` when unset. The dock has no functional buttons in production (no demo accounts in the real service), but it still shows "DEMO Mock data only. Not part of the product." text, which is confusing for real users.

### Fix

**Option A — Set environment variable (fastest):**

In Vercel dashboard → QueryPilot frontend → Settings → Environment Variables:
- Add `VITE_DEMO_CONTROLS = false`
- Apply to Production environment
- Trigger a redeploy

**Option B — Change the default in code:**

In `frontend/src/config.ts`:
```typescript
// Change from:
export const demoControlsEnabled = import.meta.env.VITE_DEMO_CONTROLS !== 'false'

// To:
export const demoControlsEnabled = import.meta.env.VITE_DEMO_CONTROLS === 'true'
```

This makes the default `false`, requiring explicit opt-in for the demo dock in development. Update `.env.development` to add `VITE_DEMO_CONTROLS=true` to maintain local development behavior.

Option A is recommended as it doesn't change local development workflow.

### Verification
Load https://query-pilot-one.vercel.app after the change. The demo controls dock should not be visible.

---

## R-006 — Deactivated Account Error Message (Optional Hardening)
**Finding:** CL-002  
**Severity:** INFORMATIONAL  
**Effort:** 30 minutes  
**Owner:** Backend engineer  

### Problem
When a deactivated account attempts login, the response is `{"detail":"Invalid credentials"}` — the same message as a wrong password. This is correct for security (prevents enumeration). However, a deactivated user has no way to know their account is deactivated without contacting an admin.

### Options

**Option A — Keep current behavior (recommended):**  
No change. The ambiguous message is a valid security design choice. Any information about account state could be used to enumerate valid accounts.

**Option B — Return a distinct message after authentication (not before):**  
On successful password verification but active-status check failure, return:
```json
{"detail": "Your account has been deactivated. Please contact your administrator."}
```
This only leaks account status to someone who already knows the correct password — which is acceptable.

---

## R-007 — Stale Running Query Cleanup
**Finding:** Reliability gap (not in findings register)  
**Severity:** INFORMATIONAL  
**Effort:** 2 hours  
**Owner:** Backend engineer  

### Problem
If the Render worker restarts while a query is in `running` state, the run stays stuck at `running` indefinitely. Users see a hung query with no way to clear it except manual cancellation (which may also fail if the run object is gone from memory).

### Fix

Add a startup hook that marks old `running` runs as `failed`:

```python
# In backend/app/main.py, inside the lifespan context manager:
@asynccontextmanager
async def lifespan(app: FastAPI):
    # On startup, clean up runs that were left running from a previous worker
    async with AsyncSession(app_engine) as session:
        cutoff = datetime.utcnow() - timedelta(minutes=30)
        await session.execute(
            update(QueryRun)
            .where(QueryRun.status == "running", QueryRun.updated_at < cutoff)
            .values(status="failed", error="Query interrupted by server restart.")
        )
        await session.commit()
    yield
```

This runs at startup and is idempotent.

---

## R-008 — Redis-Backed Rate Limiting
**Finding:** Architecture gap  
**Severity:** INFORMATIONAL  
**Effort:** 4 hours  
**Owner:** Backend engineer  

### Problem
`slowapi` uses in-process memory for rate limit counters. On Render free tier (single worker), this is functionally equivalent to a shared limiter. If the deployment is scaled to multiple workers or if Render upgrades to multi-instance, rate limits would become per-instance and attackers could bypass them by routing to different instances.

### Fix

If multi-instance deployment becomes a requirement:
1. Add Redis to the stack (Render Redis add-on, or Upstash free tier)
2. Replace slowapi's default limiter with `slowapi_redis`:

```python
from slowapi_redis import RedisRateLimiter
from redis import Redis

redis = Redis.from_url(settings.redis_url)
limiter = Limiter(key_func=get_remote_address, storage_uri=settings.redis_url)
```

This is not needed until multi-instance deployment.

---

## Implementation Order

For immediate production health:

```
Day 1 (5 minutes total):
  1. R-001: Update ANALYTICS_READER_DATABASE_URL in Render (5 min)
     → Core feature becomes operational

Day 1-2 (1 hour total):
  2. R-003: Disable OpenAPI docs in production (15 min code change + deploy)
  3. R-005: Set VITE_DEMO_CONTROLS=false in Vercel (15 min)
  4. R-002: Add security headers middleware (30 min code change + deploy)

This sprint:
  5. R-004: Add LLM timeout (2 hours)

Backlog:
  6. R-007: Stale run cleanup (2 hours)
  7. R-006: Deactivated account message (30 min, optional)
  8. R-008: Redis rate limiting (4 hours, only if scaling)
```

---

## Controls That Require No Changes

The following security controls were audited and found **correctly implemented**. No changes required:

- Argon2id password hashing with timing-safe dummy_hash
- JWT algorithm confusion prevention
- Refresh token rotation with server-side storage
- Cookie flags (HttpOnly, Secure, SameSite=none)
- Per-request database lookup for user status/role
- CSRF middleware (Origin header check)
- CORS (single origin, credentials allowed)
- SQL validator (all 13 steps, fails closed)
- Per-transaction SET TRANSACTION READ ONLY + statement_timeout
- SQL execution on rewritten SQL only (never original)
- PII column approval gate
- Self-approval prevention with SELECT FOR UPDATE
- Re-validation on approval resume
- Reviewer bypass for own queries
- Admin self-protection (self-role-change, self-deactivation)
- Last-admin protection with SELECT FOR UPDATE
- Role and status immediately reflected (per-request DB lookup)
- Separation of querypilot and shop_analytics databases
- No sensitive query rows persisted to database
- ai/ layer cannot import from backend/ (dependency injection only)
- Production secrets not in source (render.yaml sync:false)
- Debug mode off in production
