"""Option C — The search is the screen.

The landing page's strongest object is the scatter, and the product's whole claim
is that the search never stops. So the console shows it running, for real, on the
task you have selected: the plot is the page and the list is a rail beside it.
"""

import pathlib
import random

import _app as app
from _opts import DIM, FAINT, HAIR, INK, PASS, RULE, RUST, TASKS

random.seed(19)
XL, XR, YT, YB, FLOOR = 40, 560, 20, 300, 214
pts = []
for i in range(22):
    t = (i + random.uniform(0.15, 0.85)) / 22
    x = XL + 26 + t * (XR - XL - 60)
    y = 74 + (1 - t) ** 1.45 * 200 + random.uniform(-26, 26)
    pts.append((x, min(max(y, 44), YB - 14)))
above = sorted([p for p in pts if p[1] < FLOOR], key=lambda p: p[0])
slow, win = {id(p) for p in above[:2]}, above[2]

dots = "".join(
    f'<circle cx="{x:.0f}" cy="{y:.0f}" r="4.6" fill="'
    + (RUST if y > FLOOR else (RUST if id((x, y)) in slow else PASS))
    + f'" opacity="{0.22 if y > FLOOR else 1}"/>'
    for x, y in pts
)

cand = [
    ("claude-haiku-4-5", "effort=low", "$1.62", "live", "live"),
    ("gpt-5.5-mini", "effort=med", "$1.71", "beaten", "idle"),
    ("gpt-5.5-mini", "effort=low", "$1.44", "below floor", "warn"),
    ("claude-haiku-4-5", "effort=high", "$1.88", "too slow", "warn"),
]
cand_rows = "".join(
    f'<div class="crow"><span class="m">{m}</span><span class="m cdim">{c}</span>'
    f'<span class="m cnum">{p}</span>'
    f'<span class="cver"><span class="tag tag-{t}">{v}</span></span></div>'
    for m, c, p, v, t in cand
)

nav_rows = "".join(
    f'<a class="trow{" on" if i == 0 else ""}" href="#">'
    f'<span class="tname">{n}</span><span class="tnum m">{c}</span>'
    f'<span class="tdot tdot-{tag}"></span></a>'
    for i, (n, p, c, s, o, st, tag, seed, d) in enumerate(TASKS)
)

css = f"""
    /* The product's own object, running. The list is a rail; the search is the
       page. Nothing here is a card — the plot sits on the ground like the hero. */
    .split {{ display:grid; grid-template-columns:248px minmax(0,1fr); gap:38px;
             align-items:start; }}
    .rail {{ border-right:1px solid {RULE}; padding-right:22px; }}
    .trow {{ display:grid; grid-template-columns:minmax(0,1fr) 56px 8px; gap:10px;
            align-items:center; padding:11px 0; border-bottom:1px solid {HAIR};
            text-decoration:none; color:{INK}; }}
    .trow:last-child {{ border-bottom:0; }}
    .trow.on .tname {{ color:{INK}; }}
    .trow.on {{ background:rgba(22,22,26,0.05); border-radius:8px;
               padding-left:10px; padding-right:10px; margin:0 -10px; }}
    .tname {{ font-family:'Instrument Serif',Georgia,serif; font-size:17px;
             letter-spacing:-0.02em; color:{DIM}; overflow:hidden;
             text-overflow:ellipsis; white-space:nowrap; }}
    .tnum {{ font-size:12px; text-align:right; color:{DIM}; font-variant-numeric:tabular-nums; }}
    .tdot {{ width:6px; height:6px; border-radius:50%; }}
    .tdot-live {{ background:{PASS}; }}
    .tdot-ramp {{ background:{INK}; opacity:0.5; }}
    .tdot-idle {{ background:{FAINT}; opacity:0.5; }}
    .tdot-warn {{ background:{RUST}; }}

    .stagehead {{ display:flex; align-items:flex-end; justify-content:space-between;
                 gap:24px; padding-bottom:18px; border-bottom:1px solid {RULE}; }}
    .stagefig {{ font-family:'Instrument Serif',Georgia,serif; font-size:56px; line-height:1;
                letter-spacing:-0.037em; display:block; margin-top:4px; }}
    .gl {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:10px;
          letter-spacing:0.09em; fill:{FAINT}; }}
    .crow {{ display:grid; grid-template-columns:minmax(0,1fr) 96px 74px 120px; gap:16px;
            align-items:center; padding:10px 0; border-bottom:1px solid {HAIR}; }}
    .crow:last-child {{ border-bottom:0; }}
    .crow .m {{ font-size:12.5px; }}
    .cdim {{ color:{FAINT}; font-size:10.5px !important; }}
    .cnum {{ text-align:right; font-variant-numeric:tabular-nums; }}
    .cver {{ text-align:right; }}
"""

body = f"""
    <div class="split">
      <aside class="rail">
        <div class="k" style="margin-bottom:12px;">Your tasks</div>
        {nav_rows}
      </aside>

      <div>
        <div class="stagehead">
          <div><span class="k">Support reply &middot; cost per resolved ticket</span>
            <span class="stagefig">$1.62</span></div>
          <div style="text-align:right;">
            <span class="k">Searching &middot; 96 setups priced so far</span>
            <div style="display:flex;align-items:center;gap:8px;justify-content:flex-end;margin-top:8px;">
              <span style="width:7px;height:7px;border-radius:50%;background:{PASS};"></span>
              <span class="m" style="font-size:12px;">live &middot; 100% of traffic</span>
            </div>
          </div>
        </div>

        <svg viewBox="0 0 {XR + 30} {YB + 40}" style="width:100%;display:block;margin-top:18px;overflow:visible;">
          <line x1="{XL}" y1="{YB}" x2="{XR}" y2="{YB}" stroke="{INK}" stroke-opacity="0.24" stroke-dasharray="1 4"/>
          <line x1="{XL}" y1="{YT}" x2="{XL}" y2="{YB}" stroke="{INK}" stroke-opacity="0.24" stroke-dasharray="1 4"/>
          <line x1="{XL}" y1="{FLOOR}" x2="{XR}" y2="{FLOOR}" stroke="{RUST}" stroke-opacity="0.5" stroke-dasharray="6 5"/>
          <text x="{XR}" y="{FLOOR - 8}" text-anchor="end" class="gl" fill="{RUST}">YOUR QUALITY FLOOR</text>
          {dots}
          <circle cx="{win[0]:.0f}" cy="{win[1]:.0f}" r="8" fill="{PASS}"/>
          <circle cx="{win[0]:.0f}" cy="{win[1]:.0f}" r="14" fill="none" stroke="{PASS}" stroke-opacity="0.35"/>
          <text x="{win[0]:.0f}" y="{win[1] - 20:.0f}" text-anchor="middle" class="gl" fill="{PASS}">$1.62 &middot; LIVE</text>
          <text x="{XL}" y="{YT - 6}" class="gl">&uarr; ANSWER QUALITY</text>
          <text x="{XR}" y="{YB + 24}" text-anchor="end" class="gl">COST PER OUTCOME &rarr;</text>
        </svg>

        <div style="display:flex;align-items:baseline;justify-content:space-between;
          padding:22px 0 9px;border-bottom:1px solid {RULE};">
          <span class="k">What it tried, on your own traffic</span>
          <span class="k">floor &minus;3.0% &middot; budget 1.05&times;</span>
        </div>
        {cand_rows}
      </div>
    </div>
"""

pathlib.Path("OptC.dc.html").write_text(
    app.shell(
        "Support reply",
        "apps/api/support/reply.py:42",
        "Tasks",
        body,
        css,
        '<button class="pill pill-ghost">Stop</button>',
    )
)
print("wrote OptC.dc.html")
