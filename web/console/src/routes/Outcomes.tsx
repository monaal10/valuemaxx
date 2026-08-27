/* The console's home: everything you are optimizing for.
 *
 * Every honesty label the capability returns is rendered, never recomputed here.
 * If the API says a row's weakest binding is `candidate`, that is what shows —
 * the front end has no business deciding how much to trust a number.
 *
 * The empty state is a first-class screen rather than a blank table. A new
 * workspace has no outcomes yet, and "nothing here" plus a next action is far
 * more useful than an empty grid with headers. */

import { useEffect, useState } from "react";
import {
  type CaptureHealth,
  type MetricCell,
  type MetricResult,
  captureHealth,
  costPerOutcome,
  outcomeVolume,
} from "../lib/api";

const TIER_TIP: Record<string, string> = {
  exact: "Joined on an id you supplied. No time window, nothing inferred.",
  deterministic: "Joined by a rule that can only resolve one way.",
  candidate: "Several runs could have produced this. Held for review, out of the denominator.",
  likely: "Inferred from a time window. Advisory only.",
};
const EVIDENCE_TIP: Record<string, string> = {
  observational: "Co-occurrence. Says the outcome followed the run, never that the run caused it.",
  holdout: "Earned by withholding the treatment from a control group.",
  randomized: "Earned by a powered experiment that randomised the treatment.",
};

function tierClass(tier: string): string {
  return tier === "candidate" || tier === "likely" ? "tag-advisory" : "tag-pass";
}

function groupName(cell: MetricCell): string {
  return cell.group_key.map(([, v]) => v).join(" / ") || "(all)";
}

export function Outcomes({ onSignOut }: { onSignOut: () => void }): React.ReactElement {
  const [cpo, setCpo] = useState<MetricResult | null>(null);
  const [volume, setVolume] = useState<MetricResult | null>(null);
  const [health, setHealth] = useState<CaptureHealth | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [a, b, h] = await Promise.all([costPerOutcome(), outcomeVolume(), captureHealth()]);
        if (!cancelled) {
          setCpo(a);
          setVolume(b);
          setHealth(h);
        }
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const rows = cpo?.cells ?? [];
  const attempts = (volume?.cells ?? []).reduce(
    (n, c) => n + Number(c.denominator_value ?? 0),
    0,
  );
  const bound = rows.reduce((n, c) => n + Number(c.denominator_value ?? 0), 0);
  const unbound = attempts > 0 ? Math.round(((attempts - bound) / attempts) * 100) : null;

  return (
    <div className="console vmx-dense">
      <aside className="sidebar">
        <div className="brand sidebar-brand">
          <span className="mark" />
          <span className="m">valuemaxx</span>
        </div>
        <nav className="sidebar-nav">
          <span className="lab nav-group">Measure</span>
          <span className="nav-item active">Outcomes</span>
          <span className="nav-item">Attribution</span>
          <span className="lab nav-group">Optimize</span>
          <span className="nav-item">Workloads</span>
          <span className="nav-item">Experiments</span>
          <span className="lab nav-group">Operate</span>
          <span className="nav-item">Capture health</span>
          <span className="nav-item">Settings</span>
        </nav>
        <button className="linkish sidebar-out" type="button" onClick={onSignOut}>
          Sign out
        </button>
      </aside>

      <main className="main">
        <header className="topbar">
          <h1 className="topbar-title">Outcomes</h1>
          <span className="lab">what you are optimizing for</span>
        </header>

        <div className="main-body">
          {health !== null && !health.alive && (
            <div className="banner banner-warn">
              <span>
                Capture is not reporting alive yet. Nothing below will fill in until a
                call comes through the gateway.
              </span>
            </div>
          )}

          {failed && (
            <div className="banner banner-bad">
              <span>Could not reach the API. Your numbers are not missing — we just could not load them.</span>
            </div>
          )}

          {!failed && cpo !== null && rows.length === 0 && (
            <section className="panel empty">
              <h2 className="empty-title">No outcomes bound yet</h2>
              <p className="empty-body">
                Cost is captured as soon as calls flow through the gateway. An outcome
                appears here once you tell us a business fact became true — one event,
                carrying the same run id you sent on the call.
              </p>
              <pre className="code-block m">{`POST /v1/outcome
{ "name": "order_fulfilled", "run_id": order_id, "identifier": evt_id }`}</pre>
              <p className="empty-note">
                Check <code className="m">attached</code> on the reply. A 200 alone does
                not mean the event found its cost.
              </p>
            </section>
          )}

          {rows.length > 0 && (
            <>
              <div className="tiles">
                <div className="tile panel">
                  <span className="lab">Outcomes tracked</span>
                  <span className="tile-figure m num">{rows.length}</span>
                </div>
                <div className="tile panel">
                  <span className="lab">Outcomes bound</span>
                  <span className="tile-figure m num">{bound.toLocaleString()}</span>
                </div>
                <div className="tile panel">
                  <span
                    className="lab tip"
                    data-tip="A share of attempts, never dollars — every cost measure narrows to attributed runs, so a dollar figure here would be invented."
                  >
                    Work with no bound outcome
                  </span>
                  <span className="tile-figure m num warn">
                    {unbound === null ? "—" : `${unbound}%`}
                  </span>
                </div>
              </div>

              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">Cost per outcome</span>
                  <span className="lab">billing-grade only</span>
                </div>
                <div className="table">
                  <div className="tr th">
                    <span>Outcome</span>
                    <span className="right">Cost each</span>
                    <span className="right">Cost USD</span>
                    <span className="right">n</span>
                    <span>Min tier</span>
                    <span>Evidence</span>
                  </div>
                  {rows.map((cell) => {
                    const tier = cell.confidence?.minimum_tier ?? "—";
                    const evidence = cell.causal_evidence ?? "—";
                    const spent = Number(cell.numerator_value ?? 0);
                    const insufficient = cell.value === null && spent > 0;
                    return (
                      <div className="tr rowx" key={groupName(cell)}>
                        <span className="m">{groupName(cell)}</span>
                        <span className="right m num">
                          {insufficient ? (
                            <span className="tag tag-advisory">insufficient</span>
                          ) : (
                            (cell.value ?? "—")
                          )}
                        </span>
                        <span className="right m num">{cell.numerator_value ?? "—"}</span>
                        <span className="right m num">{cell.denominator_value ?? "—"}</span>
                        <span>
                          <span
                            className={`tag ${tierClass(tier)} tip`}
                            data-tip={TIER_TIP[tier] ?? "No binding recorded yet."}
                          >
                            {tier}
                          </span>
                        </span>
                        <span>
                          <span
                            className="tag tag-advisory tip"
                            data-tip={EVIDENCE_TIP[evidence] ?? "No link to characterise yet."}
                          >
                            {evidence}
                          </span>
                        </span>
                      </div>
                    );
                  })}
                </div>
                <p className="panel-note">
                  Advisory bindings and retracted outcomes are out of every denominator,
                  so nothing here is inflated by a guess. Hover a label to see what it means.
                </p>
              </section>
            </>
          )}

          {!failed && cpo === null && (
            <div className="panel loading">
              <span className="m">loading…</span>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
