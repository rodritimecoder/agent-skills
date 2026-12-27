---
name: kem-apiv-loop
description: "APIV loop for multi-step changes; parallel slice build and branch verify."
compatibility: "Pure Markdown procedure + optional Python 3 stdlib board scripts."
---

# Kem APIV Loop (`kem-apiv-loop`)

**Align → Plan → Implement → Verify** in one lean loop. One gitignored plan file (`.apiv/<slug>.md`) holds all state; sessions are disposable.

## When to run it

One loop, one plan (`.apiv/<slug>.md`). Skip it for trivial fixes, 1-file edits, or quick questions with no design choice. For multi-step features, refactors, or external CLI/API/UI boundaries, cut thin vertical slices with non-overlapping file ownership and run every ready slice in parallel from `t = 0` — **the fast default**. Serialize only slices that share a file or depend on another slice's output; never serialize disjoint slices to keep prompt cache warm. `swarm-when-it-splits` bounds fan-out to truly independent, self-verifiable work; a reviewed plan already has that split, so dispatch all its disjoint slices at once. Use the optional shared board below only when a harness lacks a native board or you want portable `board.jsonl`/`viz.py`.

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

**Slice contract:** each slice is one vertical checkpoint: it works on its own, owns only the files it lists, names the bar that proves it, and ends in one `Verified-by:` commit. Split any slice that mixes concerns or spans more than a couple of source modules (or ~300 production lines, tests excluded); if it cannot be verified alone, it is not a slice.

## Four hard invariants

1. **Align → Plan → Fresh-thread handoff:**
   - **Align:** pin what you are building, what you are **NOT** building, and the `Metric` first. Ask once: *"What is the 10× / delete-90% version of this?"* (`N/A` if genuinely a small fix); treat any 10× spike as ore and distil only clean, high-leverage changes into the deliverable. Probe external runtime contracts from real source or a bounded ≤ 30 s command. Exit only on an own-words restatement + human sign-off.
   - **Plan review:** before any code, a fresh-context reviewer reads `.apiv/<slug>.md` itself and checks four questions — serves the goal, complete, safe, buildable first time — plus the slice contract. Write every finding into `.apiv/<slug>.md` and resolve it before Implement. Optional: `python3 glitch-cat/kem-apiv-loop/scripts/plan_check.py <plan.md>` (`observe` default; `--enforce` blocks on missing sections, unresolved review, >2 source-module slices, `parallel_file_overlap` across `parallel: yes` slices, missing `bar`, and missing `## Proof`; `--strict` enforces `bar` and `## Proof` on serial plans too).
   - **Plan exit:** once review is clean, automatically open a **fresh top-level thread/session** via the active harness binding (not a child subagent, unless no top-level primitive exists) in the same project checkout — never ask the user to copy-paste. Pass a short plan-only prompt (no second spec inline): read `.apiv/<slug>.md`, follow `How it runs:`, run each slice's bar, commit `Verified-by:`, log evidence in `Progress`, and advance only from a green commit. Record the new thread link in `Progress`, **and stop** — never build in the planning context.
2. **Real entry first:** when integrating with an external runtime, CLI, API, or UI, Slice 1 is a bounded walking skeleton against the real entry point (`timeout -k`, full log on disk). Never rely on mocks alone.
3. **Proof that can fail:**
   - **Checks & mutation:** prefer E2E, property, or differential checks; never weaken a test to make it pass. Before trusting a test, apply a 1-line breaking change to verify it goes red, then undo with the exact reverse edit (never reset files; use a throwaway copy only if the tree is dirty/huge).
   - **Disk & commits:** inspect actual files on disk — never trust a builder report. Every commit carries `Verified-by: <cmd|skill>`.
   - **User walkthrough:** before calling the build done, use it through its real entry point as a user would and confirm normal use still works.
4. **3-round repair cap (off-intent → Align):** fix a failing check at most 3 rounds; still red → stop uncommitted, log the failing output in `Progress`, and escalate. If verified output misses intent or nudges add slop, keep the attempt as reference, reopen Align, and rebuild cleanly.

## Implement dispatch & limits (fast parallel slices + Artefact 17 §5)

Keep teams **flat** — never nest sub-sub-agents. **Default to the fast path: parallel disjoint slices.** Re-split before dispatch until every slice is file-disjoint and self-verifiable; at Implement, launch every ready slice in one batch at `t = 0` (one builder per slice, each in its own worktree/isolated checkout), refill as slots free, and integrate/commit in dependency order. Serialize only a slice that shares a file or depends on another slice — never an independent one; small disjoint slices are still worth parallelizing. Run each slice's focused bar in its workspace, and run the full repo/publish gate once per merged batch, not after every slice.

- **Context limit (~50% / ~370K on 1M):** after a green checkpoint, write `Next slice`, in-flight branches, and `Metric` into `Progress`, open one **fresh top-level thread/session** (same harness binding as Plan exit, plan-only prompt) from `.apiv/<slug>.md`, record the new thread link in `Progress`, **and stop**.
- **Parallel slice fan-out (default):** the trigger is ≥ 2 ready slices marked `parallel: yes` — no `200+` line threshold. Fan out every ready slice at once (`swarm-when-it-splits` still requires each slice verify its own work). Pin shared interfaces in `Read first`. **Size the team in the plan** (no hardcoded cap of 4): 1 builder per disjoint slice (e.g. `@s1-<area>`), plus **~1 independent Reviewer per 2–4 builders**; split into channels past ~8 workers or 2+ independent areas when the host supports it.
  - **Lead:** writes no production code, pulls pre-verified green diffs in dependency order, alone runs the batch gate and commits each slice with `Verified-by:` (batches the full repo/publish gate per merged batch instead of re-running it per slice).
  - **Builders:** flat siblings on isolated workspaces (`share`/`branch`), one public brief each: `TASK`, `FILES` (only those), `BAR`, `REPORT`, `no git` (generate from a slice with `python3 glitch-cat/kem-apiv-loop/scripts/brief.py .apiv/<slug>.md --slice <N>`). Brief only verified paths/facts (state unknowns instead of inventing workarounds), name only tools the worker actually has, and skip redundant read-only scouting waves when slice authors already read their own files (scout only to decide the split).
  - **Reviewer (independent):** never edits product files; pre-spawned or dispatched as each slice finishes, inspects the builder's `share`/`branch` disk diff **in parallel** (never queued serially behind the Lead checkout), runs the `BAR`, applies a 1-line breaking mutation + exact reverse edit, and pings only the owning builder on red (3-round cap), waking the Lead only on pass, blocker, or escalation.
  - **Board view (optional / non-native hosts):** `scripts/board.py init/post/watch .apiv/<slug>/board.jsonl --plan .apiv/<slug>.md` and `scripts/viz.py ... --watch -o .apiv/<slug>/board.html` (browser live tile) with Kem canonical names (`lead`, `builder`, `reviewer`, `monitor`, `[S1]`). In Pi, `/apiv use <slug>` pins the run, `pi-extension/` shows a live widget above the editor, and `/board` opens the full TUI overlay (`↑↓`/`enter`/`f`/`p`/`o`/`r`/`q`).
- **Swarm-aligned coordination & wake:** no lead polling. Idle workers stay `waiting` (free sleep — never kill just to pause; `kill` is permanent). Reference earlier updates by `#seq` pointers (never copy-paste diffs/summaries). Treat `@name` as a wakeup doorbell, never a CC (during repair rounds, builder and reviewer `@mention` only each other). Start final completion posts with `[done]`, and post the Lead's final `[done] <summary>` with **no `@`** so any stall monitor goes dormant. On quota exhaustion, switch the worker's model in-place instead of killing and re-adding it. Use a lightweight stall check only if the whole team goes quiet.
- **Revised plan:** if something comes up that isn't in the plan, write it into `.apiv/<slug>.md` before anyone builds it; if it is a material plan change before a fresh-lead or parallel dispatch, rerun the fresh-context four-question review (never only in chat).

## Optional shared board (non-native hosts)

Layer this append-only board only when a reviewed `.apiv/<slug>.md` plan dispatches parallel slices and the harness lacks a native board (or you want portable `board.jsonl`/`viz.py`). No daemon, database, or server: one gitignored `.apiv/<slug>/board.jsonl` guarded by `fcntl.flock` + `os.fsync`. Readiness: ≥ 2 file-disjoint slices and each worker can verify its own work (`swarm-when-it-splits`); otherwise stay serial.

| Command (`glitch-cat/kem-apiv-loop/scripts/board.py`) | Contract |
| :--- | :--- |
| `init <board.jsonl>` | Idempotent (`O_NOFOLLOW`, `0600`); creates parent dirs and file, prints `{"ok": true, "path": "<board.jsonl>", "head": int}` (exit `0`). |
| `post <board.jsonl> --from <agent> --text <msg>` | `LOCK_EX`, `seq = last_seq + 1`, email-safe lowercase `@mentions`, `done = "[done]" in msg.lower()`, `flush` + `os.fsync`, prints the line object (exit `0`; rejects empty `--from`/`--text` with exit `2`). |
| `done <board.jsonl> [--from <agent>] [--summary <text>]` | Defaults `--from lead`, `--summary ""`; appends `[done]` / `[done] <summary>` with `done: true` (exit `0`). |
| `read <board.jsonl> [--since N] [--limit N] [--max-chars N] [--all] [--mentions NAME] [--json]` | Missing file exits `2`; symlink/corrupt JSONL exits `1`; `LOCK_SH`; bounded tail default (`--limit 20`, `--max-chars 4000`, `--all` disables limit); `--since > 0` reads forward; `--mentions` matches `@NAME` or `@all`; `--json` → `{"head", "total", "matched", "truncated", "path", "messages"}`. |
| `status <board.jsonl> [--json]` | Missing file exits `2`; symlink/corrupt JSONL exits `1`; `LOCK_SH`; `--json` → `{"head", "total", "agents": [{"agent", "last_seq", "last_ts", "done", "unanswered_mentions"}], "unanswered_total", "waiting_on"}`. |
| `stall <board.jsonl> [--plan <plan.md>] [--json]` | Deterministic zero-token stall check (`circular_wait`, `unanswered_mention`, `unaddressed_result`, `idle_unfinished`, `dormant`). Exits `0` healthy/dormant, `1` stalled/corrupt/symlink, `2` missing board/plan. |
| `watch <board.jsonl> [--plan <plan.md>] [--interval 1.0] [--limit 20] [--once]` | Missing board or explicit missing plan exits `2`; polls mtime/size and redraws head, agent states, plan checkboxes, and recent `#seq` messages. |

**Board rules:** (1) cite earlier entries as `#seq` pointers, never copy-paste summaries or diffs; (2) `@name` only peers who act next (`@all` strictly for shared rules, interface changes, or stop orders); (3) every finished task or handoff posts `[done]` (Lead's final `[done] <summary>` carries **no `@`**); (4) 3 repair rounds, then stop uncommitted and escalate to a human.

**Live views:** `python3 glitch-cat/kem-apiv-loop/scripts/viz.py <board.jsonl> [--plan .apiv/<slug>.md] [-o board.html] [--watch [--interval 1.0]]` renders a self-contained offline `pi-console` terminal-tile Kanban + Posts wire (resizable `.pc-win`, `1`/`2`/`3` = 80/100/120 cols, roster `o`, `↑↓`/`enter`/`f`/`p`/`r`). `pi-extension/` adds the Pi-native always-on 2-row widget and `/board [slug]` TUI overlay, reading `.apiv/active`, `.apiv/<slug>.md`, and `.apiv/<slug>/board.jsonl`; install with `ln -sfn ~/src/my-agent-skills/glitch-cat/kem-apiv-loop/pi-extension ~/.pi/agent/extensions/kem-team-board`.

**Optional structured state CLI:** `apiv` (`glitch-cat/kem-apiv-loop/bin/apiv` -> `scripts/apiv.py`) manages `.apiv/active` and `.apiv/<slug>/state.json` (`init`, `active`, `status`, `phase`, `slice`, `pid`, `brief`, `board`, `project`, `check`, `close`) on top of `plan_check.py` and `board.py`. `init` reuses an existing flat `.apiv/<slug>.md` (else scaffolds `.apiv/<slug>/plan.md`); `phase implement` and `check` read `.apiv/<slug>/plan.md` then `.apiv/<slug>.md`; `close` checks `.apiv/<slug>/verify.json` then `.verify/pass.json`.

**Deterministic gates under the board:** `guard-hooks check-comments --diff /dev/stdin`, `python3 glitch-cat/kem-no-comments/scripts/comment_census.py gate . --baseline .kem-no-comments-baseline.json`, and repo `ci_gate` / `scripts/after-skill-change.sh`. Prose rules drift; only the Lead commits, with `Verified-by: <cmd|skill>`.

**Per-harness wake bindings** (do not fake zero-cost waits where none exist):

| Harness | Wake / standby mechanism | Board usage |
| :--- | :--- | :--- |
| **Antigravity** | Native `/swarm` with real zero-cost `swarm_wait` (parks asleep until `@name`/`@all` or background task completion). | Native board is primary; `board.py` optional for portable `.apiv/<slug>/board.jsonl`. |
| **T3 Code** | `delegate_task` async + `isolation:"worktree"` completion wakes + `t3_thread_send` for warm follow-ups. | Use `board.py` for shared `#seq` state, `@mentions`, `status`/`done` across sibling worktrees. |
| **OpenCode / Claude Code** | Background / resumable sessions (no native zero-cost board sleep). | Use `board.py` as append-only ledger; Lead checks `read --since` / `status` on completion callbacks or explicit resume. |

## Quick recovery

| Situation | Action |
| :--- | :--- |
| Trivial task / no design choice | Skip the loop; just do it. |
| Slice mixes concerns / spans modules / can't verify alone | Stop; reopen **Plan**, split it; never push a broad slice through. |
| Fresh plan review finds gaps | Write findings into the plan, revise and re-review before Implement. |
| Slices collide on imports | Pin interfaces in `Read first`, merge, or stay serial. |
| Plan marks ≥ 2 disjoint slices `parallel: no` | Re-cut file ownership and dispatch them together; serialize only real dependencies or shared files. |
| Worker claims pass, diff drifts or test weakened | Reject from disk diff, restore test, return exact mismatch. |
| Red after 3 repair rounds | Stop uncommitted; log output in `Progress`; escalate. |
| Missing `board.jsonl` on `read`/`status` (exit `2`) | Run `scripts/board.py init .apiv/<slug>/board.jsonl` before dispatching. |
| Whole team goes quiet | Optional Monitor checks `status` once and pings the single blocking `@name`. |
| Output misses intent | Reopen **Align**; do not patch slop. |

Provenance and vault citations live in [SOURCES.md](SOURCES.md).
