# semantic-cache — Sub-10ms repeat query bypass and verified response cache for RAG and agent systems

Sub-10ms repeat query bypass and verified response cache for RAG and agent systems. Intercepts recurring queries via dense vector cosine similarity before invoking heavy RAG pipelines or frontier LLMs, delivering instant answers at zero token cost for 40-70% of inbound queries.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
semantic-cache/
├── README.md
├── modules/
│   ├── __init__.py
│   ├── cache_engine.py
│   └── judge.py
├── tests/
│   └── test_judge_in_path.py
├── SKILL.md
└── semantic_cache.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
