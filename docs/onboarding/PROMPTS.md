# valuemaxx onboarding prompts

Ready-to-use prompts for driving a valuemaxx integration with an AI coding agent
(Claude Code, Cursor, and so on). Paste one to your agent.

> **The console already gives you a filled-in version of Prompt 1.** Sign in at
> [app.valuemaxx.dev](https://app.valuemaxx.dev), and the onboarding step "Onboard
> with your coding agent" hands you the same prompt with your gateway URL and your
> ingest key already in it. Use that in preference to copying from here — the
> substitutions below are yours to make by hand.

> These lead with the **gateway**, which is the front door: a base-URL swap and a few
> headers, with none of our code in your request path. The SDK is a compat path for
> providers the gateway cannot proxy (Bedrock, Vertex, which are request-signed) or a
> house OTel collector — not the way in.

Two placeholders appear throughout. Both come from the console.

| Placeholder | Where it comes from |
|---|---|
| `<GATEWAY>` | `https://gw.valuemaxx.dev`, or whatever your workspace was issued |
| `<KEY>` | your ingest key, shown once when it is issued |

---

## Prompt 0 — See your spend first (start here)

This asks you nothing. It makes one edit, and it ends with a number you did not have
before. Do this first: an outcome is only meaningful once there is spend to divide,
and the scan it performs is what makes Prompt 1 a single question instead of six.

```text
Point this codebase's LLM traffic at valuemaxx so I can see what it costs. Do NOT
set up outcomes yet — that is a separate step and I do not want to be asked about it
now.

Make the whole thing INERT until the key is configured. With no valuemaxx key set,
every URL and header must be byte-for-byte what it is today. That way the diff is
safe to merge before I am ready to turn it on.

Keep the provider's own path and put my route in front of its host:

    api.openai.com/v1                        ->  <GATEWAY>/openai/v1
    api.deepseek.com/v1                      ->  <GATEWAY>/deepseek/v1
    api.anthropic.com                        ->  <GATEWAY>/anthropic
    generativelanguage.googleapis.com/v1beta ->  <GATEWAY>/gemini/v1beta
    openrouter.ai/api/v1                     ->  <GATEWAY>/openrouter/v1

Two of those bite. Most Anthropic SDKs default to `https://api.anthropic.com/v1` and
append only `/messages`, so the answer is `<GATEWAY>/anthropic/v1` — the bare form
404s every Claude call. OpenRouter's host already ends in `/api`, so the route
REPLACES that: `<GATEWAY>/openrouter/v1`. Check the installed SDK rather than
trusting the row. A provider not on this list has no route: leave it where it is and
tell me it is uncaptured.

Headers on every proxied call:

    x-vmx-key:     <KEY>
    x-vmx-run-id:  <my durable id for the unit of work>
    x-vmx-agent:   <which agent this is>

For `x-vmx-run-id`, use the most durable business id already in scope at the call
site — an order id, a ticket id, a conversation id. Do not mint a fresh uuid. If
nothing durable is in scope, send the call anyway without the header: the gateway
mints one, and that spend is measured but unattributed, which beats both dropping it
and pinning it to the wrong unit. Tell me where that happened.

Put the key wherever this repo already keeps secrets. Never in a tracked file.

Then, WITHOUT changing anything else, report what you found, because it decides the
next step:

    Spend happens in N places, all through <the M clients, with paths>.
    Durable ids in scope there: <list, with paths>.
    Third-party services this repo writes to: <stripe / hubspot / zendesk / linear /
      none>, at <paths>.
    For each: is that record created BEFORE or AFTER the model call in the same flow?

Create a branch, do not commit, and show me the diff.
```

Once this is merged and a few calls have run, the console shows your spend. Then use
Prompt 1, which will already know the answers above.

---

## Prompt 1 — Full guided integration (recommended)

Paste this whole message to your coding agent. It is the same text the console
hands you, with the two placeholders left for you to fill in.

```text
Integrate valuemaxx into this codebase so I can see what each AI agent run
costs and what business outcome it earned.

Everything you need is in this message — there is no valuemaxx package, SDK or
config file to find in my repo. The whole integration is a base-URL swap plus
headers, and one HTTP call where a business outcome becomes true.

**Work through this WITH me, not at me.** There are two points below where you stop
and wait for my answer. Do not scan-then-implement in one pass: what a "unit of
work" is, and which outcomes are worth money, are things only I know, and getting
either wrong quietly distorts every number I will later trust. If I have not
answered, you are not unblocked.

Present findings as OPTIONS I can pick from — numbered, each with the file and line
you found it in. Never ask me an open question you could have answered by reading
my code first.

---

## Step 1 — Scan, then STOP and ask

Read the repo. Work out:

- Where the model spend happens. Report the CLIENTS, not an inventory — "N call
  sites, all built in <path>" is the useful answer, not a table of every call.
- Every durable id in scope there — ids that mean something to my business, not
  framework request ids.
- Every place a business fact becomes TRUE: a status flip, an ORM save, a payment,
  CRM or calendar call, a webhook handler, a job dispatch.

Then come back with a RECOMMENDATION I can accept in one word, and WAIT:

    You spend on models in N places, all through <the M clients, with paths>.

    I'd bill this per <thing> (id `<idName>`, <path>:<line>) and track
    "<outcome>" (becomes true at <path>:<line>) — because <one line>.
    Reply "go" and I will write exactly that.

    If I picked wrong, the next best units are:
      1. <thing> - id `<idName>` (<path>:<line>)
    and the other outcomes worth money are:
      1. <outcome> - becomes true at <path>:<line>

    <anything from step 4 that changes the pick>

**One recommendation, then at most three other units and four other outcomes**,
best first. If the repo has more, finish with "there are N others — ask if you
want the full list." Twenty options is the same as no answer: I cannot pick, so
I stall and the integration never happens. Deciding what is most likely right is
your job, not mine — you have read the code and I have not.

Two things to get right in that list. The id I want a cost per is often NOT the id
at the call site — a form, a customer, a job opening each span many sessions, so
name the durable thing even where the code only has the session in hand. And say
which outcomes can bind to work deterministically versus which will only ever be a
guess, because that changes what I am allowed to trust.

## Step 2 — Propose the exact edits, then STOP again

Once I have answered, come back with the precise change list and WAIT:

    Capture - <path>:<line>: point the client's base URL at the gateway and add the
    headers. <one line on why this file>.

    Outcome "<name>" - <path>:<line>: add the POST here, because that is the line
    where <the fact> becomes true.

    Things I need to flag: <whichever of step 4 actually apply>.

Do not write a file until I say yes to this list.

## Step 3 — Only now, write it

Create a new branch first. Do not commit — I want to read the diff. If my repo has
a pre-commit gate, do not bypass it; tell me if it fails.

**Capture.** Point my LLM client at the gateway and add three headers. My provider
key keeps working exactly as it does now — it passes through untouched.

Make the whole thing **inert until the key is configured**. With no valuemaxx key
set, every URL and header must be byte-for-byte what it is today and no outcome may
be posted. That way the diff is safe to merge before I am ready to turn it on, and a
mistake in it cannot take my app down on a Friday. Put the key wherever this repo
already keeps secrets — never in a tracked file, and never inline in source.

The rule is: keep the provider's own path, put my route in front of its host. Do
not guess this — a wrong prefix 404s on the first call. The five routes, with the
exact base URL to use for each:

    api.openai.com/v1                        ->  <GATEWAY>/openai/v1
    api.deepseek.com/v1                      ->  <GATEWAY>/deepseek/v1
    api.anthropic.com                        ->  <GATEWAY>/anthropic
    generativelanguage.googleapis.com/v1beta ->  <GATEWAY>/gemini/v1beta
    openrouter.ai/api/v1                     ->  <GATEWAY>/openrouter/v1

Read those rows as HOST mappings, then re-attach whatever path YOUR client already
uses — check the installed SDK rather than trusting the row, because two of them
bite:

- **Anthropic.** The row maps a bare host, but most SDKs default to
  `https://api.anthropic.com/v1` and append only `/messages`. Then the answer is
  `<GATEWAY>/anthropic/v1`, NOT `<GATEWAY>/anthropic` — the bare form 404s every
  Claude call, which is usually the main model rather than a fallback.
- **OpenRouter.** Its host already ends in `/api`, so the route REPLACES that:
  `<GATEWAY>/openrouter/v1`, NOT `<GATEWAY>/openrouter/api/v1`.

Any provider not in this list has no route — leave it pointed where it is and tell
me it is uncaptured rather than inventing a prefix for it.

Headers on every proxied call:

    x-vmx-key:     <KEY>
    x-vmx-run-id:  <my durable id for the unit of work - NOT a fresh uuid>
    x-vmx-agent:   <which agent this is>

Gemini is the one provider that puts its API key in the query string rather than a
header, so on that route the key transits the gateway in the URL. The gateway
forwards it untouched and redacts it out of its own access logs, so proxying Google
traffic does not put my provider key into anyone's log storage. You do not need to
route Gemini around the gateway to keep it safe.

A call with no `x-vmx-run-id` is accepted, not rejected — the gateway mints one, so
that spend is measured but unattributed. Send calls you cannot tie to a unit of work
anyway: unattributed cost I can see beats cost I cannot, and beats cost falsely
pinned to a unit it had nothing to do with. Do not route those paths around the
gateway to be safe.

Two optional headers worth setting now:

    x-vmx-call-site:      <a stable name for this prompt/agent>
    x-vmx-entity-<name>:  <a durable id the unit is ABOUT>

The entity headers are how I later ask "what does one <form / customer / job>
cost", across many sessions. If step 1 turned up a durable thing above the session,
send it — it costs nothing now and cannot be backfilled.

**Outcomes.** At the line I confirmed:

    POST <GATEWAY>/v1/outcome
    x-vmx-key: <KEY>
    { "name": "<outcome>", "run_id": <the same durable id>,
      "identifier": <a stable event id>, "entity": { "<name>": <id> } }

Wrap it: recording an outcome must never break a working feature. Give it a timeout
and swallow its failure. Make `identifier` stable per unit, so a retry cannot count
the same outcome twice and inflate the denominator every number divides by.

## Step 3b — When the outcome lives in someone else's app

Most outcomes are not recorded in the host's code. A deal is marked won in a CRM, an
invoice is paid in Stripe, a ticket is solved in a helpdesk — often days after the
call that earned it. If step 1 found a third-party service, work this out BEFORE
proposing an edit, because the answer changes what you write and where.

**The question that decides everything: does that record already exist when the model
runs?** Read the code, do not ask me — it is a question about call order in a flow,
and you can see the flow.

**If it already exists** (an agent triaging an existing ticket, drafting on a known
deal), the cheapest correct integration is not a stamp at all:

> Use THEIR record id as the `x-vmx-run-id` on the calls that work that record.

The webhook then carries that id natively — HubSpot's `objectId`, Linear's issue id,
Zendesk's ticket id — and it binds at `exact` tier with no time window, no custom
property, and no extra write. Propose this first whenever it is available. It is one
line changed at the call site and nothing else.

**If the record is created after the model runs** (copy that becomes a deal next
week), there is nothing to stamp at call time and no natural key either. Two honest
options, in order:

1. Write the run id into the record at the moment their code CREATES it. Where the
   provider has a free-form field this is exact and costs a line: Stripe
   `metadata.vmx_run_id` is the model case, and it comes back on the webhook for
   free.
2. Where the provider has no such field, fall back to entity binding — send
   `x-vmx-entity-<name>: <id>` and let the ids join later. Say plainly that this is
   `candidate` tier, advisory, and stays OUT of the billing-grade denominator. Do not
   present it as equivalent.

**Read the integration guide for their app before you propose anything:**

    https://valuemaxx.dev/integrations

One section per app. Each answers the same question differently and the differences
are not guessable — which id to send, whether stamping works at all, and what the
customer has to do in their own admin UI. Two examples of why guessing fails:
HubSpot's webhook carries only the ONE property that changed, so a stamped custom
property never arrives on the event; and a "meeting kept" is not observable in the
Google Calendar API at all. If you cannot fetch that page, say so and stop rather
than inferring a recipe.

**You cannot finish this step yourself.** Connecting the app needs OAuth, or a
workspace admin pasting a URL into a settings page, and neither happens in a
terminal. Do the code half, then tell me exactly what to do in the console and stop:

    Outcome "<name>" is recorded in <app>, not in this codebase.
    <The record exists before the call, so I used its id as the run id at
     <path>:<line>.>  |  <The record is created at <path>:<line>, after the call,
     so I write the run id into <field> there.>

    You need to connect <app> in the valuemaxx console — I cannot do that from here.

## Step 4 — Flag these in step 2, not later

Each silently produces wrong numbers when missed:

- **I stream from OpenAI.** Set `stream_options={"include_usage": true}` on those
  calls, and tell me rather than doing it silently — it changes the request.
- **Every call in one unit of work carries the same `x-vmx-run-id`.** If the code
  mints a second id partway through — a workflow dispatched from a session, a job
  that spans phases — thread the unit's id through rather than letting each stage
  use whatever id its own context happens to carry. Two ids for one unit means the
  expensive half of the work shows up as spend with no outcome against it.
- **A unit known by an id you could NOT have had at capture time** (an anonymous
  session that becomes a CRM lead days later) is a different problem — say so and
  stop rather than inventing a join. Do not collapse those ids yourself.
- **An outcome can land more than 35 days after the work.** Omit `occurred_at`.
- **A provider here cannot be proxied.** Either it signs its own requests (Bedrock,
  Vertex) or it is a platform binding with no URL at all (Workers AI `env.AI.run`,
  a stdio subprocess). Tell me what fraction of my spend that is — if most of it
  cannot be reached, I want to know that before you write anything, not after.
- **Something already sits in front of my models** (an AI gateway, LiteLLM, an
  egress proxy). Only one thing can own the base URL, and I need to choose which.
  Check whether it also INJECTS the provider key: if my app sends no key of its
  own, repointing it does not degrade the setup, it 401s outright.
- **Routing my inference through the gateway makes it a hard dependency.** Say that
  out loud rather than letting me find out in an incident, and OFFER me the fallback
  rather than building it unasked — tell me roughly what it costs in code and let me
  choose. If I say yes: re-issue against the provider's real base URL with the vmx
  headers stripped, so I lose the measurement and not the work. Retry only on a
  CONNECTION failure, never on a gateway 5xx — a 5xx means the request may already
  have reached the provider, so re-sending it bills me twice for one completion.
- **Machine-generated events land in the same table as human ones** — synthetic
  users, personas, replay traffic, seeded demo rows. If an outcome counts those,
  it counts a model reacting to a model as if it were a customer, and every ratio
  built on it flatters me. Tell me the column that separates them, or that there
  is not one.

## Step 4b — Ask me two things you cannot work out yourself

Both are optional and both change what a recommendation MEANS, so ask once, plainly,
and move on if I say skip.

**"What must stay true about this call site's output?"** One sentence, in my words —
*never invent a job title*, *always answer in English*, *stay under 20 words*. This is
the criterion a cheaper model is judged against. Without it the judge falls back to
asking whether the candidate AGREES WITH TODAY'S MODEL, which is a question about two
models rather than about my job: a candidate can diverge and still be fine, or match
closely and still break the thing I cared about.

Propose one from what the call site actually does and let me correct it — that is
easier for me than a blank box. Never invent a criterion I did not agree to, and never
tell me it makes the evidence stronger: it changes WHAT is asked, never how much the
answer is trusted. A confident-sounding criterion cannot promote a run from
`directional` to `reliable`.

Where a criterion is exact — a word count, a required phrase, a forbidden one — say so:
those are checked with arithmetic before any model is asked, which is faster, free and
more reliable than asking an LLM to count.

**"Should your own evals gate this too?"** Ask this BEFORE you go looking, and ask it
even if the scan already turned suites up. Whether my tests should decide what ships is
my call, not a conclusion you reach by finding a `promptfoo` config.

Tell me three things while I decide, because the third one is easy to leave until it is
too late to matter:

- Their evals are an ADDITION. Production replay is not optional, and turning evals on
  can only add a gate, never remove one.
- A suite of `llm-rubric` assertions is graded as a judge and stays `directional`. Exact
  checks earn a stronger rung. Neither can ever reach `reliable` — passing my suite
  proves my proxy for the outcome held, not that the outcome held.
- **Saying yes means a copy of the suite leaves my machine.** It runs on valuemaxx's
  infrastructure, not mine, so the files have to be sent. Say that plainly now. Do not
  discover it at the point of upload and mention it in passing.

If I say no, stop here and say nothing more about it.

If I say yes, THEN go and find them. Show me what you would send before you send it:

> Found: `src/workflows/build-alt/steps/filter-content/` — 7 files, 44 KB.
> Runs with: `node_modules/.bin/promptfoo eval -c promptfooconfig.yaml -o out.json`
> Installs with: `npm install --ignore-scripts`
> Not sending: `node_modules`, `.git`, build output, `.env`.
> Send this?

Only after I say yes, post it to `<API>/upload_eval_bundle` with `x-api-key: <KEY>`,
and read the reply back to me.

Send ONLY that directory, never the repo. If a file you were about to send contains
something that looks like a key, STOP and tell me which file. Do not redact it and send
the rest — a suite you quietly edited is not my suite, and every result it produces
afterwards describes code I never wrote. valuemaxx refuses these on its side too, but by
then it has already left my machine, which is the one part that cannot be undone.

The suite then runs in a sandbox that reaches the valuemaxx gateway and nothing else,
which is stricter than my laptop and where most first attempts fail. Three things follow
from that, and getting them wrong wastes a round trip each:

- **Name the command that runs one config and writes a file.** `bun run eval` across
  many configs usually cannot emit one, and the results file is where the verdict is
  read from.
- **Call the INSTALLED binary, not `npx` or `bunx`.** Those fetch from the network
  when the suite runs, and by then there is no network.
- **Give the install command separately.** Dependencies are fetched once while
  installing and frozen; after that the suite is sealed.

It runs once immediately and tells me whether it worked. A failure here is the suite not
being runnable sealed — not my model being bad — so read me the reason rather than
summarising it.

## Step 5 — Check the numbers before you show me the diff

Once one real unit has run end to end, read the rollup back and check two things
before you tell me it works. Group cost by agent and by call site: **any row with
spend and ZERO outcomes is a wrong run id until proven otherwise**, and so is a
non-zero `uncosted_excluded_count`. Both mean the same thing from opposite sides —
some of the money and the outcome it produced are not wearing the same id, and the
headline number is understated in the direction that flatters me.

An EMPTY rollup is a failure, not "no data yet". If a real unit has completed and
the numbers come back with no rows at all, capture is not working — the proxy can
return 200 on every call while the gateway drops every span it recorded, and that
looks identical to success from the app's side. Say so rather than reporting a
clean run.

A green proxy proves nothing here. The call succeeding and the cost landing on the
right unit are separate facts, and only the second one is the product.

## Step 6 — Show me the diff

On the branch, uncommitted. Tell me what changed, why, and what you did NOT do. Do
not change how my app behaves, do not echo any secrets, and never label a fuzzy
match as high-confidence.

Be as careful with the verification claim as with the code. Do not tell me a suite
passed unless you read that run to the end — a run you started and never looked at
is not evidence. Run one suite at a time: stacking full-suite runs against the same
working tree corrupts the results AND makes my machine unusable while you work. If
a test fails, check whether it fails on the untouched branch too before blaming
your diff. If you abandoned a run, say so and call it unverified rather than
letting it round up to a pass.
```

---

## Prompt 2 — Just capture cost (no outcomes yet)

> Add **valuemaxx** cost capture to this project. Point my LLM client's base URL at
> `<GATEWAY>/openai/v1`, set `x-vmx-key: <KEY>` and `x-vmx-agent`, and use my own
> durable business id as `x-vmx-run-id` so calls group into real units. If I stream
> from OpenAI, also set `stream_options={"include_usage": true}` and tell me why.
> Don't set up outcomes yet — I want to see spend by model and by agent first.

---

## Prompt 3 — Add one specific outcome

> I want valuemaxx to track **"&lt;OUTCOME, e.g. a booked demo&gt;"** as an outcome.
> Find where that happens in my code (or which webhook signals it) and add a
> `POST <GATEWAY>/v1/outcome` call there with `x-vmx-key: <KEY>`, carrying the same
> durable id my LLM calls use so it binds at `exact`. Set `identifier` for idempotency
> if the path can retry. Show me the diff. If the outcome arrives in a different
> process or days later, say so and explain how it still joins.

---

## Prompt 4 — The id changes partway through

> In this codebase, work starts under one id and later runs under another —
> **&lt;e.g. a session that dispatches a follow-up workflow&gt;**. Show me where each id
> is minted. If the second id is one my OWN code derives, thread the unit's id
> through so every call in the unit sends the same `x-vmx-run-id` — do not send
> whichever id happens to be in scope, and do not try to join them afterwards.
> Then prove it: group cost by agent, and show me there is no row with spend and
> zero outcomes.
>
> If the second id is one I could NOT have known when the spend happened (an
> anonymous session that becomes a CRM lead days later), say so and stop — that
> case has no join today, and guessing one would put a fabricated number in front
> of me.

---

## Prompt 5 — Turn on right-sizing

> valuemaxx already has my real outcomes for **"&lt;AGENT/TASK&gt;"**. Walk me through
> turning on continuous optimization for it in the console: I save a provider key in
> Settings, then start optimizing that call site from Workloads. Explain what it will
> spend — candidate models run on MY provider account — and what has to be true before
> anything is recommended. Nothing is ever applied without my approval.

---

## What to expect

- You only ever **review** — the agent writes the wiring and hands you a diff.
- Every number is **honesty-labeled**: cost provenance (measured / estimated /
  reconciled), binding tier (exact → likely), outcome signal (attempted / confirmed /
  retracted), and whether the link was observed or inferred.
- Nothing of ours runs inside your request path. A gateway failure falls back to a
  plain passthrough: losing a span is acceptable, losing your request is not.
- Recording an outcome is a plain HTTP call you own. Give it a timeout and let it fail
  quietly — it must never break a working feature.
- Onboarding waits for a real captured call before it says you are done. If it
  advances before you have sent one, that is a bug — tell us.
