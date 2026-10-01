# Campaign attribution local implementation — September 9, 2026

This change is local and uncommitted on `codex/gtm-attribution`, based on product
commit `0225024`. It has not been deployed and records no live attribution.

`POST /record_acquisition` is generated from the capability registry (API, MCP,
CLI). The authenticated principal supplies the tenant; body tenant values are
overridden by the existing projection. Request allows only `source` (x, linkedin,
hn, producthunt, seo, direct, referral, unknown) and an optional 1–64 character
lowercase slug `campaign`. Unknown fields, emails and URLs are rejected.
The client wrapper throws on HTTP non-2xx, so a failed persistence does not clear
pending context. A success response indicates receipt handling, not new-company
signup or causal acquisition.

Migration `0016` (after `0015`) adds `valuemaxx_acquisition` with tenant UUID primary
key, source, nullable campaign, server received_at and tenant index. Conflict is
DO NOTHING: retries cannot overwrite first receipt. No changes to Neon Auth
schema or user records. Deployment must migrate the server before enabling the
client. Rolling back client/server code can leave this additive table in place;
downgrading destroys campaign evidence and is unnecessary for code rollback.

Landing links retain only allowlisted campaign tags. Console captures them before
OAuth and keeps them for at most 24 hours in this tab's first-party sessionStorage.
No cookies, email, raw referrer, arbitrary query string or auth tokens are stored.
Only a successful new-organization creation binds the context. Delivery begins
after that organization becomes active, is nonblocking, and can retry on refresh
only for the same organization. Missing/expired/blocked storage stays unknown.
Existing users are not automatically classified as new acquisitions.

## Required release integration

**Do not deploy this worktree's base landing image as-is.** Today's live guide,
www redirect, robots and sitemap are uncommitted in
`/private/tmp/valuemaxx-gtm-first-guide`; root must merge the new landing bridge
and script include into that release worktree. Include it on guide CTA pages as
well as the homepage. Preserve existing Caddy/Docker/source assets. No Caddy change
is needed here. Console/server can be reviewed independently against their verified
base, but normal repository gates and release verification still apply.

The GTM registration probe still needs an optional read of this receipt table after
deployment. These self-reported campaign labels do not substitute for reviewed
canonical-company mapping or a settled signup/activation definition. Organic
visitors lacking campaign labels remain unknown; no inferred search credit.

## Verification

Tests were written and observed failing before implementation (missing endpoint,
missing browser modules). Real Postgres integration exercises the full projected
HTTP endpoint and actual persistent first-write behavior across tenants. Browser
module tests exercise OAuth continuation, expiry, invalid/private values,
restricted/damaged storage, returning users, wrong workspace and failure/retry.
Tooling guards pin early capture, new-org binding and landing asset packaging.
These tests do not establish live browser signup-to-attribution, Google indexing,
canonical-company identity or production activation. Root review required before
any deployment; no production signup was submitted.

Verified local results: 17 focused server/auth/tooling tests; 9 browser-module
tests; 1 real Postgres HTTP/persistence test; 227 conformance tests with 2 existing
skips. New core/auth/repository line+branch coverage is 95.24%. Changed Python
lint/format and scoped strict Pyright pass; full console TypeScript check passes.
The entire monorepo suite has not been run. The initial isolated Pyright invocation
could not resolve the shared environment; rerunning with explicit worktree source
paths and the existing product virtualenv produced zero errors/warnings.

Review fixes: the request now requires `expected_organization_id`. This is checked
against the authenticated tenant after projection replaces any body tenant ID; it
never selects the tenant. A cross-tab active-workspace switch returns HTTP 422 and
writes nothing, keeping the pending browser receipt. The record/table omit this
request-only consistency field. A regression drives the same pending body first
with the wrong authenticated tenant, then the correct tenant, and verifies only
the intended row exists. Validation uses a typed Pydantic error with JSON-safe
context because generic ValueError context is not serializable in the existing
projection's error renderer.

Landing first-touch source/campaign labels now also survive same-origin page
navigation in bounded 24h sessionStorage, so tagged homepage → untagged guide →
signup preserves provenance. The shared bridge must load on both pages. No full
URL or arbitrary query is persisted. Blocked storage leaves the direct tagged
signup handoff available, while later untagged hops remain unknown.

Post-review verification (both findings fixed): 12 browser tests, 7 focused
API/Postgres/tooling tests and 96.23% new-module coverage. Broader server/auth/core/
store/conformance/tooling collection: 903 passing, 2 existing skips after rerunning
13 socket/package-resolution tests with network permission. Full repository Ruff
check passes. Full strict Pyright has zero errors and 12 warnings outside the new
modules. Native local backend+console image build passes `bun install
--frozen-lockfile`, strict console build and backend wheel packaging. Native image
architecture is linux/arm64; production must use its required architecture.

Actual review commands (the temporary runner selects this worktree's source paths
while borrowing the pre-existing product virtualenv; it does not edit that env):

```
/Users/monaal/antitokenmaxxing/.venv/bin/python /private/tmp/run-attribution-tests.py apps/server/tests packages/auth/tests packages/core/tests packages/store/tests/unit tests/conformance tests/tooling --ignore=apps/server/tests/integration -q
/Users/monaal/antitokenmaxxing/.venv/bin/python /private/tmp/run-attribution-tests.py packages/core/tests/test_serving.py tests/tooling/test_public_repo_assembly.py -q
/Users/monaal/antitokenmaxxing/.venv/bin/python /private/tmp/run-attribution-tests.py apps/server/tests/test_acquisition_wiring.py apps/server/tests/integration/test_acquisition_on_postgres.py tests/tooling/test_acquisition_contract.py --cov=valuemaxx.core.acquisition --cov=valuemaxx.auth.acquisition --cov=valuemaxx.store.repositories.acquisition --cov-branch --cov-report=term-missing -q
npm --prefix web/console run test:acquisition
npm --prefix web/console run typecheck
/Users/monaal/antitokenmaxxing/.venv/bin/ruff check .
/Users/monaal/antitokenmaxxing/.venv/bin/pyright --project /private/tmp/pyright-attribution-all.json
docker build -f fly/app/Dockerfile -t valuemaxx-attribution-review:20260909 .
```

Final local image: `valuemaxx-attribution-review:20260909`, image ID
`sha256:3e4ea6c9446a0f7b4a3caa8359f19b4ed534a3f65d1a3616fdc0b01e585d2547`.
Packaged-image smoke passed: wrong expected organization rejected; correct request
persisted; replay did not overwrite first source; built console includes expected
organization guard. Command:
`docker run --rm -i valuemaxx-attribution-review:20260909 python < /private/tmp/attribution-image-smoke.py`.
No container remains running. No remote image export or deployment occurred in
this task. Root reported automatic review rejected registry export pending explicit
user authorization; no retry or alternative remote transfer was attempted.
