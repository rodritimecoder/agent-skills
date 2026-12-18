import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { test } from "node:test";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");
const SKILL_MD = path.join(ROOT, "SKILL.md");
const PLUGIN_JS = path.join(ROOT, "plugin", "omnicli-route.js");
const HOOK_PY = path.join(ROOT, "hooks", "agy_omnicli_hook.py");
const MAX_TOTAL_LOC = 1800;
const MAX_FILE_LOC = 1000;
const MAX_TURN0_TOKENS = 600;
const CHARS_PER_TOKEN = 4;

const TOTAL_LOC_SKIP_DIRS = new Set(["node_modules", ".venv", ".local", "tests", "__pycache__", ".git"]);
const FILE_LOC_SKIP_DIRS = new Set(["node_modules", ".venv", ".local", "__pycache__", ".git"]);
// License note: pi-discovery.mjs is a vendored upstream port, excluded from the hand-written LOC budget.
const TOTAL_LOC_SKIP_FILES = new Set(["package-lock.json", ".omnicli_trace.jsonl", "pi-discovery.mjs", "REVIEW.md"]);
const SOURCE_SUFFIXES = new Set([".mjs", ".js", ".py"]);

function walk(dir, skipDirs, files = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!skipDirs.has(entry.name)) walk(full, skipDirs, files);
    } else if (entry.isFile()) {
      files.push(full);
    }
  }
  return files;
}

function lineCount(file) {
  const text = fs.readFileSync(file, "utf8");
  return text.split("\n").length - (text.endsWith("\n") ? 1 : 0);
}

function rel(file) {
  return path.relative(ROOT, file).split(path.sep).join("/");
}

function pad(value, width) {
  return String(value).padStart(width);
}

test(`total non-test LOC stays under ${MAX_TOTAL_LOC}`, () => {
  const counted = walk(ROOT, TOTAL_LOC_SKIP_DIRS)
    .filter((file) => !TOTAL_LOC_SKIP_FILES.has(path.basename(file)))
    .filter((file) => !/\.test\.(mjs|js)$/i.test(path.basename(file)))
    .map((file) => ({ file: rel(file), loc: lineCount(file) }))
    .sort((a, b) => b.loc - a.loc);
  const total = counted.reduce((sum, row) => sum + row.loc, 0);
  console.log(`[lean-budget] total non-test LOC: ${total} across ${counted.length} file(s); limit < ${MAX_TOTAL_LOC}`);
  for (const row of counted.slice(0, 8)) console.log(`  ${pad(row.loc, 5)}  ${row.file}`);
  assert.ok(
    total < MAX_TOTAL_LOC,
    `total non-test LOC is ${total} (limit < ${MAX_TOTAL_LOC}); largest: ${counted
      .slice(0, 6)
      .map((row) => `${row.file} (${row.loc})`)
      .join(", ")}`,
  );
});

test(`every source file stays under ${MAX_FILE_LOC} lines`, () => {
  const checked = walk(ROOT, FILE_LOC_SKIP_DIRS).filter((file) => SOURCE_SUFFIXES.has(path.extname(file)));
  let largest = { file: "", loc: 0 };
  const over = [];
  for (const file of checked) {
    const loc = lineCount(file);
    if (loc > largest.loc) largest = { file: rel(file), loc };
    if (loc >= MAX_FILE_LOC) over.push({ file: rel(file), loc });
  }
  console.log(
    `[lean-budget] per-file ceiling: ${checked.length} source file(s); largest ${largest.file} (${largest.loc} lines); limit < ${MAX_FILE_LOC}`,
  );
  assert.deepEqual(
    over,
    [],
    `files at or over ${MAX_FILE_LOC} lines: ${over.map((row) => `${row.file} (${row.loc})`).join(", ")}`,
  );
});

function decodePythonLiteral(literal) {
  const body = literal.slice(1, -1);
  let out = "";
  for (let i = 0; i < body.length; i += 1) {
    const ch = body[i];
    if (ch !== "\\") {
      out += ch;
      continue;
    }
    const next = body[i + 1];
    i += 1;
    if (next === "n") out += "\n";
    else if (next === "t") out += "\t";
    else if (next === "r") out += "\r";
    else if (next === "\n") out += "";
    else out += next;
  }
  return out;
}

function pythonStringLiterals(region) {
  const literal = /"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g;
  return [...region.matchAll(literal)].map((match) => decodePythonLiteral(match[0])).join("");
}

function readRouting() {
  const source = fs.readFileSync(HOOK_PY, "utf8");
  const marker = /^ROUTING\s*=\s*/m.exec(source);
  if (!marker) return { text: "", origin: "ROUTING missing" };
  const rest = source.slice(marker.index + marker[0].length);
  const triple = /^[rbuf]*("""|''')/.exec(rest);
  if (triple) {
    const quote = triple[1];
    const start = triple[0].length;
    const end = rest.indexOf(quote, start);
    const body = end === -1 ? rest.slice(start) : rest.slice(start, end);
    return { text: body, origin: "ROUTING block scalar" };
  }
  let region;
  if (rest.startsWith("(")) {
    const end = rest.search(/\n\)/);
    region = end === -1 ? rest : rest.slice(0, end);
  } else {
    const end = rest.indexOf("\n");
    region = end === -1 ? rest : rest.slice(0, end);
  }
  return { text: pythonStringLiterals(region), origin: "ROUTING string literals" };
}

async function captureRegisteredTools(plugin) {
  if (!plugin || typeof plugin.setup !== "function") return [];
  const registered = [];
  const editor = {
    namespace: () => {},
    add: (tool) => {
      registered.push(tool);
    },
  };
  const ctx = {
    tool: { transform: async (fn) => fn(editor), hook: async () => {} },
    session: { hook: () => {} },
    location: {},
  };
  const previous = process.env.OMNICLI_ROUTE_OFF;
  delete process.env.OMNICLI_ROUTE_OFF;
  try {
    await plugin.setup(ctx);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_ROUTE_OFF;
    else process.env.OMNICLI_ROUTE_OFF = previous;
  }
  return registered;
}

async function execToolSpec() {
  const source = fs.readFileSync(PLUGIN_JS, "utf8");
  try {
    const mod = await import(pathToFileURL(PLUGIN_JS).href);
    if (mod.EXEC_TOOL_SPEC != null) {
      const spec = mod.EXEC_TOOL_SPEC;
      return { text: typeof spec === "string" ? spec : JSON.stringify(spec), origin: "EXEC_TOOL_SPEC export" };
    }
    const registered = await captureRegisteredTools(mod.default);
    const exec = registered.find((tool) => tool && tool.name === "exec");
    if (exec) {
      return {
        text: JSON.stringify({ name: exec.name, description: exec.description, input: exec.input }),
        origin: "plugin setup() registration",
      };
    }
  } catch (error) {
    console.log(`[lean-budget] plugin import failed (${error.message}); falling back to source extraction`);
  }
  const sliced = source.match(/def\(\s*"exec",([\s\S]*?)additionalProperties:\s*false/);
  if (sliced) return { text: sliced[0], origin: "reporting regex slice" };
  return { text: source, origin: "plugin file text" };
}

test(`turn-0 surface stays under ${MAX_TURN0_TOKENS} tokens`, async () => {
  const skillChars = fs.readFileSync(SKILL_MD, "utf8").length;
  const spec = await execToolSpec();
  const routing = readRouting();
  const totalChars = skillChars + spec.text.length + routing.text.length;
  const turn0Tokens = Math.ceil(totalChars / CHARS_PER_TOKEN);
  const rows = [
    ["SKILL.md", skillChars],
    [`exec spec (${spec.origin})`, spec.text.length],
    [`routing (${routing.origin})`, routing.text.length],
  ];
  console.log(
    `[lean-budget] turn-0 tokens: ${turn0Tokens} over ${totalChars} chars; limit < ${MAX_TURN0_TOKENS}`,
  );
  for (const [label, chars] of rows) {
    console.log(`  ${pad(chars, 5)} chars  ${pad(Math.ceil(chars / CHARS_PER_TOKEN), 4)} tokens  ${label}`);
  }
  assert.ok(
    turn0Tokens < MAX_TURN0_TOKENS,
    `turn-0 payload is ${turn0Tokens} tokens over ${totalChars} chars (limit < ${MAX_TURN0_TOKENS}): ${rows
      .map(([label, chars]) => `${label} ${chars} chars`)
      .join(", ")}`,
  );
});
