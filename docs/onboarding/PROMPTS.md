# valuemaxx onboarding prompts

Ready-to-use prompts for driving a valuemaxx integration with an AI coding agent
(Claude Code, Cursor, and so on). Paste one to your agent.

> **The console already gives you a filled-in version of Prompt 1.** Sign in at
> [app.valuemaxx.com](https://app.valuemaxx.com), and the onboarding step "Onboard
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
| `<GATEWAY>` | `https://gw.valuemaxx.com`, or whatever your workspace was issued |
| `<KEY>` | your ingest key, shown once when it is issued |

---

## Prompt 1 — Full guided integration (recommended)

> Integrate **valuemaxx** into this codebase so I can see what each AI agent run
> costs and what business outcome it earned.
>
> Everything you need is in this message — there is no valuemaxx package, SDK or
> config file to find in my repo.
>
> **Work through this WITH me, not at me.** There are two points below where you
> stop and wait. Do not scan-then-implement in one pass: what a "unit of work" is,
> and which outcomes are worth money, are things only I know, and getting either
> wrong quietly distorts every number I will later trust. Present findings as
> OPTIONS I can pick from — numbered, each with the file and line you found it in.
> Never ask me an open question you could have answered by reading my code.
>
> **Step 1 — scan, then STOP.** Find every place an LLM is called, every durable id
> in scope there, and every place a business fact becomes TRUE (a status flip, an
> ORM save, a payment/CRM/calendar call, a webhook handler). Then come back with a
> numbered list of candidate *units of work* and candidate *outcomes*, each with
> its path and line, and wait for me to pick. Note that the id I want a cost per is
> often not the id at the call site — a form, a customer, a job opening each span
> many sessions — and say which outcomes can bind deterministically versus which
> will only ever be a guess.
>
> **Step 2 — propose the exact edits, then STOP again.** Give me the precise change
> list: which file and line gets the base-URL swap and headers, which line gets the
> outcome POST and why that is where the fact becomes true, and anything from the
> caveat list below that applies. Do not write a file until I say yes.
>
> **Step 3 — only now, write it.** New branch first. Do not commit. Use
> `<GATEWAY>/openai/v1` (or `/anthropic`, `/gemini`, `/deepseek`, `/openrouter`)
> with `x-vmx-key: <KEY>`, `x-vmx-run-id` set to my durable id — not a fresh uuid —
> and `x-vmx-agent`. Add `x-vmx-call-site` and `x-vmx-entity-<name>` where step 1
> found a durable thing above the session: those are how I later ask what one form
> or customer costs, and they cannot be backfilled. Put the outcome POST at the
> confirmed line, wrapped with a timeout and swallowing its failure, with a stable
> `identifier` so a retry cannot count it twice.
>
> **Step 4 — flag these in step 2, not later.** I stream from OpenAI (needs
> `stream_options={"include_usage": true}`, and tell me rather than doing it
> silently); the same work is known by different ids at different stages (needs
> `POST <GATEWAY>/v1/alias`); an outcome can land more than 35 days later (omit
> `occurred_at`); a provider here is request-signed and cannot be proxied; or
> something already sits in front of my models and only one thing can own the base
> URL.
>
> **Step 5 — show me the diff.** On the branch, uncommitted. Tell me what changed,
> why, and what you did NOT do. Never label a fuzzy match as high-confidence, and
> if my repo has a pre-commit gate, do not bypass it.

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

> In this codebase, work starts under one id and the outcome arrives under another —
> **&lt;e.g. an anonymous session that becomes a known lead&gt;**. Show me where each
> id is available, keep sending whichever is in scope at the time, and add a
> `POST <GATEWAY>/v1/alias` call at the moment the link becomes known. Explain what
> spend would be orphaned without it.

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
