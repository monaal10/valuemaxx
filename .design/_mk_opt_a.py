"""Option A — Bands. The landing page's own structure, applied to a tool.

No panels anywhere. The page is full-bleed horizontal bands separated by a
hairline, each opening with a mono kicker, exactly as every section of the
landing page does. Density comes from alignment, not from containers.
"""

import pathlib

import _app as app
from _opts import DIM, FAINT, HAIR, INK, PASS, RULE, TASKS, spark

rows = "".join(
    f'<a class="brow" href="#">'
    f'<span class="bname">{n}<span class="bpath">{p}</span></span>'
    f'<span class="bnum">{c}</span>'
    f'<span class="bnum bdim">{s}</span>'
    f'<span class="bnum bdim">{o}</span>'
    f'<span class="bspark">{spark(seed, tag in ("live", "ramp"))}</span>'
    f'<span class="bstate"><span class="tag tag-{tag}">{st}</span></span>'
    f"</a>"
    for n, p, c, s, o, st, tag, seed, _d in TASKS
)

css = f"""
    /* Bands, not cards: a hairline is the only separator on the page, and every
       band runs the full width the way the landing page's sections do. */
    .band {{ padding:26px 0 30px; border-bottom:1px solid {RULE}; }}
    .band:last-child {{ border-bottom:0; }}
    .bandhead {{ display:flex; align-items:flex-end; justify-content:space-between;
                gap:24px; margin-bottom:20px; }}

    .figs {{ display:flex; align-items:flex-end; gap:64px; flex-wrap:wrap; }}
    .figv {{ font-family:'Instrument Serif',Georgia,serif; font-size:52px; line-height:1;
            letter-spacing:-0.035em; display:block; margin-top:5px; }}
    .figside {{ margin-left:auto; text-align:right; max-width:40ch; }}
    .figside p {{ font-size:13.5px; line-height:1.55; color:{DIM}; margin:7px 0 0; }}

    .bhead, .brow {{ display:grid; grid-template-columns:minmax(0,1fr) 92px 92px 88px 100px 156px;
                    gap:20px; align-items:center; }}
    .bhead {{ padding-bottom:10px; border-bottom:1px solid {RULE}; }}
    .brow {{ padding:15px 0; border-bottom:1px solid {HAIR}; text-decoration:none; color:{INK}; }}
    .brow:last-child {{ border-bottom:0; }}
    .brow:hover .bname {{ text-decoration:underline; text-underline-offset:3px; }}
    .bname {{ font-family:'Instrument Serif',Georgia,serif; font-size:21px; line-height:1.1;
             letter-spacing:-0.02em; display:block; min-width:0; }}
    .bpath {{ display:block; font-family:'Geist Mono',ui-monospace,monospace; font-size:10.5px;
             color:{FAINT}; margin-top:4px; letter-spacing:0; }}
    .bnum {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:13.5px;
            font-variant-numeric:tabular-nums; text-align:right; }}
    .bdim {{ color:{DIM}; }}
    .bspark {{ text-align:right; line-height:0; }}
    .bstate {{ text-align:right; }}
"""

body = f"""
    <div class="band">
      <div class="figs">
        <div><span class="k">Spend, last 30 days</span><span class="figv">$9,522</span></div>
        <div><span class="k">Outcomes counted</span><span class="figv">8,422</span></div>
        <div><span class="k">Cheapest it has been</span>
          <span class="figv" style="color:{PASS};">&minus;23%</span></div>
        <div class="figside">
          <span class="k">4 of 6 optimising</span>
          <p>Two are still collecting outcomes. Nothing changes on those until they
            clear the floor you set.</p>
        </div>
      </div>
    </div>

    <div class="band">
      <div class="bandhead">
        <span class="k">Your tasks, by spend</span>
        <span class="k">30 days</span>
      </div>
      <div class="bhead">
        <span class="k">Task</span>
        <span class="k" style="text-align:right;">Cost each</span>
        <span class="k" style="text-align:right;">Spend</span>
        <span class="k" style="text-align:right;">Outcomes</span>
        <span class="k" style="text-align:right;">Trend</span>
        <span class="k" style="text-align:right;">State</span>
      </div>
      {rows}
    </div>
"""

action = (
    '<button class="pill pill-ghost">Add a task</button>'
    '<button class="pill pill-solid">Connect an app</button>'
)
pathlib.Path("OptA.dc.html").write_text(
    app.shell(
        "Tasks",
        "What your product does with a model",
        "Tasks",
        body,
        css,
        f'<div style="display:flex;gap:9px;">{action}</div>',
    )
)
print("wrote OptA.dc.html")
