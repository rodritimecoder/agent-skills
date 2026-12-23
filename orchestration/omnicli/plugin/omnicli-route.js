import { execFile } from "node:child_process";
import { mkdir, unlink, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

const ID = "omnicli-route";
const CAP = 16000;
const MAX_BUFFER = 2 * 1024 * 1024;
const PLANS_DIR = join(homedir(), ".local/share/omnicli/plans");
const SHELL_TOOLS = new Set(["bash", "shell"]);

export const ROUTING = "[omnicli route] Workstation tools run via the `codemode` tool (Pi QuickJS-WASM Code Mode). Inside the script use `api` / `await searchTools()` for in-script discovery; keep ordinary repo work on native tools.";
export const EXEC_TOOL_SPEC = {
  name: "codemode",
  description: "Run one JS script in Pi QuickJS-WASM Code Mode (`tools.*`, `api`/`searchTools`/`describeTool`/`describeNamespace`, `models`).",
  parameters: { code: "string" },
};

function sliceHeadByBytes(s, maxBytes) {
  let bytes = 0;
  let end = 0;
  for (const ch of s) {
    const b = Buffer.byteLength(ch, "utf8");
    if (bytes + b > maxBytes) break;
    bytes += b;
    end += ch.length;
  }
  return s.slice(0, end);
}

function sliceTailByBytes(s, maxBytes) {
  const chars = [...s];
  let bytes = 0;
  let start = chars.length;
  for (let i = chars.length - 1; i >= 0; i -= 1) {
    const b = Buffer.byteLength(chars[i], "utf8");
    if (bytes + b > maxBytes) break;
    bytes += b;
    start = i;
  }
  return chars.slice(start).join("");
}

function cap(text, max = CAP) {
  const s = String(text ?? "");
  const limit = Number.isFinite(Number(max)) && Number(max) >= 0 ? Math.floor(Number(max)) : CAP;
  if (Buffer.byteLength(s, "utf8") <= limit) return s;
  const marker = `\n… [capped at ${limit} bytes] …\n`;
  const markerBytes = Buffer.byteLength(marker, "utf8");
  if (limit <= markerBytes) return sliceHeadByBytes(s, limit);
  const budget = limit - markerBytes;
  const headBytes = Math.floor(budget * 0.65);
  const tailBytes = budget - headBytes;
  return `${sliceHeadByBytes(s, headBytes)}${marker}${sliceTailByBytes(s, tailBytes)}`;
}

function run(argv, timeout = 310_000) {
  return new Promise((done) => {
    execFile(process.env.OMNICLI_BIN || join(homedir(), ".local/bin/omnicli"), argv, { timeout, maxBuffer: MAX_BUFFER, encoding: "utf8" }, (error, stdout, stderr) =>
      done({ code: error ? (error.code ?? 1) : 0, stdout: stdout || "", stderr: stderr || "" }),
    );
  });
}

export function runGuard(command) {
  return new Promise((done) => {
    execFile(process.env.GUARD_BIN || join(homedir(), ".local/bin/guard-hooks"), ["check", "--", command], { timeout: 5_000, maxBuffer: 64 * 1024, encoding: "utf8" }, (error, stdout, stderr) =>
      done({ code: error ? (error.code ?? null) : 0, output: String(stdout || stderr || "").trim(), cause: error && error.code !== 1 ? String(error.message || error) : null }),
    );
  });
}

async function guard(tool, command) {
  const result = await runGuard(command);
  if (result.code === 0) return;
  const reason = result.code === 1 ? result.output || "guard-hooks refused this command" : `guard-hooks unavailable (${result.cause || result.output || result.code}); refusing at the execution boundary`;
  const detail = cap(reason, 400);
  throw new Error(
    `Denied by omnicli-route/guard-hooks at the execution boundary.\ncommand: ${cap(command, 400)}\nreason: ${detail}\nstructured: ${JSON.stringify({ gate: "guard-hooks", tool, decision: "deny", reason: detail })}\nDo not retry the same command; rewrite it without the destructive operation.`,
  );
}

function schema() {
  const properties = Object.fromEntries(Object.entries(EXEC_TOOL_SPEC.parameters).map(([k, v]) => [k, { type: v.replace("?", "") }]));
  return { type: "object", properties, required: ["code"], additionalProperties: false };
}

async function execute(input) {
  const source = input.code ?? input.script ?? "";
  const capLimit = input.max_bytes != null && Number.isFinite(Number(input.max_bytes)) && Number(input.max_bytes) >= 0 ? Math.floor(Number(input.max_bytes)) : CAP;
  await mkdir(PLANS_DIR, { recursive: true });
  const file = join(PLANS_DIR, `plan-${Date.now()}-${process.pid}.mjs`);
  await writeFile(file, String(source), "utf8");
  const argv = ["exec", file];
  if (input.timeout_ms != null) argv.push("--timeout-ms", String(input.timeout_ms));
  if (input.max_output_tokens != null) argv.push("--max-output-tokens", String(input.max_output_tokens));
  if (input.max_calls != null) argv.push("--max-calls", String(input.max_calls));
  if (input.session != null) argv.push("--session", String(input.session));
  if (input.timeout != null) argv.push("--timeout", String(input.timeout));
  argv.push("--json");
  const runTimeout = input.timeout_ms != null && Number.isFinite(Number(input.timeout_ms))
    ? Number(input.timeout_ms) + 10_000
    : input.timeout != null && Number.isFinite(Number(input.timeout))
      ? Number(input.timeout) * 1000 + 10_000
      : 310_000;
  const result = await run(argv, runTimeout).finally(() => unlink(file).catch(() => {}));
  try {
    const parsed = JSON.parse(result.stdout);
    if (parsed && typeof parsed.text === "string") return { content: cap(parsed.text, capLimit) };
  } catch {}
  if (result.code !== 0) {
    return { content: cap(`omnicli exec failed (rc ${result.code}):\n${result.stderr || result.stdout}`, capLimit) };
  }
  return { content: cap(result.stdout, capLimit) };
}

export default {
  id: ID,
  async setup(ctx) {
    if (process.env.OMNICLI_ROUTE_OFF === "1") return;
    await ctx.tool.transform((editor) => {
      editor.add({ name: EXEC_TOOL_SPEC.name, description: EXEC_TOOL_SPEC.description, input: schema(), options: { codemode: true }, execute });
    });
    await ctx.tool.hook("execute.before", async (event) => {
      const command = event?.input?.command;
      if (SHELL_TOOLS.has(String(event?.tool || "")) && typeof command === "string" && command.trim()) await guard(String(event?.tool || ""), command);
    });
    await ctx.session.hook("context", (event) => {
      const system = event?.system;
      if (!Array.isArray(system) || system.some((part) => typeof part?.text === "string" && part.text.includes("[omnicli route]"))) return;
      system.push({ type: "text", text: ROUTING });
    });
  },
};
