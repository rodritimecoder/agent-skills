# omnicli — Exec-only Code Mode gateway over the workstation tool catalog

Exec-only Code Mode gateway over the workstation tool catalog: one `omnicli exec` plan calls tools as `tools.<name>(args)`. Use when a task needs a catalog tool or a multi-call JavaScript plan.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
omnicli exec plan.mjs      # one JS plan in QuickJS-WASM; also -c '<js>' or -
omnicli index|status|mcp [--http]
```

## Layout

```
omnicli/
├── README.md
├── hooks/
│   └── agy_omnicli_hook.py
├── lib/
│   ├── catalog.mjs
│   ├── codemode.mjs
│   ├── mcp.mjs
│   ├── models.mjs
│   └── policy.mjs
├── plugin/
│   ├── omnicli-route.js
│   └── omnicli-route.test.mjs
├── tests/ (13 entries)
├── CONTEXT.md
├── SKILL.md
├── omnicli.mjs
├── package-lock.json
└── package.json
```

## Related

- [CONTEXT.md](./CONTEXT.md)
- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
