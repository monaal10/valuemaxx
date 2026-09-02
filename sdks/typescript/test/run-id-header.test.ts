/**
 * The T1 header stamp — mirror of `packages/capture/.../instrument/header.py`.
 *
 * `run()` binds ambient scope, but a call PROXIED through the gateway carries its run id
 * in an HTTP header. Until this existed the host threaded that header by hand at every
 * call site, so `run()` did nothing on the gateway path — the path we recommend.
 */
import { describe, expect, it } from "vitest";

import { installRunIdHeader } from "../src/header.js";
import { run } from "../src/run.js";
import wire from "../src/run_id_wire.json" with { type: "json" };

const RUN_ID_HEADER = wire.run_id_header;

function client(): { seen: unknown[]; owner: Record<string, unknown> } {
  const seen: unknown[] = [];
  const owner: Record<string, unknown> = {
    request(options: unknown): string {
      seen.push(options);
      return "ok";
    },
  };
  return { seen, owner };
}

describe("run id header stamp (T1)", () => {
  it("stamps the active run id onto the gateway header", () => {
    const { seen, owner } = client();
    installRunIdHeader([{ owner, method: "request" }]);
    run("run_abc", () => {
      (owner.request as (o: unknown) => string)({ url: "https://gw/openai/v1" });
    });
    const sent = seen[0] as { headers: Record<string, string> };
    expect(sent.headers[RUN_ID_HEADER]).toBe("run_abc");
  });

  it("no ambient run leaves the call untouched", () => {
    const { seen, owner } = client();
    installRunIdHeader([{ owner, method: "request" }]);
    (owner.request as (o: unknown) => string)({ url: "https://gw/openai/v1" });
    expect(seen[0]).toEqual({ url: "https://gw/openai/v1" });
  });

  it("existing headers survive and the caller's object is not mutated", () => {
    const { seen, owner } = client();
    installRunIdHeader([{ owner, method: "request" }]);
    const callerHeaders = { authorization: "Bearer sk-host" };
    run("run_xyz", () => {
      (owner.request as (o: unknown) => string)({ url: "https://gw/v1", headers: callerHeaders });
    });
    const sent = seen[0] as { headers: Record<string, string> };
    expect(sent.headers.authorization).toBe("Bearer sk-host");
    expect(sent.headers[RUN_ID_HEADER]).toBe("run_xyz");
    expect(callerHeaders).toEqual({ authorization: "Bearer sk-host" });
  });

  it("a host-supplied run id header wins", () => {
    const { seen, owner } = client();
    installRunIdHeader([{ owner, method: "request" }]);
    run("run_ambient", () => {
      (owner.request as (o: unknown) => string)({
        headers: { [RUN_ID_HEADER]: "run_explicit" },
      });
    });
    const sent = seen[0] as { headers: Record<string, string> };
    expect(sent.headers[RUN_ID_HEADER]).toBe("run_explicit");
  });

  it("an unresolvable target is reported, never silent", () => {
    const report = installRunIdHeader([{ owner: {}, method: "nope" }]);
    expect(report.unresolved.length).toBe(1);
    expect(report.installed.length).toBe(0);
  });
});
