import { describe, expect, it } from "vitest";

import {
  applyBoundedPatch,
  configIdentity,
  isInRollout,
  parseDeploymentPolicy,
  parseExperimentPolicy,
  prepareRequestBody,
} from "../src/config.js";

describe("config identity", () => {
  it("includes DeepSeek thinking mode in parameter identity", async () => {
    const base = JSON.stringify({
      model: "deepseek-chat",
      messages: [{ role: "system", content: "Be concise" }],
      thinking: { type: "disabled" },
      max_tokens: 200,
    });
    const changed = JSON.stringify({
      model: "deepseek-chat",
      messages: [{ role: "system", content: "Be concise" }],
      thinking: { type: "enabled" },
      max_tokens: 200,
    });

    const a = await configIdentity("deepseek", base);
    const b = await configIdentity("deepseek", changed);
    expect(a?.systemHash).toBe(b?.systemHash);
    expect(a?.paramsHash).not.toBe(b?.paramsHash);
    expect(a?.configId).not.toBe(b?.configId);
  });

  it("is stable across JSON object key order while preserving array order", async () => {
    const first = JSON.stringify({
      model: "gpt-5",
      messages: [
        { role: "system", content: "Be concise" },
        { role: "user", content: "hello" },
      ],
      tools: [{ type: "function", function: { name: "lookup", strict: true } }],
      max_tokens: 200,
    });
    const second = JSON.stringify({
      max_tokens: 200,
      tools: [{ function: { strict: true, name: "lookup" }, type: "function" }],
      messages: [
        { content: "Be concise", role: "system" },
        { content: "different conversation", role: "user" },
      ],
      model: "gpt-5",
    });

    expect(await configIdentity("openai", first)).toEqual(
      await configIdentity("openai", second),
    );
  });

  it("keeps system, tools, and params as separately attributable hashes", async () => {
    const base = JSON.stringify({
      model: "claude-sonnet-4",
      system: "You are helpful",
      tools: [{ name: "lookup", input_schema: { type: "object" } }],
      max_tokens: 100,
    });
    const changed = JSON.stringify({
      model: "claude-haiku-4",
      system: "You are helpful",
      tools: [{ name: "lookup", input_schema: { type: "object" } }],
      max_tokens: 100,
    });

    const a = await configIdentity("anthropic", base);
    const b = await configIdentity("anthropic", changed);
    expect(a?.systemHash).toBe(b?.systemHash);
    expect(a?.toolsHash).toBe(b?.toolsHash);
    expect(a?.paramsHash).not.toBe(b?.paramsHash);
    expect(a?.configId).not.toBe(b?.configId);
  });

  it("attributes an embedded cache breakpoint to params, not prompt semantics", async () => {
    const first = JSON.stringify({
      model: "claude-sonnet-4",
      system: [{ type: "text", text: "Stable", cache_control: { type: "ephemeral" } }],
      tools: [{ name: "lookup", cache_control: { type: "ephemeral", ttl: "5m" } }],
      max_tokens: 100,
    });
    const second = JSON.stringify({
      model: "claude-sonnet-4",
      system: [{ type: "text", text: "Stable", cache_control: { type: "ephemeral", ttl: "1h" } }],
      tools: [{ name: "lookup" }],
      max_tokens: 100,
    });
    const a = await configIdentity("anthropic", first);
    const b = await configIdentity("anthropic", second);

    expect(a?.systemHash).toBe(b?.systemHash);
    expect(a?.toolsHash).toBe(b?.toolsHash);
    expect(a?.paramsHash).not.toBe(b?.paramsHash);
  });

  it("returns undefined for a non-object or malformed body", async () => {
    expect(await configIdentity("openai", "not-json")).toBeUndefined();
    expect(await configIdentity("openai", "[]")).toBeUndefined();
  });
});

describe("bounded provider mutation", () => {
  it("uses DeepSeek's OpenAI-compatible request parameters", () => {
    const mutated = applyBoundedPatch(
      "deepseek",
      JSON.stringify({
        model: "deepseek-chat",
        messages: [{ role: "user", content: "hello" }],
        thinking: { type: "enabled" },
        max_tokens: 500,
      }),
      { model: "deepseek-reasoner", reasoningEffort: "high", maxTokens: 120 },
    );

    expect(JSON.parse(mutated ?? "null")).toEqual({
      model: "deepseek-reasoner",
      messages: [{ role: "user", content: "hello" }],
      thinking: { type: "enabled" },
      reasoning_effort: "high",
      max_tokens: 120,
    });
  });

  it("changes only OpenAI model, reasoning effort, and token cap", () => {
    const original = JSON.stringify({
      model: "gpt-5",
      messages: [{ role: "user", content: "hello" }],
      tools: [{ type: "function", function: { name: "lookup" } }],
      temperature: 0.2,
      max_completion_tokens: 500,
    });
    const mutated = applyBoundedPatch("openai", original, {
      model: "gpt-5-mini",
      reasoningEffort: "low",
      maxTokens: 120,
    });
    const parsed = JSON.parse(mutated ?? "null") as Record<string, unknown>;

    expect(parsed).toMatchObject({
      model: "gpt-5-mini",
      reasoning_effort: "low",
      max_completion_tokens: 120,
      temperature: 0.2,
    });
    expect(parsed.messages).toEqual([{ role: "user", content: "hello" }]);
    expect(parsed.tools).toEqual([{ type: "function", function: { name: "lookup" } }]);
  });

  it("uses Anthropic and Gemini native parameter shapes", () => {
    const anthropic = applyBoundedPatch(
      "anthropic",
      JSON.stringify({ model: "claude-a", max_tokens: 500, messages: [] }),
      { model: "claude-b", reasoningEffort: "low", maxTokens: 100 },
    );
    expect(JSON.parse(anthropic ?? "null")).toMatchObject({
      model: "claude-b",
      max_tokens: 100,
      output_config: { effort: "low" },
    });

    const gemini = applyBoundedPatch(
      "gemini",
      JSON.stringify({ contents: [], generationConfig: { temperature: 0.3 } }),
      { reasoningEffort: "low", maxTokens: 80 },
    );
    expect(JSON.parse(gemini ?? "null")).toMatchObject({
      generationConfig: {
        temperature: 0.3,
        maxOutputTokens: 80,
        thinkingConfig: { thinkingLevel: "low" },
      },
    });
  });

  it("fails open for malformed input or an invalid patch", () => {
    expect(applyBoundedPatch("openai", "not-json", { model: "x" })).toBeUndefined();
    expect(
      applyBoundedPatch("openai", JSON.stringify({ model: "x" }), { maxTokens: 0 }),
    ).toBeUndefined();
    expect(
      applyBoundedPatch("gemini", JSON.stringify({ contents: [] }), { model: "gemini-x" }),
    ).toBeUndefined();
  });
});

describe("rollout and policy", () => {
  it("makes deterministic and monotonic 1/5/25/100 assignments", async () => {
    for (let i = 0; i < 300; i++) {
      const run = `run-${i}`;
      const at1 = await isInRollout("dep-1", run, 1);
      const at5 = await isInRollout("dep-1", run, 5);
      const at25 = await isInRollout("dep-1", run, 25);
      const at100 = await isInRollout("dep-1", run, 100);
      expect(at1 && !at5).toBe(false);
      expect(at5 && !at25).toBe(false);
      expect(at100).toBe(true);
      expect(await isInRollout("dep-1", run, 25)).toBe(at25);
    }
  });

  it("accepts only bounded, source-matched deployment policies", () => {
    expect(
      parseDeploymentPolicy(
        JSON.stringify({
          id: "dep-deepseek",
          provider: "deepseek",
          callSiteId: "form-agent.reply",
          sourceConfigId: "source",
          rolloutPercent: 5,
          patch: { model: "deepseek-reasoner", reasoningEffort: "high" },
        }),
      ),
    ).toMatchObject({ provider: "deepseek" });

    expect(
      parseDeploymentPolicy(
        JSON.stringify({
          id: "dep-1",
          provider: "openai",
          callSiteId: "checkout.classify",
          sourceConfigId: "source",
          rolloutPercent: 5,
          patch: { model: "gpt-5-mini", maxTokens: 100 },
        }),
      ),
    ).toEqual({
      id: "dep-1",
      provider: "openai",
      callSiteId: "checkout.classify",
      sourceConfigId: "source",
      rolloutPercent: 5,
      patch: { model: "gpt-5-mini", maxTokens: 100 },
    });
    expect(
      parseDeploymentPolicy(
        JSON.stringify({
          id: "dep-1",
          provider: "openai",
          callSiteId: "checkout.classify",
          sourceConfigId: "source",
          rolloutPercent: 10,
          patch: { temperature: 1 },
        }),
      ),
    ).toBeUndefined();
  });

  it("is observe-only unless enabled, source-matched, enrolled, and not bypassed", async () => {
    const original = JSON.stringify({ model: "gpt-5", messages: [] });
    const source = await configIdentity("openai", original);
    const policyRaw = JSON.stringify({
      id: "dep-1",
      provider: "openai",
      callSiteId: "checkout.classify",
      sourceConfigId: source?.configId,
      rolloutPercent: 100,
      patch: { model: "gpt-5-mini" },
    });
    const base = {
      provider: "openai" as const,
      originalBody: original,
      runId: "run-1",
      callSiteId: "checkout.classify",
      policyRaw,
    };

    expect((await prepareRequestBody({ ...base, bypass: false, enforcementEnabled: false })).body)
      .toBe(original);
    expect((await prepareRequestBody({ ...base, bypass: true, enforcementEnabled: true })).body)
      .toBe(original);
    expect(
      (await prepareRequestBody({
        ...base,
        callSiteId: "other",
        bypass: false,
        enforcementEnabled: true,
      })).body,
    ).toBe(original);
    const applied = await prepareRequestBody({
      ...base,
      bypass: false,
      enforcementEnabled: true,
    });
    expect(JSON.parse(applied.body ?? "null")).toMatchObject({ model: "gpt-5-mini" });
    expect(applied.deploymentId).toBe("dep-1");
    expect(applied.identity?.configId).not.toBe(source?.configId);
  });
});

describe("experiment arms", () => {
  const body = JSON.stringify({
    model: "gpt-5",
    messages: [{ role: "user", content: "hello" }],
    max_tokens: 200,
  });
  const policyRaw = JSON.stringify({
    experimentId: "exp_1",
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
    callSiteId: "cs_1",
    bypass: false,
    enforcementEnabled: true,
    policyRaw: undefined,
    experiment: "exp_1" as string | undefined,
    variant: "candidate" as string | undefined,
    experimentPolicyRaw: policyRaw as string | undefined,
  };

  it("serves the candidate arm's patch to a request that stamped the arm", async () => {
    const prepared = await prepareRequestBody(base);
    expect(JSON.parse(prepared.body ?? "{}").model).toBe("gpt-5-mini");
    expect(prepared.arm).toEqual({ variant: "candidate", applied: true });
  });

  it("serves the incumbent arm unchanged but still reports it as served", async () => {
    const prepared = await prepareRequestBody({ ...base, variant: "incumbent" });
    expect(prepared.body).toBe(body);
    expect(prepared.arm).toEqual({ variant: "incumbent", applied: true });
  });

  // The whole safety story for this path: an arm applies ONLY because the caller
  // stamped the header itself. Production traffic that never opted in is untouched,
  // which is why no source-config match is required here (unlike a rollout policy).
  it("never touches a request that did not stamp an experiment", async () => {
    const prepared = await prepareRequestBody({
      ...base,
      experiment: undefined,
      variant: undefined,
    });
    expect(prepared.body).toBe(body);
    expect(prepared.arm).toBeUndefined();
  });

  it("ignores an experiment, variant, provider or call site the policy does not name", async () => {
    for (const override of [
      { experiment: "exp_other" },
      { variant: "not_an_arm" },
      { callSiteId: "cs_other" },
      { provider: "anthropic" as const },
    ]) {
      const prepared = await prepareRequestBody({ ...base, ...override });
      expect(prepared.body).toBe(body);
      expect(prepared.arm).toBeUndefined();
    }
  });

  // If a candidate arm cannot be served, both arms are the incumbent and every
  // candidate looks at parity. That false positive is worse than no result, so an
  // unservable arm is reported rather than silently degraded.
  it("reports an unserved arm instead of silently serving the incumbent", async () => {
    const disabled = await prepareRequestBody({ ...base, enforcementEnabled: false });
    expect(disabled.body).toBe(body);
    expect(disabled.arm).toEqual({ variant: "candidate", applied: false });

    // Gemini selects its model in the URL, so a model patch is refused there.
    const unpatchable = await prepareRequestBody({
      ...base,
      provider: "gemini",
      experimentPolicyRaw: policyRaw.replace('"openai"', '"gemini"'),
    });
    expect(unpatchable.arm).toEqual({ variant: "candidate", applied: false });
  });

  it("lets bypass beat an experiment arm", async () => {
    const prepared = await prepareRequestBody({ ...base, bypass: true });
    expect(prepared.body).toBe(body);
    expect(prepared.arm).toBeUndefined();
  });

  // Stacking a rollout patch onto a measured arm means the arm we served is not the
  // arm we reported, so a matched arm takes the request out of rollout entirely.
  it("takes a request in an arm out of deployment rollout", async () => {
    const identity = await configIdentity("openai", body);
    const prepared = await prepareRequestBody({
      ...base,
      policyRaw: JSON.stringify({
        id: "dep_1",
        provider: "openai",
        callSiteId: "cs_1",
        sourceConfigId: identity?.configId,
        rolloutPercent: 100,
        patch: { model: "gpt-5-nano" },
      }),
    });
    expect(JSON.parse(prepared.body ?? "{}").model).toBe("gpt-5-mini");
    expect(prepared.deploymentId).toBeUndefined();
  });

  it("accepts only bounded arms with distinct variants", () => {
    expect(parseExperimentPolicy(policyRaw)?.arms).toHaveLength(2);
    expect(parseExperimentPolicy(undefined)).toBeUndefined();
    expect(parseExperimentPolicy("{")).toBeUndefined();
    for (const bad of [
      { experimentId: "", provider: "openai", callSiteId: "cs_1", arms: [{ variant: "a", patch: {} }] },
      { experimentId: "e", provider: "nope", callSiteId: "cs_1", arms: [{ variant: "a", patch: {} }] },
      { experimentId: "e", provider: "openai", callSiteId: "cs_1", arms: [] },
      // duplicate variant: which arm served is then unknowable
      { experimentId: "e", provider: "openai", callSiteId: "cs_1", arms: [{ variant: "a", patch: {} }, { variant: "a", patch: {} }] },
      // outside the three authorized levers
      { experimentId: "e", provider: "openai", callSiteId: "cs_1", arms: [{ variant: "a", patch: { temperature: 0.5 } }] },
      { experimentId: "e", provider: "openai", callSiteId: "cs_1", arms: [{ variant: "a", patch: { maxTokens: -1 } }] },
    ]) {
      expect(parseExperimentPolicy(JSON.stringify(bad))).toBeUndefined();
    }
  });
});
