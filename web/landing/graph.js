// @ts-check
/* The hero scatter's geometry, with no DOM in it.
 *
 * Separated from the drawing so the claims the section makes in words can be
 * asserted directly. Every invariant in graph.test.js has been false on a
 * deployed page at least once, and none of them is visible in a screenshot
 * unless you already know to look.
 */

/**
 * @typedef {object} Shape
 * @property {number} w viewBox width
 * @property {number} h viewBox height
 * @property {number} XL left edge of the plot
 * @property {number} XR right edge
 * @property {number} YT top edge
 * @property {number} YB baseline
 * @property {number} FLOOR the quality floor's y
 * @property {{x: number, y: number}} BASE where the customer is today
 */

/** Wide and short: the shape a desktop column has room for. */
export const LANDSCAPE = {
  w: 880, h: 400, XL: 46, XR: 812, YT: 24, YB: 344, FLOOR: 246,
  BASE: { x: 712, y: 108 },
};

/* A phone gives the plot a third of the width and all the height it wants, so
 * the same data is laid out portrait. Scaling the landscape shape down instead
 * put twenty-two points and six labels in a 335x152 band. */
export const PORTRAIT = {
  w: 560, h: 640, XL: 44, XR: 516, YT: 24, YB: 584, FLOOR: 404,
  BASE: { x: 452, y: 132 },
};

export const XL = LANDSCAPE.XL;
export const XR = LANDSCAPE.XR;
export const YT = LANDSCAPE.YT;
export const YB = LANDSCAPE.YB;
export const FLOOR = LANDSCAPE.FLOOR;
export const BASE = LANDSCAPE.BASE;

/** Clear space a winner needs below it, so it does not read as scraping past. */
const WINNER_CLEARANCE = 34;
/** Horizontal room the winner needs from the slow pair for both to be readable. */
const WINNER_GAP = 82;
/* Below 900px the svg's labels are drawn ~1.9x larger in user units to survive
 * the downscale, so every exclusion box is sized for THAT case. Switching on a
 * media query would leave the geometry wrong for anyone who resizes across it. */
const LABEL_SCALE = 1.9;
/** A dot is r=5.5; the pad keeps a clear gap rather than a touching edge. */
const LABEL_PAD = 9;

/**
 * @typedef {object} Point
 * @property {number} x cost per outcome, left is cheaper
 * @property {number} y answer quality, lower is better
 * @property {"ok" | "slow" | "qfail"} kind
 */

/**
 * @typedef {object} LabelBox
 * @property {string} name
 * @property {number} x0
 * @property {number} x1
 * @property {number} y0
 * @property {number} y1
 * @property {Point | null} owner the point it names, which may sit inside it
 */

/**
 * A seeded generator. A scatter that reshuffles on every reload is a different
 * claim every time and cannot be checked against the copy beside it.
 * @param {number} seed
 * @returns {() => number}
 */
function rng(seed) {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

/**
 * @param {string} name
 * @param {number} cx
 * @param {number} cy
 * @param {number} w
 * @param {number} h
 * @param {Point | null} owner
 * @returns {LabelBox}
 */
function box(name, cx, cy, w, h, owner) {
  return {
    name,
    owner,
    x0: cx - (w * LABEL_SCALE) / 2,
    x1: cx + (w * LABEL_SCALE) / 2,
    y0: cy - (h * LABEL_SCALE) / 2,
    y1: cy + (h * LABEL_SCALE) / 2,
  };
}

/**
 * @param {Point} p
 * @param {readonly LabelBox[]} boxes
 * @returns {boolean}
 */
function hitsALabel(p, boxes) {
  return boxes.some(
    (b) =>
      b.owner !== p &&
      p.x > b.x0 - LABEL_PAD &&
      p.x < b.x1 + LABEL_PAD &&
      p.y > b.y0 - LABEL_PAD &&
      p.y < b.y1 + LABEL_PAD,
  );
}

/**
 * @param {number} seed
 * @param {Shape} [shape]
 * @returns {{ points: Point[], win: Point, slow: Point[], labels: LabelBox[], slowLabel: {x: number, y: number}, shape: Shape }}
 */
export function buildScatter(seed, shape = LANDSCAPE) {
  const { XL, XR, YB, FLOOR, BASE } = shape;
  const rand = rng(seed);

  /** @type {Point[]} */
  const points = [];
  for (let i = 0; i < 26; i++) {
    const t = (i + 0.12 + rand() * 0.76) / 26;
    const x = XL + 34 + t * (XR - XL - 74);
    const span = YB - 100;
    const y = Math.min(
      Math.max(0.26 * span + Math.pow(1 - t, 1.45) * (0.71 * span) + (rand() - 0.5) * (0.2 * span), 56),
      YB - 16,
    );
    /* Leave room around the baseline dot, which is drawn separately. */
    if (Math.abs(x - BASE.x) > 46) points.push({ x, y, kind: "ok" });
  }

  /* ONE definition of survivor. Selecting against a stricter floor than the
     colouring used drew survivors cheaper than the winner and made "the
     cheapest one still standing" false to anyone who looked. */
  const survivors = points.filter((p) => p.y < FLOOR).sort((a, b) => a.x - b.x);
  const slow = survivors.slice(0, 2);
  const win = survivors[2];
  if (win === undefined) throw new Error(`seed ${seed}: fewer than three survivors`);

  for (const p of slow) p.kind = "slow";
  for (const p of points) if (p.y > FLOOR) p.kind = "qfail";

  /* Clearance is a drawing concern, so it moves the winner rather than
     narrowing what counts as passing. */
  if (FLOOR - win.y < WINNER_CLEARANCE) win.y = FLOOR - WINNER_CLEARANCE;

  /* The winner is the cheapest survivor, full stop — picking a different one to
     make room puts cheaper survivors to its left and makes the caption false.
     When it crowds the slow pair, the SLOW ones move cheaper, a direction they
     can go without changing what they mean. */
  for (const p of slow) {
    if (win.x - p.x < WINNER_GAP) {
      p.x = Math.max(win.x - WINNER_GAP - rand() * 34, XL + 34);
    }
  }

  const slowLabel = {
    x: slow.reduce((a, p) => a + p.x, 0) / slow.length,
    y: Math.max(...slow.map((p) => p.y)) + 38,
  };

  const labels = [
    box("TODAY · $2.10", BASE.x, BASE.y - 30, 96, 22, null),
    box("today marker", BASE.x, BASE.y, 30, 30, null),
    box("TOO SLOW", slowLabel.x, slowLabel.y - 2, 66, 20, null),
    box("$1.62", win.x, win.y - 30, 46, 22, win),
    box("winner marker", win.x, win.y, 34, 34, win),
    box("YOUR QUALITY FLOOR", XR - 62, FLOOR - 11, 130, 20, null),
  ];

  /* Labels sit at fixed offsets from the points they name, so a seeded
     candidate lands under one often enough to matter. Push it clear — never
     across the floor, which would silently change what the point means. */
  const anchored = new Set([win, ...slow]);
  for (const p of points) {
    if (anchored.has(p)) continue;
    const top = p.kind === "qfail" ? FLOOR + 8 : 56;
    const bottom = p.kind === "qfail" ? YB - 16 : FLOOR - 8;
    /* Offsets are measured from where the point STARTED. Applying them to the
       current y made the search oscillate — +8 then −8 lands back on the point
       it began at, so a point could sit under a label through all 24 tries. */
    const start = p.y;
    for (let attempt = 0; attempt < 24 && hitsALabel(p, labels); attempt++) {
      const step = 8 * (attempt % 2 === 0 ? 1 : -1) * Math.ceil((attempt + 1) / 2);
      const moved = Math.min(Math.max(start + step, top), bottom);
      /* Pinned against its own side of the floor and still colliding: slide it
         sideways rather than leaving it under the text. */
      if (moved === p.y) p.x = Math.min(Math.max(p.x + 14, XL + 30), XR - 40);
      p.y = moved;
    }
  }

  return { points, win, slow, labels, slowLabel, shape };
}
