import assert from "node:assert/strict";
import { chmod, mkdir, mkdtemp, readdir, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OMNICLI_DIR = resolve(HERE, "..");
const OMNICLI_MJS = join(OMNICLI_DIR, "omnicli.mjs");
const PLUGIN_JS = join(OMNICLI_DIR, "plugin", "omnicli-route.js");

const root = await mkdtemp(join(tmpdir(), "omnicli-plugin-"));
const bin = join(root, "omnicli");
await mkdir(root, { recursive: true });
await writeFile(
  bin,
  `#!/bin/sh
exec node ${JSON.stringify(OMNICLI_MJS)} "$@"
`,
  "utf8",
);
await chmod(bin, 0o755);

process.env.HOME = root;
process.env.OMNICLI_BIN = bin;
const pluginMod = await import(`${pathToFileURL(PLUGIN_JS).href}?test=${Date.now()}`);
const plugin = pluginMod.default;

function fakeCtx(project = join(root, "project")) {
  const tools = new Map();
  const hooks = {};
  const editor = {
    ns: null,
    namespaceCalls: 0,
    namespace(ns) {
      editor.namespaceCalls += 1;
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
    _editor: editor,
    _namespace: () => editor.ns,
  };
}

async function setup(project) {
  const ctx = fakeCtx(project);
  await plugin.setup(ctx);
  return ctx;
}

test("registers exactly one codemode tool with no namespace and code-only schema", async () => {
  const ctx = await setup();
  assert.equal(ctx._tools.size, 1);
  assert.equal(ctx._tools.has("codemode"), true);
  assert.equal(ctx._editor.namespaceCalls, 0);
  assert.equal(ctx._namespace(), null);
  const def = ctx._tools.get("codemode");
  assert.equal(def.name, "codemode");
  assert.equal(def.options.namespace, undefined);
  assert.equal(def.options.codemode, true);
  assert.equal(def.input.type, "object");
  assert.deepEqual(Object.keys(def.input.properties), ["code"]);
  assert.equal(def.input.properties.code.type, "string");
  assert.deepEqual(def.input.required, ["code"]);
  assert.equal(def.input.additionalProperties, false);
  assert.equal(pluginMod.EXEC_TOOL_SPEC.name, "codemode");
  assert.deepEqual(pluginMod.EXEC_TOOL_SPEC.parameters, { code: "string" });
});

test("execute({code}) smoke via repo omnicli.mjs returns Script completed", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({ code: "return 42" });
  assert.equal(typeof result.content, "string");
  assert.match(result.content, /Script completed/);
  assert.match(result.content, /42/);
});

async function planFiles() {
  try {
    return await readdir(join(root, ".local/share/omnicli/plans"));
  } catch (error) {
    if (error.code === "ENOENT") return [];
    throw error;
  }
}

test("removes temp plan after success", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({ code: "return 'clean-success'" });
  assert.match(result.content, /clean-success/);
  assert.deepEqual(await planFiles(), []);
});

test("removes temp plan after failure", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({ code: "throw new Error('clean-failure')" });
  assert.match(result.content, /Script failed/);
  assert.deepEqual(await planFiles(), []);
});

test("execute({script}) legacy alias also returns Script completed", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({ script: "return 7" });
  assert.equal(typeof result.content, "string");
  assert.match(result.content, /Script completed/);
  assert.match(result.content, /7/);
});

test("execute({code}) script failure returns Script failed text without raw envelope leak", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({ code: "throw new Error('boom')" });
  assert.equal(typeof result.content, "string");
  assert.ok(result.content.startsWith("Script failed"), `content head: ${JSON.stringify(result.content.slice(0, 120))}`);
  assert.equal(result.content.includes('"ok": false'), false);
  assert.match(result.content, /boom/);
});

test("execute max_bytes caps returned text to byte limit", async () => {
  const ctx = await setup();
  const result = await ctx._tools.get("codemode").execute({
    code: "return 'x'.repeat(5000)",
    max_bytes: 200,
  });
  assert.equal(typeof result.content, "string");
  assert.ok(Buffer.byteLength(result.content, "utf8") <= 200, `byteLength=${Buffer.byteLength(result.content, "utf8")}`);
});
