---
name: kem-mode
description: "Kem operating front door, principles, triggers (/kem-mode)."
---

# Kem Mode (`kem-mode`)

Kem's Law: **a skill is instructions the model may follow; a hook is code that ALWAYS runs.**
His Second Law: **code decides wherever it can; a model should only judge when it's absolutely necessary.**

This skill folds `kem-thought` into Kem's active operating mode: the 44 steering principles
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
- [P] Repo health and six-tier audit — delegate repo routing/README/hook/comment-baseline checks to `repo-doctor`, and 6-tier `SKILL.md` audit/apply/state to `kem-skill-fix`
- [P] Map and tag each skill's steps (draft the mapping)
- [H] Operator sign-off on plan and principle choices

Utilities: `scripts/build_index.py` (principles INDEX); `scripts/skill_usage.py` (activation counts).

### Fix-your-harness pipeline (`skill_fix.py`)

Six-tier audit from Kem's Dec 9 reel `DguyuIaA-hN`: 1B tag/scriptify · 1A trace · 2B verify-for-real · 2A fresh judge · 3B prune · 3A hooks. Details: `references/fix-your-harness.md`. Executable procedure: `kem-skill-fix` (`../kem-skill-fix/SKILL.md`); run `python3 ../kem-skill-fix/scripts/skill_fix.py audit <SKILL.md>`. Repo-level routing/README/hook doctor: `repo-doctor` (`../repo-doctor/SKILL.md`).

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
| Multi-slice feature or refactor needing alignment and a plan file | `kem-apiv-loop` | Align -> Plan -> Implement -> Verify in one loop: one `.apiv/<slug>.md` plan, parallel disjoint slices by default (serial only for dependencies/shared files), fresh lead at context limits, enumeration pass, mutation proof, 3-round fix cap |
| Speeding up slow scripts, skills, or older-model builds | `kem-mrsi-loop` | Measure -> Rank -> Split -> Improve: locked serial timing, `kem-observe` JSON ingest, ranked bottleneck table, parallel disjoint fixes via `kem-apiv-loop`, monotonic keep/discard gate |
| Proving UI, browser, layout, or user-flow changes | `verification` | Hands-and-eyes Playwright/CDP checks, pixel diffs, console/network audit, PASS/FAIL artefact |
| Refusing destructive shell commands, protecting sensitive files, or gating diffs | `guard-hooks` | Pre-execution shell safety checks, file locks (`STATE.md`, `.env`), and `check-comments` diff gate |
| Local Langfuse v4 tracing for OpenCode, Pi, and Antigravity turns | `kem-observe` | Starting, checking, proving, or disabling local Langfuse observability |
| Stripping code comments, excuse-comments, or comments coming back after cleanup | `kem-no-comments` | Fresh read-only comment reviewer, Matt's four-category sort, constraint encodings, lint + census-baseline ratchet |
| Auditing or patching a `SKILL.md` across the 6 tiers | `kem-skill-fix` | Six-tier audit (tag/scriptify, trace, verify, fresh judge, prune, hooks), decided `apply`, `.skill-fix-state.json` ledger |
| Checking repo routing, README drift, hooks, or comment baselines | `repo-doctor` | ICM routing/README/bundle audit, dry-run `apply`, calls `kem-skill-fix` over subprocess |
| Opt-in OKF ontology graph recall (when folders+FTS aren't enough) | `kem-graph-memory` | Deterministic SQLite k-hop graph + stale/poison gates + optional RAG (C-tier) |
| Mutation testing a module to prove its tests can fail | `scripts/mutate.py` | Break code on purpose and exit 1 on any surviving mutant |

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
