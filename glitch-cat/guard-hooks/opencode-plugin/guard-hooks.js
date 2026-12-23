import { execFile } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const ID = "guard-hooks";
const SHELL_TOOLS = new Set(["bash", "shell"]);

function cap(text, max = 400) {
  const s = String(text ?? "");
  return s.length <= max ? s : s.slice(0, max);
}

export function runGuard(command) {
  return new Promise((done) => {
    execFile(
      process.env.GUARD_BIN || join(homedir(), ".local/bin/guard-hooks"),
      ["check", "--", command],
      { timeout: 5_000, maxBuffer: 64 * 1024, encoding: "utf8" },
      (error, stdout, stderr) =>
        done({
          code: error ? (error.code ?? null) : 0,
          output: String(stdout || stderr || "").trim(),
          cause: error && error.code !== 1 ? String(error.message || error) : null,
        }),
    );
  });
}

async function guard(tool, command) {
  const result = await runGuard(command);
  if (result.code === 0) return;
  const reason =
    result.code === 1
      ? result.output || "guard-hooks refused this command"
      : `guard-hooks unavailable (${result.cause || result.output || result.code}); refusing at the execution boundary`;
  const detail = cap(reason, 400);
  throw new Error(
    `Denied by guard-hooks at the execution boundary.\ncommand: ${cap(command, 400)}\nreason: ${detail}\nstructured: ${JSON.stringify({ gate: "guard-hooks", tool, decision: "deny", reason: detail })}\nDo not retry the same command; rewrite it without the destructive operation.`,
  );
}

export default {
  id: ID,
  async setup(ctx) {
    await ctx.tool.hook("execute.before", async (event) => {
      const command = event?.input?.command;
      if (
        SHELL_TOOLS.has(String(event?.tool || "")) &&
        typeof command === "string" &&
        command.trim()
      ) {
        await guard(String(event?.tool || ""), command);
      }
    });
  },
};
