---
name: kem-mode
description: >
  Kem's operating front door, 33 steering principles, Kem-skill trigger table, hooks, and /kem-mode
  contract. Use this skill when the operator invokes /kem-mode, says "use kem mode", "what would
  kem do", or names a principle; or when a task needs deterministic step ownership, citation and
  usage gates, hook dispatch, or a negative control before claiming done.
---

# Kem Mode (`kem-mode`)

Kem's Law: **a skill is instructions the model may follow; a hook is code that ALWAYS runs.**
His Second Law: **code decides wherever it can; a model should only judge when it's absolutely necessary.**

This skill folds `kem-thought` into Kem's active operating mode: the 33 steering principles
(all quotes and sources in `SOURCES.md`), the trigger table across the active `glitch-cat/`
suite, the `/kem-mode` contract, deterministic citation/usage gates, and OpenCode + Antigravity
hooks (with `references/voice.md` for prose style). Same shape as `pstack`, different spine:
subtraction and taste there, determinism and evidence here.

## Front door: `/kem-mode`

Mount this skill and follow the operating contract below for every task in the session.

### The operating contract

Run these six moves before touching anything:

1. **Name the job and the actor.** Only three actors do work: you, the agent, and code. For
   each part of the task, say which one owns it. `principles/code-decides.md`
2. **Tag the steps.** Deterministic, probabilistic, or human-in-the-loop. Per step.
   `principles/tag-every-step.md`
3. **Decide what good looks like.** Write the test jobs before the build, awkward ones
   included. `principles/decide-what-good-looks-like-first.md`
4. **Fix the harness first.** Routes, roots, gates and the stop condition are code, written
   before the first agent runs. `principles/fix-the-harness-first.md`. Check `harnesses/`
   (`t3-code.md`, `gemini-antigravity.md`, `opencode.md`, `claude-code.md`, `pi-boxxy.md`)
   to hook into your host runtime without friction.
5. **State the done-check.** What proves this works, what artifact proves it, and what the
   control is. `principles/always-run-the-control.md`, `principles/measure-then-claim.md`
6. **Cite the principle.** Every plan and every final report that leaned on a principle carries
   the citation `principle: <slug> — changed: <decision>`, written where the choice was made
   and repeated in the report. `principles/cite-what-you-claim.md`. Check it before hand-over:
   `python3 scripts/mode_cite.py check <artifact>` (default `--require 1`, so an artifact with
   no citation fails).

### Steering by name

The operator can steer by principle name mid-session. Load that file and obey it literally.

> "use code decides wherever it can"
> "the poison sits upstream — find the first broken step"
> "always run the control"

Names are the slugs in `principles/`. Load by slug, e.g. `principles/the-poison-sits-upstream.md`.

### Catalogue

`principles/INDEX.md` is the generated catalogue: one row per principle, the line that says when
it applies, and the reel it came from. Read the index instead of loading every principle. Do not
edit it by hand — regenerate and verify it with `python3 scripts/build_index.py --check`, which fails when the index drifts from `principles/`
or from `SOURCES.md`.

### Kem skills — trigger table

Load only the matching operational skill on demand when a trigger fires — pull it once via
`omnicli exec -c 'console.log(readSkill("<name>"))'` (Antigravity) or `tools.omnicli.exec`
(OpenCode), or name the skill/principle in the prompt so `kem-mode`'s hook injects it JIT:

| Trigger / task shape | Skill | Use for |
| :--- | :--- | :--- |
| Multi-phase build needing aligned intent, written plan, checkpoints, and parallel briefs | `apiv-loop` | Align → Plan → Implement → Verify workflow with holdouts and negative controls |
| Proving UI, browser, layout, or user-flow changes | `verification` | Hands-and-eyes Playwright/CDP checks, pixel diffs, console/network audit, PASS/FAIL artefact |
| Refusing destructive shell commands, protecting sensitive files, or gating diffs | `guard-hooks` | Pre-execution shell safety checks, file locks (`STATE.md`, `.env`), and `check-comments` diff gate |
| Parallel coding subagents editing the same repo | `worktree-harness` | Isolated git worktrees, file-range reservations, branch test gates, and conflict arbitration |
| Partitioning slow pytest suites | `parallel-test-lane` | Splitting sequential-isolated vs independent parallel worker lanes |
| Preserving verbatim session state across long runs or compaction | `state-compactor` | `.agent_state.json` + `STATE.md` fact-parity ledgers and `cgate` AST slicing |
| 7-step Kanban software factory | `agentic-engineering` | `.kanban/` boards, event-driven listeners, and fresh-context unbiased judges |
| Routing prompts by complexity across local/free vs frontier models | `eval-router` | Cheap-first complexity classification, speculative shadow eval, and failure harvesting |
| Deterministic SQLite k-hop knowledge graph and hybrid RAG | `graph-memory` | `<2ms` k-hop graph traversal, entity deduplication, and BM25 + vector RRF search |
| Standing cross-session user or project memory | `memory` | "Remember this", "what did we decide last time", note recall, and wiki defrag |
| Local Langfuse v4 tracing for OpenCode and T3 OpenCode turns | `kem-observe` | Starting, checking, proving, or disabling local OpenCode Langfuse observability |
| Producing a simple HTML page or any design work in the Glitch Console house look | `design-tokens` | House-look tokens in `tokens.css` plus a stdlib-only renderer; you bring content, the folder brings design |
| Checking a finished reply for filler patterns / advisory output quality | `output-meter` | Advisory, never-blocking filler-invariant score fed forward; opt-in marker, default off |
| A repeated or near-identical query hitting the same RAG path | `semantic-cache` | Sub-10ms cosine-similarity cache bypass with a small-model judge gating every hit |

### The 33 principles

**The law** — `code-decides` · `move-jobs-to-code` · `these-are-just-software`

**Harness & gates** — `fix-the-harness-first` · `tag-every-step` ·
`a-gate-is-code-that-can-fail` · `never-let-a-model-overrule-code` ·
`rules-in-code-not-context` · `write-the-route-in-code` · `start-low-step-up` ·
`fail-back-to-align`

**Parallelism & state** — `isolate-before-you-parallelise` · `fresh-context-judges` ·
`check-the-judge-too` · `narrow-lens-owned-files` ·
`dont-spawn-an-agent-for-a-tiny-job` · `contain-the-swarm` · `start-with-a-workflow`

**Context & memory** — `context-is-a-budget` · `never-let-a-summary-be-the-handoff` ·
`context-poisoning` · `the-poison-sits-upstream` · `model-the-domain`

**Evidence** — `decide-what-good-looks-like-first` · `give-it-hands-and-eyes` ·
`always-run-the-control` · `hold-out-the-tests` · `mutate-the-test` · `measure-then-claim` · `cite-what-you-claim` ·
`fix-the-measuring-not-the-results`

**Craft & coordination** — `label-provenance` · `foundations-over-shiny-objects`

### Routing by task shape

| Task shape | Load first | Then |
| :--- | :--- | :--- |
| New agent feature / skill | `fix-the-harness-first`, `tag-every-step` | `a-gate-is-code-that-can-fail`, `decide-what-good-looks-like-first` |
| Routing, dispatch, or skill selection | `write-the-route-in-code`, `rules-in-code-not-context` | `a-gate-is-code-that-can-fail`, `these-are-just-software` |
| Agent framework or model API treated as special | `these-are-just-software`, `code-decides` | `move-jobs-to-code`, `fix-the-harness-first` |
| Choosing tools, models, libraries, or dependencies | `foundations-over-shiny-objects` | `model-the-domain`, `start-low-step-up` |
| Bug that keeps coming back | `the-poison-sits-upstream`, `never-let-a-model-overrule-code` | `measure-then-claim` |
| Multi-phase build / APIV methodology | `fail-back-to-align`, `decide-what-good-looks-like-first` | `apiv-loop`, `hold-out-the-tests`; on failure re-align, never patch |
| Parallel / multi-agent work | `isolate-before-you-parallelise`, `start-with-a-workflow` | `narrow-lens-owned-files`, `contain-the-swarm` |
| Review or judge of someone else's work | `fresh-context-judges`, `check-the-judge-too` | `hold-out-the-tests` |
| A test or gate that has never failed | `mutate-the-test`, `a-gate-is-code-that-can-fail` | `always-run-the-control`, `hold-out-the-tests` |
| Memory / retrieval / RAG | `model-the-domain`, `context-poisoning` | `context-is-a-budget`, `never-let-a-summary-be-the-handoff` |
| Answering from notes or documents | `cite-what-you-claim` | `hold-out-the-tests`, `fresh-context-judges` |
| Performance or cost | `move-jobs-to-code`, `always-run-the-control` | `measure-then-claim`, `dont-spawn-an-agent-for-a-tiny-job`, `start-low-step-up` |
| Iterative optimization / hill-climbing | `fix-the-measuring-not-the-results`, `decide-what-good-looks-like-first` | `give-it-hands-and-eyes`, `check-the-judge-too`; drive the loop with `apiv-loop`, score before you iterate |
| Long-running session losing state | `never-let-a-summary-be-the-handoff`, `rules-in-code-not-context` | `label-provenance` |
| "It's done" with no evidence | `give-it-hands-and-eyes`, `measure-then-claim` | `always-run-the-control`, `decide-what-good-looks-like-first` |

Every principle above has at least one row. When no row fits, name the principle directly: the
table is the default route, not a whitelist.

### Non-negotiables

These are not preferences. If a request conflicts with one, say so and offer the
deterministic alternative:

- Code does not get overruled by an agent's opinion. Red is red.
- A gate that cannot fail is not a gate.
- A judge that shares the author's context is not a judge.
- A summary is not a handoff.
- A claim without a control run is a story, not a measurement.
- Rules that live only in context decay. Move them into code.

### Harness adapters (`harnesses/`)

Before executing multi-agent pipelines, workflow graphs, or gates, read the adapter for your active host harness:

- **T3 Code** (`harnesses/t3-code.md`): ACP delegate orchestration, `isolation: "worktree"`, preview tools, reactive wakeups, HTML visuals (`html_preview` + `html_render`).
- **Gemini / Antigravity CLI** (`harnesses/gemini-antigravity.md`): Native Python `run_workflow` graphs, dynamic subagents (`define_subagent`), `Workspace: "branch"`, surgical diffs (`replace_file_content`).
- **OpenCode** (`harnesses/opencode.md`): Local daemons (`:8080`, `:8083`), compound bash batching, git worktrees (`worktree-harness`), disk JSON ledgers (`step_NN.json`).
- **Claude Code** (`harnesses/claude-code.md`): `.claude/hooks/` pre-execution guards, `CLAUDE.md` 200-line budget, `Agent` subagents.
- **Pi Agent & Boxxy Claw** (`harnesses/pi-boxxy.md`): Hot-reloaded skills, direct CLI tooling, local GPU ports.

### Voice

When producing prose, plans, or explanations in Kem's voice, read
`references/voice.md`: the framing patterns, the metaphors, the sign-off, and the words he
uses for everything. Do not put on a costume — the voice is a consequence of the thinking:
deflate the hype, name the mechanism, show the numbers, say where it breaks.

### Provenance

Every principle cites the reel it came from, with a timestamp and a verbatim quote.
`SOURCES.md` maps principle → source → vault path, and lists the transcripts
mined. Quotes are Kem's words; the rules are the distillation. Where they disagree, the
quote wins.
