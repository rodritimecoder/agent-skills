# omnicli

One tool: `codemode{code}` → `omnicli.mjs` → `lib/codemode.mjs` (QuickJS-WASM, `node:sqlite`). `code` is the raw body of an async function (not JSON, no fence); only what you `return`/`text()` comes back, so filter and join inside the script. Legacy exec aliases remain accepted but hidden — advertise only `codemode{code}`.

Inside the script, Pi discovery: `await api(...)` (namespaces, tools by name, or `{query}` search) plus `searchTools(q)`, `describeTool(n)` / `describeNamespace(n)`, and `searchSkills(q)` (skill docs FTS5 + in-memory fill; returns `{name, description, location}` = `SKILL.md` path to read natively). Only policy-enabled tools are exposed to the sandbox — disabled tools are absent from `ALL_TOOLS`, search and `tools.*`. Call `await tools.<name>(args)` and `models.*`.

```
omnicli {exec,index,enable,disable,policy,status,mcp}   # exec is the CLI equiv. of codemode
```

| Path | Holds |
|---|---|
| `lib/` | catalog (SQLite + FTS5 docs), codemode (QuickJS sandbox), pi-discovery (BM25 discovery), models, policy, mcp |
| `plugin/`, `hooks/` | OpenCode/Antigravity `codemode` routing; OpenCode checks `bash`/`shell` commands through `guard-hooks` |
| `tests/` | node:test suites, pi-parity, bench |

MCP face: one `codemode` tool; calls refused unless `OMNICLI_MCP_ALLOW_EXEC=1`, overridden off by `--no-exec`; HTTP (`--http`) requires `OMNICLI_MCP_TOKEN` and defaults to `127.0.0.1:8790`. Catalog/policy/mcp-audit state lives under `~/.local/share/omnicli/`.

`local/*` retired: inference is `models.*` plus standalone skills.
Ports/models/state: root `CONTEXT.md`.
