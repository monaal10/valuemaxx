---
name: integrate-valuemaxx
description: Use when a user wants to integrate valuemaxx (AI agent cost-per-outcome tracking) into their codebase. Scans the repo, proposes outcomes, wires capture, and configures attribution — all reviewable.
---

# Integrating valuemaxx into a codebase

valuemaxx captures the **correct** cost of every LLM call, binds it to the **business outcome** each agent run produced, and tells you whether a cheaper model would hold that outcome. This skill drives the integration **for** the user: you scan their code, propose what to track, propose the wiring, and — once they approve — write it as a reviewable diff.

> **Golden rule:** propose, never assume. Everything you write is reviewable. Never invent an outcome the user didn't confirm. Never weaken the honesty labels.

> **STOP-AND-ASK, THREE TIMES.** This integration has **three** approval gates, and you must
> stop at every one — do not edit a single file before the human answers:
>
> 1. **Before anything** (step 2) — they define what one "unit of work" IS. No scan can
>    infer this, getting it wrong silently distorts every cost number, and it decides
>    WHERE capture is wired — so it comes before the wiring, not after.
> 2. **Before writing capture wiring** (step 1e) — you present the exact file list and
>    the reason for each; they approve the scope.
> 3. **Before writing `outcomes.yaml`** (step 4) — they confirm which outcomes are real
>    AND at what GRAIN each is recorded (whole workflow? one step? per item?). The grain
>    is a separate decision from the unit — picking the convenient call site silently
>    answers a question they never saw.
>
> Steps 1 and 2 are written in install-then-boundary order because you must SEE the call
> sites to discuss the boundary. Read both before you edit anything, then gate in the
> order above.
>
> These are someone else's production LLM call path. An agent that "just wires it up" has
> made an unreviewed change to how every model call in their app behaves.

> **You should not need to read valuemaxx's own source to do this.** This skill plus
> [`llms.txt`](../../llms.txt) is the contract: install, capture path, runtime requirements,
> backend, and the outcome scan are all specified below. If you find yourself cloning the
> valuemaxx repo to answer a question about *how to integrate it*, that is a documentation
> bug — tell the user what was missing so it can be fixed.

## The integration, step by step

### 0a. Start from the sentence they said, not from the code

Before scanning anything, write down the user's own words and take them apart. "I want
cost per alt created" is not one requirement — it is three, and each is a separate
decision you must not merge:

| From "cost per **alt created**" | The decision | Where it is settled |
|---|---|---|
| what one unit IS | the run boundary + its id | gate 1 (step 2) |
| what counts as **created** | the outcome site + its GRAIN | gate 3 (step 4) |
| which spend counts toward it | which call sites sit inside the boundary | gate 2 (step 1e) |

They are independent. A workflow-grained unit can carry a step-grained outcome; one run
can produce several different outcomes. Never infer one from another — deciding the unit
does NOT decide the outcome site, and an agent that treats them as one question will
silently pick a grain the user never chose.

Say the interpretation back before you scan: *"you want one number per alt, counted when
the alt reaches ready — not per sprite, and not per build attempt including failures.
Correct?"* A misread here invalidates everything downstream, and it costs one sentence
to check.

### 0. Check whether the repo is already partly wired

Do this before anything else — a half-finished integration is more common than a
greenfield one, and it looks *done* from the outside while producing nothing. Four greps:

```bash
grep -rn "valuemaxx" package.json pyproject.toml   # is the SDK a dependency, at what version?
grep -rn "gw.valuemaxx\|base_url\|baseURL" --include=*.ts --include=*.py .   # is the base URL repointed?
grep -rn "init(" --include=*.ts --include=*.py . | grep -i valuemaxx   # is the run carry wired?
grep -rn "run(" --include=*.ts --include=*.py . | grep -i valuemaxx    # is ANY run boundary wired?
ls valuemaxx.yaml *outcomes.yaml 2>/dev/null   # were the gates ever completed?
# (the outcome file is `valuemaxx.outcomes.yaml`; the glob also catches a bare outcomes.yaml)
```

The revealing combination is **base URL repointed, `run()` absent, no `valuemaxx.yaml`**:
capture is live, every call is unbound, and the repo can never reach `exact` tier. It
means an earlier pass wired the easy half and skipped the gates. Do not treat that as
"already onboarded" — the unit-of-work gate is still owed, and it is gate 1.

Note `init()` no longer stands capture up. Capture is the gateway seeing the request;
`init()` only wires the run CARRY (T1 header, T2 baggage, T3 injection). An `init()`
with no repointed base URL captures nothing at all.

Report what you found before proposing anything, including the installed version versus
the pinned one. Then run the gates in the normal order; nothing here lets you skip one.

### 1. THE GATEWAY — the default path, and the one to try first

Capture happens in a proxy the host points its provider base URL at. No SDK, no
`init()`, no run boundary, no flush — the request path is unchanged and nothing of
ours runs inside it.

```python
client = OpenAI(
    base_url="https://<gateway>/openai/v1",              # line 1
    default_headers={"x-vmx-key": "vmx_live_...",        # line 2
                     "x-vmx-agent": "support-bot"},      #   only UNCHANGING values
)
client.chat.completions.create(...,                       # line 3
    extra_headers={"x-vmx-run-id": order_id,              #   ← THEIR durable id, PER CALL
                   "x-vmx-outcome": "order_fulfilled"})   #   (outcome header optional)
```

The run id sits on the REQUEST, not the client. A long-lived client with
`x-vmx-run-id` in `default_headers` stamps every unit with the first one's id and
silently collapses them into a single giant unit — nothing errors, the numbers are
just wrong. Put it on the client only when that client serves exactly one unit.

Routes: `/openai` `/anthropic` `/gemini` `/deepseek` `/openrouter`. Append whatever path the SDK
already appends: an OpenAI client wants `<gateway>/openai/v1`, an Anthropic client
wants `<gateway>/anthropic` (it adds `/v1/messages` itself). Every `x-vmx-*` header is
stripped before forwarding; the provider key passes through and is never stored.

**Two things to check before you write any wiring**, because both silently produce
wrong numbers rather than an error:

* **Does it stream from OpenAI?** Then the host must set
  `stream_options={"include_usage": true}` on those calls. OpenAI omits usage from a
  stream unless asked, so otherwise the gateway has nothing to read and those calls
  capture zero tokens. We will not add the flag: that would change the request. Such
  spans are flagged `partial_recovered` rather than reported as a confident zero.
* **Does the run id vary per call?** Then put `x-vmx-run-id` in the PER-REQUEST headers
  (`extra_headers=` / `{ headers: … }`), not in `default_headers` — a per-request header
  wins over a default of the same name. Do not build a client per unit of work; keep
  only the unchanging values (`x-vmx-key`, usually `x-vmx-agent`) on the client.

**Headers are the entire contract.** Everything the SDK wanted in code is a string:

| Header | Means |
|---|---|
| `x-vmx-key` | the tenant |
| `x-vmx-run-id` (or `baggage: valuemaxx.run_id=…`) | the unit of work |
| `x-vmx-agent` | grouping label |
| `x-vmx-entity-<name>` | durable business ids the unit is about |
| `x-vmx-outcome` | the outcome this call completes (fires only on 2xx) |

**Teach the host's OWN id as `x-vmx-run-id`.** `order_9182`, not a UUID we mint. It
groups a unit's calls *and* makes the delayed join free — when a webhook arrives days
later carrying that id, the outcome binds at `exact` with no window and no inference.
When the host has no such id, the gateway mints one and echoes it back in the
`x-vmx-run-id` response header to stamp outward.

**Outcomes: one contract, many compilers.** The primitive is the event tuple —

```
POST <gateway>/v1/outcome
{ "name": "order_fulfilled", "run_id": order_id,
  "identifier": idempotency_key }        # optional: entity, value, occurred_at
```

— resting on the invariant every codebase shares: when a business fact becomes true,
some code is executing with the business id in scope. Deliver the tuple there. Set
`identifier` when the caller can retry (duplicates are accepted-and-ignored);
`occurred_at` outside 35d-back/5min-forward is a 422; `?strict=true` rejects an event
with no join key. Everything else — the `x-vmx-outcome` header (fires on 2xx, zero
extra requests), inbound webhooks (config, the delayed-outcome path) — is a shortcut
that emits this same event. The tier is always decided server-side.

**Standing up the gateway and the backend.** Both are yours to run today — there is no
hosted signup yet, and an agent that assumes one will stall at the first step:

```bash
docker run -p 8000:8000 -v valuemaxx-data:/home/valuemaxx/data \
  ghcr.io/monaal10/valuemaxx-backend:latest          # the backend
fly deploy -c fly/gateway/fly.toml \
  --var VALUEMAXX_BACKEND:https://<your-backend>    # the gateway
```

The key is whatever `VALUEMAXX_INGEST_KEYS` maps (a JSON `{key: tenant-uuid}`); with
none configured the backend serves a single dev key, `dev`. Say this to the user
rather than writing `vmx_live_...` into their config and leaving them to wonder where
it comes from.

**Detecting an existing gateway integration.** The step-0 greps look for SDK
signatures (`init(`, `run(`) and will report "unwired" on a repo that is fully wired
through the gateway. Add `grep -rn "x-vmx-\|VALUEMAXX_GATEWAY_URL"` before concluding
anything.

**Never commit a gateway URL that points at localhost.** It replaces the provider base
URL, so it is on the REQUEST path: a deployed worker resolving `127.0.0.1` to its own
isolate breaks every model call, not just telemetry. Ship the var empty (capture inert,
calls direct) and set it per environment.

**When the gateway does not fit** — SigV4/OAuth request signing (Bedrock, Vertex), an
existing OTel collector, or a policy against proxied egress — fall through to the SDK
path below. It is the compat route now, not the front door.

### 1a. The SDK — the run CARRY, not capture
The SDK does not capture cost. The gateway does, because it sees the whole request and
response. What the SDK does is carry the **run id** — into the gateway, across the host's
own services, and into a third party's call so its webhook echoes it back. That carry is
what earns a billing-grade binding tier; without it an outcome binds at `candidate` and
drops out of the cost-per-outcome denominator.

So the SDK is optional, and it is an accessory to §1, never an alternative to it. **An
`init()` with no repointed base URL captures nothing at all.**

```bash
pip install valuemaxx        # Python
npm install valuemaxx        # TypeScript/JS
```

**`init()` is not zero-argument.** It requires `tenant_id`, `ingest_key` and `endpoint`,
and `endpoint` is the GATEWAY base URL — the same one §1 pointed the provider client at.

```python
import valuemaxx.sdk as valuemaxx

valuemaxx.init(
    tenant_id=UUID(...),
    ingest_key="...",
    endpoint="https://gw.valuemaxx.dev",
    run_id_header_targets=["httpx.Client.request"],   # T1: stamp x-vmx-run-id
)
```

**Both SDKs are at parity.** Same entry, same options, same wire — pinned by goldens in
`tests/wire_contract/` that diff the real producers, not by inspection.

| | TypeScript | Python |
|---|---|---|
| entry | `import { init, run } from "valuemaxx"` | `from valuemaxx.sdk import init, run` |
| run boundary | `run(id, { agentName, entityKeys }, fn)` | `with run(run_id=..., agent_name=..., entity_keys=...)` |
| record an outcome | `recordOutcomeNow(name, config, opts)` | `record_outcome_now(name, config=...)` |
| T1 gateway header | `runIdHeaderTargets` | `run_id_header_targets` |
| T2 baggage | `baggageTargets` | `baggage_targets` |
| T3 injection | `runIdInjectionTargets` | `run_id_injection_specs` |

```python
from valuemaxx.sdk import run, record_outcome_now

with run(run_id=str(order_id), entity_keys={"customer_id": customer_id}):
    ...                              # model calls here bind to this run
    record_outcome_now("order_fulfilled", config=cfg, identifier=str(order_id))
```

`entity_keys` are durable business ids the run is about. A run id groups the calls of ONE
unit of work; entity keys let a unit span several — "cost per customer across build +
screen + schedule". **They cannot be backfilled**, so a run recorded without them stays
unattributable. Raise them at the §2 gate, not after wiring.

`identifier` on an outcome is the store's dedup key: an at-least-once sender that repeats
one overwrites its own row instead of inflating the denominator.

**The three carries, and when each applies:**

| | What it does | When you need it |
|---|---|---|
| **T1** `*_header_targets` | stamps `x-vmx-run-id` on calls to the gateway | the host makes model calls inside a `run()` block and you do not want to thread the header by hand |
| **T2** `baggage_targets` | run id rides W3C baggage across a hop | the run spans the host's OWN services |
| **T3** `*_injection_*` | run id is stamped into a third party's call | the outcome arrives later on THEIR webhook (Stripe, HubSpot, Zendesk) |

T3 is the only one nothing else can do. The gateway sees calls to the gateway; it never
sees the host call Stripe. Without it that webhook binds at `candidate`.

**Any other host language** (Go, Ruby, Java) needs no SDK at all. §1 is a base URL and a
header, and the outcome is a JSON POST — every language can do both. Thread the run id
header yourself at the call site. This used to be a hard gap when the SDK was the capture
path; it is not one now, and you should not report it as a limitation.


### 2. GATE — agree what a "unit of work" is, before wiring anything

**This is the question everything else depends on, and nothing in the code answers it.**
Cost is only meaningful per unit — *per invoice processed*, *per ticket resolved*, *per document
processed*. A repo scan can find every LLM call; it cannot know which calls belong to the
same unit. Only the user knows, and they usually have never been asked.

Get it wrong and every downstream number is quietly wrong: ten calls that were really one
unit read as ten cheap units, or one expensive one. Nothing errors. So ask.

**Open with what you found, not a blank prompt.** The scan already gives you call sites
and in-scope ids — make the user CORRECT you rather than author from nothing:

> I found LLM calls in 5 places under `src/pipeline/` — `extract`, `classify`,
> `enrich`, `summarise`, and 3 more in `render`. They look like stages of one
> bigger operation.
>
> When you say "this cost too much" — what is *this*?
>   a) one whole pipeline run (all ~8 calls together)
>   b) each stage separately
>   c) something spanning several runs — per customer, per document
>   d) something else — describe it

Then resolve the **run id**: what value is identical across every call in one unit, and
different between units? Look for one that already exists rather than inventing one:

| Shape of codebase | Usually the right id |
|---|---|
| Workflow / job engine | the workflow-instance or job id (stable across steps AND workers) |
| HTTP service | the request id, or a trace id if they already run OTel |
| Queue consumer | the message id |
| Agent framework | the invocation/session id the framework already assigns |
| Script / batch | the ITEM id if the script fans out (see below); generate one per invocation only if the whole script is one unit |

Ask directly: *"is there an id already in scope at every one of these call sites?"* An
existing id beats a new one — it survives process and service boundaries, which an
in-process scope does not.

**Then test the candidate id for uniqueness — do not trust its name.** An id that looks
right is often not 1:1 with the unit. Two checks, both cheap:

* **Is it stable across the whole unit?** If the user can retry, restart or resume and
  get a *new* id for the *same* unit of work, that id is wrong — you will report two
  half-priced units instead of one. Look for the retry path, not the happy path.
* **Does the schema agree?** A `UNIQUE` constraint tying the id to the business entity
  proves 1:1; a deliberately non-unique index proves the opposite. This is the fastest
  disproof available and it beats reading call sites.
* **Where is the id MINTED?** Go to its construction site, not its use sites. A derived
  id — a hash, a slug, a composite key — is only as stable as its least stable input,
  and that input is often a mutable timestamp two or three hops away. An id built from
  a `created_at` that a retry rewrites looks permanent everywhere it is *read* and
  changes every time the work restarts. Reading the retry route or the state schema
  will not show you this; only the line that constructs the id will.

When the durable anchor turns out to be an entity id rather than a run id (restarts
share an `application_id` but not a `session_id`), you have three options — put them to
the user, do not pick: treat each attempt as its own unit and let the entity key roll
them up later; thread the entity id down to the boundary as the run id; or accept
per-attempt numbers for now and record the limitation.

**One process can produce MANY units — do not let the process boundary decide.** A nightly
job that classifies 10,000 documents has 10,000 units, not one: an invocation-scoped id
would report a single five-figure "cost per nightly run" that answers nothing anybody
asked. The test is whether the items are independent. If each item is separately
meaningful — a document, an invoice, a candidate — then the ITEM id is the run id and
`run()` is called per item, inside the loop. Generate a per-invocation id only when the
whole script really is one unit (a single report, one summary of everything).

Per-item calls are the intended shape at any volume, and each one is a scope entry, not
a network call. If a partial rerun can reprocess the same items, note that units are
identified by that item id — reprocessing the same document is the same unit again, and
you should tell the user whether they want that deduplicated or counted twice.

**Ask whether the id CHANGES identity partway through.** A distinct question from "is it
stable", and easy to miss because both ids are perfectly stable on their own. The work
starts under one identity and the outcome arrives under another: an anonymous
`session_id` that becomes a `lead_id` once someone fills a form, a trial account that
converts, two CRM records merged into one. Ask directly: *"is the thing this work is
about ever known by a different id later?"*

If yes, keep sending whichever id is in scope at the time — do not try to backfill the
later one — and post the link when you learn it:

```bash
POST <gateway>/v1/alias   {"from": {"session_id": "abc"}, "to": {"lead_id": "8172"}}
```

Aliases resolve at query time, so this works long after the fact and rewrites nothing.
Skip it and the pre-identification spend is orphaned: the money was spent, the outcome
happened, and no query connects them — so the unit cost silently excludes the anonymous
half and looks better than it is. One entity key per side; the relation is symmetric and
transitive, so `session→lead` and `lead→account` makes all three one entity.

**Before declaring an id out of scope, check what the call site already loads.** "It is
not in the session/context object" is not the same as "it is not available": handlers
routinely fetch a row, a job record, or a document that carries the durable id as a
plain column, and a parse over the whole row hands it to you for free. Look at what the
nearest fetch actually returns, not just at the object the framework threads through.
The difference decides whether the honest boundary costs one field access or a
signature change across files — so it is worth two minutes before you present options.

**If no id is in scope at all**, say so and stop. Threading one through intermediate
layers is a signature change across files — exactly the scope growth the wiring gate
forbids. Offer to leave that surface uncaptured and record it as a known gap; a missing
surface is honest, a rushed refactor is not.

Then resolve **entity keys** — the durable business ids the unit is about (`invoice_id`,
`ticket_id`, `loan_id`). These are what let a unit span SEVERAL runs later, and they
**cannot be backfilled**: history recorded without them stays unattributable. Say that
plainly, because it is the one decision with a deadline.

**Ground the choice in a number before accepting it.** Once capture has run briefly,
show what the boundary implies — *"with this boundary your last 20 runs averaged
$0.02 each; a stage boundary would say $0.0025"* — and let them confirm the one that
matches their intuition. A boundary nobody has sanity-checked is a guess with a
dollar sign in front of it.

**A codebase may have several units, and most non-trivial ones do.** A repo with a
workflow engine, a chat surface and a cron job has three different answers, and forcing
them into one produces a number that describes nothing. `units` is a LIST. Enumerate
every LLM-using surface you found in step 1, group them by the unit a user would
recognise, and present the grouping for correction — the grouping is the decision, and
it is theirs.

Do not propose more units than a person can review in one sitting. If you find a dozen
surfaces, propose the two or three that carry real spend, and list the rest as
deliberately uncaptured.

Write the answer to `valuemaxx.yaml` so it is reviewable, diffable and re-runnable:

```yaml
# Example only — a support desk with two surfaces. Their nouns, not yours.
units:
  - name: ticket_resolved                  # what one unit is called, in their words
    run_id_source: ctx.workflowInstanceId  # the value identical across the unit —
                                           # note a RETRIED workflow is a new instance,
                                           # so this counts each attempt separately.
                                           # Fine if that is what they want; use the
                                           # entity id instead if retries must roll up.
    entity_keys: [ticket_id, account_id]   # durable ids the unit is about (optional)
    surfaces: [triage, draft-reply]        # which call sites roll up here

  - name: doc_indexed                      # a second, unrelated unit — one PER DOCUMENT,
    run_id_source: document.id             # so the run id is the document, not the job
    entity_keys: [document_id]
    surfaces: [nightly-ingest]
```

`run_id_source` is documentation, not executable — it records WHICH value was agreed so
a later reader can check the wiring still matches. The binding itself is the `run()`
call. Keep the two in sync by hand; nothing enforces it.

Wire each unit at its own run boundary — one call per unit, not per call site:

```ts
// The signature — both forms are real overloads; the options object is optional.
function run<T>(runId: string, fn: () => T): T;
function run<T>(runId: string, options: RunOptions, fn: () => T): T;

interface RunOptions {
  readonly agentName?: string | undefined;
  readonly entityKeys?: Readonly<Record<string, string>> | undefined;
}
```

`run()` returns whatever the callback returns, so it wraps a sync or an async function
without changing the host's control flow — `await run(id, async () => …)` works because
the promise is passed straight through, not because `run` is itself async.

```ts
// <runId> is the agreed run_id_source; <unitName> and the entity keys are theirs.
await run(runId, { agentName: "<unitName>", entityKeys: { <entity_id>: value } },
  async () => { /* every model call inside binds to this unit */ });
```

**`entity_keys` in the YAML are NAMES; `entityKeys` in the call are NAME→VALUE.** The
config records which keys were agreed; the call supplies that run's actual ids. Keep the
names identical between the two — nothing enforces it, and a typo produces a key that
silently never joins to anything. Since entity keys cannot be backfilled, a mismatch is
permanently costly.

A surface that no unit claims is uncaptured, and that is a legitimate outcome — just
name it in the file so the gap is deliberate rather than forgotten.

**Never pick the boundary yourself.** If the user is unsure, say what each choice would
mean for their numbers and let them decide — an unreviewed unit is worse than an
unconfigured one, because it produces confident wrong figures instead of no figures.

### 3. Discover the outcomes — run the scanner, don't hand-read the repo

```bash
valuemaxx onboard --repo .      # read-only: scans, proposes, prints a diff. Writes nothing.
```

It reports **run boundaries** (`generateText`/`streamText`/`createOpenAI`/… — where a
`run(...)` context belongs), **outcome sites** (status setters, `markCompleted`-style
transitions, ORM writes, outbound calls to Stripe/HubSpot/Zendesk), and **entity IDs** in
scope for binding delayed outcomes back.

What it deliberately skips, so you don't have to filter it yourself: test and fixture code
(a test's `markCompleted()` is a fake), and sites at module scope rather than inside a named
function (nothing could bind to them).

**Read the scan critically — it is a starting point, not an answer.** It matches on *names*,
so it cannot tell a business outcome from a same-named utility. Discard anything that isn't
really an outcome, and expect to add outcomes it missed because they don't follow a naming
convention. If a proposal is enormous or mostly noise, say so rather than forwarding it.

If the npm `valuemaxx` binary is missing (`could not determine executable to run`), the
installed version predates the CLI — upgrade, or run the pipeline from a clone.

### 4. GATE — propose the outcomes AND their grain, then wait (the third approval gate)
Present a short summary: *"I found these N outcomes, each run carries this entity ID, these can be bound deterministically and these will be candidate/likely confidence."* Let the human edit/confirm. Then — and only then — write the config.

Keep this list short enough to actually review. Group near-duplicates, lead with the
outcomes that matter to the business, and state plainly which ones you're unsure about.

**Grain is a separate question from the unit, and it is theirs to answer.** The run
boundary decides what cost is grouped; the outcome site decides what that group is
divided by. Both are legitimate at more than one level, and picking the convenient site
silently answers a question the user never saw:

| Grain | Records when | Answers |
|---|---|---|
| whole workflow / job | the run reaches its terminal state | "what does one finished thing cost me?" |
| a single step / stage | one stage inside the run succeeds | "which stage is the expensive one?" |
| an item inside a batch | each item is processed | "what does one item cost?" |
| an external confirmation | a webhook/invoice later confirms it | "what did the outcomes that STUCK cost?" |

These compose — the same runs can carry a workflow-grained outcome AND a step-grained
one, answering pricing and optimization questions respectively. So ask which they want,
plural, rather than treating it as a single choice.

Two consequences worth stating plainly when you ask, because they change the number:

* **A coarser grain counts failures.** If the outcome fires only on success but the run
  boundary spans the whole attempt, failed work stays inside the unit's cost and raises
  the per-unit number. That is usually correct — failures are a real cost of producing
  successes — but the user should choose it, not inherit it.
* **A finer grain multiplies the denominator.** Ten sprites inside one alt make
  "cost per sprite" ten times smaller than "cost per alt", and neither is wrong. Show
  both numbers if you can; a grain nobody has seen the arithmetic for is a guess.

Then find the SITE for each confirmed grain and show it: file, function, and the exact
moment. If the host has no patchable function there, say so and propose
`recordOutcomeNow` at that moment instead — do not quietly relocate the outcome to
wherever wiring happens to be easy, because the site IS the grain.

### 5. Generate the wiring (the MECHANISM is yours; the site and grain are theirs)

Gate 3 settled *what* is recorded and *where*. This step is only about which of the
four mechanisms below reaches that already-agreed site. If you find yourself moving the
site to suit a mechanism, you are re-deciding gate 3 on the user's behalf — stop and
re-ask instead.

- **in-process outcome** (a function/ORM-write in their app) → a declarative rule in `valuemaxx.outcomes.yaml`. The SDK instruments the named function at `init()`; no per-call-site edits.
- **in-process outcome with nothing to patch** → `recordOutcomeNow({ name }, config)`, called at the moment the work succeeds. The declarative path needs a named FUNCTION on an object the SDK can wrap; a workflow step that reaches its terminal state as a RETURN VALUE, a queue consumer that acks a message, or a chat turn that resolves a completion owns no such function. Check this before promising the declarative route — a host can bind runs perfectly and still never record the outcome those runs exist to explain, which reads as "no data" rather than "not wired". It rejects on a failed POST (a direct caller can `try`/`catch`), so wrap it: recording an outcome must never break a working feature.
- **delayed / external outcome** (a webhook days later) → an explicit captured line in the webhook handler **plus** a `run_id_injection` block so the run_id round-trips and the outcome binds deterministically.
- **entity-id capture** → one `valuemaxx.run(customer_id=...)`-style line at the run entry, using IDs already in scope.

### 6. Validate
Call the valuemaxx MCP `validate_*` tools to confirm each rule produces a well-formed, bindable outcome; optionally dry-run against recent traffic to preview `cost-per-<outcome>`.

Then prove the loop end to end BEFORE you hand it over, because each half looks healthy
while the other is missing: capture with no outcome renders a null cost-per-outcome that
reads as "no traffic", and an outcome with no bound run renders the same null for the
opposite reason. Check all three, and say which you could not check:

1. a cost span reaches the backend (the endpoint is set and a flush actually runs);
2. an outcome is recorded — grep the repo for a real call site, do not assume the
   config file implies one;
3. the two join: the outcome binds at `exact`/`deterministic`, not `UNBOUND`.

If you verified with hand-made requests rather than the host's own code, say so
explicitly. A number produced by your own curl proves the backend arithmetic and
nothing about the integration.

### 7. Branch and open a PR
Never leave the work on whatever branch happened to be checked out. Cut a fresh branch
from **remote** main (`git fetch` first — not local main, which may be stale or carry
someone else's work), commit there, push, and open a PR.

Check `git status` before you start: a dirty tree means changes that are not yours, and
they must not end up in your commit or your branch. If the tree is dirty, say so and ask
— do not stash it, do not commit around it, do not "clean up" first.

The PR body should state what a reviewer cannot infer from the diff: which unit and
grain were agreed and why, which surfaces were deliberately left uncaptured, and what
still has to happen before numbers appear (setting the endpoint/tenant/ingest secrets is
almost always outstanding, and nothing is emitted until it is done).

## What you must NOT do
- **Don't edit a file before the human approved the file list** (gate 1e). Not "just the
  wrapper", not "just one line to see if it typechecks". Propose, then wait.
- **Don't let an approved scope grow silently.** If the change reaches files that weren't in
  the list you presented, stop and re-ask — especially when threading a parameter through
  intermediate layers, where each hop looks trivial and the total is a cross-codebase
  signature change.
- **Don't run destructive or history-rewriting git commands on their tree** — no `stash`,
  `checkout --`, `reset`, or `clean` to "test something" or undo your own work. You are a
  guest in a working tree that may hold changes that are not yours. Leave reverting to them.
- Don't exfiltrate raw source — emit the proposed config/diff, not the codebase.
- Don't ever echo a secret you encountered while scanning into the diff or logs.
- Don't mark a fuzzy (email/time-window) match as high-confidence — the system owns the confidence label; you only declare the rule.
- Don't change how the human's app works — valuemaxx reads what's already there.
- **Don't weaken a host's safety settings to unblock yourself.** If a lockfile policy, a
  supply-chain guard (npm/bun minimum-release-age), or a CI gate blocks your install, use a
  one-off per-command override or tell the user — never edit the setting.

## The outcome rule shape (what you write into `valuemaxx.outcomes.yaml`)

```yaml
outcomes:
  - name: loan_funded
    match: { function: "myapp.loans.update_loan_status", when: "args.status == 'funded'" }
    value: "args.amount"
    bind:  { entity_key: "args.application_id" }
    signal: outcome_confirmed

  - name: payment_succeeded          # delayed/external — round-trip the run_id
    match: { webhook: stripe, event: "payment_intent.succeeded" }
    run_id_injection:
      sdk_call:    "stripe.PaymentIntent.create"
      inject_into: "metadata.run_id"
      webhook_event: "payment_intent.succeeded"
      extract_from:  "data.object.metadata.run_id"
    value: "data.object.amount"
    signal: outcome_confirmed
```

**Why `signal:` appears here even though you must never write a signal class.** These are
not the same act, and the docs read as contradictory unless you know which is which. The
YAML field is a *declared preference* about a source you are describing; the
`SystemSignalClassMapper` still has the final say and will downgrade it when the source
does not justify it. What is forbidden is asserting the class on an *event* — a
`POST /v1/outcome` body has no signal field you can set to `outcome_confirmed` to make a
guess count. Declare your intent in the rule; never state the class on the wire.
