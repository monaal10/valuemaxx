/**
 * `init()` — wire the run carry. Capture happens at the gateway, not here.
 *
 * The host points its provider base URL at the capture gateway, which sees the whole
 * request and response and prices it. What `init` wires is the three channels that let
 * a captured call be BOUND to the outcome it produced:
 *
 * - **T1** the gateway header, so a call made inside `run()` carries its run id;
 * - **T2** W3C baggage, so the run id survives a hop between the host's own services;
 * - **T3** injection into a third party's call, so its webhook echoes the run id back
 *   days later and the outcome binds at a billing-grade tier.
 *
 * It used to also install OpenTelemetry instrumentation and price calls in-process.
 * That was a second implementation of arithmetic the gateway already does, over fewer
 * providers, and it is gone. Mirrors Python's `valuemaxx.sdk.init`.
 *
 * Never throws into the host beyond config validation: every wiring step is fail-open,
 * and an unresolved carry target becomes a named warning rather than a silent gap.
 */
import { type BaggageTarget, installRunIdBaggage } from "./baggage.js";
import { type EffectiveConfig, type InitConfig, resolveConfig } from "./config.js";
import { type HeaderTarget, installRunIdHeader } from "./header.js";
import { type InjectionTarget, installRunIdInjection } from "./injection.js";

/** The non-secret echo of what `init` resolved (never carries the ingest key). */
export interface EffectiveConfigEcho {
  readonly tenantId: string;
  readonly endpoint: string;
  readonly captureContent: boolean;
  readonly serviceName: string;
}

/** The outcome of {@link init}: what was wired, the effective config, warnings. */
export interface InitResult {
  /** Loud, non-silent warnings from the wiring (never thrown). */
  readonly warnings: readonly string[];
  /** The non-secret config echo (never carries the ingest key). */
  readonly effective: EffectiveConfigEcho;
}

/** Extended init options: the literal config plus the carry targets to wire. */
export interface InitOptions extends InitConfig {
  readonly logger?: Pick<Console, "warn" | "error"> | undefined;
  /**
   * T1 — outbound calls to auto-wrap so the run id rides the gateway header. Without
   * this, `run()` binds a scope nothing reads on the proxied path and the host must
   * thread `x-vmx-run-id` by hand at every call site.
   */
  readonly runIdHeaderTargets?: readonly HeaderTarget[];
  /**
   * T2 — outbound HTTP to auto-wrap so the run id rides W3C baggage across a live
   * service hop (e.g. `{ owner: httpClient, method: "request" }`).
   */
  readonly baggageTargets?: readonly BaggageTarget[];
  /**
   * T3 — echoing SDK calls to auto-wrap so the run id round-trips through the external
   * object (e.g. `{ owner: stripe.paymentIntents, method: "create",
   * injectInto: "metadata.atm_run_id" }`).
   */
  readonly runIdInjectionTargets?: readonly InjectionTarget[];
}

export function init(options: InitOptions): InitResult {
  // config validation — the ONLY part allowed to throw (a call-site programming error).
  const config: EffectiveConfig = resolveConfig(options);
  const logger = options.logger ?? console;

  const effective: EffectiveConfigEcho = {
    tenantId: config.tenantId,
    endpoint: config.endpoint,
    captureContent: config.captureContent,
    serviceName: config.serviceName,
  };

  const warnings: string[] = [];

  // everything below is fail-open: an internal error is logged + warned, never raised.
  try {
    const headerTargets = options.runIdHeaderTargets ?? [];
    if (headerTargets.length > 0) {
      for (const target of installRunIdHeader(headerTargets).unresolved) {
        warnings.push(
          `valuemaxx: run_id header target not wrappable at init ` +
            `(run_id will NOT reach the gateway): ${target}`,
        );
      }
    }
    const baggageTargets = options.baggageTargets ?? [];
    if (baggageTargets.length > 0) {
      for (const target of installRunIdBaggage(baggageTargets).unresolved) {
        warnings.push(
          `valuemaxx: baggage target not wrappable at init ` +
            `(run_id will NOT ride baggage): ${target}`,
        );
      }
    }
    const injectionTargets = options.runIdInjectionTargets ?? [];
    if (injectionTargets.length > 0) {
      for (const target of installRunIdInjection(injectionTargets).unresolved) {
        warnings.push(
          `valuemaxx: run_id injection target not wrappable at init ` +
            `(run_id will NOT round-trip): ${target}`,
        );
      }
    }
  } catch (err: unknown) {
    const msg = `valuemaxx: init suppressed an internal error (fail-open): ${String(err)}`;
    warnings.push(msg);
    logger.warn(msg);
  }

  return { warnings, effective };
}
