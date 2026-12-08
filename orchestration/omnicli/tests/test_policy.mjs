import assert from "node:assert/strict";
import { appendFileSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, test } from "node:test";
import * as policy from "../lib/policy.mjs";

const roots = [];
const originalDb = process.env.OMNICLI_DB;
const POLICY_PY_DIGEST_VECTORS = [
  [{}, "44136fa355b3678a"],
  [{ a: 1, b: [1, 2] }, "e6f20bdc3757e5e7"],
  [{ z: { y: 1, x: 2 } }, "8c162cfc05db4cba"],
];

function freshDir() {
  const root = mkdtempSync(join(tmpdir(), "omnicli-policy-"));
  roots.push(root);
  process.env.OMNICLI_DB = join(root, "catalog.db");
  return root;
}

function writePolicy(data) {
  mkdirSync(dirname(policy.policyPath()), { recursive: true });
  writeFileSync(policy.policyPath(), JSON.stringify(data), "utf8");
}

function readPolicy() {
  return JSON.parse(readFileSync(policy.policyPath(), "utf8"));
}

after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
  if (originalDb === undefined) delete process.env.OMNICLI_DB;
  else process.env.OMNICLI_DB = originalDb;
});

test("policyPath and logPath resolve next to OMNICLI_DB", () => {
  const root = freshDir();
  assert.equal(policy.policyPath(), join(root, "policy.json"));
  assert.equal(policy.logPath(), join(root, "policy.log.jsonl"));
  assert.ok(policy.policyPath().startsWith(root));
});

test("policyPath falls back to ~/.local/share/omnicli when OMNICLI_DB is unset", () => {
  delete process.env.OMNICLI_DB;
  try {
    const base = join(homedir(), ".local", "share", "omnicli");
    assert.equal(policy.policyPath(), join(base, "policy.json"));
    assert.equal(policy.logPath(), join(base, "policy.log.jsonl"));
  } finally {
    process.env.OMNICLI_DB = join(freshDir(), "catalog.db");
  }
});

test("load returns isolated defaults when the policy file is missing", () => {
  freshDir();
  const first = policy.load();
  assert.deepEqual(first, {
    version: 1,
    tools: {},
    egress: { allow: [], deny: [], proxy: null, inject: {} },
  });
  first.tools.injected = { enabled: true };
  assert.deepEqual(policy.load().tools, {});
});

test("load returns defaults for corrupt or non-object JSON", () => {
  const root = freshDir();
  writeFileSync(join(root, "policy.json"), "{not json", "utf8");
  assert.deepEqual(policy.load().tools, {});
  assert.equal(policy.load().version, 1);
  writeFileSync(join(root, "policy.json"), "[1, 2]", "utf8");
  assert.deepEqual(policy.load().tools, {});
});

test("load preserves version, tools and egress, and repairs a bad tools section", () => {
  freshDir();
  writePolicy({
    version: 1,
    tools: { a: { enabled: false, at: "2026-01-01T00:00:00Z", contract: "0123456789abcdef" } },
    egress: { allow: ["x"], deny: [], proxy: null, inject: {} },
  });
  const loaded = policy.load();
  assert.equal(loaded.version, 1);
  assert.equal(loaded.tools.a.enabled, false);
  assert.deepEqual(loaded.egress, { allow: ["x"], deny: [], proxy: null, inject: {} });

  writePolicy({ version: 1, tools: ["nope"] });
  assert.deepEqual(policy.load().tools, {});
});

test("save writes complete pretty JSON, replaces atomically and leaves no temp files", () => {
  freshDir();
  const dir = dirname(policy.policyPath());
  mkdirSync(dir, { recursive: true });
  writeFileSync(policy.policyPath(), JSON.stringify({ stale: true }), "utf8");
  policy.save({ version: 1, tools: { t: { enabled: true, note: "café" } } });
  const raw = readFileSync(policy.policyPath(), "utf8");
  assert.ok(raw.endsWith("\n"));
  assert.ok(raw.includes('\n  "version": 1,'));
  assert.ok(raw.includes("café"));
  assert.deepEqual(JSON.parse(raw).tools.t.enabled, true);
  assert.deepEqual(readdirSync(dir).filter((name) => name.startsWith(".policy-")), []);
});

test("save creates a missing parent directory", () => {
  const root = freshDir();
  process.env.OMNICLI_DB = join(root, "deep", "nested", "catalog.db");
  policy.save({ version: 1, tools: {} });
  assert.deepEqual(readPolicy(), { version: 1, tools: {} });
});

test("contractDigest is a deterministic 16-hex sorted-keys SHA-256 prefix", () => {
  const contract = { beta: [1, 2], alpha: { z: 1, a: 2 } };
  const reordered = { alpha: { a: 2, z: 1 }, beta: [1, 2] };
  assert.match(policy.contractDigest(contract), /^[0-9a-f]{16}$/);
  assert.equal(policy.contractDigest(contract), policy.contractDigest(reordered));
  assert.notEqual(policy.contractDigest(contract), policy.contractDigest({ alpha: 1 }));
  for (const [input, expected] of POLICY_PY_DIGEST_VECTORS) {
    assert.equal(policy.contractDigest(input), expected);
  }
});

test("contractDigest treats a missing contract as the empty object", () => {
  assert.equal(policy.contractDigest(), policy.contractDigest({}));
  assert.equal(policy.contractDigest(null), policy.contractDigest({}));
});

test("decide fails closed for missing, disabled and malformed entries", () => {
  freshDir();
  assert.equal(policy.decide("missing"), false);
  assert.equal(policy.decide("missing", true), true);

  writePolicy({
    version: 1,
    tools: {
      on: { enabled: true, at: "2026-01-01T00:00:00Z", contract: "0".repeat(16) },
      off: { enabled: false, at: "2026-01-01T00:00:00Z", contract: "0".repeat(16) },
      stringy: { enabled: "true" },
      empty: {},
      list: [],
    },
  });
  assert.equal(policy.decide("on"), true);
  assert.equal(policy.decide("off", true), false);
  assert.equal(policy.decide("stringy", false), false);
  assert.equal(policy.decide("empty", false), false);
  assert.equal(policy.decide("list", false), false);
});

test("entry returns the stored record or null", () => {
  freshDir();
  assert.equal(policy.entry("missing"), null);
  const record = policy.setEnabled("tool", true, { contract: { a: 1 } });
  assert.deepEqual(policy.entry("tool"), record);
  writePolicy({ version: 1, tools: { bad: "nope" } });
  assert.equal(policy.entry("bad"), null);
});

test("setEnabled writes the record and appends one audit line", () => {
  const root = freshDir();
  const record = policy.setEnabled("tool", true, { contract: { command: "run" }, note: "reviewed" });
  assert.equal(record.enabled, true);
  assert.match(record.at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  assert.equal(record.contract, policy.contractDigest({ command: "run" }));
  assert.equal(record.note, "reviewed");
  assert.deepEqual(readPolicy().tools.tool, record);

  const lines = readFileSync(join(root, "policy.log.jsonl"), "utf8").trim().split("\n");
  assert.equal(lines.length, 1);
  assert.deepEqual(JSON.parse(lines[0]), {
    at: record.at,
    tool: "tool",
    before: null,
    after: true,
    contract: record.contract,
  });

  const flip = policy.setEnabled("tool", false);
  assert.equal(flip.enabled, false);
  assert.equal("note" in flip, false);
  assert.equal(policy.decide("tool", true), false);
  const flipped = JSON.parse(readFileSync(join(root, "policy.log.jsonl"), "utf8").trim().split("\n")[1]);
  assert.equal(flipped.before, true);
  assert.equal(flipped.after, false);
});

test("setEnabled preserves unrelated tools, egress and unknown keys", () => {
  freshDir();
  writePolicy({
    version: 1,
    tools: { keep: { enabled: true, at: "2026-01-01T00:00:00Z", contract: "0".repeat(16) } },
    egress: { allow: ["a.example"], deny: ["b.example"], proxy: "http://127.0.0.1:3128", inject: { K: "v" } },
    extra: { untouched: true },
  });
  policy.setEnabled("new", false);
  const data = readPolicy();
  assert.equal(data.tools.keep.enabled, true);
  assert.deepEqual(data.egress, { allow: ["a.example"], deny: ["b.example"], proxy: "http://127.0.0.1:3128", inject: { K: "v" } });
  assert.deepEqual(data.extra, { untouched: true });
  assert.equal(data.version, 1);
});

test("history reads the audit log newest-last, filters by tool and honours limit", () => {
  freshDir();
  assert.deepEqual(policy.history(), []);
  policy.setEnabled("a", true);
  policy.setEnabled("b", true);
  policy.setEnabled("a", false);

  const all = policy.history();
  assert.deepEqual(all.map((line) => [line.tool, line.after]), [["a", true], ["b", true], ["a", false]]);
  assert.deepEqual(policy.history("a").map((line) => line.after), [true, false]);
  assert.deepEqual(policy.history(null, 2).map((line) => line.tool), ["b", "a"]);
  assert.deepEqual(policy.history("missing"), []);
});

test("history defaults to the last 50 lines and skips corrupt entries", () => {
  freshDir();
  const log = policy.logPath();
  mkdirSync(dirname(log), { recursive: true });
  for (let i = 0; i < 55; i += 1) appendFileSync(log, `${JSON.stringify({ tool: "t", n: i })}\n`, "utf8");
  appendFileSync(log, "not json\n\n[1]\n", "utf8");
  const out = policy.history();
  assert.equal(out.length, 50);
  assert.equal(out[0].n, 5);
  assert.equal(out.at(-1).n, 54);
});

test("disabledIds returns only explicitly disabled tools", () => {
  freshDir();
  writePolicy({
    version: 1,
    tools: {
      on: { enabled: true },
      off: { enabled: false },
      other: { enabled: false },
      malformed: { enabled: "false" },
      junk: null,
    },
  });
  assert.deepEqual([...policy.disabledIds()].sort(), ["off", "other"]);
  assert.equal(policy.disabledIds() instanceof Set, true);
});

test("egress returns safe defaults for a missing or malformed section", () => {
  freshDir();
  assert.deepEqual(policy.egress(), { allow: [], deny: [], proxy: null, inject: {} });
  writePolicy({ version: 1, tools: {}, egress: "nope" });
  assert.deepEqual(policy.egress(), { allow: [], deny: [], proxy: null, inject: {} });
});

test("egress normalizes the configured section", () => {
  freshDir();
  writePolicy({
    version: 1,
    tools: {},
    egress: { allow: ["a.example", 42], deny: "nope", proxy: "", inject: { KEY: 7, k2: "v" } },
  });
  assert.deepEqual(policy.egress(), {
    allow: ["a.example", "42"],
    deny: [],
    proxy: null,
    inject: { KEY: "7", k2: "v" },
  });
  writePolicy({
    version: 1,
    tools: {},
    egress: { allow: [], deny: [], proxy: "http://127.0.0.1:3128", inject: {} },
  });
  assert.equal(policy.egress().proxy, "http://127.0.0.1:3128");
});
