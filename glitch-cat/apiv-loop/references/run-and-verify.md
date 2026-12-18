# Run & Verify

Load in the session that executes the plan (default one session; fresh lead only when `## Run shape` escalated). Fresh lead: read the **entire** `.apiv/<slug>.md` first and join at `Next checkpoint`. Do not load `references/align-and-plan.md` here.

---

## Step 1 — Entry

1. Read the whole plan before doing anything else.
2. Confirm `## Run shape` (`Execution`, `Parallelism`, `Enumeration`, `Reviewer`, `Stop budget`, `Escalate if`), the pre-written fan-out commands in `## 6. Proof` (when parallel), `Metric we will actually measure`, `Next checkpoint`, and any in-flight/ready-to-merge tasks in `## Progress`.
3. Do not re-plan, re-align, or ask for the cleared Session 1 chat — everything needed is in the plan. Execute pre-written fan-out verbatim; a live probe that finds a real defect is encoded into the plan's holdout/tests before repair dispatch.

---

## Step 2 — Implement

- **One-session default:** cut/use a working branch, then write the code directly, task by task. Do not spawn subagents, do not hand off, do not wait for review seats the plan did not escalate.
- **Fresh lead / parallel:** the lead writes no production code. Dispatch every `depends_on: []` task across all checkpoints at `t = 0` up to `Parallelism` via the host's isolation primitive, one isolated sub-agent per task, and refill on single-task completion. Host bindings (isolation tool, worktree rule, reactive wake) live in `../kem-mode/harnesses/` — follow the active harness guide; never put host tool names in a portable plan.
- **Git in a child:** builders run no git at all unless the harness guide grants one local handoff commit in a native worktree — never push or merge.

- **Anti-tax check before dispatch:** never spawn a subagent for `<~200-line` or single-file glue, trivial wrappers, docs, or a single `README` edit — merge those into a neighboring task. If fewer than 2 substantial parallel tasks remain, keep the plan serial one-session.
- **Strict 4+1 brief** from `## 3. Tasks`:

```text
TASK    <one task from plan Part 3>
FILES   <exact file paths — edit ONLY these; never weaken tests you are judged by>
BAR     <exact verification command to pass>
REPORT  <files edited, command run, observed output>
SIGNED  <lead owns sign-off and commit; no git push/merge>
```

- Builders add **no code comments**: decision records live in the plan/`SOURCES.md`; rules live in checks the `BAR` can fail on. The lead rejects comment-carried workarounds on disk inspection.
- **Reactive refill & bases:** the instant any worker finishes, the lead inspects its actual files and diff on disk, rejects out-of-scope/weakened work, marks `ready-to-merge`, keeps its worktree until the checkpoint's commit turn, and dispatches any newly unblocked task. `depends_on: []` tasks branch from `HEAD`; `depends_on: [CP1-smoke]` tasks unlock and branch from the CP1 tip once the bounded real-entry smoke is green; same-file/local-BAR successors wait for the predecessor's integration (or a stacked worktree commit if the host requires it — see harness guide).
- If a task is too big or uncovers unstated scope: pause the slice, update `.apiv/<slug>.md` first (split at an interface seam, pin new shared interfaces), re-run `dag`/`chunk`, and dispatch the pieces. Two re-chunks of the same task means the slice model is wrong — reopen Align.

---

## Step 3 — Verify before integration, then commit in order

A sub-agent's report is a claim, not proof.

1. **Trigger:** in one-session mode, verify your working tree at each checkpoint boundary; in parallel mode, the moment every task in CP*k* is `ready-to-merge`, verify the cumulative `CP<=k` composition (the composed tree including new files — never bare `HEAD`) **before** integration. Integrate and commit only on green.
2. **Concurrent verify fan-out** (background tasks / parallel shell jobs — never sequential when independent):
   - **Checkpoint check** on the cumulative composition. On **Checkpoint 1**, whenever integrating with a host runtime, CLI, API, or UI, this includes the **bounded real-entry smoke**: wrap the child in a hard timeout (`timeout -k 5 60s <cmd> >"$log" 2>&1`), inspect the full log on failure, never pipe live output through `| tail`, and treat timeout `124`/`137` as red after killing leftovers.
   - **Risk-weighted mutation probes** named in `## 6. Proof` (3–6 across the run): one throwaway copy per mutation snapshotted from the integrated composition, apply the exact one-line break, confirm the owning test goes red, delete the copy. Canonical tree stays byte-identical. If a probe must run in place, undo with the exact reverse edit (never `git checkout`/reset) and verify byte-identical restore. `.apiv/` is excluded from snapshots.
   - **Fresh-context reviewer** only when `Reviewer` is not `none`: hand it the diff + spec (never the builder's reasoning), rules read from `main`, its one taste-only lens, within its token budget. Its `PASS` gates only if calibrated by a caught seeded-defect run; otherwise advisory, never a substitute for a red check.
   - **Metric reading** from `Metric we will actually measure`.
   - **Gate hygiene** for checks this fan-out touches: a new gate starts watch-only (records would-be verdicts) before blocking; a flaky check is fixed or deleted — never retried, slept through, or skipped to green; superseded rules are pruned in the same checkpoint; checks are fired by the diff.
3. **Join:** the checkpoint is green only when every fan-out job is green. If red, localize the exact failing step: in one-session mode fix directly; in parallel mode send a targeted repair brief to the owning sub-agent (step up its effort). Then re-run only the red jobs plus the check. Cap repairs at **3 rounds** per failing check per checkpoint; after round 3, or on a blown `Metric`/`Stop budget`, **stop uncommitted**, record failing output in `## Progress`, and escalate. Unrelated in-flight tasks keep building; cancel them only if the checkpoint reopens Align or hits budget.
4. **Integrate + ordered commit on green:** in one-session mode commit the verified checkpoint directly on the working branch (no worktree merge); in parallel mode merge/cherry-pick CP*k*'s already-inspected worktrees/branches onto `HEAD` (files are disjoint, integration is mechanical) as the lead. Commit CP*k* only after CP*k−1* is committed and CP*k*'s fan-out is green. Path-scoped commit on the working branch via `git-sync guarded-commit` with trailer `Verified-by: <exact command or skill>` (reserve `Verified-by: none` only for human-approved unchecked commits). Never push to `main` until the bounded real-entry smoke passes. Immediately assert `git status --porcelain` is empty ignoring `.apiv/`; non-empty is a red checkpoint — stop and record drift. Publish/merge to `main` only per Step 5.
5. **Update `## Progress`** with one row per checkpoint — `dispatched / integrated / verified / committed` timestamps, SHA, `Verified-by:`, live `Metric`, next checkpoint. Facts only, no narrative journal.

---

## Step 4 — Half-context handoff

After any commit, if the context window is roughly half full (or ~370K on a 1M window):

1. Write into `.apiv/<slug>.md`: `Progress` (completed checkpoints + evidence + Metric), `Next checkpoint`, and every in-flight/ready-to-merge task (task id, CP, worktree/branch, state).
2. Auto-launch a fresh lead via the host's new-session primitive with the handoff prompt, then stop.

```text
Run apiv-loop Implement/Verify from .apiv/<slug>.md. Read the whole file first; join at Next checkpoint; adopt in-flight and ready-to-merge tasks listed in Progress.
```

Use the new-session binding in your active harness guide (`../kem-mode/harnesses/`). If the host has no new-session primitive, print the handoff prompt above and ask the user to start it — the only case that waits on a human.

The human gate stays at **Align exit** and at **escalations**; handoffs are mechanical and never wait on the user.

---

## Step 5 — Final verification & publish

1. Run every whole-build check in `## 6. Proof` across all five levels — each green or explicitly `N/A — <reason>`. Run **lint, unit, and integration concurrently** as one batch; run the manual/E2E walkthrough and extra tours / negative controls once that batch is green.
2. **Verify like a user:** exercise the change through its real entry point (UI/frontend: drive the live app via `verification` hands-and-eyes over the agent-browser/playwright protocol; CLI/agents: hard timeout + log capture, never unbounded or piped through `| tail`) and confirm normal usage still works.
3. Confirm the final `Metric` reading. If a reviewer gated commits, confirm its seeded-defect calibration control ran before gating and record caught/missed beside the Metric. Any red gate or escalate condition blocks publish.
4. **Auto-publish on green:** merge the working branch to `main`, push `main`, and record the merge SHA in `Progress`. Never auto-publish a red run.
5. **Off-intent or nudge-slop → Align:** if verification shows delivered behavior misses user intent or iterative nudges appended slop, keep the attempt as reference, reopen `## Alignment`, re-align, and rebuild cleanly — never patch around misalignment.

---

## Step 6 — Escalate only when a real limit is hit

Stay on the smallest execution shape; upgrade only when the trigger fires and record it in `## Run shape`:

| Concern | Default | Escalate to | Trigger |
| :--- | :--- | :--- | :--- |
| **Session** | one session, writes code | Clear + fresh lead (no-code) | context > ~half / work spans sessions |
| **Parallelism** | serial (`0`) | isolated subagents, one worktree each | ≥ 2 substantial independent disjoint slices |
| **Enumeration** | none | complete inventory step first | surface too large to inventory in one pass |
| **Reviewer** | none | fresh-context taste-only judge | non-computable taste/intent judgment needed |
| **Plan review** | self-check | fresh-context plan reviewer | before Clear or parallel build |
| **State** | one plan file | shared task board | concurrent writers collide on the plan file |

---

## Validation engine (optional, stdlib-only)

Validation-only on all hosts (`dag`/`chunk`/`pack`/`verify`/`run --dry-run`); dispatch is the host primitive. `.apiv/<slug>.md` remains the sole state file — no auxiliary state files.

```bash
python3 -B scripts/apiv_engine.py dag .apiv/<slug>.md --json
python3 -B scripts/apiv_engine.py pack .apiv/<slug>.md 1.1 --repo .
python3 -B scripts/apiv_engine.py verify .apiv/<slug>.md --cp 1 --repo . --smoke "<cmd>" --smoke-timeout 60
python3 -B scripts/apiv_engine.py run .apiv/<slug>.md --repo . --dry-run --json
```

- **`dag`:** catches dependency cycles, overlapping `FILES:` across concurrently runnable tasks, and execution-shape mismatches (parallel tasks under `one-session`, or a strictly serial DAG marked `fresh-lead`).
- **`chunk`:** audits per-task owned files/lines + context estimate against budgets (`references/chunking.md`).
- **`pack`:** bundles exact `## 2. Read first`, `COPY FROM`, and owned file slices inside `repo_root` so builders start without exploratory grep turns.
- **`verify`:** runs scope checks, checkpoint check, `os.killpg`-bounded smokes with full log capture, and parallel `/tmp` snapshot mutations concurrently while keeping the canonical repo byte-identical (no snapshot assembly/integration/commit).
- **`run --dry-run`:** validation-only JSON (`ok`, `dry_run`, `dag`, `concurrency`, `race_critical`, `checkpoints[].check_cmd`) for the Part 7 gate; `run` without `--dry-run` exits 2 naming `--dry-run` and host dispatch.
