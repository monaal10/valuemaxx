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

import { buildScatter, FLOOR, XL, XR, YB } from "./graph.js";

const SEEDS = [31, 7, 99, 1234, 5, 88, 2026, 41];

test("the winner is the cheapest survivor", () => {
  for (const seed of SEEDS) {
    const { points, win } = buildScatter(seed);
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
  for (const seed of SEEDS) {
    const { points, win } = buildScatter(seed);
    const slow = points.filter((p) => p.kind === "slow");
    assert.equal(slow.length, 2, `seed ${seed}: expected two slow candidates`);
    for (const p of slow) {
      assert.ok(p.x < win.x, `seed ${seed}: a slow candidate was not cheaper than the winner`);
    }
  }
});

test("every candidate is coloured by the same floor that selected the winner", () => {
  for (const seed of SEEDS) {
    const { points } = buildScatter(seed);
    for (const p of points) {
      const failsQuality = p.y > FLOOR;
      assert.equal(
        p.kind === "qfail",
        failsQuality,
        `seed ${seed}: a point below the floor was not drawn as failing`,
      );
    }
  }
});

test("the winner sits clear of the floor it had to hold", () => {
  for (const seed of SEEDS) {
    const { win } = buildScatter(seed);
    assert.ok(
      FLOOR - win.y >= 30,
      `seed ${seed}: winner is ${FLOOR - win.y} from the floor, reads as scraping past`,
    );
  }
});

test("no candidate sits inside a label", () => {
  for (const seed of SEEDS) {
    const { points, labels } = buildScatter(seed);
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
  for (const seed of SEEDS) {
    const { points } = buildScatter(seed);
    for (const p of points) {
      assert.ok(p.x >= XL && p.x <= XR, `seed ${seed}: point outside the x range`);
      assert.ok(p.y >= 40 && p.y <= YB, `seed ${seed}: point outside the y range`);
    }
  }
});

test("the same seed draws the same scatter", () => {
  assert.deepEqual(buildScatter(31).points, buildScatter(31).points);
});
