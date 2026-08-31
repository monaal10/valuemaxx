import importlib.util
spec = importlib.util.spec_from_file_location("land", "_land.py")
L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
INK, DIM, FAINT, PASS, RUST, RULE = L.INK, L.DIM, L.FAINT, L.PASS, L.RUST, L.RULE

LEDGER = [("claude-sonnet-5", "effort=high · 2048", "$2.10"),
          ("claude-sonnet-5", "effort=med · 2048",  "$1.94"),
          ("gpt-5.5-mini",    "effort=med · 1024",  "$1.71"),
          ("claude-haiku-4-5","effort=low · 1024",  "$1.62")]
ledger = "".join(
    f'<div style="display:grid;grid-template-columns:1.5fr 1.3fr .6fr;align-items:baseline;gap:16px;'
    f'padding:9px 0;border-bottom:1px solid {RULE};opacity:0;'
    f'animation:reveal 480ms {900+i*900}ms both;">'
    f'<span class="m" style="font-size:12.5px;">{m}</span>'
    f'<span class="m" style="font-size:10.5px;color:{FAINT}">{c}</span>'
    f'<span class="m" style="font-size:13px;text-align:right;'
    f'{"color:"+PASS if i==len(LEDGER)-1 else "color:"+DIM+";text-decoration:line-through"}">{p}</span></div>'
    for i, (m, c, p) in enumerate(LEDGER))

css = f"""    @keyframes reveal {{ from {{ opacity:0; transform:translateY(6px); }} to {{ opacity:1; }} }}
    @keyframes rise {{ from {{ opacity:0; transform:translateY(14px); }} }}
    /* The figure is not decoration — it is the claim, so it gets the animation budget. */
    #fall {{ font-variant-numeric: tabular-nums; }}"""

hero = f"""<div style="position:absolute;inset:0;padding:150px 60px 0;">
    <div style="display:grid;grid-template-columns:1.35fr .9fr;gap:80px;align-items:start;">
      <div>
        <div class="k" style="animation:rise 500ms both;margin-bottom:14px;">Cost per resolved ticket</div>
        <div style="display:flex;align-items:baseline;gap:26px;margin-top:2px;">
          <span id="fall" class="fig" style="font-size:184px;line-height:0.9;">$2.10</span>
          <div style="display:flex;flex-direction:column;gap:2px;padding-bottom:26px;opacity:0;
            animation:reveal 600ms 4200ms both;">
            <span class="fig" style="font-size:40px;line-height:1;color:{PASS};">&minus;23%</span>
            <span class="k" style="letter-spacing:0.05em;">without touching quality</span>
          </div>
        </div>
        <h1 class="fig" style="margin:26px 0 0;font-size:42px;line-height:1.06;max-width:19ch;">
          Your AI got cheaper<br>while you read this.</h1>
        <p style="font-family:'Instrument Serif',Georgia,serif;font-size:19px;line-height:1.45;
          color:{DIM};margin:16px 0 0;max-width:44ch;">
          valuemaxx prices every call by the result it earned, then keeps finding a cheaper
          way to earn the same one.</p>
        <div style="display:flex;gap:10px;margin-top:26px;">
          <button class="pill pill-solid">Start free</button>
          <button class="pill pill-ghost">See the integration</button>
        </div>
      </div>

      <div style="padding-top:8px;">
        <div style="display:flex;justify-content:space-between;align-items:baseline;
          padding-bottom:8px;border-bottom:1px solid {INK};">
          <span class="k">What it tried</span><span class="k">on your own traffic</span></div>
        {ledger}
        <div class="k" style="margin-top:14px;opacity:0;animation:reveal 500ms 4200ms both;">
          Four of ninety-six. The rest failed your quality floor or your latency budget.</div>
      </div>
    </div>
  </div>"""

art = L.shell(css, hero)
# the count-down needs real numbers, so it runs in the component rather than in CSS
art = art.replace("""class Component extends DCLogic {}""",
"""class Component extends DCLogic {
  componentDidMount() {
    const el = document.getElementById("fall");
    if (!el) return;
    // Steps through the same four prices the ledger reveals, in time with it, so the
    // figure and the evidence beside it are telling one story rather than two.
    const stops = [2.10, 1.94, 1.71, 1.62];
    stops.forEach((v, i) => setTimeout(() => { el.textContent = "$" + v.toFixed(2); }, 900 + i * 900));
  }
}""")
open("LandNumber.dc.html","w").write(art)
print("C · number written")
