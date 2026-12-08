---
name: omnicli
description: "Exec-only Code Mode gateway over the workstation tool catalog: one `omnicli exec` plan calls tools as `tools.<name>(args)`. Use when a task needs a catalog tool or a multi-call JavaScript plan."
compatibility: "Requires Node >= 22.19.0 for QuickJS-WASM Code Mode and node:sqlite."
---

# omnicli

`omnicli exec` runs one JS plan in QuickJS-WASM; known tools need no discovery.

```bash
omnicli exec plan.mjs      # also -c '<js>' or -
omnicli index|status|mcp [--http]
omnicli enable|disable <id>|policy
```

```js
// @options: {"max_output_tokens": 10000}
ALL_TOOLS; searchTools(q); describeTool(n); describeNamespace(n)
await lsSkills(); await readSkill(n); await readResource(n, rel)
tools.guard_hooks_scripts_guard_check({ _: ["hi"] })
text(v); image(b); return v;  store(k, v); load(k)
models.classify(m, { state, questions })
```

Disabled tools throw until enabled. Keep payloads in JS.
Map: [CONTEXT.md](CONTEXT.md).
