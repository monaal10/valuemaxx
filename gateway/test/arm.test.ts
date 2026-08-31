import { describe, expect, it } from "vitest";

import { readArmAddress } from "../src/arm.js";
import { prepareRequestBody } from "../src/config.js";

describe("arm addressing", () => {
  it("reads the job token and variant, and hands back the provider path", () => {
    expect(readArmAddress("/x/jt_a1b2/candidate/openai/v1/chat/completions")).toEqual({
      jobToken: "jt_a1b2",
      variant: "candidate",
      rest: "/openai/v1/chat/completions",
    });
  });

  it("leaves ordinary provider traffic alone", () => {
    expect(readArmAddress("/openai/v1/chat/completions")).toBeUndefined();
    expect(readArmAddress("/healthz")).toBeUndefined();
  });

  // The arm segment is an address AND an authorization, so a malformed one must not
  // fall through to a plain proxy that would serve the request unmeasured.
  it("refuses a truncated or empty arm address", () => {
    for (const path of ["/x", "/x/", "/x/jt", "/x/jt/candidate", "/x/jt/candidate/", "/x//candidate/openai"]) {
      expect(readArmAddress(path)).toBeUndefined();
    }
  });

  it("refuses a token or variant that is not a plain identifier", () => {
    for (const path of [
      "/x/../../etc/openai/v1",
      "/x/jt/..%2fadmin/openai/v1",
      "/x/jt tok/candidate/openai/v1",
      "/x/jt/cand.idate/openai/v1",
    ]) {
      expect(readArmAddress(path)).toBeUndefined();
    }
  });
});

describe("an arm addressed by job token", () => {
  const body = JSON.stringify({
    model: "gpt-5",
    messages: [{ role: "user", content: "hello" }],
  });
  const policyRaw = JSON.stringify({
    experimentId: "exp_1",
    jobToken: "jt_a1b2",
    provider: "openai",
    callSiteId: "cs_1",
    arms: [
      { variant: "incumbent", patch: {} },
      { variant: "candidate", patch: { model: "gpt-5-mini" } },
    ],
  });
  const base = {
    provider: "openai" as const,
    originalBody: body,
    runId: "run_1",
    bypass: false,
    enforcementEnabled: true,
    policyRaw: undefined,
    experimentPolicyRaw: policyRaw as string | undefined,
  };

  // An eval harness sets no x-vmx-call-site header - it is running the customer's own
  // code, untouched. The token carries the scope instead, which is the point of it.
  it("needs no call-site header, because the token is the scope", async () => {
    const prepared = await prepareRequestBody({
      ...base,
      callSiteId: undefined,
      jobToken: "jt_a1b2",
      variant: "candidate",
    });
    expect(JSON.parse(prepared.body ?? "{}").model).toBe("gpt-5-mini");
    expect(prepared.arm).toEqual({ variant: "candidate", applied: true });
  });

  it("ignores a token the policy does not name", async () => {
    const prepared = await prepareRequestBody({
      ...base,
      callSiteId: undefined,
      jobToken: "jt_wrong",
      variant: "candidate",
    });
    expect(prepared.body).toBe(body);
    expect(prepared.arm).toBeUndefined();
  });

  // Otherwise anyone who learns an experiment id could serve themselves an arm.
  it("does not accept an experiment id in place of the token", async () => {
    const prepared = await prepareRequestBody({
      ...base,
      callSiteId: "cs_1",
      experiment: "exp_1",
      variant: "candidate",
    });
    expect(prepared.body).toBe(body);
    expect(prepared.arm).toBeUndefined();
  });
});

// A harness makes calls that are NOT the call site under test: promptfoo's own
// llm-rubric grader runs through the same SDK, the same env var and so the same
// gateway. Patching those would swap the JUDGE rather than the thing being judged,
// and the run would look perfectly healthy while measuring nothing.
describe("an arm only touches the model it replaces", () => {
  const policyRaw = JSON.stringify({
    experimentId: "exp_1",
    jobToken: "jt_a1b2",
    provider: "anthropic",
    callSiteId: "cs_1",
    sourceModel: "claude-opus-4-6",
    arms: [
      { variant: "incumbent", patch: {} },
      { variant: "candidate", patch: { model: "claude-haiku-4-5-20251001" } },
    ],
  });
  const base = {
    provider: "anthropic" as const,
    runId: "run_1",
    callSiteId: undefined,
    bypass: false,
    enforcementEnabled: true,
    policyRaw: undefined,
    jobToken: "jt_a1b2",
    variant: "candidate" as string | undefined,
    experimentPolicyRaw: policyRaw as string | undefined,
  };
  const body = (model: string) =>
    JSON.stringify({ model, max_tokens: 100, messages: [{ role: "user", content: "hi" }] });

  it("patches the model under test", async () => {
    const prepared = await prepareRequestBody({ ...base, originalBody: body("claude-opus-4-6") });
    expect(JSON.parse(prepared.body ?? "{}").model).toBe("claude-haiku-4-5-20251001");
    expect(prepared.arm).toEqual({ variant: "candidate", applied: true });
  });

  it("leaves the suite's own grader alone, and does not count it as an arm", async () => {
    const grader = body("claude-sonnet-4-6");
    const prepared = await prepareRequestBody({ ...base, originalBody: grader });
    expect(prepared.body).toBe(grader);
    expect(prepared.arm).toBeUndefined();
  });
});
