# kem-graph-memory — an agent needs persistent memory across sessions

An agent needs persistent memory across sessions — build a deterministic SQLite knowledge graph with k-hop traversal and deduplicated entities, or run hybrid BM25 + vector RAG search with exact-quote distillation. Unified Knowledge Graph & Hybrid RAG Engine: deterministic SQLite k-hop graph traversal (<2ms), entity deduplication via UUID5 & aliases, and hybrid BM25 + bge-small-en-v1.5 (384d) RRF search with exact-quote distillation.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
kem-graph-memory/
├── README.md
├── corpus/
│   ├── customer-support-sop.md
│   ├── delegation-memo.md
│   ├── incident-response.md
│   ├── onboarding-process.md
│   ├── org-chart.md
│   ├── refund-policy.md
│   ├── supplier-payments.md
│   └── tooling-inventory.md
├── corpus-before/ (12 entries)
├── digest/
│   ├── log/
│   ├── common.py
│   ├── config.json
│   ├── digest-prompt.md
│   ├── headless_run.py
│   ├── hooks.json
│   ├── session_end.py
│   └── session_start.py
├── extraction/ (9 entries)
├── graph/
│   ├── build_graph.py
│   ├── recall.py
│   ├── recall_hook.py
│   └── schema.sql
├── hooks/
│   └── agy_graph_memory_hook.py
├── rag/ (13 entries)
├── tests/
│   └── test_recall_cases.py
├── LICENSE
├── SKILL.md
├── SOURCES.md
├── extract-prompt.md
├── graph.db
└── graph_memory.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
