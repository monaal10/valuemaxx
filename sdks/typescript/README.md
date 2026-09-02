# valuemaxx

**AI Margin Intelligence for Node.** Point your provider base URL at the valuemaxx
capture gateway and it prices every call correctly. This package is what binds those
calls to the **business outcome** each one produced, on the same wire contract as the
[Python SDK](https://pypi.org/project/valuemaxx/).

Capture happens at the gateway, which sees the whole request and response. This SDK does
not capture, patch your LLM client, or price anything. It carries a **run id** — through
your own services, into third-party calls, and back on their webhooks — so that a cost
and an outcome can be joined with a tier you can bill on.

- **Fails open, always.** A carry target that cannot be wrapped becomes a named warning.
  `init()` and the wrappers **never** throw into your call path.
- **Secret-safe.** The ingest key is held in a `SecretString` that never appears in a
  log, a thrown error, or a serialized config.
- **Never asserts trust.** Outcomes you record carry no binding tier and no signal
  class. The backend cascade decides both, and revalidates the run id first.

## Install

```bash
npm install valuemaxx
```

## 1. Point your calls at the gateway

This is the capture step, and it needs nothing from this package:

```ts
const client = new OpenAI({
  baseURL: "https://gw.valuemaxx.dev/openai/v1",
});
```

## 2. Bind a run

Wrap the unit of work whose cost you want to explain. Everything inside it — every LLM
call, every outcome — binds to this run:

```ts
import { init, run, recordOutcomeNow } from "valuemaxx";

const vmx = init({
  tenantId: process.env.VALUEMAXX_TENANT_ID!,
  ingestKey: process.env.VALUEMAXX_INGEST_KEY!,
  endpoint: "https://gw.valuemaxx.dev",
  // T1 — lift the ambient run id onto `x-vmx-run-id` for calls to the gateway.
  runIdHeaderTargets: [{ owner: httpClient, method: "request" }],
});

await run(orderId, { entityKeys: { customer_id: customerId } }, async () => {
  await client.chat.completions.create({ /* ... */ });
});
```

`entityKeys` are durable business ids this run is about. A run id groups the calls of one
unit of work; entity keys let a unit span several. **They cannot be backfilled** — a run
recorded without them stays unattributable.

## 3. Tell us when it worked

```ts
await run(orderId, async () => {
  const result = await fulfilOrder();
  if (result.ok) {
    await recordOutcomeNow("order_fulfilled", vmxConfig, {
      value: "129.00",
      identifier: result.id, // the store upserts on this, so a retry is idempotent
    });
  }
});
```

That is the whole integration. You can also POST the same body to
`<gateway>/v1/outcome` yourself, or point an existing webhook at us.

## Carrying the run id further

Two optional wirings, for the cases where a run outlives one process:

```ts
init({
  // T2 — the run id rides W3C baggage across a hop between YOUR services.
  baggageTargets: [{ owner: internalHttpClient, method: "request" }],
  // T3 — the run id is stamped into a third party's call, so its webhook echoes it
  //      back days later and the outcome binds at a billing-grade tier.
  runIdInjectionTargets: [
    { owner: stripe.paymentIntents, method: "create", injectInto: "metadata.atm_run_id" },
  ],
});
```

T3 is the one nothing else can do. The gateway sees calls to the gateway; it never sees
you call Stripe. Without it, that webhook binds at `candidate` tier, which is not
billing-grade — the outcome is recorded but leaves the cost-per-outcome denominator.

## What `init()` returns

An `InitResult` with the effective config echo (never the key) and any `warnings`. There
is no tracer, no flush, and no handles: earlier versions installed OpenTelemetry
instrumentation and priced calls in-process, which duplicated the gateway's arithmetic
over fewer providers. That path is gone.

## Licence

Apache 2.0.
