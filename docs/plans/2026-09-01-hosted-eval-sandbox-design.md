# Hosted eval sandboxes — running a customer's evals on our infrastructure

**Status:** proposed, not built. **Date:** 2026-09-01.
**Supersedes the delivery half of** `2026-08-31-customer-eval-substrate-design.md`.

The substrate design answered "how do we run a customer's eval suite" with *their CI,
dispatched through a GitHub App*. This replaces that answer. The measurement half of
that design — arms, adapters, grading, rungs, the paired result — is unchanged and
carries over whole.

## Why the previous answer was wrong

Not technically wrong. Wrong on price.

Dispatching through a GitHub App asks a customer for `workflows:write` and
`actions:write` on their repository — permission to add files under `.github/workflows/`
and to start jobs. Those two scopes buy exactly two conveniences: we install the
workflow for them, and we press the button. They buy nothing about what an eval
*measures*.

And the market says so. promptfoo runs evals locally and uploads results; its cloud is a
dashboard, not an executor. Braintrust runs a customer's code either on the customer's
own infrastructure (*remote evals*) or in an isolated sandbox from a pushed artifact
(*sandboxes*). **Nobody dispatches into a customer's CI through a GitHub App.** That is a
strong signal about the permission ask.

## The decision this turns on

**The customer pushes an artifact; we invoke it. We never read their repository, never
build their code, and never hold their production credentials.**

That is the distinction that makes hosted execution viable, and it is the one the
earlier design missed. "Clone their repo and build it" needs repo access, a working
toolchain and their secrets — a dead end. "They push a self-contained bundle" needs
none of those. Braintrust's sandboxes work this way, and it is why they can offer it at
all.

## What an artifact is

**A sprite plus a pinned checkpoint**, one per call site.

This is not what the first draft said, and the correction came from reading the API
rather than assuming it. Sprites take no image at creation, and a checkpoint is scoped
to its sprite — `/v1/sprites/{name}/checkpoints/{id}` — with no documented way to create
a new sprite from an existing one. So a checkpoint is rollback-within-a-sandbox, not a
portable artifact, and the Braintrust-style "push a snapshot, we invoke it" shape does
not map onto Sprites.

What does map: the customer's suite is loaded into a sprite once and checkpointed. Each
run restores that checkpoint, executes, and lets the sprite hibernate. Restoring first
matters — a suite that scribbled on its own filesystem last time starts clean this time.

    valuemaxx eval build          # loads the suite into its sprite and checkpoints it
    valuemaxx eval build --check  # runs it there first, under the real egress policy

Building is their step, and deliberately so: a suite that will not run under the
sandbox's constraints must fail while they are watching, not later as a support ticket.

**The alternative was a fresh sprite per experiment**, deleted after, which bills
nothing when idle. It was rejected because loading the suite every run needs egress to
wherever the suite lives, which is precisely what the egress tier forbids — you would
load under a wide policy and narrow afterwards, and a two-state security posture goes
wrong quietly. One hibernating sprite per call site costs cents a month in cold storage,
and cents are not the constraint.

## Egress: the decision that decides everything else

A sandbox runs customer code on our infrastructure. What it may reach is therefore the
whole security design, and it is a **declared property of the artifact**, not a global
setting.

| tier | may reach | for |
|---|---|---|
| `gateway_only` (default) | our gateway, nothing else | suites whose inputs are fixtures |
| `declared_hosts` | the gateway + hosts the customer names | agents needing their own API or vector store |
| — | unrestricted egress | **not offered** |

**`gateway_only` is the default and covers more than it sounds.** An eval suite is
supposed to be deterministic; a suite whose answers change because a live index moved is
not measuring the model. Freezing dependencies into fixtures is what a golden dataset
already is.

**`declared_hosts` is opt-in, per artifact, and names hosts explicitly.** It is the tier
where we may hold a customer credential, so it carries the weight: a secret supplied for
it is sealed under the same master key as a provider key, is never logged, and is
mounted into one sandbox invocation rather than stored on the artifact.

**Unrestricted egress is not offered.** Arbitrary customer code with open network access
running on our account is a blast radius we cannot bound, and the tier above covers the
real cases.

### How the tiers are actually enforced

Verified against Fly, because the answer decided whether this design was buildable.

**Fly Machines cannot enforce it.** Network policies there are layer 4 — ports and
protocols, no destination. "Allow TCP 443" permits every host on 443, which is the
internet. Default-deny exists but has nothing to deny *against*.

**Sprites can.** A Sprite network policy is a DNS-based domain allowlist, applied
through the Sprites API and **not modifiable from inside the Sprite** — customer code
cannot widen its own allowlist, which is the property that matters for untrusted
execution. Two more that close the obvious holes: a raw IP connection is blocked unless
that IP was resolved from an allowed domain, so hardcoding an address does not bypass
DNS; and private networks are blocked regardless of policy, so a sandbox cannot reach
our own internal services even if we misconfigure it. A blocked request gets DNS
`REFUSED` and fails fast rather than hanging into the invocation cap.

**The sharp edge: there is no default-deny.** Unrestricted egress is the Sprites
default, and an empty rules array means *no enforcement at all*. So `gateway_only` is
not the absence of rules — it is an explicitly emitted terminal `{"domain": "*",
"action": "deny"}`. Forgetting that rule produces a silently unrestricted sandbox, which
is precisely what the tier exists to prevent. The policy is therefore **constructed from
the artifact, never configured**, and a test asserts the deny-all is always present.

**We emit no wildcards, though Sprites accepts them.** A customer declaring
`*.acme.com` grants far more than they picture. Our contract takes hostnames only; that
composes onto the more permissive upstream and can be widened later if a real case needs
it.

Sprites' *connectors* are a different feature — credential brokering through their own
gateway — and deliberately not used here. They do not restrict broader egress, and our
credential story is unchanged.

## Side effects, which are the real risk

Running a customer's agent for real can send email, charge a card, write to production.
A loop that books two hundred real meetings while measuring cost per meeting booked is
the worst failure this product could have.

So an artifact **must declare a test mode** and we refuse to run one that has not. This
is not a checkbox we trust: `gateway_only` makes it structurally true for the default
tier, because an artifact that cannot reach anything cannot send anything. For
`declared_hosts` it is the customer's assertion, and the console states plainly what
they are asserting.

## What runs, and when

Unchanged from the substrate design: the control loop already decides when an experiment
is warranted, and most ticks spend nothing.

```
control.tick()  ->  trigger?  ->  no  ->  no-action row, no sandbox, no spend
                              ->  yes ->  sandbox per arm, torn down after
```

A sandbox is started when an experiment is warranted, runs the suite once per arm, and
is destroyed. Nothing persists between runs. The existing bounds all still apply and
matter more here than they did:

* the **evidence floor and cooldown** mean most checks never start a sandbox;
* the **incumbent arm is not re-run** unless its fingerprint changed, halving a repeat;
* the **cost gate** approves an estimate before a paid run;
* an invocation is **capped** — a suite is minutes; anything longer is a hang, not a
  slow eval. (Braintrust caps Lambda at 15 minutes, which is about the right shape.)

## What is unchanged from the substrate design

Everything that decides what a run MEANS:

* **Arms addressed by URL.** The sandbox gets `OPENAI_BASE_URL` etc. pointed at
  `/x/<token>/<variant>/<provider>`; the gateway serves the arm's model. Identical to
  the CI runner, and the reason the artifact needs no valuemaxx SDK.
* **Adapters** read promptfoo/JUnit/our canonical shape, still inside the sandbox, so
  only case ids and verdicts leave it.
* **The paired result, the rungs, the grade cap.** A customer suite still cannot claim
  `reliable`; a rubric assertion still drops the case to the judge rung.
* **`arms_verified`.** The gateway's per-arm served counts remain the guard against a
  harness cache producing a false parity — and in a sandbox we control the environment,
  so cache-disabling is more reliable, not less.

## What is removed

The GitHub delivery mechanism, and only that:

| removed | why |
|---|---|
| the GitHub App, its scopes and `github_dispatch_envelope` | nothing dispatches any more |
| `workflow_dispatch` rendering + the workflow stub | no workflow to install |
| OIDC verification and `dispatch_auth` | the sandbox is ours; it needs no third-party identity |
| the install webhook, setup route, install storage | nothing to install |

`ReadOnlyGithubApp` keeps `contents:read` + `pull_requests:write` for the **onboarding
scanner**, which predates this work and is a separate feature with a separate ask.

## The escape hatch

An agent that genuinely cannot be packaged — one that needs a production database
reachable only from inside the customer's network — still has the CI-runner path. The
runner never depended on GitHub; it takes a job file and runs. It keeps working from
GitLab, Jenkins, or a cron box, authenticated with the ingest key they already hold.

It stops being the front door, which is the point.

## Sequencing

1. Artifact contract in core: digest, egress tier, declared hosts, test-mode assertion.
2. `valuemaxx eval build` / `--check`, so a failing artifact fails on their machine.
3. The sandbox executor behind an injected seam, the way `launch` already is — so the
   decision logic stays testable without a container runtime.
4. Wire it as an executor alongside the CI runner; the control loop does not change.
5. Remove the GitHub delivery mechanism.

## What this deliberately does not do

* **Read a customer's repository.** We take an artifact and a digest, never source.
* **Build a customer's code.** If it does not build on their machine, it does not run.
* **Offer unrestricted egress.** The two tiers above cover the real cases.
* **Run an artifact with no declared test mode.** A measurement that books real meetings
  is not a measurement.
