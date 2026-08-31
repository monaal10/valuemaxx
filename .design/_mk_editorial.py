from _dirs import head, TAIL, ROWS, TASKS, bars
BONE, INK, DIM, FAINT, RULE = "#faf8f3", "#14161a", "#5b5f68", "#8f9299", "#e2ded4"
PASS, WARN = "#1f7a52", "#8a6a1f"

css = f"""    .k {{ font-family: 'JetBrains Mono', monospace; font-size: 10.5px; letter-spacing: 0.10em;
         text-transform: uppercase; color: {FAINT}; }}
    .m {{ font-family: 'JetBrains Mono', monospace; }}
    .fig {{ font-family: 'Instrument Serif', Georgia, serif; font-weight: 400; letter-spacing: -0.02em; }}
    a {{ color: {INK}; }}"""

rows = "".join(
    f'<div style="display:grid;grid-template-columns:2fr .8fr .8fr 1.1fr;align-items:baseline;'
    f'padding:15px 0;border-bottom:1px solid {RULE};">'
    f'<span style="font-size:15px;">{n}</span><span class="m" style="font-size:13px;color:{DIM}">{v}</span>'
    f'<span class="m" style="font-size:15px;">{c}</span>'
    f'<span style="font-size:13px;color:{DIM}">{t}</span></div>' for n, v, c, t in ROWS)

tasks = "".join(
    f'<div style="display:grid;grid-template-columns:1.4fr 2fr .6fr;gap:20px;align-items:center;'
    f'padding:11px 0;border-bottom:1px solid {RULE};">'
    f'<div><div style="font-size:14px;">{n}</div><div class="m" style="font-size:10.5px;color:{FAINT}">{p}</div></div>'
    f'<div style="height:2px;background:{RULE};"><div style="width:{pc};height:100%;background:{INK};"></div></div>'
    f'<span class="m" style="font-size:13px;text-align:right">{s}</span></div>' for n, p, pc, s in TASKS)

nav = "".join(
    f'<div style="padding:5px 0;font-size:14px;{"color:"+INK+";font-weight:500" if on else "color:"+DIM}">'
    f'{lab}{"<span style=\'float:right\' class=\'k\'>—</span>" if on else ""}</div>'
    for lab, on in [("Outcomes", True), ("Tasks", False), ("Setup", False)])

body = f"""<div style="width:1440px;height:900px;overflow:hidden;background:{BONE};color:{INK};
  font-family:'DM Sans',system-ui,sans-serif;display:grid;grid-template-columns:200px minmax(0,1fr);gap:0;">
  <aside style="padding:36px 26px;display:flex;flex-direction:column;gap:34px;border-right:1px solid {RULE};">
    <div class="m" style="font-size:13px;letter-spacing:0.02em;">valuemaxx</div>
    <div class="k">vibechk</div>
    <nav style="display:flex;flex-direction:column;gap:2px;">{nav}</nav>
    <div style="margin-top:auto;">
      <div class="k" style="color:{PASS};">Capturing</div>
      <div class="m" style="font-size:10.5px;color:{FAINT};margin-top:3px;">40s ago · 3 sources</div>
    </div>
  </aside>
  <main style="padding:36px 46px;overflow:hidden;">
    <div style="display:flex;align-items:baseline;justify-content:space-between;margin-bottom:34px;">
      <h1 class="fig" style="margin:0;font-size:40px;">Outcomes</h1>
      <span class="k">Last 30 days</span>
    </div>

    <!-- the numbers ARE the layout; no cards, no boxes -->
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:60px;
      padding-bottom:30px;border-bottom:1px solid {RULE};margin-bottom:26px;">
      <div>
        <div class="k">Spend, last 30 days</div>
        <div style="display:flex;align-items:baseline;gap:14px;margin-top:6px;">
          <span class="fig" style="font-size:62px;line-height:1;">$8,240</span>
          <span style="font-size:13px;color:{WARN};">+12%</span></div>
      </div>
      <div>
        <div class="k">Cost per resolved ticket <span style="color:{PASS}">· billing-grade</span></div>
        <div style="display:flex;align-items:baseline;gap:14px;margin-top:6px;">
          <span class="fig" style="font-size:62px;line-height:1;">$1.62</span>
          <span style="font-size:13px;color:{PASS};">−23%</span></div>
      </div>
    </div>

    <div style="margin-bottom:30px;">
      <div style="display:flex;justify-content:space-between;margin-bottom:11px;">
        <span class="k">Spend by day</span><span class="k">a gap is a day nothing arrived</span></div>
      {bars(INK, RULE, "0", 54, "6px")}
    </div>

    <div style="display:grid;grid-template-columns:1.15fr .85fr;gap:52px;">
      <div>
        <div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:9px;border-bottom:1px solid {INK};">
          <span class="k">Cost per outcome</span><a href="#" class="k" style="text-decoration:none">4 advisory ↗</a></div>
        {rows}
      </div>
      <div>
        <div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:9px;border-bottom:1px solid {INK};">
          <span class="k">Where the money goes</span><a href="#" class="k" style="text-decoration:none">All ↗</a></div>
        {tasks}
      </div>
    </div>
  </main>
</div>
"""
open("Editorial.dc.html","w").write(
    head("family=DM+Sans:opsz,wght@9..40,400;9..40,500&family=Instrument+Serif&family=JetBrains+Mono:wght@400;500", css)
    + body + TAIL)
print("Editorial written")
