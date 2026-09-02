/**
 * `recordOutcomeNow` — tell valuemaxx a unit of work produced its outcome.
 *
 * Mirrors Python's `valuemaxx.sdk.record_outcome_now`, field for field on the wire.
 * Plenty of hosts have no patchable "done" function: a workflow step reaches its
 * terminal state as a return value inside a closure, a queue consumer acks a message,
 * a chat turn resolves. Those call sites own nothing to wrap, so without a direct call
 * they could bind runs perfectly and still never record the outcome those runs exist to
 * explain — leaving cost per outcome null forever.
 *
 * It posts to the GATEWAY's `/v1/outcome`, which forwards to the backend's `/outcome`
 * alias. It used to post a full `OutcomeEvent` envelope straight to the backend's
 * `bind_outcome`, which made the host configure a second address and hand-build a
 * schema — the thing the alias exists to avoid.
 *
 * Two honesty properties, both deliberate:
 *
 * - **no binding tier on the wire.** The alias body carries no binding envelope, so a
 *   caller cannot assert one even by accident. The cascade decides it and revalidates
 *   the run id.
 * - **no signal class either**, unless the caller explicitly asks. The system owns that
 *   classification; a caller stamping `outcome_confirmed` is asserting how much to trust
 *   its own event.
 *
 * Entity keys come from the ambient run scope rather than the call site, because that is
 * what lets one unit of work span several runs — and they cannot be backfilled.
 *
 * Unlike the fail-open carry wiring this REJECTS on a failed POST: a direct caller has a
 * `try`/`catch` and owns the decision. Wrap it in one — recording an outcome must never
 * turn a working feature into a broken one.
 */
import { activeEntityKeys, activeRunId } from "./run.js";
import wire from "./run_id_wire.json" with { type: "json" };

// Route, auth header and the legal field set all come from the generated wire fixture,
// which is produced from `valuemaxx.core.wire` — the single source the gateway reads too.
// A literal here would be a third copy that agrees only by coincidence.
const OUTCOME_PATH = wire.outcome_path;
const KEY_HEADER = wire.outcome_key_header;
const OUTCOME_FIELDS: readonly string[] = wire.outcome_fields;

/** What `recordOutcomeNow` needs to reach the gateway. */
export interface OutcomeRecorderConfig {
  /** The per-tenant ingest key. The key identifies the tenant; no tenant id on the wire. */
  readonly ingestKey: string;
  /** The gateway base URL — the same one the host already points its provider calls at. */
  readonly endpoint: string;
  /** Injectable for tests; defaults to global fetch. */
  readonly fetchImpl?: typeof fetch | undefined;
  /** Injectable clock (tests pass a fixed time). */
  readonly now?: (() => Date) | undefined;
}

/** What a direct caller states about the outcome. */
export interface DirectOutcome {
  /** The caller's own id for this outcome; the store upserts on it, so a retry is idempotent. */
  readonly identifier?: string | undefined;
  /** What the outcome was worth, if the caller knows. */
  readonly value?: string | undefined;
  /** Signal class, when the caller genuinely knows better than the system default. */
  readonly signal?: string | undefined;
}

/** Record one outcome NOW, bound to whatever run is ambient at this moment. */
export async function recordOutcomeNow(
  name: string,
  config: OutcomeRecorderConfig,
  outcome: DirectOutcome = {},
): Promise<void> {
  const doFetch = config.fetchImpl ?? globalThis.fetch;
  const now = config.now ?? ((): Date => new Date());

  const body: Record<string, unknown> = { name, occurred_at: now().toISOString() };
  const runId = activeRunId();
  if (runId !== undefined) {
    body.run_id = runId;
  }
  const entityKeys = activeEntityKeys();
  if (entityKeys !== undefined && Object.keys(entityKeys).length > 0) {
    body.entity = { ...entityKeys };
  }
  if (outcome.value !== undefined) {
    body.value = outcome.value;
  }
  if (outcome.signal !== undefined) {
    body.signal = outcome.signal;
  }
  if (outcome.identifier !== undefined) {
    body.identifier = outcome.identifier;
  }

  // Proves the body cannot grow a field the contract disallows — a `binding` or
  // `signal_class` here would be the SDK asserting trust the cascade owns.
  for (const key of Object.keys(body)) {
    if (!OUTCOME_FIELDS.includes(key)) {
      throw new Error(`outcome body left the contract: ${key}`);
    }
  }

  const base = config.endpoint.replace(/\/+$/, "");
  const res = await doFetch(`${base}${OUTCOME_PATH}`, {
    method: "POST",
    headers: { "content-type": "application/json", [KEY_HEADER]: config.ingestKey },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    throw new Error(`outcome POST responded ${res.status}`);
  }
}
