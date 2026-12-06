// Unit test for glitch-cat/kem-mode/opencode-plugin/kem-mode.js
//
// Plain node, no framework: `node glitch-cat/kem-mode/tests/kem_mode_plugin.test.mjs`.
// The plugin does its work in `setup(ctx)`, so the test builds a fake ctx whose
// `session.hook(name, fn)` captures both `prompt` and `context` handlers, calls
// setup, then invokes the captured hooks. Nothing here needs OpenCode to be running.
//
// principle: a-gate-is-code-that-can-fail — changed: setup() registers both
// hooks and the test executes them end-to-end, including JIT name-to-context.

import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import plugin from "../opencode-plugin/kem-mode.js";

const MARKER = "[kem mode]";
const CITATION = "principle: <slug> — changed: <decision>";

let failed = 0;

function check(name, ok, detail = "") {
  if (ok) {
    console.log(`PASS  ${name}`);
    return;
  }
  failed += 1;
  console.log(`FAIL  ${name}${detail ? ` — ${detail}` : ""}`);
}

function show(value) {
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

const dir = await mkdtemp(join(tmpdir(), "kem-mode-test-"));
const firstLog = join(dir, "injections.jsonl");
process.env.KEM_MODE_LOG = firstLog;
delete process.env.KEM_MODE_OFF;
delete process.env.KEM_MODE_SKILLS_ROOT;

// --- capture hooks registered by setup() -----------------------------------
const hooks = new Map();
const ctx = {
  session: {
    hook(name, fn) {
      hooks.set(name, fn);
      return () => {};
    },
  },
};

await plugin.setup(ctx);
const promptHandler = hooks.get("prompt");
const contextHandler = hooks.get("context");

// --- case 0: hooks registered during setup, not by a server stub -----------
check("plugin id is kem-mode", plugin.id === "kem-mode", show(plugin.id));
check("setup registers a context hook", typeof contextHandler === "function", typeof contextHandler);
check("setup registers a prompt hook", typeof promptHandler === "function", typeof promptHandler);
check("no server export (server would never run setup)", plugin.server === undefined, typeof plugin.server);

// --- case 1: preamble shape ------------------------------------------------
const first = [];
await contextHandler({ system: first });
const preamble = typeof first[0]?.text === "string" ? first[0].text : "";

check("preamble is one text part", first.length === 1 && first[0]?.type === "text", show(first));
check("preamble starts with the marker", preamble.startsWith(MARKER), show(preamble.slice(0, 24)));
check("preamble carries the citation form", preamble.includes(CITATION), show(preamble));
check(
  "preamble names readResource through omnicli",
  preamble.includes('readResource("kem-mode", "principles/<slug>.md")') && /omnicli/i.test(preamble),
  show(preamble),
);
check("preamble is at most 4 lines", preamble.split("\n").length <= 4, `${preamble.split("\n").length} lines`);

// --- case 2: idempotent injection -----------------------------------------
const dedupe = [];
await contextHandler({ system: dedupe });
check("first call pushes exactly 1 part", dedupe.length === 1, `got ${dedupe.length}`);
await contextHandler({ system: dedupe });
check("second call pushes 0 (dedupe)", dedupe.length === 1, `got ${dedupe.length}`);

// --- case 3: KEM_MODE_OFF=1 disables injection -----------------------------
process.env.KEM_MODE_OFF = "1";
try {
  const off = [];
  await contextHandler({ system: off });
  check("KEM_MODE_OFF=1 pushes 0 parts", off.length === 0, `got ${off.length}`);
} finally {
  delete process.env.KEM_MODE_OFF;
}

// --- case 4: a non-array event.system does not throw -----------------------
let threw = null;
for (const bad of [undefined, null, {}, "nope", { system: "nope" }, { system: {} }, { system: 42 }]) {
  try {
    await contextHandler(bad);
  } catch (error) {
    threw = threw || error;
  }
}
check("non-array event.system does not throw", threw === null, threw?.message);

// --- case 5: one log line per plugin process -------------------------------
const secondLog = join(dir, "case5.jsonl");
process.env.KEM_MODE_LOG = secondLog;
hooks.clear();
await plugin.setup(ctx);
const freshPrompt = hooks.get("prompt");
const freshContext = hooks.get("context");
await freshContext({ system: [] });

let rows = [];
try {
  rows = (await readFile(secondLog, "utf8"))
    .split("\n")
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line));
} catch (error) {
  rows = [];
  check("log file is readable", false, error.message);
}

check("one log line is appended", rows.length === 1, `got ${rows.length}`);
const row = rows[0] || {};
check("log row has the marker", row.marker === MARKER, show(row.marker));
check("log row has an ISO ts", typeof row.ts === "string" && !Number.isNaN(Date.parse(row.ts)), show(row.ts));
check("log row tags harness as opencode", row.harness === "opencode", show(row.harness));
check("log row records kind=preamble", row.kind === "preamble", show(row.kind));

await freshContext({ system: [] });
let afterRepeat = [];
try {
  afterRepeat = (await readFile(secondLog, "utf8")).split("\n").filter((l) => l.trim());
} catch {
  afterRepeat = [];
}
check("a repeat call in the same process appends nothing", afterRepeat.length === 1, `got ${afterRepeat.length}`);

// --- case 6: JIT name-to-context injection via prompt + context ------------
const jitLog = join(dir, "case6-jit.jsonl");
process.env.KEM_MODE_LOG = jitLog;
hooks.clear();
await plugin.setup(ctx);
const jitPrompt = hooks.get("prompt");
const jitContext = hooks.get("context");

// Negative control: everyday prose must not trigger single-word skills.
await jitPrompt({
  sessionID: "ses-jit",
  messageID: "msg-neg",
  prompt: { text: "debug the memory leak and email verification flow" },
});
const negSystem = [];
await jitContext({ sessionID: "ses-jit", system: negSystem });
check("negative control injects only preamble (no JIT)", negSystem.length === 1, `got ${negSystem.length}`);

// Positive JIT: 4 matches requested -> capped at 3 in appearance order.
await jitPrompt({
  sessionID: "ses-jit",
  messageID: "msg-pos",
  prompt: { text: "apply code-decides with apiv-loop and use verification plus `memory`" },
});
const posSystem = [{ type: "text", text: "[kem mode] already present" }];
await jitContext({ sessionID: "ses-jit", system: posSystem });
check("JIT injects 3 capped parts", posSystem.length === 4, `got ${posSystem.length}`);
check(
  "JIT part 1 is principle:code-decides",
  posSystem[1]?.text?.startsWith("[kem mode:principle:code-decides]\n"),
  show(posSystem[1]?.text?.slice(0, 40)),
);
check(
  "JIT part 2 is skill:apiv-loop",
  posSystem[2]?.text?.startsWith("[kem mode:skill:apiv-loop]\n"),
  show(posSystem[2]?.text?.slice(0, 40)),
);
check(
  "JIT part 3 is skill:verification",
  posSystem[3]?.text?.startsWith("[kem mode:skill:verification]\n"),
  show(posSystem[3]?.text?.slice(0, 40)),
);

// Repeat context call on same message does not duplicate system parts or log rows.
await jitContext({ sessionID: "ses-jit", system: posSystem });
check("repeat context call preserves JIT parts without duplicating", posSystem.length === 4, `got ${posSystem.length}`);

const jitRows = (await readFile(jitLog, "utf8"))
  .split("\n")
  .filter((l) => l.trim())
  .map((l) => JSON.parse(l));
check(
  "JIT receipt log records preamble + 3 distinct kinds once",
  jitRows.map((r) => r.kind).join(",") === "preamble,principle:code-decides,skill:apiv-loop,skill:verification",
  show(jitRows.map((r) => r.kind)),
);
check("JIT log rows tag harness=opencode", jitRows.every((r) => r.harness === "opencode"), show(jitRows));

// Space-separated hyphenated skill name matches and delivers full body; snake/prefixed negatives do not.
await jitPrompt({
  sessionID: "ses-jit-space",
  messageID: "msg-neg-space",
  prompt: { text: "run apiv_loop.py or my-apiv-loop" },
});
const negSpaceSystem = [];
await jitContext({ sessionID: "ses-jit-space", system: negSpaceSystem });
check("space-match negative control injects only preamble", negSpaceSystem.length === 1, `got ${negSpaceSystem.length}`);

await jitPrompt({
  sessionID: "ses-jit-space",
  messageID: "msg-pos-space",
  prompt: { text: "ok lets use APIV loop to build that" },
});
const posSpaceSystem = [{ type: "text", text: "[kem mode] already present" }];
await jitContext({ sessionID: "ses-jit-space", system: posSpaceSystem });
check("space-separated APIV loop injects skill:apiv-loop", posSpaceSystem.length === 2, `got ${posSpaceSystem.length}`);
check(
  "space-separated JIT part is skill:apiv-loop with full Part 7 handoff",
  posSpaceSystem[1]?.text?.startsWith("[kem mode:skill:apiv-loop]\n") &&
    posSpaceSystem[1]?.text?.includes("clear the context and start a fresh session"),
  show(posSpaceSystem[1]?.text?.slice(0, 80)),
);

await jitPrompt({
  sessionID: "ses-jit-principle",
  messageID: "msg-neg-principle",
  prompt: { text: "no_code_comments and my-no-code-comments writeup" },
});
const negPrincipleSystem = [];
await jitContext({ sessionID: "ses-jit-principle", system: negPrincipleSystem });
check(
  "underscore/prefixed slug is not a principle match",
  negPrincipleSystem.length === 1,
  `got ${negPrincipleSystem.length}`,
);

await jitPrompt({
  sessionID: "ses-jit-principle",
  messageID: "msg-pos-principle",
  prompt: { text: "lets follow no code comments on this one" },
});
const posPrincipleSystem = [{ type: "text", text: "[kem mode] already present" }];
await jitContext({ sessionID: "ses-jit-principle", system: posPrincipleSystem });
check(
  "space-separated words inject principle:no-code-comments",
  posPrincipleSystem.length === 2 &&
    posPrincipleSystem[1]?.text?.startsWith("[kem mode:principle:no-code-comments]\n"),
  show(posPrincipleSystem[1]?.text?.slice(0, 60)),
);

await rm(dir, { recursive: true, force: true });

if (failed) {
  console.log(`\n${failed} check(s) failed`);
  process.exit(1);
}
console.log("\nall checks passed");
