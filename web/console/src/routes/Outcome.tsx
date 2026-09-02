/* One outcome, end to end.
 *
 * An outcome is usually produced by several LLM calls across several call sites,
 * and what is being optimized is the outcome AS A WHOLE — so this page answers
 * two questions and no others: is it getting cheaper, and where does its money
 * go. There is deliberately no per-call view; a list of individual completions is
 * a log, and nobody makes a decision from one.
 *
 * The trend is drawn as bars rather than a line. There are usually a handful of
 * points, a line through five points implies a continuity the data does not have,
 * and a bar chart reads correctly when a day is missing instead of interpolating
 * across the gap. */

import { useEffect, useState } from "react";
import {
  type CallSiteRow,
  type TrendPoint,
  outcomeByCallSite,
  outcomeTrend,
  recentOutcomes,
  type RecentOutcomes,
} from "../lib/api";
import { Shell } from "../lib/Shell";
import { Trend } from "../lib/Trend";

function money(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return value >= 1 ? `$${value.toFixed(2)}` : `$${value.toPrecision(4).replace(/0+$/, "")}`;
}

/* The wire keeps BindingTier's own words; the console shows a strength ladder,
 * because "candidate" is also what a candidate SETUP is called and both appear
 * in this product. */
const EVIDENCE_LABEL: Record<string, string> = {
  exact: "exact",
  deterministic: "derived",
  candidate: "probable",
  likely: "possible",
};

export function Outcome(props: {
  readonly name: string;
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { name, navigate, onSignOut } = props;
  const [trend, setTrend] = useState<readonly TrendPoint[] | null>(null);
  const [sites, setSites] = useState<readonly CallSiteRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [recent, setRecent] = useState<RecentOutcomes | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [t, s, r] = await Promise.all([
          outcomeTrend(name),
          outcomeByCallSite(name),
          recentOutcomes(name),
        ]);
        if (cancelled) return;
        setTrend(t);
        setSites(s);
        setRecent(r);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [name]);

  const bySite = sites;
  const strongest = (sites ?? []).reduce<string | null>(
    (best, row) => (row.minimumTier !== null && best === null ? row.minimumTier : best),
    null,
  );
  const excluded = recent?.not_counted_total ?? 0;

  const latest = trend?.at(-1) ?? null;
  const first = trend?.[0] ?? null;
  const movement =
    latest && first && Number(first.costEach ?? 0) > 0 && trend !== null && trend.length > 1
      ? (Number(latest.costEach ?? 0) - Number(first.costEach ?? 0)) /
        Number(first.costEach ?? 1)
      : null;

  return (
    <Shell
      title={name}
      caption="one outcome, end to end"
      current="/"
      navigate={navigate}
      onSignOut={onSignOut}
    >
      <button className="linkish back" type="button" onClick={() => navigate("/")}>
        ← All outcomes
      </button>

      {failed && (
        <div className="banner banner-bad">
          Could not reach the API. Your numbers are not missing — we just could not load them.
        </div>
      )}

      {trend === null && !failed && (
        // Two metric queries against a remote database take a couple of seconds.
        // Without this the page is a title and a back link for that whole time,
        // which reads as broken rather than as loading.
        <div className="panel loading">
          <span className="m">loading…</span>
        </div>
      )}

      {trend !== null && trend.length === 0 && !failed && (
        <section className="panel">
          <div className="panel-body">
            <p className="empty-body">
              Nothing bound to <span className="m">{name}</span> yet in this window.
            </p>
          </div>
        </section>
      )}

      {trend !== null && trend.length > 0 && (
        <div className="detail">
          <div className="detail-main">
          <section className="panel figures">
            <div>
              <span className="lab">Counted, last 30 days</span>
              <span className="fig figure-value">
                {trend.reduce((n, p) => n + (p.outcomes ?? 0), 0).toLocaleString()}
              </span>
            </div>
            <div>
              <span className="lab">Cost each, latest</span>
              <span className="fig figure-value">{money(latest?.costEach ?? null)}</span>
            </div>
            <div>
              <span
                className="lab tip"
                data-tip="First bucket to last. Two points is a difference, not a trend — read it as one."
              >
                Movement
              </span>
              <span
                className="fig figure-value"
                style={movement !== null && movement > 0 ? { color: "var(--vmx-fail)" } : undefined}
              >
                {movement === null ? "—" : `${movement > 0 ? "+" : ""}${(movement * 100).toFixed(0)}%`}
              </span>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">Cost per outcome, by day</span>
              <span className="lab">billing-grade only</span>
            </div>
            <div className="panel-body">
              <Trend
                bars={trend.map((point) => ({
                  bucket: point.bucket,
                  value: Number(point.costEach ?? 0),
                  tip: `${point.bucket} · ${money(point.costEach)} each · ${point.outcomes ?? 0} outcomes`,
                }))}
              />
            </div>
          </section>

          {recent !== null && recent.events.length > 0 && (
            <section className="panel">
              <div className="panel-head">
                <span className="panel-title">Recent</span>
                <span className="lab">newest first</span>
              </div>
              <div className="table table-recent">
                <div className="tr th">
                  <span>Time</span>
                  <span>Run</span>
                  <span className="right">Value</span>
                  <span>From</span>
                  <span className="right">Evidence</span>
                </div>
                {recent.events.map((event) => (
                  <div className="tr" key={event.outcome_id}>
                    <span className="m">{new Date(event.occurred_at).toLocaleTimeString()}</span>
                    <span className="m">{event.run_id ?? "—"}</span>
                    <span className="right m num">{money(event.value)}</span>
                    <span className="m">{event.source}</span>
                    <span className="right">
                      <span
                        className={`tag ${
                          event.tier === "exact" || event.tier === "deterministic"
                            ? "tag-pass"
                            : "tag-fail"
                        }`}
                      >
                        {EVIDENCE_LABEL[event.tier ?? ""] ?? "unmatched"}
                      </span>
                    </span>
                  </div>
                ))}
              </div>
            </section>
          )}
          </div>

          <aside className="detail-side">
            <section className="panel">
              <div className="panel-head">
                <span className="panel-title">How it binds</span>
              </div>
              <div className="panel-body">
                <p className="panel-note">
                  Every figure here narrows to runs this outcome could be tied to at
                  billing grade. An outcome we could not tie to its work is excluded
                  rather than assumed.
                </p>
                <div className="keyval">
                  <span>Outcome</span>
                  <span className="m">{name}</span>
                </div>
                <div className="keyval">
                  <span>Strongest evidence</span>
                  <span className="m">{strongest ?? "—"}</span>
                </div>
                <div className="keyval">
                  <span>Tasks producing it</span>
                  <span className="m">{bySite === null ? "—" : bySite.length}</span>
                </div>
              </div>
            </section>

            {excluded > 0 && (
              <section className="panel">
                <div className="panel-head">
                  <span className="panel-title">{excluded} did not count</span>
                  <span className="lab">in this window</span>
                </div>
                <div className="panel-body">
                  <p className="panel-note">
                    Reported, but not tied to a run at billing grade — out of every
                    figure on this page.
                  </p>
                  {(recent?.not_counted ?? []).map((r) => (
                    <div className="keyval" key={r.reason}>
                      <span>{r.reason}</span>
                      <span className="m">{r.count}</span>
                    </div>
                  ))}
                  <button
                    className="btn btn-sm"
                    type="button"
                    onClick={() => navigate("/attribution")}
                  >
                    Review them
                  </button>
                </div>
              </section>
            )}
          </aside>
        </div>
      )}

      {sites !== null && sites.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Where the money goes</span>
            <span className="lab">by task</span>
          </div>
          <div className="table table-sites">
            <div className="tr th">
              <span>Task</span>
              <span className="right">Cost each</span>
              <span className="right">Spend</span>
              <span className="right">n</span>
              <span>Min tier</span>
            </div>
            {[...sites]
              .sort((a, b) => Number(b.spend ?? 0) - Number(a.spend ?? 0))
              .map((row) => (
                <div className="tr rowx" key={row.callSiteId}>
                  <span className="m">{row.callSiteId}</span>
                  <span className="right m num">{money(row.costEach)}</span>
                  <span className="right m num">{money(row.spend)}</span>
                  <span className="right m num">{row.outcomes ?? "—"}</span>
                  <span>
                    <span className="tag tag-pass">{row.minimumTier ?? "—"}</span>
                  </span>
                </div>
              ))}
          </div>
          <p className="panel-note">
            One outcome is usually several calls across several tasks. The
            costliest task is where a cheaper setup would pay for itself
            fastest.
          </p>
        </section>
      )}
    </Shell>
  );
}
