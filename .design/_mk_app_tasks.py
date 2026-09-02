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

# name, path, cost each, spend, state, tag class, trend seed
TASKS = [
    ("Support reply", "apps/api/support/reply.py:42", "$1.62", "$3,910", "live · 100%", "live", 3),
    (
        "Invoice classifier",
        "workers/billing/classify.py:88",
        "$0.41",
        "$1,244",
        "rolling out · 25%",
        "ramp",
        7,
    ),
    ("Lead enrichment", "services/crm/enrich.ts:120", "$4.08", "$2,760", "searching", "idle", 11),
    ("Doc summariser", "apps/api/docs/summarise.py:31", "$0.94", "$806", "live · 100%", "live", 5),
    (
        "Onboarding email",
        "workers/lifecycle/welcome.py:19",
        "—",
        "$412",
        "not enough outcomes",
        "warn",
        2,
    ),
    ("Ticket triage", "apps/api/support/triage.py:77", "$0.28", "$390", "live · 100%", "live", 9),
]


def spark(seed: int, falling: bool) -> str:
    random.seed(seed)
    n = 22
    pts = []
    for i in range(n):
        base = 1 - (i / n) * (0.42 if falling else 0.04)
        pts.append(max(0.12, min(1.0, base + random.uniform(-0.11, 0.11))))
    d = " ".join(f"{i * (92 / (n - 1)):.1f},{26 - v * 22:.1f}" for i, v in enumerate(pts))
    col = PASS if falling else FAINT
    return (
        f'<svg viewBox="0 0 92 28" width="92" height="28" style="overflow:visible;">'
        f'<polyline points="{d}" fill="none" stroke="{col}" stroke-width="1.4" '
        f'stroke-linejoin="round"/></svg>'
    )


rows = "".join(
    f'<div class="row task">'
    f'<div><div class="name">{n}</div><div class="path">{p}</div></div>'
    f'<div class="num">{c}</div>'
    f'<div class="num" style="color:{DIM};">{s}</div>'
    f"<div>{spark(seed, tag in ('live', 'ramp'))}</div>"
    f'<div><span class="tag tag-{tag}">{st}</span></div>'
    f"</div>"
    for n, p, c, s, st, tag, seed in TASKS
)

css = """
    .task { grid-template-columns: minmax(0,1fr) 92px 92px 96px 168px; }
    .task .num { text-align:right; }
    .task > div:last-child { text-align:right; }
    .task > div:nth-child(4) { text-align:right; line-height:0; }
    .task:hover { background:rgba(22,22,26,0.028); }
"""

body = f"""
    <div class="panel" style="display:flex;align-items:flex-end;gap:54px;">
      <div>
        <div class="k" style="margin-bottom:4px;">Spend, last 30 days</div>
        <div class="fig" style="font-size:46px;line-height:1;">$9,522</div>
      </div>
      <div>
        <div class="k" style="margin-bottom:4px;">Saved since you turned it on</div>
        <div class="fig" style="font-size:46px;line-height:1;color:{PASS};">$3,140</div>
      </div>
      <div style="margin-left:auto;text-align:right;">
        <div class="k" style="margin-bottom:6px;">4 of 6 optimising</div>
        <div style="font-size:13px;color:{DIM};max-width:34ch;line-height:1.5;">
          Two are still collecting outcomes. Nothing changes until they clear your floor.</div>
      </div>
    </div>

    <div class="panel" style="margin-top:20px;">
    <div class="row head task">
      <span class="k">Task</span>
      <span class="k" style="text-align:right;">Cost each</span>
      <span class="k" style="text-align:right;">Spend</span>
      <span class="k" style="text-align:right;">30 days</span>
      <span class="k" style="text-align:right;">State</span>
    </div>
    {rows}
    </div>
"""

action = (
    '<div style="display:flex;gap:9px;">'
    '<button class="pill pill-ghost">Add a task</button>'
    '<button class="pill pill-solid">Connect an app</button></div>'
)

pathlib.Path("AppTasks.dc.html").write_text(
    app.shell("Tasks", "What your product does with a model", "Tasks", body, css, action)
)
print("wrote AppTasks.dc.html")
