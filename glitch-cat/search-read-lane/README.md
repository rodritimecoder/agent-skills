# search-read-lane — an agent must answer from a folder or vault without pouring it into context

An agent must answer from a folder or vault without pouring it into context: a deterministic search -> gate -> read -> inject lane with a fact budget, per-fact provenance citations, and a validity check so superseded or draft notes cannot poison the answer. The cheap rung between notes-index (find) and kem-graph-memory (typed relations).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
search-read-lane/
├── README.md
├── fixture/
│   ├── notes/
│   ├── _build.py
│   └── questions.json
├── tests/
│   └── test_lane.py
├── SKILL.md
├── SOURCES.md
├── lane.py
└── results.md
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
