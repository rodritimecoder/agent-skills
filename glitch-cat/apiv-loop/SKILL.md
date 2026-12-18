---
name: apiv-loop
description: >
  Use for multi-step features, ports, or refactors when intent needs to be aligned before code:
  Align -> Plan -> Implement -> Verify in one loop, run in one session by default and escalated
  only when a limit is hit. Not for trivial one-file edits or quick questions.
compatibility: "Pure Markdown procedure plus optional stdlib Python validation engine (scripts/apiv_engine.py)."
---

# APIV Loop (`apiv-loop`)

**Align → Plan → Implement → Verify** in a loop. One gitignored plan file (`.apiv/<slug>.md`) holds all state; sessions are disposable. There is one loop, not three: start with the smallest execution shape that fits and escalate only when a limit is hit.

## Step map (D/P/H)

- [D] Validate the plan before execution, Clear, or fresh review: `python3 -B scripts/apiv_engine.py dag <plan> --json` and `run <plan> --dry-run --json`
- [P] Align: intent, references, runtime contracts, restate-back
- [P] Plan: one small plan file (Goal & done, Read first, Tasks, Checkpoints, Proof, Progress)
- [P] Implement / Verify: build, check, mutate, commit `Verified-by:`
- [H] Sign off Align (restate-back); approve escalations only

## Entry: Direct or APIV

- **Direct (no APIV):** one-file edit, trivial fix, quick question, no external runtime, no design choice — just do it; no plan file, no loop.
- **APIV:** multi-step work, an external runtime/CLI/API/UI boundary, or a design choice worth stating before code. Align is where most of the work happens (`references/align-and-plan.md`).

## Execution shape (default smallest; escalate only on a limit)

Start in **one session**, one plan, serial. Escalate only when the trigger fires; record the shape in `## Run shape`:

| Knob | Default | Escalate when |
| :--- | :--- | :--- |
| Session | one session, writes code directly | context will pass ~half or work spans sessions → **Clear + fresh lead** (lead writes no code) |
| Parallelism | serial (`0` subagents) | ≥ 2 genuinely independent substantial slices (disjoint files, pinned interfaces) → isolated subagents, one worktree each, up to `Parallelism`; never for `<~200-line` or single-file glue/docs |
| Enumeration | none | surface too large to inventory in one pass (many endpoints/files/cases) → complete inventory step before cutting tasks |
| Reviewer | none | non-computable taste/intent judgement needed → one fresh-context lens, rules read from `main`, token budget; code owns every computable claim |
| Plan review | self-check | before Clear or parallel build → one fresh-context plan review (serves goal, complete, safe, buildable first time, premises match disk) |

Every added seat pays fresh-context setup, briefing, and inspection cost. Do not stack knobs "just in case"; the simpler run is your control.

## Load only your active phase

| Phase | Read first | Do not load |
| :--- | :--- | :--- |
| **Align / Plan** | `references/align-and-plan.md`, `references/ambition.md`, `references/chunking.md`, `assets/plan-template.md` | `references/run-and-verify.md` |
| **Implement / Verify** (one-session after Plan, fresh lead, or resumed run) | `.apiv/<slug>.md`, `references/run-and-verify.md`, host guide in `../kem-mode/harnesses/` | `references/align-and-plan.md` |
| **Provenance** | `SOURCES.md` | — |

## Hard invariants

1. **Align before planning:** fix building / NOT building, concrete references, `Ambition` (or `N/A — <reason>`, `references/ambition.md`), and `Metric we will actually measure` and where it is read. Probe external runtime contracts from real source or a bounded ≤30 s probe (never `.d.ts`/docs alone); grill *what*/*why*/irreversible, spike reversible *how*. Exit only on your own-words restatement + explicit human sign-off.
2. **One plan file, no production code in Plan:** initialize `.apiv/<slug>.md` from `assets/plan-template.md`; keep it small (target 1–2 pages). Tasks own disjoint files with one `BAR` each; checkpoints are vertical slices (a single-step change gets one `Checkpoint 1`); a fresh lead must be able to run from the plan alone.
3. **Green before commit:** checks prove the claim and match its shape (E2E / property / differential; tag `real-runtime` vs `mocked`). Integrating with an external runtime/CLI/API/UI wires a bounded real-entry walking skeleton at Checkpoint 1 (`timeout -k`, full log on disk). Run 3–6 risk-weighted one-line breaking mutations on load-bearing invariants and external/holdout boundaries in throwaway snapshot copies (never mutate the canonical tree). Exercise the real entry point like a user before calling done. Every commit carries `Verified-by: <command|skill>`; never push `main` before the bounded real-entry smoke passes, then auto-publish on green.
4. **3-round repair cap:** fix a failing check at most 3 rounds (step up effort before anything else); still red → stop uncommitted, record failing output in `Progress`, escalate to the human.
5. **Off-intent goes back to Align, never patch:** when verified output misses intent or nudges append slop, keep the attempt as reference, reopen Align, and rebuild cleanly. Not every red gate is a misalignment: a first failure against a trusted check on already-written intent is a repair, not a re-align.
6. **Half-context handoff:** at ~50% context (or ~370K on a 1M window) after a checkpoint, write `Next checkpoint`, in-flight/ready tasks, `Metric`, and evidence into `Progress`, launch a fresh lead from the plan, and stop.
7. **Host mechanics are not doctrine:** isolation, dispatch, and new-session primitives live in `../kem-mode/harnesses/`; the loop names outcomes ("isolate", "fresh review", "hand off"), the harness guide names tools.

## Validation engine (optional, stdlib-only)

`python3 -B scripts/apiv_engine.py` is validation-only on all hosts; dispatch is the host primitive.

- `dag <plan>` — validate DAG, disjoint concurrent `FILES`, parseable checkpoint commands; warn on execution-shape mismatch (`one-session` + parallel tasks, or `fresh-lead` + strictly serial DAG).
- `chunk <plan>` — audit task size against budgets (`references/chunking.md`).
- `pack <plan> <task_id>` — build a task brief with exact `Read first` slices.
- `verify <plan> --cp <N>` — scope check, checkpoint check, bounded smoke, `/tmp` mutations.
- `run <plan> --dry-run` — JSON validation for the Part 7 gate; non-dry-run exits 2 (dispatch removed).

## Failure recovery

| Failure | Fix |
| :--- | :--- |
| Trivial task / no design choice | Don't enter the loop: take the Direct path. |
| Single-session work that fits context | Stay one session, serial; don't spawn subagents or hand off. |
| Straight port or strictly serial slices | One session; keep a single serial checkpoint unless real parallel slices exist. |
| Restatement echoes the prompt or feels vague | Name explicit NOT-building exclusions or write a short announcement in the user's voice and confirm it. |
| Mocked tests pass while real runtime breaks late | Read runtime source / probe in Align (`Read first`); CP1 bounded real-entry smoke. |
| Slices serialize on imports | Pin interfaces in `Read first`, merge into one slice, or stay one-session. |
| Metric or stop budget blown | Stop before committing; trim, distil, or reopen Align. |
| Nudge-slop ("square-box pathology") | Keep the mess as reference, reopen Align, rebuild cleanly. |
| Sub-agent claims pass, disk diff drifts or test weakened | Reject from the disk diff, restore the test, return the exact mismatch. |
| Check still red after 3 rounds | Stop uncommitted; record failing output in `Progress`; escalate to the human. |
| Large surface (many files/cases) | Add the enumeration step before cutting tasks. |
