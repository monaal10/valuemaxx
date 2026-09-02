import pathlib
import random

import _app as app

INK, DIM, FAINT, PASS, RUST, HAIR, RULE = (
    app.INK,
    app.DIM,
    app.FAINT,
    app.PASS,
    app.RUST,
    app.HAIR,
    app.RULE,
)

# Cost-each lived here in the first draft, which made every row a restatement of its
# task. This screen answers one question instead: can the measurement be trusted.
OUT = [
    ("ticket_resolved", "Support reply", "2,412", "4 min", "stripe", "Exact", "live"),
    ("invoice_paid", "Invoice classifier", "3,041", "2 min", "stripe", "Exact", "live"),
    ("doc_approved", "Doc summariser", "857", "instant", "your own code", "Exact", "live"),
    ("deal_won", "Lead enrichment", "68", "2.4 days", "hubspot", "Exact", "live"),
    ("meeting_kept", "Lead enrichment", "112", "18 hrs", "salesforce", "Derived", "ramp"),
    ("email_replied", "Onboarding email", "44", "—", "no run id", "Unmatched", "warn"),
]

rows = "".join(
    f'<div class="row out">'
    f'<div><div class="m" style="font-size:13.5px;">{n}</div>'
    f'<div class="path">from {src}</div></div>'
    f'<div style="font-size:13px;color:{DIM};">{task}</div>'
    f'<div class="num">{cnt}</div>'
    f'<div class="num" style="color:{DIM};">{lag}</div>'
    f'<div><span class="tag tag-{t}">{tier}</span></div></div>'
    for n, task, cnt, lag, src, tier, t in OUT
)

random.seed(9)
DAYS = 34
bars = "".join(
    f'<div style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;gap:1px;">'
    f'<div style="height:{b:.0f}px;background:{RUST};opacity:0.30;border-radius:1px;"></div>'
    f'<div style="height:{a:.0f}px;background:{PASS};border-radius:1px;"></div></div>'
    for a, b in ((random.uniform(38, 76), random.uniform(3, 15)) for _ in range(DAYS))
)

css = """
    .out { grid-template-columns: minmax(0,1fr) 186px 78px 104px 140px; }
    .out .num { text-align:right; }
    .out > div:last-child { text-align:right; }
"""

body = f"""
    <div class="panel" style="display:flex;align-items:flex-end;gap:56px;">
      <div>
        <div class="k" style="margin-bottom:4px;">Outcomes counted, last 30 days</div>
        <div class="fig" style="font-size:46px;line-height:1;">6,534</div>
      </div>
      <div>
        <div class="k" style="margin-bottom:4px;">Of your spend they explain</div>
        <div class="fig" style="font-size:46px;line-height:1;">96%</div>
      </div>
      <div>
        <div class="k" style="margin-bottom:4px;">Typical delay before one lands</div>
        <div class="fig" style="font-size:46px;line-height:1;">7 min</div>
      </div>
      <div style="margin-left:auto;text-align:right;max-width:38ch;">
        <div class="k" style="margin-bottom:6px;color:{RUST};">44 could not be matched</div>
        <div style="font-size:13px;color:{DIM};line-height:1.5;">
          They arrived without a run id we recognise, so they count against no task and move
          no decision.</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-title">
        <span class="k">Arriving, by day</span>
        <span class="k">Green counted &middot; rust unmatched</span>
      </div>
      <div style="display:flex;align-items:flex-end;gap:4px;height:96px;margin-top:16px;">{bars}</div>
    </div>

    <div class="panel">
      <div class="row head out">
        <span class="k">Outcome</span>
        <span class="k">Task it belongs to</span>
        <span class="k" style="text-align:right;">Count</span>
        <span class="k" style="text-align:right;">Typical delay</span>
        <span class="k" style="text-align:right;">Evidence</span>
      </div>
      {rows}
    </div>
"""

pathlib.Path("AppOutcomes.dc.html").write_text(
    app.shell(
        "Outcomes",
        "Whether the measurement can be trusted",
        "Outcomes",
        body,
        css,
        '<button class="pill pill-ghost">Export</button>',
    )
)
print("wrote AppOutcomes.dc.html")
