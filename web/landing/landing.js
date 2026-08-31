/* The landing page's four moving parts.
 *
 * The scatter, the problem grid and the connector tiles are BUILT here rather
 * than written into index.html: they are 400+ generated elements between them,
 * and hand-maintained markup of that size drifts from the numbers it claims to
 * plot. The markup that carries meaning is in the HTML; the markup that carries
 * a data point is made here.
 */

const PASS = "#1f7a52";
const RUST = "#b3502c";
const FAINT = "#83848a";
const INK = "#16161a";

/* A seeded generator, because a scatter that reshuffles on every reload is a
 * different claim every time and cannot be checked against the copy. */
function rng(seed) {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

/* ---- 1. the search ------------------------------------------------------ */

const STEPS = [
  ["Today", "What you run now, priced by the outcome it earned."],
  ["Search", "It tries other setups on your own traffic — model, prompt, parameters."],
  ["Your limits", "Out goes anything that answers worse than your floor, or slower than your users will wait."],
  ["Winner", "The cheapest one still standing takes over — $1.62 a ticket once all your traffic is on it."],
  ["Rollout", "Your traffic moves to it in stages — then it starts looking again."],
];

const W = 880, H = 400, XL = 46, XR = 812, YT = 24, YB = 344, FLOOR = 246;

const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
/* Below 900px the labels are drawn ~1.9x larger in user units so they survive
   the svg's own downscale, so every exclusion box is sized for THAT case. Using
   the desktop size and switching on a media query would leave the geometry
   wrong for anyone who resizes across the breakpoint. */
const LABEL_SCALE = 1.9;
const box = (cx, cy, w, h) => ({
  x0: cx - (w * LABEL_SCALE) / 2,
  x1: cx + (w * LABEL_SCALE) / 2,
  y0: cy - (h * LABEL_SCALE) / 2,
  y1: cy + (h * LABEL_SCALE) / 2,
});
/* A dot is r=5.5; the pad keeps a clear gap rather than a touching edge. */
const hits = (p, boxes) =>
  boxes.some((b) => p[0] > b.x0 - 9 && p[0] < b.x1 + 9 && p[1] > b.y0 - 9 && p[1] < b.y1 + 9);
const BASE = [712, 108];
const RX = XL + 8, RY = 62;

function buildPlot() {
  const rand = rng(31);
  const raw = [];
  for (let i = 0; i < 26; i++) {
    const t = (i + 0.12 + rand() * 0.76) / 26;
    const x = XL + 34 + t * (XR - XL - 74);
    const y = Math.min(Math.max(92 + Math.pow(1 - t, 1.45) * 244 + (rand() - 0.5) * 68, 56), YB - 16);
    if (Math.abs(x - BASE[0]) > 46) raw.push([x, y]);
  }
  /* One definition of "survivor". This filtered at FLOOR - 26 while cls() below
     classed anything above FLOOR as a survivor, so points in the gap were drawn
     green and cheaper than the winner — which makes "the cheapest one still
     standing" visibly false. */
  const above = raw.filter((p) => p[1] < FLOOR).sort((a, b) => a[0] - b[0]);
  /* The two cheapest survivors are the slow ones, so the latency limit has to
     change the answer rather than confirm it. */
  const slow = new Set(above.slice(0, 2));
  /* The winner is the cheapest survivor, full stop — picking a different one to
     make room would put cheaper survivors to its left and make the caption
     false. When it crowds the slow pair, the SLOW ones move cheaper instead,
     which is a direction they can go without changing what they mean. */
  const win = above[2];
  /* Clearance from the floor is a drawing concern, so it is fixed by moving the
     winner up rather than by excluding it from selection. */
  if (FLOOR - win[1] < 34) win[1] = FLOOR - 34;
  const slowPair = [...slow];
  for (const p of slowPair) {
    if (win[0] - p[0] < 82) p[0] = Math.max(win[0] - 82 - Math.random() * 34, XL + 34);
  }

  /* The labels are drawn at fixed offsets from the points they name, so a
     randomly placed candidate lands on top of one often enough to matter. Each
     label claims a box and any OTHER point inside it is pushed vertically until
     it is clear — never across the quality floor, which would silently change
     what the point means. */
  const slowSeed = [...slow];
  const labelBoxes = [
    box(BASE[0], BASE[1] - 32, 96, 22),
    box(BASE[0], BASE[1], 30, 30),
    box(mean(slowSeed.map((p) => p[0])), Math.max(...slowSeed.map((p) => p[1])) + 36, 66, 20),
    box(win[0], win[1] - 32, 46, 22),
    box(win[0], win[1], 34, 34),
    box(XR - 62, FLOOR - 11, 130, 20),
  ];
  const fixed = new Set([win, ...slow]);
  for (const p of raw) {
    if (fixed.has(p)) continue;
    const ceiling = p[1] > FLOOR ? FLOOR + 8 : 56;
    const floor = p[1] > FLOOR ? YB - 16 : FLOOR - 8;
    for (let attempt = 0; attempt < 24 && hits(p, labelBoxes); attempt++) {
      const step = 8 * (attempt % 2 === 0 ? 1 : -1) * Math.ceil((attempt + 1) / 2);
      const moved = Math.min(Math.max(p[1] + step, ceiling), floor);
      /* Clamped against its own side of the floor and still colliding: slide it
         sideways instead of leaving it under the text. */
      if (moved === p[1]) p[0] = Math.min(Math.max(p[0] + 14, XL + 30), XR - 40);
      p[1] = moved;
    }
  }

  const cls = (p) => {
    if (p[1] > FLOOR) return "cand qfail";
    if (slow.has(p)) return "cand lfail";
    return "cand ok" + (p === win ? " isw" : "");
  };

  const dots = raw
    .map((p, i) => `<circle class="${cls(p)}" cx="${p[0].toFixed(0)}" cy="${p[1].toFixed(0)}" r="5.5" style="transition-delay:${i * 46}ms"/>`)
    .join("");

  const slowPts = [...slow];
  const slowX = slowPts.reduce((a, p) => a + p[0], 0) / slowPts.length;
  const slowY = Math.max(...slowPts.map((p) => p[1])) + 38;
  const strikes = slowPts
    .map((p) => `<g><line x1="${p[0] - 6}" y1="${p[1] - 6}" x2="${p[0] + 6}" y2="${p[1] + 6}" stroke="${RUST}" stroke-width="1.4"/><line x1="${p[0] + 6}" y1="${p[1] - 6}" x2="${p[0] - 6}" y2="${p[1] + 6}" stroke="${RUST}" stroke-width="1.4"/></g>`)
    .join("");

  const ramp = [["1%", 9], ["5%", 22], ["25%", 48], ["100%", 88]]
    .map(([lab, h], i) =>
      `<g class="rmp" style="transition-delay:${i * 260}ms"><rect x="${RX + i * 44}" y="${RY + 92 - h}" width="30" height="${h}" fill="${PASS}" rx="1.5"/><text x="${RX + 15 + i * 44}" y="${RY + 108}" text-anchor="middle" class="gl" fill="${FAINT}">${lab}</text></g>`)
    .join("");

  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="A scatter of candidate setups, priced against quality, with the cheapest one that holds your limits marked.">
    <line class="ax" x1="${XL}" y1="${YB}" x2="${XR}" y2="${YB}" stroke="${INK}" stroke-opacity="0.26" stroke-dasharray="1 4"/>
    <line class="ax" x1="${XL}" y1="${YT}" x2="${XL}" y2="${YB}" stroke="${INK}" stroke-opacity="0.26" stroke-dasharray="1 4"/>
    <text class="ax axl" x="${XR}" y="${YB + 30}" text-anchor="end">COST PER OUTCOME  →</text>
    <text class="ax axl" x="${XL}" y="${YT - 9}">↑  ANSWER QUALITY</text>
    <g class="floor">
      <line x1="${XL}" y1="${FLOOR}" x2="${XR}" y2="${FLOOR}" stroke="${RUST}" stroke-opacity="0.5" stroke-dasharray="6 5"/>
      <text x="${XR}" y="${FLOOR - 9}" text-anchor="end" class="gl" fill="${RUST}">YOUR QUALITY FLOOR</text>
    </g>
    ${dots}
    <g class="strikes">${strikes}<text x="${slowX.toFixed(0)}" y="${slowY.toFixed(0)}" text-anchor="middle" class="gl" fill="${RUST}">TOO SLOW</text></g>
    <g class="base">
      <circle cx="${BASE[0]}" cy="${BASE[1]}" r="8" fill="${INK}"/>
      <text x="${BASE[0]}" y="${BASE[1] - 30}" text-anchor="middle" class="gl" fill="${INK}">TODAY · $2.10</text>
    </g>
    <g class="win">
      <circle class="ring" cx="${win[0].toFixed(0)}" cy="${win[1].toFixed(0)}" r="9" fill="none" stroke="${PASS}" stroke-width="1.5"/>
      <circle cx="${win[0].toFixed(0)}" cy="${win[1].toFixed(0)}" r="8" fill="${PASS}"/>
      <text x="${win[0].toFixed(0)}" y="${(win[1] - 30).toFixed(0)}" text-anchor="middle" class="gl" fill="${PASS}">$1.62</text>
    </g>
    <g class="ramp">
      <rect x="${RX - 16}" y="${RY - 26}" width="200" height="150" fill="var(--vmx-ground)" stroke="${INK}" stroke-opacity="0.12" rx="8"/>
      <text x="${RX}" y="${RY - 8}" class="gl" fill="${FAINT}">SHARE OF YOUR TRAFFIC</text>
      ${ramp}
    </g>
  </svg>`;
}

function startSearch() {
  const viz = document.getElementById("viz");
  const rail = document.getElementById("rail");
  const caps = document.getElementById("caps");
  const plot = document.getElementById("plot");
  const fall = document.getElementById("fall");
  const delta = document.getElementById("delta");
  if (!viz || !rail || !caps || !plot || !fall || !delta) return;

  rail.innerHTML = STEPS.map(([n]) => `<li class="stp"><span class="dot"></span>${n}</li>`).join("");
  caps.innerHTML = STEPS.map(([, c]) => `<p class="cap">${c}</p>`).join("");
  plot.innerHTML = buildPlot();

  const stps = [...rail.children];
  const capEls = [...caps.children];

  /* The number runs off its own clock across the whole cycle rather than
     stepping with one phase, so it is always moving while the search is up. */
  const SPAN = 17800, TOP = 2.1, LOW = 1.62;
  let t0 = performance.now();
  setInterval(() => {
    const t = Math.min((performance.now() - t0) / SPAN, 1);
    fall.textContent = "$" + (TOP - (TOP - LOW) * (1 - Math.pow(1 - t, 1.25))).toFixed(2);
  }, 140);

  const beats = [[1, 2700], [2, 3300], [3, 4400], [4, 3400], [5, 4200], [0, 900]];
  let i = 0;
  const tick = () => {
    const [p, hold] = beats[i];
    viz.dataset.phase = String(p);
    stps.forEach((el, k) => el.classList.toggle("on", k === p - 1));
    capEls.forEach((el, k) => el.classList.toggle("on", k === p - 1));
    if (p === 5) setTimeout(() => delta.classList.add("on"), 2300);
    /* The wrap is the one moment the figure jumps back up, so it goes out with
       the graph rather than snapping in place beside it. */
    if (p === 0) { delta.classList.remove("on"); fall.classList.add("rewind"); }
    else fall.classList.remove("rewind");
    if (p === 1) t0 = performance.now();
    i = (i + 1) % beats.length;
    setTimeout(tick, hold);
  };
  tick();
}

/* ---- 2. the problem grid ------------------------------------------------ */

const PROB_CAPS = [
  'Last month your model calls came to <span class="m">$82,400</span>. On your bill that is one line.',
  'It was <span class="m">2,412</span> separate calls, each one either worth making or not.',
  'Some booked a meeting. <em>Some produced nothing at all.</em>',
  "Nothing you have today tells you which was which — or that a cheaper model would have booked just as many.",
];

function startProblem() {
  const grid = document.getElementById("prob");
  const caps = document.getElementById("prob-caps");
  const leg = document.getElementById("prob-leg");
  if (!grid || !caps || !leg) return;

  const rand = rng(7);
  grid.innerHTML = Array.from({ length: 400 }, () =>
    `<i class="${rand() < 0.38 ? "nil" : "earn"}" style="transition-delay:${Math.floor(rand() * 620)}ms"></i>`).join("");
  caps.innerHTML = PROB_CAPS.map((c) => `<p class="pcap">${c}</p>`).join("");
  const capEls = [...caps.children];

  const beats = [[1, 2600], [2, 3200], [3, 3600], [4, 3800]];
  let i = 0;
  const tick = () => {
    const [p, hold] = beats[i];
    grid.dataset.p = String(p);
    capEls.forEach((el, k) => el.classList.toggle("on", k === p - 1));
    leg.classList.toggle("on", p === 3);
    i = (i + 1) % beats.length;
    setTimeout(tick, hold);
  };
  tick();
}

/* ---- 3. the two calls --------------------------------------------------- */

function buildFlow() {
  return `<svg viewBox="0 0 900 236" role="img" aria-label="Your app calls valuemaxx, which forwards to your provider; outcomes arrive separately from your own code or from an app you already use.">
    <g class="node">
      <rect x="18" y="52" width="130" height="52" rx="9" fill="none" stroke="rgba(255,255,255,0.30)"/>
      <text x="83" y="83" text-anchor="middle" class="nl">YOUR APP</text>
    </g>
    <g class="node vmx">
      <rect x="400" y="46" width="100" height="64" rx="9" fill="${PASS}" fill-opacity="0.16" stroke="${PASS}"/>
      <text x="450" y="83" text-anchor="middle" class="nl" fill="#7fe0b0">valuemaxx</text>
    </g>
    <g class="node">
      <rect x="752" y="52" width="130" height="52" rx="9" fill="none" stroke="rgba(255,255,255,0.30)"/>
      <text x="817" y="83" text-anchor="middle" class="nl">YOUR PROVIDER</text>
    </g>
    <line x1="148" y1="78" x2="400" y2="78" stroke="rgba(255,255,255,0.16)"/>
    <line x1="500" y1="78" x2="752" y2="78" stroke="rgba(255,255,255,0.16)"/>
    <line x1="148" y1="106" x2="752" y2="106" stroke="rgba(255,255,255,0.10)" stroke-dasharray="3 4"/>
    <path d="M 265 186 C 265 150 350 118 424 112" fill="none" stroke="rgba(255,255,255,0.14)" stroke-dasharray="4 5"/>
    <path d="M 635 186 C 635 150 550 118 476 112" fill="none" stroke="rgba(255,255,255,0.14)" stroke-dasharray="4 5"/>
    <g class="node">
      <rect x="150" y="188" width="230" height="42" rx="9" fill="none" stroke="rgba(255,255,255,0.24)" stroke-dasharray="4 4"/>
      <text x="265" y="207" text-anchor="middle" class="fl" fill="rgba(233,230,223,0.78)">FROM YOUR OWN CODE</text>
      <text x="265" y="221" text-anchor="middle" class="fl">one line where it happens</text>
    </g>
    <g class="node">
      <rect x="520" y="188" width="230" height="42" rx="9" fill="none" stroke="rgba(255,255,255,0.24)" stroke-dasharray="4 4"/>
      <text x="635" y="207" text-anchor="middle" class="fl" fill="rgba(233,230,223,0.78)">FROM AN APP YOU ALREADY USE</text>
      <text x="635" y="221" text-anchor="middle" class="fl">connect it once, we listen</text>
    </g>
    <circle class="pk" r="4.5" fill="#7fe0b0" style="offset-path:path('M 148 78 L 400 78');animation-delay:.9s"/>
    <circle class="pk" r="4.5" fill="#7fe0b0" style="offset-path:path('M 500 78 L 752 78');animation-delay:2s"/>
    <circle class="pk" r="4.5" fill="#e9e6df" style="offset-path:path('M 752 106 L 148 106');animation-delay:3.1s"/>
    <circle class="pk" r="5" fill="#7fe0b0" style="offset-path:path('M 265 186 C 265 150 350 118 424 112');animation-delay:5.4s"/>
    <circle class="pk" r="5" fill="#7fe0b0" style="offset-path:path('M 635 186 C 635 150 550 118 476 112');animation-delay:6.7s"/>
    <text x="274" y="42" text-anchor="middle" class="fl">the call, one line changed</text>
    <text x="817" y="130" text-anchor="middle" class="fl">on your own key, untouched</text>
    <text x="450" y="160" text-anchor="middle" class="fl fl-late">either one — minutes, or days, later</text>
  </svg>`;
}

/* ---- 4. the console screen and the connector marks ---------------------- */

const CAND = [
  ["claude-sonnet-5", "effort=high · max 2048", "$2.10", "incumbent", false],
  ["claude-sonnet-5", "effort=med · max 2048", "$1.94", "beaten", false],
  ["gpt-5.5-mini", "effort=med · max 1024", "$1.71", "beaten", false],
  ["claude-haiku-4-5", "effort=low · max 1024", "$1.62", "live · 100%", true],
];

function buildFrame() {
  const rand = rng(11);
  const rows = CAND.map(([m, c, p, v, won], i) =>
    `<div class="fr-row" style="animation-delay:${1400 + i * 1450}ms"><span class="m">${m}</span><span class="m fr-cfg">${c}</span><span class="m fr-price${won ? " won" : " beat"}">${p}</span><span class="m fr-verd${won ? " won" : ""}">${v}</span></div>`).join("");
  const trend = Array.from({ length: 25 }, (_, i) => {
    const h = 40 + rand() * 36;
    const late = i >= 18;
    return `<div class="fr-bar${late ? " late" : ""}" style="height:${h.toFixed(0)}%;animation-delay:${1000 + i * 54}ms${late ? `,${5200 + (i - 18) * 110}ms` : ""}"></div>`;
  }).join("");
  const ramp = [4, 9, 19, 32].map((h, i) =>
    `<div class="fr-rb" style="height:${h}px;animation-delay:${4600 + i * 760}ms"></div>`).join("");

  return `<div class="fr-chrome"><span></span><span></span><span class="m">valuemaxx · support reply</span></div>
    <div class="fr-body">
      <p class="k">Spend, last 30 days</p>
      <div class="fr-top">
        <span class="fig fr-fig settled">$3,910</span>
        <span class="fr-tickets"><span class="m">2,412 tickets</span><span class="k">resolved</span></span>
        <span class="fr-rollout"><span class="k">Rollout</span><span class="fr-ramp">${ramp}</span></span>
      </div>
      <div class="fr-head"><span class="k">What it tried, on your own traffic</span><span class="k">floor −3.0% · budget 1.05×</span></div>
      ${rows}
      <div class="fr-head fr-head-2"><span class="k">Cost per ticket, by day</span><span class="k">rollout began 2 days ago</span></div>
      <div class="fr-trend">${trend}</div>
    </div>`;
}

const CONNECTORS = [
  ["stripe", "#635BFF", "M13.976 9.15c-2.172-.806-3.356-1.426-3.356-2.409 0-.831.683-1.305 1.901-1.305 2.227 0 4.515.858 6.09 1.631l.89-5.494C18.252.975 15.697 0 12.165 0 9.667 0 7.589.654 6.104 1.872 4.56 3.147 3.757 4.992 3.757 7.218c0 4.039 2.467 5.76 6.476 7.219 2.585.92 3.445 1.574 3.445 2.583 0 .98-.84 1.545-2.354 1.545-1.875 0-4.965-.921-6.99-2.109l-.9 5.555C5.175 22.99 8.385 24 11.714 24c2.641 0 4.843-.624 6.328-1.813 1.664-1.305 2.525-3.236 2.525-5.732 0-4.128-2.524-5.851-6.594-7.305h.003z"],
  ["hubspot", "#FF7A59", "M18.164 7.93V5.084a2.198 2.198 0 001.267-1.978v-.067A2.2 2.2 0 0017.238.845h-.067a2.2 2.2 0 00-2.193 2.193v.067a2.196 2.196 0 001.252 1.973l.013.006v2.852a6.22 6.22 0 00-2.969 1.31l.012-.01-7.828-6.095A2.497 2.497 0 104.3 4.656l-.012.006 7.697 5.991a6.176 6.176 0 00-1.038 3.446c0 1.343.425 2.588 1.147 3.607l-.013-.02-2.342 2.343a1.968 1.968 0 00-.58-.095h-.002a2.033 2.033 0 102.033 2.033 1.978 1.978 0 00-.1-.595l.005.014 2.317-2.317a6.247 6.247 0 104.782-11.134l-.036-.005zm-.964 9.378a3.206 3.206 0 113.215-3.207v.002a3.206 3.206 0 01-3.207 3.207z"],
  ["zendesk", "#78A300", "M12.914 2.904V16.29L24 2.905H12.914zM0 2.906C0 5.966 2.483 8.45 5.543 8.45s5.542-2.484 5.543-5.544H0zm11.086 4.807L0 21.096h11.086V7.713zm7.37 7.84c-3.063 0-5.542 2.48-5.542 5.543H24c0-3.06-2.48-5.543-5.543-5.543z"],
  ["salesforce", "#00A1E0", "M10.006 5.415a4.195 4.195 0 013.045-1.306c1.56 0 2.954.9 3.69 2.205.63-.3 1.35-.45 2.1-.45 2.85 0 5.159 2.34 5.159 5.22s-2.31 5.22-5.176 5.22c-.345 0-.69-.044-1.02-.104a3.75 3.75 0 01-3.3 1.95c-.6 0-1.155-.15-1.65-.375A4.314 4.314 0 018.88 20.4a4.302 4.302 0 01-4.05-2.82c-.27.062-.54.076-.825.076-2.204 0-4.005-1.8-4.005-4.05 0-1.5.811-2.805 2.01-3.51-.255-.57-.39-1.2-.39-1.846 0-2.58 2.1-4.65 4.65-4.65 1.53 0 2.85.705 3.72 1.8"],
  ["linear", "#5E6AD2", "M2.886 4.18A11.982 11.982 0 0 1 11.99 0C18.624 0 24 5.376 24 12.009c0 3.64-1.62 6.903-4.18 9.105L2.887 4.18ZM1.817 5.626l16.556 16.556c-.524.33-1.075.62-1.65.866L.951 7.277c.247-.575.537-1.126.866-1.65ZM.322 9.163l14.515 14.515c-.71.172-1.443.282-2.195.322L0 11.358a12 12 0 0 1 .322-2.195Zm-.17 4.862 9.823 9.824a12.02 12.02 0 0 1-9.824-9.824Z"],
  ["shopify", "#7AB55C", "M15.337 23.979l7.216-1.561s-2.604-17.613-2.625-17.73c-.018-.116-.114-.192-.211-.192s-1.929-.136-1.929-.136-1.275-1.274-1.439-1.411c-.045-.037-.075-.057-.121-.074l-.914 21.104h.023zM11.71 11.305s-.81-.424-1.774-.424c-1.447 0-1.504.906-1.504 1.141 0 1.232 3.24 1.715 3.24 4.629 0 2.295-1.44 3.76-3.406 3.76-2.354 0-3.54-1.465-3.54-1.465l.646-2.086s1.245 1.066 2.28 1.066c.675 0 .975-.545.975-.932 0-1.619-2.654-1.694-2.654-4.359-.034-2.237 1.571-4.416 4.827-4.416 1.257 0 1.875.361 1.875.361l-.945 2.715-.02.01zM11.17.83c.136 0 .271.038.405.135-.984.465-2.064 1.639-2.508 3.992-.656.213-1.293.405-1.889.578C7.697 3.75 8.951.84 11.17.84V.83zm1.235 2.949v.135c-.754.232-1.583.484-2.394.736.466-1.777 1.333-2.645 2.085-2.971.193.501.309 1.176.309 2.1zm.539-2.234c.694.074 1.141.867 1.429 1.755-.349.114-.735.231-1.158.366v-.252c0-.752-.096-1.371-.271-1.871v.002zm2.992 1.289c-.02 0-.06.021-.078.021s-.289.075-.714.21c-.423-1.233-1.176-2.37-2.508-2.37h-.115C12.135.209 11.669 0 11.265 0 8.159 0 6.675 3.877 6.21 5.846c-1.194.365-2.063.636-2.16.674-.675.213-.694.232-.772.87-.075.462-1.83 14.063-1.83 14.063L15.009 24l.927-21.166z"],
  ["intercom", "#1F8DED", "M21 0H3C1.343 0 0 1.343 0 3v18c0 1.658 1.343 3 3 3h18c1.658 0 3-1.342 3-3V3c0-1.657-1.342-3-3-3zm-5.801 4.399c0-.44.36-.8.802-.8.44 0 .8.36.8.8v10.688c0 .442-.36.801-.8.801-.443 0-.802-.359-.802-.801V4.399zM11.2 3.994c0-.44.357-.799.8-.799s.8.359.8.799v11.602c0 .44-.357.8-.8.8s-.8-.36-.8-.8V3.994zm-4 .405c0-.44.359-.8.799-.8.443 0 .802.36.802.8v10.688c0 .442-.36.801-.802.801-.44 0-.799-.359-.799-.801V4.399zM3.199 6c0-.442.36-.8.802-.8.44 0 .799.358.799.8v7.195c0 .441-.359.8-.799.8-.443 0-.802-.36-.802-.8V6zM20.52 18.202c-.123.105-3.086 2.593-8.52 2.593-5.433 0-8.397-2.486-8.521-2.593-.335-.288-.375-.792-.086-1.128.285-.334.79-.375 1.125-.09.047.041 2.693 2.211 7.481 2.211 4.848 0 7.456-2.186 7.479-2.207.334-.289.839-.25 1.128.086.289.336.25.84-.086 1.128zm.281-5.007c0 .441-.36.8-.801.8-.441 0-.801-.36-.801-.8V6c0-.442.361-.8.801-.8.441 0 .801.357.801.8v7.195z"],
];

const PHASES = [
  ["Today", "We price what you already run by the outcome it earned, not by tokens."],
  ["Search", "Other setups are tried on your own traffic — model, prompt, parameters."],
  ["Your limits", "Out goes anything that answers worse than your floor, or slower than your users will wait."],
  ["Winner", "The cheapest one still standing is the one that takes over."],
  ["Rollout", "Your traffic moves to it in stages, and the search starts again."],
];

function buildStatic() {
  const flow = document.getElementById("flow");
  if (flow) flow.innerHTML = buildFlow();

  const conns = document.getElementById("conns");
  if (conns) {
    conns.innerHTML = CONNECTORS.map(([name, colour, d]) =>
      `<div class="conn"><svg viewBox="0 0 24 24" width="21" height="21" fill="${colour}" aria-hidden="true"><path d="${d}"/></svg><span class="conn-name">${name}</span></div>`).join("");
  }

  const phases = document.getElementById("phases");
  if (phases) {
    phases.innerHTML = PHASES.map(([n, d], i) =>
      `<li class="ph"><span class="k">${String(i + 1).padStart(2, "0")}</span><h4>${n}</h4><p>${d}</p></li>`).join("");
  }

  const frame = document.getElementById("frame");
  if (frame) frame.innerHTML = buildFrame();
}

/* ---- wiring ------------------------------------------------------------- */

function main() {
  buildStatic();
  startSearch();
  startProblem();

  const brand = document.getElementById("brand");
  const hero = document.getElementById("hero");
  const stage = document.getElementById("stage");
  /* The graph takes the screen over across the first 620px of scroll, then the
     stage releases and the page carries on underneath it. */
  const GROW = 620;
  const wide = window.matchMedia("(min-width: 901px)");
  if (brand && hero && stage) {
    const onScroll = () => {
      const y = window.scrollY;
      brand.classList.toggle("tight", y > 90);
      hero.style.setProperty("--p", wide.matches ? String(Math.min(Math.max(y / GROW, 0), 1)) : "0");
    };
    wide.addEventListener("change", onScroll);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* Sections start when they arrive, once, and at the MIDDLE of the frame:
     firing on any intersection made the console screen play while it was still
     a sliver at the bottom of the window. */
  const gated = document.querySelectorAll(".frame, .flow, .phases");
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        e.target.classList.add("go");
        io.unobserve(e.target);
      }
    }, { rootMargin: "-25% 0px -25% 0px", threshold: 0 });
    gated.forEach((el) => io.observe(el));
  } else {
    gated.forEach((el) => el.classList.add("go"));
  }

  /* The console screen replays; the settled spend figure does not, because a
     screen whose headline number vanishes on a cycle reads as broken. */
  const frame = document.getElementById("frame");
  if (frame) {
    const replay = () => {
      frame.classList.remove("run");
      void frame.offsetWidth;
      frame.classList.add("run");
    };
    const io2 = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        replay();
        setInterval(replay, 11800);
        io2.disconnect();
      }
    }, { rootMargin: "-25% 0px -25% 0px", threshold: 0 });
    io2.observe(frame);
  }
}

main();
