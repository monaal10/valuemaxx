# Customer evals as an experiment substrate — design

**Status:** proposed, not built. **Date:** 2026-08-31.

Today the optimization loop proves a candidate configuration on one thing: the
customer's production traffic, replayed. This design adds a second substrate — the
customer's own eval suite, which they already wrote, already trust, and already run in
CI — and lets the control loop run it on demand.

## The decision this turns on

**An eval run is a job we dispatch, not code we execute.**

Everything else follows. We do not clone their repo, do not build their environment,
do not hold their secrets, and do not reimplement their harness. We start a job in an
environment they already have, and we receive a typed result.

This is what collapses what looked like two designs into one. A prompt-level suite
(promptfoo YAML, a JSONL of cases) and an agent-level suite (their code, their
retrieval, their tools, their database) differ enormously in what they need to run —
and not at all in how we ask for a run or read the answer. By putting the contract at
the job boundary rather than the execution boundary, the loop never learns which kind
it got.

GitHub Actions is the first host for that job because it is the environment the
customer already provisioned: their code at a known commit, their secrets, their
dependencies. It is not the only possible host, and the contract is deliberately
written so it is not the last (see *Other hosts*).

## What is optional, and what is not

`prod_replay` is not a setting. A tenant cannot turn it off, because a system that has
never looked at the customer's real traffic has no business recommending a change to
it. Customer evals are an opt-in **addition**:

```
customer_evals_enabled: bool     # on the per-call-site policy in control.py
```

"Always on" does not mean "always decisive". Prod replay produces nothing in two
cases that already exist in the code:

* `replay.py` — no content capture, no replay. A tenant who never opted into
  `captureContent` has no comparable cases, and gets an empty case set with a reason.
* `optimization.py` — an underpowered sample returns undecided, and reports what it
  would take ("you have 200 per arm and need 9,308").

So the gate rule is: **a candidate must pass every gate that produced a usable
result.** A gate that produced nothing is reported `not_evaluated` with its reason. It
neither passes nor rejects; it caps the confidence of the verdict.

Two consequences worth stating plainly:

* Turning evals on can never weaken a verdict. It adds a gate, or it adds evidence.
* A tenant with no content capture and no evals gets cost estimates and no quality
  verdict at all. That is true today. The eval substrate is the cheapest way out of it,
  and the console should say so at that moment.

### Why this is worth building

Two things prod replay structurally cannot do.

**Low-volume tenants get a signal at all.** A team doing 200 runs a day will never
reach the sample size a randomized verdict needs. Their eval suite gives a usable
answer on day one — honestly labeled, but usable.

**Inputs that never happened.** Replay can only test what occurred. Their suite holds
the adversarial and edge cases they care about, which is exactly where a cheaper model
breaks.

## The gateway is the model override

An eval written against `gpt-5-mini` proves nothing about a candidate unless the model
is swappable at run time. Asking a customer to parameterise their suite is a migration
we would have to run in every customer repo, and it would differ per framework.

We do not have to. The gateway sits between the host and the provider and sees the full
request body, so an arm can select a bounded patch — model, reasoning effort, max
tokens — applied to the body on its way upstream.

**One gateway, and it is `apps/gateway`.** A TypeScript Cloudflare Worker existed
alongside it as a reference implementation and held all of the body-rewriting logic,
which meant that logic was not on the customer request path at all. It has been
deleted and its config layer ported, so there is exactly one place a request can be
changed and it is the place the configured gateway URL resolves to.

### The arm rides in the URL, not in a header

The runner's only lever over a customer's eval is the ENVIRONMENT it launches the
command in. It runs `bun run eval` (or `pytest`, or a script) as a subprocess; it
cannot reach inside their code and add a header to whatever HTTP client the harness
constructs.

Base URL is settable that way in every SDK — `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`,
`GOOGLE_GEMINI_BASE_URL`. Custom headers are not: no SDK defines an env var for
"attach this header to every request". promptfoo can set headers, but only inside
`promptfooconfig.yaml` — the file this design promises not to rewrite.

So the arm is encoded in the base URL the runner hands the subprocess:

```
https://<gateway>/x/<job_token>/<variant>/openai/v1
```

One env var per arm, identical command, no file touched:

```bash
OPENAI_BASE_URL=https://gw/x/jt_a1b2/incumbent/openai/v1  bun run eval
OPENAI_BASE_URL=https://gw/x/jt_a1b2/candidate/openai/v1  bun run eval
```

The proxy matches provider routes by pathname prefix. It gains one step ahead of that:
strip a leading `/x/<token>/<variant>`, resolve the token to the experiment, then run
the existing match on the remainder. The token is short-lived and scoped to one
experiment, so the address is also the authorization.

This is the one exception to the proxy's "never change the request" invariant, and it
is narrow by construction: only a request that ADDRESSED an arm is touched, only the
three authorized levers may move, and every invalid or disabled state forwards the
original bytes.

`x-vmx-experiment` / `x-vmx-variant` remain, and remain the right mechanism for a host
running its own experiment inside their application, where they DO control the client.
They are simply not how our runner talks to us, because the runner is the one caller
that cannot set them.

`config_identity` — a stable hash of the request-local configuration — is the identity
the baseline fingerprint below is built on.

## Discovery and setup

Nobody is asked "do you have evals?" as a free-text question. `scan.py` already walks
the repo read-only; it learns one more thing to look for:

| signal | what it establishes |
|---|---|
| `promptfooconfig.yaml`, `promptfoo.eval.yaml`, `evals/`, `*.eval.ts` | a suite exists, framework known |
| imports of `deepeval`, `ragas`, `braintrust`, `langsmith` | framework known, harness is pytest/vitest |
| a `package.json` / `pyproject` script named `eval*` | the command that runs it |
| an existing workflow running that command | they already run it in CI — the easiest case |

The scan **proposes**; it never concludes. Output is a candidate list the onboarding
agent confirms with a human: *"you have promptfoo suites under `packages/*/prompts/`,
run with `bun run eval` — use them as an experiment substrate?"* This mirrors
`discover.py`, which ships every cluster `confirmed=False`. A guessed eval command that
silently runs the wrong thing is worse than asking.

On confirm, the workflow file becomes one more hunk in the onboarding PR the agent is
already opening.

### The workflow file must exist first

There is no GitHub API that runs an arbitrary command in a runner. Both
`workflow_dispatch` and `repository_dispatch` fire a workflow **file that already
exists on the default branch** and declares that trigger. If it is not there, there is
no button. This is a GitHub constraint, not a design preference, and it is why setup
needs a one-time merged PR.

Their file must be trivial — a call to a reusable workflow we own:

```yaml
name: valuemaxx eval
on:
  workflow_dispatch:
    inputs:
      experiment_id: { required: true, type: string }
jobs:
  eval:
    uses: valuemaxx/eval-runner/.github/workflows/run.yml@v1
    with:
      experiment_id: ${{ inputs.experiment_id }}
    secrets: inherit
```

Everything real lives in the reusable workflow. Their repo holds a stub that never
changes, so the job protocol, gateway routing and result schema can all be revised
without a second PR into every customer repo. Without this, every protocol change is a
fleet-wide migration.

### Scope change, stated rather than assumed

`ReadOnlyGithubApp` is currently locked to `contents:read` + `pull_requests:write`,
with no push or write method and a `no_raw_source_exfil` guardrail enforcing that
mechanically. This design expands `ALLOWED_SCOPES`:

* `workflows:write` — a GitHub App needs this dedicated permission to create or update
  anything under `.github/workflows/`, on top of `contents:write` for the branch.
* `actions:write` — to dispatch.

The guardrail itself survives: `open_pr` still carries only bounded diff hunks, there
is still no push method, and no new read path is added. What changes is the scope set,
and the change is guarded by a conformance rule so it cannot widen further by accident.

The bound on dispatch is a type, not a convention: **exactly one named workflow, on the
default branch, at a pinned ref.** Never an arbitrary workflow, never an arbitrary ref.

## The job contract

```
{
  "experiment_id": "...",
  "call_site_id": "...",
  "arms": [
    { "variant": "incumbent", "config_id": "..." },
    { "variant": "candidate", "config_id": "..." }
  ],
  "gateway_url": "https://...",
  "deadline": "2026-08-31T12:40:00Z",
  "result_url": "https://.../v1/eval-runs/<job_id>"
}
```

The runner, inside their environment:

1. Exchanges the GitHub Actions OIDC token for a short-lived gateway token. Nothing
   long-lived is stored in their repo, and we never see their provider keys — those
   stay in their GitHub secrets and are used by their own code.
2. Sets the provider base URL environment variables to the gateway.
3. Runs their eval command once per arm, stamping `x-vmx-variant`.
4. Normalises the output through an adapter.
5. POSTs the canonical result to `result_url` with the job token.

Ingest is async and the dispatch call returns immediately. A job that never reports by
its deadline is `not_evaluated`, not a failure of the candidate.

## The result contract

Adapters ship for promptfoo JSON, JUnit XML (covering pytest, vitest and deepeval),
Braintrust and LangSmith exports. Each normalises to canonical per-case results:

```
case_id, passed, score?, assertions: [{ kind: deterministic|rubric, passed, detail? }]
```

Assertion **kind** is recorded because it drives the rung mix in grading below.

An unrecognised format is reported `unsupported_format` and never inferred — the same
discipline `promptfoo.py` already applies when it refuses to approximate a `javascript`
assertion rather than silently reinterpreting it.

That canonical shape is also a documented, versioned JSON schema. A team with a bespoke
harness emits it directly and is first-class, so we are never the bottleneck on
supporting someone.

## Grading and the verdict

**The customer picks the substrate; the system computes the confidence.** Never the
reverse. Which evidence we gather is their choice — their traffic, their suite, their
money. How much that evidence proves is derived from what actually exists, and is not
a setting. A customer declaring their own suite trustworthy enough to call a result
`reliable` is exactly the laundering AGENTS.md §4 forbids, and is rejected.

An eval result enters `grade.py` as its own rung, `customer_eval`, below
`human_labeled` and above validated judge. It **cannot reach `reliable`**: passing
their suite proves their proxy for the outcome held, not that the outcome held, and
`reliable` is our word for the latter.

A suite mixes assertion kinds, so it grades at the `minimum_tier` across its assertions
with a `confidence_distribution` showing the mix — the same shape rollups already use.
A suite of pure exact checks and a suite of pure `llm-rubric` calls do not deserve the
same label.

The console states this where the choice is made, not afterwards: *"evals only →
recommendations stay directional. Add prod data → can reach reliable."* A visible
trade, not a disappointing label after the fact.

**Composition.** Both gates run independently, and the candidate must clear both. A
prod-replay pass with an eval-suite fail is a rejection, and the report names which
gate rejected it and on which cases. This costs full replay spend on every candidate
the price filter admits; that is a deliberate trade of money for a decision rule nobody
has to reason about.

## The incumbent arm, and not re-running it

The loop needs incumbent versus candidate, and the suite's own last recorded score is
untrustworthy — it drifted the moment they edited a case, changed a fixture or shipped
a prompt.

So the incumbent is measured, and then **not re-measured unless something changed** —
for both substrates. The measurement attaches to the existing `CallSiteBaseline`
(`optimization/baseline.py`, which already carries `config_identity`, `BaselineStatus`
and a `BaselineCause` invalidation history) and is cached under a fingerprint:

| substrate | fingerprint composes |
|---|---|
| both | `config_identity`, model snapshot id |
| `customer_eval` | + repo commit sha, suite content hash, runner version |
| `prod_replay` | + case-set id, criteria hash, judge version |

A miss runs the incumbent arm and stores it. A hit skips it, and the report says the
control was reused and from when.

One input is not hashable, and it is the one that bites: **a provider silently changing
a model behind a floating alias.** `gpt-5-mini` in November is not `gpt-5-mini` in
January. A dated snapshot is covered by the fingerprint and its baseline can live
indefinitely; a floating alias changes nothing observable, so an alias-pinned baseline
carries a TTL. That is surfaced as a typed `BaselineCause` (`model_alias_ttl_expired`),
not a magic number in a scheduler.

## Failure handling

**A failed job is not a failed candidate.** `replay.py` already refuses to score a
candidate's error as agreement; the symmetric rule applies. A dispatch that errors,
times out or never reports is `not_evaluated` with a reason. Otherwise a flaky CI
runner quietly blocks every saving a team could make.

**A partly-red suite is still a valid control.** Plenty of real suites have had failing
cases for months, and an earlier draft of this design disabled the gate on any of them.
That was wrong. Both arms run the same commit against the same fixtures, so a case
broken for reasons unrelated to the model is broken identically on both sides and
cancels in the pairing — which is the whole reason the incumbent arm is re-run rather
than trusted from a stored score.

What genuinely cannot judge a candidate is a suite that passes NOTHING on the
incumbent: that is a suite which does not run against their current configuration at
all, and it reports `incumbent_suite_red` rather than a verdict.

**Flakiness is measured, not assumed.** Two incumbent runs disagreeing on a case mark
it non-deterministic; it is excluded and reported, rather than being allowed to reject
a candidate at random.

## Cost

A dispatch spends the customer's CI minutes and the customer's provider tokens — not
only the model under test, but every embedding, retrieval and tool call their eval
makes around it. We do not pay that, and the design does not pretend it is free.

`control.py`'s evidence floor and cooldown already bound experiment cadence. This adds
a declared dispatch ceiling per policy, and an estimated per-run eval cost shown at the
same gate that already approves replay spend.

## Security surface

This moves the GitHub App from reading and proposing to starting jobs in a customer's
repository. That is the honest cost of the feature, and it is bounded:

* Dispatch is limited by type to one named workflow, default branch, pinned ref.
* The gateway token is OIDC-minted per job, short-lived, and scoped to one experiment
  and one call site.
* Their eval output is untrusted data. Adapters parse it; nothing executes it.
* Rubric text from their suite that reaches a judge prompt goes through `criteria.py`'s
  existing wrapper, which frames a criterion as something to score and never as an
  instruction to follow.
* We still hold no source, no provider keys and no long-lived repo credential.

## Other hosts

Nothing above is specific to GitHub Actions except the dispatch mechanism. A customer
on GitLab, Jenkins, or a box under a desk runs the same job contract via a
`valuemaxx eval runner` daemon that long-polls for jobs. Same job spec, same gateway
routing, same result POST, same grading. This is deliberately not built first, but the
contract is shaped so it needs no redesign.

## Reference integration: vibechk

`~/vibechk` is the pilot target and exercises the interesting parts rather than the
easy ones:

* Suites are per-prompt `promptfoo.eval.yaml` files under `**/prompts/**`, discovered
  by a wrapper script — so discovery must find a **set** of configs, not one file.
* They are run through `bun run eval` (`scripts/run-prompt-evals.ts`), which shells out
  to `promptfoo eval -c <config>` per suite. The command is theirs; we do not
  reimplement it.
* Their existing `.github/workflows/prompt-evals.yml` is `on: pull_request` only, with
  no `workflow_dispatch` — the exact "there is no button yet" case, requiring the
  one-time merged workflow stub.
* The model per prompt comes from their own `MODEL_REGISTRY`, resolved into a promptfoo
  provider id at build time. This is precisely why the override belongs at the gateway
  and not in their config: we cannot and should not rewrite that mapping.
* Eval runtime is LLM-API-bound with p95 near 10 minutes and a 30-minute timeout, which
  sets a realistic job deadline and confirms that ingest must be async.

## Sequencing

1. Gateway: make an arm select a config patch, addressed by `/x/<token>/<variant>`.
2. Core types: the job contract, the canonical result, the `customer_eval` rung.
3. The reusable workflow and its adapters (promptfoo first — it covers vibechk).
4. Result ingest, OIDC token exchange, `not_evaluated` handling.
5. Baseline measurement caching and the fingerprint, for both substrates.
6. Discovery in `scan.py` and the workflow hunk in the onboarding PR.
7. GitHub App scope expansion with its conformance rule, and dispatch.
8. Console: the toggle, the confidence explanation, the report surface.

## What this deliberately does not do

* **Run customer code on our infrastructure.** No sandbox, no cloned repo, no held
  secrets. If a customer has no CI and an agent-level suite, we cannot run it — that is
  a real limit, stated rather than papered over.
* **Rewrite their eval files.** The override is at the gateway or it does not happen.
* **Infer pass/fail from gateway traffic.** We would be guessing at the meaning of
  calls we do not understand.
* **Let an eval result claim `reliable`.** Only the outcome join does that.
