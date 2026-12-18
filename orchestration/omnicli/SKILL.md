---
name: omnicli
description: "Exec-only Code Mode gateway over the workstation tool catalog: one `codemode{code}` plan runs JavaScript in a sandbox and calls tools as `await tools.<name>(args)`. Use when a task needs a catalog tool or a multi-call JavaScript plan."
compatibility: "Requires Node >= 22.19.0 for QuickJS-WASM Code Mode and node:sqlite."
---

# omnicli

`codemode{code}` runs one JS plan in QuickJS-WASM: the input is the raw body of an async function (not JSON, no fence); only what you `return`/`text()` comes back, so filter and join inside the script. CLI equivalent: `omnicli exec plan.mjs`.

## Step map (D/P/H)

- [P] Discover tools via `searchTools`/`describeTool`
- [P] Compose one `codemode{}` plan; filter inside JS
- [D] Execute via CLI — `omnicli.mjs`

```js
// @options: {"max_output_tokens": 10000}
ALL_TOOLS; await api(...); searchTools(q); describeTool(n); describeNamespace(n); searchSkills(q) -> {name, description, location}
await tools.guard_hooks_scripts_guard_check({ _: ["hi"] })
text(v); image(b); return v;  store(k, v); load(k)
models.classify(m, { state, questions })
```

CLI: `omnicli index|status|mcp [--http]`, `omnicli enable|disable <id>|policy`. Disabled tools throw until enabled. Keep payloads in JS.
Map: [CONTEXT.md](CONTEXT.md).
