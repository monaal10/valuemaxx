/* Provider keys.
 *
 * These are the customer's own LLM credentials, and the screen is built around
 * one fact: we cannot show them back. A key is sent once and stored encrypted,
 * so this page shows a last-four and a status, and "changing" a key means
 * pasting a new one.
 *
 * Saying that plainly on the screen matters more than it looks. A field that
 * renders blank where a secret used to be reads as "it was lost", and the user's
 * next move is to paste it again — which is harmless here, but the same instinct
 * on a page that DID lose it is how people end up with a rotated key and a
 * broken integration they cannot explain. */

import { useCallback, useEffect, useState } from "react";
import {
  PROVIDERS,
  type ProviderKeySummary,
  listProviderKeys,
  revokeProviderKey,
  saveProviderKey,
} from "../lib/api";
import { Link } from "../lib/router";
import { listConnections } from "../lib/api";
import type { ConnectionSummary } from "../lib/api";
import { Shell } from "../lib/Shell";

const PROVIDER_LABEL: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  gemini: "Google Gemini",
  deepseek: "DeepSeek",
  openrouter: "OpenRouter",
};

function formatDate(iso: string): string {
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toLocaleDateString();
}

/* The base URL a customer actually pastes. It is the gateway's public origin,
 * not the console's, and the two are different apps. */
const GATEWAY_BASE = "https://valuemaxx-gw.fly.dev";

export function Settings(props: {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
}): React.ReactElement {
  const { navigate, onSignOut } = props;
  const [keys, setKeys] = useState<readonly ProviderKeySummary[] | null>(null);
  const [connections, setConnections] = useState<readonly ConnectionSummary[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [provider, setProvider] = useState<string>("anthropic");
  const [secret, setSecret] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setKeys((await listProviderKeys()).keys);
    } catch {
      setError("Could not load your keys.");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    /* Settled, not all-or-nothing: no connections yet is the common case and
       must not blank the keys beside it. */
    void listConnections()
      .then((r) => setConnections(r.connections))
      .catch(() => setConnections([]));
  }, []);

  const submit = useCallback(
    async (event: React.FormEvent) => {
      event.preventDefault();
      if (!secret.trim() || busy) return;
      setBusy(true);
      setError(null);
      setSaved(null);
      try {
        const result = await saveProviderKey(provider, secret, label);
        // Cleared immediately. A live credential sitting in a form field is one
        // screen-share away from being someone else's.
        setSecret("");
        setLabel("");
        setSaved(`${PROVIDER_LABEL[result.provider] ?? result.provider} key saved`);
        await refresh();
      } catch {
        setError("That key could not be saved. Check it was copied whole.");
      } finally {
        setBusy(false);
      }
    },
    [provider, secret, label, busy, refresh],
  );

  const revoke = useCallback(
    async (target: string) => {
      setBusy(true);
      try {
        await revokeProviderKey(target);
        await refresh();
      } catch {
        setError("Could not revoke that key.");
      } finally {
        setBusy(false);
      }
    },
    [refresh],
  );

  const active = (keys ?? []).filter((k) => k.is_active);
  const live = (connections ?? []).filter((c) => c.revoked_at === null);

  return (
    <Shell
      title="Setup"
      caption="keys, connections, and the two calls"
      current="/settings"
      navigate={navigate}
      onSignOut={onSignOut}
    >
      <div className="setup">
        <div className="setup-main">
      <section className="panel">
        <div className="panel-head">
          <span className="panel-title">Connected apps</span>
          <span className="lab">where an outcome can come from</span>
        </div>
        {live.length === 0 ? (
          <div className="panel-body">
            <p className="empty-note">
              Nothing connected yet. Connect an app and pick the event that means it
              worked, or post the outcome from your own code.
            </p>
          </div>
        ) : (
          <div className="table table-conns">
            <div className="tr th">
              <span>Connected app</span>
              <span>What we listen for</span>
              <span>Fingerprint</span>
              <span className="right">State</span>
            </div>
            {live.map((c) => (
              <div className="tr" key={c.connection_id}>
                <span>{c.provider}</span>
                <span className="m">{c.label || "—"}</span>
                <span className="m">{c.fingerprint}</span>
                <span className="right">
                  <span className={`tag ${c.first_event_at === null ? "tag-muted" : "tag-pass"}`}>
                    {c.first_event_at === null ? "no events yet" : "receiving"}
                  </span>
                </span>
              </div>
            ))}
          </div>
        )}
        <div className="panel-body">
          <Link to="/connections" navigate={navigate} className="btn btn-sm">
            Connect an app
          </Link>
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <span className="panel-title">Your provider keys</span>
          <span className="lab">encrypted at rest, never shown again</span>
        </div>

        <div className="panel-body">
          <p className="empty-body">
            We use these to run candidate models on your behalf — a cheaper model
            cannot be tested without calling it. Spend from an experiment lands on
            your provider bill, and the ramp is capped at 1% of traffic until the
            outcome holds.
          </p>

          {active.length === 0 && keys !== null && (
            <p className="empty-note">
              No keys yet. Until one is here, valuemaxx measures what you spend but
              cannot test anything cheaper.
            </p>
          )}
        </div>

        {active.length > 0 && (
          <div className="table table-keys">
            <div className="tr th">
              <span>Provider</span>
              <span>Key</span>
              <span>Label</span>
              <span>Added</span>
              <span className="right">&nbsp;</span>
            </div>
            {active.map((entry) => (
              <div className="tr" key={entry.provider}>
                <span>{PROVIDER_LABEL[entry.provider] ?? entry.provider}</span>
                <span className="m">····{entry.last_four}</span>
                <span>{entry.label || "—"}</span>
                <span>{formatDate(entry.created_at)}</span>
                <span className="right">
                  <button
                    className="linkish"
                    type="button"
                    disabled={busy}
                    onClick={() => void revoke(entry.provider)}
                  >
                    Remove
                  </button>
                </span>
              </div>
            ))}
          </div>
        )}
        {!adding && (
          <div className="panel-body">
            <button className="btn btn-sm" type="button" onClick={() => setAdding(true)}>
              Add a key
            </button>
          </div>
        )}
      </section>

      {adding && (
      <section className="panel">
        <div className="panel-head">
          <span className="panel-title">Add or replace a key</span>
          <button className="linkish" type="button" onClick={() => setAdding(false)}>
            Cancel
          </button>
        </div>

        <div className="panel-body">
        <form className="form" onSubmit={(event) => void submit(event)}>
          <label className="field">
            <span className="lab">Provider</span>
            <select
              value={provider}
              onChange={(event) => setProvider(event.target.value)}
              className="input"
            >
              {PROVIDERS.map((name) => (
                <option key={name} value={name}>
                  {PROVIDER_LABEL[name] ?? name}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span className="lab">Key</span>
            <input
              className="input m"
              type="password"
              value={secret}
              autoComplete="off"
              spellCheck={false}
              placeholder="sk-…"
              onChange={(event) => setSecret(event.target.value)}
            />
          </label>

          <label className="field">
            <span className="lab">Label (optional)</span>
            <input
              className="input"
              type="text"
              value={label}
              maxLength={64}
              placeholder="production"
              onChange={(event) => setLabel(event.target.value)}
            />
          </label>

          <button className="btn" type="submit" disabled={busy || !secret.trim()}>
            {busy ? "Saving…" : "Save key"}
          </button>
        </form>

        <p className="empty-note">
          Saving replaces any existing key for that provider. We store it encrypted
          and cannot show it back to you — if you lose it, paste a new one.
        </p>

        {saved !== null && <div className="banner banner-ok">{saved}</div>}
        {error !== null && <div className="banner banner-bad">{error}</div>}
        </div>
      </section>
      )}
        </div>

        {/* The two calls sit beside the things you configure, not on a page of
          * their own: someone adding a key is usually about to make the first
          * one, and sending them elsewhere to find it is the wrong moment. */}
        <aside className="setup-side">
          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">Point your calls at us</span>
            </div>
            <div className="panel-body">
              <pre className="code-block">{`client = OpenAI(
  base_url="${GATEWAY_BASE}/openai/v1",
  api_key=VMX_KEY,
  default_headers={"x-vmx-run-id": ticket_id},
)`}</pre>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">Tell us when it worked</span>
            </div>
            <div className="panel-body">
              <pre className="code-block">{`POST /v1/outcome
{ "name": "ticket_resolved",
  "run_id": ticket_id, "value": 129.00 }`}</pre>
              <p className="panel-note">
                Or connect an app you already use and pick the event that means it
                worked.{" "}
                <Link to="/connections" navigate={navigate} className="linkish">
                  Connections
                </Link>
              </p>
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">
              <span className="panel-title">What we can see</span>
            </div>
            <div className="panel-body">
              <p className="panel-note">
                Your provider keys never leave your request. We forward on them and
                keep what each call cost and whether it worked &mdash; not what it
                said.
              </p>
            </div>
          </section>
        </aside>
      </div>
    </Shell>
  );
}
