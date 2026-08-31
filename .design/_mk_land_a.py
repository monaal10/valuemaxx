import importlib.util
spec = importlib.util.spec_from_file_location("land", "_land.py")
L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
INK, DIM, FAINT, PASS, RUST = L.INK, L.DIM, L.FAINT, L.PASS, L.RUST
BONE, LINE = "#faf8f3", "#e6e2d8"

CAND = [("claude-haiku-4-5","effort=low · max 1024","$1.30","+0.4%","0.91×"),
        ("gpt-5.5-mini","effort=medium · max 1024","$1.44","−1.2%","1.02×"),
        ("deepseek-v4","effort=medium · max 2048","$0.98","−4.1%","1.31×")]
rows = "".join(
    f'<div style="display:grid;grid-template-columns:1.8fr .6fr .6fr .6fr .8fr;align-items:baseline;'
    f'padding:9px 0;border-bottom:1px solid {LINE};">'
    f'<div><div class="m" style="font-size:11.5px;">{m}</div>'
    f'<div class="m" style="font-size:9px;color:{FAINT};margin-top:1px;">{c}</div></div>'
    f'<span class="m" style="font-size:12px;">{p}</span>'
    f'<span class="m" style="font-size:10.5px;color:{DIM}">{q}</span>'
    f'<span class="m" style="font-size:10.5px;color:{DIM}">{lat}</span>'
    + (f'<span class="verdict m" style="font-size:9px;justify-self:end;letter-spacing:0.05em;">'
       f'<span class="v-test">TESTING…</span><span class="v-pass" style="color:{PASS}">PASSED</span></span>'
       if i < 2 else
       f'<span class="m" style="font-size:9px;justify-self:end;letter-spacing:0.05em;color:{RUST}">BELOW FLOOR</span>')
    + '</div>' for i, (m, c, p, q, lat) in enumerate(CAND))

trend = "".join(
    f'<div style="flex:1 1 0;background:{PASS if i>=17 else INK};height:{h}%;transform-origin:bottom;'
    f'animation:grow 420ms {600+i*38}ms both;"></div>'
    for i, h in enumerate([38,52,44,61,49,57,41,66,58,46,71,63,52,68,57,74,50,64,56,70,48,60,67,55,62]))

ramp = "".join(
    f'<div style="width:11px;background:{PASS};height:{h}px;transform-origin:bottom;'
    f'animation:grow 420ms {2400+i*520}ms both;"></div>'
    for i, h in enumerate([5, 11, 22]))

css = f"""    @keyframes grow {{ from {{ transform:scaleY(0); }} }}
    @keyframes rise {{ from {{ opacity:0; transform:translateY(16px); }} }}
    /* The verdict resolves in front of you: TESTING… holds, then hands over to PASSED.
       Two stacked spans crossfading beats swapping text, which would reflow the row. */
    .verdict {{ position:relative; display:inline-block; }}
    .verdict span {{ position:absolute; right:0; top:0; white-space:nowrap; }}
    .v-test {{ color:{FAINT}; animation:hold 5.4s 1.6s infinite; }}
    .v-pass {{ opacity:0; animation:swap 5.4s 1.6s infinite; }}
    @keyframes hold {{ 0%,42% {{ opacity:1 }} 50%,100% {{ opacity:0 }} }}
    @keyframes swap {{ 0%,42% {{ opacity:0 }} 50%,100% {{ opacity:1 }} }}"""

screen = f"""<div style="width:820px;background:{BONE};border-radius:16px;overflow:hidden;
    box-shadow:0 2px 4px rgba(22,22,26,0.06),0 34px 70px -26px rgba(22,22,26,0.42);
    font-family:'Geist',system-ui,sans-serif;color:{INK};animation:rise 760ms 200ms both;">
    <div style="display:flex;align-items:center;gap:7px;padding:11px 15px;border-bottom:1px solid {LINE};">
      <span style="width:8px;height:8px;border-radius:50%;background:{LINE};"></span>
      <span style="width:8px;height:8px;border-radius:50%;background:{LINE};"></span>
      <span class="m" style="font-size:10px;color:{FAINT};margin-left:8px;">valuemaxx · support reply</span>
    </div>
    <div style="padding:20px 22px 22px;">
      <div style="display:flex;align-items:baseline;gap:13px;">
        <span class="fig" style="font-size:34px;line-height:1;">Support reply</span>
        <span class="m" style="font-size:10px;color:{FAINT};">workers/support/reply.py:41</span></div>
      <div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px;
        padding:15px 0;border-top:1px solid {LINE};border-bottom:1px solid {LINE};margin-top:14px;">
        <div><div class="k" style="font-size:9px;">Cost per ticket</div>
          <div style="display:flex;align-items:baseline;gap:7px;">
            <span class="fig" style="font-size:27px;line-height:1.1;">$1.62</span>
            <span style="font-size:10.5px;color:{PASS}">&minus;23%</span></div></div>
        <div><div class="k" style="font-size:9px;">Spend, 30 days</div>
          <div class="fig" style="font-size:27px;line-height:1.1;">$3,910</div></div>
        <div><div class="k" style="font-size:9px;">Running now</div>
          <div class="m" style="font-size:11px;margin-top:6px;">claude-haiku-4-5</div></div>
        <div><div class="k" style="font-size:9px;">Rollout</div>
          <div style="display:flex;align-items:flex-end;gap:6px;height:26px;margin-top:4px;">{ramp}
            <div style="width:11px;background:{LINE};height:38px;"></div></div></div>
      </div>
      <div style="display:flex;justify-content:space-between;padding:12px 0 6px;">
        <span class="k" style="font-size:9px;">Candidates, priced on your own traffic</span>
        <span class="k" style="font-size:9px;">floor −3.0% · budget 1.05×</span></div>
      {rows}
      <div style="display:flex;justify-content:space-between;margin-top:15px;margin-bottom:7px;">
        <span class="k" style="font-size:9px;">Cost per ticket, by day</span></div>
      <div style="display:flex;align-items:flex-end;gap:3px;height:44px;">{trend}</div>
    </div>
  </div>"""

hero = f"""<div style="position:absolute;inset:0;padding:132px 0 0 60px;display:grid;
    grid-template-columns:minmax(0,430px) minmax(0,1fr);gap:56px;align-items:start;">
    <div style="padding-top:26px;">
      <h1 class="fig" style="margin:0;font-size:56px;line-height:1.02;">It finds the<br>cheaper setup.<br>You approve it.</h1>
      <p style="font-family:'Instrument Serif',Georgia,serif;font-size:20px;line-height:1.45;
        color:{DIM};margin:20px 0 0;max-width:38ch;">
        Every call priced by the result it earned. Every cheaper configuration tried on your
        own traffic, and proved against your quality and your latency before anything moves.</p>
      <div style="display:flex;gap:10px;margin-top:28px;">
        <button class="pill pill-solid">Start free</button>
        <button class="pill pill-ghost">See the integration</button>
      </div>
      <div class="k" style="margin-top:22px;">No card · five minutes to your first number</div>
    </div>
    {screen}
  </div>"""
open("LandProduct.dc.html","w").write(L.shell(css, hero))
print("A · product written")
