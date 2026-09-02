/* Workloads — one call site at a time.
 *
 * A call site is one stable agent-and-prompt workload: the unit a policy
 * configures, an experiment ramps and a deployment is authorised for. So the page
 * is a picker and then everything about the one you picked, rather than four
 * screens you navigate between to assemble one answer.
 *
 * What it leads with is deliberate. The interesting row on a frontier is almost
 * never the winner — it is the candidate that was cheaper and was NOT taken, and
 * the constraint that stopped it. Same for a cycle that decided to do nothing: a
 * check that concluded "no change" is a result, and hiding it would make the loop
 * look idle when it is working. */

import { useCallback, useEffect, useState } from "react";
import {
  type ActiveDeployment,
  type CallSiteRow,
  type DeploymentHistory,
  type FrontierEntry,
  type OptimizationStatus,
  type Recommendation,
  activeDeployment,
  costByCallSite,
  deploymentHistory,
  optimizationFrontier,
  optimizationStatus,
  recommendationFor,
  runOptimizationCheck,
  stopDeployment,
} from "../lib/api";
import { Shell } from "../lib/Shell";
import { getSession } from "../lib/auth";
import { StartOptimizing } from "./StartOptimizing";

const EVIDENCE_TIP: Record<string, string> = {
  static: "Priced against this workload's observed token mix. No model was called.",
  replay: "The candidate ran your real captured requests and was graded.",
  live_guardrails: "Served real traffic, watched for errors, refusals and latency.",
  outcome_non_inferiority: "A powered test says the outcome rate held.",
};

const STATUS_CLASS: Record<string, string> = {
  recommended: "tag-pass",
  deployed: "tag-pass",
  rejected: "tag-advisory",
  replay_only: "tag-advisory",
  failed: "tag-bad",
};

function money(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return value >= 1 ? `$${value.toFixed(2)}` : `$${value.toPrecision(4).replace(/0+$/, "")}`;
}

function percent(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  return Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "—";
}

function describeConfig(entry: FrontierEntry): string {
  const parts = [entry.config.model];
  if (entry.config.reasoning_effort) parts.push(`effort ${entry.config.reasoning_effort}`);
  if (entry.config.max_tokens !== null) parts.push(`cap ${entry.config.max_tokens}`);
  return parts.join(" · ");
}

/* Until a task carries a label of its own, the tail of the identifier is the
 * most recognisable thing we have. */
function taskName(callSiteId: string): string {
  const tail = callSiteId.split(/[/.]/).filter(Boolean).pop() ?? callSiteId;
  return tail.replace(/[-_]/g, " ");
}

/* Mirrors optimization.RAMP_STAGES. A column that drew its own ladder would go
 * quietly wrong the day the backend changed one. */
const RAMP_STAGES: readonly number[] = [1, 5, 25, 100];

export function Workloads(props: {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
  /** Set on /task/<id>: the page shows that one task instead of the list. */
  readonly callSiteId?: string;
}): React.ReactElement {
  const { navigate, onSignOut, callSiteId } = props;
  const [sites, setSites] = useState<readonly CallSiteRow[] | null>(null);
  const [selected, setSelected] = useState<string | null>(callSiteId ?? null);
  const [status, setStatus] = useState<OptimizationStatus | null>(null);
  const [frontier, setFrontier] = useState<readonly FrontierEntry[] | null>(null);
  const [deployment, setDeployment] = useState<ActiveDeployment | null>(null);
  const [history, setHistory] = useState<DeploymentHistory | null>(null);
  const [stopReason, setStopReason] = useState("");
  // Stopping production traffic is attributed. Falling back to a literal keeps the
  // button working when the session read fails rather than blocking an incident.
  const [actor, setActor] = useState("unknown operator");
  const [failed, setFailed] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [recommendation, setRecommendation] = useState<Recommendation | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const rows = await costByCallSite();
        if (cancelled) return;
        setSites(rows);
        // Pick the costliest workload rather than the first: it is the one with the
        // most to win, and it is what someone opening this page came to look at.
        if (callSiteId !== undefined) return;
        const ranked = [...rows].sort((a, b) => Number(b.spend ?? 0) - Number(a.spend ?? 0));
        setSelected(ranked[0]?.callSiteId ?? null);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [callSiteId]);

  useEffect(() => {
    void getSession().then((session) => {
      if (session !== null) setActor(session.user.email);
    });
  }, []);

  const load = useCallback(async (callSiteId: string) => {
    // Settled, not all-or-nothing: a workload with no policy yet still has a
    // frontier worth showing, and one failing call should not blank the page.
    const [s, f, d, h] = await Promise.allSettled([
      optimizationStatus(callSiteId),
      optimizationFrontier(callSiteId),
      activeDeployment(callSiteId),
      deploymentHistory(callSiteId),
    ]);
    const resolved = s.status === "fulfilled" ? s.value : null;
    setStatus(resolved);
    setFrontier(f.status === "fulfilled" ? f.value.entries : null);
    setDeployment(d.status === "fulfilled" ? d.value : null);
    setHistory(h.status === "fulfilled" ? h.value : null);

    // A verdict only exists once there is an incumbent to have beaten.
    const incumbent = resolved?.policy?.incumbent_model;
    setRecommendation(
      incumbent ? await recommendationFor(incumbent).catch(() => null) : null,
    );
  }, []);

  useEffect(() => {
    if (selected === null) return;
    setStopped(false);
    void load(selected);
  }, [selected, load]);

  const check = useCallback(
    async (callSiteId: string) => {
      setChecking(true);
      setCheckError(null);
      try {
        await runOptimizationCheck(callSiteId);
        await load(callSiteId);
      } catch {
        // Worth showing, unlike the stop button: a check that failed leaves the
        // policy exactly as it was, and silence would read as "nothing to change".
        setCheckError("The check did not finish. Nothing was changed.");
      } finally {
        setChecking(false);
      }
    },
    [load],
  );

  const stop = useCallback(
    async (callSiteId: string, actor: string, reason: string) => {
      setStopping(true);
      try {
        const result = await stopDeployment(callSiteId, actor, reason);
        setStopped(result.on_baseline);
        setStopReason("");
        await load(callSiteId);
      } finally {
        // No error banner on purpose: if this failed the operator needs to try
        // again immediately, and a red box where the button was is worse than the
        // button still being there.
        setStopping(false);
      }
    },
    [load],
  );

  const rows = sites ?? [];
  const policy = status?.policy ?? null;
  const cycles = status?.cycles ?? [];
  /* Every panel in the rail is conditional, so a task with no policy and no
   * deployment left a 340px column of nothing beside a narrowed main column. */
  const current = rows.find((r) => r.callSiteId === selected);
  const totalSpend = rows.reduce((n, r) => n + Number(r.spend ?? 0), 0).toFixed(2);
  const totalOutcomes = rows.reduce((n, r) => n + (r.outcomes ?? 0), 0);
  const billingGrade = rows.filter(
    (r) => r.minimumTier === "exact" || r.minimumTier === "deterministic",
  ).length;
  const hasRail =
    deployment?.found === true || policy !== null || (history?.entries.length ?? 0) > 0;

  return (
    <Shell
      title={callSiteId === undefined ? "Tasks" : taskName(callSiteId)}
      caption={callSiteId === undefined ? "what your product does with a model" : callSiteId}
      current="/workloads"
      workspace="Northwind"
      action={
        <button className="btn btn-sm" type="button" onClick={() => navigate("/settings")}>
          Connect an app
        </button>
      }
      navigate={navigate}
      onSignOut={onSignOut}
    >
      {failed && (
        <div className="banner banner-bad">
          Could not reach the API. Your numbers are not missing — we just could not load them.
        </div>
      )}

      {callSiteId !== undefined && (
        <button className="linkish back" type="button" onClick={() => navigate("/workloads")}>
          ← All tasks
        </button>
      )}

      {!failed && sites === null && (
        <section className="panel loading">
          <span className="m">loading…</span>
        </section>
      )}

      {!failed && sites !== null && rows.length === 0 && (
        <section className="panel">
          <div className="panel-body">
            <h2 className="empty-title">No tasks yet</h2>
            <p className="empty-body">
              A task is one place in your code that calls a model. Send{" "}
              <code className="m">x-vmx-call-site</code> on the calls you want optimized,
              and they show up here with what they cost per outcome.
            </p>
          </div>
        </section>
      )}

      {callSiteId === undefined && rows.length > 0 && (
        <section className="panel figures">
          <div>
            <span className="lab">Spend, last 30 days</span>
            <span className="fig figure-value">{money(totalSpend)}</span>
          </div>
          <div>
            <span className="lab">Outcomes counted</span>
            <span className="fig figure-value">{totalOutcomes.toLocaleString()}</span>
          </div>
          <div className="figures-note">
            <span className="lab">{rows.length} task{rows.length === 1 ? "" : "s"}</span>
            <p>
              {billingGrade} of {rows.length} have billing-grade evidence. The rest are
              measured but cannot move a decision.
            </p>
          </div>
        </section>
      )}

      {callSiteId === undefined && rows.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Tasks</span>
            <span className="lab">by spend</span>
          </div>
          <div className="table table-sites">
            <div className="tr th">
              <span>Task</span>
              <span className="right">Cost each</span>
              <span className="right">Spend</span>
              <span className="right">n</span>
              <span>Min tier</span>
            </div>
            {[...rows]
              .sort((a, b) => Number(b.spend ?? 0) - Number(a.spend ?? 0))
              .map((row) => (
                <button
                  type="button"
                  className={`tr rowx row-button${row.callSiteId === selected ? " row-active" : ""}`}
                  key={row.callSiteId}
                  onClick={() => navigate(`/task/${encodeURIComponent(row.callSiteId)}`)}
                >
                  <span className="left task-cell">
                    <span className="task-name">{taskName(row.callSiteId)}</span>
                    <span className="task-path m">{row.callSiteId}</span>
                  </span>
                  <span className="right m num">{money(row.costEach)}</span>
                  <span className="right m num">{money(row.spend)}</span>
                  <span className="right m num">{row.outcomes ?? "—"}</span>
                  <span className="left">
                    <span className="tag tag-pass">{row.minimumTier ?? "—"}</span>
                  </span>
                </button>
              ))}
          </div>
        </section>
      )}

      {callSiteId !== undefined && current !== undefined && (
        <section className="panel figures">
          <div>
            <span className="lab">Cost per outcome</span>
            <span className="fig figure-value">{money(current.costEach)}</span>
          </div>
          <div>
            <span className="lab">Spend, last 30 days</span>
            <span className="fig figure-value">{money(current.spend)}</span>
          </div>
          <div>
            <span className="lab">Outcomes counted</span>
            <span className="fig figure-value">
              {(current.outcomes ?? 0).toLocaleString()}
            </span>
          </div>
        </section>
      )}

      {callSiteId !== undefined && selected !== null && (
        <div className={hasRail ? "detail" : "detail detail-solo"}>
          <div className="detail-main">
            <section className="panel">
          <div className="panel-head">
            <span className="panel-title task-title">
              {callSiteId === undefined ? taskName(selected) : "Optimization"}
            </span>
            <span className="lab">
              {policy === null
                ? "not under optimization"
                : policy.enabled
                  ? `optimizing · ${policy.mode}`
                  : "policy paused"}
            </span>
          </div>
          <div className="panel-body">
            <div className="tiles tiles-tight">
              <div className="tile">
                <span className="lab">Incumbent</span>
                <span className="tile-figure m">{policy?.incumbent_model ?? "—"}</span>
              </div>
              <div className="tile">
                <span className="lab">In production</span>
                <span className="tile-figure m">
                  {deployment?.found ? (deployment.target_model ?? "—") : "incumbent"}
                </span>
              </div>
              <div className="tile">
                <span
                  className="lab tip"
                  data-tip="No candidate may be slower than this multiple of the incumbent's p95. Missing speed evidence cannot pass it."
                >
                  Latency budget
                </span>
                <span className="tile-figure m">
                  {policy ? `${policy.max_latency_factor}×` : "—"}
                </span>
              </div>
            </div>

            {/* Confirmation comes from the kill switch's OWN response, not from
              * re-reading the deployment. Once stopped it is no longer an ACTIVE
              * deployment, so `kill_switch_active` is null rather than true and a
              * banner keyed on that flag never appeared — the operator hit stop in
              * an incident and the page said nothing at all. */}
            {(stopped || deployment?.kill_switch_active === true) && (
              <div className="banner banner-ok">
                Stopped. Every request on this task is served by the baseline
                again.
              </div>
            )}

            {policy !== null && (
              <div className="check-row">
                <button
                  className="btn"
                  type="button"
                  disabled={checking}
                  onClick={() => void check(selected)}
                >
                  {checking ? "Checking…" : "Check now"}
                </button>
                <span className="lab">
                  honours your cooldown · may spend if a test is warranted
                </span>
              </div>
            )}

            {checkError !== null && <div className="banner banner-bad">{checkError}</div>}
          </div>

          {policy === null && (
            <>
              <div className="panel-head panel-head-inner">
                <span className="panel-title">Start optimizing</span>
                <span className="lab">nothing applies without your approval</span>
              </div>
              <StartOptimizing
                callSiteId={selected}
                onConfigured={() => void load(selected)}
              />
            </>
          )}
            </section>

            {recommendation?.found === true && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Recommendation</span>
            <span className="lab">nothing is applied without you</span>
          </div>
          <div className="panel-body">
            <p className="empty-body">
              <span className="m">{recommendation.candidate_model}</span> instead of{" "}
              <span className="m">{recommendation.incumbent_model}</span>
              {recommendation.recommended_model === null && " — not recommended"}.
            </p>
            <div className="tiles tiles-tight">
              <div className="tile">
                <span
                  className="lab tip"
                  data-tip="How the candidate scored against the incumbent on your own captured requests."
                >
                  Quality
                </span>
                <span className="tile-figure m">{recommendation.grade ?? "—"}</span>
              </div>
              <div className="tile">
                <span
                  className="lab tip"
                  data-tip="A confidence interval that crosses the parity floor is not a pass, however good the point estimate looks."
                >
                  Parity 95% CI
                </span>
                <span className="tile-figure m">
                  {recommendation.parity_ci95 ? recommendation.parity_ci95.join(" – ") : "—"}
                </span>
              </div>
              <div className="tile">
                <span className="lab">p95 latency</span>
                <span
                  className={`tile-figure m${recommendation.latency_constraint_met === false ? " warn" : ""}`}
                >
                  {recommendation.candidate_latency_p95_ms === null
                    ? "—"
                    : `${recommendation.candidate_latency_p95_ms}ms`}
                </span>
              </div>
              <div className="tile">
                <span
                  className="lab tip"
                  data-tip="What testing this cost on your own provider account."
                >
                  Test spend
                </span>
                <span className="tile-figure m num">
                  {money(recommendation.experiment_cost_usd)}
                  {recommendation.experiment_cost_complete === false && " +"}
                </span>
              </div>
            </div>
            {recommendation.methodology !== null && (
              <p className="empty-note">{recommendation.methodology}</p>
            )}
          </div>
        </section>
      )}

      {frontier !== null && frontier.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Configurations tried</span>
            <span className="lab">cheaper and rejected still shows</span>
          </div>
          <div className="table table-frontier">
            <div className="tr th">
              <span>Configuration</span>
              <span className="right">Cost each</span>
              <span className="right">Outcome rate</span>
              <span className="right">p95</span>
              <span>Evidence</span>
              <span>Verdict</span>
            </div>
            {frontier.map((entry) => (
              <div className="tr rowx" key={`${entry.config.model}-${entry.evidence_tier}`}>
                <span className="m">{describeConfig(entry)}</span>
                <span className="right m num">{money(entry.metrics.cost_per_unit)}</span>
                <span className="right m num">{percent(entry.metrics.outcome_rate)}</span>
                <span className="right m num">
                  {entry.metrics.p95_latency_ms === null
                    ? "—"
                    : `${entry.metrics.p95_latency_ms}ms`}
                </span>
                <span>
                  <span
                    className="tag tag-advisory tip"
                    data-tip={EVIDENCE_TIP[entry.evidence_tier] ?? "No evidence recorded."}
                  >
                    {entry.evidence_tier}
                  </span>
                </span>
                <span>
                  <span
                    className={`tag ${STATUS_CLASS[entry.status] ?? "tag-advisory"}${
                      entry.failed_constraints.length > 0 ? " tip" : ""
                    }`}
                    data-tip={
                      entry.failed_constraints.length > 0
                        ? `Failed: ${entry.failed_constraints.join(", ")}`
                        : undefined
                    }
                  >
                    {entry.status}
                  </span>
                </span>
              </div>
            ))}
          </div>
          <p className="panel-note">
            A cheaper configuration that was not taken is the useful row here. Hover a
            verdict to see which constraint stopped it.
          </p>
        </section>
      )}

      {cycles.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Checks</span>
            <span className="lab">including the ones that changed nothing</span>
          </div>
          <div className="table table-cycles">
            <div className="tr th">
              <span>When</span>
              <span>Trigger</span>
              <span>Outcome</span>
              <span className="right">Spent</span>
            </div>
            {cycles.slice(0, 12).map((cycle) => (
              <div className="tr rowx" key={cycle.id}>
                <span className="m">{new Date(cycle.checked_at).toLocaleDateString()}</span>
                <span>{cycle.trigger}</span>
                <span>{cycle.recommended_model ?? cycle.decision_reason}</span>
                <span className="right m num">{money(cycle.experiment_cost_usd)}</span>
              </div>
            ))}
          </div>
          <p className="panel-note">
            A check that concluded nothing should change is a result, not a gap — it
            means the current configuration is still the best one found.
          </p>
        </section>
      )}
          </div>

          {hasRail && (
          <aside className="detail-side">
            {deployment?.found === true && (
              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">Share of your traffic</span>
                  <span className="lab">{deployment.ramp_percentage ?? 0}%</span>
                </div>
                <div className="panel-body">
                  <div className="ramp">
                    {RAMP_STAGES.map((stage) => (
                      <div className="ramp-stage" key={stage}>
                        <div
                          className={`ramp-bar${
                            (deployment.ramp_percentage ?? 0) >= stage ? " on" : ""
                          }`}
                          style={{ height: `${8 + stage * 0.6}px` }}
                        />
                        <span className="lab">{stage}%</span>
                      </div>
                    ))}
                  </div>
                  <p className="panel-note">
                    A stage only widens once it has held your limits for the time and the
                    traffic you set.
                  </p>
                </div>
              </section>
            )}

            {policy !== null && (
              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">Your limits</span>
                </div>
                <div className="panel-body">
                  <div className="keyval">
                    <span>Latency budget</span>
                    <span className="m">{policy.max_latency_factor}×</span>
                  </div>
                  <div className="keyval">
                    <span>Criterion</span>
                    <span className="m">{policy.criterion}</span>
                  </div>
                  <div className="keyval">
                    <span>Baseline</span>
                    <span className="m">{policy.incumbent_model}</span>
                  </div>
                </div>
              </section>
            )}

            {deployment?.found === true && deployment.kill_switch_active !== true && (
              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">If you want it to stop</span>
                </div>
                <div className="panel-body stop-row">
                  <p className="panel-note">
                    Every call goes back on your baseline within seconds, not on the next
                    deploy.
                  </p>
                  {/* The reason is required. Stopping is rare, it happens during an
                    * incident, and the person who has to explain it a week later is
                    * usually not the person who pressed the button. */}
                  <input
                    className="input stop-reason"
                    type="text"
                    value={stopReason}
                    placeholder="Why are you stopping this?"
                    onChange={(e) => setStopReason(e.target.value)}
                  />
                  <button
                    className="btn btn-sm"
                    type="button"
                    disabled={stopping || stopReason.trim() === ""}
                    onClick={() => void stop(selected, actor, stopReason.trim())}
                  >
                    {stopping ? "Stopping…" : "Stop and go back to baseline"}
                  </button>
                </div>
              </section>
            )}

            {history !== null && history.entries.length > 0 && (
              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">Deployment history</span>
                </div>
                <div className="panel-body">
                  <ul className="deploy-history">
                    {history.entries.map((entry) => (
                      <li key={entry.deployment_id}>
                        <span className="deploy-state">
                          {entry.active
                            ? `live at ${entry.ramp_percentage}%`
                            : entry.stopped
                              ? "stopped"
                              : "superseded"}
                        </span>
                        <span className="m">{entry.target_model}</span>
                        <span className="deploy-note">
                          {entry.stopped && entry.stop_reason !== null
                            ? `${entry.stopped_by ?? "someone"}: ${entry.stop_reason}`
                            : `authorized by ${entry.authorized_by}`}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </section>
            )}
          </aside>
          )}
        </div>
      )}
    </Shell>
  );
}
