# Align & Plan (Session 1 Only)

Load during **Align** and **Plan**. Do not write production code, do not dispatch builders, and do not load `references/run-and-verify.md` until execution.

---

## Phase 1 — Align

Most of the work happens here before a single line of production code exists.

1. **Intent, references, honest ambition & metric:** Agree with the user what we are building and what we are NOT building, with concrete references (older project, open-source exemplar, docs, repo conventions). Write `Ambition` — a 10× target only for open-design problems with an existing verifier + benchmark (`references/ambition.md`), otherwise `N/A — <reason>` — and `Metric we will actually measure` with where it is read.
2. **Entry check:** if the task is a one-file/trivial change with no external runtime and no design choice, exit to **Direct** (no plan file, no loop). Otherwise continue.
3. **Runtime contracts & reversible *how*:** before planning code that touches an external runtime, host harness, event loop, CLI, or third-party API, read the actual runtime implementation source (`file:line`) or run a bounded ≤30 s probe against the real runtime. Never infer lifecycle from `.d.ts`, docs summaries, or memory alone. Fire the probe as a background task while grilling *what*/*why*; keep grilling *what*/*why* and irreversible changes (migrations, deletions, public contracts) with the user. Prove reversible *how* choices with a throwaway spike and discard the spike code after recording findings.
4. **Execution shape:** start from the defaults — one session, serial (`Parallelism: 0`), no enumeration, no reviewer — and record only escalations a real limit triggers (table in `SKILL.md`). A fresh-context plan review is required before Clear or a parallel build; not for a small one-session plan.
5. **Restate-back gate (exit Align):** restate the user's goals, the problem being solved, and the expected outcome in your own words — never parrot the prompt back. If it still feels slippery, write a short one-paragraph announcement in the user's voice and confirm. The user explicitly signs off before Phase 2 starts.
   - *Check:* scope exclusions, references, `Ambition` (or `N/A — <reason>`), `Metric` + source, runtime contracts, execution shape, and signed restatement are written into `.apiv/<slug>.md`.

---

## Phase 2 — Plan (same session, one file `.apiv/<slug>.md`)

Initialize `.apiv/<slug>.md` from `assets/plan-template.md`. Keep it small — target 1–2 pages; if the plan needs more, the scoping or chunking is wrong. Leave `## Progress` with only `Next checkpoint: Checkpoint 1`. For a fresh-lead plan, this file is the **only state** that survives Clear — anything not written into it is gone.

### Run shape (write into `## Run shape`)

- **Execution:** `one-session` (default; the session writes code directly) | `fresh-lead` (Clear + fresh lead writes no code) — and why (fresh-lead only when scope will exceed ~half a context or work spans sessions).
- **Parallelism:** `0` (default, serial) | `n` (isolated subagents; only when ≥ 2 substantial disjoint slices exist, each above the anti-tax floor).
- **Enumeration:** `none` (default) | `yes` — complete the surface inventory before cutting tasks.
- **Reviewer:** `none` (default) | `<fresh context | taste-only lens: <one kind of problem> | token budget: <n>>` — judges only non-computable questions against rules read from `main`, never the builder; if it gates a commit, name its seeded-defect calibration run.
- **Stop budget:** `<wall-clock ceiling>` + `<total token ceiling>` — stop before committing if hit; trim or reopen Align.
- **Escalate if:** `<explicit trigger>` (e.g. 3 red repair rounds, Metric blown, shared-state collision).

### Part 1 · Goal and done

1. Write the agreed goal as a user story and list concrete, falsifiable acceptance criteria.
2. If anything is unclear, ask the user **before** writing tasks.
   - *Check:* every acceptance criterion is falsifiable (never vague prose like "works cleanly").

### Part 2 · Read first & Research

1. Read the code, docs, and patterns this work touches before planning tasks. For each target you will change, establish what it is used for and what depends on it (ask if you cannot establish it). For a parallel build, read-only scouts may fan out one area each returning `file:line` pointers; keep load-bearing premise verification in Part 7.
2. When touching external libraries, APIs, host runtimes, or fast-moving tools, research latest upstream docs, best practices, actual runtime source, and known gotchas before writing a word — never trust stale notes, `.d.ts` declarations alone, or memory.
3. Write into `## 2. Read first`:
   - files the builder must read first (**file + line numbers + why**);
   - docs / specs with **exact section + version + why**;
   - **Gotchas & verified runtime contracts** (version + source `file:line` or probe output);
   - **Pinned shared interfaces** (exact types/signatures so parallel tasks do not serialize on imports) and dependency map.
   - *Check:* every external runtime/API boundary touched has a verified runtime contract and someone new can build from `.apiv/<slug>.md` alone.

### Part 3 · Tasks

1. Split the work into tasks **by file**, using pinned interfaces so tasks across all checkpoints can run concurrently when the plan escalates to parallel. Each task owns its files; no two concurrently runnable tasks (no `depends_on` path between them) share a file.
2. **Anti-tax rule:** never spawn a subagent for `<~200-line` or single-file glue, trivial wrappers, docs, or a single `README` edit. If fewer than 2 substantial parallel tasks remain, keep the plan serial one-session rather than fanning out. Size every chunk per `references/chunking.md`; run `scripts/apiv_engine.py chunk <plan>` in Plan before a parallel build.
3. For each task write:
   - owned `FILES` (exact paths, one line, comma-separated; no overlap between concurrently runnable tasks);
   - what to change (`TASK`), existing code to copy (`COPY FROM`), known pitfalls;
   - the command that proves it (`BAR`);
   - `depends_on: []` by default; add a dependency edge only for (a) **same file**, (b) **local `BAR` needs another task's implementation** (not just pinned interfaces), or (c) **unproven external runtime contract** (`depends_on: [CP1-smoke]` — only tasks that would be discarded if CP1's smoke fails).
   - *Check:* no two concurrently runnable tasks share a file, every dependency edge cites one of the 3 reasons, and any parallel plan has genuine parallelism.

### Part 4 · Checkpoints

1. Group tasks into checkpoints as **vertical slices**: each delivers one end-to-end, demonstrable capability (not a horizontal layer), names the check that proves it, and — when executing in parallel — **pre-writes its verify fan-out as exact commands** in `## 6. Proof` (checkpoint check, CP1 smoke, holdout, named mutations, Metric reading). The lead executes those verbatim instead of inventing probes live. If the change is a single step, use one `Checkpoint 1` (do not omit checkpoints — the engine gate requires a parseable Check command).
2. **Reality first:** whenever touching an external runtime, CLI, API, or UI, **Checkpoint 1 wires and runs a bounded real-entry walking skeleton** before CP2+.
3. **Ordered commits:** for a parallel build, tasks run as a DAG ready-queue (unblocked `depends_on: []` tasks across checkpoints launch at `t = 0` up to `Parallelism`, slots refill on single-task completion). Checkpoints are ordered commit milestones: when every task in CP *k* is `ready-to-merge` and *k−1* is committed, integrate *k* onto `HEAD`, run its check, mutations, optional reviewer, and `Metric` reading concurrently, commit *k* locally on a working branch with `Verified-by: <command or skill>` in checkpoint order (never push `main` before the bounded real-entry smoke passes), log one `Progress` row, and unlock dependents.
   - *Check:* CP1 includes a bounded real-entry smoke when touching a runtime/CLI/UI; every checkpoint is a standalone deliverable with a named check and a Metric reading.

### Part 5 · How to run it (write into the plan)

Copy these short execution rules into `## 5. How to run it`:
- Read the whole plan before starting; follow `## Run shape` (one-session writes code directly; fresh-lead/parallel runs as the no-code lead).
- Only fan out isolated subagents when the plan has ≥ 2 substantial parallel slices (up to `Parallelism`); start builders on the orchestrator model and step up only on failed `BAR`.
- Strict 4+1 brief: `TASK / FILES / BAR / REPORT / SIGNED`, plus the no-git rule (exception: native harness worktrees may make one local handoff commit; never push or merge).
- Lead alone inspects actual files on disk as each task finishes, integrates checkpoint *k* once all its tasks are `ready-to-merge` and *k−1* is committed, runs the pre-written verify fan-out concurrently (check, optional reviewer, risk-weighted mutations in throwaway snapshots, Metric), and commits locally in checkpoint order with `Verified-by:`. A live probe that finds a defect is encoded into the plan's holdout/tests before repair dispatch.
- Stop before committing if a checkpoint blows past `Metric` or `Stop budget`; cancel in-flight work only if the checkpoint reopens Align.
- At ~50% context after any checkpoint, write `Next checkpoint`, in-flight/ready tasks, Metric, and evidence into `Progress`; auto-launch a fresh lead pointed at `.apiv/<slug>.md` and stop.

### Part 6 · Proof (write into the plan)

1. For each acceptance criterion, tag its proof level (`real-runtime` vs `mocked`) and test shape: **E2E** (driven like a real user; `verification` hands-and-eyes for UI), **Property** (invariants over generated inputs), **Differential** (rewrite/migration checked against the old system). Require at least one `real-runtime` or `differential` check in Checkpoint 1 for any integration or rewrite.
2. **Risk-weighted mutations:** name exact one-line breaking mutations for the **3–6 load-bearing invariants and external/holdout boundaries** (things that fail silently), never every trivial getter. Run each in its **own throwaway copy snapshotted from the integrated tree** (never bare `HEAD`, which misses uncommitted edits), confirm red, delete the copy. If a probe must run in place, undo with the **exact reverse edit** and verify byte-identical restore (never `git checkout` or file resets).
3. List whole-build checks across all five levels: **lint**, **unit**, **integration** (run as one concurrent batch), **manual / E2E walkthrough** at the real entry point, and **extra tours / negative controls** — runnable command or `N/A — <reason>` (lint/unit/integration are never `N/A` when the repo has them).
4. **Reviewer (optional):** only for non-computable taste/intent/spec-drift judgment with one lens and a token budget. If its `PASS` gates a commit, run one seeded-defect control in a throwaway snapshot and record caught/missed; an uncalibrated reviewer `PASS` is advisory and never substitutes for a red code check.
5. State the **3-round mechanical fix cap** per failing check per checkpoint (still red → stop uncommitted and escalate) and the **final real-entry-point user walkthrough** before calling done.

### Part 7 · Fresh-context plan review, then Clear only when escalating

1. **Engine gate before execution, review, or Clear:** run `python3 -B scripts/apiv_engine.py dag <plan> --json` (must be valid) and `python3 -B scripts/apiv_engine.py run <plan> --dry-run --json` (checkpoint `check_cmds` equal §4 commands). Fix until `dag` is valid and dry-run matches; never send an invalid plan to review.
2. **Fresh-context plan review — required before Clear or a parallel build:** pass `.apiv/<slug>.md` alone (no Session 1 chat, no rationale) to one fresh-context sub-agent, permitting read-only inspection of the specific repo/runtime files cited in `## 2. Read first`. Ask for findings only on:
   1. Does the plan serve the goal?
   2. Is it complete?
   3. Is it safe?
   4. Can it be built first time (with genuine parallelism, no fake fan-out)?
   5. **Premise check:** do the top 2–3 load-bearing external runtime/API assumptions in `## 2. Read first` match actual source or probe output on disk?
   Write every finding into `## 7. Plan review findings` and fix the affected plan parts — never leave findings only in chat.
3. **Execute or hand off:**
   - `Execution: one-session`: load `references/run-and-verify.md` and execute directly in this session after the engine gate (plus plan review if it was required). No Clear, no lead handoff.
   - `Execution: fresh-lead`: save `.apiv/<slug>.md` with `Status: PLAN_REVIEWED`, then **auto-hand off** by launching a fresh lead pointed at `.apiv/<slug>.md` with the host's new-session primitive (`references/run-and-verify.md` → *Handoff*; reading that section is allowed here), and **STOP**. Never write production code or dispatch builders in the planning session. Only when the host has no new-session primitive, print the handoff prompt for the user.
