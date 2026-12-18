import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { executeCodemode, renderCodemodeDescription } from "../lib/codemode.mjs";
import { rankDocuments, tokenize, toolSearchText } from "../lib/pi-discovery.mjs";
import { createModelRuntime } from "../lib/models.mjs";

const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==";
const temp = (prefix = "omnicli-codemode-test-") => fs.mkdtempSync(path.join(os.tmpdir(), prefix));

function makeTool(id, summary, outcome, extra = {}) {
  const runs = [];
  return {
    runs,
    tool: {
      id, summary, contract: {}, path: null, argv: [],
      _execute: async (args) => {
        runs.push(args);
        if (outcome instanceof Error) throw outcome;
        return typeof outcome === "function" ? outcome(args) : outcome;
      },
      ...extra,
    },
  };
}

function baseTools() {
  return [
    makeTool("alpha/echo", "Echo the given text back to the caller", "echoed"),
    makeTool("alpha/write", "Write a file to disk", "written"),
    makeTool("beta/search", "Search the document index for matches", "found"),
  ];
}

const run = (code, options = {}) => executeCodemode({ code, tools: baseTools().map((entry) => entry.tool), skills: [], storePath: null, decide: () => true, ...options });

test("tools run by identifier and raw id, with text numbering, console output and a returned value", async () => {
  const entries = baseTools();
  const result = await executeCodemode({
    code: 'const a = await tools.alpha_echo({ text: "one" }); const b = await tools["alpha/echo"]({ text: "two" }); text(a + " " + b); console.info("logged"); return { done: true };',
    tools: entries.map((entry) => entry.tool), skills: [], storePath: null, decide: () => true,
  });
  assert.equal(result.ok, true);
  assert.equal(typeof result.wallMs, "number");
  assert.match(result.content[0].text, /^Script completed\nWall time \d+\.\d seconds\nOutput:\n$/);
  assert.match(result.text, /==> text 1\/2 <==\nechoed echoed/);
  assert.match(result.text, /==> text 2\/2 <==\n\{"done":true\}/);
  assert.match(result.text, /<console_output>\nlogged\n<\/console_output>/);
  assert.deepEqual(entries.map((entry) => entry.runs.length), [2, 0, 0]);
  assert.deepEqual(result.calls.map((call) => `${call.name}:${call.status}`), ["alpha/echo:ok", "alpha/echo:ok"]);
  assert.equal(typeof result.calls[0].durationMs, "number");
});

test("@options max_output_tokens truncates head and tail and spills the full output", async () => {
  const result = await run('// @options: {"max_output_tokens": 20}\ntext("A".repeat(400) + "MIDDLE" + "B".repeat(400));');
  assert.equal(result.ok, true);
  assert.equal(typeof result.fullOutputPath, "string");
  assert.match(result.text, /Warning: truncated output \(original token count: \d+\)/);
  assert.match(result.text, /tokens truncated/);
  assert.match(result.text, /\[Full output: .+ \(read with offset\/limit\)\]/);
  const full = fs.readFileSync(result.fullOutputPath, "utf8");
  assert.equal(full.length, 806);
  assert.ok(full.includes("MIDDLE"));
  fs.rmSync(result.fullOutputPath, { force: true });
});

test("@options timeout_ms ends an infinite loop", async () => {
  const result = await run('// @options: {"timeout_ms": 300}\nwhile (true) {}');
  assert.equal(result.ok, false);
  assert.match(result.text, /Script timed out: Execution timed out after 300 ms/);
  assert.match(result.error, /Script timed out/);
});

test("maxCalls refuses a call before it runs", async () => {
  const entry = makeTool("alpha/echo", "Echo the given text back", "ok");
  const result = await executeCodemode({
    code: "for (let i = 0; i < 3; i++) await tools.alpha_echo({ i });",
    tools: [entry.tool], skills: [], storePath: null, maxCalls: 2, decide: () => true,
  });
  assert.equal(result.ok, false);
  assert.match(result.error, /tool-call budget of 2 is spent/);
  assert.equal(entry.runs.length, 2);
  assert.deepEqual(result.calls.map((call) => call.status), ["ok", "ok"]);
});

test("a tool disabled by policy is hidden from the sandbox and never runs", async () => {
  const entry = makeTool("alpha/echo", "Echo the given text back", "should not run");
  const result = await executeCodemode({
    code: "await tools.alpha_echo({ text: 'x' });",
    tools: [entry.tool], skills: [], storePath: null, decide: () => false,
  });
  assert.equal(result.ok, false);
  assert.equal(entry.runs.length, 0);
  assert.match(result.error, /tools\.alpha_echo does not exist/);
  assert.match(result.error, /No tool calls were made\./);
});

test("policy.json decides without an explicit decide callback", async () => {
  const dir = temp();
  const previous = process.env.OMNICLI_DB;
  process.env.OMNICLI_DB = path.join(dir, "catalog.db");
  fs.writeFileSync(path.join(dir, "policy.json"), JSON.stringify({ version: 1, tools: { "alpha/echo": { enabled: false }, "alpha/write": { enabled: true } }, egress: {} }));
  try {
    const echo = makeTool("alpha/echo", "Echo the given text back", "bad");
    const write = makeTool("alpha/write", "Write a file to disk", "good");
    const denied = await executeCodemode({ code: "await tools.alpha_echo({});", tools: [echo.tool], skills: [], storePath: null });
    assert.equal(denied.ok, false);
    assert.equal(echo.runs.length, 0);
    assert.match(denied.error, /tools\.alpha_echo does not exist/);
    const allowed = await executeCodemode({ code: "text(await tools.alpha_write({}));", tools: [write.tool], skills: [], storePath: null });
    assert.equal(allowed.ok, true);
    assert.match(allowed.text, /good/);
    assert.equal(write.runs.length, 1);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_DB; else process.env.OMNICLI_DB = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("a catalogue tool enabled in the DB runs without a policy entry", async () => {
  const dir = temp();
  const previous = process.env.OMNICLI_DB;
  process.env.OMNICLI_DB = path.join(dir, "catalog.db");
  try {
    const entry = makeTool("alpha/echo", "Echo the given text back", "ran", { enabled: true });
    const result = await executeCodemode({ code: "text(await tools.alpha_echo({}));", tools: [entry.tool], skills: [], storePath: null });
    assert.equal(result.ok, true);
    assert.match(result.text, /ran/);
    assert.equal(entry.runs.length, 1);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_DB; else process.env.OMNICLI_DB = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("an explicit policy.json disable overrides a DB-enabled tool", async () => {
  const dir = temp();
  const previous = process.env.OMNICLI_DB;
  process.env.OMNICLI_DB = path.join(dir, "catalog.db");
  fs.writeFileSync(path.join(dir, "policy.json"), JSON.stringify({ version: 1, tools: { "alpha/echo": { enabled: false } }, egress: {} }));
  try {
    const entry = makeTool("alpha/echo", "Echo the given text back", "should not run", { enabled: true });
    const result = await executeCodemode({ code: "await tools.alpha_echo({});", tools: [entry.tool], skills: [], storePath: null });
    assert.equal(result.ok, false);
    assert.equal(entry.runs.length, 0);
    assert.match(result.error, /tools\.alpha_echo does not exist/);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_DB; else process.env.OMNICLI_DB = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("a DB-disabled or enabled-less tool without a policy entry still fails closed", async () => {
  const dir = temp();
  const previous = process.env.OMNICLI_DB;
  process.env.OMNICLI_DB = path.join(dir, "catalog.db");
  try {
    const disabled = makeTool("alpha/echo", "Echo the given text back", "should not run", { enabled: false });
    const denied = await executeCodemode({ code: "await tools.alpha_echo({});", tools: [disabled.tool], skills: [], storePath: null });
    assert.equal(denied.ok, false);
    assert.equal(disabled.runs.length, 0);
    assert.match(denied.error, /tools\.alpha_echo does not exist/);

    const unset = makeTool("beta/search", "Search the document index for matches", "should not run");
    const closed = await executeCodemode({ code: "await tools.beta_search({});", tools: [unset.tool], skills: [], storePath: null });
    assert.equal(closed.ok, false);
    assert.equal(unset.runs.length, 0);
    assert.match(closed.error, /tools\.beta_search does not exist/);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_DB; else process.env.OMNICLI_DB = previous;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("disabled tools are absent from ALL_TOOLS and searchTools; searchSkills finds zero-tool skills by body and returns SKILL.md location", async () => {
  const dir = temp();
  try {
    const mdPath = path.join(dir, "leanrea", "SKILL.md");
    fs.mkdirSync(path.dirname(mdPath), { recursive: true });
    fs.writeFileSync(mdPath, "---\nname: leanrea\ndescription: Desktop app inspection utility.\n---\n\nReverse engineer an Electron app.asar bundle and decompile it.\n");
    const echo = makeTool("alpha/echo", "Echo the given text back", "ok");
    const write = makeTool("alpha/write", "Write a file to disk", "ok");
    const search = makeTool("beta/search", "Search the document index for matches", "ok");
    const result = await executeCodemode({
      code: [
        'text(ALL_TOOLS.map((tool) => tool.name).sort().join(","));',
        'text(JSON.stringify((await searchTools("write", { limit: 5 })).map((tool) => tool.name)));',
        'text(JSON.stringify(await searchSkills("electron asar", { limit: 3 })));',
        'text(JSON.stringify(await describeNamespace("leanrea")));',
        'text(String(await api("leanrea")).slice(0, 300));',
        'text(JSON.stringify(await searchSkills("leanrea", { limit: 2 })));',
      ].join("\n"),
      tools: [echo.tool, write.tool, search.tool],
      skills: [{ name: "leanrea", description: "Desktop app inspection utility.", md_path: mdPath }],
      storePath: null,
      decide: (id) => id !== "alpha/write",
    });
    assert.equal(result.ok, true, result.text);
    assert.match(result.text, /alpha_echo,beta_search/);
    assert.doesNotMatch(result.text, /alpha_write/);
    assert.match(result.text, /\[\{"name":"leanrea","description":"Desktop app inspection utility\.","location":"[^"]*leanrea[\\/]SKILL\.md"\}\]/);
    assert.match(result.text, /"md_path":"[^"]*leanrea[\\/]SKILL\.md"/);
    assert.match(result.text, /Desktop app inspection utility\./);

    const invalid = await executeCodemode({
      code: "await searchSkills(42);",
      tools: [], skills: [], storePath: null, decide: () => true,
    });
    assert.equal(invalid.ok, false);
    assert.match(invalid.error, /expects a query string/);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test("a catalogue tool without _execute runs through buildToolArgv and execFile", async (t) => {
  const dir = temp();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const script = path.join(dir, "argv.mjs");
  fs.writeFileSync(script, "process.stdout.write(process.argv.slice(2).join(' '));");
  const tool = {
    id: "local/argv", summary: "Print its own argv", path: script, argv: [process.execPath, script],
    contract: { inputSchema: { type: "object", properties: { text: { type: "string", "x-flag": "--text" } }, required: [] } },
  };
  const result = await executeCodemode({ code: "text(await tools.local_argv({ text: 'hello' }));", tools: [tool], skills: [], storePath: null, decide: () => true });
  assert.equal(result.ok, true);
  assert.match(result.text, /--text hello/);
  assert.equal(result.calls[0].status, "ok");
});

test("duplicate catalogue ids are registered once", async () => {
  const first = { id: "alpha/echo", summary: "Echo first", contract: {}, argv: [], _execute: async () => "first" };
  const second = { id: "alpha/echo", summary: "Echo second", contract: {}, argv: [], _execute: async () => "second" };
  const result = await executeCodemode({ code: "text(String(ALL_TOOLS.length)); text(await tools.alpha_echo({}));", tools: [first, second], skills: [], storePath: null, decide: () => true });
  assert.equal(result.ok, true);
  assert.match(result.text, /==> text 1\/2 <==\n1\n/);
  assert.match(result.text, /==> text 2\/2 <==\nsecond/);
});

test("a failing tool keeps partial output and lists the calls made before the failure", async () => {
  const good = makeTool("alpha/echo", "Echo the given text back", "fine");
  const bad = makeTool("alpha/write", "Write a file to disk", new Error("kaboom"));
  const result = await executeCodemode({
    code: "text(await tools.alpha_echo({})); await tools.alpha_write({});",
    tools: [good.tool, bad.tool], skills: [], storePath: null, decide: () => true,
  });
  assert.equal(result.ok, false);
  assert.match(result.text, /Script failed/);
  assert.match(result.text, /fine/);
  assert.match(result.text, /Error: kaboom/);
  assert.match(result.text, /Tool calls made before the failure \(they are not undone\): alpha\/echo \(ok\), alpha\/write \(error\)/);
});

test("ALL_TOOLS lists identifiers with rendered tool samples as descriptions", async () => {
  const result = await run('text(ALL_TOOLS.map((tool) => tool.name).sort().join(",")); const description = ALL_TOOLS.find((tool) => tool.name === "alpha_echo").description; text(description); text(String(description.length > "Echo the given text back to the caller".length));');
  assert.equal(result.ok, true);
  assert.match(result.text, /alpha_echo,alpha_write,beta_search/);
  assert.match(result.text, /Echo the given text back to the caller/);
  assert.match(result.text, /declare const tools:/);
  assert.match(result.text, /true/);
});

test("searchTools ranks tools with BM25 and honours limit and namespace", async () => {
  const all = await run('text(JSON.stringify((await searchTools("index", { limit: 2 })).map((tool) => tool.name))); text(JSON.stringify((await searchTools("write echo")).map((tool) => tool.name)));');
  assert.equal(all.ok, true);
  assert.match(all.text, /\["beta_search"\]/);
  assert.match(all.text, /\["alpha_write","alpha_echo"\]/);

  const shaped = await run('const hits = await searchTools("index", { limit: 1 }); text(JSON.stringify(Object.keys(hits[0]).sort())); text(hits[0].description);');
  assert.equal(shaped.ok, true);
  assert.match(shaped.text, /\["description","name"\]/);
  assert.match(shaped.text, /Search the document index for matches/);
  assert.match(shaped.text, /declare const tools:/);

  const limited = await run('text(JSON.stringify((await searchTools("search", { limit: 1 })).map((tool) => tool.name)));');
  assert.match(limited.text, /\["beta_search"\]/);

  const namespaced = await run('text(JSON.stringify((await searchTools("echo", { namespace: "alpha" })).map((tool) => tool.name)));');
  assert.match(namespaced.text, /\["alpha_echo"\]/);

  const other = await run('text(JSON.stringify(await searchTools("echo", { namespace: "beta" })));');
  assert.match(other.text, /\[\]/);

  const invalid = await run('await searchTools(42);');
  assert.equal(invalid.ok, false);
  assert.match(invalid.error, /expects a query string/);

  const badLimit = await run('await searchTools("echo", { limit: 0 });');
  assert.equal(badLimit.ok, false);
  assert.match(badLimit.error, /limit must be a positive integer/);
});

test("api() shows namespaces loosely, tools by name, and search hits", async () => {
  const loose = await run('text(await api("ALPHA"));');
  assert.equal(loose.ok, true);
  assert.match(loose.text, /\/\/ alpha/);
  assert.match(loose.text, /tools\.alpha_echo\(args: unknown\): Promise<unknown>;/);
  assert.match(loose.text, /tools\.alpha_write\(args: unknown\): Promise<unknown>;/);

  const byName = await run('text(await api("alpha/echo"));');
  assert.equal(byName.ok, true);
  assert.match(byName.text, /Echo the given text back to the caller/);
  assert.match(byName.text, /tools\.alpha_echo\(args: unknown\): Promise<unknown>;/);

  const searched = await run('text(await api({ query: "echo" }));');
  assert.equal(searched.ok, true);
  assert.match(searched.text, /\/\/ best matches for "echo"/);
  assert.match(searched.text, /tools\.alpha_echo\(args: unknown\): Promise<unknown>;/);

  const looseInvariant = await run('text(String((await api("ALPHA")) === (await api("alpha"))));');
  assert.equal(looseInvariant.ok, true);
  assert.match(looseInvariant.text, /true/);
});

test("describeTool and describeNamespace expose declarations", async () => {
  const result = await run('text(await describeTool("alpha/echo")); text(JSON.stringify(await describeNamespace("alpha"))); text(String(await describeNamespace("missing")));');
  assert.equal(result.ok, true);
  assert.match(result.text, /Echo the given text back to the caller/);
  assert.match(result.text, /declare const tools:[\s\S]*alpha_echo\(args: unknown\): Promise<unknown>;/);
  assert.match(result.text, /\{"name":"alpha","tools":\["alpha_echo","alpha_write"\]\}/);
  assert.match(result.text, /undefined/);
});

test("describeNamespace matches identifiers only, unlike loose api() lookup", async () => {
  const result = await run('text(String(await describeNamespace("ALPHA"))); text(String(await describeTool("ALPHA_ECHO"))); text(JSON.stringify(await describeNamespace("alpha")));');
  assert.equal(result.ok, true);
  assert.equal((result.text.match(/undefined/g) ?? []).length, 2);
  assert.match(result.text, /\{"name":"alpha","tools":\["alpha_echo","alpha_write"\]\}/);
});

test("image saves a PNG to a temp file and rejects remote URLs", async () => {
  const result = await run(`image({ type: "image", data: "${PNG}", mimeType: "image/png" });`);
  assert.equal(result.ok, true);
  const images = result.content.filter((block) => block.type === "image");
  assert.equal(images.length, 1);
  assert.equal(images[0].mimeType, "image/png");
  const label = /\[Image saved to (\S+) \(image\/png, \d+B\)\]/.exec(result.text);
  assert.ok(label, result.text);
  assert.equal(fs.existsSync(label[1]), true);
  assert.equal(fs.readFileSync(label[1]).subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  fs.rmSync(label[1], { force: true });

  const remote = await run('try { image("https://example.com/x.png"); text("accepted"); } catch (error) { text(error.message); }');
  assert.equal(remote.ok, true);
  assert.match(remote.text, /remote image URLs are not supported in tool outputs/);
  assert.doesNotMatch(remote.text, /accepted/);
  assert.equal(remote.content.filter((block) => block.type === "image").length, 0);
});

test("exit ends the script and keeps the output written before it", async () => {
  const result = await run('text("before"); exit(); text("after");');
  assert.equal(result.ok, true);
  assert.match(result.text, /before/);
  assert.doesNotMatch(result.text, /after/);
});

test("store commits on success, rolls back on failure, and load reads the committed state", async (t) => {
  const dir = temp();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const storePath = path.join(dir, "sessions", "demo.store.json");
  const options = { storePath };

  const committed = await run('store("cursor", 7); text("stored");', options);
  assert.equal(committed.ok, true);
  assert.deepEqual(JSON.parse(fs.readFileSync(storePath, "utf8")), { cursor: 7 });

  const failed = await run('store("cursor", 99); store("other", true); throw new Error("boom");', options);
  assert.equal(failed.ok, false);
  assert.deepEqual(JSON.parse(fs.readFileSync(storePath, "utf8")), { cursor: 7 });

  const loaded = await run('text(String(load("cursor"))); text(String(load("other")));', options);
  assert.equal(loaded.ok, true);
  assert.match(loaded.text, /7/);
  assert.match(loaded.text, /undefined/);

  const deleted = await run('store("cursor", undefined); text("cleared");', options);
  assert.equal(deleted.ok, true);
  assert.deepEqual(JSON.parse(fs.readFileSync(storePath, "utf8")), {});
});

test("a runaway allocation is stopped by the 256 MiB QuickJS heap limit", async () => {
  const result = await run('const kept = []; while (true) kept.push(new Array(1000000).fill(1));');
  assert.equal(result.ok, false);
  assert.match(result.text, /InternalError: out of memory/);
});

test("a promise that can never settle is rejected immediately", async () => {
  const started = Date.now();
  const result = await run('await new Promise(() => {});');
  assert.equal(result.ok, false);
  assert.match(result.text, /The script is waiting on a promise that can never settle/);
  assert.ok(Date.now() - started < 5000, "the deadlock was not detected immediately");
  assert.ok(result.wallMs < 5000, `wallMs was ${result.wallMs}`);
});

test("models.classify runs a classifier call against a mock decision server", async (t) => {
  const bodies = [];
  const server = http.createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    if (request.url === "/v1/models") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ data: [{ id: "h2o-lightning-4b" }] }));
      return;
    }
    bodies.push(JSON.parse(Buffer.concat(chunks).toString("utf8")));
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({ answers: { urgent: { type: "noul", noul: 0.82 } } }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  const url = `http://127.0.0.1:${server.address().port}`;
  const modelRuntime = createModelRuntime({ decisionUrl: url, decisionAuxUrl: url, llmUrl: url, llmAuxUrl: url, imageUrl: "" });
  const code = `
    const one = await models.getModelOfType("classifier", "local", "h2o-lightning-4b");
    const available = await models.getAvailableOfType("classifier");
    const result = await models.classify(one, { state: { message: "broken page" }, questions: { urgent: { type: "bool", instructions: "Is this urgent?", criteria: { true: "blocking", false: "fine" } } } });
    text(JSON.stringify({ id: one.id, available: available.some((model) => model.id === "h2o-lightning-4b"), stop: result.stopReason, answer: result.answers.urgent }));
    text(JSON.stringify((await models.getModelsOfType("classifier")).map((model) => model.id).sort()));
  `;
  const result = await executeCodemode({ code, tools: [], skills: [], storePath: null, modelRuntime });
  assert.equal(result.ok, true);
  assert.match(result.text, /\{"id":"h2o-lightning-4b","available":true,"stop":"stop","answer":\{"type":"bool","probability":0.82\}\}/);
  assert.match(result.text, /\["h2o-lightning-4b","imajev-4b"\]/);
  assert.deepEqual(result.calls.map((call) => `${call.name}:${call.status}`), ["models.classify:ok"]);
  assert.equal(bodies.at(-1).model, "h2o-lightning-4b");
  assert.equal(bodies.at(-1).questions.urgent.type, "noul");
});

test("unparseable source fails without starting the sandbox", async () => {
  const empty = await executeCodemode({ code: "", tools: [], skills: [], storePath: null });
  assert.equal(empty.ok, false);
  assert.match(empty.error, /empty/);
  const bad = await executeCodemode({ code: '// @options: {"max_output_tokens": "lots"}\ntext(1);', tools: [], skills: [], storePath: null });
  assert.equal(bad.ok, false);
  assert.match(bad.error, /max_output_tokens/);
});

test("vendored tokenize and rankDocuments follow the Pi ranking contract", () => {
  assert.deepEqual(tokenize("Searching the issues"), ["searching", "issue"]);
  assert.deepEqual(tokenize("Searches issues"), ["search", "issue"]);
  const documents = [
    { name: "mcp__docs__search", text: toolSearchText({ description: "Search documents", inputSchema: { type: "object", properties: { query: { type: "string", description: "words to search" } } } }) },
    { name: "mcp__docs__read", text: toolSearchText({ description: "Read a document", inputSchema: { type: "object", properties: { path: { type: "string" } } } }) },
  ];
  const ranked = rankDocuments("search documents", documents, 2);
  assert.equal(ranked[0], "mcp__docs__search");
  assert.deepEqual(rankDocuments("", documents, 2), []);
  assert.deepEqual(rankDocuments("documents", documents, 0), []);
});

test("renderCodemodeDescription fits the token budget", () => {
  const full = renderCodemodeDescription();
  assert.match(full, /tools\.<name>/);
  assert.match(full, /api\(\.\.\.\)/);
  assert.match(full, /api\(\)/);
  assert.match(full, /searchTools/);
  assert.match(full, /models/);
  const short = renderCodemodeDescription({ maxTokens: 30 });
  assert.ok(short.length <= 30 * 4 + 2, `length ${short.length}`);
  assert.ok(short.endsWith("…"));
  assert.equal(renderCodemodeDescription({ maxTokens: 0 }), "\n…");
});
