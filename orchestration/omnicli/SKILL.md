---
name: omnicli
description: "Exec-only Code Mode gateway over the workstation tool catalog: run one `codemode{code}` JS plan calling `await tools.<name>(args)`. Use for catalog tools or multi-call JS plans."
compatibility: "Requires Node >= 22.19.0 for QuickJS-WASM Code Mode and node:sqlite."
---

# omnicli

`codemode{code}` runs one JS plan in QuickJS-WASM: the input is the raw body of an async function (not JSON, no fence); only what you `return`/`text()` comes back, so filter and join inside the script. CLI equivalent: `omnicli exec plan.mjs`.

## Step map (D/P/H)

- [P] Discover enabled tools via `api(...)` / `searchTools(q)` / `describeTool(n)`; find skills via `searchSkills(q)`
- [P] Compose one `codemode{}` plan; filter inside JS
- [D] Execute via CLI or the `codemode` tool — `omnicli.mjs`

```js
// @options: {"max_output_tokens": 10000}
ALL_TOOLS; await api(...); searchTools(q); describeTool(n); describeNamespace(n); searchSkills(q) -> [{name, description, location}]
await tools.guard_hooks_scripts_guard_check({ _: ["hi"] })
text(v); image(b); return v;  store(k, v); load(k)
models.classify(m, { state, questions })
```

CLI: `omnicli exec|index|status|mcp [--http]`, `omnicli enable|disable <id>|--all|policy`. Only policy-enabled tools are exposed (`ALL_TOOLS`, search, `tools.<name>`); enable with `omnicli enable <id>`. Keep payloads in JS.
Map: [CONTEXT.md](CONTEXT.md).
