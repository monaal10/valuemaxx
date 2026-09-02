/**
 * `init()` wires the run carry and nothing else.
 *
 * Capture happens at the gateway; `init` used to also install OpenTelemetry
 * instrumentation and price calls in-process, which duplicated the gateway's arithmetic
 * over fewer providers. What remains is T1/T2/T3 wiring, and its whole contract is that
 * it is fail-open and never silent about a target it could not wrap.
 */
import { describe, expect, it } from "vitest";

import { InitConfigError } from "../src/config.js";
import { init } from "../src/init.js";
import { run } from "../src/run.js";
import wire from "../src/run_id_wire.json" with { type: "json" };

const CONFIG = {
  tenantId: "6f1c3b2a-0000-4a00-8000-000000000001",
  ingestKey: "dev",
  endpoint: "http://127.0.0.1:8000",
} as const;

describe("init", () => {
  it("echoes the non-secret config and never the key", () => {
    const { effective } = init(CONFIG);
    expect(effective.tenantId).toBe(CONFIG.tenantId);
    expect(effective.endpoint).toBe(CONFIG.endpoint);
    expect(JSON.stringify(effective)).not.toContain("dev");
  });

  it("throws only on config — the one call-site programming error", () => {
    expect(() => init({ ...CONFIG, endpoint: "not-a-url" })).toThrow(InitConfigError);
  });

  it("wires a T1 header target so run() reaches a proxied call", () => {
    const seen: unknown[] = [];
    const owner: Record<string, unknown> = {
      request(options: unknown): void {
        seen.push(options);
      },
    };
    init({ ...CONFIG, runIdHeaderTargets: [{ owner, method: "request" }] });
    run("run_1", () => {
      (owner.request as (o: unknown) => void)({});
    });
    const sent = seen[0] as { headers: Record<string, string> };
    expect(sent.headers[wire.run_id_header]).toBe("run_1");
  });

  it("names an unwrappable target rather than failing silently", () => {
    const { warnings } = init({
      ...CONFIG,
      runIdHeaderTargets: [{ owner: {}, method: "nope" }],
    });
    expect(warnings.some((w) => w.includes("run_id header target"))).toBe(true);
  });

  it("warns per channel, so the host knows WHICH carry is missing", () => {
    const { warnings } = init({
      ...CONFIG,
      baggageTargets: [{ owner: {}, method: "nope" }],
      runIdInjectionTargets: [{ owner: {}, method: "nope", injectInto: "metadata.x" }],
    });
    expect(warnings.some((w) => w.includes("baggage target"))).toBe(true);
    expect(warnings.some((w) => w.includes("run_id injection target"))).toBe(true);
  });

  it("wires nothing and warns about nothing when given no targets", () => {
    expect(init(CONFIG).warnings).toEqual([]);
  });
});
