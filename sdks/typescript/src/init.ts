/**
 * `init()` — the one-line, fail-open SDK entrypoint (§5.1, H9).
 *
 * `init()` installs real OTel instrumentation: it builds an OTLP/HTTP exporter
 * pointed at the configured ingest endpoint (authenticated with the tenant
 * ingest key), registers a tracer provider, runs the startup self-test, and —
 * when client instances are injected — wraps their `create` methods to capture
 * model/usage/cost off the hot path. For the Vercel AI SDK the returned
 * {@link InitResult.tracer} is what the host passes to `experimental_telemetry`.
 *
 * Only the config validation may throw (a bad literal at the call site, as
 * intended); every instrumentation step thereafter runs inside a fail-open
 * guard, so an internal error is logged + surfaced as a warning and NEVER
 * propagates into the host. Content (prompt/response) is OFF by default (§9.1);
 * the ingest key is held in a {@link SecretString} that never reaches a log.
 */

import { randomUUID } from "node:crypto";

import type { Tracer } from "@opentelemetry/api";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-http";
import { resourceFromAttributes } from "@opentelemetry/resources";
import {
  BasicTracerProvider,
  BatchSpanProcessor,
  SimpleSpanProcessor,
  type SpanExporter,
  type SpanProcessor,
} from "@opentelemetry/sdk-trace-base";

import {
  AI_MARGIN_AGENT_NAME,
  AI_MARGIN_ENTITY_PREFIX,
  AI_MARGIN_RUN_ID,
  AI_MARGIN_TENANT_ID,
} from "./semconv.js";
import { activeAgentName, activeEntityKeys, activeRunId } from "./run.js";
import { type BaggageTarget, installRunIdBaggage } from "./baggage.js";
import { type HeaderTarget, installRunIdHeader } from "./header.js";
import { type EffectiveConfig, type InitConfig, resolveConfig } from "./config.js";
import {
  type InstrumentDeps,
  type InstrumentHandle,
  instrumentMethod,
  type Provider,
} from "./instrumentation.js";
import { type InjectionTarget, installRunIdInjection } from "./injection.js";
import { type CaptureGranularity, versionSelftest } from "./selftest.js";

/** The non-secret config echo surfaced on the {@link InitResult}. */
export interface EffectiveConfigEcho {
  readonly tenantId: string;
  readonly endpoint: string;
  readonly captureContent: boolean;
  readonly serviceName: string;
}

/** The outcome of {@link init}: what was wired, the effective config, warnings. */
export interface InitResult {
  /** True if at least one client was instrumented. */
  readonly capturePatched: boolean;
  /** The effective capture granularity (degraded to per_call on a self-test warning). */
  readonly captureGranularity: CaptureGranularity;
  /** Loud, non-silent warnings from the self-test + wiring (never thrown). */
  readonly warnings: readonly string[];
  /** The non-secret config echo (never carries the ingest key). */
  readonly effective: EffectiveConfigEcho;
  /**
   * The tracer to hand to the Vercel AI SDK via `experimental_telemetry`, e.g.
   * `streamText({ experimental_telemetry: { isEnabled: true, tracer } })`.
   * `undefined` only if the exporter/provider failed to start (fail-open).
   */
  readonly tracer: Tracer | undefined;
  /** Reversible handles for every instrumented client method. */
  readonly handles: readonly InstrumentHandle[];
  /** Force-flush pending spans to the exporter (off-path; useful in tests). */
  forceFlush(): Promise<void>;
  /** Flush + shut down the exporter/provider (drains pending spans). */
  shutdown(): Promise<void>;
}

/**
 * A span processor that stamps the ambient run id (and tenant) onto every span at
 * start.
 *
 * On the `clients` capture path our own wrapper creates the span, so it can read
 * `activeRunId()` directly. On the TRACER path — the only route available to an
 * AI-SDK-only host — the Vercel AI SDK creates the span and nothing injects the run
 * id, so cost arrived with an EMPTY `ai_margin.run_id`. The backend then had no run
 * to attribute it to, every outcome failed to bind, and cost-per-outcome was
 * unreachable for exactly the codebases the tracer path exists to serve.
 *
 * `onStart` is the only correct hook: attributes set after a span ends are dropped,
 * and a BatchSpanProcessor may export immediately on end.
 */
function runIdStampingProcessor(tenantId: string): SpanProcessor {
  return {
    onStart(span) {
      const runId = activeRunId();
      if (runId !== undefined) span.setAttribute(AI_MARGIN_RUN_ID, runId);
      const agentName = activeAgentName();
      if (agentName !== undefined) span.setAttribute(AI_MARGIN_AGENT_NAME, agentName);
      // Entity keys ride as `ai_margin.entity.<name>` so the backend can register them
      // on the run WITHOUT a fixed schema — a host names its own business ids.
      const entityKeys = activeEntityKeys();
      if (entityKeys !== undefined) {
        for (const [key, value] of Object.entries(entityKeys)) {
          span.setAttribute(`${AI_MARGIN_ENTITY_PREFIX}${key}`, value);
        }
      }
      span.setAttribute(AI_MARGIN_TENANT_ID, tenantId);
    },
    onEnd() {
      // no-op: exporting is the next processor's job
    },
    async forceFlush() {
      // no-op: this processor buffers nothing
    },
    async shutdown() {
      // no-op: this processor owns no resources
    },
  };
}

/** A client instance to instrument, plus which provider family it is. */
export interface ClientTarget {
  readonly client: unknown;
  readonly provider: Provider;
}

/** Extended init options: the literal config plus injectable test seams. */
export interface InitOptions extends InitConfig {
  /** OpenAI/Anthropic client instances to wrap (instance-scoped, reversible). */
  readonly clients?: readonly ClientTarget[];
  /** Inject the span exporter (tests pass an in-memory exporter). */
  readonly exporter?: SpanExporter;
  /** Inject the id generator (tests pass a deterministic counter). */
  readonly newId?: () => string;
  /**
   * T3 — declared echoing SDK calls to auto-wrap so the run_id round-trips through the
   * external object (e.g. `{ owner: stripe.paymentIntents, method: "create",
   * injectInto: "metadata.atm_run_id" }`). An unresolved target becomes a warning.
   */
  readonly runIdInjectionTargets?: readonly InjectionTarget[];
  /**
   * T2 — declared outbound HTTP calls to auto-wrap so the run_id rides W3C baggage across a
   * live service hop (e.g. `{ owner: httpClient, method: "request" }`).
   */
  readonly baggageTargets?: readonly BaggageTarget[];
  /**
   * T1 — declared outbound calls to auto-wrap so the run_id rides the gateway header.
   * Without this `run()` binds a scope that only in-process capture reads, and a host
   * proxying through the gateway sees no run id unless it threads the header by hand.
   */
  readonly runIdHeaderTargets?: readonly HeaderTarget[];
}

/** One instrumentable method: the dotted owner path + the method name on it. */
interface MethodSite {
  readonly path: string;
  readonly method: string;
}

/** The completion-method locations we wrap per provider family. */
const METHOD_PATHS: Readonly<Record<Provider, readonly MethodSite[]>> = {
  // OpenAI/Anthropic expose `create` on the completions owner; Google's GenAI SDK
  // exposes `generateContent`/`generateContentStream` on `models`.
  openai: [
    { path: "chat.completions", method: "create" },
    { path: "responses", method: "create" },
  ],
  anthropic: [{ path: "messages", method: "create" }],
  google: [
    { path: "models", method: "generateContent" },
    { path: "models", method: "generateContentStream" },
  ],
};

/** Resolve a dotted path (e.g. "chat.completions") to its owner object. */
function resolveOwner(client: unknown, path: string): Record<string, unknown> | null {
  let current: unknown = client;
  for (const segment of path.split(".")) {
    if (typeof current !== "object" || current === null) {
      return null;
    }
    current = (current as Record<string, unknown>)[segment];
  }
  if (typeof current !== "object" || current === null) {
    return null;
  }
  return current as Record<string, unknown>;
}

/**
 * Instrument cost capture in one call. Never raises into the host (fail-open, H9).
 *
 * The config args are validated first (a bad literal raises at the call site, as
 * intended); every instrumentation step thereafter is fail-open. When `clients`
 * are provided their `create` methods are wrapped (instance-scoped) and the
 * returned `handles` let the caller uninstrument; otherwise `init` stands up the
 * tracer + exporter only (e.g. for the Vercel AI SDK tracer-injection path).
 */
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
  let granularity: CaptureGranularity = "per_attempt";
  let tracer: Tracer | undefined;
  let provider: BasicTracerProvider | undefined;
  const handles: InstrumentHandle[] = [];
  const newId = options.newId ?? ((): string => randomUUID());

  // everything below is fail-open: an internal error is logged + warned, never raised.
  try {
    const clients = options.clients ?? [];
    const selftest = versionSelftest({
      installedVersions: options.installedVersions ?? {},
      hookPresent: options.hookPresent ?? clients.length > 0,
      logger,
    });
    warnings.push(...selftest.warnings);
    granularity = selftest.granularity;

    const injectedExporter = options.exporter;
    const exporter: SpanExporter =
      injectedExporter ??
      new OTLPTraceExporter({
        url: config.endpoint,
        headers: {
          "x-valuemaxx-ingest-key": config.ingestKey.reveal(),
          "x-valuemaxx-tenant-id": config.tenantId,
        },
      });
    // An injected exporter (test path) flushes synchronously via SimpleSpanProcessor;
    // production batches off-path so the host call path stays non-blocking (H9).
    const processor: SpanProcessor =
      injectedExporter !== undefined
        ? new SimpleSpanProcessor(exporter)
        : new BatchSpanProcessor(exporter);
    provider = new BasicTracerProvider({
      resource: resourceFromAttributes({ "service.name": config.serviceName }),
      // The run-id stamper MUST run before the exporting processor: it writes the
      // ambient run id onto each span at start, and a BatchSpanProcessor may export
      // as soon as the span ends.
      spanProcessors: [runIdStampingProcessor(config.tenantId), processor],
    });
    tracer = provider.getTracer("valuemaxx");

    const deps: InstrumentDeps = {
      tracer,
      tenantId: config.tenantId,
      granularity,
      newId,
      logger,
    };

    for (const target of clients) {
      for (const site of METHOD_PATHS[target.provider]) {
        const owner = resolveOwner(target.client, site.path);
        if (owner === null || typeof owner[site.method] !== "function") {
          continue; // this client shape doesn't expose this method — skip, don't fail.
        }
        try {
          handles.push(
            instrumentMethod({ owner, method: site.method, provider: target.provider }, deps),
          );
        } catch (err: unknown) {
          warnings.push(
            `valuemaxx: could not instrument ${target.provider}.${site.path}.${site.method} ` +
              `(${String(err)})`,
          );
        }
      }
    }

    // T3 — auto-wrap the declared echoing SDK calls so the run_id round-trips.
    const injectionTargets = options.runIdInjectionTargets ?? [];
    if (injectionTargets.length > 0) {
      const report = installRunIdInjection(injectionTargets);
      for (const target of report.unresolved) {
        warnings.push(
          `valuemaxx: run_id injection target not wrappable at init ` +
            `(run_id will NOT round-trip): ${target}`,
        );
      }
    }
    // T1 — auto-wrap the client pointed at the gateway so the run_id rides the header.
    const headerTargets = options.runIdHeaderTargets ?? [];
    if (headerTargets.length > 0) {
      const report = installRunIdHeader(headerTargets);
      for (const target of report.unresolved) {
        warnings.push(
          `valuemaxx: run_id header target not wrappable at init ` +
            `(run_id will NOT reach the gateway): ${target}`,
        );
      }
    }
    // T2 — auto-wrap outbound HTTP so the run_id rides W3C baggage across a live hop.
    const baggageTargets = options.baggageTargets ?? [];
    if (baggageTargets.length > 0) {
      const report = installRunIdBaggage(baggageTargets);
      for (const target of report.unresolved) {
        warnings.push(
          `valuemaxx: baggage target not wrappable at init ` +
            `(run_id will NOT ride baggage): ${target}`,
        );
      }
    }
  } catch (err: unknown) {
    const msg = `valuemaxx init suppressed an internal error (fail-open): ${String(err)}`;
    warnings.push(msg);
    logger.warn(msg);
  }

  const capturedProvider = provider;
  return {
    capturePatched: handles.length > 0,
    captureGranularity: granularity,
    warnings,
    effective,
    tracer,
    handles,
    async forceFlush(): Promise<void> {
      try {
        if (capturedProvider !== undefined) {
          await capturedProvider.forceFlush();
        }
      } catch (err: unknown) {
        logger.warn("valuemaxx: suppressed a flush error (fail-open)", err);
      }
    },
    async shutdown(): Promise<void> {
      try {
        for (const handle of handles) {
          handle.uninstrument();
        }
        if (capturedProvider !== undefined) {
          await capturedProvider.shutdown();
        }
      } catch (err: unknown) {
        logger.warn("valuemaxx: suppressed a shutdown error (fail-open)", err);
      }
    },
  };
}
