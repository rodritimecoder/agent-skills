# isolate-run — Run untrusted JS/TS in a capability-gated V8 isolate (Deno) with an allow-list, heap cap

Run untrusted JS/TS in a capability-gated V8 isolate (Deno) with an allow-list, heap cap and wall-clock timeout. Use for model-generated snippets, policy/routing scripts, scoring functions, JSON transforms and pure-JS test shards when you want millisecond startup without a container.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/isolate_run.py`

## Layout

```
isolate-run/
├── README.md
├── scripts/
│   └── isolate_run.py
├── tests/
│   └── test_isolate_run.py
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
