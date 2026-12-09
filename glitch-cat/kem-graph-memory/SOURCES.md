# Provenance

`kem-graph-memory` is a build of an argument Kem makes across three reels: a knowledge graph is
the hardest memory architecture and has to be modelled (`DcEBQNPNPzs`), the poison is upstream in
the ontology and duplicate entities (`DcTIPKyt7Am`), and "graph" is a word that names several
different things (`Dc6Edv7txCZ`). This file maps each claim the skill is built on back to the reel,
the timestamp, and the mined note it came from.

Method: vault entries under `/run/media/rodri/AI/creator-vault/kem_glitch/` were read in full, and
every quote below is copied verbatim from the entry's `notes.md` (Provenance table or Verbatim
Highlights). No paraphrase appears inside a quote. Where we built something the reel does not say —
SQLite, UUID5, RRF, the hook — it is labelled **ours**, not his.

## Claims → source

| Claim in this skill | Reel | Reel ID | Timestamp | Verbatim quote | Vault note |
| :--- | :--- | :--- | :---: | :--- | :--- |
| A knowledge graph is the hardest memory architecture; graph work is not a shortcut | Graph is not Obsidian | `DcEBQNPNPzs` | 00:17 | "Knowledge graph is the most complicated memory architecture." | `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md` |
| Ontological and logical modelling is the work, and it is hard | Graph is not Obsidian | `DcEBQNPNPzs` | 00:40 | "In order for knowledge graph to work, you have to ontologically and logically model. And guess what? It's really hard, right?" | `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md` |
| Auto-linking a glob of files is not a modelled graph | Graph is not Obsidian | `DcEBQNPNPzs` | 00:57 | "You cannot outsource this stuff to some vibe coded repo or something like Obsidian, which will just automatically base synthesize from some glob or something tooling, right? And create some rough YAML and just link everything together." | `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md` |
| Grepping links is not multi-hop traversal (`recall` walks typed edges instead) | Graph is not Obsidian | `DcEBQNPNPzs` | 01:13 | "If you're just grepping YAML and jumping from bar to bar, that is not knowledge graph." | `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md` |
| A generated graph is a context tax, so recall returns a narrow k-hop path and nothing else | Graph is not Obsidian | `DcEBQNPNPzs` | 01:35 | "Of course, it's going to eat up your context." | `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs/notes.md` |
| Downstream traversal is solved; the failure is upstream in the ontology | Graph Memory Rant & Fallacies | `DcTIPKyt7Am` | 00:42 | "That part is actually solved. The poison sits upstream." | `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am/notes.md` |
| Ontology (what exists, how it connects) and schema (the columns) are picked before anything is filled in | Graph Memory Rant & Fallacies | `DcTIPKyt7Am` | 00:59 | "Before anyone fills it in, someone has to pick the columns. What exists in your world, whatever it's called, how it connects, that decision is called ontology. And the columns are your schema. It's not that complicated. If you have someone in your mobile phone as Dave, David, Dave Smith, and they're all the same person, then you're gonna get duplicates." | `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am/notes.md` |
| The model cannot merge duplicate entities on its own, so IDs and aliases are deterministic (`uuid5`, `aliases`) | Graph Memory Rant & Fallacies | `DcTIPKyt7Am` | 01:22 | "But how does the model know that that's all the same person? They don't." | `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am/notes.md` |
| The system has to be hybrid, with a part that roots in the model (graph leg + RAG leg) | Graph Memory Rant & Fallacies | `DcTIPKyt7Am` | 02:29 | "This is why autonomous digest basically has to be hybrid. It has to have something that roots in the model." | `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am/notes.md` |
| "Graph" names several different things; this skill is a knowledge graph, not a causal or vector graph | Graph Engineering, Loops, and the Ethics of Scraping | `Dc6Edv7txCZ` | 00:39 | "the difference between what graph engineering is and you know knowledge graph and causal graph and graph graph graph graph graph and they all kind of mean different things" | `2026-09-05_graph_engineering_and_loops_Dc6Edv7txCZ/notes.md` |
| Modelling is hard, the tooling is not — which is why the graph here is small, explicit and deterministic | Graph Engineering, Loops, and the Ethics of Scraping | `Dc6Edv7txCZ` | 00:39 | "there's a lot of people talking bullshit about something that isn't actually as hard as you might think" | `2026-09-05_graph_engineering_and_loops_Dc6Edv7txCZ/notes.md` |

## Ours, not his

These are engineering choices layered on top of the reels; none of them is claimed by Kem.

| Choice | Why it is not in the reels |
| :--- | :--- |
| SQLite with three tables (`entities`, `relations`, `aliases`) and a recursive CTE k-hop walk | The reels name no store, no query language and no latency figure |
| `uuid5(type:normalised_name)` entity IDs and an explicit alias table | The reels describe the duplicate problem ("Dave, David, Dave Smith"), not the fix's implementation |
| Hybrid BM25 + `bge-small-en-v1.5` (384d) with reciprocal rank fusion, and exact-quote distillation | The rant says "has to be hybrid"; the specific lexical/vector pair and K=60 are ours |
| Suppressing injection when zero facts match | Our harness rule: an empty recall line spends context and says nothing |
| The prompt hook, the digest hooks and the Antigravity adapter | Harness plumbing; the reels never discuss hooks |

## Vault entries used

All under `/run/media/rodri/AI/creator-vault/kem_glitch/`:

| Vault entry | Reel ID | Topic |
| :--- | :--- | :--- |
| `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am` | `DcTIPKyt7Am` | Upstream ontology, duplicate entities, why the system must be hybrid |
| `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs` | `DcEBQNPNPzs` | Modelling is the work; auto-linking and grep are not traversal |
| `2026-09-05_graph_engineering_and_loops_Dc6Edv7txCZ` | `Dc6Edv7txCZ` | Vocabulary discipline: graph engineering, knowledge graph, causal graph |

## Fork

This skill is a fork of [Glitch-Cat-Club/graph-memory-starter](https://github.com/Glitch-Cat-Club/graph-memory-starter)
at commit `496a6e9`, MIT, Copyright (c) 2026 Glitch Cat Club. The upstream licence text is
reproduced verbatim in `LICENSE` beside this file; the 12 upstream control documents are ported
verbatim into `corpus-before/`.

What is local to this skill:

| Addition | What it is |
| :--- | :--- |
| `graph_memory.py` | One CLI over both legs (`build-graph`, `recall`, `search`, `index`, `distil`, `hook`, `digest-start`, `digest-end`), so the graph, RAG and digest code can be driven without a harness |
| `hooks/agy_graph_memory_hook.py` | Antigravity adapter (PreInvocation recall, Stop digest) registered under `kem-graph-memory` in `~/.gemini/config/hooks.json` |
| `SOURCES.md` | This provenance file, mapping each claim back to a reel timestamp |
| `extraction/electronics-circuits.json` | One extra extraction doc (upstream ships 8; the circuit-analysis graph is ours) |

Mapping: upstream `src/` is local `graph/` — `build_graph.py`, `recall.py`, `recall_hook.py` and
`schema.sql` keep their names, so a future `diff` against upstream `src/` stays legible. Everything
else (`corpus/`, `corpus-before/`, `extraction/`, `rag/`, `digest/`, `extract-prompt.md`) sits at the
same path as upstream.

Graph model, corpus and RAG/digest legs: upstream. Harness adapters and CLI: ours.
