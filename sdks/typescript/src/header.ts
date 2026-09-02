/**
 * T1 — stamp the active run id onto the gateway header of an outbound proxied call.
 *
 * A call routed through the capture gateway carries its run id in the header named by
 * the shared wire fixture. Before this, the host had to set that header at every call
 * site by hand, which meant `run()` — the ambient scope that makes binding ergonomic
 * everywhere else — did nothing at all on the gateway path, the path we recommend.
 *
 * Sibling of `./baggage.ts`, and deliberately the same mechanism: T2 merges a W3C
 * baggage member for a hop between the host's own services, this sets one header for
 * the hop to us. Mirrors `valuemaxx.capture.instrument.header`; the header name comes
 * from the generated fixture, so the two producers cannot drift.
 *
 * Fails open in both directions. No ambient run leaves the call untouched, and an
 * unresolvable target is returned in `unresolved` rather than thrown at a host that
 * only wanted telemetry.
 */
import type { InjectionReport } from "./injection.js";
import { activeRunId } from "./run.js";
import wire from "./run_id_wire.json" with { type: "json" };

const HEADERS_KEY = "headers";
const RUN_ID_HEADER = wire.run_id_header;

/** One declared HTTP target: the owner object and the method to wrap. */
export interface HeaderTarget {
  /** The object owning the method (e.g. an http client instance). */
  readonly owner: Record<string, unknown>;
  /** The method name to wrap (e.g. `"request"`). */
  readonly method: string;
}

function label(target: HeaderTarget): string {
  const ownerName = target.owner.constructor?.name ?? "object";
  return `${ownerName}.${target.method}`;
}

/**
 * Wrap each declared target's method to stamp the active run id onto the gateway header;
 * report what resolved. An unresolved target is returned in `unresolved`, never wrapped.
 */
export function installRunIdHeader(targets: readonly HeaderTarget[]): InjectionReport {
  const installed: string[] = [];
  const unresolved: string[] = [];
  for (const target of targets) {
    const original = target.owner[target.method];
    if (typeof original !== "function") {
      unresolved.push(label(target));
      continue;
    }
    const originalFn = original as (...args: unknown[]) => unknown;
    target.owner[target.method] = function (this: unknown, ...args: unknown[]): unknown {
      const runId = activeRunId();
      if (runId === undefined) {
        return originalFn.apply(this, args); // no active run → pass through untouched.
      }
      return originalFn.apply(this, [mergeHeader(args[0], runId), ...args.slice(1)]);
    };
    installed.push(label(target));
  }
  return { installed, unresolved };
}

/**
 * Return a copy of `options` with the run id stamped onto the gateway header.
 *
 * Copy-on-write: only the options object and its `headers` object are cloned. Mutating
 * the caller's own object would leak the header onto every later request reusing it,
 * including ones made outside any run scope — binding a call to a run that had ended.
 *
 * A header the host set itself is left alone: they have said something more specific
 * than the ambient scope knows, and overwriting it would silently rebind their call.
 */
function mergeHeader(options: unknown, runId: string): unknown {
  const root = shallowCopy(options);
  const headers = shallowCopy(root[HEADERS_KEY]);
  headers[RUN_ID_HEADER] ??= runId;
  root[HEADERS_KEY] = headers;
  return root;
}

/** Copy a node into a fresh object (or a new empty one if it isn't a plain object). */
function shallowCopy(node: unknown): Record<string, unknown> {
  if (typeof node === "object" && node !== null && !Array.isArray(node)) {
    return { ...(node as Record<string, unknown>) };
  }
  return {};
}
