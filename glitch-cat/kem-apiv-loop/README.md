# `kem-apiv-loop`

Pure-Markdown **Align -> Plan -> Implement -> Verify** loop grounded in Kem Glitch's creator vault (`artefact 17`, `DgpsiYcgOqp`, `DgXrTEBAGWv`, `DgkilgfATtA`).

## Files

- [`SKILL.md`](./SKILL.md) — single-screen APIV loop (`Direct` for trivial fixes; one `APIV` loop — serial by default, parallel inside Implement per Artefact 17 §5 when slices are disjoint and self-verifiable, with independent Verifier and swarm-aligned wake/board etiquette).
- [`SOURCES.md`](./SOURCES.md) — provenance table mapping loop mechanics to Kem's vault notes and operator decisions.
- [`scripts/plan_check.py`](./scripts/plan_check.py) — optional observe-first plan linter (defaults to `observe` mode; pass `--enforce` to block on missing required sections, unresolved review section, or >2 source-module slices).
- [`tests/test_plan_check.py`](./tests/test_plan_check.py) — unit tests for `scripts/plan_check.py`.

## Working State

Plans live gitignored at `.apiv/<slug>.md` (flat state, one file per build). Every plan passes a fresh-context four-question review before execution, commits in small vertical slices (`Verified-by:` each), and updates `Progress` per slice. No reference trees or engine daemons required; `scripts/plan_check.py` is optional.
