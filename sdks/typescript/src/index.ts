/**
 * valuemaxx — AI Margin Intelligence, the one-line, fail-open Node SDK (§5.1).
 *
 * ```ts
 * import { init, run } from "valuemaxx";
 * init({ tenantId, ingestKey, endpoint });
 * ```
 *
 * `init()` installs real OpenTelemetry instrumentation for the OpenAI / Anthropic
 * Node clients (a purpose-built, instance-scoped monkey-patch — not a shim) plus
 * an OTLP/HTTP exporter; for the Vercel AI SDK it hands you a tracer to pass via
 * `experimental_telemetry`. Streaming cost is accumulated to TERMINAL token
 * values across chunks before the cost span is emitted. It NEVER throws into the
 * host call path (H9). The emitted OTLP keys are byte-identical to the Python
 * SDK's (a single cross-language wire contract).
 *
 * ## What this module exports, and why so little
 *
 * Only what a host application calls: turn capture on, name a unit of work, record
 * an outcome, and the types those three need. Everything else — stream accumulators,
 * token vectors, semconv keys, span-attribute builders, version self-test, the
 * instrumentation primitives — is machinery this SDK uses on your behalf, and is
 * deliberately NOT exported.
 *
 * An export is a promise to keep something working. Publishing 30 of them commits us
 * to 30 interfaces nobody asked for; Langfuse's SDKs expose ~6 and Sentry's whole
 * top-level API is 24 for a far larger surface. If you find yourself needing one of
 * the unexported internals, that is a conversation, not a deep import — the shape it
 * should take publicly is probably not the shape it has internally.
 *
 * Run-id injection (T3) and baggage propagation (T2) are configured through
 * `init({ runIdInjectionTargets, baggageTargets })` rather than through standalone
 * installers, so there is one way to do each thing and it matches the Python SDK.
 */

export { init } from "./init.js";
export type { ClientTarget, EffectiveConfigEcho, InitOptions, InitResult } from "./init.js";

export { run } from "./run.js";
export type { RunOptions } from "./run.js";

export { installOutcomes, recordOutcomeNow } from "./outcomes.js";
export type {
  DirectOutcome,
  InstallOutcomesResult,
  OutcomeHandle,
  OutcomeRecorderConfig,
  OutcomeRule,
  OutcomesDocument,
  OutcomeTargets,
} from "./outcomes.js";

export { InitConfigError } from "./config.js";
export type { EffectiveConfig, InitConfig } from "./config.js";

// Types only — these describe the `init()` options above, and have no standalone API.
export type { InjectionTarget } from "./injection.js";
export type { BaggageTarget } from "./baggage.js";
export type { HeaderTarget } from "./header.js";
