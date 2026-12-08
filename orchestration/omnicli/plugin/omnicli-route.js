import { execFile } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";

const ID = "omnicli-route";
const CAP = 16000;
const MAX_BUFFER = 2 * 1024 * 1024;
const PLANS_DIR = join(homedir(), ".local/share/omnicli/plans");
const SHELL_TOOLS = new Set(["bash", "shell"]);

export const ROUTING = "[omnicli route] Workstation tools run via `omnicli_exec` / `tools.omnicli.exec` (Pi QuickJS-WASM Code Mode). Use `await searchTools()` / `await lsSkills()` inside scripts; keep ordinary repo work on native tools.";
export const EXEC_TOOL_SPEC = {
  name: "exec",
  description: "Run one JS Code Mode script in QuickJS-WASM (`tools.*`, `searchTools`, `lsSkills`, `readSkill`, `readResource`, `models`).",
  parameters: { script: "string", timeout_ms: "integer?", max_output_tokens: "integer?", max_calls: "integer?", session: "string?" },
};

function cap(text, max = CAP) {
  const s = String(text ?? "");
  if (Buffer.byteLength(s, "utf8") <= max) return s;
  return `${s.slice(0, Math.floor(max * 0.65))}\n… [capped at ${max} bytes] …\n${s.slice(-Math.floor(max * 0.25))}`;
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
  return { type: "object", properties, required: ["script"], additionalProperties: false };
}

async function execute(input) {
  await mkdir(PLANS_DIR, { recursive: true });
  const file = join(PLANS_DIR, `plan-${Date.now()}-${process.pid}.mjs`);
  await writeFile(file, String(input.script ?? ""), "utf8");
  const argv = ["exec", file];
  if (input.timeout_ms != null) argv.push("--timeout-ms", String(input.timeout_ms));
  if (input.max_output_tokens != null) argv.push("--max-output-tokens", String(input.max_output_tokens));
  if (input.max_calls != null) argv.push("--max-calls", String(input.max_calls));
  if (input.session != null) argv.push("--session", String(input.session));
  argv.push("--json");
  const result = await run(argv, input.timeout_ms != null ? Number(input.timeout_ms) + 10_000 : 310_000);
  return { content: cap(result.code === 0 ? result.stdout : `omnicli exec failed (rc ${result.code}):\n${result.stderr || result.stdout}`) };
}

export default {
  id: ID,
  async setup(ctx) {
    if (process.env.OMNICLI_ROUTE_OFF === "1") return;
    await ctx.tool.transform((editor) => {
      editor.namespace({ name: "omnicli", description: "Workstation tool catalogue via one Code Mode exec tool." });
      editor.add({ name: EXEC_TOOL_SPEC.name, description: EXEC_TOOL_SPEC.description, input: schema(), options: { namespace: "omnicli", codemode: true }, execute });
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
