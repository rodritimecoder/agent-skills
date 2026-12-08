# omnicli

One tool: `omnicli.mjs` → `lib/codemode.mjs` (QuickJS-WASM, `node:sqlite`).

```
omnicli {exec,index,enable,disable,policy,status,mcp}   # exec is the default
```

| Path | Holds |
|---|---|
| `lib/` | catalog, codemode, models, policy, mcp |
| `plugin/`, `hooks/` | OpenCode/Antigravity routing |
| `tests/` | unit, budget, bench, skill linter |

`local/*` retired: inference is `models.*` plus standalone skills.
Ports/models/state: root `CONTEXT.md`.
