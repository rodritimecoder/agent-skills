# subagent-spaces — a build, a test suite or an untrusted script must run locally without touching the host

A build, a test suite or an untrusted script must run locally without touching the host, or when parallel workers need pinned CPU and memory. Isolated CPU-pinned containerised sandboxes for autonomous subagents using rootless Podman: 16 CPU threads partitioned into dedicated worker slots, disposable workspaces, isolation for untrusted builds and scripts, and direct connection to local inference endpoints.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/subagent_spaces.py`

## Layout

```
subagent-spaces/
├── README.md
├── scripts/
│   └── subagent_spaces.py
├── Containerfile
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
