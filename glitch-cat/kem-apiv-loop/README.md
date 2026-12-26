# `kem-apiv-loop`

Pure-Markdown **Align -> Plan -> Implement -> Verify** loop grounded in Kem Glitch's creator vault (`artefact 17`, `DgpsiYcgOqp`, `DgXrTEBAGWv`, `DgkilgfATtA`).

## Files

- [`SKILL.md`](./SKILL.md) — single-screen APIV loop (skip for trivial fixes; fast default cuts disjoint vertical slices and runs ready slices in parallel, verifying finished branches in parallel before ordered `Verified-by:` Lead commits, serial only for shared-file/dependency chains per Artefact 17 §5, with independent Reviewer and swarm-aligned wake/board etiquette).
- [`SOURCES.md`](./SOURCES.md) — provenance table mapping loop mechanics to Kem's vault notes and operator decisions.
- [`scripts/plan_check.py`](./scripts/plan_check.py) — optional observe-first plan linter (defaults to `observe` mode; pass `--enforce` to block on missing required sections, unresolved review section, or >2 source-module slices).
- [`tests/test_plan_check.py`](./tests/test_plan_check.py) — unit tests for `scripts/plan_check.py`.

## Working State

Plans live gitignored at `.apiv/<slug>.md` (flat state, one file per build). Every plan passes a fresh-context four-question review before execution, cuts file-disjoint slices that dispatch in parallel when independent, commits in small vertical slices (`Verified-by:` each), and updates `Progress` per slice. Serialize only shared-file/dependency chains and batch the full repo/publish gate per merged batch. No reference trees or engine daemons required; `scripts/plan_check.py` is optional. Live board views layer from `kem-team-board`: `viz.py --watch` in a browser, or in Pi the `kem-team-board` extension widget (`/apiv use <slug>`) and `/board` TUI overlay.
