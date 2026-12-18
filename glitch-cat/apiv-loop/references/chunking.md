# Chunking — boundaries, budgets, and re-chunking

Chunking is how Plan turns scope into dispatchable tasks. Two chunkings exist and both
matter: **work chunks** (tasks a builder owns) and **context chunks** (the slices a
builder reads). Getting either wrong is the same failure in two costumes: a builder
grinding context it cannot hold, or a merge train blocked on a chunk that was never
independently finishable.

## 1. Boundaries: cut at seams, never at quotas

- Cut a work chunk at an **interface seam** (pinned types/signatures in `## 2. Read first`)
  or an **idea shift** (the point where the deliverable's "one end-to-end capability"
  changes). Never cut at a line quota: halving a file arbitrarily strands the shared
  half in two chunks and serializes them on imports.
- A chunk boundary is a modeling decision by the planner — label it as such. When two
  candidate boundaries exist, prefer the one where the downstream chunk can be BAR-tested
  without the upstream chunk's implementation (only its pinned interface).
- Anti-patterns: horizontal layers (all models, then all routes, then all tests);
  one chunk per file regardless of coupling; chunks split by author convenience
  ("the big file") instead of by capability.
- If no seam exists — everything genuinely interlocks — that is execution-shape
  information, not a chunking failure: merge into one slice or stay one-session
  (see failure recovery in SKILL.md). These budgets matter only when dispatching
  builders; a one-session run does the tasks directly without a chunk audit.

## 2. Budgets: a chunk must be finishable in one builder context

Defaults (audit-enforced by `apiv_engine.py chunk`; override per repo via flags):

| Budget | Default | Why |
| :--- | :--- | :--- |
| Owned files per task | ≤ 4 | More files than that is usually two capabilities wearing one BAR |
| Owned lines (existing files) | ≤ 600 | The diff a builder must hold coherent while editing |
| Context estimate per task | ≤ 2500 lines | Read-first slices + COPY FROM + owned files; ≲⅓ of a builder window with headroom |
| Single owned file | ≤ 800 lines | Above this, mandate slice reads (`_read_slice` / cgate outline-first) and expect a mid-task re-chunk |

Budgets are **warnings with a knob**, not rejections: raise them in the `## Run shape`
block when the repo's reality demands it (generated files, vendored trees), and record
the override there — never silently. A chunk under the `<~200-line` (or single-file glue/docs) anti-tax floor is the
mirror failure: merge it into its neighbor (see `align-and-plan.md` Part 3).

## 3. Context chunks: slice the read, don't widen it

- Builders start from the Turn-0 pack (`apiv_engine.py pack`): exact Read-first line
  slices and COPY FROM excerpts, zero exploratory grep. If the pack truncates, the
  plan's slices are wrong — fix the slices in `## 2. Read first`, don't tell the
  builder to "read more".
- Big owned files are read by outline first (`cgate outline`), then symbol slices.
  A builder asked to hold a >800-line file whole is a chunking bug in the plan,
  not a builder failure.
- Context estimate counts what the builder actually loads: read-first slice lengths
  (default 120-line windows where unbounded), COPY FROM slices, and owned files in
  full. `chunk` computes this from the plan itself — no live model calls.

## 4. Re-chunking mid-run: pause, replan, redispatch

A chunk that turns out too big, or uncovers unstated scope, is re-chunked — never
ground through:

1. **Pause that slice.** The builder stops; its partial worktree is evidence, not a
   deliverable. Unrelated slices keep building (DAG ready-queue).
2. **Update `.apiv/<slug>.md` first**: split the task at the seam the work revealed,
   pin any new shared interface in `## 2. Read first`, re-run `chunk` + `dag` audits.
3. **Redispatch the pieces** as new tasks; the paused slice's salvageable diff is
   mined or discarded explicitly in `## Progress` — never silently carried.
4. **Cap:** two re-chunks of the same task = the plan's slice model is wrong. Stop,
   reopen Align (scope or boundary error), don't re-chunk a third time.

Re-chunking is not a checkpoint failure and not a builder failure. The failure is
letting an oversized chunk burn a builder's whole window before anyone re-cut it.

## 5. Audit

```bash
python3 scripts/apiv_engine.py chunk .apiv/<slug>.md [--repo .] [--json] \
  [--max-files 4] [--max-owned-lines 600] \
  [--max-context-lines 2500] [--max-single-file-lines 800]
```

Exit 1 when any task exceeds a budget (warnings printed per task), 0 when every chunk
fits. Run it in Plan (before Part 7 review) and after any re-chunk. It complements,
never replaces, `dag` (ownership/parallelism validity): `dag` proves chunks *can* run
in parallel; `chunk` proves each chunk is *finishable* in one builder pass.
