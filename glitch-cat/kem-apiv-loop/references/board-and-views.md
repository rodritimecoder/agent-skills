# `kem-apiv-loop` — Optional Shared Board, Views, and Wake Bindings

Detailed reference extracted verbatim from [`../SKILL.md`](../SKILL.md) to keep the JIT-loaded skill body under the 10,000-character loader budget.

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

## Detailed Implement Role Notes

- **Lead:** writes no production code, pulls pre-verified green diffs in dependency order, alone runs the batch gate and commits each slice with `Verified-by:` (batches the full repo/publish gate per merged batch instead of re-running it per slice).
- **Builders:** flat siblings on isolated workspaces (`share`/`branch`), one public brief each: `TASK`, `FILES` (only those), `BAR`, `REPORT`, `no git` (generate from a slice with `python3 glitch-cat/kem-apiv-loop/scripts/brief.py .apiv/<slug>.md --slice <N>`). Brief only verified paths/facts (state unknowns instead of inventing workarounds), name only tools the worker actually has, and skip redundant read-only scouting waves when slice authors already read their own files (scout only to decide the split).
- **Reviewer (independent):** never edits product files; pre-spawned or dispatched as each slice finishes, inspects the builder's `share`/`branch` disk diff **in parallel** (never queued serially behind the Lead checkout), runs the `BAR`, applies a 1-line breaking mutation + exact reverse edit, and pings only the owning builder on red (3-round cap), waking the Lead only on pass, blocker, or escalation.
- **Board view (optional / non-native hosts):** `scripts/board.py init/post/watch .apiv/<slug>/board.jsonl --plan .apiv/<slug>.md` and `scripts/viz.py ... --watch -o .apiv/<slug>/board.html` (browser live tile) with Kem canonical names (`lead`, `builder`, `reviewer`, `monitor`, `[S1]`). In Pi, `/apiv use <slug>` pins the run, `pi-extension/` shows a live widget above the editor, and `/board` opens the full TUI overlay (`↑↓`/`enter`/`f`/`p`/`o`/`r`/`q`).
