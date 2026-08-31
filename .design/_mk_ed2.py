from _dirs import head, TAIL, ROWS, TASKS, bars, H
FONTS = ("family=DM+Sans:opsz,wght@9..40,400;9..40,500&family=Instrument+Serif:ital@0;1"
         "&family=JetBrains+Mono:wght@400;500")
BONE, INK, DIM, FAINT, RULE = "#faf8f3", "#14161a", "#5b5f68", "#8f9299", "#e6e2d8"
PASS, WARN = "#1f7a52", "#8a6a1f"

css = f"""    .k {{ font-family:'JetBrains Mono',monospace; font-size:10.5px; letter-spacing:0.10em;
         text-transform:uppercase; color:{FAINT}; }}
    .m {{ font-family:'JetBrains Mono',monospace; }}
    .fig {{ font-family:'Instrument Serif',Georgia,serif; font-weight:400; letter-spacing:-0.03em; }}
    a {{ color:{INK}; }}
    .row {{ border-bottom:1px solid {RULE}; transition: background 140ms ease; }}
    .row:hover {{ background:{RULE}; }}"""

rows = "".join(
    f'<div class="row" style="display:grid;grid-template-columns:2fr .7fr .8fr;align-items:baseline;padding:13px 0;">'
    f'<span style="font-size:14.5px;">{n}</span><span class="m" style="font-size:12.5px;color:{DIM}">{v}</span>'
    f'<span class="m" style="font-size:14.5px;text-align:right">{c}</span></div>' for n, v, c, t in ROWS)
tasks = "".join(
    f'<div class="row" style="display:grid;grid-template-columns:1.5fr 1.6fr .7fr;gap:16px;align-items:center;padding:11px 0;">'
    f'<div><div style="font-size:14px;">{n}</div><div class="m" style="font-size:10px;color:{FAINT}">{p}</div></div>'
    f'<div style="height:2px;background:{RULE};"><div style="width:{pc};height:100%;background:{INK};"></div></div>'
    f'<span class="m" style="font-size:13px;text-align:right">{s}</span></div>' for n, p, pc, s in TASKS)

# The hero figure breaks the column grid and runs past the gutter — the one place this
# layout raises its voice, and the reason it reads as a page rather than a dashboard.
body = f"""<div style="width:1440px;height:900px;overflow:hidden;background:{BONE};color:{INK};
  font-family:'DM Sans',system-ui,sans-serif;display:grid;grid-template-columns:200px minmax(0,1fr);">
  <aside style="padding:36px 26px;display:flex;flex-direction:column;gap:34px;border-right:1px solid {RULE};">
    <div class="m" style="font-size:13px;">valuemaxx</div>
    <div class="k">vibechk</div>
    <nav style="display:flex;flex-direction:column;gap:2px;">
      <div style="padding:5px 0;font-size:14px;font-weight:500;">Outcomes<span style="float:right" class="k">—</span></div>
      <div style="padding:5px 0;font-size:14px;color:{DIM}">Tasks</div>
      <div style="padding:5px 0;font-size:14px;color:{DIM}">Setup</div>
    </nav>
    <div style="margin-top:auto;"><div class="k" style="color:{PASS}">Capturing</div>
      <div class="m" style="font-size:10.5px;color:{FAINT};margin-top:3px;">40s ago · 3 sources</div></div>
  </aside>

  <main style="padding:40px 46px 0 46px;overflow:hidden;position:relative;">
    <div style="display:flex;align-items:baseline;justify-content:space-between;">
      <span class="k">Outcomes · last 30 days</span>
      <span class="k">Updated 40s ago</span></div>

    <div style="margin:26px 0 4px;">
      <div class="k" style="margin-bottom:2px;">Cost per resolved ticket <span style="color:{PASS}">· billing-grade</span></div>
      <div style="display:flex;align-items:baseline;gap:22px;">
        <span class="fig" style="font-size:150px;line-height:0.86;">$1.62</span>
        <div style="display:flex;flex-direction:column;gap:3px;padding-bottom:14px;">
          <span class="fig" style="font-size:30px;color:{PASS};line-height:1;">&minus;23%</span>
          <span class="k" style="letter-spacing:0.06em;">since rollout</span></div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:46px;padding:22px 0 24px;
      border-top:1px solid {RULE};border-bottom:1px solid {RULE};margin-top:26px;">
      <div><div class="k">Spend, last 30 days</div>
        <div style="display:flex;align-items:baseline;gap:12px;margin-top:5px;">
          <span class="fig" style="font-size:38px;line-height:1;">$8,240</span>
          <span style="font-size:12.5px;color:{WARN}">+12%</span></div></div>
      <div><div style="display:flex;justify-content:space-between;">
        <span class="k">Spend by day</span><span class="k">gap = no data</span></div>
        <div style="margin-top:9px;">{bars(INK, RULE, "0", 40, "5px")}</div></div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:46px;margin-top:24px;">
      <div><div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:8px;border-bottom:1px solid {INK};">
        <span class="k">Cost per outcome</span><a href="#" class="k" style="text-decoration:none">4 advisory ↗</a></div>{rows}</div>
      <div><div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:8px;border-bottom:1px solid {INK};">
        <span class="k">Where the money goes</span><a href="#" class="k" style="text-decoration:none">All ↗</a></div>{tasks}</div>
    </div>
  </main>
</div>
"""
open("Scale.dc.html","w").write(head(FONTS, css) + body + TAIL)
print("C2 scale written")
