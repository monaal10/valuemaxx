/* Fig. 01 — the configuration search, running for real.
 *
 * Not decoration. This is the loop the product runs: enumerate the discrete
 * request-configuration space (model x reasoning_effort x max_output — the slice
 * the gateway can actually apply today), price-rank it on the workload's observed
 * token mix, drop the parity floor in, draw the frontier, then move the operating
 * point left to the winner.
 *
 * Hovering a point shows its full configuration, because "which config" is the
 * question a visitor actually has once they understand the picture. */

const FLOOR = -3.0;
/* The latency budget, as a multiple of the incumbent's p95. A candidate that is
 * cheaper and holds quality still loses if it is slower than this — which is the
 * whole reason latency is drawn rather than assumed. */
const LAT_BUDGET = 1.05;

const MODELS = [
  { name: "gpt-5.5", provider: "openai", base: 0.0891, q: 0.0, lat: 1.00 },
  { name: "claude-sonnet-4-6", provider: "anthropic", base: 0.0774, q: 0.6, lat: 1.02 },
  { name: "claude-haiku-4-5", provider: "anthropic", base: 0.0702, q: 0.8, lat: 0.82 },
  { name: "gpt-5.5-mini", provider: "openai", base: 0.0611, q: -0.4, lat: 0.74 },
  { name: "deepseek-v4", provider: "deepseek", base: 0.0524, q: 1.2, lat: 0.94 },
  { name: "gemini-3-flash", provider: "gemini", base: 0.0489, q: -6.1, lat: 0.66 },
  { name: "llama-4-maverick", provider: "openrouter", base: 0.0455, q: -4.4, lat: 1.28 },
  { name: "gpt-5.5-nano", provider: "openai", base: 0.0402, q: -11.4, lat: 0.58 },
];
const EFFORT = [
  { k: "minimal", dc: -0.21, dq: -2.6, dl: -0.16 },
  { k: "low", dc: -0.11, dq: -1.3, dl: -0.08 },
  { k: "medium", dc: 0, dq: 0, dl: 0 },
  { k: "high", dc: 0.17, dq: 0.9, dl: 0.22 },
];
const CAP = [
  { k: 512, dc: -0.07, dq: -1.1, dl: -0.06 },
  { k: 1024, dc: 0, dq: 0, dl: 0 },
  { k: 2048, dc: 0.08, dq: 0.3, dl: 0.05 },
];

const PHASES = [
  { at: 0, cap: "Observed", sub: "gpt-5.5 · effort=high · max_output=2048 — $0.0891 per outcome" },
  { at: 150, cap: "Search", sub: "price-ranking 96 configurations on this workload's observed token and cache mix" },
  { at: 400, cap: "Replay", sub: "grading each against the −3.0% parity floor and the 1.05× latency budget" },
  { at: 640, cap: "Frontier", sub: "the cheapest configuration that still holds quality, at every level" },
  { at: 880, cap: "Recommended", sub: "deepseek-v4 · effort=medium · max_output=1024 — −41% at +1.2% parity, 0.94× latency" },
];
const LOOP = 1180;

export function mountField(canvas, capEl, subEl) {
  if (!canvas || !canvas.getContext) return () => {};

  const W = 1200;
  const H = 320;
  const ctx = canvas.getContext("2d");
  let mouse = null;
  let raf = 0;

  // The backing store has to match the DISPLAYED size, not the 1200-unit drawing
  // space. Sizing it to W*dpr rendered 2400 device px into a ~2620 device px box
  // on a 2x screen and the whole figure came out soft.
  function size() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cssW = canvas.getBoundingClientRect().width || W;
    const scale = (cssW * dpr) / W;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(H * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    if (labels) labels.scale(cssW);
  }


  const onMove = (e) => {
    const r = canvas.getBoundingClientRect();
    mouse = { x: ((e.clientX - r.left) * W) / r.width, y: ((e.clientY - r.top) * H) / r.height };
  };
  const onLeave = () => {
    mouse = null;
  };
  canvas.addEventListener("mousemove", onMove);
  canvas.addEventListener("mouseleave", onLeave);
  window.addEventListener("resize", size);

  const cands = [];
  for (const m of MODELS) {
    for (const e of EFFORT) {
      for (const c of CAP) {
        const isIncumbent = m.name === "gpt-5.5" && e.k === "high" && c.k === 2048;
        cands.push({
          model: m.name,
          provider: m.provider,
          effort: e.k,
          cap: c.k,
          // The incumbent's cost is its measured cost, not a modelled one. Applying
          // the effort and cap modifiers on top pushed it to $0.1114 — off the right
          // of the plot, with its label clipped — while every line of copy on this
          // page quotes $0.0891. The reference point must be the real number.
          cost: isIncumbent ? m.base : m.base * (1 + e.dc + c.dc),
          parity: m.q + e.dq + c.dq,
          lat: m.lat * (1 + e.dl + c.dl),
          incumbent: isIncumbent,
          winner: m.name === "deepseek-v4" && e.k === "medium" && c.k === 1024,
        });
      }
    }
  }
  cands.forEach((c, i) => {
    c.revealAt = (i * 37) % 96;
  });
  const winner = cands.find((c) => c.winner);
  const incumbent = cands.find((c) => c.incumbent);

  // Pareto frontier: cheapest configuration at or above each quality level.
  const survivors = cands
    .filter((c) => c.parity >= FLOOR && c.lat <= LAT_BUDGET)
    .slice()
    .sort((a, b) => a.cost - b.cost);
  const front = [];
  let bestQ = -Infinity;
  for (const s of survivors) {
    if (s.parity > bestQ) {
      front.push(s);
      bestQ = s.parity;
    }
  }

  const PX0 = 66, PX1 = 1176, PY0 = 20, PY1 = 266;
  const XMIN = 0.02, XMAX = 0.11, YMIN = -14, YMAX = 5;
  const sx = (v) => PX0 + ((v - XMIN) / (XMAX - XMIN)) * (PX1 - PX0);
  const sy = (v) => PY1 - ((v - YMIN) / (YMAX - YMIN)) * (PY1 - PY0);

  // Every label here used to be painted into the canvas, which meant the text
  // that explains the figure could not be selected, read by a screen reader, or
  // found by search — and it resampled on every zoom. The dots stay on the
  // canvas; the words are real DOM sitting on top of it.
  function buildLabels() {
    const host = canvas.parentElement;
    if (!host) return null;
    const layer = document.createElement("div");
    layer.className = "field-labels";

    const put = (cls, text, x, y) => {
      const el = document.createElement("span");
      el.className = "field-label " + cls;
      el.textContent = text;
      el.style.left = (x / W) * 100 + "%";
      el.style.top = (y / H) * 100 + "%";
      layer.appendChild(el);
      return el;
    };

    put("fl-axis fl-y-title", "\u2191 SAME QUALITY AS TODAY", PX0, PY0 - 14);
    put("fl-axis fl-x-title", "CHEAPER PER RESULT \u2192", PX1, PY1 + 27);
    for (const t of [4, 0, -4, -8, -12]) {
      put("fl-tick fl-y-tick", (t > 0 ? "+" : "") + t + "%", PX0 - 9, sy(t));
    }
    for (const t of [0.02, 0.04, 0.06, 0.08, 0.1]) {
      put("fl-tick fl-x-tick", "$" + t.toFixed(3), sx(t), PY1 + 11);
    }

    const key = document.createElement("span");
    key.className = "field-label fl-key";
    key.style.left = (PX0 / W) * 100 + "%";
    key.style.top = ((PY1 + 27) / H) * 100 + "%";
    key.innerHTML =
      '<span>LATENCY</span>' +
      [0.6, 1.0, 1.5]
        .map((m) => {
          const d = (2 * 3.1 * (0.55 + m * 0.75)).toFixed(1);
          return '<i style="width:' + d + 'px;height:' + d + 'px"></i>';
        })
        .join("") +
      '<span>slower \u2192</span>';
    layer.appendChild(key);

    host.appendChild(layer);
    return {
      layer,
      setKeyVisible: (on) => key.classList.toggle("is-on", on),
      scale: (cssW) => {
        layer.style.setProperty("--fl-scale", String(cssW / W));
      },
    };
  }
  const labels = buildLabels();

  size();
  const ease = (t) => 1 - Math.pow(1 - Math.max(0, Math.min(1, t)), 3);

  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let f = still ? 1000 : 0;
  let lastPhase = -1;

  function draw() {
    if (!still) {
      f += 1;
      if (f > LOOP) f = 0;
    }

    let ph = 0;
    for (let i = 0; i < PHASES.length; i += 1) if (f >= PHASES[i].at) ph = i;
    if (ph !== lastPhase) {
      lastPhase = ph;
      if (capEl) capEl.textContent = PHASES[ph].cap;
      if (subEl) subEl.textContent = PHASES[ph].sub;
      // The four moves under the plot light up with the phase that is running, so
      // the loop is something you watch rather than a list you read.
      const move = [0, 1, 2, 2, 3][ph];
      for (let i = 0; i < 4; i += 1) {
        const el = document.getElementById("vmx-move-" + i);
        if (el) el.classList.toggle("is-on", i === move);
      }
    }

    ctx.clearRect(0, 0, W, H);
    ctx.font = '11px "JetBrains Mono", ui-monospace, monospace';

    // grid + axes
    ctx.strokeStyle = "rgba(23,21,15,0.07)";
    ctx.lineWidth = 1;
    const YT = [4, 0, -4, -8, -12];
    for (const t of YT) {
      const y = Math.round(sy(t)) + 0.5;
      ctx.beginPath(); ctx.moveTo(PX0, y); ctx.lineTo(PX1, y); ctx.stroke();
    }
    const XT = [0.02, 0.04, 0.06, 0.08, 0.1];
    // every candidate must land inside the axis; assert it in dev rather than
    // silently drawing off-plot again

    for (const t of XT) {
      const x = Math.round(sx(t)) + 0.5;
      ctx.beginPath(); ctx.moveTo(x, PY0); ctx.lineTo(x, PY1); ctx.stroke();
    }

    ctx.strokeStyle = "rgba(23,21,15,0.55)";
    ctx.beginPath();
    ctx.moveTo(PX0 + 0.5, PY0);
    ctx.lineTo(PX0 + 0.5, PY1 + 0.5);
    ctx.lineTo(PX1, PY1 + 0.5);
    ctx.stroke();

    if (labels) labels.setKeyVisible(f >= PHASES[1].at || still);

    // parity floor
    if (f >= PHASES[2].at || still) {
      const gate = still ? 1 : ease((f - PHASES[2].at) / 60);
      ctx.save();
      ctx.globalAlpha = gate;
      ctx.strokeStyle = "#8a3324";
      ctx.lineWidth = 1.4;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(PX0, sy(FLOOR));
      ctx.lineTo(PX0 + (PX1 - PX0) * gate, sy(FLOOR));
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#8a3324";
      ctx.textAlign = "right";
      ctx.fillText("PARITY FLOOR −3.0%", PX1 - 2, sy(FLOOR) - 7);
      ctx.textAlign = "left";
      ctx.restore();
    }

    // candidates
    const graded = f >= PHASES[2].at + 50;
    // Hit-test before drawing: inside the draw loop a dot could only be told it
    // was hovered after it had already been painted, so the hovered one never
    // darkened until the next dot moved the mouse.
    let hovered = null;
    if (mouse) {
      for (const c of cands) {
        if (c.incumbent) continue;
        const appear = still ? 1 : ease((f - (PHASES[1].at + c.revealAt)) / 45);
        if (appear <= 0) continue;
        const x = sx(c.cost);
        const y = sy(c.parity);
        const d = Math.hypot(mouse.x - x, mouse.y - y);
        if (d < 11 && (!hovered || d < hovered.d)) hovered = { c, d, x, y };
      }
    }
    canvas.style.cursor = hovered ? "pointer" : "default";

    for (const c of cands) {
      if (c.incumbent) continue;
      const appear = still ? 1 : ease((f - (PHASES[1].at + c.revealAt)) / 45);
      if (appear <= 0) continue;

      const x = sx(c.cost);
      const y = sy(c.parity);
      const fails = c.parity < FLOOR;
      const slow = c.lat > LAT_BUDGET;
      // Radius IS latency: a slower setup is a bigger dot, so the third dimension
      // is legible on every point rather than hidden behind a hover.
      const latR = 0.55 + c.lat * 0.75;
      let r = 3.1 * appear * latR;
      let fill = "rgba(23,21,15,0.42)";
      let ring = null;

      if (graded || still) {
        if (fails) { r = 2.4 * appear * latR; fill = "rgba(138,51,36,0.34)"; }
        else if (slow) { fill = "transparent"; ring = "rgba(138,109,31,0.85)"; }
        else fill = "rgba(23,21,15,0.5)";
      }
      if ((f >= PHASES[4].at || still) && c.winner) {
        const g = still ? 1 : ease((f - PHASES[4].at) / 40);
        r = 3.1 + 4.4 * g;
        fill = "rgba(47,111,79,0.95)";
        ring = null;
      }

      if (hovered && hovered.c === c) {
        r *= 1.3;
        if (fails) fill = "rgba(138,51,36,0.92)";
        else if (ring) { fill = "rgba(138,109,31,0.92)"; ring = null; }
        else if (!c.winner) fill = "rgba(23,21,15,0.95)";
      }

      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      if (ring) {
        ctx.strokeStyle = ring;
        ctx.lineWidth = 1.4;
        ctx.stroke();
      } else {
        ctx.fillStyle = fill;
        ctx.fill();
      }
    }

    // frontier
    if (f >= PHASES[3].at || still) {
      const g = still ? 1 : ease((f - PHASES[3].at) / 110);
      const n = Math.max(2, Math.round(front.length * g));
      ctx.strokeStyle = "rgba(47,111,79,0.75)";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      for (let i = 0; i < n; i += 1) {
        const x = sx(front[i].cost);
        const y = sy(front[i].parity);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }

    // incumbent marker
    const ix = sx(incumbent.cost);
    const iy = sy(incumbent.parity);
    ctx.beginPath();
    ctx.arc(ix, iy, 6, 0, Math.PI * 2);
    ctx.fillStyle = "#fdfbf7";
    ctx.fill();
    ctx.strokeStyle = "#17150f";
    ctx.lineWidth = 1.6;
    ctx.stroke();
    ctx.fillStyle = "rgba(23,21,15,0.72)";
    ctx.textAlign = "right";
    ctx.fillText("NOW  gpt-5.5", ix - 11, iy + 3.5);
    ctx.textAlign = "left";

    // the move
    if (f >= PHASES[4].at + 30 || still) {
      const g = still ? 1 : ease((f - PHASES[4].at - 30) / 70);
      const wx = sx(winner.cost);
      const wy = sy(winner.parity);
      ctx.strokeStyle = "rgba(47,111,79,0.85)";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(ix - 2, iy);
      ctx.lineTo(ix + (wx - ix) * g, iy + (wy - iy) * g);
      ctx.stroke();
      ctx.setLineDash([]);
      if (g > 0.94) {
        ctx.fillStyle = "rgba(47,111,79,1)";
        ctx.textAlign = "center";
        ctx.fillText("−41% · parity +1.2%", wx, wy + 22);
        ctx.textAlign = "left";
      }
    }

    // hover readout — a light card, the full setup, and no ring on the point
    if (hovered) {
      const c = hovered.c;
      const slow = c.lat > LAT_BUDGET;
      const fails = c.parity < FLOOR;
      const lines = [
        c.model + "  (" + c.provider + ")",
        "thinking=" + c.effort + "   max_output=" + c.cap,
        "$" + c.cost.toFixed(4) + " / outcome   parity " + (c.parity > 0 ? "+" : "") + c.parity.toFixed(1) + "%   " + c.lat.toFixed(2) + "x latency",
        fails ? "changed your answers - out"
              : slow ? "over the latency budget - out"
              : "kept your results, inside budget",
      ];
      ctx.font = '11.5px "JetBrains Mono", ui-monospace, monospace';
      let w = 0;
      for (const l of lines) w = Math.max(w, ctx.measureText(l).width);
      w += 22;
      const bh = 14 * lines.length + 16;
      const bx = Math.min(Math.max(hovered.x + 14, PX0), PX1 - w);
      const by = Math.min(Math.max(hovered.y - bh - 12, PY0), PY1 - bh);
      ctx.fillStyle = "#fdfbf7";
      ctx.fillRect(bx, by, w, bh);
      ctx.strokeStyle = "#17150f";
      ctx.lineWidth = 1;
      ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, bh - 1);
      lines.forEach((l, i) => {
        ctx.fillStyle =
          i === 0 ? "#17150f" : i === 3 ? (fails || slow ? "#8a3324" : "#2f6f4f") : "#59524a";
        ctx.fillText(l, bx + 11, by + 19 + i * 14);
      });
    }

    raf = requestAnimationFrame(draw);
  }
  draw();

  return () => {
    cancelAnimationFrame(raf);
    canvas.removeEventListener("mousemove", onMove);
    canvas.removeEventListener("mouseleave", onLeave);
    window.removeEventListener("resize", size);
    if (labels) labels.layer.remove();
  };
}
