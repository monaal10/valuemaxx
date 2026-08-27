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
} from "../lib/api";
import { Shell } from "../lib/Shell";

function money(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return value >= 1 ? `$${value.toFixed(2)}` : `$${value.toPrecision(4).replace(/0+$/, "")}`;
}

function Trend({ points }: { readonly points: readonly TrendPoint[] }): React.ReactElement {
  const values = points.map((p) => Number(p.costEach ?? 0));
  const peak = Math.max(...values, 0);
  return (
    <div className="trend">
      {points.map((point, index) => {
        const value = values[index] ?? 0;
        // A floor of 2% so a real but tiny value is still a visible mark rather
        // than an empty slot that reads as "no data".
        const height = peak > 0 ? Math.max((value / peak) * 100, 2) : 0;
        return (
          <div className="trend-col" key={point.bucket}>
            <div
              className="trend-bar tip"
              style={{ height: `${height}%` }}
              data-tip={`${point.bucket} · ${money(point.costEach)} each · ${point.outcomes ?? 0} outcomes`}
            />
            <span className="trend-label m">{point.bucket.slice(5)}</span>
          </div>
        );
      })}
    </div>
  );
}

export function Outcome(props: {
  readonly name: string;
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { name, navigate, onSignOut } = props;
  const [trend, setTrend] = useState<readonly TrendPoint[] | null>(null);
  const [sites, setSites] = useState<readonly CallSiteRow[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [t, s] = await Promise.all([outcomeTrend(name), outcomeByCallSite(name)]);
        if (cancelled) return;
        setTrend(t);
        setSites(s);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [name]);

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
        <>
          <div className="tiles">
            <div className="tile panel">
              <span className="lab">Cost each, latest</span>
              <span className="tile-figure m num">{money(latest?.costEach ?? null)}</span>
            </div>
            <div className="tile panel">
              <span className="lab">Outcomes in window</span>
              <span className="tile-figure m num">
                {trend.reduce((n, p) => n + (p.outcomes ?? 0), 0).toLocaleString()}
              </span>
            </div>
            <div className="tile panel">
              <span
                className="lab tip"
                data-tip="First bucket to last. Two points is a difference, not a trend — read it as one."
              >
                Movement
              </span>
              <span
                className={`tile-figure m num${movement !== null && movement > 0 ? " warn" : ""}`}
              >
                {movement === null ? "—" : `${movement > 0 ? "+" : ""}${(movement * 100).toFixed(0)}%`}
              </span>
            </div>
          </div>

          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">Cost per outcome, by day</span>
              <span className="lab">billing-grade only</span>
            </div>
            <div className="panel-body">
              <Trend points={trend} />
            </div>
          </section>
        </>
      )}

      {sites !== null && sites.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Where the money goes</span>
            <span className="lab">by call site</span>
          </div>
          <div className="table table-sites">
            <div className="tr th">
              <span>Call site</span>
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
            One outcome is usually several calls across several call sites. The
            costliest call site is where a cheaper configuration would pay for itself
            fastest.
          </p>
        </section>
      )}
    </Shell>
  );
}
