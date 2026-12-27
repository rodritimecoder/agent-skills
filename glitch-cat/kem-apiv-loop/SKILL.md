---
name: kem-apiv-loop
description: "APIV loop for multi-step changes; parallel slice build and branch verify."
compatibility: "Pure Markdown procedure + optional Python 3 stdlib board scripts."
---

# Kem APIV Loop (`kem-apiv-loop`)

**Align → Plan → Implement → Verify** in one lean loop. One gitignored plan file (`.apiv/<slug>.md`) holds all state; sessions are disposable.

## When to run it

One loop, one plan (`.apiv/<slug>.md`). Skip it for trivial fixes, 1-file edits, or quick questions with no design choice. For multi-step features, refactors, or external CLI/API/UI boundaries, cut thin vertical slices with non-overlapping file ownership and run every ready slice in parallel from `t = 0` — **the fast default**. Serialize only slices that share a file or depend on another slice's output; never serialize disjoint slices to keep prompt cache warm. `swarm-when-it-splits` bounds fan-out to truly independent, self-verifiable work.

Every added seat pays cold-context, briefing, and inspection tax. Do not escalate "just in case"; the simpler run is your control.

## One-screen plan file (`.apiv/<slug>.md`)

Write no production code in Plan. Keep the plan scannable in one screen so a fresh session can build from it alone:

```markdown
# <slug>
## Goal
<user story + explicit NOT building>
Ambition (10×): <impossible-sounding target — or N/A>
Metric: <what we actually measure + exact command>
Read first: <exact file:line list + existing code to copy>
Pitfalls: <known repo/runtime gotchas>

## How it runs
<parallel disjoint slices by default; serialize only shared-file/dependency chains; full gates once per merged batch; ~50% context handoff; stop on red/off-intent>

## Slices
- [ ] 1. <files> — <one vertical outcome + acceptance criterion> | <bar cmd> (parallel: yes — disjoint files)
- [ ] 2. <files> — <acceptance criterion> | <bar cmd> (parallel: yes — disjoint files)
- [ ] 3. <files> — <acceptance criterion> | <bar cmd> (parallel: no — depends on 1 / shares <file>)

## Proof (mutations)
- <1-line break> -> must fail <test>

## Review
- <4 questions: serves goal, complete, safe, buildable first time + slice contract — Resolved: yes>

## Progress
- <CP | SHA | cmd | result>
```

**Slice contract:** each slice is one vertical checkpoint that works alone, owns only its listed files, names the bar that proves it, and ends in one `Verified-by:` commit. Split any slice that mixes concerns or spans >2 source modules (or ~300 production lines, tests excluded).

## Four hard invariants

1. **Align → Plan → Fresh-thread handoff:**
   - **Align:** pin what you are building, what you are **NOT** building, and the `Metric` first. Ask once: *"What is the 10× / delete-90% version of this?"* (`N/A` if small); treat any 10× spike as ore and distil only clean high-leverage changes. Probe external runtime contracts from real source or a bounded ≤ 30 s command. Exit only on an own-words restatement + human sign-off.
   - **Plan review:** before code, a fresh-context reviewer reads `.apiv/<slug>.md` and checks four questions (serves goal, complete, safe, buildable first time) plus the slice contract. Write every finding into `.apiv/<slug>.md` and resolve before Implement. Optional: `python3 glitch-cat/kem-apiv-loop/scripts/plan_check.py <plan.md>` (`observe` default; `--enforce` / `--strict`).
   - **Plan exit:** once review is clean, automatically open a **fresh top-level thread/session** via the active harness binding (not a child subagent, unless no top-level primitive exists) in the same project checkout (never ask the user to copy-paste). Pass a short plan-only prompt (no second spec inline): read `.apiv/<slug>.md`, follow `How it runs:`, run each slice's bar, commit `Verified-by:`, log evidence in `Progress`, and advance only from a green commit. Record the new thread link in `Progress`, **and stop** — never build in the planning context.
2. **Real entry first:** for external runtimes, CLIs, APIs, or UIs, Slice 1 is a bounded walking skeleton against the real entry point (`timeout -k`, full log on disk). Never rely on mocks alone.
3. **Proof that can fail:**
   - **Checks & mutation:** prefer E2E, property, or differential checks; never weaken a test. Before trusting a test, apply a 1-line breaking change to verify it goes red, then undo with the exact reverse edit (never reset files; use a throwaway copy only if the tree is dirty/huge).
   - **Disk & commits:** inspect actual files on disk — never trust a builder report. Every commit carries `Verified-by: <cmd|skill>`.
   - **User walkthrough:** run the built change through its real entry point as a user would and confirm normal use still works before claiming done.
4. **3-round repair cap (off-intent → Align):** fix a failing check at most 3 rounds; still red → stop uncommitted, log the output in `Progress`, and escalate. If verified output misses intent, keep the attempt as reference, reopen Align, and rebuild cleanly.

## Implement dispatch & limits

Keep teams **flat** — never nest sub-sub-agents. **Default to parallel disjoint slices:** launch every ready `parallel: yes` slice in one batch at `t = 0` (one builder per slice in an isolated checkout), refill as slots free, and integrate/commit in dependency order. Serialize only real file overlaps or dependencies. Run each slice's focused bar in its workspace, and run the full repo/publish gate once per merged batch.

- **Context limit (~50% / ~370K on 1M):** after a green checkpoint, record `Next slice`, in-flight branches, and `Metric` in `Progress`, open one fresh top-level thread/session from `.apiv/<slug>.md`, record the link, **and stop**.
- **Team sizing:** 1 builder per disjoint slice (`@s1-<area>`), plus **~1 independent Reviewer per 2–4 builders**; split into channels past ~8 workers or 2+ areas when supported.
- **Roles (full brief/board notes in [`references/board-and-views.md`](references/board-and-views.md)):** Lead writes no code and alone runs the batch gate + `Verified-by:` commits; Builders edit only `FILES` in isolated `share`/`branch` workspaces (`scripts/brief.py .apiv/<slug>.md --slice <N>`, `no git`); Reviewers never edit product files, inspect disk diffs in parallel, run `BAR`, mutate + restore, and ping only the owning builder on red (3-round cap), waking the Lead only on pass, blocker, or escalation.
- **Swarm-aligned wake discipline:** no lead polling. Idle workers stay `waiting` (free sleep — never kill just to pause; `kill` is permanent; switch models in-place on quota). Cite earlier updates by `#seq` pointers. Use `@name` only as a wakeup doorbell (during repair rounds, builder and reviewer `@mention` only each other). Prefix completion posts with `[done]`; Lead's final `[done] <summary>` carries **no `@`**.
- **Revised plan:** write newly discovered scope into `.apiv/<slug>.md` before building; rerun fresh-context four-question review for material changes before a fresh-lead or parallel dispatch (never only in chat).

## Optional shared board, views, and wake bindings

For non-native hosts or portable `.apiv/<slug>/board.jsonl`, use `scripts/board.py` (`init`, `post`, `done`, `read`, `status`, `stall`, `watch`), `scripts/viz.py` (offline Kanban HTML), `pi-extension/` (`/apiv use <slug>`, `/board`), and `bin/apiv` (`scripts/apiv.py`). Full CLI contract table, board rules, deterministic gates, and per-harness wake bindings (Antigravity `/swarm`, T3 Code `delegate_task`, OpenCode/Claude Code) live in [`references/board-and-views.md`](references/board-and-views.md).

## Quick recovery

| Situation | Action |
| :--- | :--- |
| Trivial task / no design choice | Skip the loop; just do it. |
| Slice mixes concerns / spans modules / can't verify alone | Stop; reopen **Plan**, split it; never push a broad slice through. |
| Fresh plan review finds gaps | Write findings into the plan, revise and re-review before Implement. |
| Slices collide on imports | Pin interfaces in `Read first`, merge, or stay serial. |
| Plan marks ≥ 2 disjoint slices `parallel: no` | Re-cut file ownership and dispatch them together. |
| Worker claims pass, diff drifts or test weakened | Reject from disk diff, restore test, return exact mismatch. |
| Red after 3 repair rounds | Stop uncommitted; log output in `Progress`; escalate. |
| Missing `board.jsonl` on `read`/`status` (exit `2`) | Run `scripts/board.py init .apiv/<slug>/board.jsonl` before dispatching. |
| Whole team goes quiet | Optional Monitor checks `status` once and pings the single blocking `@name`. |
| Output misses intent | Reopen **Align**; do not patch slop. |

Provenance and vault citations live in [SOURCES.md](SOURCES.md).
