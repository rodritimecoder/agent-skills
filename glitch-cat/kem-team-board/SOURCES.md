# Provenance — `kem-team-board`

Single home for vault citations and the boundary between source concepts and what this skill models locally. Clean-room implementation: zero proprietary prompt text or closed host code is copied. `SKILL.md` `description` carries no provenance or reel IDs.

---

## Source artifacts

| Kind | Id / Path | Date | Vault link |
| :--- | :--- | :--- | :--- |
| Written artefact 17 — *The planning skill* (§5 Lead / strict brief / `no git` / half-context stop) | Broadcast-channel capture | 2026-11-23 | `/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/17_the_planning_skill/notes.md` ([artefact.txt](/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/17_the_planning_skill/artefact.txt)) |
| Written artefact 12 — *The Team Board — subagents or a team?* | Artefact 12 | 2026-10-25 | `/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/12_team_board/notes.md` ([artefact.txt](/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/12_team_board/artefact.txt)) |
| Written artefact 03 — *The Astra Swarm — twelve agents, one board, nobody in charge* | Artefact 03 | 2026-10-25 | `/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/03_astra_swarm/notes.md` ([artefact.txt](/run/media/rodri/AI/creator-vault/kem_glitch/artefacts/03_astra_swarm/artefact.txt)) |
| Reel — Glitch Orchestra: Conductor Rotation | `DeEyZPEtkyH` | 2026-10-04 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-10-04_glitch_orchestra_conductor_rotation_DeEyZPEtkyH/notes.md` |
| Reel — The Verification Stack (`3 ROUNDS, THEN A PERSON`, never mark own work) | `DgXrTEBAGWv` | 2026-11-30 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv/notes.md` |
| Reel — Demystifying orchestration (sequential / parallel / conditional; worktrees, claims, simplest control) | `DerYoQDt8nI` | 2026-10-21 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-10-19_demystifying_orchestration_DerYoQDt8nI/notes.md` |
| Video — Agent Teams vs Software Factories: What Comes Next *(Ray Amjad — non-Kem source)* | `CmmrdJwji-Y` | 2026-11-25 | `/run/media/rodri/AI/creator-vault/ray_amjad/2026-11-25_agent_teams_vs_software_factories_what_comes_next_CmmrdJwji-Y/notes.md` |
| Reel — Swarm the Planet (split test, team readiness, trust ladder) | `DhNvRPGt7Aq` | 2026-12-21 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq/notes.md` |

---

## Concepts drawn from vault sources

| Concept | Source |
| :--- | :--- |
| Lead writes no code; strict brief (`TASK`, `FILES`, `BAR`, `REPORT`, `no git`); Lead alone runs checks & commits; half-context stop | `17_the_planning_skill` §5 |
| Subagents return a result vs teammates as shared-list sessions that coordinate directly | `12_team_board` |
| Communication unlocks parallel swarms, and an explicit exit / stop condition is mandatory | `03_astra_swarm` |
| Fresh-session conductor/pane rotation over lossy compaction; shared board state on disk | `DeEyZPEtkyH` |
| Independent verification, never marking own work, mutation proof, `3 ROUNDS, THEN A PERSON` cap | `DgXrTEBAGWv` |
| Parallel disjoint worktrees and running the simplest orchestration shape as the control | `DerYoQDt8nI` |
| Agent teams (coordinated sessions) vs code-defined, continuously measured software factories | `ray_amjad/.../CmmrdJwji-Y` |
| Swarm readiness: job splits into small independent pieces of unknown count; CPU/memory/tokens/sandbox/test cost per agent; agents verify their own work up the trust ladder | `DhNvRPGt7Aq` [00:45], [01:30], [01:56] |

---

## Modeled here (operator-directed; zero proprietary code copied)

| Component | Basis & status |
| :--- | :--- |
| **`scripts/board.py` & `tests/test_board.py`** | Modeled/operator-directed zero-dependency Python 3 stdlib CLI (`init`, `post`, `read`, `status`, `done`) over `.apiv/<slug>/board.jsonl` with `fcntl.flock` (`LOCK_EX` + `os.fsync` writes, `LOCK_SH` reads), monotonic `seq`, lowercase `@mentions`/`@all`, and `[done]` flags. Not a copy of any vault or host code. |
| **Pinned JSON schemas (`read --json`, `status --json`) and exit `2` on missing file** | Operator-directed contract pinned during §7 plan review so parallel builders agree on the first run. |
| **Per-harness wake bindings table** (Antigravity `/swarm` + `swarm_wait`, T3 Code `delegate_task` + `isolation:"worktree"` + `t3_thread_send`, OpenCode / Claude Code background/resumable sessions) | Modeled/operator-directed honesty mapping describing real host primitives as of 2026-12-22; no closed host internals copied. |
| **Deterministic gates under the board** (`guard-hooks check-comments`, `comment_census`, `ci_gate`) | Local repo governance hooks layered under the team board protocol. |
| **Team-board readiness in `## When to use`** (`SKILL.md`) | **Modeled here** from `DhNvRPGt7Aq` [00:45], [01:30], [01:56]: use the board only when the work splits into small independent pieces and each worker can verify its own work; otherwise stay Solo/serial. (2026-12-23: APIV defaults to parallel disjoint slices; this board is the portable fallback when the harness lacks a native board, and serial stays only for shared-file/dependency chains.) |
| **`pi-extension/` always-on widget + `/board` TUI overlay** | **Modeled — operator-directed 2026-12-24:** render the same Option 2 `pi-console` board (kanban, roster fold-out, Posts wire + Message, keybar/status) natively inside Pi, resolving the active run from `.apiv/active` (set by `/apiv use`) and polling `board.jsonl`/plan mtime; operator supplied `pi-swarm-demo.mp4` as the reference TUI layout. Zero closed host code or prompt text copied. |
| **`scripts/viz.py` Option 2 HTML + `--watch`** | **Modeled — operator-directed 2026-12-24:** selected from three gated mockups; pi-console tokens/primitives only, resizable tile, live rerender loop; zero sprites/CDN/server. |
