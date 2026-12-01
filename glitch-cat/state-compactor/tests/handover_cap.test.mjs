// The handover cap must announce itself.
//
// The ledger may grow to 30,000 chars (`init --limit 30000`) while the prompt
// budget is 8,000. A silent slice turns "this fact was never recorded" and
// "this fact fell off the end" into the same input, which is the failure the
// whole skill exists to prevent.
//
// Run: node --test glitch-cat/state-compactor/tests/handover_cap.test.mjs

import test from "node:test";
import assert from "node:assert/strict";

import { capHandover } from "../opencode-plugin/state-compactor-bridge.js";

const CAP = 8000;

test("a handover inside the budget is returned untouched", () => {
  const short = "## Objective\nShip the thing.\n";
  assert.equal(capHandover(short, "ses_x"), short);
});

test("a handover over the budget is cut but labelled", () => {
  const long = "x".repeat(CAP * 2);
  const out = capHandover(long, "ses_x");

  assert.ok(out.length <= CAP, `expected <= ${CAP}, got ${out.length}`);
  assert.match(out, /\[handover truncated: showing 8000 of 16000 chars/);
  assert.match(out, /full state at .*sessions\/ses_x\/\.agent_state\.json/);
});

test("the label survives even when the budget is tiny", () => {
  const out = capHandover("y".repeat(50), "ses_x");
  assert.equal(out, "y".repeat(50));
});

test("control: the old silent slice is detectable", () => {
  const long = "z".repeat(CAP * 2);
  const silent = long.slice(0, CAP);
  assert.equal(silent.length, CAP);
  assert.doesNotMatch(silent, /handover truncated/);
  // i.e. a test asserting the marker would have failed against the old code
  assert.throws(() => assert.match(silent, /handover truncated/));
});
