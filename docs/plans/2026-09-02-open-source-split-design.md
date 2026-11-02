# Open-source split: the gateway goes public, the backend does not

> **Superseded on 2026-11-02.** The whole repository is now public under Apache-2.0,
> so there is no open subset to split out. `scripts/assemble_public_repo.py`, its
> test and the release job that pushed to `monaal10/valuemaxx-gateway` were removed,
> and that mirror was archived. This document is kept as the record of the earlier
> open-core decision.

Status: design, not yet executed. Written 2026-09-02.
Motivation: `docs/gtm/2026-09-02-gtm-plan.md` §5, "Open source and agent-native distribution".

## Why

The hardest objection in this product's sales motion is not price or value. It is
"you want your proxy in front of my production LLM traffic, holding my provider key."
No landing page copy answers that. Publishing the source does, because the buyer can
read exactly what happens to their key and, if they are paranoid, run it themselves.

It also happens to be the component worth the least. The gateway is a reverse proxy
plus a pricing table. Someone who self-hosts it gets correct cost per call, which
Helicone gives away free. They cannot build cost per outcome from it, because the
binding cascade, reconciliation, eval and optimization are not in the box.

## What goes public

| Path | Lines | What it is |
|---|---:|---|
| `apps/gateway/` | 2,116 | the observe-only reverse proxy: `app.py`, `capture.py`, `headers.py`, `report.py`, `arm.py`, `config.py`, `wiring.py` |
| `packages/capture/` | 2,488 | token parsing, streaming terminal-usage recovery, the price book, OTLP ingest |
| `packages/core/` | 3,829 | the typed spine (see "The core question" below) |
| `packages/capabilities/` | 255 | the registry. Zero valuemaxx dependencies, fully standalone |
| `sdks/typescript/` | — | the thin producer, self-contained |
| ~~`sdks/python/`~~ | — | **held back — see below** |
| `fly/gateway/Dockerfile`, `docker-compose.yml` | — | so self-host is a real path, not a claim |

9,282 lines of Python, plus the TypeScript SDK.

**The Python SDK cannot go in the first cut.** `sdks/python/src/valuemaxx/sdk/_bootstrap.py`
imports `valuemaxx.outcomes.instrument.baggage` and `.injection` at runtime — not in a
docstring — and those pull `outcomes.instrument._resolve`, `outcomes.safelog` and
`outcomes.schema`: 473 lines across five files in a package this plan keeps closed.

It does not split by file either. `outcomes/schema.py` holds `RunIdInjectionSpec`, which
the SDK needs, beside `MatchSpec` and `OutcomeRule`, which are the private rules engine's
types. Publishing the Python SDK as-is means publishing the rules engine.

The TypeScript SDK has no such problem: its `baggage.ts` and `injection.ts` are
independent mirrors that name the Python modules only in comments, so it ships.

This costs the split nothing it was for. The objection being answered is "your proxy
holds my provider key" — the gateway holds the key, and the gateway is in. A producer
SDK stamping a run id on an outgoing call is not what anyone is worried about. Moving
`instrument` into `capture`, where a producer concern belongs, is the follow-up that
lets the Python SDK join; it is a refactor with a type to relocate, not a copy.

## What stays closed

`packages/attribution` (the binding cascade), `optimization`, `eval`, `reconciliation`,
`metrics`, `allocation`, `outcomes`, `onboarding`, `store`, `auth`, and every surface:
`apps/server`, `apps/api`, `apps/mcp`, `apps/cli`, `apps/notify`, `apps/eval_runner`,
`apps/agent_integrability`, `web/console`.

## The core question: publish `core` whole, or carve out a subset

The public path needs 11 of core's 25 modules. `apps/gateway` imports `core.serving`
(`DUAL_STACK_HOSTS`, `dual_stack_socket`) and `core.tokens` (`TokenVector`) directly;
`packages/capture` imports `context`, `cost`, `enums`, `errors`, `ids`, `pricing`,
`provenance`, `repositories`, `run` and `tokens`.

**A subset is not actually available.** `packages/core/src/valuemaxx/core/__init__.py`
re-exports all 26 submodules explicitly, so importing *any* core submodule executes
`__init__` and loads the whole package. Shipping a subset means splitting `core` into
two distributions.

**And that fights an invariant we already hold.** The `no_type_outside_core` conformance
rule says no domain type may be defined outside `core`. A two-core world makes that rule
meaningless and would have to be rewritten looser, which AGENTS.md §5a forbids: the
codebase only ratchets tighter.

**Decision: publish `core` whole.**

It is type definitions and repository ABCs, not logic. The honesty model those types
encode — the three axes, every tier value, the cascade's outcomes — is already fully
documented in the public README. A competitor reading `core/optimization.py` learns the
*shape* of a decision; `packages/optimization/service.py` (615 lines), which holds the
decision itself, stays closed. `core/optimization_repositories.py` names methods;
nothing implements them in the public repo.

**Manual review gate before publishing:** `core/provider_key.py` and `core/auth.py`.
Types only, but they are the two modules where a careless docstring could leak something
about key handling. Read both line by line. `packages/auth`, a separate package, stays
closed regardless.

## The conformance problem

**Corrected 2026-09-02 after measuring rather than reading.** The list below was
wrong in both directions: it named three rules that survive the split untouched and
missed four that do not. The distinction that matters is not "mentions the gateway"
but **reads public source out of the tree** — a rule that merely imports
`valuemaxx.core` keeps working once core is an installed dependency; a rule that
opens `packages/capture/**/*.py` does not, because after the split that path is in
site-packages, not the repo.

Measured by AST over all 42 rules, seven break:

| Rule | Reads | Whose concern |
|---|---|---|
| `rule_streaming_no_delta_sum` | `package_src("capture")` | public only |
| `rule_granularity_labeled` | `package_src("capture")` | public only |
| `rule_gateway_telemetry_contract` | `apps/gateway/**` | public only |
| `rule_no_tiktoken_for_cost` | `package_src("capture")` + whole `packages/` scan | **both** |
| `rule_no_type_outside_core` | `package_src("capture")`, capture in `_LOGIC_PACKAGES` | **both** |
| `rule_dependency_direction` | capture in `_LOGIC_PACKAGES` | **both** |
| `rule_replay_workload_scoped` | `packages/eval` **and** `apps/gateway` in one subject | **both** |

Three rules the earlier draft listed do NOT break. `rule_no_secret_logging` and
`rule_wire_semconv_parity` import public modules and never read their files;
`generate_semconv_fixture.py` imports `semconv` the same way. They keep working in
the private repo unchanged, and the public repo wants its own copies of them because
they guard public behaviour — a copy in each, not a move.

**The decision "rules go public with the code they guard" does not survive contact
with four of these.** They guard both sides at once. `no_type_outside_core` exists to
stop a domain type appearing in `attribution` or `metrics` — private packages — but
uses capture as its foundation subject and scans it. `replay_workload_scoped` reads an
eval file and a gateway file and concatenates them.

**Corrected decision, per rule:**

* **Public only (3)** — move to the public repo with the code.
* **Both (4)** — the rule stays private and is RETARGETED off the public tree: its
  foundation subject moves to a private package, and `capture` leaves
  `_LOGIC_PACKAGES`. The public repo carries its own copy scoped to its own tree.
  Two copies of a rule is the price of two repos; the alternative is one repo losing
  the guarantee.

Retargeting is a tightening, not a loosening, so it does not fall foul of AGENTS.md
§5a: each rule still covers every package in its own repo, and no package ends up
covered by neither.

**Two mechanical breakages the earlier draft missed:**

1. `tests/conformance/test_meta.py` asserts `len(_RULES) == 42` exactly. Moving three
   rules out makes it 39 and the suite fails. The count is deliberate — it is what
   stops a rule being quietly deleted — so it is updated, not removed.
2. `rule_no_tiktoken_for_cost` walks `PACKAGES_DIR` and flags any file importing
   tiktoken. After the split that walk simply stops seeing capture **and still
   passes**. A guardrail that silently narrows is worse than one that breaks, so the
   public repo must run its own copy of this scan over its own tree.

## What is already public, whether we meant it or not

**Measured 2026-09-02: `pip download valuemaxx` returns a wheel containing the full
readable source of almost everything this plan calls closed.**

`valuemaxx==0.6.3` on PyPI is a single wheel of 250 files. `scripts/bundle_for_release.py`
force-includes every workspace package into it so that `pip install valuemaxx` is one
self-contained install, and extras gate only third-party *dependencies* — never which
files ship. So the published wheel carries `attribution/cascade.py`, `eval/`, `metrics/`,
`reconciliation/`, `allocation/`, `outcomes/`, `onboarding/`, `store/`, and the whole
`server`/`api`/`mcp`/`cli` backend. The binding cascade — the thing the "Why" section
says a self-hoster "cannot build" — is 250 kB away from anyone with pip.

PyPI versions cannot be withdrawn, so 0.6.3 is public permanently. This is not something
the split can undo; it only changes what the split is *for*.

It is not obviously a mistake, either. `valuemaxx[cli]` and `valuemaxx up` are a
documented self-host backend, and shipping one wheel is what makes them work. The
question this raises is a product question, not a packaging one:

* **If self-host-the-backend is the product**, then "what stays closed" above is fiction
  and should be deleted. The split is then about the *GitHub repo* — a readable,
  auditable, contributable gateway — not about secrecy, and the "worth the least"
  argument in "Why" needs rewriting because it is not true of what we actually ship.
* **If it is not**, `_BUNDLE` in `scripts/bundle_for_release.py` narrows to the public
  set plus what the SDK needs, and `valuemaxx[cli]` stops being a working backend
  install. That is a shipped-product removal, not a packaging tweak.

Until that is decided the split proceeds as a **repo** split, which is correct under
either answer. Nothing below depends on it.

## Repo layout — two repos, one workspace

A separate public repo, and this is cheaper than it sounds because **the public repo is
generated, not maintained.**

```sh
python scripts/assemble_public_repo.py --out ../valuemaxx-gateway
```

`scripts/assemble_public_repo.py` mirrors the public subset out of this workspace and
writes the public `pyproject.toml` (whose uv workspace lists only the four public
members — the private root's `packages/*` glob resolves to nothing there). It also brings
the conformance harness and the rules that read public source, so the public tree ships
with its own guardrails. `tests/tooling/test_public_repo_assembly.py` proves the result
stands alone and imports no private package.

**Your development loop does not change.** You keep working in this monorepo, with every
package as a workspace member. On release you re-run the assembler and push. A change to
`packages/capture` is re-synced by running the script again.

> An earlier revision of this document claimed the split "loses the single-workspace
> edit-and-test loop" and that a capture change "becomes a publish plus a bump in the
> private repo." That was wrong — it predates the assembler, which makes the public tree
> derived output rather than a second working copy.

### Why not simply make this repo public

Not primarily a history problem: `.env` was never committed, and the only secret-shaped
match across recent history is a fixture in `packages/onboarding/tests/`, a package that
stays closed regardless.

The reason is ongoing, not historical. A public repo publishes **every future commit** —
`packages/optimization`, `packages/eval`, the binding cascade. Making this repo public is
a decision to open-source everything from now on, which is a different decision from the
one this plan makes.

## The principle (added after review)

**Open what the customer must trust or must run themselves. Close what produces the
value. Everything else is a dependency, not a decision.**

- **Must be trusted:** `apps/gateway` - it holds the provider key and sees the request
  bytes. This is the only component whose secrecy actively costs sales.
- **Must be trusted, more strongly:** the SDKs. They execute *inside* the customer's
  process. A closed binary running in someone's production app is a harder ask than a
  proxy.
- **Produces the value:** the binding cascade, reconciliation, eval, optimization. Closed.
- **Neither:** `packages/core`, `packages/capabilities`. These are published only because
  the import graph forces it, not on merit.

### Do not over-publish

The first draft of this document published all 3,829 lines of `packages/core` and
justified it because `core/__init__.py` re-exports every submodule, so a subset will not
import. That is a packaging fact, not a reason.

The real cost of publishing the type spine is **not secrecy - it is API commitment.**
Every pydantic model becomes an interface people pin to and file issues about. At two
part-time people who need to change these types freely, that is the tax that matters.

**Decision:** still publish `core` and `capabilities`, because carving a subset breaks
the `no_type_outside_core` conformance rule and AGENTS.md §5a forbids loosening a rule.
But publish them **explicitly as unstable internals**: a header in each README and a
note in `core/__init__.py` stating they are published so the gateway is auditable and
self-hostable, carry no stability guarantee, and are not a supported library. No
semver promise, no deprecation policy.

## Licence

**Apache 2.0 everywhere.** One licence, no split.

An earlier revision proposed GPL-3.0 on the gateway and Apache 2.0 on the SDKs, copying
Helicone (platform Apache 2.0, standalone AI Gateway GPL-3.0). That was over-engineering.
Applying our own test: copyleft on the gateway guards against a competitor forking it —
but the gateway is a reverse proxy plus a pricing table, and "What is already public"
above shows the genuinely valuable packages already ship to anyone with `pip`. A second
licence buys protection for the cheap half while adding dual-licence complexity and
contributor friction, at two part-time people.

Permissive is also what the artifact is *for*. This split is about a readable, auditable,
self-hostable gateway, not secrecy.

**Fix before anything ships:** `sdks/typescript/LICENSE` is already Apache 2.0 while
`sdks/typescript/package.json` says `"license": "UNLICENSED"`, and both are in the
published tarball — npm is being told two different things. `sdks/python` declares
`LicenseRef-Proprietary` and needs the same correction.

The root `LICENSE` stays all-rights-reserved for the private repo.

## SDK public surface — measured against comparables

Every export becomes a public API the moment the repo is public. Trimming is free now
and a major version later.

| SDK | Public exports |
|---|---:|
| Langfuse (Python) | ~7 |
| Langfuse (JS/TS) | ~6 |
| Sentry (Python, top-level API) | 24, for a far larger SDK |
| **valuemaxx (TS)** | **~30** |
| valuemaxx (Python) | 6 |

Shape matters more than count. Sentry's 24 are all user-facing verbs (`capture_exception`,
`set_tag`, `start_span`). Langfuse's docs do not list token counters, span-attribute
builders or instrumentation helpers as public API at all. Sentry keeps a
`SENTRY-INTERNAL-API.md` and namespaces internals under `SentrySDK.internal.*`, with
public-API changes requiring sign-off.

`sdks/typescript/src/index.ts` currently exports `instrumentMethod`, `extractNonStreaming`,
`extractGeminiUsage`, `buildSpanAttributes`, `rangeContains`, `KNOWN_GOOD`,
`AttemptObservation`, all three stream accumulators and the whole `semconv` namespace.
These are instrumentation internals; nobody integrating valuemaxx calls
`extractGeminiUsage`.

**Target surface, both languages, ~6 names:** `init`, the run-binding context, an outcome
recorder, the config type, the effective-config echo, the error type. Everything else
moves behind an explicitly unstable `valuemaxx/internal` subpath with no stability
promise — the same framing applied to `core` above.

## Sequencing

The split and the Show HN are separate events and should not be scheduled together.

1. **Do the split early**, before outbound starts. It exists to answer the trust
   objection on a sales call, so it has to exist before the calls do.
2. **Do the Show HN late**, after two or three teams are wired, so the thread has proof
   in it rather than a promise.

Order of work:

1. Fix both SDK licence declarations.
2. Read `core/provider_key.py` and `core/auth.py` line by line.
3. Scrub git history for secrets before the first push. `.env` is gitignored; verify it
   was never committed.
4. Stand up the public repo with `core`, `capabilities`, `capture`, `gateway`, both
   SDKs, the Dockerfile and compose file, and the six conformance rules.
5. Publish to PyPI and npm; repoint the private repo's `[tool.uv.sources]` from
   `workspace = true` to versions.
6. Confirm `uv run pytest` and `uv run pyright` are clean in both repos before the
   public repo is made visible.

Estimated at about a week. `docs/` never goes public — it contains the GTM plan.
