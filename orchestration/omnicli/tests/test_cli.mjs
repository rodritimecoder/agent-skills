import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { after, test } from "node:test";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const CLI = resolve(HERE, "..", "omnicli.mjs");
const REPO = resolve(HERE, "..", "..", "..");
const PORTS = [8000, 8080, 8081, 8082, 8083, 8084, 8087, 8089, 8091, 9222];
const roots = [];

function sandbox() {
  const root = mkdtempSync(join(tmpdir(), "omnicli-cli-"));
  roots.push(root);
  return { root, home: join(root, "home"), db: join(root, "data", "catalog.db") };
}

function envFor(box, extra = {}) {
  return { ...process.env, HOME: box.home, OMNICLI_DB: box.db, ...extra };
}

function run(args, box, { cwd = REPO, env = {}, input } = {}) {
  return spawnSync(process.execPath, [CLI, ...args], {
    cwd,
    env: envFor(box, env),
    encoding: "utf8",
    input,
    timeout: 120000,
  });
}

function firstToolId(box) {
  const con = new DatabaseSync(box.db, { readOnly: true });
  try { return con.prepare("SELECT id FROM tools ORDER BY id LIMIT 1").get()?.id; }
  finally { con.close(); }
}

after(() => {
  for (const root of roots) rmSync(root, { recursive: true, force: true });
});

test("the CLI entry point is executable and within the line budget", () => {
  const text = readFileSync(CLI, "utf8");
  assert.ok(statSync(CLI).mode & 0o111, "omnicli.mjs must be executable");
  assert.ok((text.match(/\n/g) || []).length <= 220, "omnicli.mjs must stay <= 220 lines");
  assert.ok(!text.includes("readline.createInterface"));
  assert.ok(!text.includes("--input-type=module"));
});

test("--help, -h and no arguments print the verb list, --help and --json", () => {
  const box = sandbox();
  for (const args of [["--help"], ["-h"], []]) {
    const result = run(args, box);
    assert.equal(result.status, 0, result.stderr);
    const text = `${result.stdout}${result.stderr}`;
    assert.match(text, /\{exec,index,enable,disable,policy,status,mcp\}/);
    assert.ok(text.includes("--help"));
    assert.ok(text.includes("--json"));
  }
});

test("bare -c executes a JavaScript plan", () => {
  const box = sandbox();
  const result = run(["-c", "return 6 * 7;"], box);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /42/);
});

test("exec reads a script file, writes --out and emits --json", () => {
  const box = sandbox();
  const script = join(box.root, "plan.mjs");
  writeFileSync(script, "return 'hello-from-script';\n");
  const outFile = join(box.root, "out.txt");
  const result = run(["exec", script, "--out", outFile, "--json"], box);
  assert.equal(result.status, 0, result.stderr);
  const payload = JSON.parse(result.stdout);
  assert.equal(payload.ok, true);
  assert.match(payload.text, /hello-from-script/);
  assert.match(readFileSync(outFile, "utf8"), /hello-from-script/);
});

test("exec - reads the plan from stdin", () => {
  const box = sandbox();
  const result = run(["exec", "-", "--json"], box, { input: "return 21 * 2;\n" });
  assert.equal(result.status, 0, result.stderr);
  assert.match(JSON.parse(result.stdout).text, /42/);
});

test("exec --quiet omits the status header", () => {
  const box = sandbox();
  const result = run(["exec", "-c", "return 'quiet-body';", "--quiet"], box);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /quiet-body/);
  assert.ok(!result.stdout.includes("Script completed"));
});

test(".py paths and --lang py/python fail with exit 2 and the retirement phrase", () => {
  const box = sandbox();
  const plan = join(box.root, "plan.py");
  writeFileSync(plan, "print('ok')\n");
  const cases = [
    ["exec", plan, "--json"],
    ["exec", plan],
    ["exec", "-c", "return 1;", "--lang", "py"],
    ["exec", "-c", "return 1;", "--lang", "python", "--json"],
    [plan],
  ];
  for (const args of cases) {
    const result = run(args, box);
    assert.equal(result.status, 2, `${args.join(" ")} -> rc=${result.status}`);
    assert.match(result.stderr, /Python plans are retired/, args.join(" "));
  }
});

test("index --check is read-only and never creates the database", () => {
  const box = sandbox();
  assert.equal(existsSync(box.db), false);
  const result = run(["index", "--check", "--json"], box);
  assert.equal(result.status, 1, result.stderr);
  const payload = JSON.parse(result.stdout);
  assert.equal(payload.fresh, false);
  assert.equal(payload.db, box.db);
  assert.equal(existsSync(box.db), false);
});

test("index --rebuild builds the catalog and index --check then reports fresh", () => {
  const box = sandbox();
  const build = run(["index", "--rebuild", "--no-contracts", "--json"], box);
  assert.equal(build.status, 0, build.stderr);
  const summary = JSON.parse(build.stdout);
  assert.equal(summary.rebuilt, true);
  assert.ok(summary.skills > 0);
  assert.ok(summary.tools > 0);
  assert.equal(summary.db, box.db);
  assert.ok(existsSync(box.db));
  const check = run(["index", "--check", "--json"], box);
  assert.equal(check.status, 0, check.stderr);
  assert.equal(JSON.parse(check.stdout).fresh, true);
});

test("enable, disable and policy gate a real tool id", () => {
  const box = sandbox();
  const build = run(["index", "--rebuild", "--no-contracts", "--json"], box);
  assert.equal(build.status, 0, build.stderr);
  const toolId = firstToolId(box);
  assert.ok(toolId);

  const enabled = run(["enable", toolId, "--json"], box);
  assert.equal(enabled.status, 0, enabled.stderr);
  const enabledPayload = JSON.parse(enabled.stdout);
  assert.equal(enabledPayload.action, "enabled");
  assert.deepEqual(enabledPayload.tools, [toolId]);

  const shown = run(["policy", toolId, "--json"], box);
  assert.equal(shown.status, 0, shown.stderr);
  assert.equal(JSON.parse(shown.stdout).enabled, true);

  const disabled = run(["disable", toolId, "--json"], box);
  assert.equal(disabled.status, 0, disabled.stderr);
  assert.equal(JSON.parse(disabled.stdout).action, "disabled");
  assert.equal(JSON.parse(run(["policy", toolId, "--json"], box).stdout).enabled, false);

  const viaPolicy = run(["policy", "enable", toolId, "--json"], box);
  assert.equal(viaPolicy.status, 0, viaPolicy.stderr);
  assert.equal(JSON.parse(viaPolicy.stdout).action, "enabled");
  assert.equal(JSON.parse(run(["policy", toolId, "--json"], box).stdout).enabled, true);

  const summary = JSON.parse(run(["policy", "--json"], box).stdout);
  assert.ok(summary.tools > 0);
  assert.equal(summary.enabled + summary.disabled.length, summary.tools);
});

test("status --json probes the literal loopback ports and reports the catalog", () => {
  const box = sandbox();
  const result = run(["status", "--json"], box);
  assert.equal(result.status, 0, result.stderr);
  const payload = JSON.parse(result.stdout);
  assert.deepEqual(payload.services.map((service) => service.port), PORTS);
  for (const service of payload.services) {
    assert.ok(["ONLINE", "DEGRADED", "OFFLINE"].includes(service.status));
    assert.equal(service.local_url, `http://127.0.0.1:${service.port}`);
  }
  assert.equal(typeof payload.catalog, "object");
  assert.ok("tailscale_address" in payload);
});

test("mcp --help documents --no-exec and the transport flags", () => {
  const box = sandbox();
  const result = run(["mcp", "--help"], box);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /--no-exec/);
  assert.match(result.stdout, /--http/);
  assert.match(result.stdout, /--host/);
  assert.match(result.stdout, /--port/);
});

test("mcp stdio runs initialize, tools/list and tools/call without stubs", async () => {
  const box = sandbox();
  const messages = [
    { jsonrpc: "2.0", id: 1, method: "initialize", params: {} },
    { jsonrpc: "2.0", id: 2, method: "tools/list", params: {} },
    { jsonrpc: "2.0", id: 3, method: "tools/call", params: { name: "omni_exec", arguments: { script: "return 6 * 7;" } } },
  ];
  const result = await new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(process.execPath, [CLI, "mcp"], { cwd: REPO, env: envFor(box, { OMNICLI_MCP_ALLOW_EXEC: "1" }) });
    let stdout = "", stderr = "";
    child.stdout.on("data", (chunk) => { stdout += chunk; });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    child.on("error", rejectPromise);
    child.on("close", (code) => resolvePromise({ code, stdout, stderr }));
    child.stdin.end(`${messages.map((message) => JSON.stringify(message)).join("\n")}\n`);
  });
  assert.equal(result.code, 0, result.stderr);
  const replies = result.stdout.trim().split("\n").filter(Boolean).map((line) => JSON.parse(line));
  assert.equal(replies.length, 3);
  assert.equal(replies[0].result.serverInfo.name, "omnicli-mcp");
  assert.deepEqual(replies[1].result.tools.map((tool) => tool.name), ["omni_exec"]);
  assert.equal(replies[2].result.isError, false);
  assert.match(replies[2].result.content[0].text, /42/);
});
