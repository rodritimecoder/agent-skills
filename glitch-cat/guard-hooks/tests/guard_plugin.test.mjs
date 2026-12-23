import assert from "node:assert/strict";
import { chmod, mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import plugin from "../opencode-plugin/guard-hooks.js";

const root = await mkdtemp(join(tmpdir(), "guard-hooks-plugin-"));
process.env.HOME = root;

async function stub(name, body) {
  const file = join(root, name);
  await writeFile(file, body, "utf8");
  await chmod(file, 0o755);
  return file;
}

const allowBin = await stub(
  "guard-allow",
  `#!/bin/sh\nprintf '%s\\n' "$@" > "${join(root, "allow-args.txt")}"\nexit 0\n`,
);
const denyBin = await stub("guard-deny", "#!/bin/sh\necho 'refused by test guard'\nexit 1\n");
const failBin = await stub("guard-fail", "#!/bin/sh\necho 'guard crashed'\nexit 2\n");
const missingBin = join(root, "no-such-guard");

function fakeCtx() {
  const hooks = {};
  const ctx = {
    tool: {
      hook: async (name, cb) => {
        hooks[name] = cb;
        return { dispose() {} };
      },
      transform: async () => {
        throw new Error("tool registration is not allowed");
      },
    },
    session: {
      hook: async () => {
        throw new Error("session hooks are not allowed");
      },
    },
    _hooks: hooks,
  };
  return ctx;
}

async function setup(guardBin) {
  if (guardBin === undefined) delete process.env.GUARD_BIN;
  else process.env.GUARD_BIN = guardBin;
  const ctx = fakeCtx();
  await plugin.setup(ctx);
  assert.equal(typeof ctx._hooks["execute.before"], "function");
  return ctx._hooks["execute.before"];
}

test("plugin id is guard-hooks and registers only execute.before", async () => {
  assert.equal(plugin.id, "guard-hooks");
  const handler = await setup(allowBin);
  assert.equal(typeof handler, "function");
});

test("allows safe shell commands and invokes guard with check -- command", async () => {
  const handler = await setup(allowBin);
  await handler({ tool: "bash", input: { command: "echo ok" } });
  await handler({ tool: "shell", input: { command: "echo ok" } });
  const args = (await readFile(join(root, "allow-args.txt"), "utf8")).trim().split("\n");
  assert.deepEqual(args, ["check", "--", "echo ok"]);
});

test("denies destructive shell commands with structured fail-closed error", async () => {
  const handler = await setup(denyBin);
  for (const tool of ["bash", "shell"]) {
    await assert.rejects(
      handler({ tool, input: { command: "rm -rf /" } }),
      (error) => {
        assert.match(error.message, /Denied by guard-hooks/);
        assert.match(error.message, /refused by test guard/);
        const match = error.message.match(/structured: (\{.*\})/);
        assert.ok(match, error.message);
        const structured = JSON.parse(match[1]);
        assert.deepEqual(structured, {
          gate: "guard-hooks",
          tool,
          decision: "deny",
          reason: "refused by test guard",
        });
        return true;
      },
    );
  }
});

test("fails closed when guard binary is missing", async () => {
  const handler = await setup(missingBin);
  await assert.rejects(handler({ tool: "bash", input: { command: "echo ok" } }), (error) => {
    assert.match(error.message, /guard-hooks unavailable/);
    const structured = JSON.parse(error.message.match(/structured: (\{.*\})/)[1]);
    assert.equal(structured.decision, "deny");
    assert.equal(structured.gate, "guard-hooks");
    return true;
  });
});

test("fails closed when guard binary exits non-zero with non-refusal code", async () => {
  const handler = await setup(failBin);
  await assert.rejects(handler({ tool: "bash", input: { command: "echo ok" } }), (error) => {
    assert.match(error.message, /guard-hooks unavailable/);
    const structured = JSON.parse(error.message.match(/structured: (\{.*\})/)[1]);
    assert.equal(structured.decision, "deny");
    return true;
  });
});

test("ignores non-shell tools and empty commands", async () => {
  const handler = await setup(denyBin);
  await handler({ tool: "read", input: { command: "rm -rf /" } });
  await handler({ tool: "edit", input: { filePath: "x" } });
  await handler({ tool: "bash", input: { command: "   " } });
  await handler({ tool: "bash", input: {} });
  await handler({});
});

test("defaults to HOME/.local/bin/guard-hooks when GUARD_BIN is unset", async () => {
  const handler = await setup();
  await assert.rejects(handler({ tool: "bash", input: { command: "echo ok" } }), (error) => {
    assert.match(error.message, /guard-hooks unavailable/);
    assert.match(error.message, new RegExp(join(root, ".local", "bin", "guard-hooks")));
    return true;
  });
});
