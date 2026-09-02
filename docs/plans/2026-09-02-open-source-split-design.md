# Open-source split: the gateway goes public, the backend does not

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
| `sdks/python/`, `sdks/typescript/` | — | the thin producers |
| `fly/gateway/Dockerfile`, `docker-compose.yml` | — | so self-host is a real path, not a claim |

Roughly 8,700 lines plus the SDKs.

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

## Repo layout

A separate public repo, not a `public/` directory. The private repo depends on published
versions of `valuemaxx-core`, `valuemaxx-capabilities`, `valuemaxx-capture` and
`valuemaxx-gateway` instead of `{ workspace = true }`.

That is the real cost of this split and it should be stated plainly: **you lose the
single-workspace edit-and-test loop for the capture path.** A change to `capture` becomes
a publish plus a bump in the private repo. That is the price of the trust artifact.

## Licence

**Apache 2.0.** Permissive, which is what a trust artifact needs — a licence that makes
self-hosting legally awkward defeats the purpose. Nothing worth protecting is in the
public repo.

**Fix before anything ships:** `sdks/typescript/LICENSE` is already Apache 2.0 while
`sdks/typescript/package.json` says `"license": "UNLICENSED"`, and both are in the
published tarball. npm is currently being told two different things. `sdks/python`
declares `LicenseRef-Proprietary` and needs the same correction.

The root `LICENSE` stays all-rights-reserved for the private repo.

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
