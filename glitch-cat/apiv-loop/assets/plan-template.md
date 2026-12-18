# APIV Plan — <Title>

- **Slug:** `<slug>`
- **Plan file:** `.apiv/<slug>.md` (gitignored local state; sessions are disposable)
- **Status:** `ALIGN | PLAN_REVIEWED | IN_PROGRESS | BLOCKED | DONE`

---

## Alignment

- **What we are building:**
- **What we are NOT building:**
- **Ambition (10× target only for open-design problems with an existing verifier, or `N/A — <reason>`):**
- **Metric we will actually measure (and where it is read — checked at every checkpoint):**
- **References (exemplars / conventions / docs):**
- **Throwaway spikes / runtime probes (reversible *how* or runtime contracts — discard code after recording findings):**
- **Restatement (own words — signed off by user before planning):**

---

## Run shape

Fill only what applies; defaults are the smallest that fit.

- **Execution:** `one-session` (default) | `fresh-lead` — and why (fresh-lead only if scope > ~half context or spans sessions)
- **Parallelism:** `0` (default, serial) | `n` — only for ≥ 2 substantial disjoint slices
- **Enumeration:** `none` (default) | `yes` — and why
- **Reviewer:** `none` (default) | fresh context | taste-only lens: `<one kind of problem>` | token budget: `<n>`
- **Stop budget:** `<wall-clock ceiling>` + `<total token ceiling>`
- **Escalate if:** `<explicit trigger>`

---

## 1. Goal and done

**User story:** As a ..., I want ..., so that ...

**Acceptance criteria:**
- [ ] AC-1: ...
- [ ] AC-2: ...

---

## 2. Read first

**Files to read (path + line numbers + why):**
- `<path>:<lines>` — ...

**Upstream docs / specs (doc + exact section + version + why):**
- ...

**Gotchas & verified runtime contracts (version + source `file:line` or probe output):**
- ...

**Pinned shared interfaces & existing patterns to copy:**
- `<path>:<lines>` — copy ...; pinned interface ...; depends on / used by ...

---

## 3. Tasks

> Cut by file; no two concurrently runnable tasks share a file. No subagent for `<~200-line` or single-file glue/docs. `depends_on: []` launches at t=0; add only for same-file/local-BAR deps or `[CP1-smoke]` for unproven external-runtime tasks. `FILES:` is one line, comma-separated, no `...`, no globs.

### Checkpoint 1 — <deliverable> (bounded real-entry walking skeleton when integrating with a runtime, CLI, API, or UI)

- **Task 1.1** · `depends_on: []`
  - **TASK:** ...
  - **FILES:** `<exact paths — only these>`
  - **COPY FROM:** `<path>:<lines>`
  - **PITFALLS:** ...
  - **BAR:** `<command that proves Task 1.1>`
  - **REPORT:** Files modified, command run, observed output (exact pass/fail + counts)
  - **SIGNED:** Lead owns sign-off and commits; builder runs no git (or host worktree local handoff commit only, never push/merge) and never weakens tests.

---

## 4. Checkpoints

- **Checkpoint 1:** Vertical slice `<one end-to-end demonstrable capability>` · Check: `<whole-checkpoint command>` · Smoke: `<bounded real-entry command>` · Commit: `<commit message>`

*(If the change is a single step, use one `Checkpoint 1` — never omit checkpoints. Engine-parseable: backticked Check/Smoke/Commit segments only — prose in any present segment fails `dag`. Commits land in checkpoint order on a working branch with `Verified-by: <command|skill>`; never push `main` before the bounded real-entry smoke passes.)*

---

## 5. How to run it

1. Read this whole file before starting; follow `## Run shape` (default one session, serial; `fresh-lead` / parallel only on escalation).
2. One-session: implement tasks directly. Fresh-lead/parallel: lead writes no production code; dispatch unblocked tasks at t=0 up to Parallelism via the host isolation primitive, refill on completion, inspect actual files on disk, integrate in checkpoint order.
3. Verify with the pre-written fan-out concurrently — checkpoint check + CP1 real-entry smoke, 3–6 mutations in throwaway snapshot copies, optional reviewer, Metric reading, gate checks — and commit with `Verified-by:` only on green.
4. Cap mechanical repairs at 3 rounds per failing check; still red or over budget → stop uncommitted, record failing output in Progress, escalate to the human.
5. Update `## Progress` with one row per checkpoint (timestamps, SHA, `Verified-by:`, Metric); write newly discovered requirements or task splits into this file before anyone builds them.
6. At ~50% context after a checkpoint, write `Next checkpoint` + in-flight/ready tasks into Progress, auto-launch a fresh lead pointed at this file, and stop.

---

## 6. Proof

**Acceptance criterion → proof level & test shape → risk-weighted breaking mutation:**

| AC | Proof level (`real-runtime` / `mocked`) + shape (`E2E`/`Property`/`Differential`) + command | One-line breaking mutation (throwaway snapshot copy; never `git checkout`/reset) |
| :--- | :--- | :--- |
| AC-1 | ... | ... |

**Whole-build checks (5 levels — runnable command or `N/A — <reason>`, never blank; Lint/Unit/Integration never `N/A` when repo has them):**
- **Lint:** ...
- **Unit:** ...
- **Integration:** ...
  *(Lint, Unit, Integration run as one concurrent batch.)*
- **Manual / E2E walkthrough (real entry point as a user):** ...
- **Extra tours / negative controls:** ...

**Reviewer (optional — non-computable taste/intent only):** `none` | lens + token budget + seeded-defect calibration run if its PASS gates.

**Caps & rules:**
- Cap mechanical repairs at **3 rounds** per failing check per checkpoint; still red → stop uncommitted and escalate. Blown `Metric` or `Stop budget` is a red check.
- Off-intent or nudge-slop → reopen `## Alignment` and rebuild cleanly; never patch around misalignment. A first failure against a trusted check on written intent is a repair, not a re-align.

---

## 7. Plan review findings (fresh-context reviewer — required before Clear or parallel build)

> Read this plan alone (no Session 1 chat); read-only access permitted only to files cited in `## 2. Read first`:
> 1. Does the plan serve the goal? 2. Is it complete? 3. Is it safe? 4. Can it be built first time (genuine parallelism, no fake fan-out)? 5. Premise check: do the top 2–3 external runtime/API assumptions match disk?

- **Findings:**
- **Resolution:**

---

## Progress

- **Next checkpoint:** `Checkpoint 1`
- **In-flight / ready-to-merge tasks:** *(task id · CP · worktree/branch · state)*

| CP | dispatched | integrated | verified | committed | SHA | Verified-by | Metric |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
