from _dirs import head, TAIL, H
FONTS = ("family=DM+Sans:opsz,wght@9..40,400;9..40,500&family=Instrument+Serif:ital@0;1"
         "&family=JetBrains+Mono:wght@400;500")
BONE, INK, DIM, FAINT, RULE = "#faf8f3", "#14161a", "#5b5f68", "#8f9299", "#e6e2d8"
PASS, WARN, FAIL = "#1f7a52", "#8a6a1f", "#8a3324"

css = f"""    .k {{ font-family:'JetBrains Mono',monospace; font-size:10.5px; letter-spacing:0.10em;
         text-transform:uppercase; color:{FAINT}; }}
    .m {{ font-family:'JetBrains Mono',monospace; }}
    .fig {{ font-family:'Instrument Serif',Georgia,serif; font-weight:400; letter-spacing:-0.028em; }}
    a {{ color:{INK}; }}
    .row {{ border-bottom:1px solid {RULE}; transition:background 140ms ease; }}
    .row:hover {{ background:{RULE}; }}
    .pill {{ font-family:'JetBrains Mono',monospace; font-size:10px; padding:2px 7px;
            letter-spacing:0.04em; text-transform:uppercase; }}
    .ghost {{ border:1px solid {RULE}; background:transparent; color:{INK};
             font:inherit; font-size:12.5px; padding:7px 13px; cursor:pointer; }}
    .ghost:hover {{ border-color:{INK}; }}"""

CAND = [
  ("claude-haiku-4-5", "effort=low · max 1024 · cache on", "$1.30", "+0.4%", "0.91×", "1,204", "live · 25%", PASS),
  ("gpt-5.5-mini",     "effort=medium · max 1024",         "$1.44", "−1.2%", "1.02×", "1,204", "passed",     PASS),
  ("deepseek-v4",      "effort=medium · max 2048",         "$0.98", "−4.1%", "1.31×", "1,204", "below floor", FAIL),
  ("gpt-5.5-nano",     "effort=minimal · max 512",         "$0.71", "−9.6%", "0.68×", "1,204", "below floor", FAIL),
  ("claude-sonnet-5",  "effort=high · max 2048",           "$2.60", "+1.1%", "1.44×", "1,204", "too slow",    WARN),
]
GRID = "2.1fr .8fr .8fr .8fr .8fr 1fr"
cands = "".join(
    f'<div class="row" style="display:grid;grid-template-columns:{GRID};align-items:baseline;padding:13px 0;">'
    f'<div><div class="m" style="font-size:13.5px;">{m}</div>'
    f'<div class="m" style="font-size:10.5px;color:{FAINT};margin-top:2px;">{cfg}</div></div>'
    f'<span class="m" style="font-size:14.5px;">{c}</span>'
    f'<span class="m" style="font-size:13px;color:{DIM}">{p}</span>'
    f'<span class="m" style="font-size:13px;color:{DIM}">{l}</span>'
    f'<span class="m" style="font-size:13px;color:{DIM}">{n}</span>'
    f'<span class="pill" style="color:{col};justify-self:end;">{v}</span></div>'
    for m, cfg, c, p, l, n, v, col in CAND)

ramp = "".join(
    f'<div style="display:flex;flex-direction:column;gap:4px;align-items:center;">'
    f'<div style="width:14px;height:{h}px;background:{PASS if on else RULE};"></div>'
    f'<span class="k" style="font-size:9px;letter-spacing:0.03em;">{lab}</span></div>'
    for lab, h, on in [("1", 5, True), ("5", 11, True), ("25", 23, True), ("100", 42, False)])

body = f"""<div style="width:1440px;height:900px;overflow:hidden;background:{BONE};color:{INK};
  font-family:'DM Sans',system-ui,sans-serif;display:grid;grid-template-columns:200px minmax(0,1fr);">
  <aside style="padding:36px 26px;display:flex;flex-direction:column;gap:34px;border-right:1px solid {RULE};">
    <div class="m" style="font-size:13px;">valuemaxx</div>
    <div class="k">vibechk</div>
    <nav style="display:flex;flex-direction:column;gap:2px;">
      <div style="padding:5px 0;font-size:14px;color:{DIM}">Outcomes</div>
      <div style="padding:5px 0;font-size:14px;font-weight:500;">Tasks<span style="float:right" class="k">—</span></div>
      <div style="padding:5px 0;font-size:14px;color:{DIM}">Setup</div>
    </nav>
    <div style="margin-top:auto;"><div class="k" style="color:{PASS}">Capturing</div>
      <div class="m" style="font-size:10.5px;color:{FAINT};margin-top:3px;">40s ago · 3 sources</div></div>
  </aside>

  <main style="padding:34px 46px;overflow:hidden;">
    <a href="#" class="k" style="text-decoration:none;">← All tasks</a>

    <!-- Everything about the CURRENT state lives in this band. History and settings are
         a different moment, so they are a link, not a column. -->
    <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:40px;margin-top:6px;">
      <div>
        <div style="display:flex;align-items:baseline;gap:16px;">
          <h1 class="fig" style="margin:0;font-size:46px;line-height:1.05;">Support reply</h1>
          <span class="m" style="font-size:11.5px;color:{FAINT};">workers/support/reply.py:41</span></div>
      </div>
      <div style="display:flex;align-items:center;gap:10px;">
        <button class="ghost">Settings</button>
        <button style="border:1px solid {INK};background:{INK};color:{BONE};font:inherit;
          font-size:12.5px;padding:7px 15px;cursor:pointer;">Stop, back to baseline</button>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:30px;
      padding:22px 0;border-top:1px solid {RULE};border-bottom:1px solid {RULE};margin-top:20px;">
      <div><div class="k">Cost per resolved ticket</div>
        <div style="display:flex;align-items:baseline;gap:9px;margin-top:4px;">
          <span class="fig" style="font-size:38px;line-height:1;">$1.62</span>
          <span style="font-size:12px;color:{PASS};">&minus;23%</span></div></div>
      <div><div class="k">Spend, 30 days</div>
        <div class="fig" style="font-size:38px;line-height:1;margin-top:4px;">$3,910</div></div>
      <div><div class="k">Resolved tickets</div>
        <div class="fig" style="font-size:38px;line-height:1;margin-top:4px;">2,412</div></div>
      <div><div class="k">Running now</div>
        <div class="m" style="font-size:13.5px;margin-top:9px;">claude-haiku-4-5</div>
        <div class="m" style="font-size:10.5px;color:{FAINT};">effort=low · max 1024</div></div>
      <div><div class="k">Rollout</div>
        <div style="display:flex;align-items:flex-end;gap:9px;height:44px;margin-top:6px;">{ramp}</div></div>
    </div>

    <!-- The candidates get the whole width. They are the reason anyone opens this page. -->
    <div style="margin-top:26px;">
      <div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:8px;border-bottom:1px solid {INK};">
        <span class="k">Candidates, priced on your own traffic</span>
        <span class="k">quality floor −3.0% · latency budget 1.05×</span></div>
      <div style="display:grid;grid-template-columns:{GRID};padding:9px 0 6px;" class="k">
        <span>Configuration</span><span>Cost each</span><span>Parity</span><span>Latency</span>
        <span>Replayed on</span><span style="justify-self:end">Verdict</span></div>
      {cands}
    </div>

    <div style="display:grid;grid-template-columns:1.6fr 1fr;gap:52px;margin-top:26px;">
      <div>
        <div style="display:flex;justify-content:space-between;margin-bottom:10px;">
          <span class="k">Cost per resolved ticket, by day</span>
          <span class="k">rollout began 2 days ago</span></div>
        <div style="display:flex;align-items:flex-end;gap:5px;height:52px;">
          {"".join(f'<div style="flex:1 1 0;height:{v}%;background:{PASS if i>=24 else INK};"></div>' for i, v in enumerate(H))}
        </div>
      </div>
      <div style="align-self:end;">
        <div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:7px;border-bottom:1px solid {RULE};">
          <span class="k">History</span>
          <a href="#" class="k" style="text-decoration:none;">All 3 ↗</a></div>
        <div style="font-size:13px;color:{DIM};padding-top:9px;line-height:1.6;">
          Live since 2 days ago. Before that, <span class="m" style="color:{INK}">gpt-5.5-mini</span>
          was stopped by Alice &mdash; conversion dropped.</div>
      </div>
    </div>
  </main>
</div>
"""
open("Detail.dc.html","w").write(head(FONTS, css) + body + TAIL)
print("detail rebuilt")
