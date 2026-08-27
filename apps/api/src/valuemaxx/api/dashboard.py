"""The local dashboard — `valuemaxx view`'s destination.

A single self-contained HTML page served at ``GET /``. It is the "see your numbers"
surface: without it the backend is an API with no front door, and a user who wires
capture has no way to tell whether it worked short of curling a capability.

DESIGN CONSTRAINTS, each load-bearing:

* **No build step, no CDN, no framework.** The page is one string of HTML+CSS+JS with
  no external fetches. It ships inside the backend image, so it must not need npm at
  build time or network access at run time (a laptop on a plane, an air-gapped CI box,
  and a locked-down corporate network must all render it).
* **It calls the SAME public capability routes a user would.** No private query path,
  no bespoke aggregation endpoint. If the dashboard can show it, an API caller can get
  it — and the dashboard cannot drift from the API by construction.
* **It never invents a number.** Every figure it renders carries the honesty labels the
  capability returned (binding tier, confidence distribution, cost provenance). Where a
  value is absent it says so; a blank is never rendered as a zero, because "no data yet"
  and "zero spend" are different facts and conflating them is exactly the dishonesty the
  tier system exists to prevent.

The four panels answer the four questions a user actually has, in the order they have
them: *is capture even working* (health), *what am I spending* (cost), *what is it
earning* (cost-per-outcome), *what should I change* (eval recommendations).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypedDict

from fastapi.responses import HTMLResponse

if TYPE_CHECKING:
    from fastapi import FastAPI


class DashboardMetric(TypedDict):
    """A `run_metric` request body the dashboard issues (the public DSL shape)."""

    name: str
    numerator: str
    denominator: str
    filters: dict[str, str]
    group_by: list[str]


# The metric definitions the dashboard runs. These are ordinary `run_metric` bodies —
# the same DSL a user writes — chosen to answer the panel's question with the grammar's
# allowlisted tokens (see valuemaxx.metrics.grammar).
#
# The grammar REJECTS a `total_cost_usd` numerator over any denominator other than
# `verified_outcome_count` — there is no "cost per attempt" metric, deliberately, so a
# cost figure can never be divided by a count that includes advisory or retracted
# outcomes. The spend panels therefore ask for cost-per-outcome grouped by model/agent
# and render the cell's `numerator_value`, which IS the raw spend for that group; the
# ratio column stays honest because it uses the billing-grade denominator.
_SPEND_BY_MODEL: DashboardMetric = {
    "name": "spend_by_model",
    "numerator": "total_cost_usd",
    "denominator": "verified_outcome_count",
    "filters": {},
    "group_by": ["model"],
}
_SPEND_BY_AGENT: DashboardMetric = {
    "name": "spend_by_agent",
    "numerator": "total_cost_usd",
    "denominator": "verified_outcome_count",
    "filters": {},
    "group_by": ["agent_name"],
}
_OUTCOME_VOLUME: DashboardMetric = {
    "name": "outcome_volume",
    "numerator": "outcome_count",
    "denominator": "attempt_count",
    "filters": {},
    "group_by": ["outcome_name"],
}
_COST_PER_OUTCOME: DashboardMetric = {
    "name": "cost_per_outcome",
    "numerator": "total_cost_usd",
    "denominator": "verified_outcome_count",
    "filters": {},
    "group_by": ["outcome_name"],
}

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>valuemaxx</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: #ffffff; --fg: #16161a; --muted: #6b6b76; --line: #e4e4e9;
    --card: #fafafa; --accent: #2f6f4f; --warn: #8a6d1f; --bad: #8a3324;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #131316; --fg: #ececf0; --muted: #9a9aa4; --line: #2a2a31;
      --card: #1a1a1f; --accent: #7fc9a0; --warn: #d9b45e; --bad: #e08a76;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--fg);
    font: 15px/1.5 ui-sans-serif, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  header {
    padding: 20px 24px; border-bottom: 1px solid var(--line);
    display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap;
  }
  h1 { font-size: 17px; margin: 0; letter-spacing: -0.01em; }
  .sub { color: var(--muted); font-size: 13px; }
  main { padding: 24px; display: grid; gap: 20px; max-width: 1100px; }
  section {
    border: 1px solid var(--line); border-radius: 10px;
    background: var(--card); overflow: hidden;
  }
  h2 {
    font-size: 13px; margin: 0; padding: 12px 16px; font-weight: 600;
    border-bottom: 1px solid var(--line); letter-spacing: 0.02em;
  }
  .body { padding: 14px 16px; }
  table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  th, td { text-align: left; padding: 7px 16px; border-bottom: 1px solid var(--line); }
  th { color: var(--muted); font-weight: 500; font-size: 12px; }
  tr:last-child td { border-bottom: none; }
  td.num { text-align: right; }
  .empty { color: var(--muted); padding: 14px 16px; font-size: 14px; }
  .tag {
    display: inline-block; padding: 1px 7px; border-radius: 999px;
    font-size: 11px; border: 1px solid var(--line); color: var(--muted);
  }
  .tag.exact { color: var(--accent); border-color: currentColor; }
  .tag.deterministic { color: var(--accent); border-color: currentColor; }
  .tag.candidate { color: var(--warn); border-color: currentColor; }
  .tag.likely { color: var(--warn); border-color: currentColor; }
  .ok { color: var(--accent); }
  .warn { color: var(--warn); }
  .bad { color: var(--bad); }
  code { font: 12px/1.4 ui-monospace, SFMono-Regular, Menlo, monospace; }
  .note { color: var(--muted); font-size: 12.5px; padding: 10px 16px 14px; }
  .picker { display: flex; flex-wrap: wrap; gap: 10px; align-items: end; }
  .picker label { display: flex; flex-direction: column; gap: 4px; font-size: 12px;
    color: var(--muted); }
  .picker select, .picker input {
    padding: 6px 8px; border: 1px solid var(--line); border-radius: 6px;
    background: var(--bg); color: var(--fg); font: inherit; font-size: 13px;
  }
  .picker button {
    padding: 7px 14px; border: 1px solid var(--accent); border-radius: 6px;
    background: transparent; color: var(--accent); font: inherit; font-size: 13px;
    cursor: pointer;
  }
  .picker button:disabled { opacity: 0.5; cursor: default; }
  .optimizer {
    border-color: color-mix(in srgb, var(--accent) 42%, var(--line));
    background:
      radial-gradient(circle at 92% 0%, color-mix(in srgb, var(--accent) 10%, transparent),
        transparent 38%), var(--card);
  }
  .optimizer h2 { color: var(--accent); }
  .optimizer-intro { max-width: 720px; margin: 0 0 18px; }
  .steps { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .step {
    padding: 14px; border: 1px solid var(--line); border-radius: 9px;
    background: color-mix(in srgb, var(--bg) 86%, transparent);
  }
  .step-title { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
  .step-number {
    width: 22px; height: 22px; display: inline-grid; place-items: center;
    border-radius: 50%; color: var(--accent); border: 1px solid currentColor;
    font: 600 11px/1 ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .step-title b { font-size: 13px; }
  .field { display: flex; flex-direction: column; gap: 5px; color: var(--muted);
    font-size: 12px; }
  .field input, .field select {
    width: 100%; padding: 8px 9px; border: 1px solid var(--line); border-radius: 7px;
    background: var(--bg); color: var(--fg); font: inherit; font-size: 13px;
  }
  .inline-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .provider-list { display: grid; gap: 7px; }
  .provider-card {
    display: grid; grid-template-columns: auto 88px 1fr; align-items: center; gap: 8px;
    color: var(--muted); font-size: 12px;
  }
  .provider-card b { color: var(--fg); font-size: 12px; }
  .provider-card input[type="text"] {
    min-width: 0; padding: 6px 7px; border: 1px solid var(--line); border-radius: 6px;
    background: var(--bg); color: var(--fg); font: 12px ui-monospace, SFMono-Regular,
      Menlo, monospace;
  }
  .run-row { display: flex; justify-content: space-between; gap: 14px;
    align-items: center; margin-top: 14px; }
  .primary {
    padding: 9px 16px; border: 1px solid var(--accent); border-radius: 7px;
    background: var(--accent); color: var(--bg); font: 600 13px/1.2 inherit;
    cursor: pointer; white-space: nowrap;
  }
  .primary:disabled { opacity: .55; cursor: default; }
  .result-card { margin-top: 14px; border: 1px solid var(--line); border-radius: 9px;
    overflow: hidden; }
  .result-head { display: flex; justify-content: space-between; gap: 12px;
    align-items: start; padding: 14px; border-bottom: 1px solid var(--line); }
  .result-head h3 { margin: 0 0 3px; font-size: 15px; }
  .result-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .result-metric { padding: 12px 14px; border-right: 1px solid var(--line); }
  .result-metric:last-child { border-right: 0; }
  .result-metric span { display: block; color: var(--muted); font-size: 11px; }
  .result-metric b { display: block; margin-top: 3px; font-size: 14px;
    font-variant-numeric: tabular-nums; }
  .comparison { padding: 12px 14px; border-top: 1px solid var(--line); }
  .comparison table th, .comparison table td { padding-left: 0; padding-right: 12px; }
  @media (max-width: 720px) {
    .steps, .result-grid { grid-template-columns: 1fr; }
    .result-metric { border-right: 0; border-bottom: 1px solid var(--line); }
    .provider-card { grid-template-columns: auto 72px 1fr; }
    .run-row { align-items: stretch; flex-direction: column; }
  }
</style>
</head>
<body>
<header>
  <h1>valuemaxx</h1>
  <span class="sub">cost per outcome, with confidence &middot; <span id="endpoint"></span></span>
</header>
<main>
  <section><h2>CAPTURE HEALTH</h2><div id="health" class="body">checking&hellip;</div></section>
  <section>
    <h2>COST PER OUTCOME</h2><div id="cpo">loading&hellip;</div>
    <div class="note">
      Billing-grade only: advisory (candidate/likely) and retracted outcomes are
      excluded from the denominator, so this number is never inflated by a guess.
      Each row carries how much to trust it: <b>min tier</b> is the weakest binding
      behind the figure, <b>evidence</b> says whether the link was observed or
      inferred, and <b>split</b> counts runs whose cost is shared with a different
      outcome. A split figure is arithmetic, not a measurement.
      A row reading <b>insufficient data</b> means real spend that has bound to no
      billing-grade outcome yet &mdash; a state to act on, not a missing number.
    </div>
  </section>
  <section>
    <h2>UNATTRIBUTED SPEND</h2><div id="unattributed" class="body">loading&hellip;</div>
    <div class="note">
      Money spent on runs that joined to no billing-grade outcome. It is shown rather
      than dropped: a number that quietly omits it looks more complete than it is.
      This is usually work that genuinely produced nothing, or an outcome whose join
      key never arrived &mdash; the second kind is fixable with an outcome call or an
      alias.
    </div>
  </section>
  <section>
    <h2>WHY THIS OUTCOME IS ONLY CANDIDATE-TIER</h2>
    <div class="body">
      <p class="sub" style="margin:0 0 10px">
        When several runs could have produced one outcome, the cascade refuses to pick
        and holds it for review instead of guessing. Paste an outcome id to see the
        competing runs, each with the score and the reason it was scored that way.
        This is the evidence behind a <code>candidate</code> row above.
      </p>
      <div class="picker">
        <label style="flex:1 1 320px">outcome id
          <input id="att-id" type="text" placeholder="oe_..." /></label>
        <button id="att-run" type="button">Show candidates</button>
      </div>
      <div id="att-out" class="note" style="padding-left:0"></div>
    </div>
  </section>
  <section>
    <h2>OUTCOMES RECORDED</h2><div id="outcomes">loading&hellip;</div>
    <div class="note">
      What your agents actually produced. An outcome appears here as soon as it is
      recorded; it only reaches the cost-per-outcome denominator once it binds to a run
      at an exact/deterministic tier.
    </div>
  </section>
  <section><h2>SPEND BY MODEL</h2><div id="by-model">loading&hellip;</div></section>
  <section><h2>SPEND BY AGENT</h2><div id="by-agent">loading&hellip;</div></section>
  <section class="optimizer">
    <h2>CONTINUOUS MODEL OPTIMIZER</h2>
    <div class="body">
      <p class="sub optimizer-intro">
        Valuemaxx keeps this workload under observation. When enough new evidence,
        a model/price change, or a baseline change warrants a new test, it finds cheaper
        models, replays your real workload, and records the complete decision. It never
        changes production for you.
      </p>
      <div class="steps">
        <div class="step">
          <div class="step-title"><span class="step-number">1</span><b>Choose the workload</b></div>
          <label class="field">current model <select id="auto-incumbent"></select></label>
          <label class="field" style="margin-top:8px">call site
            <input id="auto-call-site" type="text" placeholder="e.g. agent.form" />
          </label>
        </div>
        <div class="step">
          <div class="step-title"><span class="step-number">2</span><b>Set your guardrails</b></div>
          <div class="inline-fields">
            <label class="field">maximum p95 slowdown (%)
              <input id="auto-latency-budget" type="number" min="0" step="1" value="5" />
            </label>
            <label class="field">models to test
              <select id="auto-max-candidates">
                <option value="1">1 model</option>
                <option value="2">2 models</option>
                <option value="3" selected>3 models</option>
              </select>
            </label>
          </div>
          <div class="inline-fields" style="margin-top:8px">
            <label class="field">new calls before retest
              <input id="auto-min-calls" type="number" min="1" step="1" value="20" />
            </label>
            <label class="field">minimum hours between tests
              <input id="auto-cooldown" type="number" min="0" step="1" value="168" />
            </label>
          </div>
          <p class="sub" style="margin:9px 0 0">
            We show median latency too, but enforce this limit at p95 so rare slow calls
            cannot hide behind a fast average.
          </p>
        </div>
        <div class="step">
          <div class="step-title"><span class="step-number">3</span>
            <b>Enable model providers</b></div>
          <p class="sub" style="margin:0 0 9px">
            Select keys already available to the Valuemaxx server. Enter an environment
            variable name, never the secret itself.
          </p>
          <div class="provider-list">
            <label class="provider-card"><input class="provider-toggle" data-provider="deepseek"
              type="checkbox" /><b>DeepSeek</b><input class="provider-ref" type="text"
              value="DEEPSEEK_API_KEY" aria-label="DeepSeek environment variable" /></label>
            <label class="provider-card"><input class="provider-toggle" data-provider="openai"
              type="checkbox" /><b>OpenAI</b><input class="provider-ref" type="text"
              value="OPENAI_API_KEY" aria-label="OpenAI environment variable" /></label>
            <label class="provider-card"><input class="provider-toggle" data-provider="anthropic"
              type="checkbox" /><b>Anthropic</b><input class="provider-ref" type="text"
              value="ANTHROPIC_API_KEY" aria-label="Anthropic environment variable" /></label>
          </div>
        </div>
        <div class="step">
          <div class="step-title"><span class="step-number">4</span><b>Define “good”</b></div>
          <label class="field">success criterion
            <input id="auto-criterion" type="text"
              placeholder="e.g. fills the form correctly without inventing fields" />
          </label>
          <p class="sub" style="margin:9px 0 0">
            Leave blank to test generic parity. A workload-specific criterion makes the
            recommendation much more useful.
          </p>
        </div>
      </div>
      <div class="run-row">
        <div id="auto-status" class="sub">Select a call site and configured provider.</div>
        <button id="auto-run" class="primary" type="button">Enable &amp; run first check</button>
      </div>
      <div id="auto-result"></div>
      <div id="auto-history"></div>
    </div>
  </section>
  <section>
    <h2>ADVANCED: TEST ONE MODEL MANUALLY</h2>
    <div class="body">
      <p class="sub" style="margin:0 0 10px">
        Replays your real captured prompts against the candidate and grades the result.
        Say what matters to you and it is graded on that; leave it blank and the run
        asks the generic question, "does the candidate match the incumbent". Supply the
        name of a server environment variable; its secret is resolved only for the run.
      </p>
      <div class="picker">
        <label>incumbent <select id="ev-incumbent"></select></label>
        <label>candidate
          <select id="ev-candidate">
            <option value="claude-haiku-4-5">claude-haiku-4-5</option>
            <option value="claude-sonnet-4-6">claude-sonnet-4-6</option>
            <option value="gpt-5.5">gpt-5.5</option>
          </select>
        </label>
        <label>provider
          <select id="ev-provider">
            <option value="anthropic">anthropic</option>
            <option value="openai">openai</option>
          </select>
        </label>
        <label>key environment variable
          <input id="ev-key" type="text" placeholder="e.g. ANTHROPIC_API_KEY" /></label>
        <label style="flex:1 1 100%">what matters to you (optional)
          <input id="ev-criterion" type="text"
            placeholder="e.g. the bio should be warm and under 20 words" />
        </label>
        <button id="ev-run" type="button">Estimate &amp; run</button>
      </div>
      <div id="ev-status" class="note" style="padding-left:0"></div>
      <div id="ev-savings" class="note" style="padding-left:0"></div>
    </div>
  </section>
  <section>
    <h2>WOULD SWITCHING PAY OFF &mdash; AND COULD YOU PROVE IT?</h2>
    <div class="body">
      <p class="sub" style="margin:0 0 10px">
        Compares <b>cost per outcome</b>, not cost per token. A model that halves your
        token bill while dropping the outcome rate has made each outcome
        <i>dearer</i>, and only this framing catches that. A repricing alone is
        <code>observational</code> and never safe to switch on: it shows what the same
        traffic would have cost, not whether the cheaper model would have produced the
        same outcomes. Only a powered experiment earns <code>randomized</code>.
      </p>
      <div class="picker">
        <label>spend now (USD) <input id="sw-inc-usd" type="text" value="82400" /></label>
        <label>projected (USD) <input id="sw-cand-usd" type="text" value="31200" /></label>
        <label>outcomes <input id="sw-outcomes" type="text" value="4218" /></label>
        <label>outcome rate <input id="sw-baseline" type="text" value="0.082" /></label>
        <button id="sw-run" type="button">Evaluate</button>
      </div>
      <div id="sw-out" class="note" style="padding-left:0"></div>
    </div>
    <div class="note">
      The sizing table answers "what would proof cost me". Required sample scales as
      1/margin&sup2;, so a 1-point bar costs about nine times a 3-point bar &mdash;
      "you need 9,308 per arm" is the price of a one-point claim, not a verdict on
      your size. Pick a bar you can afford to prove.
    </div>
  </section>
  <section>
    <h2>MODEL RECOMMENDATIONS</h2><div id="evals">loading&hellip;</div>
    <div class="note">
      Recommendations are evidence, never an automatic switch. Run
      <code>run_eval_funnel</code> to evaluate a candidate against your real workload.
    </div>
  </section>
</main>
<script>
const PAGE_PARAMS = new URLSearchParams(location.search);
const KEY = PAGE_PARAMS.get("key") || "dev";
document.getElementById("endpoint").textContent = location.origin;

async function call(name, body) {
  try {
    const res = await fetch("/" + name, {
      method: "POST",
      headers: { "content-type": "application/json", "x-api-key": KEY },
      body: JSON.stringify(body ?? {}),
    });
    if (!res.ok) return { __error: "HTTP " + res.status };
    return await res.json();
  } catch (err) {
    return { __error: String(err) };
  }
}

async function pollJob(jobId) {
  for (let attempt = 0; attempt < 300; attempt += 1) {
    const res = await fetch("/jobs/" + encodeURIComponent(jobId), {
      headers: { "x-api-key": KEY },
    });
    if (!res.ok) return { __error: "HTTP " + res.status };
    const job = await res.json();
    if (job.status === "succeeded" || job.status === "failed") return job;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  return { __error: "Timed out waiting for the experiment" };
}

const esc = (s) => String(s).replace(/[&<>"]/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// A cell's confidence is the capability's own label — never recomputed here.
function tierTag(tier) {
  if (!tier) return "";
  const t = String(tier).toLowerCase().replace(/^bindingtier\\./, "");
  return '<span class="tag ' + esc(t) + '">' + esc(t) + "</span>";
}

// A numeric cell: the value escaped, or an em-dash when absent. Passing the entity
// through esc() would print a literal "&amp;mdash;" — absent must LOOK absent.
const num = (v) => (v === null || v === undefined ? "&mdash;" : esc(v));

// The headline ratio, or a NAMED state when there is no ratio to show.
//
// The executor returns null rather than a fabricated ratio when the denominator is
// zero, which is the honest thing to do. Rendering that as a bare dash throws the
// honesty away at the last step: "we spent money and nothing has bound yet" is a
// real and actionable state, and it must not look like a broken cell. Spend with a
// zero denominator says so; a genuinely empty cell stays a dash.
function ratio(c) {
  if (c.value !== null && c.value !== undefined) return esc(c.value);
  const spent = Number(c.numerator_value || 0);
  if (spent > 0 && !Number(c.denominator_value || 0)) {
    return '<span class="tag warn">insufficient data</span>';
  }
  return "&mdash;";
}

// Was the link between spend and outcome WATCHED, or inferred from a window? An
// inferred join can be right and still must never render as an observed one.
function evidenceTag(evidence) {
  if (!evidence) return "";
  const e = String(evidence).toLowerCase().replace(/^causalevidence\\./, "");
  const cls = e === "observational" ? "warn" : "ok";
  return '<span class="tag ' + cls + '">' + esc(e) + "</span>";
}

// How many of this cell's runs also produced a DIFFERENT outcome, so their cost was
// divided rather than measured. The split keeps columns reconciling against the
// provider invoice; saying nothing would let arithmetic pass as measurement.
function splitTag(count) {
  const n = Number(count || 0);
  if (!n) return '<span class="sub">&mdash;</span>';
  return '<span class="tag warn">' + esc(n) + " shared</span>";
}

// Confirmed outcomes kept OUT of the denominator because their binding is advisory.
// A high count means the real cost per outcome is lower than shown, and the fix is a
// better join key rather than a wider window.
function excludedTag(count) {
  const n = Number(count || 0);
  if (!n) return '<span class="sub">&mdash;</span>';
  return '<span class="tag candidate">' + esc(n) + " advisory</span>";
}

// Spend that reached no billing-grade outcome, stated as a COUNT of unattributed
// attempts rather than a dollar figure.
//
// The honest limit, spelled out because hiding it would be the exact failure this
// panel exists to prevent: every cost measure in the grammar narrows to attributed
// runs, so no capability reports total window spend, and a dollar amount here would
// have to be invented. Attempts and outcomes are both real counts, so the SHARE of
// work that produced nothing bindable is reportable; its cost is not, yet.
function renderUnattributed(el, cpo, volume) {
  if (!cpo || cpo.__error || !volume || volume.__error) {
    el.innerHTML = '<p class="empty">Not available.</p>';
    return;
  }
  const cells = volume.cells || [];
  if (cells.length === 0) {
    el.innerHTML = '<p class="empty">No attempts captured yet.</p>';
    return;
  }
  const attempts = cells.reduce((n, c) => n + Number(c.denominator_value || 0), 0);
  const bound = (cpo.cells || []).reduce((n, c) => n + Number(c.denominator_value || 0), 0);
  const advisory = (cpo.cells || [])
    .reduce((n, c) => n + Number(c.advisory_excluded_count || 0), 0);
  if (!attempts) {
    el.innerHTML = '<p class="empty">No attempts captured yet.</p>';
    return;
  }
  const unbound = Math.max(0, attempts - bound);
  const pct = Math.round((unbound / attempts) * 100);
  el.innerHTML =
    "<p><b>" + esc(unbound) + "</b> of <b>" + esc(attempts) +
    "</b> captured attempts (" + esc(pct) + "%) reached no billing-grade outcome." +
    (advisory
      ? " <b>" + esc(advisory) + "</b> confirmed outcome(s) were excluded as advisory " +
        "&mdash; those have a join that is real but not trusted, which a better join " +
        "key or an alias would promote."
      : "") +
    '</p><p class="sub">Shown as a share of attempts, not dollars: every cost measure ' +
    "narrows to attributed runs, so a dollar figure here would be invented rather " +
    "than measured.</p>";
}

function renderMetric(el, result, valueLabel) {
  if (!result || result.__error) {
    el.innerHTML = '<p class="empty">Not available (' +
      esc(result?.__error ?? "no response") + ")</p>";
    return;
  }
  const cells = result.cells || [];
  if (cells.length === 0) {
    // "No data yet" is a DIFFERENT fact from "zero" — never render 0 here.
    el.innerHTML = '<p class="empty">No data captured yet. Wire the SDK and make an ' +
      "LLM call, then refresh.</p>";
    return;
  }
  const rows = cells.map((c) => {
    const group = (c.group_key || []).map((kv) => kv[1]).join(" / ") || "(all)";
    const value = ratio(c);
    const conf = c.confidence || {};
    return "<tr><td>" + esc(group) + '</td><td class="num">' + value +
      // Escape the VALUE, not the dash: esc("&mdash;") yields a literal "&amp;mdash;".
      '</td><td class="num">' + num(c.numerator_value) +
      '</td><td class="num">' + num(c.denominator_value) +
      "</td><td>" + tierTag(conf.minimum_tier) +
      "</td><td>" + evidenceTag(c.causal_evidence) +
      "</td><td>" + splitTag(c.shared_attribution_count) +
      "</td><td>" + excludedTag(c.advisory_excluded_count) + "</td></tr>";
  }).join("");
  el.innerHTML = "<table><thead><tr><th>group</th><th class='num'>" +
    esc(valueLabel) + "</th><th class='num'>cost (USD)</th><th class='num'>n</th>" +
    "<th>min tier</th><th>evidence</th><th>split</th><th>excluded</th>" +
    "</tr></thead><tbody>" + rows + "</tbody></table>";
}

async function load() {
  const health = await call("capture_healthcheck", {});
  const h = document.getElementById("health");
  if (health.__error) {
    h.innerHTML = '<span class="bad">Backend unreachable</span> &mdash; ' + esc(health.__error);
  } else {
    const alive = health.alive === true;
    const gran = health.capture_granularity ?? "unknown";
    const degraded = String(gran).includes("per_call");
    h.innerHTML =
      (alive
        ? '<span class="ok">Capture alive</span>'
        : '<span class="bad">Capture not alive</span>') +
      ' &middot; granularity <code>' + esc(gran) + "</code>" +
      (degraded
        ? ' <span class="warn">&mdash; degraded to per-call; per-attempt cost is unavailable</span>'
        : "");
  }

  const cpo = await call("run_metric", COST_PER_OUTCOME);
  const volume = await call("run_metric", OUTCOME_VOLUME);
  renderMetric(document.getElementById("cpo"), cpo, "cost / outcome");
  renderUnattributed(document.getElementById("unattributed"), cpo, volume);
  renderMetric(document.getElementById("outcomes"), volume, "outcomes / attempt");
  renderMetric(document.getElementById("by-model"),
    await call("run_metric", SPEND_BY_MODEL), "cost / outcome");
  renderMetric(document.getElementById("by-agent"),
    await call("run_metric", SPEND_BY_AGENT), "cost / outcome");

  // get_recommendation is per-incumbent-model, so ask about the models we actually saw.
  const byModel = await call("run_metric", SPEND_BY_MODEL);
  const models = (byModel.cells || [])
    .map((c) => (c.group_key || []).map((kv) => kv[1]).join(""))
    .filter(Boolean);
  // Populate the incumbent picker from the models actually observed — offering a
  // model the user does not run would be a meaningless comparison.
  const incumbentSel = document.getElementById("ev-incumbent");
  const modelOptions = models.map((m) =>
    '<option value="' + esc(m) + '">' + esc(m) + "</option>").join("") ||
    '<option value="">(no models observed yet)</option>';
  incumbentSel.innerHTML = modelOptions;
  document.getElementById("auto-incumbent").innerHTML = modelOptions;
  const requestedIncumbent = PAGE_PARAMS.get("incumbent");
  if (requestedIncumbent && models.includes(requestedIncumbent)) {
    document.getElementById("auto-incumbent").value = requestedIncumbent;
  }
  const requestedCallSite = PAGE_PARAMS.get("call_site");
  if (requestedCallSite) {
    document.getElementById("auto-call-site").value = requestedCallSite;
    const continuous = await call("get_continuous_optimization_status", {
      call_site_id: requestedCallSite,
    });
    renderContinuousStatus(continuous);
    if (continuous.latest_cycle) renderContinuousCycle(continuous.latest_cycle);
  }

  const el = document.getElementById("evals");
  if (models.length === 0) {
    el.innerHTML = '<p class="empty">No models observed yet &mdash; recommendations ' +
      "appear once cost data lands.</p>";
    return;
  }
  const recs = [];
  for (const model of models) {
    const r = await call("get_recommendation", { incumbent_model: model });
    if (!r.__error && r.found === true) recs.push(r);
  }
  if (recs.length === 0) {
    el.innerHTML = '<p class="empty">No recommendations yet. Observed: ' +
      models.map(esc).join(", ") + ".</p>";
    return;
  }
  el.innerHTML = "<table><thead><tr><th>incumbent</th><th>recommended</th>" +
    "<th>grade</th><th>label source</th></tr></thead><tbody>" +
    recs.map((r) =>
      "<tr><td><code>" + esc(r.incumbent_model) + "</code></td><td><code>" +
      esc(r.recommended_model) + "</code></td><td>" + esc(r.grade) +
      "</td><td>" + esc(r.label_source) + "</td></tr>").join("") +
    "</tbody></table>";
}

// --- eval run ---------------------------------------------------------------
// The browser sends only an environment-variable NAME. The server resolves that
// secret for the run; neither the secret nor its value is persisted or rendered.
// --- competing attributions --------------------------------------------------
// `list_review_queue` is keyed by ONE outcome (no list-wrapping model may exist
// outside core), so this is a lookup rather than a queue listing. The route
// overrides tenant_id from the API key and the handler reads only the id, so the
// rest of the OutcomeEvent shape is filler required by the input model.
// --- would switching pay off ------------------------------------------------
document.getElementById("sw-run").addEventListener("click", async () => {
  const out = document.getElementById("sw-out");
  out.textContent = "Evaluating…";
  const res = await call("evaluate_switch", {
    tenant_id: "00000000-0000-4000-8000-000000000000",
    incumbent_usd: document.getElementById("sw-inc-usd").value.trim(),
    candidate_usd: document.getElementById("sw-cand-usd").value.trim(),
    incumbent_outcomes: Number(document.getElementById("sw-outcomes").value || 0),
    baseline_rate: Number(document.getElementById("sw-baseline").value || 0),
    margin: 0.01,
  });
  if (res.__error) {
    out.innerHTML = '<p class="empty">Not available (' + esc(res.__error) + ")</p>";
    return;
  }
  // No denominator means no unit cost. Rendering 0 here would turn "nothing has
  // bound yet" into "this is free", which is the same confusion the metric cells
  // refuse elsewhere.
  const unit =
    res.incumbent_cost_per_outcome === null || res.candidate_cost_per_outcome === null
      ? '<p class="empty">No billing-grade outcomes yet — no cost per outcome to compare.</p>'
      : "<p><b>$" + esc(res.incumbent_cost_per_outcome) + "</b> &rarr; <b>$" +
        esc(res.candidate_cost_per_outcome) + "</b> per outcome (" +
        esc(res.pct_change) + "%)</p>";

  const verdict = res.safe_to_switch
    ? '<span class="tag exact">safe to switch</span>'
    : '<span class="tag warn">not proven — do not switch on this alone</span>';

  const rows = (res.margin_options || []).map((m) =>
    "<tr><td>accept a " + esc(m.margin_pp) + "pp drop</td><td class='num'>" +
    esc(m.n_per_arm.toLocaleString()) + "</td></tr>").join("");
  const sizing = rows
    ? "<table><thead><tr><th>confidence bar</th><th class='num'>units / arm</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table>"
    : '<p class="sub">Enter your outcome rate to price what proof would cost.</p>';

  out.innerHTML =
    unit +
    "<p>evidence " + evidenceTag(res.causal_evidence) + " " + verdict +
    (res.required_n_per_arm
      ? ' <span class="sub">(undecided — needs ' +
        esc(res.required_n_per_arm.toLocaleString()) + " per arm at this margin)</span>"
      : "") +
    "</p>" + sizing;
});

document.getElementById("att-run").addEventListener("click", async () => {
  const out = document.getElementById("att-out");
  const id = document.getElementById("att-id").value.trim();
  if (!id) { out.textContent = "Enter an outcome id."; return; }
  out.textContent = "Loading…";

  const res = await call("list_review_queue", {
    tenant_id: "00000000-0000-4000-8000-000000000000",
    id: id,
    name: "lookup",
    signal_class: "outcome_confirmed",
    value: null,
    occurred_at: new Date().toISOString(),
    binding: { run_id: null, tier: null, bound_by: null },
    entity_keys: [],
    correlation_id: null,
    source: "dashboard",
    raw: {},
  });

  if (res.__error) {
    // A 4xx here usually means "nothing pending for that id" — which is the
    // ordinary case for an outcome that bound cleanly, not a failure.
    out.innerHTML = '<p class="empty">No pending review item for <code>' +
      esc(id) + "</code>. An outcome that bound at exact or deterministic tier " +
      "never enters review.</p>";
    return;
  }
  const candidates = res.candidates || [];
  if (candidates.length === 0) {
    out.innerHTML = '<p class="empty">No competing candidates recorded for <code>' +
      esc(id) + "</code>.</p>";
    return;
  }
  out.innerHTML =
    "<p>Bound to " + (res.run_id ? "<code>" + esc(res.run_id) + "</code>" : "<b>nothing</b>") +
    " at tier " + tierTag(res.tier) +
    (res.review_required ? ' <span class="tag warn">review required</span>' : "") +
    "</p><table><thead><tr><th>candidate run</th><th>tier</th>" +
    "<th class='num'>score</th><th>why</th></tr></thead><tbody>" +
    candidates.map((c) =>
      "<tr><td><code>" + esc(c.run_id) + "</code></td><td>" + tierTag(c.tier) +
      "</td><td class='num'>" + num(c.score) + "</td><td>" + esc(c.rationale || "") +
      "</td></tr>").join("") +
    "</tbody></table>";
});

// --- automatic optimizer ---------------------------------------------------
// p50 IS the median. We label it in the UI instead of creating a duplicate metric,
// while keeping the user's hard slowdown guardrail on p95 (tail latency).
function latencyText(value) {
  if (value === null || value === undefined) return "not measured";
  const ms = Number(value);
  return ms >= 1000 ? (ms / 1000).toFixed(2) + "s" : ms.toFixed(0) + "ms";
}

function latencyChange(candidate, incumbent) {
  if (candidate === null || candidate === undefined ||
      incumbent === null || incumbent === undefined || Number(incumbent) === 0) return "";
  const pct = ((Number(candidate) / Number(incumbent)) - 1) * 100;
  return " (" + Math.abs(pct).toFixed(1) + "% " + (pct <= 0 ? "faster" : "slower") + ")";
}

function decisionReason(methodology) {
  const match = String(methodology || "").match(/(?:^|; )decision=([^;]+)/);
  return match ? match[1] : "unknown";
}

function decisionCopy(reason) {
  const messages = {
    latency_above_limit: "Tail latency exceeded your limit",
    latency_unknown: "Latency could not be measured",
    quality_below_floor: "Quality did not clear the required floor",
    cost_unknown: "Candidate cost could not be priced",
    not_cheaper: "The tested candidate was not cheaper",
  };
  return messages[reason] || "No candidate cleared every guardrail";
}

function renderAutomaticResult(rec, discovered) {
  const el = document.getElementById("auto-result");
  if (!rec || rec.__error || rec.found !== true) {
    el.innerHTML = '<div class="result-card"><p class="empty">The experiment completed, ' +
      "but no recommendation artifact was returned.</p></div>";
    return;
  }
  const candidate = rec.candidate_model || rec.recommended_model || "candidate";
  const passed = rec.recommended_model !== null && rec.recommended_model !== undefined;
  const reason = rec.decision_reason || decisionReason(rec.methodology);
  const estimate = (discovered || []).find((item) => item.model === candidate);
  const quality = rec.parity_ci95
    ? (Number(rec.parity_ci95[0]) * 100).toFixed(1) + "%\\u2013" +
      (Number(rec.parity_ci95[1]) * 100).toFixed(1) + "%"
    : "not measured";
  const projected = estimate
    ? "$" + Number(estimate.candidate_usd).toFixed(4) + " (" +
      Math.abs(Number(estimate.pct_change)).toFixed(1) + "% " +
      (Number(estimate.pct_change) <= 0 ? "less" : "more") + ")"
    : "not available";
  const budgetPct = rec.max_latency_factor === null || rec.max_latency_factor === undefined
    ? null : (Number(rec.max_latency_factor) - 1) * 100;
  const latencyVerdict = rec.latency_constraint_met === true
    ? '<span class="tag exact">within limit</span>'
    : rec.latency_constraint_met === false
      ? '<span class="tag warn">over limit</span>'
      : '<span class="tag warn">not measurable</span>';
  const breakdown = Object.entries(rec.experiment_cost_breakdown || {}).map(([model, cost]) =>
    "<tr><td><code>" + esc(model) + "</code></td><td class='num'>$" + esc(cost) +
    "</td></tr>").join("");
  const trials = (rec.candidate_trials || []).map((trial) =>
    "<tr><td><code>" + esc(trial.provider + "/" + trial.model) + "</code></td><td>" +
    esc(trial.disposition) + "</td><td class='num'>" +
    (trial.parity === null || trial.parity === undefined
      ? "&mdash;" : esc((Number(trial.parity) * 100).toFixed(1) + "%")) +
    "</td><td>" + latencyText(trial.latency_p50_ms) + "</td><td>" +
    latencyText(trial.latency_p95_ms) + "</td><td class='num'>" +
    (trial.candidate_repriced_usd === null || trial.candidate_repriced_usd === undefined
      ? "&mdash;" : "$" + esc(trial.candidate_repriced_usd)) + "</td><td class='num'>" +
    (trial.experiment_cost_usd === null || trial.experiment_cost_usd === undefined
      ? "&mdash;" : "$" + esc(trial.experiment_cost_usd)) + "</td><td>" +
    esc(trial.skip_reason || trial.decision_reason) + "</td></tr>").join("");
  const candidateP50 = rec.candidate_latency_p50_ms ?? rec.latency_p50_ms;
  const candidateP95 = rec.candidate_latency_p95_ms ?? rec.latency_p95_ms;
  const candidateP99 = rec.candidate_latency_p99_ms ?? rec.latency_p99_ms;

  el.innerHTML =
    '<div class="result-card"><div class="result-head"><div><h3>' +
    (passed ? "Recommend " : "Do not switch to ") + "<code>" + esc(candidate) +
    "</code></h3><div class='sub'>" +
    (passed ? "Cleared cost, quality, and speed guardrails." : decisionCopy(reason) + ".") +
    "</div></div>" + (passed
      ? '<span class="tag exact">recommend</span>'
      : '<span class="tag warn">no switch</span>') +
    '</div><div class="result-grid">' +
      '<div class="result-metric"><span>Projected traffic cost</span><b>' +
        esc(projected) + "</b></div>" +
      '<div class="result-metric"><span>Quality parity, 95% CI</span><b>' +
        esc(quality) + "</b></div>" +
      '<div class="result-metric"><span>p95 speed guardrail</span><b>' + latencyVerdict +
        (budgetPct === null ? "" : " <span>max " + esc(budgetPct.toFixed(1)) +
          "% slower</span>") + "</b></div>" +
      '<div class="result-metric"><span>Full candidate replay cost</span><b>' +
        (rec.experiment_cost_usd === null || rec.experiment_cost_usd === undefined
          ? "not measured" : "$" + esc(rec.experiment_cost_usd)) + "</b></div>" +
    '</div><div class="comparison"><table><thead><tr><th>Latency</th><th>Current · ' +
      esc(rec.incumbent_model) + "</th><th>Candidate · " + esc(candidate) +
      "</th></tr></thead><tbody>" +
      "<tr><td><b>Median (p50)</b></td><td>" + latencyText(rec.incumbent_latency_p50_ms) +
        "</td><td>" + latencyText(candidateP50) +
        esc(latencyChange(candidateP50, rec.incumbent_latency_p50_ms)) +
        "</td></tr>" +
      "<tr><td><b>Tail (p95)</b></td><td>" + latencyText(rec.incumbent_latency_p95_ms) +
        "</td><td>" + latencyText(candidateP95) +
        esc(latencyChange(candidateP95, rec.incumbent_latency_p95_ms)) +
        "</td></tr>" +
      "<tr><td><b>Extreme tail (p99)</b></td><td>" +
        latencyText(rec.incumbent_latency_p99_ms) + "</td><td>" +
        latencyText(candidateP99) +
        esc(latencyChange(candidateP99, rec.incumbent_latency_p99_ms)) +
        "</td></tr></tbody></table></div>" +
    (breakdown ? '<div class="comparison"><span class="sub">Experiment spend by model</span>' +
      "<table><tbody>" + breakdown + "</tbody></table></div>" : "") +
    (trials ? '<div class="comparison"><span class="sub">Every candidate considered</span>' +
      "<table><thead><tr><th>model</th><th>result</th><th class='num'>quality</th>" +
      "<th>median</th><th>p95</th><th class='num'>projected cost</th>" +
      "<th class='num'>test spend</th><th>why</th></tr></thead><tbody>" + trials +
      "</tbody></table></div>" : "") +
    '<div class="note">Confidence: ' + esc(rec.grade) + " from " +
      esc(rec.label_source) + ". " + esc(rec.experiment_cost_note || "") +
      " Recommendations are evidence; Valuemaxx never changes production " +
      "automatically.</div></div>";
}

function renderContinuousCycle(cycle) {
  const el = document.getElementById("auto-result");
  if (!cycle) {
    el.innerHTML = '<div class="result-card"><p class="empty">No cycle report returned.</p></div>';
    return;
  }
  if (cycle.state === "failed") {
    el.innerHTML = '<div class="result-card"><div class="result-head"><div><h3>' +
      'Optimization check failed</h3><div class="sub">' + esc(cycle.decision_reason) +
      '</div></div><span class="tag warn">failed</span></div></div>';
    return;
  }
  if (!cycle.recommendation) {
    const observed = cycle.observation || {};
    el.innerHTML = '<div class="result-card"><div class="result-head"><div><h3>' +
      'Current configuration retained</h3><div class="sub">' +
      esc(cycle.decision_reason) + '</div></div><span class="tag exact">no spend</span>' +
      '</div><div class="result-grid"><div class="result-metric"><span>Observed calls</span><b>' +
      esc(cycle.observed_event_count) + '</b></div><div class="result-metric">' +
      '<span>New calls</span><b>' + esc(cycle.new_event_count) + '</b></div>' +
      '<div class="result-metric"><span>Current median</span><b>' +
      latencyText(observed.latency_p50_ms) + '</b></div><div class="result-metric">' +
      '<span>Experiment spend</span><b>$0</b></div></div></div>';
    return;
  }
  renderAutomaticResult({ ...cycle.recommendation, found: true }, []);
}

function renderContinuousStatus(report) {
  const el = document.getElementById("auto-history");
  if (!report || report.__error || report.configured !== true) {
    el.innerHTML = "";
    return;
  }
  const policy = report.policy;
  const rows = (report.cycles || []).slice().reverse().map((cycle) =>
    "<tr><td>" + esc(new Date(cycle.checked_at).toLocaleString()) + "</td><td>" +
    esc(cycle.state) + "</td><td>" + esc(cycle.trigger || "no trigger") +
    "</td><td class='num'>" + esc(cycle.new_event_count) + "</td><td class='num'>" +
    (cycle.experiment_cost_usd === null || cycle.experiment_cost_usd === undefined
      ? "$0" : "$" + esc(cycle.experiment_cost_usd)) + "</td><td>" +
    esc(cycle.decision_reason) + "</td></tr>").join("");
  el.innerHTML = '<div class="result-card"><div class="result-head"><div><h3>' +
    'Continuous checks enabled</h3><div class="sub">Retest after ' +
    esc(policy.minimum_new_calls) + ' new calls, with a ' + esc(policy.cooldown_hours) +
    '-hour minimum interval. Model and pricebook changes also trigger review.</div></div>' +
    '<span class="tag exact">monitoring</span></div>' +
    (rows ? '<div class="comparison"><table><thead><tr><th>checked</th><th>state</th>' +
      '<th>trigger</th><th class="num">new calls</th><th class="num">test spend</th>' +
      '<th>decision</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '') +
    '</div>';
}

document.getElementById("auto-run").addEventListener("click", async () => {
  const btn = document.getElementById("auto-run");
  const status = document.getElementById("auto-status");
  const incumbent = document.getElementById("auto-incumbent").value;
  const latencyBudgetPct = Number(document.getElementById("auto-latency-budget").value);
  const maxCandidates = Number(document.getElementById("auto-max-candidates").value);
  const providerKeyRefs = [];
  document.querySelectorAll(".provider-toggle:checked").forEach((toggle) => {
    const ref = toggle.closest(".provider-card").querySelector(".provider-ref").value.trim();
    if (ref) providerKeyRefs.push({ provider: toggle.dataset.provider, secret_ref: ref });
  });
  const callSite = document.getElementById("auto-call-site").value.trim();
  const minimumNewCalls = Number(document.getElementById("auto-min-calls").value);
  const cooldownHours = Number(document.getElementById("auto-cooldown").value);

  if (!incumbent) { status.textContent = "Capture traffic before starting an experiment."; return; }
  if (!callSite) { status.textContent = "Enter the stable call site to optimize."; return; }
  if (!Number.isFinite(latencyBudgetPct) || latencyBudgetPct < 0) {
    status.textContent = "Enter a non-negative latency budget."; return;
  }
  if (!Number.isInteger(minimumNewCalls) || minimumNewCalls < 1 ||
      !Number.isFinite(cooldownHours) || cooldownHours < 0) {
    status.textContent = "Enter a valid evidence threshold and cooldown."; return;
  }
  if (providerKeyRefs.length === 0) {
    status.textContent = "Select at least one configured provider."; return;
  }

  btn.disabled = true;
  document.getElementById("auto-result").innerHTML = "";
  status.textContent = "Saving the continuous optimization policy…";
  const configured = await call("configure_continuous_optimization", {
    call_site_id: callSite,
    incumbent_model: incumbent,
    provider_key_refs: providerKeyRefs,
    updated_at: new Date().toISOString(),
    enabled: true,
    mode: "approve",
    minimum_new_calls: minimumNewCalls,
    cooldown_hours: cooldownHours,
    max_latency_factor: 1 + latencyBudgetPct / 100,
    max_candidates: maxCandidates,
    criterion: document.getElementById("auto-criterion").value.trim(),
  });
  if (configured.__error) {
    status.innerHTML = '<span class="bad">Could not save policy: ' +
      esc(configured.__error) + "</span>";
    btn.disabled = false;
    return;
  }
  status.textContent = "Running the first evidence check and bounded model experiment…";
  const submitted = await call("run_continuous_optimization", {
    call_site_id: callSite,
    force: true,
  });
  if (submitted.__error || !submitted.job_id) {
    status.innerHTML = '<span class="bad">Could not start the experiment: ' +
      esc(submitted.__error || "no job id") + "</span>";
    btn.disabled = false;
    return;
  }

  status.textContent = "Experiment running — this can take a few minutes…";
  const job = await pollJob(submitted.job_id);
  if (job.__error || job.status === "failed") {
    status.innerHTML = '<span class="bad">Experiment failed: ' +
      esc(job.__error || job.error || "unknown error") + "</span>";
    btn.disabled = false;
    return;
  }
  renderContinuousCycle(job.result?.cycle);
  const report = await call("get_continuous_optimization_status", { call_site_id: callSite });
  renderContinuousStatus(report);
  status.innerHTML = '<span class="ok">Continuous optimization enabled</span> — ' +
    'ValueMaxx will keep checking evidence and only spend when a trigger warrants it.';
  btn.disabled = false;
});

document.getElementById("ev-run").addEventListener("click", async () => {
  const btn = document.getElementById("ev-run");
  const status = document.getElementById("ev-status");
  const incumbent = document.getElementById("ev-incumbent").value;
  const candidate = document.getElementById("ev-candidate").value;
  const provider = document.getElementById("ev-provider").value;
  const key = document.getElementById("ev-key").value;
  const criterion = document.getElementById("ev-criterion").value;

  if (!incumbent) { status.textContent = "No incumbent model observed yet."; return; }
  if (!key) { status.textContent = "Enter the provider key's environment variable."; return; }

  btn.disabled = true;
  status.textContent = "Submitting eval run…";

  // Show what the switch would cost BEFORE the eval finishes: the estimate is pure
  // arithmetic over traffic already captured, so it needs no provider call and no
  // waiting. It is always ESTIMATED — list price applied to traffic this candidate
  // never actually served — and says so.
  const savings = await call("estimate_switch_cost", {
    incumbent_model: incumbent,
    candidate_model: candidate,
    candidate_provider: provider,
  });
  const savingsEl = document.getElementById("ev-savings");
  if (savings.found) {
    const pct = Number(savings.pct_change);
    const verb = pct < 0 ? "cheaper" : "more expensive";
    savingsEl.innerHTML =
      "Estimated cost on your own captured traffic: <code>$" + esc(savings.incumbent_usd) +
      "</code> \u2192 <code>$" + esc(savings.candidate_usd) + "</code> — " +
      '<span class="' + (pct < 0 ? "ok" : "warn") + '">' + esc(Math.abs(pct).toFixed(1)) +
      "% " + verb + "</span> across " + esc(savings.event_count) +
      " event(s). Estimated (list price), not billed.";
  } else {
    savingsEl.textContent = "No cost estimate: " + (savings.reason ?? "unavailable") + ".";
  }
  const res = await call("run_eval_funnel", {
    incumbent_model: incumbent,
    candidate_model: candidate,
    candidate_provider: provider,
    candidate_secret_ref: key,
    label_source: "outcome_label",
    // Graded against the user's own words when given; otherwise the generic
    // "are these two models at parity" question.
    criterion,
  });
  btn.disabled = false;

  if (res.__error) {
    status.innerHTML = '<span class="bad">Could not start: ' + esc(res.__error) + "</span>";
    return;
  }
  status.innerHTML = res.accepted
    ? '<span class="ok">Eval queued</span> — job <code>' + esc(res.job_id) +
      "</code>. Recommendations appear below when it completes."
    : "Eval was not accepted (check the cost gate).";
});

load();
</script>
</body>
</html>
"""


def mount_dashboard(app: FastAPI) -> None:
    """Serve the dashboard at ``GET /``.

    Injected with the metric bodies so the page and the Python definitions cannot
    drift — there is one source of truth for what the dashboard asks the API.
    """
    page = (
        _PAGE.replace("SPEND_BY_MODEL", json.dumps(_SPEND_BY_MODEL))
        .replace("SPEND_BY_AGENT", json.dumps(_SPEND_BY_AGENT))
        .replace("COST_PER_OUTCOME", json.dumps(_COST_PER_OUTCOME))
        .replace("OUTCOME_VOLUME", json.dumps(_OUTCOME_VOLUME))
    )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def dashboard() -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(page)


__all__ = ["mount_dashboard"]
