/* What the console tells a customer to do, per provider.
 *
 * Deliberately short. The full recipe, the traps and the reasoning live in ONE place —
 * docs/onboarding/INTEGRATIONS.md, served at /integrations and read by the onboarding
 * agent. What is here is only what a person needs while the URL is on screen, and the
 * panel links to the guide for the rest.
 *
 * `binding` is the sentence that decides whether the integration works at all, so it
 * is on screen rather than a click away: an outcome that arrives carrying nothing we
 * can join to a run is a 200, a stored row, and a denominator that quietly excludes it.
 */

export type ProviderRecipe = {
  readonly id: string;
  readonly label: string;
  readonly outcome: string;
  readonly effort: string;
  readonly where: string;
  readonly events: string;
  readonly binding: string;
  readonly secretHint: string;
};

export const PROVIDERS: readonly ProviderRecipe[] = [
  {
    id: "stripe",
    label: "Stripe",
    outcome: "a payment completes",
    effort: "2 minutes",
    where: "Stripe → Developers → Webhooks → Add endpoint.",
    events: "invoice.paid, checkout.session.completed",
    binding:
      "Set metadata.vmx_run_id when you create the session or invoice. Stripe echoes metadata back, so it comes back days later on the event.",
    secretHint: "whsec_… (Stripe shows this after you add the endpoint)",
  },
  {
    id: "zendesk",
    label: "Zendesk",
    outcome: "a ticket is solved",
    effort: "5 minutes",
    where: "Admin Center → Apps and integrations → Webhooks.",
    events: "ticket.status_changed",
    binding:
      "Send the ticket id as your x-vmx-run-id. The payload carries requester_id, not an email, so do not plan on matching by email.",
    secretHint: "a secret you choose; paste the same one into Zendesk",
  },
  {
    id: "linear",
    label: "Linear",
    outcome: "an issue is completed",
    effort: "needs a workspace admin",
    where: "Linear → Settings → API → Webhooks. An admin has to add it: we will not ask for Linear's admin OAuth scope, which their own docs say never to request.",
    events: "Issue",
    binding:
      "Send the Linear issue id as your x-vmx-run-id. An Issue has no field to stamp and no email, so this is the only route to an exact match.",
    secretHint: "the signing secret Linear shows when you add the webhook",
  },
  {
    id: "hubspot",
    label: "HubSpot",
    outcome: "a deal is marked closed won",
    effort: "5 minutes",
    where: "Set up through HubSpot's app install; HubSpot webhooks require a public app.",
    events: "deal.propertyChange on dealstage",
    binding:
      "Send the HubSpot deal id as your x-vmx-run-id. The webhook carries only the one property that changed, so a stamped custom property never arrives on the event.",
    secretHint: "your HubSpot app's client secret",
  },
  {
    id: "salesforce",
    label: "Salesforce",
    outcome: "an opportunity is won",
    effort: "needs an admin, ~30 minutes",
    where:
      "An admin builds a record-triggered Flow on Opportunity that fires on Closed Won and makes an HTTP Callout POST to this URL.",
    events: "Flow HTTP Callout",
    binding:
      "Send the Opportunity Id as your x-vmx-run-id. A custom field to stamp into needs the Metadata API plus Enterprise edition, which using their own Id avoids entirely.",
    secretHint: "a secret you choose; put it in the Flow's callout header",
  },
];
