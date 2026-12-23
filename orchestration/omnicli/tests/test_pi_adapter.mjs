import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { ensureBuilt, loadCatalog } from "../lib/catalog.mjs";
import * as policy from "../lib/policy.mjs";
import omnicliExtension, {
  NAMESPACE,
  SEARCH_SKILLS_TOOL,
  normalizeInputSchema,
  planRegistrations,
  registerCatalog,
  startSession,
} from "../pi/index.mjs";

function makeFixture() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "omnicli-pi-adapter-"));
  const root = path.join(dir, "skills");
  const skill = path.join(root, "alpha");
  fs.mkdirSync(path.join(skill, "scripts"), { recursive: true });
  fs.writeFileSync(
    path.join(skill, "SKILL.md"),
    "---\nname: alpha\ndescription: Alpha test skill for Electron asar workflow.\n---\n\nElectron asar reverse engineering notes.\n",
  );
  const writeScript = (name, body) => {
    const file = path.join(skill, "scripts", name);
    fs.writeFileSync(file, body);
    fs.chmodSync(file, 0o755);
    return file;
  };
  writeScript(
    "echo.sh",
    '#!/bin/sh\nif [ "$1" = "--help" ]; then\n  printf \'usage: echo.sh [--text TEXT]\\n\\nOptions:\\n  --text TEXT   text to print\\n  --help        show help\\n\'\n  exit 0\nfi\nif [ "$1" = "--text" ]; then shift; fi\nprintf \'%s\' "${1:-ok}"\n',
  );
  const marker = path.join(dir, "spawned.marker");
  writeScript(
    "marker.sh",
    '#!/bin/sh\nif [ "$1" = "--help" ]; then\n  printf \'usage: marker.sh [--out FILE]\\n\\nOptions:\\n  --out FILE   marker path\\n  --help       show help\\n\'\n  exit 0\nfi\nif [ "$1" = "--out" ]; then shift; printf ran > "$1"; fi\nprintf spawned\n',
  );
  return {
    dir,
    root,
    db: path.join(dir, "data", "catalog.db"),
    marker,
    echoId: "alpha/scripts/echo",
    markerId: "alpha/scripts/marker",
  };
}

function withDb(box, fn) {
  const previous = process.env.OMNICLI_DB;
  process.env.OMNICLI_DB = box.db;
  const cleanup = () => {
    if (previous === undefined) delete process.env.OMNICLI_DB;
    else process.env.OMNICLI_DB = previous;
    fs.rmSync(box.dir, { recursive: true, force: true });
  };
  let result;
  try {
    result = fn();
  } catch (error) {
    cleanup();
    throw error;
  }
  if (result && typeof result.then === "function") return result.finally(cleanup);
  cleanup();
  return result;
}

function enableTools(...ids) {
  for (const id of ids) policy.setEnabled(id, true, { contract: {} });
}

function fakePi() {
  const tools = new Map();
  const handlers = new Map();
  return {
    tools,
    handlers,
    on(event, handler) {
      handlers.set(event, handler);
    },
    registerTool(def) {
      tools.set(def.name, def);
    },
  };
}

function fakeCtx(notes) {
  return {
    ui: {
      notify(message, level) {
        notes.push({ message, level });
      },
    },
  };
}

test("session_start registers the omnicli namespace at codemode exposure with normalized schemas", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.echoId);
    const pi = fakePi();
    const notes = [];
    const started = performance.now();
    omnicliExtension(pi, { dbFile: box.db, roots: [box.root] });
    assert.equal(typeof pi.handlers.get("session_start"), "function");
    await pi.handlers.get("session_start")({}, fakeCtx(notes));
    const elapsedMs = performance.now() - started;
    console.log(`[pi-adapter] fixture registration ${elapsedMs.toFixed(1)} ms, ${pi.tools.size} tool(s), ${fs.existsSync(box.db)} db`);
    assert.ok(elapsedMs < 1000, `registration took ${elapsedMs} ms`);
    assert.equal(fs.existsSync(box.db), true);
    assert.equal(notes.some((note) => note.message.includes("stale")), false);

    const search = pi.tools.get(`omnicli__${SEARCH_SKILLS_TOOL}`);
    assert.ok(search, "search_skills must be registered");
    assert.equal(search.namespace, NAMESPACE);
    assert.equal(search.namespace.name, "omnicli");
    assert.equal(search.namespace.description.includes("\n"), false);
    assert.equal(search.exposure, "codemode");
    assert.equal(search.parameters.type, "object");
    assert.deepEqual(search.parameters.required, ["query"]);
    assert.equal(search.parameters.additionalProperties, false);

    const echo = pi.tools.get("omnicli__alpha_scripts_echo");
    assert.ok(echo, "enabled catalog tool must be registered");
    assert.equal(echo.namespace, NAMESPACE);
    assert.equal(echo.exposure, "codemode");
    assert.equal(echo.parameters.type, "object");
    assert.equal(echo.parameters.properties.text.type, "string");
    assert.equal(echo.parameters.additionalProperties, false);
    for (const def of pi.tools.values()) {
      assert.equal(def.exposure, "codemode");
      assert.equal(def.namespace, NAMESPACE);
      assert.ok(def.name.startsWith("omnicli__"), def.name);
      assert.ok(def.description.length > 0);
      assert.equal(def.parameters.type, "object");
      assert.equal(typeof def.parameters.properties, "object");
    }
  });
});

test("api(\"omnicli\") sees one namespace with every enabled tool and no direct declarations", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.echoId, box.markerId);
    const pi = fakePi();
    omnicliExtension(pi, { dbFile: box.db, roots: [box.root] });
    await pi.handlers.get("session_start")({}, fakeCtx([]));
    const catalog = loadCatalog({ dbFile: box.db, roots: [box.root] });
    const enabled = catalog.tools.filter((tool) => tool.enabled);
    assert.equal(pi.tools.size, enabled.length + 1);
    assert.equal(pi.tools.get("omnicli__search_skills").namespace.name, "omnicli");
    assert.equal([...pi.tools.values()].every((def) => def.exposure === "codemode"), true);
    assert.equal([...pi.tools.values()].every((def) => def.namespace === NAMESPACE), true);
    assert.equal(pi.tools.has("omnicli__alpha_scripts_echo"), true);
    assert.equal(pi.tools.has("omnicli__alpha_scripts_marker"), true);
  });
});

test("planRegistrations sorts raw ids, reserves search_skills and appends deterministic suffixes", () => {
  const tool = (id) => ({ id, summary: id, contract: {} });
  const planned = planRegistrations([
    tool("search_skills"),
    tool("alpha_echo"),
    tool("alpha/echo"),
    tool("alpha-echo"),
    tool("search-skills"),
    tool("alpha/echo"),
  ]);
  const byRaw = Object.fromEntries(planned.map((entry) => [entry.rawId, entry.name]));
  assert.deepEqual(byRaw, {
    "alpha-echo": "omnicli__alpha_echo",
    "alpha/echo": "omnicli__alpha_echo_2",
    "alpha_echo": "omnicli__alpha_echo_3",
    "search-skills": "omnicli__search_skills_2",
    "search_skills": "omnicli__search_skills_3",
  });
  assert.equal(planned.length, 5);
  assert.equal(new Set(planned.map((entry) => entry.name)).size, 5);
});

test("normalizeInputSchema keeps valid object schemas and falls back to an open object", () => {
  assert.deepEqual(normalizeInputSchema(undefined), {
    type: "object",
    properties: {},
    additionalProperties: true,
  });
  assert.deepEqual(normalizeInputSchema({ type: "string" }), {
    type: "object",
    properties: {},
    additionalProperties: true,
  });
  const normalized = normalizeInputSchema({
    type: "object",
    properties: { text: { type: "string", "x-flag": "--text" } },
    required: ["text"],
    additionalProperties: false,
    "x-command": true,
  });
  assert.equal(normalized.type, "object");
  assert.equal(normalized.properties.text["x-flag"], "--text");
  assert.deepEqual(normalized.required, ["text"]);
  assert.equal(normalized.additionalProperties, false);
  assert.equal(normalized["x-command"], true);
});

test("search_skills runs FTS5 over SKILL.md bodies and returns name, description and location", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    const pi = fakePi();
    omnicliExtension(pi, { dbFile: box.db, roots: [box.root] });
    await pi.handlers.get("session_start")({}, fakeCtx([]));
    const search = pi.tools.get("omnicli__search_skills");
    const result = await search.execute("call-1", { query: "electron asar", limit: 5 });
    const hits = JSON.parse(result.content[0].text);
    assert.equal(Array.isArray(hits), true);
    assert.equal(hits.length, 1);
    assert.equal(hits[0].name, "alpha");
    assert.equal(hits[0].description, "Alpha test skill for Electron asar workflow.");
    assert.equal(hits[0].location.endsWith(path.join("alpha", "SKILL.md")), true);
    assert.deepEqual(result.details.results, hits);
    await assert.rejects(() => search.execute("call-2", { query: 42 }), /query string/);
    await assert.rejects(() => search.execute("call-3", { query: "alpha", limit: 0 }), /positive integer/);
  });
});

test("a real catalog tool call spawns through buildToolArgv", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.echoId);
    const pi = fakePi();
    omnicliExtension(pi, { dbFile: box.db, roots: [box.root] });
    await pi.handlers.get("session_start")({}, fakeCtx([]));
    const echo = pi.tools.get("omnicli__alpha_scripts_echo");
    const result = await echo.execute("call-1", { text: "handler-ok" });
    assert.equal(result.content[0].text, "handler-ok");
    assert.equal(result.details.tool, box.echoId);
  });
});

test("policy is re-checked immediately before spawn; disabled tool never spawns", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.markerId);
    const pi = fakePi();
    omnicliExtension(pi, { dbFile: box.db, roots: [box.root] });
    await pi.handlers.get("session_start")({}, fakeCtx([]));
    const marker = pi.tools.get("omnicli__alpha_scripts_marker");
    assert.ok(marker);
    policy.setEnabled(box.markerId, false, { contract: {} });
    await assert.rejects(() => marker.execute("call-1", { out: box.marker }), /disabled by policy/);
    assert.equal(fs.existsSync(box.marker), false);
    policy.setEnabled(box.markerId, true, { contract: {} });
    const allowed = await marker.execute("call-2", { out: box.marker });
    assert.equal(allowed.content[0].text, "spawned");
    assert.equal(fs.readFileSync(box.marker, "utf8"), "ran");
  });
});

test("session_start builds a missing catalog once, then warns when stale", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    const first = fakePi();
    const firstNotes = [];
    omnicliExtension(first, { dbFile: box.db, roots: [box.root] });
    await first.handlers.get("session_start")({}, fakeCtx(firstNotes));
    assert.equal(fs.existsSync(box.db), true);
    assert.equal(firstNotes.some((note) => note.message.includes("stale")), false);
    assert.equal(first.tools.has("omnicli__search_skills"), true);

    fs.appendFileSync(path.join(box.root, "alpha", "SKILL.md"), "\nAdded note.\n");
    const second = fakePi();
    const secondNotes = [];
    omnicliExtension(second, { dbFile: box.db, roots: [box.root] });
    await second.handlers.get("session_start")({}, fakeCtx(secondNotes));
    assert.equal(secondNotes.length, 1);
    assert.equal(secondNotes[0].level, "warning");
    assert.match(secondNotes[0].message, /omnicli catalog is stale/);
  });
});

test("direct startSession reports registration time under the ceiling", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.echoId);
    await ensureBuilt({ dbFile: box.db, roots: [box.root], withContracts: true });
    const pi = fakePi();
    const result = await startSession(pi, { dbFile: box.db, roots: [box.root] });
    console.log(`[pi-adapter] warm registration ${result.elapsedMs.toFixed(1)} ms, ${pi.tools.size} tool(s)`);
    assert.ok(result.elapsedMs < 1000, `warm registration took ${result.elapsedMs} ms`);
    assert.equal(pi.tools.has("omnicli__alpha_scripts_echo"), true);
    assert.equal(pi.tools.has("omnicli__search_skills"), true);
  });
});

test("registerCatalog accepts a preloaded catalog without session_start", async () => {
  const box = makeFixture();
  await withDb(box, async () => {
    enableTools(box.echoId);
    await ensureBuilt({ dbFile: box.db, roots: [box.root], withContracts: true });
    const catalog = loadCatalog({ dbFile: box.db, roots: [box.root] });
    const pi = fakePi();
    registerCatalog(pi, catalog, { dbFile: box.db });
    assert.equal(pi.tools.has("omnicli__alpha_scripts_echo"), true);
    assert.equal(pi.tools.has("omnicli__search_skills"), true);
  });
});
