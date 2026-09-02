/**
 * The documented TypeScript integration snippet must stay TRUE of the real SDK.
 *
 * The docs' whole promise is that an agent can integrate valuemaxx without reading our
 * source. That promise breaks silently when the shipped types drift from the snippet —
 * and it has: the docs once showed `const { tracer } = init(...)` for a tracer that no
 * longer exists, because capture moved to the gateway and `init()` now wires only the
 * run carry.
 *
 * If one of these fails, fix the DOCS (README.md, the console's agent prompt in
 * `web/console/src/lib/integration.ts`, and the `## integrating` section generated
 * into llms.txt) in the same change — not just the
 * assertion.
 */

import { describe, expect, it } from "vitest";

import { InitConfigError } from "../src/config.js";
import { init, recordOutcomeNow, run } from "../src/index.js";
import { activeRunId } from "../src/run.js";

const CONFIG = {
  tenantId: "6f1c3b2a-0000-4a00-8000-000000000001",
  ingestKey: "dev",
  endpoint: "http://127.0.0.1:8000",
} as const;

describe("documented integration snippet", () => {
  it("exports init/run/recordOutcomeNow from the package root (no subpath export)", () => {
    expect(typeof init).toBe("function");
    expect(typeof run).toBe("function");
    expect(typeof recordOutcomeNow).toBe("function");
  });

  it("accepts tenantId as a plain string (the docs contrast this with Python's UUID)", () => {
    expect(init(CONFIG).effective.tenantId).toBe(CONFIG.tenantId);
  });

  it("returns only warnings and the config echo — no tracer, no flush, no handles", () => {
    const vmx = init(CONFIG);
    expect(Object.keys(vmx).sort()).toEqual(["effective", "warnings"]);
  });

  it("never leaks the ingest key into the config echo", () => {
    expect(JSON.stringify(init(CONFIG).effective)).not.toContain("dev");
  });

  it("binds an ambient run id the docs tell hosts to wrap their work in", () => {
    expect(run("run-doc", () => activeRunId())).toBe("run-doc");
    expect(activeRunId()).toBeUndefined();
  });

  it("throws on bad config at the call site, as the docs say it does", () => {
    expect(() => init({ ...CONFIG, endpoint: "not-a-url" })).toThrow(InitConfigError);
  });
});
