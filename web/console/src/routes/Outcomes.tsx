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
  outcomesByDay,
} from "../lib/api";
import { Shell } from "../lib/Shell";
import { Trend } from "../lib/Trend";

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

/* The API returns exact decimal strings — 0.0081000000, not 0.0081 — because the
 * backend must not round money on the way out. Rounding is a rendering decision,
 * so it happens here.
 *
 * Four significant figures below a dollar and two above: a per-outcome cost is
 * routinely fractions of a cent, and $0.01 would collapse a tenfold difference
 * between two models into the same number. The full precision stays in the title
 * attribute for anyone reconciling against an invoice. */
function money(raw: string | null): string {
  if (raw === null) return "—";
  const value = Number(raw);
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  return value >= 1 ? `$${value.toFixed(2)}` : `$${value.toPrecision(4).replace(/0+$/, "")}`;
}

function groupName(cell: MetricCell): string {
  return cell.group_key.map(([, v]) => v).join(" / ") || "(all)";
}

/* Where a unit's money actually goes.
 *
 * The total alone is inert: nobody knows whether $0.04 a unit is good without a
 * benchmark they do not have. A SHARE needs no benchmark — "89% of every unit is
 * this one call" tells you what to open on your first login, which the headline
 * never does.
 *
 * Computed from SPEND, never from the per-outcome `costEach` column. Each cell
 * divides by the outcomes its own spend produced, so two cells can carry different
 * denominators and their unit costs do not sum — a share taken from them reads
 * plausible and is wrong. (Measured: 93% from unit costs against 89% from spend,
 * on the same data.)
 */

export function Outcomes(props: {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { navigate, onSignOut } = props;
  const [cpo, setCpo] = useState<MetricResult | null>(null);
  const [volume, setVolume] = useState<MetricResult | null>(null);
  const [health, setHealth] = useState<CaptureHealth | null>(null);
  const [byDay, setByDay] = useState<MetricResult | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [a, b, h, d] = await Promise.all([
          costPerOutcome(),
          outcomeVolume(),
          captureHealth(),
          outcomesByDay(),
        ]);
        if (!cancelled) {
          setCpo(a);
          setVolume(b);
          setHealth(h);
          setByDay(d);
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
  const uncosted = rows.reduce((n, c) => n + Number(c.uncosted_excluded_count ?? 0), 0);
  // Outcomes we were TOLD about, versus those that tied to their work at billing
  // grade. Both are counts of the same thing, which the previous version was not:
  // it divided outcomes by ATTEMPTS, so a workload making two model calls per unit
  // read 50% unattributed however perfectly it bound.
  const recorded = (volume?.cells ?? []).reduce((n, c) => n + Number(c.numerator_value ?? 0), 0);
  const bound = rows.reduce((n, c) => n + Number(c.denominator_value ?? 0), 0);
  const unbound =
    recorded > 0
      ? Math.min(100, Math.max(0, Math.round(((recorded - bound) / recorded) * 100)))
      : null;

  return (
    <Shell
      title="Outcomes"
      caption="whether the measurement can be trusted"
      action={
        <button className="btn btn-sm" type="button" onClick={() => navigate("/attribution")}>
          Review unbound
        </button>
      }
      current="/"
      navigate={navigate}
      onSignOut={onSignOut}
    >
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

          {uncosted > 0 && (
            <div className="banner banner-warn">
              <span>
                {uncosted} outcome{uncosted === 1 ? " has" : "s have"} no captured
                spend and {uncosted === 1 ? "is" : "are"} out of the figures below.
                Either the run id does not match the one their calls carried, or
                those calls failed before reporting usage — dividing by them would
                say they were free.
              </span>
            </div>
          )}

          {byDay !== null && byDay.cells.length > 1 && (
            <section className="panel">
              <div className="panel-head">
                <span className="panel-title">Arriving, by day</span>
                <span className="lab">green counted &middot; rust not</span>
              </div>
              <div className="panel-body">
                <Trend
                  bars={byDay.cells.map((cell) => {
                    const all = Number(cell.numerator_value ?? 0);
                    const bound = Number(cell.denominator_value ?? 0);
                    const day = Object.fromEntries(cell.group_key)["day"] ?? "";
                    return {
                      bucket: day,
                      value: all,
                      split: all > 0 ? bound / all : 1,
                      tip: `${day} · ${bound} counted of ${all}`,
                    };
                  })}
                />
              </div>
            </section>
          )}
          {rows.length > 0 && (
            <>
              <section className="panel figures">
                <div>
                  <span className="lab">Outcomes counted, last 30 days</span>
                  <span className="fig figure-value">{bound.toLocaleString()}</span>
                </div>
                <div>
                  <span className="lab">Of your spend they explain</span>
                  <span className="fig figure-value">
                    {unbound === null ? "—" : `${100 - unbound}%`}
                  </span>
                </div>
                <div className="figures-note">
                  <span className="lab figures-warn">
                    {unbound === null || unbound === 0
                      ? "everything is accounted for"
                      : `${unbound}% could not be matched`}
                  </span>
                  <p>
                    Outcomes that arrived without a run id we recognise count against no
                    task and move no decision.
                  </p>
                </div>
              </section>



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
                    const counted = Number(cell.denominator_value ?? 0);
                    /* A unit cost can be uncomputable two ways, and they mean
                     * opposite things — one is spend that earned nothing, the
                     * other is outcomes whose cost has not arrived. Naming them
                     * separately matters because the second is usually a run-id
                     * plumbing mistake, and "—" would never prompt anyone to look. */
                    const noOutcomes = cell.value === null && spent > 0;
                    const noCostYet = cell.value === null && counted > 0;
                    return (
                      <button
                        type="button"
                        className="tr rowx row-button"
                        key={groupName(cell)}
                        onClick={() =>
                          navigate(`/outcome/${encodeURIComponent(groupName(cell))}`)
                        }
                      >
                        <span className="m left">{groupName(cell)}</span>
                        <span className="right m num">
                          {noOutcomes || noCostYet ? (
                            <span
                              className="tag tag-advisory tip"
                              data-tip={
                                noCostYet
                                  ? "No measurable spend against these outcomes — either the run id does not match the one their calls carried, or those calls failed before any usage was reported."
                                  : "Spend with no confirmed outcome to divide by."
                              }
                            >
                              {noCostYet ? "no cost yet" : "no outcomes"}
                            </span>
                          ) : (
                            <span title={cell.value ?? undefined}>{money(cell.value)}</span>
                          )}
                        </span>
                        <span className="right m num" title={cell.numerator_value ?? undefined}>
                          {money(cell.numerator_value)}
                        </span>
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
                      </button>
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
    </Shell>
  );
}
