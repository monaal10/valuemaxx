/* Onboarding — four steps, and the fourth one waits for reality.
 *
 * The shape matters. Most onboarding ends at "here is your key, good luck", and
 * the user finds out days later that capture never worked. This one does not
 * finish until a real call from their code has landed, and it says so while it
 * waits. That turns the riskiest part of the product — did the integration
 * actually work — into something the user watches succeed.
 *
 * Naming the first outcome is deliberately last and deliberately skippable. Cost
 * capture is useful on its own; blocking someone at step four because they have
 * not decided what "done" means for their agent would be our taxonomy getting in
 * the way of their first win. */

import { useCallback, useEffect, useRef, useState } from "react";
import { capability, capturedAttempts } from "../lib/api";
import { agentPrompt, capturePrompt, pythonSnippet, typescriptSnippet } from "../lib/integration";
import { bindBrowserAcquisition, deliverBrowserAcquisition } from "../lib/acquisition";
import { createOrganization, setActiveOrganization } from "../lib/auth";

interface IssuedKey {
  readonly key: string;
  readonly gateway_url: string;
}

const POLL_MS = 3000;

export function Onboarding({
  hasOrganization,
  onDone,
}: {
  hasOrganization: boolean;
  onDone: () => void;
}): React.ReactElement {
  const [step, setStep] = useState(hasOrganization ? 1 : 0);
  const [orgName, setOrgName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [issued, setIssued] = useState<IssuedKey | null>(null);
  const [captured, setCaptured] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const [language, setLanguage] = useState<"python" | "typescript">("python");

  async function createOrg(event: React.FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const org = await createOrganization(orgName.trim());
      bindBrowserAcquisition(org.id);
      await setActiveOrganization(org.id);
      deliverBrowserAcquisition(org.id, body => capability("record_acquisition", body));
      setStep(1);
    } catch {
      setError("Could not create that workspace. Try a different name.");
    } finally {
      setBusy(false);
    }
  }

  const issueKey = useCallback(async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      setIssued(await capability<IssuedKey>("issue_ingest_key", {}));
      setStep(2);
    } catch {
      setError("Could not issue a key. Refresh and try again.");
    } finally {
      setBusy(false);
    }
  }, []);

  // Step 3 waits for a real call. Polling rather than websockets on purpose:
  // this runs for a minute or two at most, and a socket would be a second
  // transport to operate for one screen.
  const polling = step === 3 && !captured;
  const seenRef = useRef(false);
  useEffect(() => {
    if (!polling) return undefined;
    let cancelled = false;

    const tick = async (): Promise<void> => {
      try {
        /* Count real attempts. This used to poll `captureHealth().alive`, which is
         * hardcoded true — it reports that the ingest path is wired, not that
         * anything arrived — so onboarding announced "a call came through and was
         * priced" to every new user before they had sent one. At the single moment
         * whose whole job is to tell you your integration works. */
        const attempts = await capturedAttempts();
        if (!cancelled && attempts > 0 && !seenRef.current) {
          seenRef.current = true;
          setCaptured(true);
        }
      } catch {
        // A failed poll is not an error worth showing. The user is looking at a
        // spinner that says "waiting"; a red box every three seconds because one
        // request timed out would be noise, not information.
      }
    };

    void tick();
    const id = window.setInterval(() => void tick(), POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [polling]);

  function copy(label: string, value: string): void {
    void navigator.clipboard.writeText(value).then(() => {
      setCopied(label);
      window.setTimeout(() => setCopied(null), 1600);
    });
  }

  const gatewayUrl = issued?.gateway_url ?? "https://gw.valuemaxx.dev";
  const issuedKey = issued?.key ?? "vmx_…";
  const snippet =
    language === "python"
      ? pythonSnippet(gatewayUrl, issuedKey)
      : typescriptSnippet(gatewayUrl, issuedKey);
  // Step two hands over the CAPTURE prompt, which asks nothing and ends in a number.
  // The outcome prompt is offered only once a real call has landed: an outcome has no
  // meaning until there is spend to divide, and by then the agent's earlier scan has
  // already answered most of what it would otherwise have to ask.
  const prompt = capturePrompt(gatewayUrl, issuedKey);
  // The API is this origin: the console and the capability routes are one deployment,
  // which is what keeps the session cookie first-party.
  const outcomeAgentPrompt = agentPrompt(gatewayUrl, issuedKey, window.location.origin);

  return (
    <div className="onboard grid-bg">
      <div className="onboard-inner">
        <header className="onboard-head">
          <div className="brand">
            <span className="mark" />
            <span className="m onboard-brand">valuemaxx</span>
          </div>
          <span className="lab">Step {Math.min(step + 1, 4)} of 4</span>
        </header>

        <ol className="steps-rail">
          {["Workspace", "Your key", "Point at us", "First call"].map((label, i) => (
            <li key={label} className={`rail-step${i <= step ? " done" : ""}`}>
              <span className="rail-dot" />
              <span className="lab">{label}</span>
            </li>
          ))}
        </ol>

        {step === 0 && (
          <section className="panel panel-strong onboard-card">
            <div className="panel-head">
              <span className="panel-title">Name your workspace</span>
            </div>
            <form className="panel-body onboard-form" onSubmit={(e) => void createOrg(e)}>
              <p className="onboard-lead">
                This is your team&rsquo;s tenant. Everything you capture is scoped to it,
                and colleagues you invite land here.
              </p>
              <label className="field">
                <span className="lab">Workspace name</span>
                <input
                  className="input"
                  required
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Acme Engineering"
                  autoFocus
                />
              </label>
              {error !== null && <p className="auth-error" role="alert">{error}</p>}
              <button className="btn btn-solid btn-md" type="submit" disabled={busy}>
                <span>{busy ? "Creating…" : "Create workspace"}</span>
              </button>
            </form>
          </section>
        )}

        {step === 1 && (
          <section className="panel panel-strong onboard-card">
            <div className="panel-head">
              <span className="panel-title">Get your ingest key</span>
            </div>
            <div className="panel-body onboard-form">
              <p className="onboard-lead">
                One key per workspace to start. It identifies you to the gateway &mdash;
                it is not a provider key, and it never replaces yours.
              </p>
              {error !== null && <p className="auth-error" role="alert">{error}</p>}
              <button
                className="btn btn-solid btn-md"
                type="button"
                disabled={busy}
                onClick={() => void issueKey()}
              >
                <span>{busy ? "Issuing…" : "Issue my key"}</span>
              </button>
            </div>
          </section>
        )}

        {step === 2 && (
          <section className="panel panel-strong onboard-card">
            <div className="panel-head">
              <span className="panel-title">Wire it up</span>
              <span className="lab">hand it to an agent, or do it yourself</span>
            </div>
            <div className="panel-body onboard-form">
              <div className="keyline">
                <span className="lab">Your key</span>
                <code className="m keyval">{issued?.key ?? "vmx_…"}</code>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => copy("key", issued?.key ?? "")}
                >
                  <span>{copied === "key" ? "Copied" : "Copy"}</span>
                </button>
              </div>
              <p className="onboard-warn">
                This is the only time we show it in full. Store it somewhere your app
                can read &mdash; we keep a hash, not the key.
              </p>

              {/* The agent path leads. Most people wiring this up will hand it to
                * Claude Code or Cursor rather than edit by hand, and the prompt is
                * self-contained — their key and gateway are already in it, and it
                * names the four things that silently produce wrong numbers when
                * missed. Doing it yourself is offered, not hidden. */}
              <div className="handoff">
                <div className="handoff-head">
                  <span className="panel-title">Onboard with your coding agent</span>
                  <span className="lab">paste into Claude Code, Cursor, or similar</span>
                </div>
                <p className="handoff-note">
                  It asks you nothing. It points your LLM calls at us, stays inert
                  until the key is set, and gives you one reviewable diff. Outcomes
                  come after you can see your spend.
                </p>
                <button
                  type="button"
                  className="btn btn-solid btn-md handoff-copy"
                  onClick={() => copy("agent", prompt)}
                >
                  <span>{copied === "agent" ? "Copied — paste it to your agent" : "Copy the prompt"}</span>
                </button>
                <details className="handoff-peek">
                  <summary className="lab">See what it says</summary>
                  <pre className="code-block m">{prompt}</pre>
                </details>
              </div>

              <details className="handoff-manual">
                <summary className="lab">Or wire it yourself</summary>
                <div className="tabs">
                  {(["python", "typescript"] as const).map((lang) => (
                    <button
                      type="button"
                      key={lang}
                      className={`tab${language === lang ? " tab-active" : ""}`}
                      onClick={() => setLanguage(lang)}
                    >
                      {lang === "python" ? "Python" : "TypeScript"}
                    </button>
                  ))}
                </div>
                <pre className="code-block m">{snippet}</pre>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => copy("snippet", snippet)}
                >
                  <span>{copied === "snippet" ? "Copied" : "Copy snippet"}</span>
                </button>
              </details>

              <div className="onboard-actions">
                <button
                  type="button"
                  className="btn btn-solid btn-md"
                  onClick={() => setStep(3)}
                >
                  <span>Done &mdash; watch for my first call</span>
                </button>
              </div>
            </div>
          </section>
        )}

        {step === 3 && (
          <section className={`panel panel-strong onboard-card${captured ? " landed" : ""}`}>
            <div className="panel-head">
              <span className="panel-title">
                {captured ? "Capture is working" : "Waiting for your first call"}
              </span>
              {!captured && <span className="lab blink">listening</span>}
            </div>
            <div className="panel-body onboard-form">
              {captured ? (
                <>
                  <p className="onboard-lead">
                    A call came through and was priced. You can see what your AI costs.
                    The next step is what it bought.
                  </p>
                  <div className="handoff">
                    <div className="handoff-head">
                      <span className="panel-title">Now connect an outcome</span>
                      <span className="lab">optional &middot; paste to the same agent</span>
                    </div>
                    <p className="handoff-note">
                      It already scanned your repo, so it comes back with one
                      recommendation to accept rather than a questionnaire. If your
                      outcome lives in another app it will tell you what to connect
                      here &mdash; it cannot sign in to Stripe or HubSpot for you.
                    </p>
                    <button
                      type="button"
                      className="btn btn-solid btn-md handoff-copy"
                      onClick={() => copy("outcome", outcomeAgentPrompt)}
                    >
                      <span>
                        {copied === "outcome"
                          ? "Copied — paste it to your agent"
                          : "Copy the outcome prompt"}
                      </span>
                    </button>
                  </div>
                  <button className="linkish" type="button" onClick={onDone}>
                    Open the console
                  </button>
                </>
              ) : (
                <>
                  <p className="onboard-lead">
                    Make one LLM call from your app. We are watching for it &mdash; this
                    page updates by itself, nothing to refresh.
                  </p>
                  <div className="waiting">
                    <span className="pulse-dot" />
                    <span className="m waiting-text">
                      no calls captured yet &middot; checking every {POLL_MS / 1000}s
                    </span>
                  </div>
                  <p className="onboard-note">
                    Streaming from OpenAI? Set{" "}
                    <code className="m">stream_options={"{"}"include_usage": True{"}"}</code>{" "}
                    or those calls capture zero tokens &mdash; OpenAI omits usage unless
                    the caller asks.
                  </p>
                  <button className="linkish" type="button" onClick={onDone}>
                    Skip for now
                  </button>
                </>
              )}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
