# valuemaxx

**valuemaxx tells you what your AI spend is per business outcome — a resolved ticket, a closed deal, a completed workflow — and brings that spend down without losing the outcome.**

*For engineering and product teams running LLM features in production.*

Your traces show that last month's LLM calls cost $82,400. They do not show that this worked out to **$19.54 per meeting booked**, that 38% of the spend produced no outcome at all, or that a cheaper model would have held the same booking rate.

valuemaxx answers those three questions:

1. **What does one outcome cost?** Cost per ticket resolved, per deal closed, per document processed. Captured correctly, including streaming, cached tokens and calls the client disconnected from.
2. **How much should you trust that number?** Every figure carries system-owned labels for how the cost was measured, how strongly it was linked to the outcome, and whether that link was *observed* or merely *inferred*.
3. **What would bring it down?** A candidate model is compared on cost **per outcome**, not per token, and a switch is only called safe when a properly powered test says the outcome rate held.

The outcome often arrives days later, in another process, under a different id — a CRM confirming a deal, a webhook marking a ticket resolved. That case is the reason this exists, and most of the engineering here is about getting it right.

---

## Why this exists

If you build an AI product, your tokens *are* your cost of goods. Most homegrown cost numbers are wrong by 8–15%: streaming-disconnect undercounts, invisible retries, mis-priced cache tokens. And almost nobody can answer "did this agent run actually make money?" — because the cost lives in your logs and the outcome lives in your product or your CRM.

valuemaxx closes both gaps, and it is honest about precision the whole way. Every figure carries a **provenance**, every cost↔outcome link a **binding tier**, every outcome a **signal class** — all decided server-side. A caller states what happened; it never states how much to trust the link.

## How it works — two primitives

Everything reduces to two things, and both are expressible in curl.

**1. Cost flows through the gateway.** An observe-only reverse proxy in front of your LLM provider. It sits below application frameworks: the Vercel AI SDK, LangChain, a provider SDK, or raw HTTP all produce the same capture contract once their traffic crosses it. Swap your `baseURL`, keep your provider key — it passes through untouched — and every call's correct cost is captured server-side. Standard OpenTelemetry is the framework-neutral path when a proxy cannot sit on the request path.

**2. Outcomes are one event.** At the moment a business fact becomes true, *some* code of yours is executing with the relevant business id in a variable — the one invariant every architecture shares. Deliver the tuple there:

```
POST http://localhost:8787/v1/outcome
{ "name": "order_fulfilled", "run_id": order_id, "identifier": evt_id, "value": 129.00 }
```

Everything else — the `x-vmx-outcome` header, inbound webhooks, settle rules, decorators — is a shortcut that emits this same event. Nothing beyond the tuple is ever required.

## Getting started

About five minutes: three lines for capture, roughly fifteen for a delayed outcome.

### 0. Run the backend and the gateway

valuemaxx is self-hosted: a backend that stores and reports, and a gateway that sits in front of your LLM provider. From a clone of this repo, in two terminals:

```bash
uv sync
VALUEMAXX_GATEWAY_URL=http://localhost:8787 uv run valuemaxx up      # backend on :8000
VALUEMAXX_GATEWAY_BACKEND=http://localhost:8000 uv run python -m valuemaxx.gateway   # gateway on :8787
```

The backend uses an embedded SQLite file by default. For Postgres, pass `--db postgresql+asyncpg://...` or set `VALUEMAXX_DATABASE_URL`. With no keys configured on a local database it accepts the dev key `dev` and says so on startup. Set `VALUEMAXX_INGEST_KEYS` (a JSON object mapping each key to a tenant UUID) before you expose either service beyond your own machine. The Dockerfiles under `fly/` and [`docs/deploy.md`](./docs/deploy.md) cover running both on a server.

### 1. Swap the base URL — capture begins

```python
client = OpenAI(
    base_url="http://localhost:8787/openai/v1",
    default_headers={"x-vmx-key": "dev"},  # or one of your VALUEMAXX_INGEST_KEYS
)
```

Routes: `/openai` · `/anthropic` · `/gemini` · `/deepseek` · `/openrouter`, whose authoritative billed cost is recorded as `provider_reconciled` rather than an estimate. Every `x-vmx-*` header is stripped before forwarding — the provider sees exactly the request you wrote.

Set `x-vmx-capture-content: true` only on traffic you want retained for replay and evals; content capture is off by default.

**If you stream from OpenAI, set `stream_options={"include_usage": True}` on those calls.** OpenAI omits the usage block from a stream unless the caller asks for it, so there is nothing for the gateway to read and those calls capture zero tokens. We deliberately do not add the flag for you: injecting it would change the request, and "the provider sees exactly the request you wrote" is the invariant the whole design rests on. Those spans are marked `partial_recovered` rather than reported as a confident zero — but the fix is one argument on your side. DeepSeek, Anthropic and Gemini all report terminal usage without it.

### 2. Name your unit of work

```python
default_headers={..., "x-vmx-run-id": order_id, "x-vmx-agent": "support-bot"}
```

Use **your own durable business id**, not a minted UUID. All calls sharing it group into one unit, retries roll up instead of double-counting, and the delayed outcome join is free — that id already flows through your Stripe metadata and your CRM because it is yours. Send nothing and the gateway mints one, echoing it back in the `x-vmx-run-id` response header. `x-vmx-entity-<name>` headers attach durable ids that let one unit span several runs.

### 3. Deliver the outcome

```python
# shortcut — the producing call IS the outcome (fires only on 2xx):
client.chat.completions.create(..., extra_headers={"x-vmx-outcome": "reply_sent"})

# universal form — any language, any framework, no SDK:
requests.post(f"{GW}/v1/outcome", headers={"x-vmx-key": KEY},
    json={"name": "order_fulfilled", "run_id": order_id, "identifier": evt_id})
```

Contract discipline: a duplicate `identifier` is accepted and ignored, so at-least-once senders never inflate a denominator; `occurred_at` outside 35 days back or 5 minutes forward is a 422, not a silent clamp; `?strict=true` rejects an event with no join key, and the default stays permissive because unbound-but-visible beats silently dropped.

**Check `attached` on your first call.** Every reply carries `attached`, `attachment` (`run_id` / `entity` / `run_unmatched` / `entity_unmatched` / `none`) and, when it did not attach, a `hint` naming what you can change. A 200 alone does not mean the event found its cost — an outcome that matched nothing looks identical to a successful one otherwise, and stays invisible until someone notices the denominator is too small.

If the outcome binds by **entity** rather than `run_id` and your lag is long, say so: `"entity_window_days": 90`. The default is 1 day, which strands a B2B deal that closes in month three. Widening buys reach, never trust — an entity match stays `candidate` and stays out of the billing-grade denominator at any window.

Two practical notes. If the outcome legitimately lands more than 35 days after the work, **omit `occurred_at`**; the event is stamped at ingest and still binds at `exact`, because a shared-id join uses no time window at all. And wrap the call: recording an outcome must never break a working feature, so give it a timeout and swallow its failure.

### 3b. If the id changes later, say so

Work often starts under one identity and finishes under another — an anonymous chat session that becomes a known lead, a trial that converts, two CRM records merged:

```bash
curl -X POST "$GW/v1/alias" -H "x-vmx-key: $KEY" -H "content-type: application/json" \
  -d '{"from": {"session_id": "abc"}, "to": {"lead_id": "8172"}}'
```

Post it whenever you learn it, including long afterwards. Aliases resolve at *query* time, so nothing already captured is rewritten and the earlier spend re-joins the moment you assert the link. Without it that spend is orphaned: real money, real outcome, and nothing connecting them.

### 3c. Running an experiment

Declare the arms and let the gateway assign them:

```python
extra_headers={"x-vmx-experiment": "haiku-vs-opus",
               "x-vmx-variants": "control,haiku"}
```

It hashes `(experiment, run id)` — so one unit stays in one arm across every call it makes — and returns the choice in the `x-vmx-variant` response header. Read it once per unit and serve that arm. You *can* set `x-vmx-variant` yourself and it always wins, but then the split is only as unbiased as your own logic: if it correlates with traffic source, time of day or customer size, the experiment measures that rather than the model.

Assignment alone never alters a request, so it cannot switch the call it is already looking at — it decides the arm, you serve it.

Then `evaluate_switch` turns the arms into a verdict: cost per outcome on both sides, a non-inferiority test on the outcome rate, and what each confidence bar would cost in units per arm.

### 3d. Or let the provider send it — Stripe, HubSpot, Zendesk

If the outcome is already a webhook you receive, skip the call entirely. Point the provider at valuemaxx and map its payload once:

```yaml
# valuemaxx.outcomes.yaml
outcomes:
  - name: order_paid
    match: { webhook: stripe, event: "checkout.session.completed" }
    value: "data.object.amount_total"          # revenue -> margin per outcome
    bind:  { customer_id: "data.object.customer" }
    signal: outcome_confirmed
    run_id_injection:                          # Stripe echoes metadata back
      sdk_call: "stripe.checkout.Session.create"
      inject_into: "metadata.vmx_run_id"
      webhook_event: "checkout.session.completed"
      extract_from: "data.object.metadata.vmx_run_id"
```

Stripe, HubSpot and Zendesk ship as starting points — copy one and edit the paths if your fields differ.

The strongest join is still your own id. If the provider echoes metadata (Stripe does), stamp your `run_id` outbound and it comes back days later at `exact` tier with no time window. Where it cannot, `bind` matches on an entity key instead — honest, but `candidate` tier and outside the billing-grade denominator.

### 4. See it

The console leads with **cost per outcome**, each row carrying how much to trust it: the weakest binding tier behind it, whether the link was observed or inferred, and whether the cost is shared with another outcome. Below that, **unattributed spend** — work that reached no billing-grade outcome — is shown rather than dropped, because a number that quietly omits it looks more complete than it is.

Everything the console does is a capability call, so the same thing works from a script:

```bash
curl -X POST http://localhost:8000/run_metric \
  -H "X-API-Key: $KEY" -H "content-type: application/json" \
  -d '{"name":"cost_per_outcome","numerator":"total_cost_usd",
       "denominator":"verified_outcome_count","filters":{},"group_by":["outcome_name"]}'
```

### 5. Right-size your models

Once cost is bound to outcomes over real traffic, `estimate_switch_cost` reprices your *actual observed token mix* against a candidate — never a headline-rate ratio, never a fabricated zero for a model it cannot price. Pass `call_site_id` to scope both repricing and replay to one stable agent or prompt workload.

The eval layer reruns app-confirmed incumbent requests against the candidate and returns either a recommendation or an explicit no-switch decision with parity CI, actual label source and methodology. Every report compares measured candidate and incumbent p50/p95/p99 latency where available. Set `max_latency_factor: 1.05` to make "no more than 5% slower at p95" a hard constraint; missing speed evidence cannot pass that gate.

`run_automatic_eval_funnel` removes the need to hand-pick a model. It price-ranks models that are cheaper on the workload's observed token and cache mix, live-replays a bounded top set, and persists the cheapest candidate that clears quality, cost and latency. The report records every tested and skipped candidate and why. Benchmark or "intelligence" scores may act as a cost-saving prefilter, but they are never treated as workload evidence: a candidate still has to pass the real agent eval.

**Add your provider keys in Settings** to enable this. Testing a cheaper model means calling it, and that spend lands on your own provider bill. Keys are encrypted at rest, never returned by any read, and used only for the bounded replay run.

Continuous optimization builds on that evidence per call site:

- `configure_continuous_optimization` stores the workload's incumbent, outcome criterion, evidence threshold, cooldown, candidate cap and p95 latency budget.
- The backend checks enabled policies on a schedule. New evidence, a changed incumbent config, model-catalog or price changes, policy changes, and material incumbent cost or latency regression are explicit triggers; insufficient evidence is retained as a no-spend decision rather than disappearing.
- `get_continuous_optimization_status` returns the policy and its complete retained history: observations, every tested or skipped model, quality and confidence, projected savings, latency verdict, full experiment spend, recommendation and final reason.
- `search_configurations` cost-prefilters the discrete request space, then evaluates survivors at 50, 200 and 1,000 examples, retaining the top half each round.
- `get_optimization_frontier` keeps cheaper, failed and replay-only rows visible with the evidence tier and constraint result each actually earned.
- `authorize_optimization_deployment` creates a separate, explicit production authorization. The gateway matches the call site and incumbent config, accepts only the fixed 1% → 5% → 25% → 100% rollout, and supports an immediate `x-vmx-bypass: 1` escape hatch plus `activate_optimization_kill_switch`.

The default policy is one configuration for the whole conversation at that call site, not per-request routing. That preserves provider-cache behaviour and keeps the decision auditable. A check may correctly conclude that nothing should change — continuity means valuemaxx keeps asking whether the current policy is still optimal as the workload and the market move, not that it must manufacture a recommendation every day.

## The honesty model

Three system axes ride every number and never get laundered upward. A rollup always shows the *least-trusted* of its parts.

| Axis | Values |
|---|---|
| **Cost provenance** | `measured` · `estimated` · `allocated` · `provider_reconciled` · `manual_reconciled` |
| **Binding tier** | `exact` · `deterministic` · `candidate` · `likely` |
| **Outcome signal class** | `action_attempted` · `outcome_confirmed` · `outcome_retracted` |

Binding tiers are decided by the server-side cascade, never by the caller. Advisory tiers (`candidate`, `likely`) are excluded from billing-grade denominators and land in a review queue. Reconciliation to the invoice is **additive** — a new record, never an overwrite of the estimate. A retracted outcome is **removed from the cost-per-outcome denominator** and the metric re-emitted, never silently left in place.

## Your data

- **Prompt and response content is off by default.** It is retained only if you turn it on for eval and replay, with a configurable TTL and an erasure path.
- **Your LLM provider keys** pass through the gateway untouched and are not stored. Keys you save in Settings — used to run candidate models on your behalf — are encrypted at rest under a key held outside the database, are never returned by any read, and can be removed at any time.
- **Ingest keys** are stored as a hash only, and are never logged.

## Wiring it up with an AI coding agent

The integration reduces to two shape-free questions an agent answers by reading your code: *where does the business fact become true?* and *what durable id is in scope there?* Point Claude Code or Cursor at the onboarding guide in the console and it will drive the flow, including its approval gates — an agent never edits your production LLM path or names your outcomes without you confirming.

## Support

| | |
|---|---|
| License | Apache-2.0, see [`LICENSE`](./LICENSE) |
| Security | See [`SECURITY.md`](./SECURITY.md) — report privately, never a public issue |
| Changelog | [`CHANGELOG.md`](./CHANGELOG.md) — what changed, and which numbers were wrong before |
