# Provenance — `kem-mrsi-loop`

Single home for vault sources, verbatim quotes, and the distinction between what Kem Glitch showed and what this skill models locally. `SKILL.md` `description` carries zero provenance or reel IDs.

## Source artifacts

| Kind | Id / Path | Date | Vault link |
| :--- | :--- | :--- | :--- |
| Reel — Performance optimization: measure, rank, split, improve | `DhdMSgPtvgn` | 2026-12-27 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-27_video_by_kem_glitch_DhdMSgPtvgn/notes.md` |
| Reel — Agent Observability: Traces, Debugging, and Evaluation | `DgIQsbqNxdf` | 2026-11-24 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-24_video_by_kem_glitch_DgIQsbqNxdf/notes.md` |
| Reel — Hill-Climbing Loops: How to Set Them Up Properly | `DfUt_qCNo9c` | 2026-11-04 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-04_hill_climbing_loops_lets_begin_DfUt_qCNo9c/notes.md` |
| Reel — The Verification Stack | `DgXrTEBAGWv` | 2026-11-30 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv/notes.md` |
| Reel — Swarm the Planet | `DhNvRPGt7Aq` | 2026-12-21 | `/run/media/rodri/AI/creator-vault/kem_glitch/2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq/notes.md` |

## Shown in Kem's sources

| Element | Verbatim quote | Source |
| :--- | :--- | :--- |
| Four-step process | *"To get there, you need a process and it's four steps which are measure, rank, split and improve."* | `DhdMSgPtvgn` [01:24] |
| Simple table suffices | *"You've probably seen you know people using flame graphs for this, but it's a simple table that's fine."* | `DhdMSgPtvgn` [01:24] |
| Bottleneck-first ranking | *"Second, you rank those steps slowest first, and that's because the system is only as fast as its bottle neck, so that's where you start."* | `DhdMSgPtvgn` [01:45] |
| Parallel fixes, serial tests under lead | *"The third step is splitting the work where each bottle neck goes to its own sub-agent so the fixes can happen in parallel, we could use those tokens, right?"* / *"The tests, however, have to run one at a time, otherwise they affect each other's performance. So you need a lead agent to manage it all."* | `DhdMSgPtvgn` [01:45]–[02:06] |
| Monotonic hill-climb loop | *"Make one change, measure it, and only keep it if it's faster and nothing broke, and go again until it stops getting faster."* | `DhdMSgPtvgn` [02:06] |
| Audit older-model builds | *"So while you've got the tokens, go back over what you've built [UH] with the older models, whether that be skills, scripts or features in your software, find the slowest parts, measure them and fix them."* | `DhdMSgPtvgn` [02:27] |

## Modeled here

| Choice | Basis & reason |
| :--- | :--- |
| **Single stdlib `scripts/mrsi.py` CLI** | `code-decides`, `foundations-over-shiny-objects`: replaces ad-hoc shell timers and prose checklists with one zero-dependency ledger CLI (`measure`, `ingest`, `rank`, `gate`). |
| **`median_ms * frequency` ranking score** | Models bottleneck impact when a fast command runs many times per workflow; defaults `frequency = 1`. |
| **Exclusive `<ledger>.lock` (`fcntl.flock`)** | Code-enforced serialization of performance runs so parallel workers cannot contaminate timings. |
| **Wobble spread check (`wobble_pct`, interval overlap)** | Operationalizes `DfUt_qCNo9c` wobble test via `--repeat` spread and non-overlapping run ranges when wobbling (`fix-the-measuring-not-the-results`). |
| **Reusing `kem-observe` and `kem-apiv-loop`** | Avoids duplicating trace storage/capture or parallel slice boards (`context-is-a-budget`); `ingest` consumes `kem-observe --json` read-side. |
| **No-comments code hygiene** | Follows `kem-no-comments` and the repo `check-comments` pre-commit gate. |
