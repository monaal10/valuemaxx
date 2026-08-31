import { afterEach, describe, expect, it, vi } from "vitest";

import gateway from "../src/index.js";
import { configIdentity } from "../src/config.js";

const realFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = realFetch;
});

describe("outcome forwarding", () => {
  it("retries transient backend failures and preserves strict mode", async () => {
    const urls: string[] = [];
    let calls = 0;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      urls.push(String(input));
      calls += 1;
      return calls === 1
        ? Response.json({ error: "busy" }, { status: 503 })
        : Response.json({ accepted: true }, { status: 200 });
    }) as typeof fetch;

    const response = await gateway.fetch(
      new Request("https://gateway.test/v1/outcome?strict=true", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-vmx-key": "key",
        },
        body: JSON.stringify({ name: "form_turn_validated", run_id: "run-1" }),
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );

    expect(response.status).toBe(200);
    expect(calls).toBe(2);
    expect(urls).toEqual([
      "https://backend.test/outcome?strict=true",
      "https://backend.test/outcome?strict=true",
    ]);
  });
});

describe("proxy fail-open body handling", () => {
  it("forwards the DeepSeek route to api.deepseek.com with path and query intact", async () => {
    let forwardedUrl = "";
    globalThis.fetch = (async (request: Request) => {
      forwardedUrl = request.url;
      return new Response("ok", { status: 200 });
    }) as typeof fetch;

    const response = await gateway.fetch(
      new Request(
        "https://gateway.test/deepseek/v1/chat/completions?trace=one",
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ model: "deepseek-chat", messages: [] }),
        },
      ),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );

    expect(response.status).toBe(200);
    expect(forwardedUrl).toBe(
      "https://api.deepseek.com/v1/chat/completions?trace=one",
    );
  });

  it("reports DeepSeek cache and reasoning usage without fabricating a billed cost", async () => {
    let reported: { attributes?: Record<string, unknown> } = {};
    const pending: Promise<unknown>[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (input instanceof Request) {
        return Response.json({
          model: "deepseek-reasoner",
          usage: {
            prompt_tokens: 100,
            prompt_cache_hit_tokens: 70,
            prompt_cache_miss_tokens: 30,
            completion_tokens: 25,
            completion_tokens_details: { reasoning_tokens: 10 },
          },
        });
      }
      reported = JSON.parse(String(init?.body)) as typeof reported;
      return new Response("ok");
    }) as typeof fetch;

    await gateway.fetch(
      new Request("https://gateway.test/deepseek/chat/completions", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-vmx-key": "key",
        },
        body: JSON.stringify({ model: "deepseek-reasoner", messages: [] }),
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      {
        waitUntil: (promise: Promise<unknown>) => pending.push(promise),
      } as unknown as ExecutionContext,
    );
    await Promise.all(pending);

    expect(reported.attributes).toMatchObject({
      "gen_ai.system": "deepseek",
      "gen_ai.request.model": "deepseek-reasoner",
      // Standard GenAI input is the provider TOTAL; cache is its subset. The
      // backend derives the uncached 30-token remainder without double counting.
      "gen_ai.usage.input_tokens": 100,
      "ai_margin.usage.cache_read_tokens": 70,
      "gen_ai.usage.output_tokens": 25,
      "ai_margin.usage.reasoning_tokens": 10,
    });
    expect(reported.attributes?.["ai_margin.cost.usd"]).toBeUndefined();
    expect(reported.attributes?.["ai_margin.provenance"]).toBeUndefined();
  });

  it("captures replay content only when the host explicitly opts in", async () => {
    let reported: { attributes?: Record<string, unknown> } = {};
    const pending: Promise<unknown>[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (input instanceof Request) {
        return Response.json({
          model: "deepseek-chat",
          choices: [{ message: { role: "assistant", content: "validated reply" } }],
          usage: { prompt_tokens: 12, completion_tokens: 3 },
        });
      }
      reported = JSON.parse(String(init?.body)) as typeof reported;
      return new Response("ok");
    }) as typeof fetch;

    await gateway.fetch(
      new Request("https://gateway.test/deepseek/chat/completions", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-vmx-key": "key",
          "x-vmx-capture-content": "true",
        },
        body: JSON.stringify({
          model: "deepseek-chat",
          messages: [
            { role: "system", content: "You validate forms." },
            { role: "user", content: "hello" },
          ],
        }),
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: (promise: Promise<unknown>) => pending.push(promise) } as unknown as ExecutionContext,
    );
    await Promise.all(pending);

    expect(reported.attributes).toMatchObject({
      "ai.prompt": JSON.stringify({
        model: "deepseek-chat",
        messages: [
          { role: "system", content: "You validate forms." },
          { role: "user", content: "hello" },
        ],
      }),
      "ai.response.text": "validated reply",
    });
  });

  it("reconstructs streamed DeepSeek assistant text for replay", async () => {
    let reported: { attributes?: Record<string, unknown> } = {};
    const pending: Promise<unknown>[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (input instanceof Request) {
        return new Response(
          'data: {"choices":[{"delta":{"content":"hello "}}]}\n\n' +
            'data: {"choices":[{"delta":{"content":"world"}}],"usage":{"prompt_tokens":4,"completion_tokens":2}}\n\n' +
            "data: [DONE]\n\n",
          { headers: { "content-type": "text/event-stream" } },
        );
      }
      reported = JSON.parse(String(init?.body)) as typeof reported;
      return new Response("ok");
    }) as typeof fetch;

    const response = await gateway.fetch(
      new Request("https://gateway.test/deepseek/chat/completions", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-vmx-key": "key",
          "x-vmx-capture-content": "true",
        },
        body: JSON.stringify({
          model: "deepseek-chat",
          stream: true,
          stream_options: { include_usage: true },
          messages: [{ role: "user", content: "greet" }],
        }),
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: (promise: Promise<unknown>) => pending.push(promise) } as unknown as ExecutionContext,
    );
    await response.text();
    await Promise.all(pending);

    expect(reported.attributes?.["ai.response.text"]).toBe("hello world");
  });

  it("retries with the untouched original body after the capture path consumed it", async () => {
    const original = JSON.stringify({
      model: "gpt-5",
      messages: [{ role: "user", content: "keep me byte-for-byte" }],
    });
    const bodies: string[] = [];
    const fetchMock = vi.fn(async (request: Request) => {
      bodies.push(await request.text());
      if (bodies.length === 1) throw new Error("capture-path failure");
      return new Response("ok", { status: 200 });
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const response = await gateway.fetch(
      new Request("https://gateway.test/openai/v1/chat/completions", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: original,
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );

    expect(await response.text()).toBe("ok");
    expect(bodies).toEqual([original, original]);
  });

  it("keeps observe-only traffic byte-identical and strips the bypass header", async () => {
    const original = '{"messages":[], "model":"gpt-5"}';
    let forwarded: Request | undefined;
    globalThis.fetch = (async (request: Request) => {
      forwarded = request;
      return new Response("ok", { status: 200 });
    }) as typeof fetch;

    await gateway.fetch(
      new Request("https://gateway.test/openai/v1/chat/completions", {
        method: "POST",
        headers: { "content-type": "application/json", "x-vmx-bypass": "1" },
        body: original,
      }),
      {
        VALUEMAXX_BACKEND: "https://backend.test",
        VALUEMAXX_ENFORCEMENT_ENABLED: "true",
        VALUEMAXX_DEPLOYMENT_POLICY: "malformed",
      },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );

    expect(await forwarded?.text()).toBe(original);
    expect(forwarded?.headers.get("x-vmx-bypass")).toBeNull();
  });

  it("applies a source-matched call-site deployment when explicitly enabled", async () => {
    const original = JSON.stringify({ model: "gpt-5", messages: [] });
    const source = await configIdentity("openai", original);
    let forwardedBody = "";
    globalThis.fetch = (async (request: Request) => {
      forwardedBody = await request.text();
      return new Response("ok", { status: 200 });
    }) as typeof fetch;

    await gateway.fetch(
      new Request("https://gateway.test/openai/v1/chat/completions", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-vmx-call-site": "checkout.classify",
          "x-vmx-run-id": "run-1",
        },
        body: original,
      }),
      {
        VALUEMAXX_BACKEND: "https://backend.test",
        VALUEMAXX_ENFORCEMENT_ENABLED: "true",
        VALUEMAXX_DEPLOYMENT_POLICY: JSON.stringify({
          id: "dep-1",
          provider: "openai",
          callSiteId: "checkout.classify",
          sourceConfigId: source?.configId,
          rolloutPercent: 100,
          patch: { model: "gpt-5-mini", reasoningEffort: "low", maxTokens: 100 },
        }),
      },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );

    expect(JSON.parse(forwardedBody)).toMatchObject({
      model: "gpt-5-mini",
      reasoning_effort: "low",
      max_tokens: 100,
      messages: [],
    });
  });

  it("reports a failed response with no usage as a zero-token attempt", async () => {
    let reported: { attributes?: Record<string, unknown> } = {};
    const pending: Promise<unknown>[] = [];
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (input instanceof Request) {
        return new Response("rate limited", {
          status: 429,
          headers: { "content-type": "text/plain" },
        });
      }
      reported = JSON.parse(String(init?.body)) as typeof reported;
      return new Response("ok");
    }) as typeof fetch;

    const response = await gateway.fetch(
      new Request("https://gateway.test/openai/v1/chat/completions", {
        method: "POST",
        headers: { "content-type": "application/json", "x-vmx-key": "key" },
        body: JSON.stringify({ model: "gpt-5", messages: [] }),
      }),
      { VALUEMAXX_BACKEND: "https://backend.test" },
      { waitUntil: (promise: Promise<unknown>) => pending.push(promise) } as unknown as ExecutionContext,
    );
    await Promise.all(pending);

    expect(response.status).toBe(429);
    expect(reported.attributes).toMatchObject({
      "ai_margin.http_status": 429,
      "gen_ai.usage.input_tokens": 0,
      "gen_ai.usage.output_tokens": 0,
      "ai_margin.partial_recovered": true,
    });
  });
});

// The shape vibechk's promptfoo suites actually produce: one Anthropic call for the
// prompt under test and one for the pinned llm-rubric grader, both through the same
// SDK and so the same base URL. Drives the whole worker, not just config.ts.
describe("an eval arm addressed by URL", () => {
  const EXPERIMENT_POLICY = JSON.stringify({
    experimentId: "exp_1",
    jobToken: "jt_a1b2",
    provider: "anthropic",
    callSiteId: "cs_filter_content",
    sourceModel: "claude-opus-4-6",
    arms: [
      { variant: "incumbent", patch: {} },
      { variant: "candidate", patch: { model: "claude-haiku-4-5-20251001" } },
    ],
  });

  async function forward(variant: string, model: string) {
    let forwardedUrl = "";
    let forwardedBody = "";
    globalThis.fetch = (async (request: Request) => {
      forwardedUrl = request.url;
      forwardedBody = await request.text();
      return Response.json({ content: [{ type: "text", text: "ok" }] }, { status: 200 });
    }) as typeof fetch;

    const response = await gateway.fetch(
      new Request(`https://gateway.test/x/jt_a1b2/${variant}/anthropic/v1/messages`, {
        method: "POST",
        headers: { "content-type": "application/json", "x-api-key": "customer-key" },
        body: JSON.stringify({
          model,
          max_tokens: 256,
          messages: [{ role: "user", content: "filter this" }],
        }),
      }),
      {
        VALUEMAXX_BACKEND: "https://backend.test",
        VALUEMAXX_ENFORCEMENT_ENABLED: "true",
        VALUEMAXX_EXPERIMENT_POLICY: EXPERIMENT_POLICY,
      },
      { waitUntil: () => undefined } as unknown as ExecutionContext,
    );
    return { response, forwardedUrl, body: JSON.parse(forwardedBody) as { model: string } };
  }

  it("strips the arm segment and still reaches the provider's real path", async () => {
    const { response, forwardedUrl } = await forward("candidate", "claude-opus-4-6");
    expect(response.status).toBe(200);
    expect(forwardedUrl).toBe("https://api.anthropic.com/v1/messages");
  });

  it("serves the candidate model to the prompt under test", async () => {
    const { body } = await forward("candidate", "claude-opus-4-6");
    expect(body.model).toBe("claude-haiku-4-5-20251001");
  });

  it("serves the incumbent arm the host's own model", async () => {
    const { body } = await forward("incumbent", "claude-opus-4-6");
    expect(body.model).toBe("claude-opus-4-6");
  });

  it("leaves the suite's rubric grader on its pinned model", async () => {
    const { body } = await forward("candidate", "claude-sonnet-4-6");
    expect(body.model).toBe("claude-sonnet-4-6");
  });
});
