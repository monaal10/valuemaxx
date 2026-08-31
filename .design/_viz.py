import random
import _land as L

GROUND, INK, DIM, FAINT = L.GROUND, L.INK, L.DIM, L.FAINT
RULE, PASS, RUST = L.RULE, L.PASS, L.RUST

W, H = 880, 400
XL, XR, YT, YB = 46, 812, 24, 344
FLOOR = 246

random.seed(31)
raw = []
for i in range(26):
    t = (i + random.uniform(0.12, 0.88)) / 26
    x = XL + 34 + t * (XR - XL - 74)
    y = 92 + (1 - t) ** 1.45 * 244 + random.uniform(-34, 34)
    raw.append([x, min(max(y, 56), YB - 16)])

BASE = (712, 108)
raw = [p for p in raw if abs(p[0] - BASE[0]) > 46]
above = sorted([p for p in raw if p[1] < FLOOR], key=lambda p: p[0])
# The two cheapest survivors are the slow ones, so the latency pass has to change the
# answer rather than confirm it. If it never moved the winner it would be decoration.
slow = {id(p) for p in above[:2]}
win = above[2]
# Clearance from the floor is a drawing concern, so it is fixed by moving the winner
# rather than by narrowing what counts as passing — which would put survivors cheaper
# than the winner on screen and make the caption false.
if FLOOR - win[1] < 34:
    win[1] = FLOOR - 34

# The winner is the cheapest survivor, full stop. When it crowds the slow pair, the
# SLOW ones move cheaper, a direction they can go without changing what they mean.
for p in (q for q in raw if id(q) in slow):
    if win[0] - p[0] < 82:
        p[0] = max(win[0] - 82 - random.uniform(0, 34), XL + 34)


def _box(cx, cy, w, h):
    return (cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2)


def _hits(p, boxes):
    """A dot is r=5.5; the pad keeps a clear gap rather than a touching edge."""
    return any(x0 - 9 < p[0] < x1 + 9 and y0 - 9 < p[1] < y1 + 9 for x0, x1, y0, y1 in boxes)


# Labels are drawn at fixed offsets from the points they name, so a randomly placed
# candidate lands on one often enough to matter. Each claims a box and any OTHER point
# inside it is pushed clear — never across the floor, which would change its meaning.
_slow_pts = [q for q in raw if id(q) in slow]
_boxes = [
    _box(BASE[0], BASE[1] - 32, 96, 22),
    _box(BASE[0], BASE[1], 30, 30),
    _box(sum(q[0] for q in _slow_pts) / len(_slow_pts),
         max(q[1] for q in _slow_pts) + 36, 66, 20),
    _box(win[0], win[1] - 32, 46, 22),
    _box(win[0], win[1], 34, 34),
    _box(XR - 62, FLOOR - 11, 130, 20),
]
for p in raw:
    if p is win or id(p) in slow:
        continue
    ceiling = FLOOR + 8 if p[1] > FLOOR else 56
    bottom = YB - 16 if p[1] > FLOOR else FLOOR - 8
    for attempt in range(24):
        if not _hits(p, _boxes):
            break
        step = 8 * (1 if attempt % 2 == 0 else -1) * ((attempt + 2) // 2)
        moved = min(max(p[1] + step, ceiling), bottom)
        if moved == p[1]:
            p[0] = min(max(p[0] + 14, XL + 30), XR - 40)
        p[1] = moved

def cls(p):
    if p[1] > FLOOR:
        return "cand qfail"
    if id(p) in slow:
        return "cand lfail"
    return "cand ok" + (" isw" if p is win else "")

dots = "".join(
    f'<circle class="{cls(p)}" cx="{p[0]:.0f}" cy="{p[1]:.0f}" r="5.5" '
    f'style="transition-delay:{i * 46}ms"/>' for i, p in enumerate(raw))

slow_pts = [p for p in raw if id(p) in slow]
slow_lx = sum(p[0] for p in slow_pts) / len(slow_pts)
slow_ly = max(p[1] for p in slow_pts) + 38

strikes = "".join(
    f'<g class="strike"><line x1="{p[0]-6:.0f}" y1="{p[1]-6:.0f}" x2="{p[0]+6:.0f}" '
    f'y2="{p[1]+6:.0f}" stroke="{RUST}" stroke-width="1.4"/>'
    f'<line x1="{p[0]+6:.0f}" y1="{p[1]-6:.0f}" x2="{p[0]-6:.0f}" y2="{p[1]+6:.0f}" '
    f'stroke="{RUST}" stroke-width="1.4"/></g>'
    for p in raw if id(p) in slow)

RX, RY = XL + 8, 62
ramp = "".join(
    f'<g class="rmp" style="transition-delay:{i * 260}ms">'
    f'<rect x="{RX + i * 44}" y="{RY + 92 - h}" width="30" height="{h}" fill="{PASS}" rx="1.5"/>'
    f'<text x="{RX + 15 + i * 44}" y="{RY + 108}" text-anchor="middle" font-size="9.5" '
    f'font-family="Geist Mono,ui-monospace,monospace" letter-spacing="0.06em" '
    f'fill="{FAINT}">{lab}</text></g>'
    for i, (lab, h) in enumerate([("1%", 9), ("5%", 22), ("25%", 48), ("100%", 88)]))

STEPS = [
    ("Today", "What you run now, priced by the outcome it earned."),
    ("Search", "It tries other setups on your own traffic — model, prompt, parameters."),
    ("Your limits", "Out goes anything that answers worse than your floor, or slower "
                    "than your users will wait."),
    ("Winner", "The cheapest one still standing takes over — $1.62 a ticket once all your traffic is on it."),
    ("Rollout", "Your traffic moves to it in stages — then it starts looking again."),
]
rail = "".join(
    f'<div class="stp" data-p="{i+1}"><span class="dot"></span>{n}</div>'
    for i, (n, _) in enumerate(STEPS))
lines = "".join(f'<div class="cap" data-p="{i+1}">{c}</div>' for i, (_, c) in enumerate(STEPS))

viz = f"""<div class="viz" id="viz" data-phase="0">
    <div class="rail">{rail}</div>
    <div class="caps">{lines}</div>
    <svg viewBox="0 0 {W} {H}" style="width:100%;display:block;overflow:visible;">
      <line class="ax" x1="{XL}" y1="{YB}" x2="{XR}" y2="{YB}" stroke="{INK}"
        stroke-opacity="0.26" stroke-dasharray="1 4"/>
      <line class="ax" x1="{XL}" y1="{YT}" x2="{XL}" y2="{YB}" stroke="{INK}"
        stroke-opacity="0.26" stroke-dasharray="1 4"/>
      <text class="ax axl" x="{XR}" y="{YB + 30}" text-anchor="end">COST PER OUTCOME  →</text>
      <text class="ax axl" x="{XL}" y="{YT - 9}">↑  ANSWER QUALITY</text>

      <g class="floor">
        <line x1="{XL}" y1="{FLOOR}" x2="{XR}" y2="{FLOOR}" stroke="{RUST}" stroke-opacity="0.5"
          stroke-dasharray="6 5"/>
        <text x="{XR}" y="{FLOOR - 9}" text-anchor="end" class="gl"
          fill="{RUST}">YOUR QUALITY FLOOR</text>
      </g>

      {dots}
      <g class="strikes">{strikes}
        <text x="{slow_lx:.0f}" y="{slow_ly:.0f}" text-anchor="middle" class="gl"
          fill="{RUST}">TOO SLOW</text>
      </g>

      <g class="base">
        <circle cx="{BASE[0]}" cy="{BASE[1]}" r="8" fill="{INK}"/>
        <text x="{BASE[0]}" y="{BASE[1] - 30}" text-anchor="middle" class="gl"
          fill="{INK}">TODAY &#183; $2.10</text>
      </g>

      <g class="win">
        <circle class="ring" cx="{win[0]:.0f}" cy="{win[1]:.0f}" r="9" fill="none"
          stroke="{PASS}" stroke-width="1.5"/>
        <circle cx="{win[0]:.0f}" cy="{win[1]:.0f}" r="8" fill="{PASS}"/>
        <text x="{win[0]:.0f}" y="{win[1] - 30:.0f}" text-anchor="middle" class="gl"
          fill="{PASS}">$1.62</text>
      </g>

      <g class="ramp">
        <rect x="{RX - 16}" y="{RY - 26}" width="200" height="150" fill="{GROUND}"
          stroke="{INK}" stroke-opacity="0.12" rx="8"/>
        <text x="{RX}" y="{RY - 8}" class="gl" fill="{FAINT}">SHARE OF YOUR TRAFFIC</text>
        {ramp}
      </g>
    </svg>
  </div>"""

css = f"""
    /* One JS phase counter; everything else is a transition keyed off [data-phase].
       Transitions rather than keyframes so a step can be held or retimed without
       rewriting six sets of percentages. */
    .viz {{ position:relative; }}
    .viz svg * {{ transition:opacity 620ms ease, transform 620ms cubic-bezier(.2,.8,.25,1),
                  fill 700ms ease; }}
    .axl, .gl {{ font-family:'Geist Mono',ui-monospace,monospace; letter-spacing:0.09em; }}
    .gl {{ font-size: calc(11px * (1 - var(--p, 0) * 0.34)); }}
    .axl {{ font-size: calc(14px * (1 - var(--p, 0) * 0.34)); fill:{INK}; fill-opacity:0.62; }}

    /* The step rail is the thing that makes the caption legible: it shows what is
       running, what came before it and what is still to come. A single swapping line
       at the foot of the graph read as an accident. */
    .rail {{ display:flex; align-items:center; gap:0; margin-bottom:15px; }}
    .stp {{ font-family:'Geist Mono',ui-monospace,monospace; font-size:10px;
           letter-spacing:0.085em; text-transform:uppercase; color:{FAINT}; opacity:0.45;
           display:flex; align-items:center; gap:7px; padding-right:20px;
           transition:opacity 420ms ease, color 420ms ease; }}
    .stp .dot {{ width:6px; height:6px; border-radius:50%; background:{FAINT};
                transition:background 420ms ease, transform 420ms cubic-bezier(.2,.8,.25,1); }}
    .viz[data-phase="1"] .stp[data-p="1"], .viz[data-phase="2"] .stp[data-p="2"],
    .viz[data-phase="3"] .stp[data-p="3"], .viz[data-phase="4"] .stp[data-p="4"],
    .viz[data-phase="5"] .stp[data-p="5"] {{ opacity:1; color:{INK}; }}
    .viz[data-phase="1"] .stp[data-p="1"] .dot, .viz[data-phase="2"] .stp[data-p="2"] .dot,
    .viz[data-phase="3"] .stp[data-p="3"] .dot, .viz[data-phase="4"] .stp[data-p="4"] .dot,
    .viz[data-phase="5"] .stp[data-p="5"] .dot {{ background:{PASS}; transform:scale(1.5); }}

    .caps {{ position:relative; height:56px; margin-bottom:10px; }}
    .cap {{ position:absolute; inset:0; font-family:'Instrument Serif',Georgia,serif;
           font-size:23px; line-height:1.25; letter-spacing:-0.02em; color:{INK};
           opacity:0; transform:translateY(9px); max-width:54ch;
           transition:opacity 520ms ease, transform 520ms cubic-bezier(.2,.8,.25,1); }}
    .viz[data-phase="1"] .cap[data-p="1"], .viz[data-phase="2"] .cap[data-p="2"],
    .viz[data-phase="3"] .cap[data-p="3"], .viz[data-phase="4"] .cap[data-p="4"],
    .viz[data-phase="5"] .cap[data-p="5"] {{ opacity:1; transform:none; }}

    .ax, .base, .floor, .cand, .win, .ramp, .strikes {{ opacity:0; }}
    .cand {{ transform:scale(.3); transform-origin:center; transform-box:fill-box; fill:{FAINT}; }}
    .base {{ transform:translateY(10px); }}
    .win  {{ transform:scale(.4); transform-origin:center; transform-box:fill-box; }}
    .rmp rect {{ transform:scaleY(0); transform-origin:bottom; transform-box:fill-box;
                transition:transform 700ms cubic-bezier(.2,.8,.25,1); }}

    .viz:not([data-phase="0"]) .ax {{ opacity:1; }}
    .viz:not([data-phase="0"]) .base {{ opacity:1; transform:none; }}
    .viz[data-phase="2"] .cand, .viz[data-phase="3"] .cand, .viz[data-phase="4"] .cand,
    .viz[data-phase="5"] .cand {{ opacity:1; transform:none; }}

    /* Colour arrives at step three, and both guards apply in that one step: the
       floor sweeps and the too-slow marks land a beat later, close enough to read as
       one screening pass rather than two rounds. */
    .viz[data-phase="3"] .floor, .viz[data-phase="4"] .floor,
    .viz[data-phase="5"] .floor {{ opacity:1; }}
    .viz[data-phase="3"] .cand.qfail, .viz[data-phase="4"] .cand.qfail,
    .viz[data-phase="5"] .cand.qfail {{ fill:{RUST}; opacity:0.2; }}
    .viz[data-phase="3"] .cand.lfail, .viz[data-phase="4"] .cand.lfail,
    .viz[data-phase="5"] .cand.lfail {{ fill:{RUST}; opacity:0.2; transition-delay:340ms; }}
    .viz[data-phase="3"] .strikes, .viz[data-phase="4"] .strikes,
    .viz[data-phase="5"] .strikes {{ opacity:1; transition-delay:340ms; }}
    .viz[data-phase="3"] .cand.ok, .viz[data-phase="4"] .cand.ok,
    .viz[data-phase="5"] .cand.ok {{ fill:{PASS}; }}

    .viz[data-phase="4"] .win, .viz[data-phase="5"] .win {{ opacity:1; transform:none; }}
    .viz[data-phase="4"] .cand.isw, .viz[data-phase="5"] .cand.isw {{ opacity:0; }}
    .viz[data-phase="4"] .ring {{ animation:halo 1.9s ease-out infinite; }}
    @keyframes halo {{ 0% {{ r:9; opacity:.9; }} 100% {{ r:30; opacity:0; }} }}

    .viz[data-phase="5"] .ramp {{ opacity:1; }}
    .viz[data-phase="5"] .rmp rect {{ transform:none; }}
    /* The field steps back rather than clearing, so the rollout reads as the
       consequence of the pick and not a different screen. */
    .viz[data-phase="5"] .cand:not(.isw), .viz[data-phase="5"] .base {{ opacity:0.14; }}
    .viz[data-phase="5"] .strikes {{ opacity:0.14; }}
    .viz[data-phase="5"] .floor {{ opacity:0.28; }}

    #fall {{ font-variant-numeric:tabular-nums; transition:opacity 340ms ease; }}
    #fall.rewind {{ opacity:0; }}
    #delta {{ opacity:0; transition:opacity 500ms ease; }}
    #delta.on {{ opacity:1; }}
"""
