# Principle merge proposal — 2026-12-03

**Status: landed 2026-12-03 — 9 files absorbed (38 → 29), 1 later promoted (`no-code-comments`, 29 → 30), and 2 absorbed rules split back out on 2026-12-06 (30 → 32). The body below is the proposal as written; the landed record is in [MERGE-PLAN-2026-12-03.md](MERGE-PLAN-2026-12-03.md).**

Source: the corpus audit of 2026-12-02 (38 principles vs the vault). It found 8 clusters
where two or more files assert one mechanism. This is the proposal to act on that: for each
cluster, the home file, the files it absorbs, and the single sentence each absorbed file keeps.

Rule for every merge: **the sentence moves, the file dies.** If a kept sentence needs more than
three lines of context to make sense in its new home, it was not a duplicate — stop and leave it.

---

## The table

| # | Cluster | Home (survivor) | Absorbs | Net |
| :-: | :--- | :--- | :--- | :--- |
| 1 | Determinism / placement | `code-decides` **and** `rules-in-code-not-context` | `move-jobs-to-code`, `dont-spawn-an-agent-for-a-tiny-job` | 4 → 2 |
| 2 | Control flow in code | `start-with-a-workflow` | `write-the-route-in-code`, `fix-the-harness-first` | 3 → 1 |
| 3 | Gate authority | `a-gate-is-code-that-can-fail` | `never-let-a-model-overrule-code` | 2 → 1 |
| 4 | Judge blindness | `fresh-context-judges` | `check-the-judge-too` | 2 → 1 |
| 5 | Spec before build | `decide-what-good-looks-like-first` | `hold-out-the-tests`, `state-the-invariant-first` | 3 → 1 |
| 6 | Parallel write isolation | `isolate-before-you-parallelise` | `narrow-lens-owned-files` | 2 → 1 |
| 7 | Baseline measurement | `measure-then-claim` | `always-run-the-control` | 2 → 1 |
| 8 | Supersession | — | — | **rejected, keep both** |

**Result: 38 → 28.** The audit proposed 26; the two differences are flagged below.

---

## 1. Determinism — I split this one

The audit puts all four in `code-decides`. I don't: `code-decides` is about **authority** (who
owns the verdict), the other three are about **placement** (where the work lives). Merging them
gives one file two jobs, which is the thing the library's own structure forbids.

- **`code-decides`** — absorbs nothing. Stays the authority rule.
- **`rules-in-code-not-context`** — home for placement. Keeps:
  > "Bucket every rule: always-happens → hook; state → a file only a script can write; procedure → skill; judgement → project instructions."
- From **`move-jobs-to-code`**:
  > "Treat every agent task as a job in transit: each pass, push one job down the stack from model → harness → script → code."
- From **`dont-spawn-an-agent-for-a-tiny-job`**:
  > "Each spawned agent starts with nearly fifty thousand tokens of instructions and tools re-read every step, so deterministic work under a minute gets a script or local model, never a subagent."
  *Loses its own file because it is the cost floor for the same decision, and the number is the most perishable claim in the library.*

## 2. Control flow — 3 → 1

Home **`start-with-a-workflow`** (it owns the explicit-vs-emergent boundary).
- From **`write-the-route-in-code`**: "If the next step is decided by an if/else, write the if/else; prose routes get re-derived on every pass."
- From **`fix-the-harness-first`**: "Fix the workflow graph, gates, and stop condition in code before the first agent starts, and hook them through the host runtime's harness adapter rather than fighting the runtime."

## 3. Gate authority — 2 → 1

Home **`a-gate-is-code-that-can-fail`**.
- From **`never-let-a-model-overrule-code`**: "Red is red: no model may relabel a failing check as 'old', 'pre-existing', or 'not mine' — if a check is noisy, fix it in code."
  *Note: this one also collided with `fail-back-to-align`; the boundary written 2026-12-03 in that file is unaffected.*

## 4. Judge blindness — 2 → 1

Home **`fresh-context-judges`**.
- From **`check-the-judge-too`**: "Calibrate the model judge by sampling its verdicts against code on a known-answer set (or replayed past incidents) so you know its error rate."
- **Carry across the boundary added 2026-12-03** ("a second model earns its cost only when it sees different evidence") — it is the fence between this rule and `never-let-a-model-overrule-code`, so it must move in the same commit or it is orphaned.

## 5. Spec before build — 3 → 1

Home **`decide-what-good-looks-like-first`**.
- From **`hold-out-the-tests`**: "Register and hash holdout acceptance scripts outside the builder's tree before dispatch so the builder cannot see or backfill them to fit its own code."
- From **`state-the-invariant-first`**: "State each business rule as one falsifiable invariant before picking examples, then feed it to a property generator (Hypothesis, fast-check, proptest) to hunt for counter-examples."

## 6. Parallel write isolation — 2 → 1

Home **`isolate-before-you-parallelise`**.
- From **`narrow-lens-owned-files`**: "Give each parallel agent a single narrow lens and split its instructions by scope: role-universal guidance in the agent file, job-specific facts in the project file."

## 7. Baseline measurement — 2 → 1

Home **`measure-then-claim`**.
- From **`always-run-the-control`**: "Run a single model call on the exact same worktree and jobs as the control before claiming a multi-agent system beats it."
- **Carry across the fence** added 2026-12-03 in `start-low-step-up`: the routing table there names `always-run-the-control`. If the file dies, that reference must be retargeted or inlined, or `start-low-step-up` points at a ghost.

## 8. Supersession — rejected

The audit merges **`context-poisoning`** into **`never-let-a-summary-be-the-handoff`**. I would not:
- `context-poisoning` is about a **stale fact retrieved into the window** compounding in every downstream answer.
- `never-let-a-summary-be-the-handoff` is about a **lossy summary** standing in for the record.

Different failure, different fix (supersession in place vs never summary-as-handoff). The sentence worth cross-linking, not moving:
> "Treat retrieved context as untrusted input — unlike context rot (dilution), a stale fact retrieved into the window compounds across every downstream answer."

Add one pointer line each way. Keep both files.

---

## Cost, measured

Each absorbed slug is referenced **4–6 times** inside `kem-mode` (INDEX.md, SOURCES.md, and
cross-refs in surviving principles), and **2–9 times** in the vault's notes as a downstream
`Feeds:` target. So a merge is: move sentence → add pointer → delete file → rewrite inbound refs
→ update `INDEX.md` and `SOURCES.md` → `cite` the home against each of its sources.

`always-run-the-control` is the most expensive (6 local, 2 vault) and `context-poisoning` the most
referenced from the vault (9) — which is one more reason not to bury the latter.

## Order of operations

1. Clusters 3, 6 (cleanest pairs, no fences attached).
2. Clusters 2, 5 (one-way absorbs, no cross-file fences).
3. Cluster 4, 7 (each carries a fence added 2026-12-03 — move fence and file together).
4. Cluster 1 last: it is the only split, and the only one where I disagree with the audit's shape.

## Abort criteria

- A kept sentence needs >3 lines of new context in its home → not a duplicate, stop.
- Two homes disagree after the merge → that is a contradiction wearing a merge, stop and write a boundary instead.
- The cite gate fails on the home afterwards → the dropped file was carrying the only verifiable quote for a claim that survives.
