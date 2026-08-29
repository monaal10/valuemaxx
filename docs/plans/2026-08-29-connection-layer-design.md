# Connection layer — design

**Status:** proposed, not built. **Date:** 2026-08-29.

The layer that lets a customer connect a third-party app so outcomes recorded there
reach us. It is the dependency under `hydrate` (fetching a thin webhook's object),
under programmatic webhook registration, and under stamping a run id into a record we
do not own.

## The decision this turns on

**We never hold an OAuth token.** Nango holds them; we hold a connection id that lets
us act through Nango. Everything below follows from that, and it is the reason to use
a connector at all rather than writing eight OAuth flows.

This is a deliberate contrast with `valuemaxx_provider_key`, where we DO hold sealed
LLM provider keys because they ride the request path and no third party may sit in it.
A CRM token is different: it is used off the request path, rarely, and the blast radius
of holding it is a customer's entire CRM.

## What the templates become

`packages/outcomes/providers/*.yaml` were written for a self-hosted user who pasted a
URL into HubSpot's settings and edited YAML in their repo. They stay, but their role
changes: they become **our seeded knowledge of each provider**, instantiated as a
tenant-scoped rule row when a connection is made, not a file a customer copies.

The loader and the AST allowlist do not change. A seeded rule and a hand-written one
must go through the same gate, or the seeded path becomes a way to smuggle a predicate
past the check.

Self-hosting keeps working: a rule that needs no connection still runs on the webhook
body alone.

## Domain model

```
Connection (tenant-scoped)
  id                  valuemaxx-minted, opaque; this is Nango's `connectionId`
  provider            hubspot | stripe | linear | ...
  status              pending | active | expired | revoked
  inbound_route       nango_forward | direct_url
  inbound_token       set only when inbound_route = direct_url
  external_account    provider's own account/portal id, for display
  connected_by        who authorised it
  connected_at
  revoked_at
```

One tenant may hold several connections to one provider (two HubSpot portals), so the
uniqueness constraint is on `id`, not on `(tenant_id, provider)`. That is the one place
this deliberately differs from `provider_key`, which is one-live-key-per-provider
because "update my OpenAI key" means replace.

We store no token, no refresh token and no scope grant. If Nango is unreachable, a
connection is unusable — that is the honest consequence and it must surface as
`upstream_unavailable`, never as "no outcomes".

## Inbound: two paths, because Nango does not route every provider

Path B is built first and stands alone; see *Sequencing*.

Verified from Nango's `providers.yaml`: `webhook_routing_script` exists for **hubspot,
salesforce, shopify, linear, google-calendar** and does **not** exist for **stripe,
zendesk, intercom**. Those three arrive with no envelope and no attribution. This is
not an edge case to handle later; it splits the ingest path in two.

**Path A — Nango-routed.** One endpoint. Nango POSTs
`{from, providerConfigKey, type: "forward", connectionId, payload}`, signed by Nango.
Verify Nango's signature over the raw body, then `connectionId` resolves tenant and
provider. `payload` is the verbatim provider body, which the existing rule engine
already knows how to read.

**Path B — direct.** A per-connection URL, `/v1/in/<inbound_token>`. The token resolves
tenant, provider and connection. The body is the provider's own, so verification is the
provider's own scheme (Stripe's `Stripe-Signature`, Zendesk's shared secret), not
Nango's.

Both paths converge before the rule engine runs, so `webhook.py`'s ordering invariant
is untouched: **verify the raw bytes, then parse, then bind.** Only the source of the
secret and the derivation of the tenant differ.

Two failure modes to handle explicitly, both from Nango's documented behaviour:

- **Nango forwards the raw payload with no envelope when it cannot attribute an event.**
  The Path A handler must accept both shapes rather than assuming the envelope. An
  unattributable event is not a 500; it is a recorded, tenant-less drop with a reason.
- **20s timeout, 2 retries.** The ingest path must ack fast and do any fetch
  asynchronously (see below), or a slow hydrate turns into a duplicate delivery.

## Outbound: three things we do through a connection

1. **Register the webhook** at connect time, via `nango.proxy` POST. Removes the
   "paste this URL into settings" step — for every provider that permits it.
   **Linear does not**: creating a webhook needs a workspace admin or the `admin` OAuth
   scope, which Linear's own docs say never to request. Linear stays Path B, paste-a-URL,
   even in SaaS.
2. **Prepare the stamp target** where one must exist first — creating HubSpot's
   `vmx_run_id` custom property under `crm.schemas.deals.write`. API-creatable, so the
   customer's admin does nothing.
3. **Hydrate a thin webhook** — fetch the object so a stamped id can be extracted. This
   is the capability that makes HubSpot workable at `exact` tier and it is the whole
   reason `hydrate` cannot ship before this layer.

## The connect flow

The agent cannot do this part; a terminal cannot run OAuth. It ends its work by naming
what to connect, and the console does the rest.

1. Console asks Nango for a Connect session, passing our minted `connectionId`.
2. Console opens Nango's hosted flow. The customer authorises in the provider's own UI.
3. Nango notifies us; the connection flips `pending -> active`.
4. We run the three outbound steps above, then seed the provider's rule for this tenant.
5. The console shows the outcome as *defined, never fired* until a real event binds.

Step 5 is the completion condition for the whole onboarding, and it is the reason the
outcome is defined before any of this rather than inferred from arriving data.

## Honesty

Nothing here may upgrade a binding tier. A hydrated stamp is `exact` because a shared
id needs no inference; entity binding stays `candidate` and outside the billing-grade
denominator however it arrived. The connector changes what we can *fetch*, never what
a match *means*.

**A failed hydrate must downgrade, not drop.** A rate-limited or expired-token fetch
means we could not read the stamp, not that the outcome did not happen. Fall back to
the rule's `bind` block at `candidate` tier and label the reason. Dropping would be the
silent-denominator failure this product exists to prevent; silently claiming `exact`
without having read the id would be worse.

## What we build vs what Nango does

| | Nango | Us |
|---|---|---|
| OAuth, token storage, refresh | yes | never |
| Webhook receipt + per-connection attribution | 5 of 8 providers | the other 3, by token |
| Authenticated proxy for fetch/write | yes | call it |
| Provider event → outcome tuple | no | rule engine (exists) |
| Binding tier and denominator honesty | no | ours, unchanged |

## Open questions

1. **Nango Cloud or self-hosted.** Self-hosted is reported to exclude webhook
   forwarding below Enterprise, which would make it useless here since forwarding is
   the point. **Unverified — confirm against Nango's self-hosting docs before
   committing**, because it decides the hosting model and the bill.
2. **Where hydrate runs.** A fetch on the ingest path adds a second network call inside
   a 20s budget with retries behind it. Preference: ack, enqueue, hydrate on the job,
   bind on completion. Needs a job runner; `apps/api/jobs.py` is in-memory and
   single-process, so this is a real dependency, not a detail.
3. **Reconnect and expiry.** When a customer revokes in the provider's UI, we learn
   late. Surface `expired` on the connection and stop claiming the outcome stream is
   healthy.
4. **Sampling their records to find a natural key** is possible once connected and would
   answer "do you even need to stamp" with evidence. It also means reading a customer's
   CRM. Not in v1; if it happens it is stated and scoped, never quiet.

## Sequencing — Path B first, and Path B alone is shippable

**Path A cannot ship alone.** Nango does not route Stripe, Zendesk or Intercom, so an
A-only build cannot receive from Stripe, the provider with the cleanest stamp field.
Every complete solution contains B. The only question is whether it also contains A.

**Path B alone is a complete solution**, which is not what the first draft of this
document implied. The correction is about HubSpot. Hydrating a stamped custom property
does need a token — but that is the wrong route for HubSpot anyway. Using the deal id
AS the run id makes the thin webhook's `objectId` the run id directly: exact tier, no
custom property, no fetch, no token. `hubspot.yaml` already said so in its header.

What B-only actually gives up:

| | Path B alone |
|---|---|
| Stripe, Zendesk, Shopify, Linear | native webhooks |
| HubSpot, Salesforce | yes; Salesforce via admin-configured Outbound Messages |
| Exact tier when the record exists before the model call | yes — their id becomes the run id |
| Exact tier when the record is created after the call, thin-webhook provider | no — candidate tier, labelled |
| Google Calendar | no — push notifications carry no body |
| One-click setup, auto-registration | no — the customer pastes a URL |
| Token expiry to manage | none, which is a feature |

Google Calendar is the only provider B cannot serve at all, and a kept meeting is not
observable through the Calendar API regardless, so it is not a reason to build A.

The one real gap is exact tier for a record created AFTER the model call on a
thin-webhook provider. That is narrow and specific, and it is what should trigger
building A — ideally when a paying customer hits it, not before.

1. Connection model, table, repository, token minting, capabilities.
2. Path B ingest: per-connection URL, per-provider signature verification.
3. Console connect panel: render the URL and the events to subscribe to, from the
   provider template.
4. Path A and Nango — when the post-hoc-record gap is worth money.
5. Programmatic webhook registration (needs A).
6. `hydrate` (needs A, and a job runner that does not exist yet).
