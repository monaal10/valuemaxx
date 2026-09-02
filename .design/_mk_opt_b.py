"""Option B — The figure leads.

Every screen opens the way the hero does: one enormous serif number, the thing
you came to find out, with a sentence beside it and everything else demoted to a
quiet list underneath. A tool that answers before it enumerates.
"""

import pathlib

import _app as app
from _opts import DIM, FAINT, HAIR, INK, PASS, RULE, TASKS

rows = "".join(
    f'<a class="lrow" href="#">'
    f'<span class="lname">{n}</span>'
    f'<span class="lpath">{p}</span>'
    f'<span class="lnum">{c}</span>'
    f'<span class="ldelta" style="color:{PASS if d else FAINT};">{f"{d}%" if d else "—"}</span>'
    f'<span class="lstate"><span class="tag tag-{tag}">{st}</span></span>'
    f"</a>"
    for n, p, c, s, o, st, tag, seed, d in TASKS
)

css = f"""
    /* The answer, then the working. The hero's proportions on a tool: one figure
       at display size, a sentence to read it by, and the list demoted. */
    .lead {{ display:grid; grid-template-columns:minmax(0,1fr) 300px; gap:56px;
            align-items:end; padding:12px 0 34px; border-bottom:1px solid {RULE}; }}
    .leadfig {{ font-family:'Instrument Serif',Georgia,serif; font-size:104px; line-height:0.88;
               letter-spacing:-0.037em; }}
    .leadrow {{ display:flex; align-items:baseline; gap:20px; margin-top:4px; }}
    .leaddelta {{ display:flex; flex-direction:column; gap:1px; padding-bottom:14px; }}
    .leadsay {{ font-family:'Instrument Serif',Georgia,serif; font-size:19px; line-height:1.45;
               color:{DIM}; margin:16px 0 0; max-width:44ch; }}
    .leadside {{ text-align:right; }}
    .leadside .sfig {{ font-family:'Instrument Serif',Georgia,serif; font-size:34px;
                      line-height:1; letter-spacing:-0.03em; display:block; margin-top:5px; }}
    .leadside div + div {{ margin-top:20px; }}

    .lrow {{ display:grid; grid-template-columns:minmax(0,1fr) 1.1fr 84px 62px 150px;
            gap:22px; align-items:baseline; padding:14px 0;
            border-bottom:1px solid {HAIR}; text-decoration:none; color:{INK}; }}
    .lrow:last-child {{ border-bottom:0; }}
    .lrow:hover {{ background:rgba(22,22,26,0.025); }}
    .lname {{ font-family:'Instrument Serif',Georgia,serif; font-size:19px;
             letter-spacing:-0.02em; }}
    .lpath {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:10.5px; color:{FAINT}; }}
    .lnum, .ldelta {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:13px;
                     font-variant-numeric:tabular-nums; text-align:right; }}
    .lstate {{ text-align:right; }}
    .listhead {{ display:flex; align-items:baseline; justify-content:space-between;
                padding:22px 0 9px; border-bottom:1px solid {RULE}; }}
"""

body = f"""
    <div class="lead">
      <div>
        <span class="k">Cost per outcome, everything you run</span>
        <div class="leadrow">
          <span class="leadfig">$1.13</span>
          <span class="leaddelta">
            <span class="leadfig" style="font-size:30px;line-height:1;color:{PASS};">&minus;23%</span>
            <span class="k" style="font-size:9.5px;">since you turned it on</span>
          </span>
        </div>
        <p class="leadsay">Four of your six tasks are being optimised right now. Two are
          still collecting outcomes, and nothing changes on those until they clear
          the floor you set.</p>
      </div>
      <div class="leadside">
        <div><span class="k">Spend, last 30 days</span><span class="sfig">$9,522</span></div>
        <div><span class="k">Outcomes counted</span><span class="sfig">8,422</span></div>
      </div>
    </div>

    <div class="listhead">
      <span class="k">Every task, by spend</span>
      <span class="k">Cost each &middot; change &middot; state</span>
    </div>
    {rows}
"""

pathlib.Path("OptB.dc.html").write_text(
    app.shell(
        "Tasks",
        "What your product does with a model",
        "Tasks",
        body,
        css,
        '<button class="pill pill-solid">Connect an app</button>',
    )
)
print("wrote OptB.dc.html")
