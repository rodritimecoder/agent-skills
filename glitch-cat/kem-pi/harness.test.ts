/**
 * Wiring test: loads the real extension against a mock Pi harness and fires the
 * `tool_call` handler. Proves the registration and the UI paths, not just `decide()`.
 *
 * Run: node --test harness.test.ts
 */
import test from "node:test";
import assert from "node:assert/strict";
import kemGuard from "./guard.ts";

type Handler = (event: unknown, ctx: unknown) => Promise<unknown>;

function harness(opts: { hasUI?: boolean; confirm?: boolean } = {}) {
  const { hasUI = true, confirm = true } = opts;
  const handlers = new Map<string, Handler>();
  const commands: string[] = [];
  const statuses: string[] = [];
  const notes: string[] = [];

  const pi = {
    on: (event: string, handler: Handler) => {
      handlers.set(event, handler);
      return () => {};
    },
    registerCommand: (name: string) => {
      commands.push(name);
    },
  };

  const ctx = {
    hasUI,
    ui: {
      theme: { fg: (_color: string, text: string) => text },
      setStatus: (_key: string, text: string) => {
        statuses.push(text);
      },
      notify: (message: string) => {
        notes.push(message);
      },
      confirm: async () => confirm,
    },
  };

  kemGuard(pi as never);
  return { handlers, commands, statuses, notes, ctx };
}

const call = (h: ReturnType<typeof harness>, toolName: string, input: Record<string, unknown>) =>
  h.handlers.get("tool_call")!({ toolName, input }, h.ctx);

test("registers /guard and both lifecycle hooks", () => {
  const h = harness();
  assert.deepEqual(h.commands, ["guard"]);
  assert.ok(h.handlers.has("session_start"));
  assert.ok(h.handlers.has("tool_call"));
});

test("session_start paints the status line", async () => {
  const h = harness();
  await h.handlers.get("session_start")!({}, h.ctx);
  assert.match(h.statuses.at(-1)!, /kem-guard/);
});

test("a stamped commit passes through", async () => {
  const h = harness();
  const r = await call(h, "bash", { command: 'git commit -m "x\n\nVerified-by: npm test"' });
  assert.equal(r, undefined);
});

test("an unstamped commit is blocked and counted", async () => {
  const h = harness();
  const r = await call(h, "bash", { command: 'git commit -m "x"' });
  assert.equal((r as { block: boolean }).block, true);
  assert.match(h.statuses.at(-1)!, /1 blocked/);
  assert.match(h.notes.at(-1)!, /Verified-by/);
});

test("destructive command: operator confirms, tool runs", async () => {
  const h = harness({ confirm: true });
  const r = await call(h, "bash", { command: "rm -rf /tmp/x" });
  assert.equal(r, undefined);
});

test("destructive command: operator refuses, tool blocked", async () => {
  const h = harness({ confirm: false });
  const r = await call(h, "bash", { command: "rm -rf /tmp/x" });
  assert.equal((r as { block: boolean }).block, true);
});

test("destructive command with no UI is blocked outright", async () => {
  const h = harness({ hasUI: false });
  const r = await call(h, "bash", { command: "sudo reboot" });
  assert.equal((r as { block: boolean }).block, true);
  assert.match((r as { reason: string }).reason, /no UI/);
});

test("protected write is blocked, ordinary write is not", async () => {
  const h = harness();
  const blocked = await call(h, "write", { path: "/repo/.git/config" });
  assert.equal((blocked as { block: boolean }).block, true);
  assert.equal(await call(h, "write", { path: "src/app.ts" }), undefined);
});
