# rag

Optional keyword + meaning leg for `kem-graph-memory`. The graph leg is the deterministic core; this leg finds passages in Markdown or an OKF v0.3 bundle when you want fuzzy search.

## What it does

1. Chunks Markdown on headings, preserving file and section labels (`[file § section]`) and line numbers.
2. Indexes keywords in SQLite FTS5 (BM25).
3. Optionally embeds chunks through the local embedding HTTP endpoint (`EMBEDDING_URL`, default `http://127.0.0.1:8084/v1/embeddings`). `bge-small-en-v1.5` (384d) is the known candidate; the model/dimension reported by the slot is stored in `meta`, and a query vector of the wrong width is refused rather than compared.
4. Fuses keyword and meaning rankings with reciprocal rank fusion (`K=60`).
5. On an OKF bundle it applies the same poison gate as the graph: reserved `index.md`/`log.md`, files without a concept `type`, and concepts with `deprecated`/unknown status are skipped. `draft`, `stable` and blank status are indexed.

Without an embedding server the index is keyword-only and the CLI says so. The prompt hook (`rag-hook`) never starts a model and returns nothing when the dense leg ran and nothing passed `MEANING_FLOOR = 0.66`.

## Setup

```bash
graph-memory index --okf /path/to/bundle --db /tmp/rag.db
graph-memory search "refund approvals" --json --db /tmp/rag.db
```

Or directly:

```bash
python3 rag/build_index.py --corpus /path/to/bundle --db /tmp/rag.db
RAG_DB_PATH=/tmp/rag.db python3 rag/search.py "refund approvals" --table
```

Start the embedding slot separately if you want the meaning leg (`llama-rig up embed bge-small-en-v1.5` or the candidate recorded in `meta`). `graph-memory search` can autostart the index's recorded candidate unless `--no-autostart` or `GRAPH_MEMORY_AUTOSTART=0`; hooks never autostart.

## Hook

`hooks.json` is the optional RAG prompt-hook snippet (`graph-memory rag-hook`). Register it manually alongside the graph hook if you want both; the graph hook is the primary leg.

## Deleted from the archived skill

`distil.py`, `distil-prompt.md`, `distilled/`, `coarse.py`, `bench_coarse.py`, `test_coarse.py`, and the session digest hooks were removed in the 2026-12-22 reimagining. The remaining search tests live in `../tests/test_rag_search.py`.
