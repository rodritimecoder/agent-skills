---
name: kem-mode
description: >
  Kem's operating front door, 37 steering principles, Kem-skill trigger table, hooks, and /kem-mode
  contract. Use this skill when the operator invokes /kem-mode, says "use kem mode", "what would
  kem do", or names a principle; or when a task needs deterministic step ownership, citation and
  usage gates, hook dispatch, or a negative control before claiming done.
---

# Kem Mode (`kem-mode`)

Kem's Law: **a skill is instructions the model may follow; a hook is code that ALWAYS runs.**
His Second Law: **code decides wherever it can; a model should only judge when it's absolutely necessary.**

This skill folds `kem-thought` into Kem's active operating mode: the 37 steering principles
(all quotes and sources in `SOURCES.md`), the trigger table across the active `glitch-cat/`
suite, the `/kem-mode` contract, deterministic citation/usage gates, and OpenCode + Antigravity
hooks (with `references/voice.md` for prose style).

## Front door: `/kem-mode`

Mount this skill; follow the contract below every task.

### The operating contract

Run these six moves before touching anything:

1. **Name the job and the actor.** Only three actors do work: you, the agent, and code. For
   each part of the task, say which one owns it. `principles/code-decides.md`
2. **Tag the steps.** Deterministic, probabilistic, or human-in-the-loop. Per step.
   `principles/tag-every-step.md` Gate: `scripts/tag_steps.py check <SKILL.md>`
   (`suggest` lists untagged candidates). It proves tags + [D] resolution, not assignment correctness.
3. **Decide what good looks like.** Write the test jobs before the build, awkward ones
   included. `principles/define-done-first.md`
4. **Fix the harness first.** Routes, roots, gates and the stop condition are code, written
   before the first agent runs. `principles/start-with-a-workflow.md`. Check `harnesses/`
   (`t3-code.md`, `gemini-antigravity.md`, `opencode.md`, `claude-code.md`, `pi-boxxy.md`)
   to hook into your host runtime without friction.
5. **State the done-check.** What proves this works, what artifact proves it, and what the
   control is. `principles/measure-then-claim.md`
6. **Cite the principle.** Every plan and every final report that leaned on a principle carries
   the citation `principle: <slug> — changed: <decision>` — in the artifact, never as a code
   comment. Code carries it in the commit message: `scripts/mode_cite.py` gates artifacts, and
   the pre-commit comment gate rejects narrative comments. `principles/cite-what-you-claim.md`.
   Check it before hand-over:
   `python3 scripts/mode_cite.py check <artifact>` (default `--require 1`, so an artifact with
   no citation fails).

### Step map (D/P/H)

- [D] Citation gate — `scripts/mode_cite.py`
- [D] Step-tag gate — `scripts/tag_steps.py`
- [P] Six-tier audit — delegate to the `kem-skill-fix` skill (audit/apply/state CLI; see Fix-your-harness pipeline below)
- [P] Map and tag each skill's steps (draft the mapping)
- [H] Operator sign-off on plan and principle choices

Utilities: `scripts/build_index.py` (principles INDEX); `scripts/skill_usage.py` (activation counts).

### Fix-your-harness pipeline (`skill_fix.py`)

Six-tier audit from Kem's Dec 9 reel `DguyuIaA-hN`: 1B tag/scriptify · 1A trace · 2B verify-for-real · 2A fresh judge · 3B prune · 3A hooks. Details: `references/fix-your-harness.md`. Executable procedure: the `kem-skill-fix` skill (`../kem-skill-fix/SKILL.md`) — audit/apply/state CLI, promoted out of `scripts/`; run `python3 ../kem-skill-fix/scripts/skill_fix.py audit <SKILL.md>`.

### Steering by name

The operator can steer by principle name mid-session. Load that file and obey it literally.

> "use code decides wherever it can"
> "the poison sits upstream — find the first broken step"
> "measure, then claim — run the control first"

Names are the slugs in `principles/`. Load by slug, e.g. `principles/the-poison-sits-upstream.md`.

### Kem skills — trigger table

Load only the matching operational skill on demand when a trigger fires — read its `SKILL.md`
with the native read tool at `~/src/my-agent-skills/glitch-cat/<name>/SKILL.md` — or name the
skill/principle in the prompt so `kem-mode`'s hook injects it JIT:

| Trigger / task shape | Skill | Use for |
| :--- | :--- | :--- |
| Multi-slice feature or refactor needing alignment and a plan file | `apiv-loop` | Align -> Plan -> Implement -> Verify in one loop: one `.apiv/<slug>.md` plan, one session by default, escalate only on limits (fresh lead, parallel slices, enumeration), mutation proof, 3-round fix cap |
| Proving UI, browser, layout, or user-flow changes | `verification` | Hands-and-eyes Playwright/CDP checks, pixel diffs, console/network audit, PASS/FAIL artefact |
| Refusing destructive shell commands, protecting sensitive files, or gating diffs | `guard-hooks` | Pre-execution shell safety checks, file locks (`STATE.md`, `.env`), and `check-comments` diff gate |
| Partitioning slow pytest suites | `parallel-test-lane` | Splitting sequential-isolated vs independent parallel worker lanes |
| Preserving verbatim session state across long runs or compaction | `state-compactor` | `.agent_state.json` + `STATE.md` fact-parity ledgers and `cgate` AST slicing |
| Deterministic SQLite k-hop knowledge graph and hybrid RAG | `kem-graph-memory` | `<2ms` k-hop graph traversal, entity deduplication, and BM25 + vector RRF search |
| Standing cross-session user or project memory | `memory` | "Remember this", "what did we decide last time", note recall, and wiki defrag |
| Local Langfuse v4 tracing for OpenCode and T3 OpenCode turns | `kem-observe` | Starting, checking, proving, or disabling local OpenCode Langfuse observability |
| Producing a simple HTML page or any design work in the Glitch Console house look | `design-tokens` | House-look tokens in `tokens.css` plus a stdlib-only renderer; you bring content, the folder brings design |
| Checking a finished reply for filler patterns / advisory output quality | `output-meter` | Advisory, never-blocking filler-invariant score fed forward; opt-in marker, default off |
| A repeated or near-identical query hitting the same RAG path | `semantic-cache` | Sub-10ms cosine-similarity cache bypass with a small-model judge gating every hit |
| Stripping code comments, excuse-comments, or comments coming back after cleanup | `kem-no-comments` | Fresh read-only comment reviewer, Matt's four-category sort, constraint encodings, lint + census-baseline ratchet |

### Principle routing & catalogue

If the task touches any bucket below (beyond the six spine principles named in Moves 1–6),
**run this first — never guess a slug and never skip the load:**

```
read ~/src/my-agent-skills/glitch-cat/kem-mode/references/routing.md
```

Slug index, if you need one directly:
`read ~/src/my-agent-skills/glitch-cat/kem-mode/principles/INDEX.md`.

- **The law:** code vs model ownership, scripts over agents, framework mystique
- **Harness & gates:** new skills, routes, hooks, step-up, re-align, incident rules
- **Parallelism & state:** worktrees, fresh judges, file ownership, tiny jobs, swarms, workflows
- **Context & memory:** budgets, RAG/schemas, poisoning, upstream bugs, file handoffs
- **Evidence:** test-first, prototyping, hands-and-eyes, controls, holdouts, mutations, evals, citations, invariants, oracles, verified commits
- **Craft & coordination:** provenance labels, foundations over hype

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
