/* What we hand someone to actually wire this up.
 *
 * Three ways in, because the population splits three ways: people who write
 * Python, people who write TypeScript, and — increasingly the largest group —
 * people who will paste a prompt into Claude Code or Cursor and let it do the
 * work.
 *
 * The agent prompt is SELF-CONTAINED on purpose. The repo's own onboarding skill
 * tells an agent to read `llms.txt` and `docs/onboarding/SKILL.md`, which is
 * correct for someone who cloned the repo and useless for a customer who never
 * will. Everything the agent needs is in the text, including the caveats that
 * silently produce wrong numbers when missed. */

export function pythonSnippet(gateway: string, key: string): string {
  return `client = OpenAI(
    base_url="${gateway}/openai/v1",
    default_headers={
        "x-vmx-key": "${key}",
        "x-vmx-run-id": order_id,      # YOUR durable id for this unit of work
        "x-vmx-agent": "support-bot",
    },
)

# When the business fact becomes true:
requests.post(
    "${gateway}/v1/outcome",
    headers={"x-vmx-key": "${key}"},
    json={"name": "ticket_resolved", "run_id": order_id},
    timeout=5,
)`;
}

export function typescriptSnippet(gateway: string, key: string): string {
  return `const client = new OpenAI({
  baseURL: "${gateway}/openai/v1",
  defaultHeaders: {
    "x-vmx-key": "${key}",
    "x-vmx-run-id": orderId,        // YOUR durable id for this unit of work
    "x-vmx-agent": "support-bot",
  },
});

// When the business fact becomes true:
await fetch("${gateway}/v1/outcome", {
  method: "POST",
  headers: { "content-type": "application/json", "x-vmx-key": "${key}" },
  body: JSON.stringify({ name: "ticket_resolved", run_id: orderId }),
});`;
}

export function agentPrompt(gateway: string, key: string): string {
  return `Integrate valuemaxx into this codebase so I can see what each AI agent run
costs and what it earns, per business outcome.

Everything you need is below — do not look for a valuemaxx package, SDK or config
file in this repo. The integration is a base-URL swap plus headers, and one HTTP
call where a business outcome becomes true.

## 0. Work on a new branch

Create one before you touch a file, and do not commit to it — I want to read the
diff before anything lands.

## 1. Ask me first, before editing anything

Two questions, and wait for both answers:

- What is one "unit of work" here — the thing I want a cost *per*? And which
  durable id of mine identifies it? Nothing in the code answers this, and getting
  it wrong quietly distorts every number.
- Which business outcomes do I actually want to optimise for? Scan the repo first
  and come back with the candidates you found and where each becomes true, so I am
  choosing from real options rather than inventing a list.

## 2. Capture: swap the base URL

Point my LLM client at the gateway and add three headers. My provider key keeps
working exactly as it does now — it passes through untouched.

    base URL:  ${gateway}/openai/v1
               (also /anthropic, /gemini, /deepseek, /openrouter)

    x-vmx-key:     ${key}
    x-vmx-run-id:  <my durable id for the unit of work — NOT a fresh uuid>
    x-vmx-agent:   <which agent this is>

Optional but useful: x-vmx-call-site: <a stable name for this prompt/agent>, which
is the unit optimization is organised around.

## 3. Outcomes: one HTTP call where the fact becomes true

Find where a business outcome actually becomes true in my code — a status flip, an
ORM save, a Stripe or CRM call, a webhook handler. Show me the candidates and wait
for me to confirm which are real, then wire:

    POST ${gateway}/v1/outcome
    x-vmx-key: ${key}
    { "name": "ticket_resolved", "run_id": <the same durable id>, "identifier": <event id> }

Wrap it: recording an outcome must never break a working feature. Give it a timeout
and swallow its failure.

## 4. Tell me explicitly if any of these apply

Each one silently produces wrong numbers if it is missed:

- **I stream from OpenAI.** Then set stream_options={"include_usage": true} on those
  calls. OpenAI omits usage from a stream unless asked, so those calls capture zero
  tokens. Do not add it silently — tell me, because it changes the request.
- **The same work is known by different ids at different stages** (an anonymous
  session that becomes a known lead). Then I need POST ${gateway}/v1/alias.
- **An outcome can land more than 35 days after the work.** Then omit occurred_at
  and it is stamped at ingest.
- **My provider cannot be proxied** (Bedrock or Vertex, which are request-signed).
  Then say so — that path needs an in-process SDK instead, not this.

## 5. Show me the diff

On the branch, uncommitted. Tell me what changed and why. If my repo has a
pre-commit gate, do not bypass it — tell me instead.`;
}
