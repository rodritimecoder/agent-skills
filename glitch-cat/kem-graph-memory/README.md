# kem-graph-memory — OKF v0.3 graph memory, push recall, optional RAG

Project an OKF v0.3 bundle into a deterministic SQLite knowledge graph (entities, typed relations, aliases, UUID5 identity), gate `deprecated`/`superseded_by` in code before injection, label `stale_after`, and inject compact k-hop facts before the model runs. Optional BM25 + bge-small RAG and a self-contained Obsidian-dark graph HTML view are included.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
graph-memory build-graph --okf <bundle> --db graph.db
graph-memory recall "Who signs off a refund in March?" --db graph.db
graph-memory viz --db graph.db --out graph.html
graph-memory index --okf <bundle> --db rag.db
graph-memory search "refund approvals" --json --db rag.db
```

Entry points:
- `graph_memory.py`
- `graph/recall_hook.py` (UserPromptSubmit hook)
- `hooks/agy_graph_memory_hook.py` (Antigravity PreInvocation recall)
- `rag/build_index.py`, `rag/search.py`, `rag/recall_hook.py` (optional RAG leg)

## Layout

```
kem-graph-memory/
├── README.md
├── SKILL.md
├── SOURCES.md
├── LICENSE
├── graph_memory.py
├── hooks.json
├── extract-prompt.md
├── extraction/ (9 legacy JSON entries)
├── graph/
│   ├── okf.py
│   ├── build_graph.py
│   ├── recall.py
│   ├── recall_hook.py
│   ├── schema.sql
│   └── viz.py
├── hooks/
│   └── agy_graph_memory_hook.py
├── rag/
│   ├── README.md
│   ├── build_index.py
│   ├── search.py
│   ├── recall_hook.py
│   └── hooks.json
├── references/
│   └── okf-extension.md
└── tests/
    ├── fixtures/okf_bundle/
    ├── test_okf_graph.py
    ├── test_recall_cases.py
    └── test_rag_search.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
- OKF companion: [`academic/okf-architect`](../../academic/okf-architect/SKILL.md)
