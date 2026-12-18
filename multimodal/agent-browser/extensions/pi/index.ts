import { execFile } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import type { ExtensionAPI, ToolDefinition } from "@earendil-works/pi-coding-agent";

const BIN_NAME = "agent-browser-step";
const MAX_TEXT_CHARS = 12000;

export const GUIDANCE = [
  "Browser protocol in Pi: use agent_browser_session / agent_browser_step",
  "(the agent-browser skill's Pi surface, CDP mode) for scripted, gated",
  "browser work. One intention per step; act only on uids from the latest",
  "result; branch on status/exit codes (2 re-observe, 3 stop, 4 ask the",
  "operator for consent); cite only facts backed by the session's",
  "host-facts.json. The agent-browser skill is disabled in Pi — these tools",
  "are its surface here, do not invoke a Bash browser CLI for protocol work.",
  "The separate upstream agent_browser tool is only for interactive",
  "logged-in browsing that needs its persistent shared profile.",
].join(" ");

type RunResult = { code: number; stdout: string; stderr: string; enoent?: boolean };

function binCandidates(override?: string): string[] {
  const out: string[] = [];
  if (override) out.push(override);
  if (process.env.AGENT_BROWSER_STEP_BIN) out.push(process.env.AGENT_BROWSER_STEP_BIN);
  out.push(BIN_NAME);
  try {
    out.push(fileURLToPath(new URL("../../bin/agent-browser-step", import.meta.url)));
  } catch {}
  return [...new Set(out)];
}

function runOnce(bin: string, args: string[]): Promise<RunResult> {
  return new Promise((resolve) => {
    execFile(
      bin,
      args,
      { timeout: 120000, maxBuffer: 8 * 1024 * 1024, env: process.env },
      (err, stdout, stderr) => {
        if (!err) return resolve({ code: 0, stdout: String(stdout), stderr: String(stderr) });
        const e = err as { code?: unknown; stdout?: unknown; stderr?: unknown; message?: string };
        if (typeof e.code === "number") {
          return resolve({
            code: e.code,
            stdout: String(e.stdout ?? stdout ?? ""),
            stderr: String(e.stderr ?? stderr ?? ""),
          });
        }
        resolve({
          code: -1,
          stdout: "",
          stderr: String(e.message ?? err),
          enoent: e.code === "ENOENT",
        });
      },
    );
  });
}

async function runHost(override: string | undefined, args: string[]): Promise<RunResult> {
  let last: RunResult = { code: -1, stdout: "", stderr: "no candidate binary" };
  for (const bin of binCandidates(override)) {
    last = await runOnce(bin, args);
    if (!last.enoent) return last;
  }
  return last;
}

function truncateText(text: string): string {
  if (text.length <= MAX_TEXT_CHARS) return text;
  return `${text.slice(0, MAX_TEXT_CHARS)}\n…[truncated ${text.length - MAX_TEXT_CHARS} chars; full bundle/facts on disk under the session dir]`;
}

function toToolResult(run: RunResult) {
  let parsed: unknown;
  try {
    parsed = JSON.parse(run.stdout);
  } catch {
    parsed = { raw_stdout: run.stdout, stderr: run.stderr, exit_code: run.code };
  }
  const text = truncateText(JSON.stringify(parsed, null, 2));
  return {
    content: [{ type: "text" as const, text }],
    details: { exitCode: run.code, result: parsed },
    ...(run.code === 1 ? { isError: true } : {}),
  };
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

export function makeSessionTool(binOverride?: string): ToolDefinition {
  return {
    name: "agent_browser_session",
    label: "Agent Browser Session",
    description:
      "Open or close an agent-browser protocol session (CDP mode). open runs the initial navigation under host policy and returns the step-0 bundle: observation_ref digest, HUD (uid + @(x,y)), screenshot path, session_dir. close closes only this session's agent-owned tabs. The transport must already be running (playwright daemon on :9222 or headed :9224).",
    promptSnippet:
      "agent_browser_session — open/close an agent-browser protocol session and get the initial perception bundle.",
    parameters: {
      type: "object",
      properties: {
        action: { type: "string", enum: ["open", "close"] },
        session: { type: "string" },
        url: { type: "string" },
        port: { type: "number" },
        allow_localhost_port: { type: "array", items: { type: "string" } },
      },
      required: ["action", "session"],
      additionalProperties: false,
    },
    execute: async (_toolCallId, params) => {
      const p = asRecord(params);
      const action = String(p.action ?? "");
      const session = String(p.session ?? "");
      if (!session) {
        return toToolResult({ code: 1, stdout: JSON.stringify({ status: "error", message: "session is required" }), stderr: "" });
      }
      if (action === "open") {
        const url = String(p.url ?? "");
        if (!url) {
          return toToolResult({ code: 1, stdout: JSON.stringify({ status: "error", message: "url is required for open" }), stderr: "" });
        }
        const args = ["session", "open", "--session", session, "--url", url];
        if (typeof p.port === "number") args.push("--port", String(p.port));
        for (const port of stringList(p.allow_localhost_port)) args.push("--allow-localhost-port", port);
        return toToolResult(await runHost(binOverride, args));
      }
      if (action === "close") {
        return toToolResult(await runHost(binOverride, ["session", "close", "--session", session]));
      }
      return toToolResult({
        code: 1,
        stdout: JSON.stringify({ status: "error", message: `unknown action ${action} (want open|close)` }),
        stderr: "",
      });
    },
  };
}

export function makeStepTool(binOverride?: string): ToolDefinition {
  return {
    name: "agent_browser_step",
    label: "Agent Browser Step",
    description:
      "Run one atomic agent-browser protocol step: the host gates the envelope (stale digest/uid, URL policy, consent, script scan), executes the script in an isolated worker, and returns the perception bundle (screenshot, HUD, new observation_ref, effects) plus the host updated HOST_FACTS. step is the full step@1 envelope: schema, step_id, session_id (same as session), tab_id, observation_ref (digest from the previous result; required after the opening step), observation, intention, irreversible, carry_forward, script (helpers like clickUid/fillUid/expectText; empty = observation-only), timeout_ms. Exit codes mirror status: 0 ok, 2 stale/page-changed (re-observe from the returned HUD), 3 policy-blocked (do not retry that target), 4 consent-required (operator must grant via consent=[\"<kind>:<step_id>\"], then retry the same step_id), 5 script-error, 6 timeout. allow_eval enables privileged evaluate mode, recorded in facts.",
    promptSnippet:
      "agent_browser_step — one gated atomic browser step; returns screenshot+HUD+digest and updates HOST_FACTS.",
    parameters: {
      type: "object",
      properties: {
        session: { type: "string" },
        step: { type: "object" },
        allow_eval: { type: "boolean" },
        consent: { type: "array", items: { type: "string" } },
      },
      required: ["session", "step"],
      additionalProperties: false,
    },
    execute: async (_toolCallId, params) => {
      const p = asRecord(params);
      const session = String(p.session ?? "");
      const step = asRecord(p.step);
      if (!session || Object.keys(step).length === 0) {
        return toToolResult({
          code: 1,
          stdout: JSON.stringify({ status: "error", message: "session and a step envelope object are required" }),
          stderr: "",
        });
      }
      const dir = mkdtempSync(join(tmpdir(), "agent-browser-step-"));
      try {
        const inputFile = join(dir, "step.json");
        writeFileSync(inputFile, JSON.stringify(step));
        const args = ["step", "--session", session, "--input", inputFile];
        if (p.allow_eval === true) args.push("--allow-eval");
        for (const grant of stringList(p.consent)) args.push("--consent", grant);
        return toToolResult(await runHost(binOverride, args));
      } finally {
        rmSync(dir, { recursive: true, force: true });
      }
    },
  };
}

export function makeBeforeAgentStartHandler() {
  return async (event: { systemPromptOptions: { sections: Record<string, string | undefined> } }) => {
    try {
      event.systemPromptOptions.sections.agent_browser = GUIDANCE;
    } catch {}
  };
}

export default function (pi: ExtensionAPI) {
  if (process.env.AGENT_BROWSER_STEP === "0") return;
  if (process.env.ORCHID_PI_MODE === "rp") return;
  pi.registerTool(makeSessionTool());
  pi.registerTool(makeStepTool());
  pi.on("before_agent_start", makeBeforeAgentStartHandler() as never);
}
