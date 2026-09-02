/**
 * resolveConfig endpoint normalization — the OTLP collector lives at `/v1/traces`.
 *
 * The backend's OTLP/HTTP collector is mounted at `POST /v1/traces`. Following the
 * OTel convention for `OTEL_EXPORTER_OTLP_ENDPOINT`, a *base* endpoint (no path, or
 * just `/`) gets `/v1/traces` appended, so a user who writes
 * `endpoint: "http://127.0.0.1:8000"` reaches the collector — not the root (404).
 * An endpoint that already carries a path (e.g. ends in `/v1/traces`, or a custom
 * gateway path) is used verbatim, so a deliberate full URL is never mangled.
 */

import { describe, expect, it } from "vitest";

import { resolveConfig } from "../src/config.js";

const BASE = { tenantId: "t", ingestKey: "ik" } as const;

describe("resolveConfig endpoint", () => {
  it("keeps the gateway base URL verbatim", () => {
    // It used to append `/v1/traces` for the OTLP exporter. Capture moved to the
    // gateway, so the endpoint is now the base URL the host already points its
    // provider calls at — appending anything would send every outcome POST to
    // `<base>/v1/traces/v1/outcome`.
    expect(resolveConfig({ ...BASE, endpoint: "http://127.0.0.1:8000" }).endpoint).toBe(
      "http://127.0.0.1:8000",
    );
    expect(resolveConfig({ ...BASE, endpoint: "https://gw.valuemaxx.dev" }).endpoint).toBe(
      "https://gw.valuemaxx.dev",
    );
  });
});
