#!/usr/bin/env node
import fs from "node:fs";
import http from "node:http";
import { spawnSync } from "node:child_process";
import { DatabaseSync } from "node:sqlite";
import { checkFreshness, ensureBuilt, loadCatalog, dbPath } from "./lib/catalog.mjs";
import * as policy from "./lib/policy.mjs";
import { runMcp } from "./lib/mcp.mjs";

const PROBE_PORTS = [8000, 8080, 8081, 8082, 8083, 8084, 8087, 8089, 8091, 9222];
const VERBS = new Set(["exec", "index", "enable", "disable", "policy", "status", "mcp"]);

const out = (text) => process.stdout.write(text.endsWith("\n") ? text : `${text}\n`);
const err = (text) => process.stderr.write(text.endsWith("\n") ? text : `${text}\n`);
const jout = (value) => out(JSON.stringify(value, null, 2));

function parse(argv, { bool = [], value = [] } = {}) {
  const bs = new Set(bool), vs = new Set(value), opts = { _: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--") { opts._.push(...argv.slice(i + 1)); break; }
    const eq = arg.startsWith("--") ? arg.indexOf("=") : -1;
    const key = eq > 0 ? arg.slice(0, eq) : arg;
    if (bs.has(key)) opts[key] = true;
    else if (vs.has(key)) opts[key] = eq > 0 ? arg.slice(eq + 1) : argv[++i];
    else opts._.push(arg);
  }
  return opts;
}

const HELP = `usage: omnicli {exec,index,enable,disable,policy,status,mcp} ...

  omnicli exec [script|-] [-c JS] [--lang LANG] [--out FILE] [--session ID]
               [--timeout SEC] [--timeout-ms MS] [--max-output-tokens N]
               [--max-calls N] [--quiet] [--json]
      Run one JavaScript plan (Code Mode); the default when no verb is given.
  omnicli index [--check] [--rebuild] [--no-contracts] [--json]
  omnicli enable <tool_id|--all> [--json]
  omnicli disable <tool_id|--all> [--json]
  omnicli policy [<tool_id>|enable <id>|disable <id>] [--json]
  omnicli status [--json]
  omnicli mcp [--http] [--host HOST] [--port PORT] [--no-exec]

Options:
  -h, --help   Show this help and exit.
  JSON output: pass --json to emit machine-readable JSON where supported.`;

const MCP_HELP = `usage: omnicli mcp [--http] [--host HOST] [--port PORT] [--no-exec]

  HTTP: pass --http to serve Streamable HTTP on loopback instead of stdio.
  HOST: pass --host HOST to set the --http bind address (default 127.0.0.1).
  PORT: pass --port PORT to set the --http bind port (default 8790).
  NO-EXEC: pass --no-exec as a kill switch that hides omni_exec even when OMNICLI_MCP_ALLOW_EXEC=1.`;

function retired() {
  err("omnicli: Python plans are retired — write the plan in JavaScript (.mjs).");
  process.exitCode = 2;
}

async function cmdExec(argv) {
  const o = parse(argv, {
    bool: ["--json", "--quiet"],
    value: ["-c", "--code", "--lang", "--out", "--session", "--timeout", "--timeout-ms", "--max-output-tokens", "--max-calls"],
  });
  const script = o._[0];
  const lang = o["--lang"];
  if ((script && /\.py$/i.test(script)) || (typeof lang === "string" && /^(py|python)$/i.test(lang.trim()))) return retired();
  let source = o["--code"] ?? o["-c"];
  try {
    if (source == null && script === "-") source = fs.readFileSync(0, "utf8");
    else if (source == null && script) source = fs.readFileSync(script, "utf8");
  } catch (error) { err(`omnicli: cannot read plan: ${error.message}`); process.exitCode = 1; return; }
  if (source == null) {
    err("omnicli: no plan given (use -c JS, a script path, or -).");
    process.exitCode = 1;
    return;
  }
  let timeoutMs;
  if (o["--timeout-ms"] != null) timeoutMs = Number(o["--timeout-ms"]);
  else if (o["--timeout"] != null) timeoutMs = Number(o["--timeout"]) * 1000;
  const maxCalls = o["--max-calls"] != null ? Number(o["--max-calls"]) : undefined;
  const maxOutputTokens = o["--max-output-tokens"] != null ? Number(o["--max-output-tokens"]) : undefined;
  const { executeCodemode } = await import("./lib/codemode.mjs");
  const result = await executeCodemode({ code: source, session: o["--session"], timeoutMs, maxOutputTokens, maxCalls });
  if (o["--out"]) { try { fs.writeFileSync(o["--out"], result.text); } catch (error) { err(`omnicli: cannot write ${o["--out"]}: ${error.message}`); process.exitCode = 1; } }
  if (o["--json"]) jout({ ok: result.ok, wallMs: result.wallMs, calls: result.calls, text: result.text, ...(result.error ? { error: result.error } : {}) });
  else out(o["--quiet"] ? result.content.slice(1).map((block) => block.text).join("\n") : result.text);
  if (!result.ok) process.exitCode = 1;
}

async function cmdIndex(argv) {
  const o = parse(argv, { bool: ["--check", "--rebuild", "--no-contracts", "--json"] });
  if (o["--check"]) {
    const info = checkFreshness();
    if (o["--json"]) jout(info);
    else out(`${info.fresh ? "✅ fresh" : "⚠️  stale"}  ${info.skills} skills · ${info.tools} tools · ${info.docs} docs\n   ${info.db}`);
    process.exitCode = info.fresh ? 0 : 1;
    return;
  }
  const startedAt = performance.now();
  const summary = await ensureBuilt({ rebuild: Boolean(o["--rebuild"]), withContracts: !o["--no-contracts"] });
  const elapsed = Math.round(performance.now() - startedAt);
  const payload = { ...summary, db: dbPath(), elapsed_ms: elapsed };
  if (o["--json"]) jout(payload);
  else out(`📇 Catalog ${summary.rebuilt ? "rebuilt" : "up to date"}: ${summary.skills} skills · ${summary.tools} tools · ${summary.docs} docs\n   ${dbPath()}\n   ${elapsed} ms`);
}

function syncDb(toolId, enabled) {
  const file = dbPath();
  if (!fs.existsSync(file)) return;
  let con;
  try {
    con = new DatabaseSync(file);
    con.prepare("UPDATE tools SET enabled = ? WHERE id = ?").run(enabled ? 1 : 0, toolId);
  } catch { /* policy.json stays authoritative */ } finally { try { con?.close(); } catch {} }
}

function cmdGate(argv, enabled) {
  const o = parse(argv, { bool: ["--all", "--json"] });
  const catalog = loadCatalog();
  const byId = new Map(catalog.tools.map((tool) => [tool.id, tool]));
  const all = Boolean(o["--all"]);
  const toolId = o._[0];
  if (!all && !toolId) { err("omnicli: name a tool id, or pass --all."); process.exitCode = 1; return; }
  if (!all && !byId.has(toolId)) { err(`omnicli: no tool named ${toolId}`); process.exitCode = 1; return; }
  const ids = all ? [...byId.keys()] : [toolId];
  const changed = [];
  for (const id of ids) {
    const tool = byId.get(id);
    if (tool?.enabled === enabled) continue;
    policy.setEnabled(id, enabled, { contract: tool?.contract });
    syncDb(id, enabled);
    changed.push(id);
  }
  const verb = enabled ? "enabled" : "disabled";
  if (o["--json"]) { jout({ action: verb, changed: changed.length, tools: all ? null : changed, scanned: ids.length }); return; }
  if (all) out(`✅ ${verb} ${changed.length} of ${ids.length} tools.`);
  else if (changed.length) out(`✅ ${verb} ${changed[0]}`);
  else out(`ℹ️  ${toolId} was already ${verb}.`);
}

function cmdPolicy(argv) {
  const o = parse(argv, { bool: ["--json"] });
  const [sub, ...tail] = o._;
  if (sub === "enable" || sub === "disable") return cmdGate([...tail, ...(o["--json"] ? ["--json"] : [])], sub === "enable");
  const catalog = loadCatalog();
  if (sub) {
    const tool = catalog.tools.find((candidate) => candidate.id === sub);
    if (!tool) { err(`omnicli: no tool named ${sub}`); process.exitCode = 1; return; }
    const payload = { tool: sub, enabled: Boolean(tool.enabled), decision: policy.entry(sub), history: policy.history(sub) };
    if (o["--json"]) { jout(payload); return; }
    out(`🔐 [omnicli policy] ${sub}\n   state: ${payload.enabled ? "enabled" : "disabled"}`);
    return;
  }
  const disabled = catalog.tools.filter((tool) => !tool.enabled).map((tool) => tool.id);
  const payload = { tools: catalog.tools.length, enabled: catalog.tools.length - disabled.length, disabled, recent_decisions: policy.history(null, 10) };
  if (o["--json"]) { jout(payload); return; }
  out(`🔐 [omnicli policy] ${payload.enabled}/${payload.tools} tools enabled`);
  if (disabled.length) out(`   disabled: ${disabled.slice(0, 40).join(", ")}${disabled.length > 40 ? ` … (+${disabled.length - 40} more)` : ""}`);
}

function probePort(port) {
  return new Promise((resolve) => {
    const request = http.request({ host: "127.0.0.1", port, path: "/health", method: "GET", timeout: 600 }, (response) => {
      response.resume();
      resolve(response.statusCode >= 200 && response.statusCode < 300 ? "ONLINE" : "DEGRADED");
    });
    request.on("timeout", () => { request.destroy(); resolve("OFFLINE"); });
    request.on("error", () => resolve("OFFLINE"));
    request.end();
  });
}

function tailscaleAddress() {
  const result = spawnSync("tailscale", ["status", "--json"], { encoding: "utf8", timeout: 3000 });
  if (result.status === 0 && result.stdout) {
    try { return JSON.parse(result.stdout).Self?.TailscaleIPs?.[0] ?? null; } catch { return null; }
  }
  return null;
}

async function cmdStatus(argv) {
  const o = parse(argv, { bool: ["--json"] });
  const services = await Promise.all(PROBE_PORTS.map(async (port) => ({ port, status: await probePort(port), local_url: `http://127.0.0.1:${port}` })));
  const payload = { tailscale_address: tailscaleAddress(), services, catalog: checkFreshness() };
  if (o["--json"]) { jout(payload); return; }
  out(`🌐 [omnicli — Workstation Inference & Tailnet]\n   Tailnet address: ${payload.tailscale_address || "offline"}\n`);
  for (const service of services) out(`   ${String(service.port).padEnd(5)} │ ${service.status.padEnd(9)} │ ${service.status === "OFFLINE" ? "" : service.local_url}`);
  const catalog = payload.catalog;
  out(`\n   📇 Catalog : ${catalog.fresh ? "fresh" : "stale"} · ${catalog.skills} skills · ${catalog.tools} tools · ${catalog.docs} docs\n   💾 Index   : ${catalog.db}`);
}

async function cmdMcp(argv) {
  if (argv.includes("--help") || argv.includes("-h")) { out(MCP_HELP); return; }
  await runMcp({ argv });
}

async function main() {
  const [first, ...rest] = process.argv.slice(2);
  if (!first || first === "--help" || first === "-h" || first === "help") return out(HELP);
  if (!VERBS.has(first)) return cmdExec([first, ...rest]);
  if (first === "exec") return cmdExec(rest);
  if (first === "index") return cmdIndex(rest);
  if (first === "enable") return cmdGate(rest, true);
  if (first === "disable") return cmdGate(rest, false);
  if (first === "policy") return cmdPolicy(rest);
  if (first === "status") return cmdStatus(rest);
  return cmdMcp(rest);
}

try {
  await main();
} catch (error) {
  err(`omnicli: ${error?.message ?? error}`);
  process.exitCode = 1;
}
