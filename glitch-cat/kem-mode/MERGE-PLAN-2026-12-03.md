# Plan — kem-mode principle merge (38 → 28)

**Status:** landed 2026-12-03 and amended 2026-12-06. Tree at 29 after the merge, 30 after `no-code-comments`, 32 after the 2026-12-06 split. See `Landed deviation` for the record.
**Input:** [MERGE-PROPOSAL-2026-12-03.md](MERGE-PROPOSAL-2026-12-03.md) — redlined into the cut below.

## 1. Goal (signed off)

> **Goal:** 38 kem-mode principles → 28, by merging 7 duplicate clusters, **10 files absorbed**, one
> sentence kept from each, and no dangling slug anywhere.
> **Problem:** the library states one mechanism in 3–4 phrasings, so a reader picks whichever is
> convenient — that redundancy is why the contradictions were possible.
> **Expected outcome:** 28 files with one job each; `INDEX.md` and `SOURCES.md` match disk exactly;
> every surviving home still passes `cite` against its sources; vault `Feeds:` targets retargeted;
> zero references to a deleted slug.
> **Not in scope:** changing any principle's advice; cluster 8; `icm-architect`; vault notes beyond a
> dead-slug retarget.

Two owner decisions, taken 2026-12-03:
- **Cluster 1 stays split** (`code-decides` = authority, `rules-in-code-not-context` = placement).
  Merge on claim, not on topic.
- **Cluster 8 not merged** (stale-fact retrieval vs lossy summary are different failures).

**Landed deviation (recorded 2026-12-06):** the tree finished at **29**, not 28. Slice D
absorbed `state-the-invariant-first` but not `hold-out-the-tests`, whose trigger
("dispatching a builder — write and register the acceptance scenarios it will never see")
is a distinct claim from spec-first test writing, and which carries six rows in
`references/routing.md`. The `KEM_MODE_PRINCIPLE_BASELINE` constant records 29, so this is
a decision, not drift. Baseline moved to 30 on 2026-12-06 when `no-code-comments` was
promoted out of the "Mechanism provenance" section of `SOURCES.md`. On 2026-12-06 the merge was audited against its own three-line abort criterion: two absorbed rules had carried a second mechanism past that cut-off, so `state-the-invariant-first` and `check-the-judge-too` were split back out as their own files. That is 9 absorbed (38 → 29), 1 promoted (29 → 30) and 2 restored (30 → 32) — the corpus is **32**. The same audit found this plan's own verification command invalid: ``grep -c '^| `'`` on `INDEX.md` and `SOURCES.md` counts every table row in each file, not just principle rows, so it could never return 28 and was never a gate. It is replaced by `python3 scripts/build_index.py --check`, which regenerates `principles/INDEX.md` and exits non-zero on drift.

## 2. Read first (context is cleared after this file)

- `MERGE-PROPOSAL-2026-12-03.md` — the per-cluster sentences and abort criteria.
- `SOURCES.md` fidelity note — a quote is verbatim; faults go in brackets or a note.
- `principles/INDEX.md` — 38 rows, the routing surface that must end at 28.
- `principles/a-gate-is-code-that-can-fail.md` — read as the model of a well-formed principle.
- `../../../run/media/rodri/AI/creator-vault/AGENTS.md` — the vault's no-recursive-grep invariant
  (only relevant if a `Feeds:` retarget touches the vault).

## 3. Tasks — cut by file ownership

Ownership rule: **a file is touched by exactly one slice.** Cluster slices touch only their home
file and delete their absorbed files. Every other file (INDEX, SOURCES, cross-refs) belongs to the
integration slice, which runs after the merge.

| Slice | Owns (writes) | Deletes | Keeps from the absorbed file |
| :--- | :--- | :--- | :--- |
| **A** — gate authority | `a-gate-is-code-that-can-fail.md` | `never-let-a-model-overrule-code.md` | "Red is red: no model may relabel a failing check as 'old', 'pre-existing', or 'not mine' — if a check is noisy, fix it in code." |
| **B** — isolation | `isolate-before-you-parallelise.md` | `narrow-lens-owned-files.md` | "Give each parallel agent a single narrow lens and split its instructions by scope: role-universal guidance in the agent file, job-specific facts in the project file." |
| **C** — control flow | `start-with-a-workflow.md` | `write-the-route-in-code.md`, `fix-the-harness-first.md` | "If the next step is decided by an if/else, write the if/else; prose routes get re-derived on every pass." · "Fix the workflow graph, gates, and stop condition in code before the first agent starts, and hook them through the host runtime's harness adapter rather than fighting the runtime." |
| **D** — spec first | `decide-what-good-looks-like-first.md` | `hold-out-the-tests.md`, `state-the-invariant-first.md` | "Register and hash holdout acceptance scripts outside the builder's tree before dispatch so the builder cannot see or backfill them to fit its own code." · "State each business rule as one falsifiable invariant before picking examples, then feed it to a property generator (Hypothesis, fast-check, proptest) to hunt for counter-examples." |
| **E** — judge | `fresh-context-judges.md` (then delete its source) | `check-the-judge-too.md` | "Calibrate the model judge by sampling its verdicts against code on a known-answer set (or replayed past incidents) so you know its error rate." **Plus** the 2026-12-03 fence ("a second model earns its cost only when it sees different evidence"), **retargeted to `a-gate-is-code-that-can-fail`** — not to the file slice A deletes. |
| **F** — baseline | `measure-then-claim.md` | `always-run-the-control.md` | "Run a single model call on the exact same worktree and jobs as the control before claiming a multi-agent system beats it." |
| **G** — determinism | `code-decides.md` (stays as-is), `rules-in-code-not-context.md` | `move-jobs-to-code.md`, `dont-spawn-an-agent-for-a-tiny-job.md` | "Treat every agent task as a job in transit: each pass, push one job down the stack from model → harness → script → code." · "Each spawned agent starts with nearly fifty thousand tokens of instructions and tools re-read every step, so deterministic work under a minute gets a script or local model, never a subagent." |
| **H** — integration *(serial, after merge)* | `INDEX.md`, `SOURCES.md`, any `principles/*.md` not owned above | — | Retarget: the `dont-spawn` ref (1 file), the `always-run-the-control` ref in `start-low-step-up` (1 file), every vault `Feeds:` line naming an absorbed slug. |

**Parallelism: 7 builders (A–G), one dispatch each, then 1 integration owner (H).** Per `AGENTS.md`
§26 this is the builder count; "fast track" does not reduce it. Each builder gets its own worktree
through the T3 adapter — `delegate_task` with `isolation: "worktree"`, `runtimeMode: "full-access"`.

## 4. Checkpoints (commits, in this order)

1. **Baseline commit** — this plan + the proposal, before any edit.
2. **A, B** — the two clean pairs, no fences attached.
3. **C, D** — one-way absorbs, no cross-file fences.
4. **E, F** — each carries a 2026-12-03 fence; fence and file move together.
5. **G** — last; the only split, and the only cluster where the owner overrode the audit.
6. **H** — integration; INDEX/SOURCES/cross-refs.
7. **Verify commit** — only if part 6 passes.

A checkpoint is not a realign. Mechanical failures inside a checkpoint are fixed and re-run (cap 3
rounds); a *wrong intent* goes back to Align (cap 2), then surface to the owner.

## 5. How it runs

Lead session = this one. It dispatches A–G, merges their worktrees in the order above, then runs H
itself (single owner, shared files), then the gate. Progress is this file: each slice flips
`[ ]` → `[x]` with its commit SHA as it lands.

- [x] A · [x] B · [x] C · [x] D · [x] E · [x] F · [x] G · [x] H · [x] Verify

## 6. The proof (mechanical, and it can fail)

Baseline captured 2026-12-03 **before** any edit: `principles/*.md` (excluding INDEX) = **38**.
The gate below is therefore *known to fail* on the current tree — that is the mutation test for the
gate itself, not an assumption.

Run after H:

```bash
cd /home/rodri/src/my-agent-skills/glitch-cat/kem-mode
# 1. count — expect 28
ls principles/*.md | grep -v INDEX | wc -l
# 2. no absorbed slug survives anywhere in the library — expect no output
for s in move-jobs-to-code dont-spawn-an-agent-for-a-tiny-job write-the-route-in-code \
         fix-the-harness-first never-let-a-model-overrule-code check-the-judge-too \
         hold-out-the-tests state-the-invariant-first narrow-lens-owned-files \
         always-run-the-control; do grep -rl "$s" principles; done
# 3. catalogue matches disk — exits 0, and regenerating produces no diff
python3 scripts/build_index.py --check
# 4. every home still quotes its sources verbatim — per record, then union.
#    `cite` takes ONE --transcript, so a home that absorbed a second Kem quote
#    reports 1/2 against each record. That is expected, not a failure: the quote
#    from the other record is the one flagged. A quote fails only if it is
#    missing from EVERY record it could belong to.
for t in <each record this home cites>; do
  notes-index --folder /run/media/rodri/AI/creator-vault cite principles/<home>.md \
    --transcript <that record>/transcript.md
done
# PASS = for each home, every quoted line is un-flagged in at least one run.
```

**Break-on-purpose:** after the sweep passes, re-insert one reference to `move-jobs-to-code` in a
scratch copy, confirm step 2 catches it, delete the scratch. A gate that has never failed here is
not a gate.

Abort criteria (from the proposal): a kept sentence needing >3 lines of new context in its home; two
homes disagreeing after a merge; a home failing `cite` afterwards.

## 7. Review + hand over

A fresh reviewer reads the 7 home files after the merge and answers one question per cluster: *does
this file now fire on both triggers, or did the absorbed rule lose its trigger?* That is the failure
mode the counts cannot see.

Hand-over artefact: the diff `38 files → 28 files` plus the gate output, both in the verify commit
message. The plan file is the state; this session is disposable.

## Amendment 2026-12-03 — 28 → 29

The post-merge review (GLM-5.3, a different model family from the one that built the merge)
found cluster 4 had lost **rules**, not flourishes: `hold-out-the-tests` carried six practice
bullets — the dispatch/validate loop-back edges, expected-values provenance,
validation-before-review, the holdout packaging rule, the regression/property division, and
counter-example shrinking — and only its pass condition survived, as a subordinate clause. By
the library's own doctrine ("every gate needs an input, a pass condition, and a loop-back
edge") that left a rule that sounds enforceable but is not. Restored as its own file on the
owner's approval. The merge's own test was red when the review started, and the person who ran
the merge had never run it.

Repair round, one slice each:
- **R2** — test baseline 29 (named constant, message says why) and a negative control that mutates
  a live singly-routed slug, with a no-op guard so it cannot silently stop testing.
- **R3** — three live references to `always-run-the-control` outside `kem-mode` retargeted
  (`CONTEXT.md`, `glitch-cat/AGENTS.md`, `verification/references/architecture.md`).
- **R5** — all seven `Apply when` headers now carry their absorbed trigger. This was the systemic
  finding: `INDEX.md` is generated from the headers, so an absorbed trigger was unroutable — a
  principle that cannot fire on its trigger.
- **Lead** — hold-out's routing rows and SOURCES row restored (the sweep had folded them into
  cluster 4), duplicate tokens deduped, index rebuilt, one stale forbidden-block string fixed.

Control: all five `kem-mode` test files green; the routing-coverage negative control was seen
failing by renaming a principle and then restored byte-identical.

## Progress

| Checkpoint | Commit | Evidence |
| :--- | :--- | :--- |
| 2 — A, B | `25d9c945` | 38 → 36 files. Both absorbed `Kem:` quotes moved and verified 1/1 in their own records (`Software Factory Reaction [00:37]`, `Army of Agents [01:17]`). Both builders reported `cite` red at 1/2 and named the cause instead of explaining it green — gate takes one transcript; union rule now in §6. |
| 3 — C, D (+C2) | `b769abe0` | 36 → 32 files. Every absorbed quote moved and passes in exactly one record (union 3/3 for C, 5/5 for D). **C2** repaired a plan defect: the brief said "the sentence" and `fix-the-harness-first` also carried a five-adapter appendix, which the builder correctly left behind and reported. Restored as a nested sub-list; all five `../harnesses/*.md` targets resolve. |
| 4 — E, F | `167edce6` | 32 → 30 files. E retargeted the fence to `a-gate-is-code-that-can-fail` (0 refs to the deleted slug). F carried the routing table, not just the named sentence (`frontier` present), so the `start-low-step-up` pointer has a target. F's bar also caught **the lead's own** defect: the Chase quote repaired earlier failed every record because its two fragments sat in non-overlapping windows; fixed by citing the [08:14] interruption, and the rule is now in `cite-what-you-claim`. |
| 5 — G | `cd0d21e9` | 30 → 28 files. Split kept: `rules-in-code-not-context` took both absorbed files as nested bullets + two moved quotes; `code-decides` gained one pointer line and nothing else. G also flagged the reference sweep it could not do (README, routing, SKILL, INDEX, SOURCES) instead of touching files outside its scope. |
| 6 — H + Verify | pending | 28 files · 28 INDEX rows · 28 SOURCES coverage · 0 absorbed slugs outside this plan and its proposal. Sweep rewrote README, `references/routing.md`, `SKILL.md`; INDEX rows dropped, SOURCES rows **reassigned to the surviving home** (dropping them would have lost the provenance of ten moved quotes — caught by the gate, then fixed). Break-on-purpose: an injected `move-jobs-to-code` in README was caught, and removal returned 0. |
