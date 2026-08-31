/* Turning optimization on for one call site.
 *
 * Two things this refuses to let someone do, because both create a policy that
 * looks configured and can never run:
 *
 * 1. Start with no provider key saved. Testing a cheaper model means calling it,
 *    and the spend lands on the customer's own provider bill. Without a key there
 *    is nothing to call with, so the form says so and points at Settings rather
 *    than accepting the form and failing later in a background job nobody watches.
 * 2. Guess the incumbent. The incumbent is what a candidate is measured against,
 *    so it is chosen from the models this call site has actually run — a typo'd
 *    model name would compare against something that never served this workload.
 *
 * The provider key is named by a sentinel the server expands against the
 * authenticated tenant. The console never handles, and cannot misaddress, whose
 * credential gets spent. */

import { useCallback, useEffect, useState } from "react";
import {
  type EvalSuiteCandidate,
  type ProviderKeySummary,
  type SpendRow,
  configureOptimization,
  discoverEvalSuites,
  listProviderKeys,
  modelsForCallSite,
} from "../lib/api";

const PROVIDER_LABEL: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  gemini: "Google Gemini",
  deepseek: "DeepSeek",
  openrouter: "OpenRouter",
};

export function StartOptimizing(props: {
  readonly callSiteId: string;
  readonly onConfigured: () => void;
}): React.ReactElement {
  const { callSiteId, onConfigured } = props;
  const [models, setModels] = useState<readonly SpendRow[] | null>(null);
  const [keys, setKeys] = useState<readonly ProviderKeySummary[] | null>(null);
  const [incumbent, setIncumbent] = useState("");
  const [chosen, setChosen] = useState<readonly string[]>([]);
  const [latency, setLatency] = useState("5");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suites, setSuites] = useState<readonly EvalSuiteCandidate[] | null>(null);
  const [useEvals, setUseEvals] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const [m, k, e] = await Promise.all([
        modelsForCallSite(callSiteId).catch((): readonly SpendRow[] => []),
        listProviderKeys()
          .then((r) => r.keys.filter((key) => key.is_active))
          .catch((): readonly ProviderKeySummary[] => []),
        // A repo with no suite is the common case, so a failure here is silence, not
        // an error banner on a form that works fine without it.
        discoverEvalSuites(".")
          .then((r) => r.suites)
          .catch((): readonly EvalSuiteCandidate[] => []),
      ]);
      if (cancelled) return;
      setModels(m);
      setKeys(k);
      setSuites(e);
      // The costliest model this call site ran is the one worth beating.
      setIncumbent(m[0]?.key ?? "");
      setChosen(k.map((key) => key.provider));
    })();
    return () => {
      cancelled = true;
    };
  }, [callSiteId]);

  // Only a suite we can actually run is offered. Showing a checkbox next to a suite
  // with no derivable command would promise a gate that could never run.
  const runnable = (suites ?? []).find((suite) => suite.command !== null) ?? null;

  const submit = useCallback(
    async (event: React.FormEvent) => {
      event.preventDefault();
      if (busy || !incumbent || chosen.length === 0) return;
      setBusy(true);
      setError(null);
      try {
        await configureOptimization({
          callSiteId,
          incumbentModel: incumbent,
          providers: chosen,
          // The form asks for a percentage because that is how people say it;
          // the API takes a multiple.
          maxLatencyFactor: (1 + Number(latency) / 100).toFixed(4),
          mode: "approve",
          customerEvalsEnabled: useEvals && runnable !== null,
        });
        onConfigured();
      } catch {
        setError("Could not start. Check the incumbent model name and try again.");
      } finally {
        setBusy(false);
      }
    },
    [busy, incumbent, chosen, latency, callSiteId, onConfigured, useEvals, runnable],
  );

  if (keys !== null && keys.length === 0) {
    return (
      <div className="panel-body">
        <p className="empty-note">
          Add a provider key in Settings first. Testing a cheaper model means calling
          it, and that spend lands on your own provider bill — without a key there is
          nothing to call with.
        </p>
      </div>
    );
  }

  return (
    <div className="panel-body">
      <form className="form" onSubmit={(event) => void submit(event)}>
        <label className="field">
          <span className="lab">Beat this model</span>
          <select
            className="input m"
            value={incumbent}
            onChange={(event) => setIncumbent(event.target.value)}
          >
            {(models ?? []).map((row) => (
              <option key={row.key} value={row.key}>
                {row.key}
              </option>
            ))}
          </select>
        </label>

        <fieldset className="field">
          <span className="lab">Try candidates from</span>
          <div className="checks">
            {(keys ?? []).map((key) => (
              <label className="check" key={key.provider}>
                <input
                  type="checkbox"
                  checked={chosen.includes(key.provider)}
                  onChange={(event) =>
                    setChosen((current) =>
                      event.target.checked
                        ? [...current, key.provider]
                        : current.filter((p) => p !== key.provider),
                    )
                  }
                />
                <span>{PROVIDER_LABEL[key.provider] ?? key.provider}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <label className="field">
          <span className="lab">No slower than (% at p95)</span>
          <input
            className="input m"
            type="number"
            min="0"
            max="100"
            value={latency}
            onChange={(event) => setLatency(event.target.value)}
          />
        </label>

        {runnable !== null && (
          <label className="check">
            <input
              type="checkbox"
              checked={useEvals}
              onChange={(event) => setUseEvals(event.target.checked)}
            />
            <span>
              Also run your evals — {runnable.config_files.length} {runnable.harness}{" "}
              {runnable.config_files.length === 1 ? "suite" : "suites"},{" "}
              <code>{(runnable.command ?? []).join(" ")}</code>
            </span>
          </label>
        )}

        <button
          className="btn"
          type="submit"
          disabled={busy || !incumbent || chosen.length === 0}
        >
          {busy ? "Starting…" : "Start optimizing"}
        </button>
      </form>

      <p className="empty-note">
        Nothing is applied without your approval. A candidate has to be cheaper on
        this workload's own token mix, hold the outcome rate, and stay inside the
        latency budget before it is even recommended.
        {useEvals
          ? " With your evals on, it has to pass those too — though a suite shows quality" +
            " held, not that the outcome did, so a verdict it decides stays directional."
          : ""}
      </p>

      {error !== null && <div className="banner banner-bad">{error}</div>}
    </div>
  );
}
