# Provenance

`kem-graph-memory` is a build of an argument Kem makes across three reels, artefact 18, and the
AI Practitioner Summit: a knowledge graph is the hardest memory architecture and has to be modelled
(`DcEBQNPNPzs`), the poison is upstream in the ontology and duplicate entities (`DcTIPKyt7Am`), the
graph is a word that names several different things (`Dc6Edv7txCZ`), and applying a real graph means
code finds the facts before the model is involved (artefact 18). The summit names Google's Open
Knowledge Format as one of the design sources for the six-piece native folder.

Method: vault entries under `/run/media/rodri/AI/creator-vault/kem_glitch/` were read in full, and
every quote below is copied verbatim from the entry's `notes.md` (Provenance table or Verbatim
Highlights). No paraphrase appears inside a quote. Where we built something the source does not say —
SQLite, UUID5, RRF, the OKF projection, the hook — it is labelled **ours**, not his.

## Claims → source

| Claim in this skill | Source | Id | Timestamp / section | Verbatim quote | Vault note |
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
| Code finds the facts before the model is involved; the model never does the finding | Applying Knowledge Graphs (artefact 18) | artefact 18 | §02 The difference | "Done properly: code finds the facts before the model is involved and hands them over; the model never takes part in the finding." | `artefacts/18_applying_knowledge_graphs/notes.md` |
| The model never does the traversal; code queries the graph and the model reads the result | Applying Knowledge Graphs (artefact 18) | artefact 18 | §03 Getting started | "One rule at every tier: the model never does the traversal. Code queries the graph. The model reads the result." | `artefacts/18_applying_knowledge_graphs/notes.md` |
| The graph's limits are density, size, vagueness and ambiguity — not hop count | Applying Knowledge Graphs (artefact 18) | artefact 18 | §04 Limits | "The limit is never hops. Six hops is six edges. Density, size, vagueness and ambiguity are the real axes, and nothing dead-ends." | `artefacts/18_applying_knowledge_graphs/notes.md` |
| A hook fires before any model sees the question; code walks the graph up to three hops | AI Practitioner Summit | summit | 11:51 | "When I press Enter, a hook fires. That's a small piece of code that runs before any model sees the question" / "From there, code walks the graph up to three hops out. That took two milliseconds." | `2026-10-25_ai_practitioner_summit/notes.md` |
| No model is involved in finding the answer | AI Practitioner Summit | summit | 08:36 | "no model is involved in finding the answer. Code simply traverses the graph from the policy to the role it's approved by" | `2026-10-25_ai_practitioner_summit/notes.md` |
| Native memory architecture is a folder with six pieces; Open Knowledge Format is a named design source | AI Practitioner Summit | summit | 24:15 / 24:48 | "This is a native memory architecture set up properly. It is just a folder. There's no database and there's no special tools. It has six pieces, and every one is there to solve one of those six problems" | `2026-10-25_ai_practitioner_summit/notes.md` |
| A superseded note retrieved into context poisons and compounds; supersession keeps old facts from passing as current | Memory = Context Management | `DdME5hsNRju` | 01:12 | "Every time that happens, the model has the opportunity to find the wrong thing, like a superseded note, something that's out of date. It lands in the session, it stays there and it shapes every answer after that. That's called context poisoning. The worst part is that it compounds because every answer gets built on it." | `2026-09-12_memory_context_management_sessions_DdME5hsNRju/notes.md` |

## Ours, not his

These are engineering choices layered on top of the sources; none of them is claimed by Kem.

| Choice | Why it is not in the sources |
| :--- | :--- |
| SQLite with three tables (`entities`, `relations`, `aliases`) and a recursive CTE k-hop walk | The reels name no store, no query language and no latency figure |
| `uuid5(type:normalised_name)` entity IDs and an explicit alias table | The reels describe the duplicate problem ("Dave, David, Dave Smith"), not the fix's implementation |
| OKF v0.3 projection: `x-kem-graph.relations/aliases`, body links → `references`, reserved/dot/symlink skips, `deprecated`/unknown exclusion, `superseded_by` resolution, `stale_after` labels | OKF v0.3 defines concepts, links, provenance and lifecycle; it does not define this SQLite projection or `x-kem-graph` |
| Poison gate before insertion: deprecated/unknown status excluded and superseded edges redirected to the active concept | The sources say supersede stale facts; the exact OKF path resolution and graph projection are ours |
| Optional hybrid BM25 + `bge-small-en-v1.5` (384d) with reciprocal rank fusion and a cosine floor | The rant says "has to be hybrid"; the specific lexical/vector pair, K=60 and floor are ours. Exact-quote distillation from the archived skill was removed in this reimagining |
| Suppressing injection when zero facts match | Our harness rule: an empty recall line spends context and says nothing |
| The prompt hooks and the Antigravity recall adapter | Harness plumbing; the sources never discuss hooks |
| `graph/viz.py` self-contained HTML graph view | Rendering choice; the sources do not prescribe a viewer |

## Vault entries used

All under `/run/media/rodri/AI/creator-vault/kem_glitch/`:

| Vault entry | Id | Topic |
| :--- | :--- | :--- |
| `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am` | `DcTIPKyt7Am` | Upstream ontology, duplicate entities, why the system must be hybrid |
| `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs` | `DcEBQNPNPzs` | Modelling is the work; auto-linking and grep are not traversal |
| `2026-09-05_graph_engineering_and_loops_Dc6Edv7txCZ` | `Dc6Edv7txCZ` | Vocabulary discipline: graph engineering, knowledge graph, causal graph |
| `artefacts/18_applying_knowledge_graphs` | artefact 18 | Pull vs push, Tier 1 three-table build, `UserPromptSubmit` injection, limits and fixes |
| `2026-10-25_ai_practitioner_summit` | summit | Hook race, no model in traversal, six-piece folder naming Open Knowledge Format |
| `2026-09-12_memory_context_management_sessions_DdME5hsNRju` | `DdME5hsNRju` | Context poisoning from superseded notes; why old facts must not pass as current |

## Fork

This skill is a fork of [Glitch-Cat-Club/graph-memory-starter](https://github.com/Glitch-Cat-Club/graph-memory-starter)
at commit `496a6e9`, MIT, Copyright (c) 2026 Glitch Cat Club. The upstream licence text is
reproduced verbatim in `LICENSE` beside this file. The legacy extraction fixtures are kept under
`extraction/`; the old `corpus/`, `corpus-before/`, `digest/`, `distil*` and coarse-quantizer lab
were removed in the 2026-12-22 reimagining.

What is local to this skill:

| Addition | What it is |
| :--- | :--- |
| `graph/okf.py` | OKF v0.3 bundle scan, `x-kem-graph` extension, path resolution, poison gate, supersession redirect and stale metadata |
| `graph/viz.py` | Self-contained HTML graph viewer from `graph.db` |
| `graph_memory.py` | One CLI over both legs (`build-graph --okf|--extraction`, `recall`, `hook`, `index --okf|--corpus`, `search`, `rag-hook`, `viz`) |
| `hooks/agy_graph_memory_hook.py` | Antigravity PreInvocation/SessionStart recall-only adapter (no digest Stop hook) |
| `SOURCES.md` | This provenance file |
| `extraction/electronics-circuits.json` | One extra legacy extraction doc (upstream ships 8; the circuit-analysis graph is ours) |

Mapping: upstream `src/` is local `graph/` — `build_graph.py`, `recall.py`, `recall_hook.py` and
`schema.sql` keep their names, with `okf.py` and `viz.py` added; upstream `extract-prompt.md` and
`extraction/` stay as the legacy path. Graph model, legacy fixtures and RAG core: upstream. OKF
projection, poison gate, viz and harness adapters: ours.
