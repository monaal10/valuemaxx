/* Capture health.
 *
 * The operational question, and the one screen whose absence is dangerous: if
 * capture has stopped, every number on every other page is quietly stale and
 * still looks like an answer. So this page's job is to be able to say "nothing
 * has arrived" loudly, rather than to render a tidy zero.
 *
 * It shows what is arriving, at what fidelity, and from where — nothing about
 * optimization, which lives on Workloads. */

import { useEffect, useState } from "react";
import {
  type CaptureHealth as Health,
  type SpendRow,
  captureHealth,
  costSources,
  spendByDay,
  spendByModel,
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

const GRANULARITY_TIP: Record<string, string> = {
  per_attempt: "Every attempt is captured individually — retries included, nothing averaged.",
  per_run: "Costs arrive rolled up per run. Retries cannot be told apart.",
};

export function CaptureHealth(props: {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { navigate, onSignOut } = props;
  const [health, setHealth] = useState<Health | null>(null);
  const [sources, setSources] = useState<readonly string[] | null>(null);
  const [models, setModels] = useState<readonly SpendRow[] | null>(null);
  const [days, setDays] = useState<readonly SpendRow[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [h, s, m, d] = await Promise.all([
          captureHealth(),
          costSources(),
          spendByModel(),
          spendByDay(),
        ]);
        if (cancelled) return;
        setHealth(h);
        setSources(s.sources);
        setModels(m);
        setDays([...d].sort((a, b) => a.key.localeCompare(b.key)));
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const loading = health === null && !failed;
  // Rows with no model and no spend: an ungrouped zero cell the metric returns
  // when there is nothing to group. Rendering it puts a `— 0 0` line in the table
  // that reads as data.
  const running = (models ?? []).filter((row) => row.key !== "—" || Number(row.spend ?? 0) > 0);
  const spend = running.reduce((n, row) => n + Number(row.spend ?? 0), 0);

  // `alive` is NOT "traffic is arriving" — the capability reports whether the
  // ingest path is wired and this build's SDK range is supported, and it is true
  // on a workspace that has never captured anything. Saying "alive" over silence
  // is precisely the reassurance this page must never give, so what is arriving is
  // read from the spend itself.
  const arriving = spend > 0;
  const pathBroken = health !== null && !health.alive;

  return (
    <Shell
      title="Capture health"
      caption="is anything still arriving"
      current="/capture"
      navigate={navigate}
      onSignOut={onSignOut}
    >
      {failed && (
        <div className="banner banner-bad">
          Could not reach the API. This page cannot tell you whether capture is healthy.
        </div>
      )}

      {loading && (
        <div className="panel loading">
          <span className="m">loading…</span>
        </div>
      )}

      {pathBroken && (
        <div className="banner banner-bad">
          The ingest path is not reporting healthy. Nothing new can be captured until
          it is.
        </div>
      )}

      {health !== null && !arriving && !pathBroken && (
        <div className="banner banner-warn">
          No captured spend yet. Every figure elsewhere in the console is as of the
          last call that arrived — a zero here is "nothing has come in", not "it was
          free".
        </div>
      )}

      {health !== null && (
        <div className="tiles">
          <div className="tile panel">
            <span
              className="lab tip"
              data-tip="Whether the ingest path is wired and this build is supported. It does NOT mean traffic is arriving — read the spend for that."
            >
              Ingest path
            </span>
            <span className={`tile-figure m${pathBroken ? " warn" : ""}`}>
              {health.alive ? "healthy" : "unreachable"}
            </span>
          </div>
          <div className="tile panel">
            <span
              className="lab tip"
              data-tip={
                GRANULARITY_TIP[health.capture_granularity ?? ""] ??
                "No traffic yet, so there is nothing to characterise."
              }
            >
              Granularity
            </span>
            <span className="tile-figure m">{health.capture_granularity ?? "—"}</span>
          </div>
          <div className="tile panel">
            <span className="lab">Captured spend</span>
            <span className="tile-figure m num">{money(String(spend))}</span>
          </div>
        </div>
      )}

      {days !== null && days.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Spend by day</span>
            <span className="lab">a gap is a day nothing arrived</span>
          </div>
          <div className="panel-body">
            <Trend
              bars={days.map((row) => ({
                bucket: row.key,
                value: Number(row.spend ?? 0),
                tip: `${row.key} · ${money(row.spend)} · ${row.outcomes ?? 0} outcomes`,
              }))}
            />
          </div>
        </section>
      )}

      {running.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">What is running</span>
            <span className="lab">by model</span>
          </div>
          <div className="table table-models">
            <div className="tr th">
              <span>Model</span>
              <span className="right">Spend</span>
              <span className="right">Outcomes</span>
            </div>
            {[...running]
              .sort((a, b) => Number(b.spend ?? 0) - Number(a.spend ?? 0))
              .map((row) => (
                <div className="tr rowx" key={row.key}>
                  <span className="m">{row.key}</span>
                  <span className="right m num">{money(row.spend)}</span>
                  <span className="right m num">{row.outcomes ?? "—"}</span>
                </div>
              ))}
          </div>
        </section>
      )}

      {sources !== null && (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Wired sources</span>
            <span className="lab">where cost comes from</span>
          </div>
          <div className="panel-body">
            {sources.length === 0 ? (
              <p className="empty-note">
                No cost source is wired. Traffic through the gateway is priced from a
                dated list-price card, so figures carry <span className="m">estimated</span>{" "}
                provenance until a provider invoice reconciles them.
              </p>
            ) : (
              <p className="empty-body m">{sources.join(" · ")}</p>
            )}
          </div>
        </section>
      )}
    </Shell>
  );
}
