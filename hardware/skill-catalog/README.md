# skill-catalog — vectorless, agentic skill search

Skill contract: [SKILL.md](./SKILL.md).

A static-frontmatter catalog of the ~50 installed skills, retrieved with
ripgrep and steered by a local LLM in the loop. No embeddings, no index
rebuild, no score gate to calibrate. This is the search harness that sits
**outside** omnicli's exec-only discovery gate — it reads skill metadata, it
does not decide which skills are enabled.

## Layout

- `scripts/build_catalog.py` — walk canonical `SKILL.md` frontmatter into
  `$HOME/.cache/skill-catalog/skills.jsonl` (one JSON object per line:
  `{"name","description","path"}`; folded `description: >` supported).
- `scripts/rg_retrieve.py` — `search(terms, catalog_path, top_k)` over the
  catalog using ripgrep (`$HOME/.pi/agent/bin/rg` v15.2.0, absolute
  path, never shell-interpolated).
- `scripts/agent_search.py` — the agent loop. `run(query, catalog_path,
  llm_url=..., max_steps=6)` drives the `:8091 llm-aux` slot (LFM3-1.7B-
  Uncensored-AD Q4_K_M) over plain `/v1/chat/completions` with strict JSON
  output, at most 6 search steps, and an explicit `ABSTAIN`.
- `tests/test_agent.py` — stub-HTTP unit tests for the loop (no model, no rg).
- `tests/eval_agent.py` — live eval CLI against the read-only eval set.

## Setup

```bash
# 1. Build the static catalog (slice 1)
python3 hardware/skill-catalog/scripts/build_catalog.py \
  --skills-root $HOME/src/my-agent-skills \
  --out $HOME/.cache/skill-catalog/skills.jsonl

# 2. Bring up the :8091 llm-aux slot (pre-approved; do not touch :8080/:8084)
llama-rig ensure llm-aux
```

The agent loop binds no server and starts no model; it only POSTs to an
already-running `llm-aux` slot.

## Run the eval

```bash
python3 hardware/skill-catalog/tests/eval_agent.py --json
# env overrides:
LLM_URL=http://127.0.0.1:8091/v1/chat/completions \
CATALOG=$HOME/.cache/skill-catalog/skills.jsonl \
python3 hardware/skill-catalog/tests/eval_agent.py --json
```

Reports `top1_accuracy`, `abstention_rate`, `mean_steps`, `errors`, and
per-query detail over the 16 named queries + 4 abstain controls read from
`hardware/embed-rerank/config/eval_queries.json`. Exit `2` means the
endpoint was unreachable (run `llama-rig ensure llm-aux`).

## Interpretation caveats

- **Small eval.** 16 named + 4 controls is a routing sanity check, not a
  significance test. Treat deltas of one query as noise.
- **The model is a general uncensored tune, not the focused-search
  fine-tune.** LFM3-1.7B-Uncensored-AD is the already-registered `llm-aux`
  model; the Focused-Search DPO variant's own card shows ~0 accuracy gain
  (0.629 vs 0.621) and only fewer search steps, and its Q8_0 weights do not
  fit the AI volume's free space. We run the uncensored base and only claim
  search-step behaviour, not accuracy.
- **Comparison baselines** (same eval set): MaxSim 0.625 top-1 / 0
  abstentions, retired BM25 60/61 tuned. Do not claim superiority without
  measured output from `eval_agent.py`.
- **Outside omnicli's gate.** omnicli's exec-only discovery gate and the
  `:8084` embed slot are intentionally untouched; this catalog is a read-only
  search index over `SKILL.md` frontmatter, not an enable/disable authority.

## Measured results (16 named + 4 controls, :8091 LFM3-1.7B-Uncensored-AD)

| Configuration | top-1 | abstention (4 controls) | mean steps |
|---|---:|---:|---:|
| Default relevance prompt | **0.875** (14/16) | 0/4 | 2.0 |
| Strict-relevance prompt | 0.750 (12/16) | 2/4 | 1.9 |
| MaxSim ONNX router (earlier run) | 0.625 | 0/4 | n/a |
| Retired BM25, tuned set (history) | 60/61 | n/a | n/a |

The strict variant adds "a single shared generic word is NOT enough" to the system
prompt. It halves false routes on the controls but incorrectly abstains on two
named queries, so the default keeps higher recall. **Neither configuration has a
working abstention gate**: the default injects a skill for every unrelated
prompt, and the strict variant still injects for half of them. Treat abstention
as an open problem, not a solved feature.

Named-query misses under the default: "transcribe meeting audio" → `zoom-recorder`
(expected `audiocpp`); "start/stop/swap a local model server" → `local-llm`
(expected `model-layer`) — both plausible near-misses, not random skills.
