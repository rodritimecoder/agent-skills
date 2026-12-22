---
name: kem-graph-memory

description: "Use when an OKF v0.3 bundle or notes corpus needs deterministic graph memory: project concepts into a SQLite knowledge graph (typed relations, UUID5 identity, aliases), enforce deprecated/superseded and stale gates in code, recall k-hop facts or inject them via a prompt hook, optionally run BM25 + bge-small RAG, or render the graph to HTML."
compatibility: "Requires Python 3.9+ and PyYAML for OKF graph builds. Optional RAG uses the local embedding endpoint on :8084 (bge-small or the matching candidate recorded in rag.db); keyword-only fallback when :8084 is down, and hooks never autostart it."
allowed-tools: "Bash(graph-memory:*) Bash(python3:*) Read Write"
---

# `kem-graph-memory` — OKF graph memory, push recall, optional RAG

Deterministic memory for an agent: **code finds the facts before the model reads them**. An OKF v0.3 bundle is projected into three SQLite tables (`entities`, `relations`, `aliases`); traversal is a recursive CTE; a `UserPromptSubmit` hook injects a compact top-k result. No LLM is in the retrieval path.

## Step map (D/P/H)

- [H] Choose the ontology: concept types, closed relation predicates, aliases; write them into OKF frontmatter under `x-kem-graph`
- [D] Build the graph — `graph_memory.py build-graph --okf <bundle> --db <db>`
- [D] Recall or inject facts — `graph_memory.py recall "<question>"`, `graph_memory.py hook`
- [D] Optional keyword + vector index — `graph_memory.py index --okf <bundle> --db <rag.db>`, `graph_memory.py search`
- [D] Render the graph — `graph_memory.py viz --db <db> --out graph.html`

---

## OKF v0.3 extension

An OKF bundle is a directory of Markdown concepts with YAML frontmatter. Every concept with `type` is projected to an entity: `title` (or filename) is its name, `type` its type, `description` its condition-carrying note. Entity IDs are `uuid5(NAMESPACE_OID, "<type>:<normalised title>")`, so the same type+name merges across files. See [references/okf-extension.md](references/okf-extension.md) for the full schema and examples.

```yaml
---
type: POLICY
title: Refund approvals
description: Refunds over £500 require approval by the Ops Manager.
status: stable
stale_after: "2027-01-01T00:00:00Z"
x-kem-graph:
  aliases: [refund, refunds]
  relations:
    - predicate: approved_by
      target: /roles/ops-manager.md
---
```

- `x-kem-graph.relations` → typed `relations` edges (`predicate`, bundle-relative `target`).
- `x-kem-graph.aliases` → seed aliases for recall.
- Body Markdown links between concepts → `references` edges (code fences ignored).
- **Poison gate, before any row exists:** `status: deprecated` and unknown statuses are excluded; `superseded_by` is followed to the active concept; blank/missing status is `stable`; `draft` is current. Cyclic, missing, URL or fragment-only `superseded_by` targets are skipped with warnings — an old fact never passes as current.
- `stale_after` is stored and reported at recall as `stale — check again`; stale means re-check, not false. Malformed `stale_after` is treated as stale.
- Reserved `index.md`/`log.md`, dot-paths, out-of-root symlinks and non-concept Markdown are skipped.

## Commands

```bash
graph-memory build-graph --okf /path/to/bundle --db /tmp/graph.db
graph-memory recall "Who signs off a refund in March?" --db /tmp/graph.db --hops 3 --top-k 8
graph-memory viz --db /tmp/graph.db --out /tmp/graph.html

# legacy extraction JSON mode (preserved; defaults to ./extraction)
graph-memory build-graph --db /tmp/legacy.db

# optional RAG leg (keyword-only if :8084 is down)
graph-memory index --okf /path/to/bundle --db /tmp/rag.db
graph-memory search "refund approvals" --json --db /tmp/rag.db
```

`recall` prints a header (`memory: N facts recalled in X ms`), triples with source docs, entity conditions, and stale warnings. No seed match prints `(no memory matches for this prompt)`; `hook` emits `{}` instead so a no-match prompt spends no context.

## Hooks

Register manually in the host harness (this skill does not edit host config):

```json
{"hooks":{"UserPromptSubmit":[{"hooks":[{"type":"command","command":"graph-memory hook","timeout":10}]}]}}
```

- `hooks.json` is the graph-prompt snippet; `rag/hooks.json` is the optional RAG-prompt snippet (`graph-memory rag-hook`).
- Antigravity: `hooks/agy_graph_memory_hook.py` handles `PreInvocation`/`SessionStart` recall only; `KEM_GRAPH_HOOKS_OFF=1` disables it. `Stop` is a safe no-op. Register it in `~/.gemini/config/hooks.json` yourself if wanted.
- Hooks never start a model; a cold embedding slot leaves RAG keyword-only.

## Optional RAG leg (`rag/`)

`rag/build_index.py` chunks Markdown on headings (budget 1600 chars), indexes SQLite FTS5 keywords, and optionally embeds chunks through `EMBEDDING_URL` (default `http://127.0.0.1:8084/v1/embeddings`). It records the model/dimension in `meta` and refuses mismatched query vectors. For an OKF bundle it skips reserved files, non-concepts, and inactive statuses — the same poison gate as the graph. `bge-small-en-v1.5` (384d) is the known candidate; any candidate reported by the slot works when the index is built with it. BM25 and vector rankings fuse with RRF (`K=60`); a cosine floor (`MEANING_FLOOR=0.66`) lets the prompt hook abstain on off-topic prompts. See [rag/README.md](rag/README.md).

## Visualization

`graph_memory.py viz` reads `graph.db` and writes one self-contained HTML file (no network) using the Obsidian-dark palette (`#1e1e1e` bg, `#a882ff` accent): search, type filter, clickable force graph, detail panel with description/aliases/relations, stale nodes ringed amber and badged `stale — check again`. OKF's own `okf viz <bundle>` still works unchanged on the source bundle; the graph view shows typed relations and excludes inactive concepts.

## Files

| Path | Purpose |
| :--- | :--- |
| `graph_memory.py` | Unified CLI (`build-graph`, `recall`, `hook`, `index`, `search`, `rag-hook`, `viz`) |
| `graph/okf.py` | OKF v0.3 scan, path resolution, status/supersession gate, graph projection |
| `graph/build_graph.py` | Legacy extraction-JSON builder plus `--okf` entry |
| `graph/recall.py` | Deterministic k-hop SQL walk, stale labelling, text formatting |
| `graph/recall_hook.py` | `UserPromptSubmit` injection (`additionalContext`) |
| `graph/viz.py` | Self-contained Obsidian-dark HTML graph view |
| `hooks/agy_graph_memory_hook.py` | Antigravity PreInvocation/SessionStart recall adapter |
| `rag/build_index.py`, `rag/search.py`, `rag/recall_hook.py` | Optional keyword + embedding RAG leg |
| `extraction/` | Legacy extraction JSONs used by the preserved recall cases |
| `tests/` | OKF graph, legacy recall, and RAG search suites; `tests/fixtures/okf_bundle/` is the strict-valid OKF fixture |

## Rules

- Put conditions (amounts, dates, windows) in entity descriptions; keep predicates from a small closed vocabulary.
- Never let the model do the traversal when code can; use `recall`/`hook` for memory lookups, not grep over the bundle.
- Never inject a deprecated or unknown-status concept; fix the source or `superseded_by` instead.
- Treat stale results as "check again", label them; do not silently drop or silently trust.
- Provenance for this skill lives in [SOURCES.md](SOURCES.md); upstream fork licence in [LICENSE](LICENSE).
