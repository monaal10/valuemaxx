/* The hero scatter makes four claims in words. These assert the geometry keeps
 * them, because every one of them has been false on a deployed page:
 *
 *  - "the cheapest one still standing takes over" was false when the winner was
 *    selected against a different floor than the colouring used, so survivors
 *    cheaper than the winner were drawn green;
 *  - it was false again when a first attempt at spacing picked a different
 *    winner to make room;
 *  - "too slow" and "today · $2.10" sat on top of candidate points, because the
 *    points are seeded and the labels are drawn at fixed offsets.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { buildScatter, LANDSCAPE, PORTRAIT } from "./graph.js";

const SEEDS = [31, 7, 99, 1234, 5, 88, 2026, 41];
/* A phone lays the same data out portrait, so both shapes have to keep every
 * claim — a plot that only holds at one width is a plot that will not. */
const SHAPES = [["landscape", LANDSCAPE], ["portrait", PORTRAIT]];

test("the winner is the cheapest survivor", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { points, win } = buildScatter(seed, shape);
    const cheaperSurvivors = points.filter(
      (p) => p.kind === "ok" && p !== win && p.x < win.x,
    );
    assert.deepEqual(
      cheaperSurvivors.map((p) => Math.round(p.x)),
      [],
      `seed ${seed}: survivors cheaper than the winner`,
    );
  }
});

test("the two slow ones are cheaper than the winner, so the limit changed the answer", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { points, win } = buildScatter(seed, shape);
    const slow = points.filter((p) => p.kind === "slow");
    assert.equal(slow.length, 2, `seed ${seed}: expected two slow candidates`);
    for (const p of slow) {
      assert.ok(p.x < win.x, `seed ${seed}: a slow candidate was not cheaper than the winner`);
    }
  }
});

test("every candidate is coloured by the same floor that selected the winner", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { points } = buildScatter(seed, shape);
    for (const p of points) {
      const failsQuality = p.y > shape.FLOOR;
      assert.equal(
        p.kind === "qfail",
        failsQuality,
        `seed ${seed}: a point below the floor was not drawn as failing`,
      );
    }
  }
});

test("the winner sits clear of the floor it had to hold", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { win } = buildScatter(seed, shape);
    assert.ok(
      shape.FLOOR - win.y >= 30,
      `seed ${seed}: winner is ${shape.FLOOR - win.y} from the floor, reads as scraping past`,
    );
  }
});

test("no candidate sits inside a label", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { points, labels } = buildScatter(seed, shape);
    for (const label of labels) {
      for (const p of points) {
        if (label.owner === p) continue;
        const inside =
          p.x > label.x0 - 9 && p.x < label.x1 + 9 && p.y > label.y0 - 9 && p.y < label.y1 + 9;
        assert.ok(
          !inside,
          `seed ${seed}: a point sits under "${label.name}"`,
        );
      }
    }
  }
});

test("every candidate stays inside the plot", () => {
  for (const [, shape] of SHAPES) for (const seed of SEEDS) {
    const { points } = buildScatter(seed, shape);
    for (const p of points) {
      assert.ok(p.x >= shape.XL && p.x <= shape.XR, `seed ${seed}: point outside the x range`);
      assert.ok(p.y >= 40 && p.y <= shape.YB, `seed ${seed}: point outside the y range`);
    }
  }
});

test("the same seed draws the same scatter", () => {
  assert.deepEqual(buildScatter(31).points, buildScatter(31).points);
});
