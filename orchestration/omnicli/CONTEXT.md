# omnicli

One tool: `codemode{code}` → `omnicli.mjs` → `lib/codemode.mjs` (QuickJS-WASM, `node:sqlite`). `code` is the raw body of an async function (not JSON, no fence); only what you `return`/`text()` comes back, so filter and join inside the script. Legacy exec aliases remain accepted but hidden — advertise only `codemode{code}`.

Inside the script, Pi discovery: `await api(...)` (namespaces, tools by name, or `{query}` search) plus `searchTools(q)`, `describeTool(n)` / `describeNamespace(n)`; call `await tools.<name>(args)` and `models.*`.

```
omnicli {exec,index,enable,disable,policy,status,mcp}   # exec is the CLI equiv. of codemode
```

| Path | Holds |
|---|---|
| `lib/` | catalog, codemode, models, policy, mcp |
| `plugin/`, `hooks/` | OpenCode/Antigravity routing |
| `tests/` | unit, budget, bench, skill linter |

`local/*` retired: inference is `models.*` plus standalone skills.
Ports/models/state: root `CONTEXT.md`.
