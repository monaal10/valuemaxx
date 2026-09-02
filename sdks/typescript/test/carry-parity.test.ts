/**
 * The TypeScript producers must emit byte-identical output to the Python ones.
 *
 * `baggage-parity.test.ts` pinned T2 this way; T1, T3 and the outcome body were asserted
 * by inspection only, which is the weakest link in "both SDKs do the exact same thing" —
 * each is a place the two could diverge silently with nothing failing.
 *
 * The golden is generated from the REAL Python producers by
 * `tests/wire_contract/generate_carry_parity_golden.py`. These tests drive the identical
 * vectors through the REAL TypeScript producers and diff. If one fails, one of the two
 * languages changed an encoding — fix the producer, never the golden.
 */
import { describe, expect, it } from "vitest";

import { installRunIdHeader } from "../src/header.js";
import { installRunIdInjection } from "../src/injection.js";
import { recordOutcomeNow } from "../src/outcomes.js";
import { run } from "../src/run.js";
import golden from "./carry_parity_golden.json" with { type: "json" };

type Received = Record<string, unknown>;

/** Wrap a fresh probe and drive one vector through it, with or without an active run. */
function drive(
  install: (owner: Record<string, unknown>) => void,
  runId: string | null,
  kwargs: Received,
): Received {
  let seen: Received = {};
  const owner: Record<string, unknown> = {
    call(options: Received): void {
      seen = options;
    },
  };
  install(owner);
  const invoke = (): void => {
    (owner.call as (o: Received) => void)(kwargs);
  };
  if (runId === null) invoke();
  else run(runId, invoke);
  return seen;
}

describe("T1 header parity with Python", () => {
  const cases: ReadonlyArray<[string, string | null, Received]> = [
    ["no_headers", "run-1", { url: "u" }],
    ["unrelated_headers", "run-2", { url: "u", headers: { authorization: "Bearer x" } }],
    ["host_supplied_wins", "run-3", { url: "u", headers: { "x-vmx-run-id": "explicit" } }],
    ["no_active_run", null, { url: "u", headers: { authorization: "Bearer x" } }],
  ];
  for (const [name, runId, kwargs] of cases) {
    it(`emits the Python encoding for ${name}`, () => {
      const got = drive(
        (owner) => {
          installRunIdHeader([{ owner, method: "call" }]);
        },
        runId,
        kwargs,
      );
      expect(got).toEqual(golden.t1_header[name as keyof typeof golden.t1_header]);
    });
  }
});

describe("T3 injection parity with Python", () => {
  const cases: ReadonlyArray<[string, string | null, string, Received]> = [
    ["fresh_metadata", "run-1", "metadata.atm_run_id", {}],
    ["existing_metadata", "run-2", "metadata.atm_run_id", { metadata: { order: "o1" } }],
    ["stale_replaced", "run-3", "metadata.atm_run_id", { metadata: { atm_run_id: "stale" } }],
    ["nested_path", "run-4", "a.b.c", {}],
    ["no_active_run", null, "metadata.atm_run_id", { metadata: { order: "o1" } }],
  ];
  for (const [name, runId, injectInto, kwargs] of cases) {
    it(`emits the Python encoding for ${name}`, () => {
      const got = drive(
        (owner) => {
          installRunIdInjection([{ owner, method: "call", injectInto }]);
        },
        runId,
        kwargs,
      );
      expect(got).toEqual(golden.t3_injection[name as keyof typeof golden.t3_injection]);
    });
  }
});

describe("outcome body parity with Python", () => {
  const cases: ReadonlyArray<
    [string, string | null, Record<string, string>, Record<string, string>]
  > = [
    ["minimal", null, {}, {}],
    ["with_run", "run-1", {}, {}],
    ["with_entity", "run-2", { alt_id: "alt_9" }, {}],
    ["with_value_and_identifier", "run-3", {}, { value: "129.00", identifier: "o-42" }],
    ["explicit_signal", "run-4", {}, { signal: "action_attempted" }],
  ];
  for (const [name, runId, entityKeys, outcome] of cases) {
    it(`builds the Python body for ${name}`, async () => {
      let captured: Received = {};
      const fetchImpl = ((url: unknown, opts: unknown): Promise<Response> => {
        const init = opts as { headers: Record<string, string>; body: string };
        captured = {
          url: String(url),
          headers: init.headers,
          body: JSON.parse(init.body) as Received,
        };
        return Promise.resolve({ ok: true, status: 202 } as Response);
      }) as unknown as typeof fetch;
      const config = {
        ingestKey: "ingest-key-1",
        endpoint: "https://gw.valuemaxx.dev",
        fetchImpl,
        now: () => new Date(golden.fixed_now),
      };
      const send = async (): Promise<void> => {
        await recordOutcomeNow("order_fulfilled", config, outcome);
      };
      if (runId === null) await send();
      else await run(runId, { entityKeys }, send);
      expect(captured).toEqual(golden.outcome_body[name as keyof typeof golden.outcome_body]);
    });
  }
});
