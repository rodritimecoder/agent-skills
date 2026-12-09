import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PassThrough } from "node:stream";
import { after, test } from "node:test";
import * as mcp from "../lib/mcp.mjs";

const root = mkdtempSync(join(tmpdir(), "omnicli-mcp-"));
let auditSeq = 0;
const auditFile = () => join(root, `mcp-audit-${++auditSeq}.jsonl`);

after(() => {
  rmSync(root, { recursive: true, force: true });
});

function stubExecutor(impl = async () => ({ ok: true, text: "{}" })) {
  const calls = [];
  const executor = async (options) => {
    calls.push(options);
    return impl(options);
  };
  executor.calls = calls;
  return executor;
}

const callTool = (dispatch, args, name = "codemode") =>
  dispatch({ jsonrpc: "2.0", id: 7, method: "tools/call", params: { name, arguments: args } }, {});

function readAudit(file) {
  return readFileSync(file, "utf8").trim().split("\n").filter(Boolean).map((line) => JSON.parse(line));
}

function rawRequest(port, { method = "GET", path = "/mcp", headers = {}, body } = {}) {
  return new Promise((resolve, reject) => {
    const request = http.request({ host: "127.0.0.1", port, method, path, headers }, (response) => {
      const chunks = [];
      response.on("data", (chunk) => chunks.push(chunk));
      response.on("end", () => resolve({
        status: response.statusCode,
        headers: response.headers,
        body: Buffer.concat(chunks).toString("utf8"),
      }));
    });
    request.on("error", reject);
    request.setTimeout(5000, () => request.destroy(new Error("request timeout")));
    request.end(body ?? "");
  });
}

async function startServer(options = {}) {
  const file = options.auditPath ?? auditFile();
  const server = mcp.makeHttpServer({
    host: "127.0.0.1",
    port: 0,
    token: "test-token",
    allowExec: true,
    executor: stubExecutor(),
    auditPath: file,
    ...options,
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    server,
    port: server.address().port,
    auditPath: file,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

const AUTH = { Authorization: "Bearer test-token" };

function postJson(port, payload, headers = {}) {
  const body = JSON.stringify(payload);
  return rawRequest(port, {
    method: "POST",
    path: "/mcp",
    headers: { ...headers, "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) },
    body,
  });
}

test("tools/list exposes exactly codemode with the pinned schema", async () => {
  assert.equal(mcp.MCP_TOOLS.length, 1);
  const dispatch = mcp.createDispatcher({ allowExec: false, executor: stubExecutor(), auditPath: auditFile() });
  const reply = await dispatch({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }, {});
  const tools = reply.result.tools;
  assert.deepEqual(tools.map((tool) => tool.name), ["codemode"]);
  assert.ok(!JSON.stringify(tools).includes("omni_exec"));
  assert.equal(tools[0].title, mcp.MCP_TOOLS[0].title);
  const schema = tools[0].inputSchema;
  assert.equal(schema.type, "object");
  assert.deepEqual(schema.properties, { code: { type: "string" } });
  assert.deepEqual(Object.keys(schema.properties), ["code"]);
  assert.deepEqual(schema.required, ["code"]);
  assert.equal(schema.additionalProperties, false);
  assert.equal(schema.properties.code.type, "string");
});

test("tools/list lists codemode with and without the exec opt-in", async () => {
  for (const allowExec of [false, true]) {
    const dispatch = mcp.createDispatcher({ allowExec, executor: stubExecutor(), auditPath: auditFile() });
    const reply = await dispatch({ jsonrpc: "2.0", id: 1, method: "tools/list" }, {});
    assert.deepEqual(reply.result.tools.map((tool) => tool.name), ["codemode"]);
    assert.ok(!reply.result.tools.map((tool) => tool.name).includes("omni_exec"));
  }
});

test("initialize, ping, shutdown and JSON-RPC validation", async () => {
  const dispatch = mcp.createDispatcher({ executor: stubExecutor(), auditPath: auditFile() });
  const init = await dispatch({ jsonrpc: "2.0", id: "a", method: "initialize", params: {} }, {});
  assert.equal(init.id, "a");
  assert.equal(init.result.protocolVersion, "2025-06-18");
  assert.deepEqual(init.result.capabilities, { tools: { listChanged: false } });
  assert.deepEqual(init.result.serverInfo, { name: "omnicli-mcp", version: "1.0.0" });
  assert.deepEqual(await dispatch({ jsonrpc: "2.0", id: 2, method: "ping" }, {}), { jsonrpc: "2.0", id: 2, result: {} });
  assert.deepEqual(await dispatch({ jsonrpc: "2.0", id: 3, method: "shutdown" }, {}), { jsonrpc: "2.0", id: 3, result: {} });
  assert.equal((await dispatch({ jsonrpc: "2.0", id: 4, method: "nope" }, {})).error.code, -32601);
  assert.equal((await dispatch({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "nope", arguments: {} } }, {})).error.code, -32602);
  assert.equal((await dispatch({ jsonrpc: "1.0", id: 6, method: "ping" }, {})).error.code, -32600);
  assert.equal((await dispatch({ jsonrpc: "2.0", method: "ping" }, {})).error.code, -32600);
});

test("notifications and responses get no reply", async () => {
  const dispatch = mcp.createDispatcher({ executor: stubExecutor(), auditPath: auditFile() });
  assert.equal(await dispatch({ jsonrpc: "2.0", method: "notifications/initialized" }, {}), null);
  assert.equal(await dispatch({ jsonrpc: "2.0", method: "notifications/anything", params: {} }, {}), null);
  assert.equal(await dispatch({ jsonrpc: "2.0", method: "initialized" }, {}), null);
  assert.equal(await dispatch({ jsonrpc: "2.0", id: 9, result: {} }, {}), null);
});

test("codemode and hidden alias omni_exec are rejected unless allowExec is true", async () => {
  const executor = stubExecutor();
  const dispatch = mcp.createDispatcher({ allowExec: false, executor, auditPath: auditFile() });
  for (const name of ["codemode", "omni_exec"]) {
    const reply = await callTool(dispatch, { code: "console.log(1)", script: "console.log(1)" }, name);
    assert.equal(reply.result.isError, true);
    assert.match(reply.result.content[0].text, /^codemode is disabled\./);
    assert.match(reply.result.content[0].text, /OMNICLI_MCP_ALLOW_EXEC/);
    assert.match(reply.result.content[0].text, /--no-exec/);
  }
  assert.equal(executor.calls.length, 0);
});

test("codemode{code} runs and hidden alias omni_exec{script} still runs but is not advertised", async () => {
  const executor = stubExecutor();
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const listReply = await dispatch({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }, {});
  assert.deepEqual(listReply.result.tools.map((tool) => tool.name), ["codemode"]);
  assert.ok(!listReply.result.tools.map((tool) => tool.name).includes("omni_exec"));
  assert.ok(!JSON.stringify(listReply.result.tools).includes("omni_exec"));
  const primary = await callTool(dispatch, { code: "console.log(1)" }, "codemode");
  assert.equal(primary.result.isError, false);
  assert.equal(executor.calls.length, 1);
  assert.equal(executor.calls[0].code, "console.log(1)");
  const alias = await callTool(dispatch, { script: "console.log(2)" }, "omni_exec");
  assert.equal(alias.result.isError, false);
  assert.equal(executor.calls.length, 2);
  assert.equal(executor.calls[1].code, "console.log(2)");
  assert.equal(executor.calls[1].script, "console.log(2)");
});

test("env opt-in enables exec and --no-exec is a kill switch", async () => {
  const previous = process.env.OMNICLI_MCP_ALLOW_EXEC;
  process.env.OMNICLI_MCP_ALLOW_EXEC = "1";
  try {
    const run = async (argv) => {
      const stdin = new PassThrough();
      const stdout = new PassThrough();
      let out = "";
      stdout.on("data", (chunk) => (out += chunk));
      const executor = stubExecutor();
      const done = mcp.runMcp({ argv, stdin, stdout, executor, auditPath: auditFile() });
      stdin.end(`${JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "codemode", arguments: { code: "1" } } })}\n`);
      await done;
      return { reply: JSON.parse(out.trim()), executor };
    };
    const enabled = await run([]);
    assert.equal(enabled.reply.result.isError, false);
    assert.equal(enabled.executor.calls.length, 1);
    const killed = await run(["--no-exec"]);
    assert.equal(killed.reply.result.isError, true);
    assert.match(killed.reply.result.content[0].text, /OMNICLI_MCP_ALLOW_EXEC/);
    assert.equal(killed.executor.calls.length, 0);
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_MCP_ALLOW_EXEC;
    else process.env.OMNICLI_MCP_ALLOW_EXEC = previous;
  }
});

test("timeout seconds map to timeoutMs and explicit timeout_ms wins", async () => {
  const executor = stubExecutor();
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  await callTool(dispatch, { code: "console.log(1)", timeout: 8, max_calls: 7, max_bytes: 128, max_output_tokens: 99, session: "s-1" });
  assert.equal(executor.calls[0].timeoutMs, 8000);
  assert.equal(executor.calls[0].maxCalls, 7);
  assert.equal(executor.calls[0].maxBytes, 128);
  assert.equal(executor.calls[0].maxOutputTokens, 99);
  assert.equal(executor.calls[0].session, "s-1");
  await callTool(dispatch, { code: "console.log(2)", timeout_ms: 1234, timeout: 8 });
  assert.equal(executor.calls[1].timeoutMs, 1234);
  assert.equal(executor.calls[1].script, "console.log(2)");
  await callTool(dispatch, { script: "x" });
  assert.equal(executor.calls[2].timeoutMs, 300000);
  assert.equal(executor.calls[2].maxBytes, 16000);
});

test("empty code is refused", async () => {
  const executor = stubExecutor();
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const reply = await callTool(dispatch, {});
  assert.equal(reply.result.isError, true);
  assert.equal(reply.result.content[0].text, '{"error": "code is required"}');
  assert.equal(executor.calls.length, 0);
});

test("oversize result is refused, not truncated", async () => {
  const executor = stubExecutor(async () => ({ ok: true, text: "X".repeat(9000) }));
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const reply = await callTool(dispatch, { script: "console.log(1)", max_bytes: 64 });
  assert.equal(reply.result.isError, true);
  const text = reply.result.content[0].text;
  assert.ok(Buffer.byteLength(text, "utf8") <= 64);
  assert.equal(typeof JSON.parse(text).error, "string");
  assert.ok(!text.includes("X".repeat(20)));
});

test("nonzero executor exit is an error without raw args", async () => {
  const secret = "SECRET_ARG_9f3a71";
  const executor = stubExecutor(async () => ({ ok: false, stderr: "omnicli: tool is disabled" }));
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const reply = await callTool(dispatch, { script: secret });
  assert.equal(reply.result.isError, true);
  assert.match(reply.result.content[0].text, /disabled/);
  assert.ok(!JSON.stringify(reply).includes(secret));
});

test("failed executeCodemode result returns the full text envelope, not error-field only", async () => {
  const executor = stubExecutor(async () => ({
    ok: false,
    text: "Script failed\nWall time 0.1 seconds\nOutput:\n\nScript error:\nError: boom",
    error: "Script error:\nError: boom",
  }));
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const reply = await callTool(dispatch, { code: "throw new Error('boom')" }, "codemode");
  assert.equal(reply.result.isError, true);
  assert.ok(reply.result.content[0].text.startsWith("Script failed"));
  assert.ok(reply.result.content[0].text.includes("Error: boom"));
  assert.equal(executor.calls.length, 1);
});

test("executor failures never leak internals", async () => {
  const executor = stubExecutor(async () => {
    throw new Error("SECRET_BOOM");
  });
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: auditFile() });
  const reply = await callTool(dispatch, { script: "console.log(1)" });
  assert.equal(reply.result.isError, true);
  assert.equal(reply.result.content[0].text, "omnicli: internal error in meta-tool");
  assert.ok(!JSON.stringify(reply).includes("SECRET_BOOM"));
});

test("audit JSONL records shape only, never args or tokens", async () => {
  const secret = "SECRET_SCRIPT_4c1d";
  const file = auditFile();
  const executor = stubExecutor(async () => ({ ok: false, stderr: "omnicli: tool is disabled" }));
  const dispatch = mcp.createDispatcher({ allowExec: true, executor, auditPath: file });
  await callTool(dispatch, { script: secret, session: "SECRET_SESSION" });
  const entries = readAudit(file);
  assert.equal(entries.length, 1);
  const entry = entries[0];
  assert.deepEqual(Object.keys(entry), ["ts", "transport", "tool", "target", "ok", "bytes", "remote"]);
  assert.equal(entry.transport, "stdio");
  assert.equal(entry.tool, "codemode");
  assert.equal(entry.target, null);
  assert.equal(entry.ok, false);
  assert.equal(entry.remote, null);
  assert.equal(typeof entry.bytes, "number");
  const raw = readFileSync(file, "utf8");
  assert.ok(!raw.includes(secret));
  assert.ok(!raw.includes("SECRET_SESSION"));
});

test("HTTP rejects missing and wrong bearer tokens", async () => {
  const { port, close } = await startServer();
  try {
    assert.equal((await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" })).status, 401);
    assert.equal((await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { Authorization: "Bearer wrong" })).status, 401);
    assert.equal((await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { Authorization: "Bearer test-tokeX" })).status, 401);
    const ok = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, AUTH);
    assert.equal(ok.status, 200);
    assert.deepEqual(JSON.parse(ok.body), { jsonrpc: "2.0", id: 1, result: {} });
  } finally {
    await close();
  }
});

test("HTTP enforces the Origin allowlist", async () => {
  const previous = process.env.OMNICLI_MCP_ORIGINS;
  delete process.env.OMNICLI_MCP_ORIGINS;
  const { port, close } = await startServer();
  try {
    const evil = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { ...AUTH, Origin: "http://evil.example" });
    assert.equal(evil.status, 403);
    const local = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { ...AUTH, Origin: "http://localhost:5173" });
    assert.equal(local.status, 200);
    const loopback = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { ...AUTH, Origin: "http://127.0.0.1:5173" });
    assert.equal(loopback.status, 200);
    const none = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, AUTH);
    assert.equal(none.status, 200);
  } finally {
    await close();
    if (previous === undefined) delete process.env.OMNICLI_MCP_ORIGINS;
    else process.env.OMNICLI_MCP_ORIGINS = previous;
  }
});

test("HTTP validates MCP-Protocol-Version", async () => {
  const { port, close } = await startServer();
  try {
    const bad = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, { ...AUTH, "MCP-Protocol-Version": "1999-01-01" });
    assert.equal(bad.status, 400);
    const future = await postJson(port, { jsonrpc: "2.0", id: 1, method: "initialize", params: {} }, { ...AUTH, "MCP-Protocol-Version": "2026-07-28" });
    assert.equal(future.status, 200);
    assert.equal(JSON.parse(future.body).result.protocolVersion, "2025-06-18");
    const missing = await postJson(port, { jsonrpc: "2.0", id: 1, method: "ping" }, AUTH);
    assert.equal(missing.status, 200);
  } finally {
    await close();
  }
});

test("HTTP health, DELETE, GET 405, notification 202 and session header", async () => {
  const { port, close } = await startServer();
  try {
    const health = await rawRequest(port, { method: "GET", path: "/health", headers: AUTH });
    assert.equal(health.status, 200);
    assert.deepEqual(JSON.parse(health.body), { ok: true, service: "omnicli-mcp", tools: ["codemode"] });
    assert.equal((await rawRequest(port, { method: "GET", path: "/health" })).status, 401);
    assert.equal((await rawRequest(port, { method: "GET", path: "/omni", headers: AUTH })).status, 405);
    const deleted = await rawRequest(port, { method: "DELETE", path: "/mcp", headers: AUTH });
    assert.equal(deleted.status, 204);
    assert.equal(deleted.body, "");
    const notification = await postJson(port, { jsonrpc: "2.0", method: "notifications/initialized" }, AUTH);
    assert.equal(notification.status, 202);
    assert.equal(notification.body, "");
    const init = await postJson(port, { jsonrpc: "2.0", id: 1, method: "initialize", params: {} }, AUTH);
    assert.equal(init.status, 200);
    const sessionId = init.headers["mcp-session-id"];
    assert.match(sessionId, /^[0-9a-f]{32}$/);
    const parseError = await rawRequest(port, {
      method: "POST",
      path: "/mcp",
      headers: { ...AUTH, "Content-Type": "application/json" },
      body: "not json",
    });
    assert.equal(parseError.status, 200);
    assert.equal(JSON.parse(parseError.body).error.code, -32700);
  } finally {
    await close();
  }
});

test("HTTP refuses bodies above 1 MiB with 413", async () => {
  const { port, close } = await startServer();
  try {
    const response = await rawRequest(port, {
      method: "POST",
      path: "/mcp",
      headers: { ...AUTH, "Content-Type": "application/json" },
      body: "x".repeat(1024 * 1024 + 1),
    });
    assert.equal(response.status, 413);
  } finally {
    await close();
  }
});

test("HTTP rate limit returns 429 after 60 tools/call requests", async () => {
  const { port, close } = await startServer({ allowExec: false });
  try {
    const statuses = [];
    for (let index = 0; index < 61; index += 1) {
      const response = await postJson(port, { jsonrpc: "2.0", id: index, method: "tools/call", params: { name: "nope", arguments: {} } }, AUTH);
      statuses.push(response.status);
    }
    assert.deepEqual(statuses.slice(0, 60), Array(60).fill(200));
    assert.equal(statuses[60], 429);
  } finally {
    await close();
  }
});

test("HTTP tools/call audits with the http transport", async () => {
  const executor = stubExecutor();
  const { port, close, auditPath } = await startServer({ executor });
  try {
    const response = await postJson(port, { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: "codemode", arguments: { code: "1" } } }, AUTH);
    assert.equal(response.status, 200);
    assert.equal(executor.calls.length, 1);
    const [entry] = readAudit(auditPath);
    assert.equal(entry.transport, "http");
    assert.equal(entry.tool, "codemode");
    assert.match(entry.remote, /^127\.0\.0\.1:\d+$/);
    assert.equal(entry.ok, true);
  } finally {
    await close();
  }
});

test("makeHttpServer refuses an empty token", () => {
  assert.throws(() => mcp.makeHttpServer({ token: "" }), /OMNICLI_MCP_TOKEN/);
});

test("runMcp HTTP mode refuses to start without a token and exits 2", async () => {
  const previousToken = process.env.OMNICLI_MCP_TOKEN;
  const previousExit = process.exitCode;
  delete process.env.OMNICLI_MCP_TOKEN;
  try {
    assert.equal(await mcp.runMcp({ http: true, token: "" }), 2);
    assert.equal(process.exitCode, 2);
  } finally {
    process.exitCode = previousExit;
    if (previousToken === undefined) delete process.env.OMNICLI_MCP_TOKEN;
    else process.env.OMNICLI_MCP_TOKEN = previousToken;
  }
});

test("runMcp parses space-separated --host and --port", async () => {
  const server = await mcp.runMcp({
    http: true,
    token: "test-token",
    argv: ["--http", "--host", "localhost", "--port", "0"],
    auditPath: auditFile(),
  });
  try {
    assert.equal(server.mcpHost, "localhost");
    assert.equal(server.mcpPort, 0);
    assert.ok(server.address().port > 0);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test("stdio uses raw line framing, one JSON object per line", async () => {
  const stdin = new PassThrough();
  const stdout = new PassThrough();
  let out = "";
  stdout.on("data", (chunk) => (out += chunk));
  const executor = stubExecutor();
  const done = mcp.serveStdio({ allowExec: true, executor, auditPath: auditFile(), stdin, stdout });
  const init = JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: {} });
  const list = JSON.stringify({ jsonrpc: "2.0", id: 2, method: "tools/list", params: {} });
  stdin.write(init.slice(0, 10));
  stdin.write(`${init.slice(10)}\n\n${list}\n`);
  stdin.write("not json\n");
  stdin.end();
  await done;
  const lines = out.split("\n").filter(Boolean);
  assert.equal(lines.length, 3);
  for (const line of lines) assert.doesNotThrow(() => JSON.parse(line));
  const replies = lines.map((line) => JSON.parse(line));
  assert.equal(replies[0].id, 1);
  assert.equal(replies[1].id, 2);
  assert.deepEqual(replies[1].result.tools.map((tool) => tool.name), ["codemode"]);
  assert.equal(replies[2].error.code, -32700);
});

test("stdio handles invalid requests without crashing", async () => {
  const stdin = new PassThrough();
  const stdout = new PassThrough();
  let out = "";
  stdout.on("data", (chunk) => (out += chunk));
  const done = mcp.serveStdio({ allowExec: false, executor: stubExecutor(), auditPath: auditFile(), stdin, stdout });
  stdin.end("[]\n{\"jsonrpc\":\"1.0\",\"id\":5,\"method\":\"ping\"}\n");
  await done;
  const replies = out.trim().split("\n").map((line) => JSON.parse(line));
  assert.equal(replies[0].error.code, -32600);
  assert.equal(replies[1].error.code, -32600);
});

test("codemode runs a real codemode.mjs script with no stub executor", async () => {
  const home = mkdtempSync(join(tmpdir(), "omnicli-mcp-home-"));
  const previousHome = process.env.HOME;
  const previousDb = process.env.OMNICLI_DB;
  process.env.HOME = home;
  process.env.OMNICLI_DB = join(home, ".local", "share", "omnicli", "catalog.db");
  try {
    const dispatch = mcp.createDispatcher({ allowExec: true, auditPath: join(root, "codemode-audit.jsonl") });
    const reply = await callTool(dispatch, { code: "return 6 * 7;", session: "codemode-e2e" });
    assert.equal(reply.result.isError, false);
    assert.equal(typeof reply.result.content[0].text, "string");
    assert.ok(reply.result.content[0].text.includes("42"));
  } finally {
    if (previousHome === undefined) delete process.env.HOME;
    else process.env.HOME = previousHome;
    if (previousDb === undefined) delete process.env.OMNICLI_DB;
    else process.env.OMNICLI_DB = previousDb;
    rmSync(home, { recursive: true, force: true });
  }
});
