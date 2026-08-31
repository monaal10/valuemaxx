/* Connections — where an outcome recorded in someone else's app reaches us.
 *
 * Three things this screen has to get right, all of them about honesty rather than
 * layout.
 *
 * The URL is shown ONCE. Only its hash is stored, so there is no "show again" to
 * build; a customer who loses it revokes and mints another. The copy says so at the
 * moment it is on screen, not in a doc they will not read.
 *
 * A connection is PENDING until a verified delivery lands on it, and the screen says
 * "nothing has arrived yet" rather than "connected". Reporting a URL we minted as a
 * working integration is the same lie as reporting capture healthy before the first
 * span, and it is the lie this whole product exists not to tell.
 *
 * Revoked connections stay listed. One that silently vanished reads as "was I
 * breached?" rather than "I revoked that". */

import { useCallback, useEffect, useState } from "react";
import {
  createConnection,
  listConnections,
  revokeConnection,
  setConnectionSecret,
} from "../lib/api";
import type { ConnectionSummary } from "../lib/api";
import { Shell } from "../lib/Shell";
import { PROVIDERS, type ProviderRecipe } from "../lib/providers";

type Props = {
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
};

type Minted = {
  readonly connectionId: string;
  readonly provider: string;
  readonly url: string;
};

export function Connections({ navigate, onSignOut }: Props) {
  const [rows, setRows] = useState<readonly ConnectionSummary[] | null>(null);
  const [minted, setMinted] = useState<Minted | null>(null);
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const result = await listConnections();
      setRows(result.connections);
    } catch {
      setRows([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const connect = async (recipe: ProviderRecipe) => {
    setBusy(true);
    setError(null);
    try {
      const created = await createConnection(recipe.id, recipe.label);
      setMinted({
        connectionId: created.connection_id,
        provider: created.provider,
        url: created.inbound_url,
      });
      setSecret("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not create the connection");
    } finally {
      setBusy(false);
    }
  };

  const saveSecret = async (connectionId: string) => {
    setBusy(true);
    try {
      await setConnectionSecret(connectionId, secret.trim());
      setMinted(null);
      setSecret("");
      await load();
    } finally {
      setBusy(false);
    }
  };

  const recipe = minted ? PROVIDERS.find((p) => p.id === minted.provider) : undefined;

  return (
    <Shell
      title="Connections"
      caption="apps that tell us when an outcome happened"
      current="/connections"
      navigate={navigate}
      onSignOut={onSignOut}
    >
      {error !== null && <div className="banner banner-warn">{error}</div>}

      {minted === null ? (
        <section className="panel">
          <div className="panel-head">
            <span className="panel-title">Connect an app</span>
            <a className="lab linkish" href={INTEGRATION_GUIDE} target="_blank" rel="noreferrer">
              Read the integration guide
            </a>
          </div>
          <div className="panel-body cols-2 connect-grid">
            {PROVIDERS.map((p) => (
              <button
                key={p.id}
                type="button"
                className="connect-card"
                disabled={busy}
                onClick={() => void connect(p)}
              >
                <span className="connect-name">{p.label}</span>
                <span className="connect-outcome m">{p.outcome}</span>
                <span className="connect-effort lab">{p.effort}</span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <section className="panel panel-strong">
          <div className="panel-head">
            <span className="panel-title">Finish connecting {recipe?.label ?? minted.provider}</span>
          </div>
          <div className="panel-body onboard-form">
            <div>
              <span className="lab">1 &middot; Paste this URL into {recipe?.label}</span>
              {/* Shown once. Only the hash is stored, so this cannot be shown again. */}
              <div className="url-row">
                <code className="code-block m url-value">{minted.url}</code>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    void navigator.clipboard.writeText(minted.url);
                    setCopied(true);
                  }}
                >
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>
              <p className="onboard-note">
                This is shown once. We store only a hash of it, so if you lose it, revoke
                this connection and make another.
              </p>
            </div>

            {recipe !== undefined && (
              <div>
                <span className="lab">Where it goes</span>
                <p className="onboard-note">{recipe.where}</p>
                <p className="onboard-note">
                  <strong>Subscribe to:</strong> <code className="m">{recipe.events}</code>
                </p>
                <p className="onboard-note">
                  <strong>Send us:</strong> {recipe.binding}
                </p>
              </div>
            )}

            <div>
              <span className="lab">2 &middot; Paste the signing secret back</span>
              <p className="onboard-note">
                Until we have it, we refuse deliveries on this URL rather than trusting
                them &mdash; anyone who learned the URL could otherwise write outcomes
                into your account.
              </p>
              <div className="url-row">
                <input
                  className="stop-reason"
                  type="text"
                  value={secret}
                  placeholder={recipe?.secretHint ?? "signing secret"}
                  onChange={(e) => setSecret(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-solid"
                  disabled={busy || secret.trim() === ""}
                  onClick={() => void saveSecret(minted.connectionId)}
                >
                  Save
                </button>
              </div>
            </div>

            <button className="linkish" type="button" onClick={() => setMinted(null)}>
              I&rsquo;ll finish this later
            </button>
          </div>
        </section>
      )}

      <section className="panel">
        <div className="panel-head">
          <span className="panel-title">Your connections</span>
        </div>
        <div className="panel-body">
          {rows === null && <p className="onboard-note">Loading&hellip;</p>}
          {rows !== null && rows.length === 0 && (
            <p className="onboard-note">
              Nothing connected yet. Outcomes recorded in your own code do not need a
              connection &mdash; this is for outcomes that live somewhere else.
            </p>
          )}
          {rows !== null && rows.length > 0 && (
            <ul className="conn-list">
              {rows.map((row) => (
                <li key={row.connection_id}>
                  <span className="conn-provider">
                    {PROVIDERS.find((p) => p.id === row.provider)?.label ?? row.provider}
                  </span>
                  <span className="conn-state m">{stateOf(row)}</span>
                  <span className="conn-fingerprint m">{row.fingerprint}</span>
                  {row.revoked_at === null && (
                    <button
                      type="button"
                      className="linkish"
                      disabled={busy}
                      onClick={() => {
                        setBusy(true);
                        void revokeConnection(row.connection_id)
                          .then(load)
                          .finally(() => setBusy(false));
                      }}
                    >
                      Revoke
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </Shell>
  );
}

/** What the connection is actually doing, in the words a reader needs.
 *
 * "Pending" on its own reads as "almost done". These say which of the two remaining
 * steps is outstanding, because they need different actions from the user. */
function stateOf(row: ConnectionSummary): string {
  if (row.revoked_at !== null) return "revoked";
  if (!row.can_verify) return "waiting for the signing secret";
  if (row.first_event_at === null) return "wired, nothing has arrived yet";
  return "receiving";
}

const INTEGRATION_GUIDE = "https://valuemaxx-landing.fly.dev/integrations";
