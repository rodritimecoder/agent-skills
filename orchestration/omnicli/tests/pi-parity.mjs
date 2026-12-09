import { chmodSync, existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { executeCodemode } from "../lib/codemode.mjs";
import { createDispatcher } from "../lib/mcp.mjs";

/**
 * pi-parity.mjs — differential parity runner for omnicli codemode (Task 3.1, plan "omnicli-pi-exact").
 *
 * One corpus of codemode scripts is executed through every face and the resulting
 * texts are compared byte-for-byte after the normalization below. Cross-face
 * equality is the only oracle: no expectation is copied from observed omnicli
 * output. Shape probes (keys, types, lengths, equality flags) ride inside the
 * script outputs themselves, so they are part of the compared text.
 *
 * Expectations derive from the Pi spec: the codemode tool description and the
 * discovery semantics vendored in lib/pi-discovery.mjs, pinned at upstream
 * commit c63b40f4ae6695eabd902e5fb5114a7d1ed64047 (discovery.ts + ranking.ts).
 *
 * Faces:
 *   f1          executeCodemode (lib/codemode.mjs) direct; compared text is result.text.
 *   f2          MCP dispatch via createDispatcher({allowExec: true, executor}) from
 *               lib/mcp.mjs; compared text is reply.result.content[0].text.
 *               Fixture cases inject executor = (opts) => executeCodemode({code: opts.code,
 *               tools: FIXTURES, skills: [], storePath: null, timeoutMs: opts.timeoutMs,
 *               maxCalls: opts.maxCalls, maxOutputTokens: opts.maxOutputTokens, decide}).
 *               Real-catalog cases inject no executor (the default real executor).
 *   f3          plugin execute fn captured from a stub fakeCtx setup() (pattern from
 *               tests/test_plugin.mjs), with OMNICLI_BIN set to a shim exec'ing
 *               `node <repo>/orchestration/omnicli/omnicli.mjs` (real catalog + real
 *               policy via the CLI --json envelope); compared text is the returned
 *               {content} string.
 *   mcp-alias   F2 called as omni_exec{script} (hidden legacy alias), Tier A only.
 *   plugin-legacy
 *               F3 called as execute({script}) (legacy param), Tier B only.
 *
 * Normalization — ONLY these, applied to each face result before comparing:
 *   (1) /Wall time \d+\.\d seconds/ -> "Wall time <t>"
 *   (2) temp paths matching /\/tmp\/[^\s)\]]+/ -> "<tmp>"
 *   (3) trailing newlines stripped from each face result before compare
 *       (MCP finishText trims; plugin/F1 do not).
 * Nothing else.
 *
 * Every case output is kept below the MCP max_bytes default refusal (16000
 * bytes) by slicing inside the script where the full answer could exceed it.
 *
 * Search cases A6, A7, B4 and B5 record their top-1 hit name in a `top1` field
 * of the script's JSON output; TOP1 is the percent of those cases whose top-1
 * name agrees across all of the case's faces.
 *
 * Output: one "PASS <id> faces=<list>" or "FAIL <id> ..." line per case (FAIL
 * lines carry the first-divergence index and snippets), then exactly:
 *   SCORE=<integer percent of cases byte-equal across their faces>
 *   TOP1=<integer percent of search cases whose top-1 name agrees across faces>
 * Exit 0 iff SCORE=100 and TOP1=100, else exit 1.
 *
 * Environment isolation: OMNICLI_BIN points at a temp shim; the plugin module
 * is imported with HOME pinned to the temp root (its PLANS_DIR is captured at
 * import) and HOME is then restored so every face loads the identical real
 * catalog/policy discovery; OMNICLI_DB is pinned to the pre-existing default
 * catalog.db when that file exists so the temp HOME cannot hide the real
 * catalog. MCP audit logs go to a temp file. Fixture cases always use
 * storePath: null.
 */
export async function main() {
  const HERE = dirname(fileURLToPath(import.meta.url));
  const OMNICLI_DIR = resolve(HERE, "..");
  const OMNICLI_MJS = join(OMNICLI_DIR, "omnicli.mjs");
  const PLUGIN_JS = join(OMNICLI_DIR, "plugin", "omnicli-route.js");

  const originalHome = process.env.HOME;
  const defaultDb = join(homedir(), ".local", "share", "omnicli", "catalog.db");
  if (!process.env.OMNICLI_DB && existsSync(defaultDb)) process.env.OMNICLI_DB = defaultDb;
  const tempRoot = mkdtempSync(join(tmpdir(), "omnicli-pi-parity-"));
  const auditPath = join(tempRoot, "mcp-audit.jsonl");
  const shimPath = join(tempRoot, "omnicli");
  writeFileSync(shimPath, `#!/bin/sh\nexec node ${JSON.stringify(OMNICLI_MJS)} "$@"\n`, "utf8");
  chmodSync(shimPath, 0o755);
  process.env.OMNICLI_BIN = shimPath;
  delete process.env.OMNICLI_ROUTE_OFF;

  function fakeCtx() {
    const tools = new Map();
    const hooks = {};
    const editor = {
      add(def) {
        tools.set(def.name, def);
      },
    };
    return {
      location: { directory: tempRoot, project: { canonical: tempRoot } },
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
    };
  }

  let pluginExecute;
  process.env.HOME = tempRoot;
  try {
    const pluginMod = await import(`${pathToFileURL(PLUGIN_JS).href}?pi-parity=${Date.now()}`);
    const ctx = fakeCtx();
    await pluginMod.default.setup(ctx);
    pluginExecute = ctx._tools.get("codemode")?.execute;
  } finally {
    if (originalHome === undefined) delete process.env.HOME;
    else process.env.HOME = originalHome;
  }
  if (typeof pluginExecute !== "function") throw new Error("pi-parity: plugin setup did not register a codemode execute fn");

  const normalize = (text) =>
    String(text ?? "")
      .replace(/Wall time \d+\.\d seconds/g, "Wall time <t>")
      .replace(/\/tmp\/[^\s)\]]+/g, "<tmp>")
      .replace(/\n+$/, "");

  function fixtureTools() {
    const mk = (id, summary, outcome) => ({
      id,
      summary,
      contract: {},
      path: null,
      argv: [],
      _execute: async () => outcome,
    });
    return [
      mk("alpha/echo", "Echo the given text back to the caller", "echoed"),
      mk("alpha/write", "Write a file to disk", "written"),
      mk("beta/search", "Search the document index for matches", "found"),
    ];
  }

  function fixtureDispatch(decide) {
    return createDispatcher({
      allowExec: true,
      auditPath,
      executor: (opts) =>
        executeCodemode({
          code: opts.code,
          tools: fixtureTools(),
          skills: [],
          storePath: null,
          timeoutMs: opts.timeoutMs,
          maxCalls: opts.maxCalls,
          maxOutputTokens: opts.maxOutputTokens,
          decide,
        }),
    });
  }

  const realDispatch = createDispatcher({ allowExec: true, auditPath });

  async function mcpText(dispatch, code, { name = "codemode", arg = "code" } = {}) {
    const reply = await dispatch(
      { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: { [arg]: code } } },
      {},
    );
    return reply?.result?.content?.[0]?.text ?? JSON.stringify(reply ?? null);
  }

  const A1_SCRIPT = `text(await tools.alpha_echo({text:"hi"}));`;
  const MODEL_SCRIPT = `const model = await models.getModelOfType("classifier", "local", "h2o-lightning-4b"); text(JSON.stringify({id: model?.id}));`;
  const CLASSIFY_BAD_SCRIPT = `const model = await models.getModelOfType("classifier", "local", "h2o-lightning-4b"); await models.classify(model, "nope");`;
  const THROW_SCRIPT = `throw new Error("boom");`;
  const B8_SCRIPT = `const out = await tools.omnicli_omnicli_status({}); text(JSON.stringify({type: typeof out, firstLine: String(out).split("\\n")[0]}));`;

  const allowAll = () => true;
  const denyAll = () => false;

  const cases = [
    { id: "A1", kind: "fixture", decide: allowAll, script: A1_SCRIPT },
    { id: "A2", kind: "fixture", decide: allowAll, script: `text(await tools["alpha/echo"]({text:"hi"}));` },
    {
      id: "A3",
      kind: "fixture",
      decide: allowAll,
      script: `const upper = await api("ALPHA"); const lower = await api("alpha"); text(JSON.stringify({equal: upper === lower, head: String(upper).slice(0, 200)}));`,
    },
    { id: "A4", kind: "fixture", decide: allowAll, script: `text(await api("alpha/echo"));` },
    { id: "A5", kind: "fixture", decide: allowAll, script: `text(await api({query: "echo"}));` },
    {
      id: "A6",
      kind: "fixture",
      decide: allowAll,
      search: true,
      script: `const hits = await searchTools("echo"); text(JSON.stringify({top1: hits[0]?.name ?? null, hits: hits.map((hit) => ({keys: Object.keys(hit).sort(), name: hit.name, hasDesc: typeof hit.description === "string" && hit.description.length > 0, descLen: hit.description.length}))}));`,
    },
    {
      id: "A7",
      kind: "fixture",
      decide: allowAll,
      search: true,
      script: `const hits = await searchTools("index", {limit: 2}); text(JSON.stringify({top1: hits[0]?.name ?? null, hits: hits.map((hit) => ({keys: Object.keys(hit).sort(), name: hit.name, hasDesc: typeof hit.description === "string" && hit.description.length > 0}))}));`,
    },
    {
      id: "A8",
      kind: "fixture",
      decide: allowAll,
      script: `const alpha = await searchTools("echo", {namespace: "alpha"}); const beta = await searchTools("echo", {namespace: "beta"}); text(JSON.stringify({alpha: alpha.map((hit) => hit.name), beta: beta.map((hit) => hit.name), betaCount: beta.length}));`,
    },
    {
      id: "A9",
      kind: "fixture",
      decide: allowAll,
      script: `const hit = await describeTool("alpha/echo"); const miss = await describeTool("nope/nope"); text(JSON.stringify({hitType: typeof hit, hitFirstLine: String(hit).split("\\n")[0], missType: typeof miss, missIsUndefined: miss === undefined}));`,
    },
    {
      id: "A10",
      kind: "fixture",
      decide: allowAll,
      script: `const alpha = await describeNamespace("alpha"); const upper = await describeNamespace("ALPHA"); text(JSON.stringify({alpha, upperType: typeof upper, upperIsUndefined: upper === undefined}));`,
    },
    {
      id: "A11",
      kind: "fixture",
      decide: allowAll,
      script: `const entry = ALL_TOOLS.find((tool) => tool.name === "alpha_echo"); const summary = "Echo the given text back to the caller"; text(JSON.stringify({found: entry !== undefined, descLen: entry ? entry.description.length : 0, summaryLen: summary.length, descLonger: entry ? entry.description.length > summary.length : false, hasDeclaration: entry ? entry.description.includes("declare const tools:") : false}));`,
    },
    { id: "A12", kind: "fixture", decide: allowAll, script: MODEL_SCRIPT },
    { id: "A13", kind: "fixture", decide: allowAll, script: CLASSIFY_BAD_SCRIPT },
    { id: "A14", kind: "fixture", decide: denyAll, script: A1_SCRIPT },
    { id: "A15", kind: "fixture", decide: allowAll, script: THROW_SCRIPT },
    { id: "A16", kind: "mcp-alias", script: A1_SCRIPT },
    {
      id: "B1",
      kind: "real",
      script: `const out = String(await api("omnicli")); text(out.length > 15000 ? out.slice(0, 3000) : out);`,
    },
    {
      id: "B2",
      kind: "real",
      script: `const upper = await api("OMNICLI"); const lower = await api("omnicli"); text(JSON.stringify({equal: upper === lower, head: String(upper).slice(0, 1000)}));`,
    },
    { id: "B3", kind: "real", script: `text(String(await api({query: "omnicli status"})).slice(0, 3000));` },
    {
      id: "B4",
      kind: "real",
      search: true,
      script: `const hits = await searchTools("status", {limit: 3}); text(JSON.stringify({top1: hits[0]?.name ?? null, hits: hits.map((hit) => ({name: hit.name, hasDesc: typeof hit.description === "string" && hit.description.length > 0}))}));`,
    },
    {
      id: "B5",
      kind: "real",
      search: true,
      script: `const hits = await searchTools("document index", {limit: 3}); text(JSON.stringify({top1: hits[0]?.name ?? null, hits: hits.map((hit) => ({name: hit.name, hasDesc: typeof hit.description === "string" && hit.description.length > 0}))}));`,
    },
    {
      id: "B6",
      kind: "real",
      script: `const t = (await searchTools("status"))[0].name; const d = await describeTool(t); text(JSON.stringify({t, descType: typeof d, descHead: String(d).slice(0, 120)}));`,
    },
    {
      id: "B7",
      kind: "real",
      script: `const described = await describeTool("nope/definitely-missing"); text(JSON.stringify({type: typeof described, isUndefined: described === undefined}));`,
    },
    { id: "B8", kind: "real", script: B8_SCRIPT },
    { id: "B9a", kind: "real", script: MODEL_SCRIPT },
    { id: "B9b", kind: "real", script: CLASSIFY_BAD_SCRIPT },
    { id: "B10", kind: "real", script: THROW_SCRIPT },
    { id: "B11", kind: "plugin-legacy", script: B8_SCRIPT },
  ];

  async function runCase(def) {
    const texts = new Map();
    if (def.kind === "fixture") {
      const f1 = await executeCodemode({ code: def.script, tools: fixtureTools(), skills: [], storePath: null, decide: def.decide });
      texts.set("f1", f1.text);
      texts.set("f2", await mcpText(fixtureDispatch(def.decide), def.script));
    } else if (def.kind === "real") {
      const f1 = await executeCodemode({ code: def.script });
      texts.set("f1", f1.text);
      texts.set("f2", await mcpText(realDispatch, def.script));
      texts.set("f3", (await pluginExecute({ code: def.script })).content);
    } else if (def.kind === "mcp-alias") {
      const dispatch = fixtureDispatch(allowAll);
      texts.set("mcp-alias", await mcpText(dispatch, def.script, { name: "omni_exec", arg: "script" }));
      texts.set("mcp", await mcpText(dispatch, def.script, { name: "codemode", arg: "code" }));
    } else if (def.kind === "plugin-legacy") {
      texts.set("plugin-legacy", (await pluginExecute({ script: def.script })).content);
      texts.set("plugin", (await pluginExecute({ code: def.script })).content);
    } else {
      throw new Error(`unknown case kind ${def.kind}`);
    }
    return texts;
  }

  function firstDivergence(reference, other) {
    const limit = Math.min(reference.length, other.length);
    let index = 0;
    while (index < limit && reference[index] === other[index]) index += 1;
    const snippet = (text) => JSON.stringify(text.slice(Math.max(0, index - 60), index + 120));
    return { index, snippet };
  }

  const extractTop1 = (text) => {
    const match = String(text ?? "").match(/"top1":\s*"([^"]+)"/);
    return match ? match[1] : null;
  };

  function runCaseFaces(def) {
    if (def.kind === "fixture") return ["f1", "f2"];
    if (def.kind === "real") return ["f1", "f2", "f3"];
    if (def.kind === "mcp-alias") return ["mcp-alias", "mcp"];
    return ["plugin-legacy", "plugin"];
  }

  let passed = 0;
  let searchTotal = 0;
  let searchPassed = 0;

  try {
    for (const def of cases) {
      const faces = runCaseFaces(def);
      let texts;
      try {
        texts = await runCase(def);
      } catch (error) {
        console.log(`FAIL ${def.id} faces=${faces.join(",")} error=${JSON.stringify(error instanceof Error ? error.message : String(error))}`);
        if (def.search) searchTotal += 1;
        continue;
      }
      const entries = faces.map((face) => [face, normalize(texts.get(face))]);
      const [referenceFace, referenceText] = entries[0];
      const divergent = entries.find(([, text]) => text !== referenceText);
      if (!divergent) {
        passed += 1;
        console.log(`PASS ${def.id} faces=${faces.join(",")}`);
      } else {
        const { index, snippet } = firstDivergence(referenceText, divergent[1]);
        console.log(
          `FAIL ${def.id} faces=${faces.join(",")} divergence@${index} ${referenceFace}=${snippet(referenceText)} ${divergent[0]}=${snippet(divergent[1])}`,
        );
      }
      if (def.search) {
        searchTotal += 1;
        const top1s = faces.map((face) => extractTop1(texts.get(face)));
        if (top1s.every((top1) => top1 === top1s[0])) searchPassed += 1;
      }
    }
  } finally {
    rmSync(tempRoot, { recursive: true, force: true });
  }

  const score = Math.round((passed / cases.length) * 100);
  const top1 = searchTotal === 0 ? 100 : Math.round((searchPassed / searchTotal) * 100);
  console.log(`SCORE=${score}`);
  console.log(`TOP1=${top1}`);
  process.exitCode = score === 100 && top1 === 100 ? 0 : 1;
  return { score, top1 };
}

await main();
