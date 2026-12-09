# free-swarm — a question deserves several independent answers, for a second opinion, a panel or ensemble of different models

A question deserves several independent answers, for a second opinion, a panel or ensemble of different models, majority votes, long-context reads, or cheap parallel review — while the main session keeps its own model. Nine zero-cost OpenCode models, each published as a named read-only subagent, so one session can fan a task out to all of them at once.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/fanout.py`
- `scripts/install.py`

## Layout

```
free-swarm/
├── README.md
├── agents/ (9 entries)
├── scripts/
│   ├── fanout.py
│   └── install.py
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
