# SaaS build-out — plan and progress

valuemaxx becomes a hosted product. Landing page → sign in → onboarding → console.
This file is the running state of that work; update the checkboxes as things land.

## Target architecture

| Piece | Runs on | Notes |
|---|---|---|
| Landing page | Fly app `valuemaxx-web`, static | `valuemaxx.com` |
| Console (React SPA) | served by `valuemaxx-app` | `app.valuemaxx.com` |
| Backend (FastAPI + `packages/*`) | Fly app `valuemaxx-app` | same app serves the SPA |
| Gateway | Fly app `valuemaxx-gw` | multi-region, on the request path |
| Postgres + auth | Neon | Managed Better Auth; session rows live in our own DB |

Rationale for the split is in the session notes: the gateway has different failure
tolerance, deploy cadence and geography from the backend, and an eval funnel run must
never contend for CPU with customer traffic.

## Auth model

Neon Managed Better Auth is the identity provider. Credentials, email verification and
OAuth are its problem. **Session rows land in our own Neon Postgres**, so the Python
backend verifies a request by reading the session table — no Node runtime required.

That verification sits behind a port (`packages/auth`) with two adapters:

- `NeonAuthSessionVerifier` — reads the Better Auth `session` / `user` tables
- `DevSessionVerifier` — a fixture for local work and tests

If Neon's schema differs from what we assume, only the adapter changes. This follows
AGENTS.md §3.4 (pluggable seams are honored).

## Tenancy

A Neon Auth user belongs to an organization; the organization is the valuemaxx tenant.
`tenant_id` on every capability input is already overridden from the authenticated
principal by `apps/api/src/valuemaxx/api/projection.py`, so the change is to resolve the
principal from a session cookie instead of only an API key. Both must work: the console
uses sessions, the gateway and SDKs use `x-vmx-key`.

## Progress

### 1. Auth
- [x] `packages/auth` — session verifier port, typed models, tests
- [x] Neon adapter reading the Better Auth session table
- [x] `PrincipalResolver` — key first, then session, fails closed
- [x] Wire the resolver through `projection.py` and `mcp_route.py`
- [ ] Ingest key issuance per tenant (`vmx_...`), stored hashed

### 2. Frontend
- [ ] `apps/web` scaffold — Vite + React + TS, strict tsconfig
- [ ] Design tokens extracted from the canvas artboards
- [ ] Landing page (no open-source references, CTA → app.valuemaxx.com)
- [ ] Sign in / sign up against Neon Auth
- [ ] Onboarding: create org → key → base URL → live "waiting for first call" → first outcome
- [ ] Console screens 1–4 wired to capabilities

### 3. Backend gaps the console needs
- [ ] `Dimension.CALL_SITE` in the metrics grammar
- [ ] Time bucketing in `run_metric` (every trend line depends on it)
- [ ] Config lineage capability (list baselines for a call site)
- [ ] Deployment list capability (per outcome, per call site)
- [ ] Live outcome non-inferiority since a deployment went live
- [ ] Rollback-signal series capability

### 4. Deploy
- [ ] `fly/app/fly.toml`, `fly/gateway/fly.toml`, `fly/web/fly.toml`
- [ ] Dockerfiles for each
- [ ] Migrations on release, not on every boot
- [ ] Secrets documented (`NEON_AUTH_BASE_URL`, `DATABASE_URL`, …)

### 5. Docs
- [ ] README rewritten as a hosted product — no Apache-2.0, PyPI, npm, docker run, self-host

## Left for the human

Only credentials:

- ~~a Fly account~~ — `flyctl` v0.4.83 is installed and authenticated locally
- a Neon project + `DATABASE_URL` + `NEON_AUTH_BASE_URL`
- a domain pointed at Fly

Everything else should be committed and runnable before those exist.
