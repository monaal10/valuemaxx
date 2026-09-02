# SaaS build-out — plan and progress

valuemaxx becomes a hosted product. Landing page → sign in → onboarding → console.
This file is the running state of that work; update the checkboxes as things land.

## Target architecture

| Piece | Runs on | Notes |
|---|---|---|
| Landing page | Fly app `valuemaxx-web`, static | `valuemaxx.dev` |
| Console (React SPA) | served by `valuemaxx-app` | `app.valuemaxx.dev` |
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

### 0. Neon — done
- [x] Project `valuemaxx` (`delicate-paper-61563052`), org `Valuemaxx`, `aws-us-east-2`, PG 18.6
- [x] Org-scoped API key in `.env`; global CLI profile untouched
- [x] Postgres reachable from Python (pooled + direct URLs captured)
- [x] Neon Auth already enabled — Better Auth, with a **JWKS endpoint**
- [x] Organization plugin on (10 orgs, 100 members, creator = owner) — this is our tenancy
- [x] Email + password on (OTP verification available)
- [x] Google OAuth on, via Neon's shared app
- [ ] GitHub OAuth — **needs our own client id/secret**, Neon has no shared GitHub app

**Two things learned that the code must handle:**

1. Neon's URLs carry `sslmode` and `channel_binding`; asyncpg rejects both and wants
   `ssl=`. Strip them and pass `connect_args={"ssl": "require"}`.
2. Neon Auth issues **JWTs** with a JWKS endpoint, not just opaque sessions. Verifying
   a JWT is stateless — no query on the request path — so that should become the
   primary path, with the session-table read kept as the fallback for opaque tokens.

### 1. Auth
- [x] `packages/auth` — session verifier port, typed models, tests
- [x] Neon adapter reading the Better Auth session table
- [x] `PrincipalResolver` — key first, then session, fails closed
- [x] Wire the resolver through `projection.py` and `mcp_route.py`
- [x] Session storage adapter — reads Neon's Better Auth tables (schema read from the
      live database, not guessed: `neon_auth`, camelCase, `activeOrganizationId` is
      TEXT while memberships are uuid). Active org re-checked against current
      membership; a banned user's session dies at once.
- [x] Auth proxy actually mounted — it existed and was wired nowhere, so sign-in 404'd
- [x] Ingest key directory — a key minted in onboarding now authenticates the next
      request. A directory failure refuses rather than falling through to the cookie.
- [ ] JWKS verifier (stateless; a latency optimization over the table read, not a gap)
- [x] Ingest key issuance — `issue_ingest_key` capability, key shown once, SHA-256 stored

### 2. Frontend
- [x] `web/console` — Vite + React 19 + TS, strict + noUncheckedIndexedAccess + exactOptionalPropertyTypes
- [x] `web/shared/` design system — tokens, base, components (one source, every surface)
- [x] Landing page — no open-source references, CTA → app.valuemaxx.dev, verified in Playwright at 1440 and 390
- [x] Auth proxy at `/api/auth/*` — first-party cookies, domain stripped, SSRF-safe
- [x] Sign in / sign up — Google, GitHub and email, one component in two modes
- [x] Onboarding — workspace → key → snippet → **waits for a real captured call**

- [x] Outcomes screen wired to `run_metric` / `capture_healthcheck`, with a real empty state
- [x] Settings screen — provider keys (save / list / revoke), on a shared `Shell`
- [x] Workloads screen — call-site picker driving policy, active deployment, the
      configuration frontier and the check history in ONE view (the user's own
      "these could be one screen with a picker" call). Rendering it against real
      data found the denominator bug below.
- [x] Outcome drill-down — trend + where the money goes, from a row on Outcomes
- [x] Attribution — what could not be bound, and why
- [x] Capture health — and it no longer says "alive" over total silence
- [x] `issue_ingest_key` wired end to end (store + resolver + assembly)

### 2b. Customer provider keys
A hosted customer cannot set an env var on our servers, so either we hold their LLM
provider key or the optimization loop cannot run a candidate model — which is the
product. Held encrypted; the plaintext crosses the wire once, inbound.

- [x] `SecretBox` — AES-256-GCM, fresh nonce per seal, master key in the env only
- [x] `valuemaxx_provider_key` table + repo + migration 0007 (one live key per
      provider per tenant, so "update my key" cannot leave two)
- [x] `save_provider_key` / `list_provider_keys` / `revoke_provider_key`
      (save has NO MCP surface — a prompt-injected agent that can store a provider
      key can redirect a tenant's spend to an attacker's key)
- [x] Keys are USED: a `vmx://<tenant>/<provider>` secret ref resolves through the
      store; anything else still reads the env, so self-hosting is unchanged
- [x] Console UI to paste, label and remove them

### 3. Backend gaps the console needs
- [x] `Dimension.CALL_SITE_ID` — unattributed spend buckets as `unassigned`, never dropped
- [x] Time bucketing (`day`/`week`/`month`) — an outcome buckets by the time of the RUN
      it bound to, not its own, or a late outcome splits its unit across two periods
- [x] **A cell's denominator is now its own.** An outcome carries no provider, model,
      agent or call site, so it counted in EVERY cell of those dimensions: two
      workloads with two outcomes between them both reported two. Pre-existing for
      `agent_name`; found by rendering Workloads, not by a test.
- [x] `list_pending_reviews` — `list_review_queue` takes ONE outcome despite the name,
      so there was no way to ask what is waiting for a tenant
- [x] **Three routes to a confident zero, all closed.** A cost ratio is null, never 0,
      when nothing measurable backs it: (1) no attributable spend at all,
      (2) outcomes whose run was never captured — those leave the denominator into
      `uncosted_excluded_count` rather than diluting it, (3) attempts the gateway
      recorded but could not read usage for (a provider error). Each was found by
      driving real data through and reading the output, never by the test suite.
- [ ] Config lineage capability (list baselines for a call site)
- [ ] Deployment list capability (per outcome, per call site)
- [ ] Live outcome non-inferiority since a deployment went live
- [ ] Rollback-signal series capability

### 3b. Gateway port to Python
The TS gateway is Cloudflare Worker shape and cannot run on Fly. Porting it is what
unblocks `fly/gateway`.

- [x] `apps/gateway` package
- [x] `capture.py` — SSE folding, non-streaming observation, inline cost, and the
      Gemini + DeepSeek accumulators (Anthropic and OpenAI are **reused** from
      `packages/capture/terminal.py` rather than rewritten)
- [x] `headers.py` — intent parsing, `x-vmx-*` stripping, variant assignment
      (**verified byte-identical to the TS assignment** and pinned by a golden)
- [ ] `config.py` — request body prep, config identity hashing, deployment policy
      (**deferred**: nothing on the sign-in → onboard → dashboard path needs it; the
      gateway captures and reports without it)
- [x] `report.py` — span and outcome reporting, with the retry policy
- [x] `app.py` — the ASGI proxy: stream passthrough, same-pass capture, fail-open
- [x] `/v1/outcome` forward — and NOT the TS re-send-on-failure, which double-bills
- [x] `wiring.py` + `settings.py` + `__main__.py` — httpx transports, env config, entrypoint
- [x] `fly/gateway` — image **built and run**: real egress to OpenAI verified

### 4. Deploy
- [x] `fly/app` — backend + console, one origin, one image
- [x] `fly/landing` — Caddy static, CSP set, suspends when idle
- [x] `fly/gateway` — unblocked; own app, own image, never suspends, connection-based
      concurrency (a proxied stream holds its connection for the whole generation)
- [x] Dockerfiles for app and landing
- [x] Migrations on release, not on every boot — a first migration against Neon took
      ~40s and even a no-op check costs ~4s, both longer than the health check's 10s
      grace, so a migrating machine was killed before it could pass; and with >1
      machine every boot raced the others through an unlocked alembic upgrade
- [x] `normalize_database_url` — a pasted Neon URL carries `sslmode`/`channel_binding`,
      which asyncpg rejects at first connect (= ASGI startup), so the deployment failed
      to boot on the URL the provider tells you to use
- [x] Secrets documented in `.env.example` and the fly.toml comments

### 5. Docs
- [x] README rewritten as a hosted product — no Apache-2.0, PyPI, npm, docker run, self-host

## Frontend layout

Two deployables, under `web/` rather than `apps/` — `apps/*` is a uv workspace
member glob, and a directory there without a `pyproject.toml` breaks every uv command.

- `web/landing` — static HTML/CSS/JS. No framework: it is a marketing page with one
  canvas figure and some CSS motion, and shipping React to render that would be silly.
- `web/console` — Vite + React 19 + TS strict. The SPA behind sign-in.

## Never-run paths, now run

The pattern of the last few sessions: every serious bug came from driving real
data through a path nobody had ever executed, not from the test suite (green
throughout at 2000+ tests).

- **Signing back IN.** Every test signed UP. A returning user was sent to create a
  SECOND workspace with their real data invisible behind the first — Better Auth
  hangs `activeOrganizationId` off the session, not the user. Day-two retention
  was zero. The backend was already correct; only the console's routing was wrong.
- **Onboarding step 3.** It polled `capture_healthcheck().alive` — hardcoded true —
  and announced "a call came through and was priced" before any traffic existed,
  at the one moment whose job is to confirm the integration works.
- **Gateway → backend → dashboard.** Now run with both images on one network: a
  provider error passes through verbatim and still becomes an attempt.
- **Streaming through the gateway image.** Frames reach the client at 0.08 / 0.12 /
  0.17 / 0.22s rather than in one burst, and the terminal usage block prices to
  $0.018452 — exactly 4321 in + 765 out at gpt-4o rates.

## Verified end to end

Walked in a browser against real Neon, not asserted: land → sign up → create
workspace → issue an ingest key through the session cookie → send a span with that
key → record an outcome that binds at `exact` → read `$0.0081 per ticket_resolved`
off the dashboard. Four bugs were only findable this way and are fixed:

1. the session cookie name and its `<token>.<signature>` shape were both wrong
2. the legacy dashboard shadowed the console at `/`
3. the ingest-key directory failed on Postgres only (loop affinity) — now held by a
   conformance rule, because an integration test passed with the bug reintroduced
4. organization slugs collided globally across tenants

Plus, on the landing image: it shipped unstyled (a Caddy rewrite broke relative
paths), its hero canvas never ran (CSP blocked the inline module), and the canvas
was stretched (fixed height, fluid width).

## Legal pages

`/privacy`, `/terms` and `/security` were linked from the footer and all three
404'd — on a page carrying a Privacy and a Terms link that is more than a broken
link.

- **Security** is complete and factual: it describes what the code does today.
- **Privacy** is factually accurate about what is collected and where it lives, and
  carries a visible banner saying counsel has not reviewed the commitments a
  privacy policy has to make (retention, lawful basis, subprocessors, rights,
  transfer mechanism).
- **Terms** is deliberately NOT drafted. It is a contract, and its substance —
  pricing, service levels, liability, termination, governing law — is a set of
  commercial decisions nobody has made. The page says so plainly and points at
  sales rather than inventing terms someone might ship.

## Console control audit

Enumerated every button, link, select and input on all five screens and checked
each does something. Result: no inert nav items, no href-less anchors, no dead
buttons — but the audit surfaced a safety gap it was not looking for. The console
could turn optimization ON and had no way to stop a live deployment; the escape
hatch existed only as an API call. That is now a button, and it confirms from the
kill switch's own response rather than from re-reading the deployment, because
once stopped there IS no active deployment and the flag it used to watch is null.

Still API-only, and deliberately: **authorising** a deployment. It comes out of a
recommendation, and that flow is not surfaced yet, so a button for it would be
premature. Stopping one had to exist regardless — a deployment can be authorised
from the API and then need stopping by whoever is looking at the dashboard.

## Left for the human

Only credentials:

- ~~a Fly account~~ — `flyctl` v0.4.83 installed and authenticated
- ~~a Neon project~~ — wired, verified, key scoped to the right org
- a **GitHub OAuth app** (client id + secret) — Neon has no shared GitHub app
- ~~Neon trusted origins~~ — `https://app.valuemaxx.dev` added and verified
  (an untrusted origin is still refused)
- an **email provider** in Neon, before `require_email_verification` can be turned on
- **rotate `NEON_API_KEY`** — it was pasted into a chat transcript during setup
- **set `VALUEMAXX_SECRETS_KEY`** — 32 random bytes, base64url. Without it the
  provider-key routes are simply absent (better a missing route than encrypting
  customer credentials with a default). Generate with
  `python -c "from valuemaxx.auth.secrets import generate_master_key as g; print(g())"`
- a domain pointed at Fly
- **counsel review of `/privacy`, and a real `/terms`** — the page is honest about
  being a placeholder, but it cannot stay one past launch
- `https://docs.valuemaxx.dev` is linked from the landing nav and does not exist yet

Everything else should be committed and runnable before those exist.
