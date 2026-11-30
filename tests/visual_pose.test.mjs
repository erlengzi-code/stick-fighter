import assert from "node:assert/strict";
import test from "node:test";

import { Fighter } from "../src/fighter.js";

function activePose(attack, frame) {
  const fighter = new Fighter(300, 240, 1, "#fff");
  fighter.state = "attack";
  fighter.currentAttack = attack;
  fighter.attackFrame = frame;
  return { pose: fighter._buildSkeleton(), box: fighter.getAttackHitbox() };
}

test("kick feet visually track their mid/low hitboxes", () => {
  const medium = activePose("mediumKick", 4);
  const heavy = activePose("heavyKick", 8);
  assert.ok(medium.pose.footFront[1] < heavy.pose.footFront[1]);
  for (const strike of [medium, heavy]) {
    const footY = 240 + strike.pose.footFront[1];
    assert.ok(footY >= strike.box.y && footY <= strike.box.y + strike.box.h);
  }
});

test("walking alternates the planted and lifted foot", () => {
  const fighter = new Fighter(300, 240, 1, "#fff");
  fighter.state = "walk";
  fighter.animTimer = Math.PI / 20;
  const first = fighter._buildSkeleton();
  fighter.animTimer = Math.PI * 3 / 20;
  const second = fighter._buildSkeleton();
  assert.ok(first.footFront[1] < first.footBack[1]);
  assert.ok(second.footBack[1] < second.footFront[1]);
});
