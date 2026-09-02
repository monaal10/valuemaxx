/**
 * `recordOutcomeNow` posts the alias body to the GATEWAY, not the backend's bind_outcome.
 *
 * Mirrors `sdks/python/tests/test_record_outcome.py`. A drift between the two binds
 * outcomes differently depending on which SDK the customer picked, which is the worst
 * kind of bug to find.
 */
import { describe, expect, it } from "vitest";
import { recordOutcomeNow } from "../src/outcomes.js";
import { run } from "../src/run.js";

function first(seen: Captured[]): Captured {
  const item = seen[0];
  if (item === undefined) throw new Error("no request was made");
  return item;
}

interface Captured {
  url: string;
  headers: Record<string, string>;
  body: Record<string, unknown>;
}

function recorder(status = 202): {
  seen: Captured[];
  config: Parameters<typeof recordOutcomeNow>[1];
} {
  const seen: Captured[] = [];
  const fetchImpl = ((url: unknown, opts: unknown): Promise<Response> => {
    const init = opts as { headers: Record<string, string>; body: string };
    seen.push({
      url: String(url),
      headers: init.headers,
      body: JSON.parse(init.body) as Record<string, unknown>,
    });
    return Promise.resolve({ ok: status >= 200 && status < 300, status } as Response);
  }) as unknown as typeof fetch;
  return {
    seen,
    config: {
      ingestKey: "ingest-key-1",
      endpoint: "https://gw.valuemaxx.dev/",
      fetchImpl,
      now: () => new Date("2026-09-02T00:00:00.000Z"),
    },
  };
}

describe("recordOutcomeNow", () => {
  it("posts to the gateway outcome route with the key header", async () => {
    const { seen, config } = recorder();
    await recordOutcomeNow("order_fulfilled", config);
    expect(first(seen).url).toBe("https://gw.valuemaxx.dev/v1/outcome");
    expect(first(seen).headers["x-vmx-key"]).toBe("ingest-key-1");
  });

  it("states what happened, never how much to trust it", async () => {
    const { seen, config } = recorder();
    run("run_7", () => undefined);
    await recordOutcomeNow("order_fulfilled", config);
    expect(first(seen).body.binding).toBeUndefined();
    expect(first(seen).body.tier).toBeUndefined();
    expect(first(seen).body.signal_class).toBeUndefined();
  });

  it("takes the run id and entity keys from ambient scope", async () => {
    const { seen, config } = recorder();
    await run("run_7", { entityKeys: { alt_id: "alt_9" } }, async () => {
      await recordOutcomeNow("order_fulfilled", config);
    });
    expect(first(seen).body.run_id).toBe("run_7");
    expect(first(seen).body.entity).toEqual({ alt_id: "alt_9" });
  });

  it("omits run id and entity when no run is ambient", async () => {
    const { seen, config } = recorder();
    await recordOutcomeNow("order_fulfilled", config);
    expect(first(seen).body.run_id).toBeUndefined();
    expect(first(seen).body.entity).toBeUndefined();
  });

  it("carries the caller's identifier so a retry is idempotent", async () => {
    const { seen, config } = recorder();
    await recordOutcomeNow("order_fulfilled", config, { identifier: "order-42" });
    expect(first(seen).body.identifier).toBe("order-42");
  });

  it("rejects on a failed POST so the caller can decide", async () => {
    const { config } = recorder(500);
    await expect(recordOutcomeNow("order_fulfilled", config)).rejects.toThrow("500");
  });
});
