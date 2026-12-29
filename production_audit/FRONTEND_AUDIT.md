# QueryPilot — Frontend Audit

Audit date: 2026-12-26 / 2026-12-27  
Frontend URL: https://query-pilot-one.vercel.app  
Build: Vite + React + TypeScript + Tailwind CSS  

---

## 1. Build Configuration

### 1.1 Mock Mode

Confirmed via JS bundle inspection:
- `VITE_USE_MOCK` resolves to `false` in production — `useMock = false`
- The `realAuthService`, `realQueryService`, `realAdminService`, and `realProfileService` are used
- Backend URL `https://querypilot-api-fbml.onrender.com` confirmed in bundle

**Status: ✅ PASS** — Real services used in production.

### 1.2 Demo Controls (PROD-004)

- `VITE_DEMO_CONTROLS` is NOT set in Vercel production environment
- `demoControlsEnabled = import.meta.env.VITE_DEMO_CONTROLS !== 'false'` evaluates to `true`
- Result: Demo controls dock appears on every page with text "DEMO Mock data only. Not part of the product."
- This is **factually incorrect** — the app uses real production data

The demo accounts panel is empty in production (`realAuthService.demoAccounts` is undefined, so the array is `[]`). No role-switching buttons appear. The mock failure toggles are non-functional with real services. Only the dock label and button are visible.

**Status: ⚠️ LOW (PROD-004)** — See findings register.

### 1.3 Bundle Secrets Scan

Searched the production JS bundle for sensitive values:
- API key patterns: not found
- Database credentials: not found  
- JWT secrets: not found
- Backend URL: `https://querypilot-api-fbml.onrender.com` — **present and expected** (browser needs it)
- VITE_API_URL value: visible in bundle — expected behavior for Vite env vars

No secrets in bundle beyond the intended backend URL.

---

## 2. Route Protection

### 2.1 RequireAuth Component

`frontend/src/app/RequireAuth.tsx`:
- Wraps all protected routes
- Checks `useAuth()` status (loading/ready) and user presence
- If no user: redirects to `/login`
- If user lacks required role: shows `<ForbiddenPage />`
- Explicitly noted as a UI-only gate: "it does not protect data. The backend must authenticate and authorise every request."

This is correct architecture — route protection is a UX convenience, not a security boundary. All backend endpoints independently authenticate and authorize.

### 2.2 Router Configuration

Protected routes derive role restrictions from `NAV_ITEMS` (the navigation config), which is a single source of truth for both navigation visibility and route access. This reduces the risk of a route being added to the router but missing role restrictions.

### 2.3 Role Enforcement

Analyst: cannot see `/admin/users` or `/approvals` routes in navigation or access them directly (redirected to ForbiddenPage).  
Reviewer: cannot see `/admin/users` route.  
Admin: cannot see `/ask`, `/approvals`, or `/history` routes.

---

## 3. Session Management

### 3.1 Session Polling

`AuthProvider.tsx` polls `GET /auth/me` every 30 seconds and on tab visibility change. When the access token expires (30 min), the provider automatically attempts `POST /auth/refresh`. This provides silent session renewal without page reloads.

If refresh fails (token expired or account deactivated), the user is signed out and shown the login page.

### 3.2 Expired Session Handling

The `auth:expired` custom event is dispatched by the API client when any request returns 401. The auth provider listens for this event and attempts a refresh. This ensures deactivated users are logged out within one request cycle.

---

## 4. API Client Security

`frontend/src/services/api.ts`:

```typescript
credentials: 'include'  // Sends HttpOnly cookies with every request
```

The `credentials: 'include'` flag ensures cookies are attached to every API call. This is correct behavior for cookie-based auth and works with the backend's CORS `allow_credentials: true` setting.

Error handling: 401 responses dispatch `auth:expired` event, triggering session refresh. The `getOrNull` and `postOrNull` methods return `null` on 401/403 instead of throwing, used for silent session checks.

No tokens are stored in `localStorage` or `sessionStorage`. All authentication state flows through HttpOnly cookies.

---

## 5. Console and Network Errors

**Limitations:** Live browser testing was not performed. The following observations are based on code review and API responses.

The API client correctly handles:
- Network failures: propagated as errors to callers
- 401: triggers refresh attempt
- 403: surfaces as ForbiddenPage or error message
- 429: should surface as a generic error (not specifically handled)

**Potential gap:** 429 (rate limit exceeded) responses are not specifically handled in the API client. Users who trigger the rate limiter would see a generic error rather than a "try again in a minute" message.

---

## 6. Example Questions Containing PII Columns

The production bundle includes these example questions:
```
"Who are our top 5 customers by lifetime spend, with their email addresses?"
```

This question is designed to demonstrate the approval workflow by generating SQL that touches `customers.email`. When an analyst asks this question, it correctly enters `awaiting_approval` state. This is intentional.

**Verification:** The prompt injection test confirmed this — LLM-generated SQL containing `customers.email` was correctly routed to approval.

---

## 7. Frontend Summary

| Check | Status |
|---|---|
| Mock mode disabled in production | ✅ PASS |
| No secrets in JS bundle | ✅ PASS |
| Route protection implemented | ✅ PASS |
| Credentials sent with every API call | ✅ PASS |
| Session polling and silent refresh | ✅ PASS |
| Auth state: HttpOnly cookies only | ✅ PASS |
| Demo controls visible in production | ⚠️ PROD-004 (Low) |
| 429 not specifically handled in UI | ℹ️ Informational |
