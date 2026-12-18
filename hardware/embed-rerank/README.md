# embed-rerank — local embeddings, reranking & ColBERT MaxSim

Skill contract: [SKILL.md](./SKILL.md).

Unified skill covering the workstation's three semantic-scoring surfaces:

- **`:8084` (`embed`)** — Vulkan `llama-server` `/v1/embeddings` (default `bge-small-en-v1.5`, 384d; alternates in `ports.json`). Managed via `llama-rig` (`model-layer`).
- **`:8086` (`rerank`)** — Vulkan `llama-server` `/v1/rerank` (default `bge-reranker-v2-m3`; alternates in `ports.json`). Managed via `llama-rig` (`model-layer`).
- **`:8791` (`colbert-maxsim`)** — Loopback-only ONNX Runtime ColBERT token-level MaxSim skill router (`GET /health`, `POST /maxsim`).

The sections below document the bundled `:8791` ONNX ColBERT MaxSim service,
setup, index cache, and eval harness. For `:8084` and `:8086` candidate specs,
VRAM budgets, and swaps, see `ports.json` and `hardware/model-layer/SKILL.md`.

- Service: `http://127.0.0.1:8791/maxsim` (override with `COLBERT_URL`)
- Health:  `http://127.0.0.1:8791/health`
- Scorer:  `scripts/colbert_scorer.py` → `ColbertScorer(model_dir)`
- Index:   `scripts/build_index.py` · Server: `scripts/serve.py` · Launcher: `scripts/launcher.sh`

## What `:8791` is not

- **:8084 (the `embed` slot) is untouched.** The ColBERT router runs its own ONNX
  checkpoint; it does not call, share, or depend on the `llama-server`
  vector-embedding slot or the `graph-memory`/`semantic-cache` indexes built against it.
- **omnicli's gate is untouched.** No `catalog/policy.py` change, no
  `omnicli enable` edit, no permission surface change. The router is an
  infra service; its port is declared in `ports.json` (`infra`, `expose:
  loopback`) and nothing else.
- **Local GGUFs are not used by `:8791`.** ColBERT runs from its own ONNX weights, not
  any `.gguf` on the AI volume.

## Setup — venv + assets

`python3 -m venv` fails on this box (Python 3.14 has no `ensurepip`). The working
venv was created with `uv venv --clear` (CPython 3.12) and populated with `uv
pip install -r hardware/embed-rerank/requirements.txt` — onnxruntime,
tokenizers and numpy only; no PyTorch, no FastEmbed, no safetensors.

```bash
uv venv --clear ~/.venvs/colbert-router
uv pip install --python ~/.venvs/colbert-router/bin/python \
  -r hardware/embed-rerank/requirements.txt
~/.venvs/colbert-router/bin/python hardware/embed-rerank/scripts/probe_onnx.py --json
```

`probe_onnx.py` downloads the pinned assets into `$HOME/.cache/colbert-router`
(verified sizes) and proves the graph is a 128-d token encoder with the 768→128
projection already folded in. `ColbertScorer(model_dir)` loads that checkpoint.
Tokens are L2-normalized, casing and punctuation are preserved; skiplist tokens
are excluded **from MaxSim**, not masked out of the encoder's attention.

## Build the index

```bash
# encodes every SKILL.md (name + description) into the document index
hardware/embed-rerank/scripts/launcher.sh --rebuild
# or directly:
~/.venvs/colbert-router/bin/python hardware/embed-rerank/scripts/build_index.py \
  --skills-root $HOME/src/my-agent-skills \
  --out $HOME/.cache/colbert-router/index.npz \
  --model-dir $HOME/.cache/colbert-router
```

The index stores one document per skill, keyed by skill `name`.

## Start the service

```bash
hardware/embed-rerank/scripts/launcher.sh
```

Serves `POST /maxsim` (`{"query": "..."}` → `{"results": [{"skill", "score", "norm_score"}],
"abstain": bool, "floor": float}`) on `127.0.0.1:8791`, loopback only.

## Run tests & eval

```bash
$HOME/.venvs/colbert-router/bin/python -m unittest discover \
  -s hardware/embed-rerank/tests

~/.venvs/colbert-router/bin/python hardware/embed-rerank/tests/eval_router.py --json
# or point at another host/port:
COLBERT_URL=http://127.0.0.1:8791/maxsim \
  ~/.venvs/colbert-router/bin/python hardware/embed-rerank/tests/eval_router.py --json
```

The eval harness (`tests/eval_router.py`) is stdlib-only, installs nothing, and does
**not** start the service. It reports top-1 accuracy over the named queries in
`config/eval_queries.json`, the abstention rate over the unrelated controls, and
mean round-trip latency. It exits nonzero when the service is unreachable (the
expected result at build time, before the service is running).

## Abstention is NOT validated — do not trust `COLBERT_FLOOR`

Measured on the 48 real skills with full folded descriptions: intended skills
ranked #1 in 4/5 clear smoke queries, but the per-query-token score was
**0.943–0.973 for both relevant and unrelated prompts**, with only a 0.6–2%
spread across the whole catalog. The `0.50–0.55` floor from the design brief,
and any min-max normalized score (whose winner is always 1.0), cannot separate
an unrelated prompt from a relevant one. The top1/top2 margin is no better:
the unrelated controls show similarly tiny gaps.

`COLBERT_FLOOR` therefore remains a **configurable mechanism, not a calibrated
gate**. Until a discriminative out-of-domain signal is added and measured, treat
any `abstain: false` as "a skill was ranked", not "a skill was confidently
matched". The `eval_router.py` report must be read with this caveat.
