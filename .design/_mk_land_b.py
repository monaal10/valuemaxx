import importlib.util, random
spec = importlib.util.spec_from_file_location("land", "_land.py")
L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
INK, DIM, FAINT, PASS, RUST = L.INK, L.DIM, L.FAINT, L.PASS, L.RUST

random.seed(11)
# The scatter is the product's actual argument: every configuration priced on your own
# traffic. Points land in sequence, then the frontier draws through the survivors.
pts = []
for i in range(84):
    x = random.uniform(0.06, 0.97)
    y = 0.16 + (1 - x) ** 1.7 * 0.72 + random.uniform(-0.16, 0.16)
    y = min(max(y, 0.05), 0.95)
    fails = y > 0.62
    pts.append((x, y, fails, random.uniform(2.2, 5.4), random.uniform(0, 1)))

dots = "".join(
    f'<circle cx="{x*1180+60:.1f}" cy="{y*330+22:.1f}" r="{r:.1f}" '
    f'fill="{RUST if f else INK}" opacity="{0.30 if f else 0.62}" '
    f'style="animation:land 620ms cubic-bezier(.2,.8,.3,1) both; animation-delay:{300+d*1500:.0f}ms" />'
    for x, y, f, r, d in pts)

FRONT = [(0.09,0.60),(0.20,0.50),(0.31,0.43),(0.44,0.36),(0.58,0.31),(0.72,0.27),(0.88,0.245)]
front_d = "M " + " L ".join(f"{x*1180+60:.1f} {y*330+22:.1f}" for x, y in FRONT)
win = FRONT[1]   # the CHEAPEST point still above the floor, not one in the middle

css = f"""    @keyframes land {{ from {{ opacity:0; transform:translateY(-9px) scale(.4); }} }}
    @keyframes draw {{ from {{ stroke-dashoffset:900; }} to {{ stroke-dashoffset:0; }} }}
    @keyframes fadein {{ from {{ opacity:0; transform:translateY(5px); }} }}
    @keyframes pulse {{ 0%,100% {{ r:7; opacity:1 }} 50% {{ r:10; opacity:.55 }} }}
    .front {{ stroke-dasharray:900; animation:draw 1500ms 2000ms cubic-bezier(.4,0,.2,1) both; }}
    .call {{ animation:fadein 520ms both; }}
    .lead {{ stroke-dasharray:200; animation:draw 460ms both; }}"""

hero = f"""<div style="position:absolute;inset:0;padding:126px 60px 0;display:flex;flex-direction:column;">
    <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:60px;">
      <div style="max-width:560px;">
        <h1 class="fig" style="margin:0;font-size:60px;line-height:1.02;">Every setup you could<br>run, priced.</h1>
        <p style="font-family:'Instrument Serif',Georgia,serif;font-size:21px;line-height:1.45;
          color:{DIM};margin:20px 0 0;max-width:46ch;">
          We re-run your own traffic through every configuration worth trying, and keep the
          cheapest one that still holds your quality and your latency.</p>
        <div style="display:flex;gap:10px;margin-top:28px;">
          <button class="pill pill-solid">Start free</button>
          <button class="pill pill-ghost">See the integration</button>
        </div>
      </div>
      <div style="text-align:right;padding-bottom:6px;">
        <div class="k">Configurations priced</div>
        <div class="fig" style="font-size:52px;line-height:1;">96</div>
      </div>
    </div>

    <div style="margin-top:auto;padding-bottom:34px;">
      <svg viewBox="0 0 1320 400" style="width:100%;height:400px;overflow:visible;">
        <line x1="60" y1="374" x2="1290" y2="374" stroke="{INK}" stroke-opacity="0.28"/>
        <line x1="60" y1="18" x2="60" y2="374" stroke="{INK}" stroke-opacity="0.28"/>
        <line x1="60" y1="226" x2="1290" y2="226" stroke="{RUST}" stroke-opacity="0.5"
          stroke-dasharray="5 4" class="front" style="animation-delay:1700ms"/>
        <text x="1286" y="218" text-anchor="end" class="m" font-size="10.5" fill="{RUST}"
          class="call" style="animation-delay:2400ms">QUALITY FLOOR</text>
        {dots}
        <path d="{front_d}" fill="none" stroke="{INK}" stroke-width="1.4" class="front"/>
        <circle cx="{win[0]*1180+60:.0f}" cy="{win[1]*330+22:.0f}" r="7" fill="{PASS}"
          style="animation:fadein 400ms 3400ms both, pulse 2.6s 3800ms infinite"/>
        <line x1="{win[0]*1180+60:.0f}" y1="{win[1]*330+8:.0f}" x2="{win[0]*1180+60:.0f}" y2="86"
          stroke="{INK}" stroke-opacity="0.45" class="lead" style="animation-delay:3600ms"/>
        <g class="call" style="animation-delay:3900ms">
          <rect x="{win[0]*1180-42:.0f}" y="58" width="196" height="24" fill="{INK}"/>
          <text x="{win[0]*1180-30:.0f}" y="74" class="m" font-size="10.5" fill="#e6e6e0"
            letter-spacing="0.06em">CHEAPEST THAT HOLDS</text>
        </g>
        <text x="60" y="396" class="m" font-size="10.5" fill="{FAINT}" letter-spacing="0.08em">COST PER RESULT →</text>
        <text x="60" y="10" class="m" font-size="10.5" fill="{FAINT}" letter-spacing="0.08em">↑ SAME QUALITY AS TODAY</text>
      </svg>
    </div>
  </div>"""
open("LandSearch.dc.html","w").write(L.shell(css, hero))
print("B · search written")
