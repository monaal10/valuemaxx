/* What we hand someone to actually wire this up.
 *
 * Three ways in, because the population splits three ways: people who write
 * Python, people who write TypeScript, and — increasingly the largest group —
 * people who will paste a prompt into Claude Code or Cursor and let it do the
 * work.
 *
 * The agent prompt is SELF-CONTAINED, and it is a CONVERSATION rather than a
 * task. The repo's own onboarding skill tells an agent to read `llms.txt` and
 * `SKILL.md`, which is correct for someone who cloned the repo and useless for a
 * customer who never will. And an agent that scans and implements in one pass has
 * decided, on the user's behalf, the two things only the user knows: what a unit
 * of work is, and which outcomes are worth money. So the prompt gates twice and
 * makes the agent present options rather than ask open questions.
 */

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
costs and what business outcome it earned.

Everything you need is in this message — there is no valuemaxx package, SDK or
config file to find in my repo. The whole integration is a base-URL swap plus
headers, and one HTTP call where a business outcome becomes true.

**Work through this WITH me, not at me.** There are two points below where you stop
and wait for my answer. Do not scan-then-implement in one pass: what a "unit of
work" is, and which outcomes are worth money, are things only I know, and getting
either wrong quietly distorts every number I will later trust. If I have not
answered, you are not unblocked.

Present findings as OPTIONS I can pick from — numbered, each with the file and line
you found it in. Never ask me an open question you could have answered by reading
my code first.

---

## Step 1 — Scan, then STOP and ask

Read the repo. Work out:

- Every place an LLM is called, and which agent or workflow each belongs to.
- Every durable id in scope there — ids that mean something to my business, not
  framework request ids.
- Every place a business fact becomes TRUE: a status flip, an ORM save, a payment,
  CRM or calendar call, a webhook handler, a job dispatch.

Then come back with something shaped like this and WAIT:

    I found N places you spend on models: <list with paths>.

    What do you want a cost PER? Candidates:
      1. <thing> - id \`<idName>\` (<path>:<line>), used in <n> places
      2. <thing> - id \`<idName>\` (<path>:<line>)

    Which of these are outcomes worth money to you?
      1. <outcome> - becomes true at <path>:<line>
      2. <outcome> - becomes true at <path>:<line>

    Pick one unit and any number of outcomes, or tell me I have missed the real one.

Two things to get right in that list. The id I want a cost per is often NOT the id
at the call site — a form, a customer, a job opening each span many sessions, so
name the durable thing even where the code only has the session in hand. And say
which outcomes can bind to work deterministically versus which will only ever be a
guess, because that changes what I am allowed to trust.

## Step 2 — Propose the exact edits, then STOP again

Once I have answered, come back with the precise change list and WAIT:

    Capture - <path>:<line>: point the client's base URL at the gateway and add the
    headers. <one line on why this file>.

    Outcome "<name>" - <path>:<line>: add the POST here, because that is the line
    where <the fact> becomes true.

    Things I need to flag: <whichever of step 4 actually apply>.

Do not write a file until I say yes to this list.

## Step 3 — Only now, write it

Create a new branch first. Do not commit — I want to read the diff. If my repo has
a pre-commit gate, do not bypass it; tell me if it fails.

**Capture.** Point my LLM client at the gateway and add three headers. My provider
key keeps working exactly as it does now — it passes through untouched.

    base URL:  ${gateway}/openai/v1
               (also /anthropic, /gemini, /deepseek, /openrouter)

    x-vmx-key:     ${key}
    x-vmx-run-id:  <my durable id for the unit of work - NOT a fresh uuid>
    x-vmx-agent:   <which agent this is>

Two optional headers worth setting now:

    x-vmx-call-site:      <a stable name for this prompt/agent>
    x-vmx-entity-<name>:  <a durable id the unit is ABOUT>

The entity headers are how I later ask "what does one <form / customer / job>
cost", across many sessions. If step 1 turned up a durable thing above the session,
send it — it costs nothing now and cannot be backfilled.

**Outcomes.** At the line I confirmed:

    POST ${gateway}/v1/outcome
    x-vmx-key: ${key}
    { "name": "<outcome>", "run_id": <the same durable id>,
      "identifier": <a stable event id>, "entity": { "<name>": <id> } }

Wrap it: recording an outcome must never break a working feature. Give it a timeout
and swallow its failure. Make \`identifier\` stable per unit, so a retry cannot count
the same outcome twice and inflate the denominator every number divides by.

## Step 4 — Flag these in step 2, not later

Each silently produces wrong numbers when missed:

- **I stream from OpenAI.** Set \`stream_options={"include_usage": true}\` on those
  calls, and tell me rather than doing it silently — it changes the request.
- **The same work is known by different ids at different stages** (an anonymous
  session that becomes a known lead). I need \`POST ${gateway}/v1/alias\`.
- **An outcome can land more than 35 days after the work.** Omit \`occurred_at\`.
- **A provider here cannot be proxied** (Bedrock, Vertex — they sign requests).
  Say so; that one needs an in-process SDK instead.
- **Something already sits in front of my models** (an AI gateway, LiteLLM, an
  egress proxy). Say so before changing anything — only one thing can own the base
  URL, and I need to choose which.

## Step 5 — Show me the diff

On the branch, uncommitted. Tell me what changed, why, and what you did NOT do. Do
not change how my app behaves, do not echo any secrets, and never label a fuzzy
match as high-confidence.`;
}
