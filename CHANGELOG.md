# Changelog

All notable changes to valuemaxx. This project follows [Semantic Versioning](https://semver.org/).
Pre-1.0, the public API may change between minor versions; the pip and npm packages
always ship the same version (see [RELEASING.md](./RELEASING.md)).

## Unreleased

## [0.6.3] — 2026-08-27

### Fixed

- Policy-change triggers now compare a deterministic hash of semantic guardrails and
  provider references instead of timestamps. Unchanged legacy cycles are backfilled
  on save, so the scheduler neither misses a real policy change nor pays to retest an
  unchanged one.

## [0.6.2] — 2026-08-27

### Fixed

- Re-submitting an unchanged continuous policy is now semantically idempotent and
  preserves its prior change timestamp. Legacy future timestamps are repaired to the
  last completed check, preventing an unchanged dashboard save from launching another
  paid experiment.

## [0.6.1] — 2026-08-27

### Fixed

- Continuous policy timestamps are now assigned by the injected server clock rather
  than accepted from a client. A future client timestamp could otherwise make every
  scheduled check look like a fresh policy change and bypass the experiment cooldown.
- Scheduled maintenance waits for its configured interval after process startup,
  avoiding a burst of paid provider calls during routine restarts or rolling deploys.

## [0.6.0] — 2026-08-27

### Added

- A durable continuous optimization control loop per call site, with scheduled checks
  plus public configure/run/status capabilities. New evidence, baseline, policy,
  model-catalog, price, and incumbent performance changes are typed triggers; cooldowns
  prevent repeated paid experiments and every no-op remains auditable.
- Complete cycle reports retain incumbent observations, every tested or skipped
  candidate, quality, projected cost and savings, median/p95/p99 latency, constraint
  verdicts, aggregate/per-model experiment spend, and the final recommendation reason.
- The dashboard now enables continuous monitoring and renders retained cycle history
  rather than treating one clicked experiment as the whole product.

### Changed

- Automatic candidate selection now exposes typed per-candidate trial rows instead of
  requiring dashboards to parse tested/skipped provenance from a methodology string.

## [0.5.2] — 2026-08-27

### Added

- The local dashboard now includes a guided automatic model optimizer: choose a
  workload, express the p95 slowdown budget as a percentage, enable provider secret
  references, and receive a polled pass/no-switch result with projected cost, quality
  CI, experiment spend, and incumbent-versus-candidate median/p95/p99 latency.

### Fixed

- Dashboard eval forms now request environment-variable references instead of
  misleading users into pasting plaintext provider keys.

## [0.5.1] — 2026-08-27

### Fixed

- Experiment-cost coverage no longer becomes partial merely because a price card omits
  a separate reasoning rate; reasoning tokens are embedded in and already priced as
  output, so treating them as a second unpriced class was double-accounting.

## [0.5.0] — 2026-08-27

### Added

- Measured candidate and matched-incumbent p50/p95/p99 latency on every eval artifact,
  with an optional `max_latency_factor` p95 slowdown budget that blocks a recommendation
  when the candidate is too slow or either side is unmeasured.
- `run_automatic_eval_funnel`, which price-shortlists cheaper models, live-tests a
  bounded set on the same captured workload, and selects the cheapest candidate that
  passes quality, cost, and latency while retaining tested/skipped provenance.
- Provider-usage-based experiment cost accounting, including aggregate spend across
  every automatically tested model, a per-model breakdown, and an explicit completeness
  note when usage or pricing is unavailable. Judge overhead is currently excluded.

## [0.4.2] — 2026-08-27

### Added

- Workload-scoped evals via `call_site_id` across replay, cost estimation, and
  candidate discovery, with the scope retained in captured replay records.
- Recommendation responses now retain the evaluated candidate even when it loses and
  expose the parity confidence interval and methodology, including an explicit
  no-switch reason.

### Fixed

- Eval completion no longer automatically recommends the tested candidate. A switch
  now requires both parity at or above the declared floor and a cheaper repricing of
  the incumbent's observed traffic.
- Recommendation reports no longer invent monthly spend, latency percentiles, human
  label counts, or a stronger label source than the graded cases actually used.
- Replay excludes other models, unrelated call sites, and provider-success-only runs;
  when outcomes are wired, only app-confirmed exact/deterministic runs are eligible.
- Opt-in gateway replay capture retains the original chat request body, preserving
  system/developer roles and structured-output constraints instead of flattening the
  conversation into one user message.

## [0.4.1] — 2026-08-27

### Added

- Provider-independent candidate replay: an Anthropic judge can now evaluate a
  DeepSeek, OpenAI, or Anthropic candidate using the candidate's ephemeral BYO secret
  reference and native wire contract.
- Automatic switch-candidate discovery, ranked by repricing the tenant's observed
  cache/input/output mix against current price cards.
- Explicit opt-in prompt/response capture (`x-vmx-capture-content`) for bounded replay.

### Fixed

- Gateway GenAI input telemetry now reports provider-total input (cache included),
  preventing cache-heavy DeepSeek spans from being rejected by the backend.
- Span and strict outcome delivery retry bounded transient backend failures and never
  treat a permanent non-2xx response as accepted telemetry.
- Cost-per-outcome arithmetic preserves full Decimal precision; display rounding no
  longer turns small real costs into zero.
- SQLite ingest enables WAL, a busy timeout, and a longer connection timeout for
  concurrent Worker telemetry.

## [0.4.0] — 2026-08-26

### Added

- First-class DeepSeek gateway support through `/deepseek`, including direct routing,
  streaming and non-streaming cache/reasoning usage, configuration identity and
  bounded deployment mutation. Dated V4 list-price cards remain explicitly estimated.
- Continuous per-call-site configuration optimization: structural cache/duplicate
  lints, rolling template identity, cost prefiltering, 50/200/1000 successive
  halving, constrained evidence frontiers, retained baselines and experiment history.
- Explicit deployment approval/auto policies, fixed 1% → 5% → 25% → 100% rollout,
  fast-signal rollback contracts, and a persisted per-call-site kill switch.
- Gateway stamping for system/tools/parameter hashes and actual served configuration,
  plus bounded model/reasoning/token-cap mutation that remains disabled by default.

### Fixed

- Gateway fail-open retries now retain the original request body after inspection;
  provider failures without usage are recorded as zero-token attempts so error-rate
  guardrails do not silently exclude failures.

## [0.3.0] — 2026-08-18

The release that makes cost-per-outcome correct for **delayed** outcomes — work whose
result is confirmed hours or months later, in another process, under another id. That
is the case the product exists for, and several parts of it were quietly wrong.

### Fixed — numbers that were wrong

- **Entity-bound outcomes charged the whole window's spend.** Cost was narrowed to the
  runs that produced an outcome only when the outcome carried a run id. An outcome
  bound by *entity* — a CRM confirming a meeting days later with only `lead_id` — fell
  through to all spend in the window, so "cost per meeting" was portfolio spend ÷
  meetings, charging every unrelated and failed run to the successes.
- **A shared run's cost was halved on ungrouped metrics.** The split that stops one run
  double-counting across grouped columns was applied unconditionally, so an ungrouped
  cost-per-outcome reported $2.50 of a $5.00 invoice. Under-reporting is the dangerous
  direction: overshooting the provider bill is caught the first time anyone reconciles.
- **The entity-match window was a single global 24 hours.** Anything slower bound to
  nothing at all, silently. It is now declared per outcome (`entity_window_days`),
  because only the caller knows whether their lag is an hour or a quarter.
- **`POST /v1/alias` failed against a real database** — the route passed a string to a
  UUID column. It had only ever been exercised against test doubles.

### Added

- **Entity aliasing** (`POST /v1/alias`). Work that starts anonymous (`session_id`) and
  later becomes known (`lead_id`) no longer orphans its spend. Resolution is a
  transitive, symmetric closure applied at *query* time, so nothing already captured is
  rewritten and an alias asserted months later still re-joins the history it names.
- **The optimization loop.** `evaluate_switch` compares cost **per outcome** on both
  sides, not cost per token — a model that halves the token bill while dropping the
  outcome rate has made each outcome dearer, and only this framing catches it. It runs
  a **non-inferiority** test (the right question for a cost-saving switch; superiority
  would reject every good one) and reports what each confidence bar would cost in units
  per arm, so a team can pick a bar it can afford to prove.
- **Gateway-side experiment assignment.** Declare arms with `x-vmx-variants` and the
  gateway assigns deterministically on `(experiment, run id)` — one unit stays in one
  arm across every call it makes — and echoes the choice back in `x-vmx-variant`.
  A host-set variant always wins.
- **`causal_evidence`**, the fourth honesty axis (`observational` / `holdout` /
  `randomized`). A strong binding tier proves an outcome came from a run, *not* that
  the run caused it; only a withheld or randomised experiment earns anything stronger.
- **`shared_attribution_count`** on every metric cell — how many of its runs also
  produced a different outcome, so a split figure never renders as a measured one.
- **`latency_ms`** on every span, plus `x-vmx-experiment` / `x-vmx-variant` /
  `x-vmx-app`. Captured now because a variant stamp cannot be added to traffic
  after the fact.

### Changed

- **Every outcome reply now states whether the event attached.** A 200 with a null tier
  used to mean two very different things — "carried a join key and matched nothing" and
  "carried no join key at all" — and both read as success. Replies now carry `attached`,
  `attachment` and, when unattached, a `hint` naming what the caller can change.
- **The dashboard leads with cost per outcome**, with every honesty signal rendered
  inline, unattributed spend as a visible row rather than an omission, and "insufficient
  data" as a named state instead of a bare dash.

### Documentation

Rewritten around the gateway and the outcome contract, after two blind-agent
onboarding tests. Both initially failed; the fixes include the OpenAI streaming
requirement (`stream_options.include_usage`, without which capture is silently zero),
per-call vs per-client headers, outcomes older than the 35-day window, and an honest
account of what the inbound-webhook path does *not* yet do.

## [0.2.2] — 2026-08-07

Earlier releases predate this changelog. See the git history for detail.
