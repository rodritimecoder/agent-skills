---
name: kem-team-board
description: "Append-only shared board and standby-teammate protocol layered on top of kem-apiv-loop for parallel, multi-slice builds. Use when a reviewed .apiv/<slug>.md plan dispatches parallel slices and the harness lacks a native board."
compatibility: "Pure Markdown + zero-dependency Python 3 stdlib scripts/board.py."
---

# Kem Team Board (`kem-team-board`)

Shared append-only board and standby-teammate coordination layered directly on top of `kem-apiv-loop` (`## Implement dispatch & limits (fast parallel slices + Artefact 17 §5)`) and Artefact 17 §5 (`How it runs`).

**APIV defaults to parallel disjoint slices.** Layer this board only when a reviewed plan dispatches parallel slices and the harness lacks a native board; every extra seat pays cold-context, briefing, and inspection tax.

## When to use

- You have a reviewed `.apiv/<slug>.md` plan (fresh four-question review resolved, checked with `python3 glitch-cat/kem-apiv-loop/scripts/plan_check.py <plan.md>`).
- The work hits a parallel board limit: **≥ 2 disjoint slices** whose file owners do not overlap, or a giant multi-module project whose slices own non-overlapping files.
- `swarm-when-it-splits` readiness holds: each worker can verify its own work; otherwise stay serial.
- If slices share files, collide on imports, or fit comfortably in one session, re-cut or merge them before fan-out; run that chain serially in **APIV**.

## Explicit NOT building

- **No** daemon, background broker, or polling service.
- **No** database, server, or lock manager beyond `fcntl.flock` on one local JSONL file.
- **No** hosted dashboard, server, or web app; visuals are only the optional offline static `viz.py` HTML and the Pi-native extension (`pi-extension/`: always-on widget + `/board` TUI overlay).
- **No** copying of closed host internals or proprietary prompt text.

## Shared append-only board protocol

State lives in one gitignored append-only file: `.apiv/<slug>/board.jsonl`, operated via `scripts/board.py` (zero-dependency Python 3 stdlib):

| Command | Contract |
| :--- | :--- |
| `init <board.jsonl>` | Idempotent; creates parent dirs and file, prints `{"ok": true, "path": "<board.jsonl>"}` (exit `0`). |
| `post <board.jsonl> --from <agent> --text <msg>` | Opens `"a+"`, computes `seq = last_seq + 1` inside `LOCK_EX`, parses unique lowercase `@mentions`, sets `done = "[done]" in msg.lower()`, writes JSON line, `flush` + `os.fsync`, prints the line object (exit `0`). |
| `done <board.jsonl> [--from <agent>] [--summary <text>]` | Defaults `--from lead`, `--summary ""`; appends `"[done]"` or `"[done] <summary>"` with `done: true` inside `LOCK_EX` (exit `0`). |
| `read <board.jsonl> [--since N] [--limit N] [--mentions NAME] [--json]` | Missing file exits `2`. Acquires `LOCK_SH`. Default `--since 0`, `--limit 0` (unlimited). Returns strictly `seq > N`. `--mentions NAME` matches `@NAME` (case-insensitive) or `@all`. `--json` outputs `{"head": int, "messages": [...]}`; plain mode prints `#<seq> @<agent>: <text>`. |
| `status <board.jsonl> [--json]` | Missing file exits `2`. Acquires `LOCK_SH`. `--json` outputs `{"head": int, "total": int, "agents": [{"agent": str, "last_seq": int, "last_ts": str, "done": bool}]}` sorted by `agent`. |
| `watch <board.jsonl> [--plan <plan.md>] [--interval 1.0] [--limit 20] [--once]` | Missing board or explicit missing plan exits `2`. Polls file mtime/size and redraws head, agent states, optional plan slice checkboxes, and recent `#seq` messages (`--once` prints one frame and exits `0`). |

Optional static visual view: `python3 glitch-cat/kem-team-board/scripts/viz.py <board.jsonl> [--plan <plan.md>] [-o board.html]` renders a self-contained offline `pi-console` terminal-tile Kanban + wire board: a resizable `.pc-win` (drag corner or `1`/`2`/`3` = 80/100/120 cols) with a character-grid kanban (`to do`, `needs you`, `doing`, `check`; `○`/`●`/`◐` state glyphs; cards map from plan slices via `[S1]` / `Slice 1` tags or agent states without `--plan`), a one-line Roster summary that `o` expands into the full member table, a Posts wire (`#seq HH:MM sender → target text`, last 8 + folded earlier count) with selected Message panel (`↑↓` select, `enter` fold), and a keybar + mandatory status row; `f` toggles follow, `p` cycles filter (`anyone`/`needs`/`done`), `r` reloads. Add `--watch [--interval 1.0]` to re-render `board.html` whenever the board/plan changes while the page follows live (`[follow: on]`); zero sprites/CDN/server/form controls inside `.pc-win`.

Pi-native view: `pi-extension/` registers an always-on 2-row widget above Pi's editor for the active run (`.apiv/active` from `/apiv use <slug>`, or a single `.apiv/*.md`) and `/board [slug]` for a framed interactive TUI overlay in the `pi-console` palette. It reads `.apiv/<slug>.md` `## Slices` and `.apiv/<slug>/board.jsonl` (tolerates a missing board), polls mtime every second, and reflows kanban 4 → 2 → 1 columns by width with Roster fold-out (`o`), Posts wire + selected Message (`↑↓`/`j k` select, `enter` message, `f` follow, `p` filter, `r` reload, `q`/`esc` close), work line, keybar and mandatory status rows; non-TUI modes get a text digest. Install with `ln -sfn ~/src/my-agent-skills/glitch-cat/kem-team-board/pi-extension ~/.pi/agent/extensions/kem-team-board`.

**Board rules:**

1. **Monotonic `#seq` pointers:** cite earlier entries as `#12`, never copy-paste summaries or diffs onto the board.
2. **Directed mentions:** address only the peer(s) who act next with `@name` (use `@all` strictly for shared rules, interface changes, or stop orders).
3. **Explicit exit marker:** every finished task or handoff posts `[done]` (or uses `done`). Never leave a swarm without an exit signal.
4. **3 rounds, then a human:** cap repair/review ping-pong at 3 rounds. Still red after round 3 → stop uncommitted, post the failing output and `#seq`, and escalate to a human.

## Standby teammate roles

Keep teams flat — never nest sub-sub-agents.

| Role | Owns & does | Must NOT |
| :--- | :--- | :--- |
| **Lead** | Owns `.apiv/<slug>.md`, dispatches disjoint briefs, runs deterministic gates and slice checks, writes `Verified-by:` commits, updates `Progress`, publishes when verified. | Write production code or accept worker reports without inspecting disk. |
| **Builders** | One isolated workspace (`worktree`/`share`) per builder. Brief specifies: `TASK`, `FILES` (only those), `BAR`, `REPORT`, `no git`. Report concise `#seq` + bar result. | Edit unlisted files, run `git`, push, or weaken tests. |
| **Reviewer** (independent) | Reads the actual diff on disk, runs the runnable `BAR`, applies a 1-line breaking mutation to confirm the test goes red, restores with the exact reverse edit, and posts verdict with evidence. | Edit source permanently, self-verify own changes, or trust summaries. |
| **Monitor** (optional) | Lightweight stall check only when a whole run goes quiet; posts once to nudge the single member blocking progress. | Poll in a tight loop or reassign work. |

## Deterministic gates under the board

Prose rules drift; enforce gates in code before committing a slice:

- `guard-hooks check-comments --diff /dev/stdin` on staged diffs (block AI comment slop).
- `python3 glitch-cat/kem-no-comments/scripts/comment_census.py gate . --baseline .kem-no-comments-baseline.json` (comment ceiling).
- Repo `ci_gate` / `scripts/after-skill-change.sh` when changing skills.

All commits are made **solely by the Lead** with `Verified-by: <cmd|skill>`.

## Per-harness wake bindings

Be honest about what each host provides — do not fake zero-cost waits where none exist:

| Harness | Wake / standby mechanism | Board usage |
| :--- | :--- | :--- |
| **Antigravity** | Native `/swarm` with real zero-cost `swarm_wait` (parks asleep until `@name`/`@all` or background task completion). | Native board is primary; `scripts/board.py` optional for portable artifacts in `.apiv/<slug>/board.jsonl`. |
| **T3 Code** | `delegate_task` async + `isolation:"worktree"` completion wakes + `t3_thread_send` for warm follow-ups. | Use `scripts/board.py` for shared `#seq` state, `@mentions`, and `status`/`done` across sibling worktrees. |
| **OpenCode / Claude Code** | Background / resumable sessions (no native zero-cost board sleep). | Use `scripts/board.py` as the shared append-only ledger; Lead checks `read --since` / `status` only on completion callbacks or explicit resume. |

## Quick recovery

| Situation | Action |
| :--- | :--- |
| Slices share files or collide on imports | Stop; pin interfaces in `Read first`, merge slices, or fall back to serial **APIV**. |
| Worker claims pass, diff drifts or test weakened | Reject from actual disk diff, restore test, return exact mismatch by `#seq`. |
| Missing `board.jsonl` on `read`/`status` (exit `2`) | Run `scripts/board.py init .apiv/<slug>/board.jsonl` before dispatching. |
| Still red after 3 repair rounds | Stop uncommitted; log failing command + `#seq` in `Progress`; escalate to human. |
| Whole team goes quiet | Optional Monitor checks `status` once and pings the single blocking `@name`. |

Provenance and vault citations live in [SOURCES.md](SOURCES.md).
