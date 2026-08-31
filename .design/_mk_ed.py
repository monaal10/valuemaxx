from _dirs import head, TAIL, ROWS, TASKS, bars

FONTS = ("family=DM+Sans:opsz,wght@9..40,400;9..40,500&family=Instrument+Serif:ital@0;1"
         "&family=JetBrains+Mono:wght@400;500")

def css(bg, ink, dim, faint, rule, rule_strong, pass_, warn):
    return f"""    .k {{ font-family:'JetBrains Mono',monospace; font-size:10.5px; letter-spacing:0.10em;
         text-transform:uppercase; color:{faint}; }}
    .m {{ font-family:'JetBrains Mono',monospace; }}
    .fig {{ font-family:'Instrument Serif',Georgia,serif; font-weight:400; letter-spacing:-0.022em; }}
    a {{ color:{ink}; }}
    /* Rows have no box. The only affordance is the ground shifting a shade under the
       cursor, which is all a row needs and the only hover an editorial layout can take
       without becoming a table of cards. */
    .row {{ border-bottom:1px solid {rule}; transition: background 140ms ease; }}
    .row:hover {{ background:{rule}; }}"""

def shell(bg, ink, dim, faint, rule, rule_strong, pass_, warn, nav_on, main, side_extra=""):
    nav = "".join(
        f'<div style="padding:5px 0;font-size:14px;'
        f'{"color:"+ink+";font-weight:500" if lab==nav_on else "color:"+dim}">{lab}'
        + (f'<span style="float:right" class="k">—</span>' if lab == nav_on else '') + '</div>'
        for lab in ["Outcomes", "Tasks", "Setup"])
    return f"""<div style="width:1440px;height:900px;overflow:hidden;background:{bg};color:{ink};
  font-family:'DM Sans',system-ui,sans-serif;display:grid;grid-template-columns:200px minmax(0,1fr);">
  <aside style="padding:36px 26px;display:flex;flex-direction:column;gap:34px;border-right:1px solid {rule};">
    <div class="m" style="font-size:13px;letter-spacing:0.02em;">valuemaxx</div>
    <div class="k">vibechk</div>
    <nav style="display:flex;flex-direction:column;gap:2px;">{nav}</nav>
    {side_extra}
    <div style="margin-top:auto;">
      <div class="k" style="color:{pass_};">Capturing</div>
      <div class="m" style="font-size:10.5px;color:{faint};margin-top:3px;">40s ago · 3 sources</div>
    </div>
  </aside>
  {main}
</div>
"""

# ── C1 · dark ────────────────────────────────────────────────────────────────────
BG, INK, DIM, FAINT = "#0f1114", "#ece8e0", "#9a968e", "#6e6b65"
RULE, RULE_S, PASS, WARN = "#22252a", "#3a3e45", "#5fd39b", "#d9a441"
rows = "".join(
    f'<div class="row" style="display:grid;grid-template-columns:2fr .8fr .8fr 1.1fr;align-items:baseline;padding:15px 0;">'
    f'<span style="font-size:15px;">{n}</span><span class="m" style="font-size:13px;color:{DIM}">{v}</span>'
    f'<span class="m" style="font-size:15px;">{c}</span><span style="font-size:13px;color:{DIM}">{t}</span></div>'
    for n, v, c, t in ROWS)
tasks = "".join(
    f'<div class="row" style="display:grid;grid-template-columns:1.4fr 2fr .6fr;gap:20px;align-items:center;padding:11px 0;">'
    f'<div><div style="font-size:14px;">{n}</div><div class="m" style="font-size:10.5px;color:{FAINT}">{p}</div></div>'
    f'<div style="height:2px;background:{RULE_S};"><div style="width:{pc};height:100%;background:{INK};"></div></div>'
    f'<span class="m" style="font-size:13px;text-align:right">{s}</span></div>' for n, p, pc, s in TASKS)
main = f"""<main style="padding:36px 46px;overflow:hidden;">
    <div style="display:flex;align-items:baseline;justify-content:space-between;margin-bottom:34px;">
      <h1 class="fig" style="margin:0;font-size:40px;">Outcomes</h1><span class="k">Last 30 days</span></div>
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:60px;padding-bottom:30px;
      border-bottom:1px solid {RULE};margin-bottom:26px;">
      <div><div class="k">Spend, last 30 days</div>
        <div style="display:flex;align-items:baseline;gap:14px;margin-top:6px;">
          <span class="fig" style="font-size:62px;line-height:1;">$8,240</span>
          <span style="font-size:13px;color:{WARN};">+12%</span></div></div>
      <div><div class="k">Cost per resolved ticket <span style="color:{PASS}">· billing-grade</span></div>
        <div style="display:flex;align-items:baseline;gap:14px;margin-top:6px;">
          <span class="fig" style="font-size:62px;line-height:1;">$1.62</span>
          <span style="font-size:13px;color:{PASS};">−23%</span></div></div>
    </div>
    <div style="margin-bottom:30px;">
      <div style="display:flex;justify-content:space-between;margin-bottom:11px;">
        <span class="k">Spend by day</span><span class="k">a gap is a day nothing arrived</span></div>
      {bars(INK, RULE, "0", 54, "6px")}</div>
    <div style="display:grid;grid-template-columns:1.15fr .85fr;gap:52px;">
      <div><div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:9px;border-bottom:1px solid {INK};">
        <span class="k">Cost per outcome</span><a href="#" class="k" style="text-decoration:none">4 advisory ↗</a></div>{rows}</div>
      <div><div style="display:flex;justify-content:space-between;align-items:baseline;padding-bottom:9px;border-bottom:1px solid {INK};">
        <span class="k">Where the money goes</span><a href="#" class="k" style="text-decoration:none">All ↗</a></div>{tasks}</div>
    </div>
  </main>"""
open("Main.dc.html","w").write(
    head(FONTS, css(BG, INK, DIM, FAINT, RULE, RULE_S, PASS, WARN))
    + shell(BG, INK, DIM, FAINT, RULE, RULE_S, PASS, WARN, "Outcomes", main) + TAIL)
print("C1 dark written")
