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

EV = [
    ("14:22:06", "tkt_8841c0", "$129.00", "Support reply", "Exact", "live"),
    ("14:19:41", "tkt_8841be", "$0.00", "Support reply", "Exact", "live"),
    ("14:11:52", "tkt_8841ba", "$249.00", "Support reply", "Exact", "live"),
    ("14:04:19", "tkt_8841b1", "$129.00", "Support reply", "Derived", "ramp"),
    ("13:58:33", "—", "$59.00", "not matched", "Possible", "warn"),
    ("13:51:07", "tkt_88419e", "$129.00", "Support reply", "Exact", "live"),
    ("13:44:55", "tkt_884199", "$0.00", "Support reply", "Exact", "live"),
]

ev_rows = "".join(
    f'<div class="row ev">'
    f'<span class="m" style="font-size:12px;color:{FAINT};">{t}</span>'
    f'<span class="m" style="font-size:12.5px;">{rid}</span>'
    f'<span class="num">{v}</span>'
    f'<span style="font-size:13px;color:{DIM};">{task}</span>'
    f'<span style="text-align:right;"><span class="tag tag-{c}">{tier}</span></span></div>'
    for t, rid, v, task, tier, c in EV
)

MISS = [
    ("no run id on the request", "31", "The charge had no metadata.vmx_run_id."),
    ("run id we have never seen", "9", "Sent before the task started reporting."),
    ("arrived after the window", "4", "More than 30 days after its run."),
]
miss_rows = "".join(
    f'<div class="row miss">'
    f'<div><div style="font-size:13.5px;">{r}</div>'
    f'<div style="font-size:12px;color:{FAINT};margin-top:3px;">{d}</div></div>'
    f'<span class="num" style="color:{RUST};">{n}</span></div>'
    for r, n, d in MISS
)

random.seed(2)
lat = "".join(
    f'<div style="flex:1;height:{h:.0f}%;background:{PASS};opacity:0.85;border-radius:1px;"></div>'
    for h in (random.uniform(18, 100) for _ in range(28))
)

css = """
    .ev { grid-template-columns: 84px 132px 92px minmax(0,1fr) 116px; }
    .ev .num { text-align:right; }
    .miss { grid-template-columns: minmax(0,1fr) 60px; }
    .miss .num { text-align:right; }
    .bind { font-family:'Geist Mono',ui-monospace,monospace; font-size:12px;
            background:rgba(22,22,26,0.05); border-radius:6px; padding:2px 7px; }
"""

body = f"""
    <div style="display:grid;grid-template-columns:minmax(0,1fr) 404px;gap:44px;">
      <div>
        <div class="panel" style="display:flex;gap:52px;align-items:flex-end;">
          <div><div class="k" style="margin-bottom:4px;">Counted, last 30 days</div>
            <div class="fig" style="font-size:46px;line-height:1;">2,412</div></div>
          <div><div class="k" style="margin-bottom:4px;">Matched to a run</div>
            <div class="fig" style="font-size:46px;line-height:1;">98%</div></div>
          <div><div class="k" style="margin-bottom:4px;">Typical delay</div>
            <div class="fig" style="font-size:46px;line-height:1;">4 min</div></div>
        </div>

        <div class="panel">
          <div class="panel-title"><span class="k">Recent</span>
            <span class="k">Today &middot; 13:44 to 14:22</span></div>
          <div class="row head ev" style="padding-top:10px;">
            <span class="k">Time</span><span class="k">Run</span>
            <span class="k" style="text-align:right;">Value</span>
            <span class="k">Task</span><span class="k" style="text-align:right;">Evidence</span>
          </div>
          {ev_rows}
        </div>
      </div>

      <div>
        <div class="panel">
          <div class="k" style="margin-bottom:11px;">How it binds</div>
          <div style="font-size:13.5px;line-height:1.65;color:{DIM};">
            On <span class="bind">charge.succeeded</span> we read the run from
            <span class="bind">metadata.vmx_run_id</span> and match it to a run of
            <span style="color:{INK};">Support reply</span>.</div>
          <div style="display:flex;justify-content:space-between;padding:10px 0 0;
            margin-top:12px;border-top:1px solid {HAIR};font-size:13px;">
            <span style="color:{DIM};">Connection</span><span class="m" style="font-size:12.5px;">stripe</span></div>
          <div style="display:flex;justify-content:space-between;padding:7px 0;font-size:13px;">
            <span style="color:{DIM};">Value field</span><span class="m" style="font-size:12.5px;">amount / 100</span></div>
          <div style="display:flex;justify-content:space-between;padding:7px 0;font-size:13px;">
            <span style="color:{DIM};">Counts toward</span><span class="m" style="font-size:12.5px;">1 task</span></div>
          <span class="k" style="display:inline-block;margin-top:10px;color:{INK};
            border-bottom:1px solid rgba(22,22,26,0.28);padding-bottom:2px;">Edit the rule</span>
        </div>

        <div class="panel">
          <div class="panel-title"><span class="k" style="color:{RUST};">44 did not match</span>
            <span class="k">Last 30 days</span></div>
          {miss_rows}
        </div>

        <div class="panel">
          <div class="k" style="margin-bottom:12px;">Delay before it lands</div>
          <div style="display:flex;align-items:flex-end;gap:3px;height:58px;">{lat}</div>
          <div style="font-size:12.5px;color:{DIM};margin-top:11px;line-height:1.5;">
            Half arrive within 4 minutes. The slowest 5% take over an hour, and still count.</div>
        </div>
      </div>
    </div>
"""

action = (
    '<div style="display:flex;align-items:center;gap:20px;">'
    '<span class="tag tag-live">receiving</span>'
    '<button class="pill pill-ghost">Stop counting this</button></div>'
)

pathlib.Path("AppOutcome.dc.html").write_text(
    app.shell("ticket_resolved", "An outcome, from stripe", "Outcomes", body, css, action)
)
print("wrote AppOutcome.dc.html")
