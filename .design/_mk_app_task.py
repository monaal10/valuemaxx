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

CAND = [
    ("claude-sonnet-5", "effort=high · max 2048", "$2.10", "−0.0%", "428 ms", "baseline", "idle"),
    ("claude-sonnet-5", "effort=med · max 2048", "$1.94", "−0.4%", "391 ms", "beaten", "idle"),
    ("gpt-5.5-mini", "effort=med · max 1024", "$1.71", "−1.9%", "610 ms", "beaten", "idle"),
    (
        "gpt-5.5-mini",
        "effort=low · max 1024",
        "$1.44",
        "−4.8%",
        "402 ms",
        "below your floor",
        "warn",
    ),
    (
        "claude-haiku-4-5",
        "effort=high · max 2048",
        "$1.88",
        "−0.9%",
        "1,240 ms",
        "too slow",
        "warn",
    ),
    (
        "claude-haiku-4-5",
        "effort=low · max 1024",
        "$1.62",
        "−1.1%",
        "356 ms",
        "live · 100%",
        "live",
    ),
]

cand_rows = "".join(
    f'<div class="row cand">'
    f'<div><span class="m" style="font-size:13px;">{m}</span>'
    f'<div class="path">{c}</div></div>'
    f'<div class="num">{p}</div>'
    f'<div class="num" style="color:{DIM};">{q}</div>'
    f'<div class="num" style="color:{DIM};">{lat}</div>'
    f'<div><span class="tag tag-{t}">{v}</span></div></div>'
    for m, c, p, q, lat, v, t in CAND
)

HIST = [
    ("Now", "claude-haiku-4-5 · effort=low", "live · 100%", "live"),
    ("2 days ago", "claude-haiku-4-5 · effort=low", "rolled 25% → 100%", "ramp"),
    ("4 days ago", "gpt-5.5-mini · effort=low", "stopped — quality slipped", "warn"),
    ("9 days ago", "claude-sonnet-5 · effort=high", "baseline", "idle"),
]
hist_rows = "".join(
    f'<div class="hist">'
    f'<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">'
    f'<span class="k">{w}</span><span class="tag tag-{t}">{v}</span></div>'
    f'<div class="m" style="font-size:11.5px;color:{DIM};margin-top:4px;">{d}</div></div>'
    for w, d, v, t in HIST
)

random.seed(4)
n = 30
pts = [max(0.2, min(1.0, 1 - (i / n) * 0.44 + random.uniform(-0.07, 0.07))) for i in range(n)]
bars = "".join(
    f'<div style="flex:1;height:{v * 100:.0f}%;background:{PASS if i >= 18 else INK};'
    f'opacity:{0.9 if i >= 18 else 0.72};border-radius:1px;"></div>'
    for i, v in enumerate(pts)
)

ramp = "".join(
    f'<div style="display:flex;flex-direction:column;align-items:center;gap:7px;">'
    f'<div style="width:44px;height:{h}px;background:{PASS};border-radius:2px;"></div>'
    f'<span class="k">{lab}</span></div>'
    for lab, h in [("1%", 7), ("5%", 17), ("25%", 38), ("100%", 68)]
)

css = f"""
    .cand {{ grid-template-columns: minmax(0,1fr) 84px 84px 92px 150px; }}
    .cand .num {{ text-align:right; }}
    .cand > div:last-child {{ text-align:right; }}
    .hist {{ padding:11px 0; border-bottom:1px solid {HAIR}; }}
    .hist:last-child {{ border-bottom:0; }}

"""

body = f"""
    <div style="display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:52px;">
      <div>
        <div class="panel" style="display:flex;gap:52px;align-items:flex-end;">
          <div>
            <div class="k" style="margin-bottom:4px;">Cost per resolved ticket</div>
            <div style="display:flex;align-items:baseline;gap:14px;">
              <span class="fig" style="font-size:52px;line-height:1;">$1.62</span>
              <span class="fig" style="font-size:22px;color:{PASS};">&minus;23%</span></div>
          </div>
          <div>
            <div class="k" style="margin-bottom:4px;">Spend, last 30 days</div>
            <div class="fig" style="font-size:52px;line-height:1;">$3,910</div>
          </div>
          <div>
            <div class="k" style="margin-bottom:4px;">Tickets resolved</div>
            <div class="fig" style="font-size:52px;line-height:1;">2,412</div>
          </div>
        </div>

        <div class="panel">
          <div class="panel-title">
            <span class="k">Cost per ticket, by day</span>
            <span class="k">Rollout began 2 days ago</span>
          </div>
          <div style="display:flex;align-items:flex-end;gap:4px;height:104px;margin-top:16px;">
            {bars}
          </div>
        </div>

        <div class="panel">
          <div class="row head cand">
            <span class="k">What it tried, on your own traffic</span>
            <span class="k" style="text-align:right;">Cost each</span>
            <span class="k" style="text-align:right;">Quality</span>
            <span class="k" style="text-align:right;">Latency</span>
            <span class="k" style="text-align:right;">Verdict</span>
          </div>
          {cand_rows}
        </div>
      </div>

      <div>
        <div class="panel">
          <div class="k" style="margin-bottom:12px;">Share of your traffic</div>
          <div style="display:flex;align-items:flex-end;gap:22px;height:74px;">{ramp}</div>
          <div style="font-size:12.5px;color:{DIM};margin-top:14px;line-height:1.5;">
            Each stage holds for 60 minutes and 100 requests before the next.</div>
        </div>

        <div class="panel">
          <div class="k" style="margin-bottom:11px;">Your limits</div>
          <div style="display:flex;justify-content:space-between;padding:6px 0;font-size:13px;">
            <span style="color:{DIM};">Quality floor</span><span class="m">&minus;3.0%</span></div>
          <div style="display:flex;justify-content:space-between;padding:6px 0;font-size:13px;">
            <span style="color:{DIM};">Latency budget</span><span class="m">1.05&times;</span></div>
          <div style="display:flex;justify-content:space-between;padding:6px 0;font-size:13px;">
            <span style="color:{DIM};">Outcome</span><span class="m">ticket_resolved</span></div>
          <span class="k" style="display:inline-block;margin-top:12px;color:{INK};border-bottom:1px solid rgba(22,22,26,0.3);padding-bottom:2px;">Change these</span>
        </div>

        <div class="panel">
          <div class="k" style="margin-bottom:6px;">Deployment history</div>
          {hist_rows}
        </div>

        <button class="pill pill-ghost" style="margin-top:14px;">Stop and go back to baseline</button>
      </div>
    </div>
"""

action = (
    '<div style="display:flex;align-items:center;gap:14px;">'
    '<span class="tag tag-live">live &middot; 100%</span>'
    '<button class="pill pill-ghost">Pause</button></div>'
)

pathlib.Path("AppTask.dc.html").write_text(
    app.shell("Support reply", "apps/api/support/reply.py:42", "Tasks", body, css, action)
)
print("wrote AppTask.dc.html")
