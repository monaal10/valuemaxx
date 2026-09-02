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
  /* Confirmed, billing-grade outcomes whose producing run has no captured spend.
   * Excluded from the denominator — dividing by them asserts they cost nothing —
   * and surfaced, because non-zero usually means a run-id mismatch. */
  readonly uncosted_excluded_count: number | null;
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

/** Outcomes RECORDED over outcomes that bound billing-grade.
 *
 * This used to divide the outcome count by the ATTEMPT count, which are
 * different units: one is model calls, the other is units of work. A workload
 * making two calls per session read as "50% unattributed" however perfectly
 * every session bound — the number was a function of chattiness, not of
 * attribution. Found by pointing a real application at it.
 *
 * Recorded-versus-bound is the comparison that answers the question: an outcome
 * we were told about that could not be tied to its work at billing grade is
 * exactly what the review queue holds. */
/* `day` is already a member of the metric grammar's dimension allowlist, so the
 * arrival chart needed no new backend — the same metric, grouped differently. */
export function outcomesByDay(): Promise<MetricResult> {
  return capability<MetricResult>("run_metric", {
    name: "outcome_volume",
    numerator: "outcome_count",
    denominator: "verified_outcome_count",
    filters: {},
    group_by: ["day"],
  });
}

export interface RecentOutcome {
  readonly outcome_id: string;
  readonly name: string;
  readonly occurred_at: string;
  readonly run_id: string | null;
  readonly value: string | null;
  readonly tier: string | null;
  readonly source: string;
}

export interface NotCountedReason {
  readonly reason: string;
  readonly count: number;
}

export interface RecentOutcomes {
  readonly events: readonly RecentOutcome[];
  readonly counted: number;
  readonly not_counted: readonly NotCountedReason[];
  readonly not_counted_total: number;
}

/** The individual events behind a figure, and why any of them did not count. */
export function recentOutcomes(name?: string, limit = 20): Promise<RecentOutcomes> {
  return capability<RecentOutcomes>("list_recent_outcomes", {
    now: new Date().toISOString(),
    ...(name === undefined ? {} : { name }),
    limit,
  });
}

export function outcomeVolume(): Promise<MetricResult> {
  return capability<MetricResult>("run_metric", {
    name: "outcome_volume",
    numerator: "outcome_count",
    denominator: "verified_outcome_count",
    filters: {},
    group_by: ["outcome_name"],
  });
}

/** How many attempts have actually been captured. Zero means nothing has arrived.
 *
 * `capture_healthcheck` cannot answer this: its `alive` is hardcoded true and
 * reports that the ingest path is wired, not that traffic came through. Onboarding
 * polled it and told every new user their first call had landed before they sent
 * one. */
export async function capturedAttempts(): Promise<number> {
  const result = await capability<MetricResult>("run_metric", {
    name: "captured_attempts",
    numerator: "attempt_count",
    denominator: "attempt_count",
    filters: {},
    group_by: [],
  });
  return result.cells.reduce((n, cell) => n + Number(cell.numerator_value ?? 0), 0);
}

export function captureHealth(): Promise<CaptureHealth> {
  return capability<CaptureHealth>("capture_healthcheck", {});
}

/* ---- provider keys ----------------------------------------------------------
 *
 * The customer's own LLM credentials. The key is sent once, on save, and never
 * comes back: everything below reads a last-four and a status. Nothing here can
 * recover a key, which is the point — losing it means pasting a new one. */

export const PROVIDERS = ["openai", "anthropic", "gemini", "deepseek", "openrouter"] as const;

export type Provider = (typeof PROVIDERS)[number];

export interface ProviderKeySummary {
  readonly provider: string;
  readonly last_four: string;
  readonly label: string;
  readonly created_at: string;
  readonly revoked_at: string | null;
  readonly is_active: boolean;
}

export function listProviderKeys(): Promise<{ readonly keys: readonly ProviderKeySummary[] }> {
  return capability<{ keys: readonly ProviderKeySummary[] }>("list_provider_keys", {});
}

export function saveProviderKey(
  provider: string,
  key: string,
  label: string,
): Promise<{ readonly provider: string; readonly last_four: string }> {
  return capability("save_provider_key", { provider, key, label });
}

export function revokeProviderKey(provider: string): Promise<{ readonly provider: string }> {
  return capability("revoke_provider_key", { provider });
}

export interface IssuedIngestKey {
  readonly key: string;
  readonly key_id: string;
  readonly fingerprint: string;
  readonly gateway_url: string;
}

export function issueIngestKey(label = ""): Promise<IssuedIngestKey> {
  return capability<IssuedIngestKey>("issue_ingest_key", { label });
}

/* ---- workloads --------------------------------------------------------------
 *
 * A call site is one stable agent-and-prompt workload — the unit a policy
 * configures, an experiment ramps and a deployment is authorised for. Everything
 * below is scoped to one. */

export interface CallSiteRow {
  readonly callSiteId: string;
  readonly costEach: string | null;
  readonly spend: string | null;
  readonly outcomes: number | null;
  readonly minimumTier: string | null;
  /* Outcomes reported against this row that could not be tied to their work at
   * billing grade. Out of every figure above, and worth showing rather than
   * dropping: non-zero usually means a run-id mismatch, not a quiet nothing. */
  readonly advisoryExcluded: number | null;
}

/** Cost per outcome, grouped by call site — the workload list and its headline. */
export async function costByCallSite(): Promise<readonly CallSiteRow[]> {
  const result = await capability<MetricResult>("run_metric", {
    name: "cost_per_outcome_by_call_site",
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: {},
    group_by: ["call_site_id"],
  });
  return result.cells.map((cell) => ({
    callSiteId: Object.fromEntries(cell.group_key)["call_site_id"] ?? "unassigned",
    costEach: cell.value,
    spend: cell.numerator_value,
    outcomes: cell.denominator_value === null ? null : Number(cell.denominator_value),
    minimumTier: cell.confidence?.minimum_tier ?? null,
    advisoryExcluded: cell.advisory_excluded_count,
  }));
}

export interface OptimizationConfig {
  readonly model: string;
  readonly provider: string;
  readonly reasoning_effort: string | null;
  readonly max_tokens: number | null;
}

export interface CandidateMetrics {
  readonly cost_per_unit: string | null;
  readonly outcome_rate: string | null;
  readonly error_rate: string | null;
  readonly p95_latency_ms: number | null;
  readonly sample_size: number | null;
}

export interface FrontierEntry {
  readonly config: OptimizationConfig;
  readonly metrics: CandidateMetrics;
  readonly evidence_tier: string;
  readonly status: string;
  readonly failed_constraints: readonly string[];
}

export function optimizationFrontier(
  callSiteId: string,
): Promise<{ readonly entries: readonly FrontierEntry[] }> {
  return capability("get_optimization_frontier", { call_site_id: callSiteId });
}

export interface OptimizationPolicy {
  readonly incumbent_model: string;
  readonly enabled: boolean;
  readonly mode: string;
  readonly criterion: string;
  readonly max_latency_factor: string;
  readonly updated_at: string;
}

export interface OptimizationCycle {
  readonly id: string;
  readonly state: string;
  readonly trigger: string;
  readonly checked_at: string;
  readonly candidate_model: string | null;
  readonly recommended_model: string | null;
  readonly decision_reason: string;
  readonly experiment_cost_usd: string | null;
  readonly new_event_count: number;
}

export interface OptimizationStatus {
  readonly configured: boolean;
  readonly policy: OptimizationPolicy | null;
  readonly cycles: readonly OptimizationCycle[];
}

export function optimizationStatus(callSiteId: string): Promise<OptimizationStatus> {
  return capability("get_continuous_optimization_status", { call_site_id: callSiteId });
}

export interface ActiveDeployment {
  readonly found: boolean;
  readonly deployment_id: string | null;
  readonly target_model: string | null;
  readonly kill_switch_active: boolean;
  readonly ramp_percentage: number | null;
}

export function activeDeployment(callSiteId: string): Promise<ActiveDeployment> {
  return capability("get_active_optimization_deployment", { call_site_id: callSiteId });
}

/* ---- one outcome ------------------------------------------------------------
 *
 * The drill-down from a row on Outcomes. An outcome is usually produced by
 * several LLM calls across several call sites, and the thing being optimized is
 * the outcome as a whole — so this is "where did this outcome's money go" and
 * "is it getting cheaper", never a per-call view. */

export interface TrendPoint {
  readonly bucket: string;
  readonly costEach: string | null;
  readonly spend: string | null;
  readonly outcomes: number | null;
}

export async function outcomeTrend(
  outcomeName: string,
  bucket: "day" | "week" = "day",
): Promise<readonly TrendPoint[]> {
  const result = await capability<MetricResult>("run_metric", {
    name: "outcome_trend",
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: { outcome_name: outcomeName },
    group_by: [bucket],
  });
  return result.cells
    .map((cell) => ({
      bucket: Object.fromEntries(cell.group_key)[bucket] ?? "",
      costEach: cell.value,
      spend: cell.numerator_value,
      outcomes: cell.denominator_value === null ? null : Number(cell.denominator_value),
    }))
    .sort((a, b) => a.bucket.localeCompare(b.bucket));
}

export async function outcomeByCallSite(outcomeName: string): Promise<readonly CallSiteRow[]> {
  const result = await capability<MetricResult>("run_metric", {
    name: "outcome_by_call_site",
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: { outcome_name: outcomeName },
    group_by: ["call_site_id"],
  });
  return result.cells.map((cell) => ({
    callSiteId: Object.fromEntries(cell.group_key)["call_site_id"] ?? "unassigned",
    costEach: cell.value,
    spend: cell.numerator_value,
    outcomes: cell.denominator_value === null ? null : Number(cell.denominator_value),
    minimumTier: cell.confidence?.minimum_tier ?? null,
    advisoryExcluded: cell.advisory_excluded_count,
  }));
}

/* ---- capture health ---------------------------------------------------------
 *
 * The operational question: is anything still arriving, at what fidelity, and
 * from where. If capture stops, every other number on every other screen is
 * quietly stale — so this page has to be able to say so. */

export function costSources(): Promise<{ readonly sources: readonly string[] }> {
  return capability("list_cost_sources", {});
}

export interface SpendRow {
  readonly key: string;
  readonly spend: string | null;
  readonly outcomes: number | null;
}

async function spendGrouped(dimension: string, name: string): Promise<readonly SpendRow[]> {
  const result = await capability<MetricResult>("run_metric", {
    name,
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: {},
    group_by: [dimension],
  });
  return result.cells.map((cell) => ({
    key: Object.fromEntries(cell.group_key)[dimension] ?? "—",
    spend: cell.numerator_value,
    outcomes: cell.denominator_value === null ? null : Number(cell.denominator_value),
  }));
}

export function spendByModel(): Promise<readonly SpendRow[]> {
  return spendGrouped("model", "spend_by_model");
}

export function spendByDay(): Promise<readonly SpendRow[]> {
  return spendGrouped("day", "spend_by_day");
}

/* ---- attribution ------------------------------------------------------------
 *
 * What could not be bound billing-grade, and why. This is the honest half of
 * cost-per-outcome: the spend that reached no confirmed outcome is not dropped,
 * it is shown, because a number that quietly omits it looks more complete than it
 * is. */

export interface AttributionCandidate {
  readonly run_id: string | null;
  readonly tier: string | null;
  readonly score: string | null;
  readonly rationale: string;
}

export interface PendingReview {
  readonly outcome_id: string;
  readonly run_id: string | null;
  readonly tier: string | null;
  readonly bound_by: string | null;
  readonly candidates: readonly AttributionCandidate[];
  readonly review_required: boolean;
}

export function pendingReviews(): Promise<{
  readonly items: readonly PendingReview[];
  readonly count: number;
}> {
  return capability("list_pending_reviews", {});
}

/* ---- configuring optimization -----------------------------------------------
 *
 * A policy needs a provider key to run: testing a cheaper model means calling it.
 * The key is named by a sentinel rather than by us — the server expands it against
 * the tenant that authenticated the request, so the console never handles, and
 * cannot misaddress, whose credential gets spent. */

export const STORED_SECRET_REF = "vmx:stored";

/** The models this call site actually ran, costliest first — for the incumbent. */
export async function modelsForCallSite(callSiteId: string): Promise<readonly SpendRow[]> {
  const result = await capability<MetricResult>("run_metric", {
    name: "models_for_call_site",
    numerator: "total_cost_usd",
    denominator: "verified_outcome_count",
    filters: { call_site_id: callSiteId },
    group_by: ["model"],
  });
  return result.cells
    .map((cell) => ({
      key: Object.fromEntries(cell.group_key)["model"] ?? "—",
      spend: cell.numerator_value,
      outcomes: cell.denominator_value === null ? null : Number(cell.denominator_value),
    }))
    .sort((a, b) => Number(b.spend ?? 0) - Number(a.spend ?? 0));
}

export function configureOptimization(input: {
  readonly callSiteId: string;
  readonly incumbentModel: string;
  readonly providers: readonly string[];
  readonly maxLatencyFactor: string;
  readonly mode: string;
  readonly customerEvalsEnabled: boolean;
  readonly criterion: string;
}): Promise<unknown> {
  return capability("configure_continuous_optimization", {
    call_site_id: input.callSiteId,
    incumbent_model: input.incumbentModel,
    provider_key_refs: input.providers.map((provider) => ({
      provider,
      secret_ref: STORED_SECRET_REF,
    })),
    max_latency_factor: input.maxLatencyFactor,
    mode: input.mode,
    // An ADDITION, never a replacement: replaying the customer's real traffic is not
    // a setting, so there is no way to spell "evals instead of production".
    customer_evals_enabled: input.customerEvalsEnabled,
    // What the judge scores an open-ended output against. Empty means it falls back to
    // "does the candidate agree with the incumbent", which is a question about two
    // models rather than about the job.
    criterion: input.criterion,
  });
}

/** Stop an active deployment and serve the incumbent again, immediately.
 *
 * Deliberately not behind a confirmation. This is the escape hatch for a
 * configuration change that is live on production traffic, and a dialog between
 * someone and the stop button is friction in the one moment it must not exist. A
 * mis-click reverts to the incumbent, which is the safe state and is undone by
 * re-authorising. */
export function stopDeployment(
  callSiteId: string,
  stoppedBy: string,
  reason: string,
): Promise<{ readonly stopped_deployment_ids: readonly string[]; readonly on_baseline: boolean }> {
  return capability("stop_optimization_deployment", {
    call_site_id: callSiteId,
    stopped_by: stoppedBy,
    reason,
  });
}

export interface DeploymentHistoryEntry {
  readonly deployment_id: string;
  readonly target_model: string;
  readonly target_provider: string;
  readonly ramp_percentage: number;
  readonly authorized_by: string;
  readonly authorized_at: string;
  readonly stopped: boolean;
  readonly stopped_by: string | null;
  readonly stopped_at: string | null;
  readonly stop_reason: string | null;
  readonly active: boolean;
}

export interface DeploymentHistory {
  readonly entries: readonly DeploymentHistoryEntry[];
  readonly on_baseline: boolean;
}

/** Every deployment this call site has had, newest first.
 *
 * Stop returns the call site to its BASELINE, not to the previous deployment, so
 * the operator needs to see what they are leaving as well as what they are on. */
export function deploymentHistory(callSiteId: string): Promise<DeploymentHistory> {
  return capability("list_optimization_deployments", { call_site_id: callSiteId });
}

/** Run the optimization check for one call site now.
 *
 * `force` is deliberately not exposed. The policy's cooldown and evidence
 * threshold exist to stop unnecessary paid experiments, and a button that
 * bypassed them would spend the customer's provider budget on a whim. Without
 * force the check honours both and will often conclude "not enough new evidence"
 * — which is a result, and the one the Checks table is there to show. */
export async function runOptimizationCheck(callSiteId: string): Promise<void> {
  const { job_id } = await capability<{ job_id: string }>("run_continuous_optimization", {
    call_site_id: callSiteId,
    force: false,
  });
  await awaitJob(job_id);
}

/** Wait for a background job to finish.
 *
 * `run_continuous_optimization` is projected as an async job: it answers 202 with a
 * job id, not a result. Treating that 202 as "done" made the button report success
 * the instant it was pressed and show nothing, because the work had not started —
 * the check appeared to do nothing at all. */
async function awaitJob(jobId: string, timeoutMs = 120_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const response = await fetch(`/jobs/${encodeURIComponent(jobId)}`, {
      credentials: "include",
    });
    if (!response.ok) throw new ApiError(`job ${jobId} failed (${response.status})`, response.status);
    const job = (await response.json()) as { status?: string; error?: string };
    if (job.status === "succeeded") return;
    if (job.status === "failed") throw new ApiError(job.error ?? "the check failed", 500);
    await new Promise((resolve) => setTimeout(resolve, 1200));
  }
  throw new ApiError("the check is taking longer than expected", 504);
}

export interface Recommendation {
  readonly found: boolean;
  readonly recommended_model: string | null;
  readonly incumbent_model: string | null;
  readonly candidate_model: string | null;
  readonly grade: string | null;
  readonly label_source: string | null;
  readonly parity_ci95: readonly string[] | null;
  readonly candidate_latency_p95_ms: number | null;
  readonly incumbent_latency_p95_ms: number | null;
  readonly latency_constraint_met: boolean | null;
  readonly experiment_cost_usd: string | null;
  readonly experiment_cost_complete: boolean | null;
  readonly methodology: string | null;
}

export function recommendationFor(incumbentModel: string): Promise<Recommendation> {
  return capability("get_recommendation", { incumbent_model: incumbentModel });
}


/* ---- third-party connections -------------------------------------------------
 *
 * The inbound URL is returned ONCE by create. Only its hash is stored, so there is no
 * endpoint that can show it again — a customer who loses it revokes and mints another,
 * the same contract an ingest key has. */

export interface CreatedConnection {
  readonly connection_id: string;
  readonly provider: string;
  readonly fingerprint: string;
  readonly inbound_url: string;
}

export function createConnection(provider: string, label: string): Promise<CreatedConnection> {
  return capability("create_connection", { provider, created_by: "console", label });
}

export interface ConnectionSummary {
  readonly connection_id: string;
  readonly provider: string;
  readonly status: string;
  readonly fingerprint: string;
  readonly label: string;
  readonly can_verify: boolean;
  readonly first_event_at: string | null;
  readonly revoked_at: string | null;
}

export function listConnections(): Promise<{ readonly connections: readonly ConnectionSummary[] }> {
  return capability("list_connections", {});
}

/** Store the provider's own signing secret. Until this lands we refuse deliveries on
 *  the URL rather than trusting them. */
export function setConnectionSecret(
  connectionId: string,
  signingSecret: string,
): Promise<{ readonly connection_id: string; readonly can_verify: boolean }> {
  return capability("set_connection_secret", {
    connection_id: connectionId,
    signing_secret: signingSecret,
  });
}

export function revokeConnection(
  connectionId: string,
): Promise<{ readonly connection_id: string; readonly revoked: boolean }> {
  return capability("revoke_connection", { connection_id: connectionId });
}
