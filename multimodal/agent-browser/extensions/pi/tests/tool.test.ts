import { test } from "node:test";
import assert from "node:assert/strict";
import { chmodSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { makeBeforeAgentStartHandler, makeSessionTool, makeStepTool } from "../index.ts";

function stubBin(): string {
  const dir = mkdtempSync(join(tmpdir(), "ab-step-stub-"));
  const bin = join(dir, "stub.mjs");
  writeFileSync(
    bin,
    [
      "#!/usr/bin/env node",
      "import { readFileSync } from 'node:fs';",
      "const args = process.argv.slice(2);",
      "let input = null;",
      "for (let i = 0; i < args.length; i++) if (args[i] === '--input') input = args[i + 1];",
      "const body = input ? JSON.parse(readFileSync(input, 'utf8')) : null;",
      "console.log(JSON.stringify({ args, input: body, status: 'ok' }));",
      "process.exit(Number(process.env.STUB_EXIT || 0));",
      "",
    ].join("\n"),
  );
  chmodSync(bin, 0o755);
  return bin;
}

const ctx = {} as never;
const call = async (tool: ReturnType<typeof makeStepTool>, params: unknown) =>
  tool.execute("t", params as never, undefined as never, undefined as never, ctx);

test("step tool forwards envelope, consent and allow_eval to the host bin", async () => {
  const tool = makeStepTool(stubBin());
  const step = {
    schema: "agent-browser/step@1",
    step_id: 4,
    session_id: "s1",
    intention: "test",
    script: "await expectText('hi');",
    observation_ref: "abc",
  };
  const res = (await call(tool, { session: "s1", step, consent: ["download:4"], allow_eval: true })) as {
    details: { exitCode: number; result: { args: string[]; input: { step_id: number } } };
  };
  assert.equal(res.details.exitCode, 0);
  assert.equal(res.details.result.input.step_id, 4);
  assert.ok(res.details.result.args.includes("--allow-eval"));
  const ci = res.details.result.args.indexOf("--consent");
  assert.equal(res.details.result.args[ci + 1], "download:4");
});

test("step tool surfaces host control exit codes without throwing", async () => {
  const tool = makeStepTool(stubBin());
  process.env.STUB_EXIT = "3";
  try {
    const res = (await call(tool, { session: "s1", step: { step_id: 1 } })) as {
      details: { exitCode: number };
    };
    assert.equal(res.details.exitCode, 3);
  } finally {
    delete process.env.STUB_EXIT;
  }
});

test("step tool validates inputs before spawning", async () => {
  const tool = makeStepTool(stubBin());
  const res = (await call(tool, { session: "s1" })) as { details: { exitCode: number } };
  assert.equal(res.details.exitCode, 1);
});

test("session tool builds open and close argv", async () => {
  const tool = makeSessionTool(stubBin());
  const opened = (await call(tool as never, {
    action: "open",
    session: "s1",
    url: "http://localhost:3000/",
    allow_localhost_port: ["3000"],
  })) as { details: { exitCode: number; result: { args: string[] } } };
  assert.equal(opened.details.exitCode, 0);
  assert.deepEqual(opened.details.result.args.slice(0, 2), ["session", "open"]);
  assert.ok(opened.details.result.args.includes("--allow-localhost-port"));

  const closed = (await call(tool as never, { action: "close", session: "s1" })) as {
    details: { result: { args: string[] } };
  };
  assert.deepEqual(closed.details.result.args, ["session", "close", "--session", "s1"]);
});

test("guidance handler injects the Pi browser routing section", async () => {
  const handler = makeBeforeAgentStartHandler();
  const event = { systemPromptOptions: { sections: {} as Record<string, string | undefined> } };
  await handler(event);
  const section = event.systemPromptOptions.sections.agent_browser ?? "";
  assert.ok(section.includes("agent_browser_step"));
  assert.ok(section.includes("disabled in Pi"));
});
