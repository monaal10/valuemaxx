/* Calling capabilities.
 *
 * Every capability is projected as POST /<name> by apps/api, so there is no
 * bespoke client to maintain — the console posts the capability's input model and
 * gets its output model back. The tenant comes from the session cookie and
 * overrides whatever we send, so `tenant_id` here is a placeholder the server
 * replaces rather than something the browser gets to choose. */

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function capability<T>(name: string, body: unknown = {}): Promise<T> {
  const response = await fetch(`/${name}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify(body),
  });
  if (response.status === 401) throw new ApiError("not signed in", 401);
  if (!response.ok) throw new ApiError(`${name} failed (${response.status})`, response.status);
  return (await response.json()) as T;
}

export interface MetricCell {
  readonly group_key: readonly (readonly [string, string])[];
  readonly value: string | null;
  readonly numerator_value: string | null;
  readonly denominator_value: string | null;
  readonly causal_evidence: string | null;
  readonly shared_attribution_count: number | null;
  readonly advisory_excluded_count: number | null;
  readonly confidence: { readonly minimum_tier?: string } | null;
}

export interface MetricResult {
  readonly cells: readonly MetricCell[];
}

export interface CaptureHealth {
  readonly alive: boolean;
  readonly capture_granularity: string | null;
}

/** Cost per outcome, grouped by outcome name — the console's headline metric. */
export function costPerOutcome(): Promise<MetricResult> {
  return capability<MetricResult>("run_metric", {
    name: "cost_per_outcome",
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: {},
    group_by: ["outcome_name"],
  });
}

/** Outcomes over attempts — the denominator behind "work with no bound outcome". */
export function outcomeVolume(): Promise<MetricResult> {
  return capability<MetricResult>("run_metric", {
    name: "outcome_volume",
    numerator: "outcome_count",
    denominator: "attempt_count",
    filters: {},
    group_by: ["outcome_name"],
  });
}

export function captureHealth(): Promise<CaptureHealth> {
  return capability<CaptureHealth>("capture_healthcheck", {});
}
