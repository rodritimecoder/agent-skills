# cf-architect — deploying, hosting or scaling something on Cloudflare, deciding whether a workload fits the free plan

Deploying, hosting or scaling something on Cloudflare, deciding whether a workload fits the free plan, exposing a local GPU box or dev server through Cloudflare Tunnel, or designing real-time, stateful, multiplayer or per-agent infrastructure on Workers. Probe what an account can actually do before designing (read-only), run free-tier budget math on a concrete workload, and choose between Durable Objects, Containers, R2 and Workers.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/cf_architect.py`

## Layout

```
cf-architect/
├── .cloudflare/
│   └── cache/
├── README.md
├── references/
│   └── free-tier-limits.md
├── scripts/
│   └── cf_architect.py
├── tests/
│   └── test_cf_architect.py
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
