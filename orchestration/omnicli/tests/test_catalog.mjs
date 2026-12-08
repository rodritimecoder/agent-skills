import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import * as catalog from "../lib/catalog.mjs";

const temp = () => fs.mkdtempSync(path.join(os.tmpdir(), "omnicli-catalog-test-"));
const write = (file, body) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, body); return file; };
const exec = (file) => { fs.chmodSync(file, 0o755); return file; };
const rm = (dir) => fs.rmSync(dir, { recursive: true, force: true });

function makeSkill(root, dirName, name, extra = "") {
  write(path.join(root, dirName, "SKILL.md"),
    `---\nname: ${name}\ndescription: >\n  Test skill for ${name}.\nmetadata:\n  bins: test-bin\n---\n\n# ${name}\n${extra}`);
  return path.join(root, dirName);
}

test("checkFreshness never creates a missing DB or its parent directories", () => {
  const dir = temp();
  try {
    const db = path.join(dir, "nested", "catalog.db");
    const result = catalog.checkFreshness({ dbFile: db, roots: [path.join(dir, "skills")] });
    assert.deepEqual(result, {
      fresh: false, stale: true, schema_version_ok: false,
      skills: 0, tools: 0, docs: 0, built_at: 0, db,
    });
    assert.equal(fs.existsSync(db), false);
    assert.equal(fs.existsSync(path.dirname(db)), false);
  } finally { rm(dir); }
});

test("ensureBuilt and checkFreshness move fresh -> stale -> fresh", async () => {
  const dir = temp();
  try {
    const root = path.join(dir, "skills");
    makeSkill(root, "alpha", "alpha");
    makeSkill(root, "beta", "beta");
    exec(write(path.join(root, "alpha", "scripts", "alpha.sh"), "#!/bin/sh\n"));
    exec(write(path.join(root, "beta", "scripts", "beta.sh"), "#!/bin/sh\n"));
    const db = path.join(dir, "data", "catalog.db");
    const built = await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false, decide: () => true });
    assert.equal(built.rebuilt, true);
    assert.equal(built.skills, 2);
    assert.ok(built.tools >= 2);
    assert.equal(fs.existsSync(db), true);

    const fresh = catalog.checkFreshness({ dbFile: db, roots: [root] });
    assert.equal(fresh.fresh, true);
    assert.equal(fresh.stale, false);
    assert.equal(fresh.schema_version_ok, true);
    assert.equal(fresh.skills, 2);
    assert.ok(fresh.tools >= 2);
    assert.ok(fresh.built_at > 0);

    const con = new DatabaseSync(db, { readOnly: true });
    const enabled = con.prepare("SELECT enabled FROM tools").all();
    con.close();
    assert.ok(enabled.length > 0);
    assert.ok(enabled.every((row) => row.enabled === 1));

    const again = await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false });
    assert.equal(again.rebuilt, false);
    assert.equal(again.skills, 2);

    const version = new DatabaseSync(db);
    version.exec("UPDATE meta SET value = '4' WHERE key = 'schema_version'");
    version.close();
    const wrongVersion = catalog.checkFreshness({ dbFile: db, roots: [root] });
    assert.equal(wrongVersion.schema_version_ok, false);
    assert.equal(wrongVersion.fresh, false);
    const restore = new DatabaseSync(db);
    restore.exec("UPDATE meta SET value = '5' WHERE key = 'schema_version'");
    restore.close();

    fs.appendFileSync(path.join(root, "alpha", "SKILL.md"), "\nchanged\n");
    const stale = catalog.checkFreshness({ dbFile: db, roots: [root] });
    assert.equal(stale.stale, true);
    assert.equal(stale.fresh, false);
    assert.equal(stale.schema_version_ok, true);

    const rebuilt = await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false, rebuild: true });
    assert.equal(rebuilt.rebuilt, true);
    assert.equal(catalog.checkFreshness({ dbFile: db, roots: [root] }).fresh, true);
  } finally { rm(dir); }
});

test("discoverSkills parses metadata.bins and excludes retired local endpoints", async () => {
  const dir = temp();
  const home = process.env.HOME;
  try {
    const root = path.join(dir, "skills");
    makeSkill(root, "alpha", "alpha");
    exec(write(path.join(dir, "home", ".local", "bin", "test-bin"), "#!/bin/sh\n"));
    process.env.HOME = path.join(dir, "home");
    const skills = catalog.discoverSkills({ roots: [root] });
    assert.deepEqual(Object.keys(skills), ["alpha"]);
    assert.equal(skills.local, undefined);
    assert.equal(skills.alpha.cli, path.join(dir, "home", ".local", "bin", "test-bin"));
    assert.equal(skills.alpha.description, "Test skill for alpha.");

    const db = path.join(dir, "catalog.db");
    await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false, decide: () => true });
    const con = new DatabaseSync(db, { readOnly: true });
    const ids = con.prepare("SELECT id FROM tools").all().map((row) => row.id);
    con.close();
    assert.ok(ids.length > 0);
    assert.ok(ids.every((id) => !id.startsWith("local/")));
    assert.ok(!ids.some((id) => ["local/llm", "local/ocr", "local/decide", "local/asr"].includes(id)));
  } finally {
    if (home === undefined) delete process.env.HOME; else process.env.HOME = home;
    rm(dir);
  }
});

test("createSkillFs lists, reads and confines resources", () => {
  const dir = temp();
  try {
    const root = path.join(dir, "skills");
    const skillDir = makeSkill(root, "alpha", "alpha");
    write(path.join(skillDir, "references", "guide.md"), "hello");
    const api = catalog.createSkillFs(catalog.discoverSkills({ roots: [root] }));
    assert.deepEqual(api.lsSkills(), [{ name: "alpha", description: "Test skill for alpha." }]);
    assert.deepEqual(api.lsSkills({ brief: true }), [{ name: "alpha", domain: "root", trigger: "Test skill for alpha." }]);
    assert.match(api.readSkill("alpha"), /# alpha/);
    assert.equal(api.readResource("alpha", "references/guide.md"), "hello");
    assert.throws(() => api.readResource("alpha", "../beta/SKILL.md"), /\.\./);
    assert.throws(() => api.readResource("alpha", "/etc/passwd"), /absolute/);
    assert.throws(() => api.readResource("alpha", "references"), /directory/);
    assert.throws(() => api.readSkill("missing"), /unknown skill/);

    const outside = path.join(dir, "outside.txt");
    fs.writeFileSync(outside, "secret");
    fs.symlinkSync(outside, path.join(skillDir, "leak.txt"));
    assert.throws(() => api.readResource("alpha", "leak.txt"), /escapes/);
  } finally { rm(dir); }
});

test("buildToolArgv handles command, positional, flags, booleans and argv escape hatch", () => {
  const schema = {
    type: "object",
    properties: {
      command: { type: "string", "x-positional": true, "x-positional-index": 0 },
      output: { type: "string", "x-flag": "--output" },
      verbose: { type: "boolean", "x-flag": "--verbose" },
    },
    required: ["command"], additionalProperties: false, "x-command": false, "x-commands": [],
  };
  const tool = { id: "guard/cli", argv: ["python3", "/skills/guard/scripts/guard.py"], skill_dir: "/skills/guard", contract: { inputSchema: schema } };
  assert.deepEqual(catalog.buildToolArgv(tool, { command: "check", output: "out", verbose: true }),
    { cmd: ["python3", "/skills/guard/scripts/guard.py", "check", "--output", "out", "--verbose"], cwd: undefined });
  assert.deepEqual(catalog.buildToolArgv(tool, { command: "check", verbose: false }).cmd,
    ["python3", "/skills/guard/scripts/guard.py", "check"]);
  assert.throws(() => catalog.buildToolArgv(tool, {}), /missing required argument "command"/);
  assert.throws(() => catalog.buildToolArgv(tool, { command: "check", nope: 1 }), /unknown argument "nope"/);

  const subcommand = { ...tool, contract: { inputSchema: { ...schema, required: [], "x-command": true, "x-commands": ["check"], properties: { output: schema.properties.output } } } };
  assert.deepEqual(catalog.buildToolArgv(subcommand, { command: "check", output: "x" }).cmd,
    ["python3", "/skills/guard/scripts/guard.py", "check", "--output", "x"]);

  const escape = { id: "guard/raw", argv: ["/skills/guard/scripts/raw.sh"], skill_dir: "/skills/guard", contract: {} };
  assert.deepEqual(catalog.buildToolArgv(escape, { argv: ["--raw", "value"] }).cmd,
    ["/skills/guard/scripts/raw.sh", "--raw", "value"]);
  assert.throws(() => catalog.buildToolArgv(escape, { argv: "--raw" }), /string\[\]/);
});

test("buildToolArgv prefers .venv python then uv run for PEP 723 scripts", () => {
  const dir = temp();
  const oldPath = process.env.PATH;
  try {
    const skillDir = path.join(dir, "venv-skill");
    write(path.join(skillDir, "SKILL.md"), "---\nname: venv-skill\n---\n");
    const script = write(path.join(skillDir, "scripts", "tool.py"), "# /// script\n# dependencies = []\n# ///\nprint('hi')\n");
    const venv = exec(write(path.join(skillDir, ".venv", "bin", "python"), "#!/bin/sh\n"));
    const withVenv = catalog.buildToolArgv({ id: "venv-skill/scripts/tool", argv: ["python3", script], skill_dir: skillDir, contract: {} }, {});
    assert.deepEqual(withVenv, { cmd: [venv, script], cwd: skillDir });

    const plainSkill = path.join(dir, "uv-skill");
    write(path.join(plainSkill, "SKILL.md"), "---\nname: uv-skill\n---\n");
    const plainScript = write(path.join(plainSkill, "scripts", "tool.py"), "# /// script\n# dependencies = []\n# ///\nprint('hi')\n");
    const bin = path.join(dir, "bin");
    const uv = exec(write(path.join(bin, "uv"), "#!/bin/sh\n"));
    process.env.PATH = `${bin}${path.delimiter}${oldPath || ""}`;
    const withUv = catalog.buildToolArgv({ id: "uv-skill/scripts/tool", argv: ["python3", plainScript], skill_dir: plainSkill, contract: {} }, {});
    assert.deepEqual(withUv, { cmd: [uv, "run", plainScript], cwd: plainSkill });
  } finally {
    process.env.PATH = oldPath;
    rm(dir);
  }
});

test("ensureBuilt extracts Python argparse input schemas", async () => {
  const dir = temp();
  try {
    const root = path.join(dir, "skills");
    const skillDir = makeSkill(root, "alpha", "alpha");
    write(path.join(skillDir, "scripts", "alpha.py"), [
      "import argparse",
      "",
      "def main():",
      "    parser = argparse.ArgumentParser()",
      "    parser.add_argument(\"name\")",
      "    parser.add_argument(\"--count\", type=int, default=1)",
      "    parser.add_argument(\"--verbose\", action=\"store_true\")",
      "    parser.parse_args()",
      "",
      "if __name__ == \"__main__\":",
      "    main()",
      "",
    ].join("\n"));
    const db = path.join(dir, "catalog.db");
    const built = await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: true, decide: () => true });
    assert.ok(built.contracts_extracted >= 1);
    const con = new DatabaseSync(db, { readOnly: true });
    const row = con.prepare("SELECT contract FROM tools WHERE id = ?").get("alpha/scripts/alpha");
    con.close();
    assert.ok(row);
    const contract = JSON.parse(row.contract);
    assert.equal(contract.inputSchema.properties.name["x-positional"], true);
    assert.equal(contract.inputSchema.properties.count["x-flag"], "--count");
    assert.equal(contract.inputSchema.properties.count.type, "integer");
    assert.equal(contract.inputSchema.properties.verbose.type, "boolean");
  } finally { rm(dir); }
});

test("loadCatalog applies explicit policy.json overrides without rebuilding the DB", async () => {
  const dir = temp();
  const previous = process.env.OMNICLI_DB;
  try {
    const root = path.join(dir, "skills");
    const alpha = makeSkill(root, "alpha", "alpha");
    const beta = makeSkill(root, "beta", "beta");
    exec(write(path.join(alpha, "scripts", "alpha.sh"), "#!/bin/sh\n"));
    exec(write(path.join(beta, "scripts", "beta.sh"), "#!/bin/sh\n"));
    const db = path.join(dir, "catalog.db");
    process.env.OMNICLI_DB = db;
    await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false, decide: (id) => !id.startsWith("alpha/") });
    const before = new Map(catalog.loadCatalog({ dbFile: db, roots: [root] }).tools.map((tool) => [tool.id, tool.enabled]));
    assert.equal(before.get("alpha/scripts/alpha"), false);
    assert.equal(before.get("beta/scripts/beta"), true);

    write(path.join(dir, "policy.json"), JSON.stringify({ version: 1, tools: { "alpha/scripts/alpha": { enabled: true }, "beta/scripts/beta": { enabled: false } }, egress: {} }));
    const after = new Map(catalog.loadCatalog({ dbFile: db, roots: [root] }).tools.map((tool) => [tool.id, tool.enabled]));
    assert.equal(after.get("alpha/scripts/alpha"), true);
    assert.equal(after.get("beta/scripts/beta"), false);
    const all = catalog.loadCatalog({ dbFile: db, roots: [root], decide: () => true });
    assert.ok(all.tools.every((tool) => tool.enabled === true));
  } finally {
    if (previous === undefined) delete process.env.OMNICLI_DB; else process.env.OMNICLI_DB = previous;
    rm(dir);
  }
});

test("loadCatalog works offline and enriches from a built DB", async () => {
  const dir = temp();
  try {
    const root = path.join(dir, "skills");
    const skillDir = makeSkill(root, "alpha", "alpha");
    exec(write(path.join(skillDir, "scripts", "alpha.sh"), "#!/bin/sh\necho hi\n"));
    const missing = path.join(dir, "missing", "catalog.db");
    const offline = catalog.loadCatalog({ dbFile: missing, roots: [root] });
    assert.equal(offline.skills.length, 1);
    assert.ok(offline.tools.length >= 1);
    assert.equal(fs.existsSync(missing), false);

    const db = path.join(dir, "catalog.db");
    await catalog.ensureBuilt({ dbFile: db, roots: [root], withContracts: false, decide: () => true });
    const loaded = catalog.loadCatalog({ dbFile: db, roots: [root] });
    assert.equal(loaded.skills.length, 1);
    assert.ok(loaded.tools.length >= 1);
    assert.ok(loaded.tools.every((tool) => tool.enabled === true));
  } finally { rm(dir); }
});
