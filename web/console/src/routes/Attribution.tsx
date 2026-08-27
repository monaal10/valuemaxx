/* Attribution — what could not be bound, and why.
 *
 * The honest half of cost-per-outcome. An outcome the cascade could not tie to a
 * run billing-grade is held out of every denominator, which is right — and it is
 * also invisible unless something shows it. A cost-per-outcome figure that
 * quietly omits this queue looks more complete than it is.
 *
 * Each row leads with the reason, not the id. "Could not be bound" is not
 * actionable; "several runs share this customer id in the window" is. The
 * cascade already writes that rationale per candidate, so the page renders it
 * rather than inventing its own explanation. */

import { useEffect, useState } from "react";
import { type PendingReview, pendingReviews } from "../lib/api";
import { Shell } from "../lib/Shell";

const TIER_TIP: Record<string, string> = {
  candidate: "Several runs could have produced this. Held for review, out of the denominator.",
  likely: "Inferred from a time window. Advisory only.",
};

function reason(item: PendingReview): string {
  if (item.candidates.length === 0) {
    return "No run matched — nothing carried this outcome's id or entity.";
  }
  if (item.candidates.length > 1) {
    return `${item.candidates.length} runs could have produced it.`;
  }
  return item.candidates[0]?.rationale ?? "One candidate, below the billing-grade bar.";
}

export function Attribution(props: {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { navigate, onSignOut } = props;
  const [items, setItems] = useState<readonly PendingReview[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const result = await pendingReviews();
        if (!cancelled) setItems(result.items);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const unbound = (items ?? []).filter((item) => item.tier === null);

  return (
    <Shell
      title="Attribution"
      caption="what could not be bound"
      current="/attribution"
      navigate={navigate}
      onSignOut={onSignOut}
    >
      {failed && (
        <div className="banner banner-bad">
          Could not reach the API. Your numbers are not missing — we just could not load them.
        </div>
      )}

      {items === null && !failed && (
        <div className="panel loading">
          <span className="m">loading…</span>
        </div>
      )}

      {items !== null && items.length === 0 && (
        <section className="panel">
          <div className="panel-body">
            <h2 className="empty-title">Nothing waiting</h2>
            <p className="empty-body">
              Every outcome so far bound to a run at billing grade. This page fills up
              when one cannot be tied to the work that produced it — which is worth
              seeing, because that spend is real and its outcome is not counted.
            </p>
          </div>
        </section>
      )}

      {items !== null && items.length > 0 && (
        <>
          <div className="tiles">
            <div className="tile panel">
              <span className="lab">Awaiting review</span>
              <span className="tile-figure m num">{items.length}</span>
            </div>
            <div className="tile panel">
              <span
                className="lab tip"
                data-tip="No run could be matched at all. These outcomes have no cost against them anywhere."
              >
                Bound to nothing
              </span>
              <span className={`tile-figure m num${unbound.length > 0 ? " warn" : ""}`}>
                {unbound.length}
              </span>
            </div>
          </div>

          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">Advisory bindings</span>
              <span className="lab">excluded from every denominator</span>
            </div>
            <div className="table table-review">
              <div className="tr th">
                <span>Outcome</span>
                <span>Why it is here</span>
                <span>Tier</span>
              </div>
              {items.map((item) => (
                <div className="tr rowx" key={item.outcome_id}>
                  <span className="m">{item.outcome_id}</span>
                  <span>{reason(item)}</span>
                  <span>
                    <span
                      className="tag tag-advisory tip"
                      data-tip={
                        TIER_TIP[item.tier ?? ""] ??
                        "No binding at all — the outcome names nothing we captured."
                      }
                    >
                      {item.tier ?? "unbound"}
                    </span>
                  </span>
                </div>
              ))}
            </div>
            <p className="panel-note">
              None of these count toward cost per outcome. Sending your own durable id
              as <code className="m">x-vmx-run-id</code> is what turns most of them into
              exact bindings.
            </p>
          </section>
        </>
      )}
    </Shell>
  );
}
