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

> Integrate **valuemaxx** into this codebase so I can see what each AI agent run costs
> and what it earns, per business outcome.
>
> Everything you need is in this message. Do not look for a valuemaxx package, SDK or
> config file in this repo — there is none, and the integration is a base-URL swap
> plus headers, and one HTTP call where a business outcome becomes true.
>
> **0. Work on a new branch.** Create one before you touch a file, and do not commit
> — I want to read the diff before anything lands.
>
> **1. Ask me first, before editing anything.** Two questions, and wait for both:
> what is one "unit of work" here — the thing I want a cost *per* — and which durable
> id of mine identifies it? And which business outcomes do I actually want to
> optimise for? Scan the repo first and come back with the candidates you found and
> where each becomes true, so I am choosing from real options rather than inventing a
> list.
>
> **2. Capture.** Point my LLM client at `<GATEWAY>/openai/v1` (also `/anthropic`,
> `/gemini`, `/deepseek`, `/openrouter`) and add `x-vmx-key: <KEY>`, `x-vmx-run-id`
> set to my durable id — not a fresh uuid — and `x-vmx-agent`. My provider key keeps
> working exactly as it does now; it passes through untouched. Optionally add
> `x-vmx-call-site`, a stable name for this prompt or agent, which is the unit
> optimization is organised around.
>
> **3. Outcomes.** Find where a business outcome actually becomes true — a status
> flip, an ORM save, a Stripe or CRM call, a webhook handler. Show me the candidates
> and wait for me to confirm which are real, then `POST <GATEWAY>/v1/outcome` with
> `{"name": …, "run_id": <the same durable id>, "identifier": <event id>}`. Wrap it:
> recording an outcome must never break a working feature, so give it a timeout and
> swallow its failure.
>
> **4. Tell me explicitly if any of these apply** — each silently produces wrong
> numbers if missed: I stream from OpenAI (needs `stream_options={"include_usage":
> true}`, and tell me rather than adding it silently, because it changes the request);
> the same work is known by different ids at different stages (needs
> `POST <GATEWAY>/v1/alias`); an outcome can land more than 35 days after the work
> (omit `occurred_at`); my provider cannot be proxied because it is request-signed
> (that needs the in-process SDK instead).
>
> **5. Show me the diff.** On the branch, uncommitted. Do not change how my app
> works, do not echo any secrets, and never mark a fuzzy match as high-confidence. If
> my repo has a pre-commit gate, do not bypass it — tell me instead.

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
