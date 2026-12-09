import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

const root = await mkdtemp(join(tmpdir(), "omnicli-route-"));
const skills = join(root, "skills");
const bin = join(root, "omnicli");
await mkdir(skills, { recursive: true });
await writeFile(
  bin,
  `#!/bin/sh
case "$1" in
  exec) printf '{"ok":true,"wallMs":1,"calls":[],"text":"argv: %s"}' "$*" ;;
  *) printf '{"error":"unknown verb"}'; exit 2 ;;
esac
`,
  "utf8",
);
await chmod(bin, 0o755);

const guardBin = join(root, "guard-hooks");
await writeFile(
  guardBin,
  `#!/bin/sh
case "$1" in
  check)
    [ "$2" = "--" ] || { printf 'fixture: expected -- separator'; exit 2; }
    case "$3" in
      *"rm -rf"*) printf 'BLOCKED: destructive recursive deletion (fixture)' >&2; exit 1 ;;
      *) printf 'permitted (fixture)'; exit 0 ;;
    esac
    ;;
  *) exit 2 ;;
esac
`,
  "utf8",
);
await chmod(guardBin, 0o755);

process.env.HOME = root;
process.env.OMNICLI_BIN = bin;
process.env.GUARD_BIN = guardBin;
const { default: plugin, EXEC_TOOL_SPEC } = await import(`./omnicli-route.js?test=${Date.now()}`);

function fakeCtx(project = join(root, "project")) {
  const tools = new Map();
  const hooks = {};
  const editor = {
    ns: null,
    namespace(ns) {
      editor.ns = ns;
    },
    add(def) {
      tools.set(def.name, def);
    },
    list() {
      return [...tools.values()];
    },
  };
  return {
    location: { directory: project, project: { canonical: project } },
    tool: {
      transform: async (cb) => {
        cb(editor);
        return { dispose() {} };
      },
      hook: async (name, cb) => {
        hooks[name] = cb;
        return { dispose() {} };
      },
    },
    session: {
      hook: async (name, cb) => {
        hooks[`session:${name}`] = cb;
        return { dispose() {} };
      },
    },
    _tools: tools,
    _hooks: hooks,
    _namespace: () => editor.ns,
  };
}

async function setup(project) {
  const ctx = fakeCtx(project);
  await plugin.setup(ctx);
  return ctx;
}

test("registers only codemode with no namespace", async () => {
  const ctx = await setup();
  assert.equal(ctx._tools.size, 1);
  assert.equal(ctx._tools.has("codemode"), true);
  const def = ctx._tools.get("codemode");
  assert.equal(def.options.namespace, undefined);
  assert.equal(def.options.codemode, true);
  assert.equal(ctx._namespace(), null);
  assert.equal(def.input.type, "object");
  assert.deepEqual(Object.keys(def.input.properties).sort(), ["code"]);
  assert.deepEqual(def.input.required, ["code"]);
  assert.equal(EXEC_TOOL_SPEC.name, "codemode");
  assert.deepEqual(EXEC_TOOL_SPEC.parameters, { code: "string" });
  assert.match(EXEC_TOOL_SPEC.description, /Pi QuickJS-WASM Code Mode/);
  assert.match(EXEC_TOOL_SPEC.description, /tools\.\*/);
  assert.match(EXEC_TOOL_SPEC.description, /api/);
  assert.match(EXEC_TOOL_SPEC.description, /searchTools/);
  assert.match(EXEC_TOOL_SPEC.description, /describeTool/);
  assert.match(EXEC_TOOL_SPEC.description, /describeNamespace/);
  assert.match(EXEC_TOOL_SPEC.description, /models/);
});

test("OMNICLI_ROUTE_OFF=1 disables registration and hooks", async () => {
  process.env.OMNICLI_ROUTE_OFF = "1";
  try {
    const ctx = await setup();
    assert.equal(ctx._tools.size, 0);
    assert.deepEqual(Object.keys(ctx._hooks), []);
  } finally {
    delete process.env.OMNICLI_ROUTE_OFF;
  }
});

test("forwards timeout, output, call and session flags to omnicli exec", async () => {
  const ctx = await setup();
  const exec = await ctx._tools.get("codemode").execute({
    code: "console.log('hi')",
    timeout_ms: 1500,
    max_output_tokens: 900,
    max_calls: 3,
    session: "s9",
  });
  assert.match(exec.content, /argv: exec .*plan-.*\.mjs --timeout-ms 1500 --max-output-tokens 900 --max-calls 3 --session s9 --json/);
  const legacy = await ctx._tools.get("codemode").execute({
    script: "console.log('hi')",
    timeout_ms: 1500,
    max_output_tokens: 900,
    max_calls: 3,
    session: "s9",
  });
  assert.match(legacy.content, /argv: exec .*plan-.*\.mjs --timeout-ms 1500 --max-output-tokens 900 --max-calls 3 --session s9 --json/);
});

test("unprimed skills-path read, grep and bash calls are allowed", async () => {
  const ctx = await setup();
  const before = ctx._hooks["execute.before"];
  const skillFile = join(skills, "demo", "SKILL.md");
  await before({ tool: "read", input: { path: skillFile }, sessionID: "a1" });
  await before({ tool: "grep", input: { path: join(skills, "demo"), pattern: "x" }, sessionID: "a1" });
  await before({ tool: "bash", input: { command: `cat ${skillFile}` }, sessionID: "a1" });
  await before({ tool: "read", input: { path: "~/src/my-agent-skills/orchestration/omnicli/SKILL.md" }, sessionID: "a2" });
});

test("guards destructive shell commands unconditionally", async () => {
  const ctx = await setup(skills);
  const before = ctx._hooks["execute.before"];
  await before({ tool: "bash", input: { command: "python3 -m pytest -q" }, sessionID: "g1" });
  await assert.rejects(
    () => before({ tool: "bash", input: { command: "rm -rf /home/rodri" }, sessionID: "g1" }),
    (err) => {
      assert.match(err.message, /Denied by omnicli-route\/guard-hooks/);
      assert.match(err.message, /BLOCKED: destructive recursive deletion/);
      assert.match(err.message, /"gate":"guard-hooks","tool":"bash","decision":"deny"/);
      return true;
    },
  );
});

test("a leading flag cannot slip past the guard because -- is kept", async () => {
  const ctx = await setup();
  await assert.rejects(
    () => ctx._hooks["execute.before"]({ tool: "shell", input: { command: "-h ; rm -rf /" }, sessionID: "g2" }),
    /BLOCKED: destructive recursive deletion/,
  );
});

test("fails closed when guard-hooks is missing", async () => {
  const original = process.env.GUARD_BIN;
  process.env.GUARD_BIN = join(root, "missing-guard-hooks");
  try {
    const ctx = await setup();
    await assert.rejects(
      () => ctx._hooks["execute.before"]({ tool: "shell", input: { command: "ls" }, sessionID: "g3" }),
      /guard-hooks unavailable/,
    );
  } finally {
    process.env.GUARD_BIN = original;
  }
});

test("injects the routing block once", async () => {
  const ctx = await setup();
  const hook = ctx._hooks["session:context"];
  const event = { system: [] };
  hook(event);
  hook(event);
  assert.equal(event.system.length, 1);
  assert.match(event.system[0].text, /\[omnicli route\]/);
  assert.match(event.system[0].text, /codemode/);
  assert.match(event.system[0].text, /searchTools/);
});
