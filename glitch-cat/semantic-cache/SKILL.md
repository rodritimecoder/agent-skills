---
name: semantic-cache

description: >
  Sub-10ms repeat query bypass and verified response cache for RAG and agent systems.
  Intercepts recurring queries via dense vector cosine similarity before invoking heavy RAG
  pipelines or frontier LLMs, delivering instant answers at zero token cost for 40-70% of
  inbound queries. A small-model judge gates every hit in the request path, so a near-identical
  question with the opposite meaning is never served a cached answer. Use when the same question
  keeps coming back, to avoid paying twice for an answer already given, or to cut prompt cost
  across near-identical requests. It caches answers to questions; it does not index or search
  a notes folder — use the vault's own `vault_index.py` for that.

compatibility: "Requires the local embedding endpoint on :8084 for the semantic leg; a judge endpoint (JUDGE_ENDPOINT) is optional — without one the offline DirectionalJudge runs."
allowed-tools: "Bash(python3:*) Read Write"
---

# Semantic Cache (`semantic-cache`)

Currency: model and price references as of 2026-12.

A zero-token sub-10ms query bypass layer derived from **Kem Glitch (Glitch Cat Club)**'s architecture in Reel [`DdbQeb5t2u0`](https://www.instagram.com/reel/DdbQeb5t2u0/), upgraded with the request-path judge from artefact 06.

## Step map (D/P/H)

- [D] Query/store cache — `semantic_cache.py`
- [P] Judge every candidate hit; fail closed on error
- [P] Answer miss normally; store only if verified
- [H] Approve `--judge off` (replay/tuning only)

---

## The Celsius problem — why a threshold is not a judge

A cosine score ranks candidates; it does not measure correctness. The best-documented failure in the lab set (artefact 06):

- Cached question: *"What's the formula for converting **Celsius to Fahrenheit**?"*
- Incoming: *"What's the formula for converting **Fahrenheit to Celsius**?"*
- The two scored **0.998**. The best *true* rewording scored **0.990**.

**No threshold separates them.** Lower it and you serve the inverted formula; raise it and you lose real rewordings. The fix is a **judge in the request path**: show a small model both questions plus the cached answer, ask whether one answer serves both, and treat a "no" as a miss. Haiku caught all 8 wrong hits across both test sets; a **0.5B local model missed the Celsius pair** — a larger judge than intuition suggests is warranted.

`SemanticCache.get()` now treats the threshold as a **candidate filter only**. A candidate that clears it is passed to `judge(query, cached_query, answer)`; only an accept serves the answer. A rejection is a miss with `reason="judge_rejected"`, `judge_reason`, and `rejected_id`; the row accrues no hit and is not touched. A judge that raises fails **closed** (a miss), never open.

---

## The judge

| Implementation | When it runs | Behaviour |
| :--- | :--- | :--- |
| `SmallModelJudge` | `JUDGE_ENDPOINT` set, or `--judge model` | OpenAI-compatible chat call, single YES/NO verdict. Timeout/error/unparseable → miss (fail-closed). |
| `DirectionalJudge` | offline default, or `--judge directional` | Deterministic: extracts the ordered direction of a conversion relation from question and answer (`"X to Y"` vs `"Y equivalent of X"`), vetoes an inverted direction, accepts a true rewording. No network. |

Set `JUDGE_ENDPOINT` to an OpenAI-compatible chat-completions URL and optionally `JUDGE_MODEL`; `build_judge()` selects model-vs-offline automatically. The CLI `--judge off` disables the gate **for replay/tuning only** — it reproduces the unguarded behaviour and is never the production default.

---

## CLI Quickstart

```bash
SC="python3 semantic_cache.py"

# 1. Store a verified answer
$SC store "Celsius to Fahrenheit" "Multiply by 9/5 and add 32: 100 C = 212 F."

# 2. Equivalent paraphrase -> judged HIT
$SC query "How do I convert Celsius to Fahrenheit?"
# [CACHE HIT] Similarity: 100.0% (Hits: 1)
# Matched: "Celsius to Fahrenheit"

# 3. Opposite direction -> judged MISS, never served
$SC query "What's the formula for converting Fahrenheit to Celsius?"
# [CACHE MISS] Best similarity: 100.0% (Threshold: 85.0%) (judge: direction_flip)
# exit code 2

# Machine-readable result incl. judge_reason / rejected_id
$SC query "Fahrenheit to Celsius" --json

# Observe unguarded behaviour (replay only, not production)
$SC query "Fahrenheit to Celsius" --judge off
```

`query` exits 0 on a served hit and 2 on a miss/rejection. Every miss is a normal cache miss from the caller's point of view — the caller answers and may `store` a verified answer.

The 100% figures above assume the dense embedder on `:8084`. Without it the engine falls back to a 128d hash bag-of-words whose scores are lower and direction-blind; lower `--threshold` (e.g. `0.55`) for offline replay. The judge is threshold-independent: it only runs once a candidate clears the threshold, and the control probe reproduces the exact 0.998 collision deterministically with a direction-blind embedder.

---

## Tests (control probe)

`tests/test_judge_in_path.py` is a stdlib `unittest` control probe (pytest is not installed here). It uses a direction-blind embedder that scores the Celsius collision and a true rewording both at 1.0, then proves: the collision is **not** served; a paraphrase **is** served; **without** the judge the collision **would** be served (the gate can fail); the model judge parses YES/NO and fails closed; the judge is never called on a clean miss.

```bash
python3 -m unittest discover -s glitch-cat/semantic-cache/tests -p 'test_judge_in_path.py' -v
```

---

## AGENTS.md rule

## Semantic cache: ask it first, judge every hit
Before sending a question that resembles one already answered, run:
python3 semantic_cache.py query "<question>"
- On a hit, use the cached answer as-is and say it came from the cache.
- On a judged miss (`judge: direction_flip` / `judge: model_rejected`), answer normally — the cached answer did **not** answer this question.
- On a plain miss, answer normally, then `python3 semantic_cache.py store "<question>" "<verified answer>"`.
- Only store answers you have verified, never a guess. Never silence the judge in production; `--judge off` is for replay only.
