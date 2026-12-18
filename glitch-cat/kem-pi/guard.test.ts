/**
 * Control run for kem-guard. Each test asserts a rule, including the negatives —
 * a gate that blocks everything is as useless as one that blocks nothing.
 *
 * Run: node --test guard.test.ts
 */
import test from "node:test";
import assert from "node:assert/strict";
import { decide } from "./guard.ts";

test("write/edit: protected paths are blocked", () => {
  for (const path of [".git/config", "/repo/.env", "~/.ssh/id_ed25519", "node_modules/x/y.js", ".pi/settings.json"]) {
    const d = decide("write", { path });
    assert.ok(d && "block" in d, `expected block for ${path}`);
  }
});

test("write/edit: ordinary files pass", () => {
  assert.equal(decide("write", { path: "src/index.ts" }), undefined);
  assert.equal(decide("edit", { path: "notes.md" }), undefined);
});

test("bash: commit without a stamp is refused", () => {
  const d = decide("bash", { command: 'git commit -m "fix the thing"' });
  assert.ok(d && "block" in d);
  assert.match(d.reason, /Verified-by/);
});

test("bash: commit with a stamp passes", () => {
  assert.equal(decide("bash", { command: 'git commit -m "fix' + '\n\nVerified-by: node --test guard.test.ts"' }), undefined);
});

test("bash: destructive commands ask for confirmation", () => {
  for (const cmd of ["rm -rf /tmp/x", "git push --force origin main", "git reset --hard HEAD~3", "sudo systemctl restart x", "chmod 777 .", "dd if=/dev/zero of=/dev/sda"]) {
    const d = decide("bash", { command: cmd });
    assert.ok(d && "confirm" in d, `expected confirm for ${cmd}`);
  }
});

test("bash: ordinary commands pass", () => {
  for (const cmd of ["ls -la", "python3 lane.py", "npm test", "rg 'foo' src/", "git status"]) {
    assert.equal(decide("bash", { command: cmd }), undefined, `expected allow for ${cmd}`);
  }
});

test("other tools are untouched", () => {
  assert.equal(decide("read", { path: ".env" }), undefined);
  assert.equal(decide("glob", { pattern: "**/*.ts" }), undefined);
});
