---
name: kem-apiv-loop
description: "Align -> Plan -> Implement -> Verify loop for multi-step features, ports, or refactors. Use when intent needs aligning before code; serial by default, parallel inside Implement when disjoint slices exist."
compatibility: "Pure Markdown procedure (no engine script required)."
---

# Kem APIV Loop (`kem-apiv-loop`)

**Align → Plan → Implement → Verify** in one lean loop. One gitignored plan file (`.apiv/<slug>.md`) holds all state; sessions are disposable.

## When to run it

One loop, one plan (`.apiv/<slug>.md`). Skip it for trivial fixes, 1-file edits, or quick questions with no design choice. For multi-step features, refactors, or external CLI/API/UI boundaries, run serial vertical slices by default (keeps prompt cache warm) and fan out inside Implement per Artefact 17 §5 only when ≥ 2 disjoint self-verifiable slices exist (`swarm-when-it-splits`). Layer `kem-team-board` only when a harness lacks a native board or you want portable `board.jsonl`/`viz.py`.

Every added seat pays cold-context, briefing, and inspection tax. Do not escalate "just in case"; the simpler run is your control.

## One-screen plan file (`.apiv/<slug>.md`)

Write no production code in Plan. Keep the plan small enough to scan in one screen; a fresh session must be able to build from it alone:

```markdown
# <slug>
## Goal
<user story + explicit NOT building>
Ambition (10×): <impossible-sounding target — or N/A>
Metric: <what we actually measure + exact command>
Read first: <exact file:line list + existing code to copy>
Pitfalls: <known repo/runtime gotchas>

## How it runs
<serial/parallel-disjoint, ~50% context handoff, stop on red/off-intent>

## Slices
- [ ] 1. <files> — <one vertical outcome + acceptance criterion> | <bar cmd> (parallel: no)
- [ ] 2. <files> — <acceptance criterion> | <bar cmd> (parallel: yes — disjoint files)

## Proof (mutations)
- <1-line break> -> must fail <test>

## Review
- <4 questions: serves goal, complete, safe, buildable first time + slice contract — Resolved: yes>

## Progress
- <CP | SHA | cmd | result>
```

**Slice contract:** each slice is one vertical checkpoint: it works on its own, owns only the files it lists, names the bar that proves it, and ends in one `Verified-by:` commit. Split any slice that mixes concerns or spans more than a couple of source modules (or ~300 production lines, tests excluded); if it cannot be verified alone, it is not a slice.

## Four hard invariants

1. **Align before planning (with 10× prompt):** pin what you are building, what you are **NOT** building, and the `Metric` you will measure first. Ask once: *"What is the 10× / delete-90% version of this?"* (mark `N/A` if genuinely a small fix). If you run a 10× spike, treat it as ore: distil only the high-leverage clean changes into the deliverable. Probe external runtime contracts from real source or a bounded ≤ 30 s command. Exit Align only on an own-words restatement + human sign-off. Finish Plan with a fresh-context review before any code: the reviewer reads `.apiv/<slug>.md` itself and returns findings on four questions — serves the goal, complete, safe, buildable first time — plus the slice contract. Write every finding into the plan and resolve it before Implement. Optionally run `python3 glitch-cat/kem-apiv-loop/scripts/plan_check.py <plan.md>` (defaults to `observe` mode; pass `--enforce` to block) to check required sections, resolved review section, and >2 source-module slices. Once the review is clean, automatically open a **fresh top-level thread/session** via the active harness binding (not a child subagent, unless no top-level primitive exists) in the same project checkout (do not ask the user to copy-paste it). Pass a short plan-only prompt (no second spec inline): read `.apiv/<slug>.md`, follow `How it runs:` (serial by default; parallel inside Implement when slices are disjoint and self-verifiable), and after each slice run its bar (plus independent Reviewer check when dispatching builders), commit with `Verified-by:`, append the evidence to `Progress`, continue only from a green commit, and hand off at ~50% context after a green checkpoint. Record the new thread link in `Progress`, **and stop** — do not continue working in the planning context.
2. **Real entry first:** when integrating with an external runtime, CLI, API, or UI, Slice 1 is a bounded walking skeleton against the real entry point (`timeout -k`, full log on disk). Never rely on mocks alone.
3. **Proof that can fail:** prefer E2E, property, or differential checks; never weaken a test to make it pass. Before calling a test good, apply a 1-line breaking change to verify the test goes red, then undo with the exact reverse edit (never reset files; use a throwaway copy only if the tree is dirty/huge). Inspect actual files on disk — never trust a worker report. Every commit carries `Verified-by: <cmd|skill>`. Before calling the build done, use it through its real entry point the way a user would and confirm normal use still works.
4. **3-round repair cap (off-intent goes back to Align):** fix a failing check at most 3 rounds; still red → stop uncommitted, record the failing output in `Progress`, and escalate. If verified output misses intent or nudges add slop, keep the attempt as reference, reopen Align, and rebuild cleanly.

## Implement dispatch & limits (Artefact 17 §5 + Fresh-lead handoff)

Keep teams **flat** — never nest sub-sub-agents. Run serial by default; dispatch parallel builders only when the trigger fires:

- **Context limit (~50% / ~370K on 1M):** after a green checkpoint, write `Next slice`, in-flight branches, and `Metric` into `Progress`, open one **fresh top-level thread/session** (same harness binding as Plan exit, plan-only prompt) from `.apiv/<slug>.md`, record the new thread link in `Progress`, **and stop**.
- **Parallel slices inside Implement (≥ 2 disjoint ~200+ line slices):** fan out only when ≥ 2 disjoint independent slices exist and each builder can verify its own work (`swarm-when-it-splits`); otherwise stay serial. Pin shared interfaces in `Read first`. **Size the team in the plan** (no hardcoded cap of 4): 1 builder per disjoint slice (e.g. `@s1-<area>`), plus **~1 independent Reviewer per 2–4 builders**; split into channels past ~8 workers or 2+ independent areas when the host supports it.
  - **Lead:** writes no production code, integrates one slice uncommitted, alone runs final checks and commits with `Verified-by:`.
  - **Builders:** flat siblings on isolated workspaces (`share`/`branch`), one public brief each: `TASK`, `FILES` (only those), `BAR`, `REPORT`, `no git`.
  - **Reviewer (independent):** never edits product files; inspects the real disk diff, runs the `BAR`, applies a 1-line breaking mutation + exact reverse edit, and reports pass/fail to the owning builder or Lead (3-round cap, then escalate).
  - **Board view (optional / non-native hosts):** `kem-team-board` uses `board.py init/post/watch .apiv/<slug>/board.jsonl --plan .apiv/<slug>.md` and `viz.py ... -o .apiv/<slug>/board.html` with Kem canonical names (`lead`, `builder`, `reviewer`, `monitor`, `[S1]`).
- **Swarm-aligned coordination & wake:** no lead polling. Idle workers stay `waiting` (free sleep — never kill just to pause; `kill` is permanent). Reference earlier updates by `#seq` pointers (never copy-paste diffs/summaries). Treat `@name` as a wakeup doorbell, never a CC. Start final completion posts with `[done]`. On quota exhaustion, switch the worker's model in-place instead of killing and re-adding it. Use a lightweight stall check only if the whole team goes quiet.
- **Revised plan:** if something comes up that isn't in the plan, write it into `.apiv/<slug>.md` before anyone builds it; if it is a material plan change before a fresh-lead or parallel dispatch, rerun the fresh-context four-question review (never only in chat).

## Quick recovery

| Situation | Action |
| :--- | :--- |
| Trivial task / no design choice | Skip the loop; just do it. |
| Slice mixes concerns / spans modules / can't verify alone | Stop; reopen **Plan**, split it; never push a broad slice through. |
| Fresh plan review finds gaps | Write findings into the plan, revise and re-review before Implement. |
| Slices collide on imports | Pin interfaces in `Read first`, merge, or stay serial. |
| Worker claims pass, diff drifts or test weakened | Reject from disk diff, restore test, return exact mismatch. |
| Red after 3 repair rounds | Stop uncommitted; log output in `Progress`; escalate. |
| Output misses intent | Reopen **Align**; do not patch slop. |

Provenance and vault citations live in [SOURCES.md](SOURCES.md).
