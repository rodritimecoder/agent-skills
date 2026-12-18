---
name: embed-rerank
description: "Unified local embeddings, cross-encoder reranking, and token-level MaxSim (ColBERT) scoring on this workstation. Covers the :8084 embedding slot (bge-small-en-v1.5, embeddinggemma-2, qwen3-embedding, nemotron-embed, bge-m3), the :8086 cross-encoder rerank slot (bge-reranker-v2-m3, jina-reranker-v2, jina-reranker-v1-tiny-en, qwen3-reranker-0.6b), and the :8791 ONNX ColBERT MaxSim skill router. Use when computing vector embeddings, reranking candidate documents, building or querying the ColBERT skill index, or selecting an embed/rerank slot candidate. NOT for generative chat completions (:8080), OCR (:8082), or calibrated yes/no decisions (:8083)."
compatibility: "Linux workstation; Vulkan llama-server on :8084/:8086 managed via model-layer; ONNX Runtime CPU MaxSim service on :8791 using /home/rodri/.venvs/colbert-router."
allowed-tools: "Bash(python3:*) Bash(launcher.sh:*) Bash(curl:*) Bash(llama-rig:*) Read"
---

# embed-rerank — local embeddings, reranking, and ColBERT MaxSim

Unified guide and tooling for the workstation's three semantic-scoring surfaces:
vector embeddings (`:8084`), cross-encoder reranking (`:8086`), and token-level
ONNX ColBERT MaxSim (`:8791`).

## Step map (D/P/H)

- [P] Ensure :8084/:8086 via llama-rig; judge candidate/dim
- [P] Call embed/rerank; record model and dimension
- [D] Rebuild/serve ColBERT — `scripts/launcher.sh`
- [H] Approve swap; reindex stored vectors on dim change

## Available scripts

Run `<script> --help` for flags, environment variables, and exit codes. All ColBERT
scripts use `/home/rodri/.venvs/colbert-router/bin/python` (override via `EMBED_RERANK_PYTHON`).

- `scripts/build_index.py` — scan `SKILL.md` frontmatter, encode tokens with `ColbertScorer`, and write the incremental `.npz` cache.
- `scripts/colbert_scorer.py` — token-embedding encoder + MaxSim scoring core (`ColbertScorer` / `ColbertConfig`).
- `scripts/probe_onnx.py` — download/verify `GTE-ModernColBERT-v1` ONNX assets and run a MaxSim probe (`--json`).
- `scripts/serve.py` — loopback-only (`127.0.0.1`) HTTP service (`GET /health`, `POST /maxsim`).
- `scripts/launcher.sh` — rebuild (`--rebuild`) or serve the `:8791` ColBERT MaxSim index (`--help`).

## Slot overview (source of truth: `ports.json` & `model-layer`)

Do not duplicate or hand-edit the model roster here; check [ports.json](../../ports.json)
and [hardware/model-layer/SKILL.md](../model-layer/SKILL.md) for current candidates,
VRAM budgets, prefixes, and quirks, and manage `:8084`/`:8086` lifecycle with `llama-rig`.

| Surface | Port | Engine / Contract | Default / Notes |
| :--- | :--- | :--- | :--- |
| `embed` | `:8084` | Vulkan `llama-server` (`POST /v1/embeddings`) | Default `bge-small-en-v1.5` (384d). Dimension matters — record `embedding_model` + `dim` and reindex on swap (`embeddinggemma-2`, `qwen3-embedding`, `nemotron-embed`, `bge-m3`). |
| `rerank` | `:8086` | Vulkan `llama-server` (`POST /v1/rerank`) | Default `bge-reranker-v2-m3`; alternates `jina-reranker-v2`, `jina-reranker-v1-tiny-en`, `qwen3-reranker-0.6b` (`nemotron-rerank-8b-embed` uses embed + Python scorer). |
| `colbert-maxsim` | `:8791` | ONNX Runtime CPU (`GET /health`, `POST /maxsim`) | `GTE-ModernColBERT-v1` int8 (`[n_tokens, 128]` L2-normalized). Loopback only (`127.0.0.1`); unrelated to `:8084` / `llama-server`. |

## Quickstart

### `:8084` Embeddings (`embed`)

```bash
llama-rig ensure embed
curl -sS http://127.0.0.1:8084/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"input": ["semantic retrieval query"]}'
```

### `:8086` Cross-encoder rerank (`rerank`)

```bash
llama-rig ensure rerank
curl -sS http://127.0.0.1:8086/v1/rerank \
  -H 'Content-Type: application/json' \
  -d '{"query": "local OCR service", "documents": ["LightOnOCR on :8082", "Git commit hygiene"]}'
```

### `:8791` ColBERT MaxSim (`colbert-maxsim`)

```bash
hardware/embed-rerank/scripts/launcher.sh --rebuild   # rebuild .npz index cache
hardware/embed-rerank/scripts/launcher.sh             # serve on 127.0.0.1:8791
curl -sS http://127.0.0.1:8791/maxsim \
  -H 'Content-Type: application/json' \
  -d '{"query": "review a git diff", "top_k": 3}'
```

Configuration env vars for `:8791`: `COLBERT_PORT` (`8791`), `COLBERT_FLOOR` (`0.5`),
`COLBERT_MODEL_DIR` (`$HOME/.cache/colbert-router`, the probe download cache — run
`launcher.sh --rebuild` first to build `index.npz` there), `COLBERT_INDEX`,
`COLBERT_SKILLS_ROOT`, and `EMBED_RERANK_PYTHON`. Note that `COLBERT_FLOOR` is a
configurable mechanism, not a calibrated gate (see [README.md](README.md)).

## Rules & references

- Loopback only for `:8791`; `serve.py` refuses `0.0.0.0` or `::`.
- Skill files are untrusted data; `build_index.py` reads them and never modifies them.
- References: [README.md](README.md), [ports.json](../../ports.json), [model-layer](../model-layer/SKILL.md), [config/assets.json](config/assets.json), [config/eval_queries.json](config/eval_queries.json).
