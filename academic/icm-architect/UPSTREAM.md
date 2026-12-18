# Upstream sync

Base: [RinDig/icm-architect](https://github.com/RinDig/icm-architect) commit `8bc2f56` (merge of `any-harness`, 2026-10-23).
Synced: 2026-11-05.

Upstream files are copied verbatim. Everything below is local and must be re-applied (or deliberately dropped) after the next upstream merge.

## Local files

| Path | What it is |
|---|---|
| `references/agentic-factory.md` | Local sixth form: Kem Glitch's six-phase loop as folders. Upstream has five forms. |
| `references/examples/` | Five worked workspaces (course decks, script-to-animation, voice-driven animation, workspace-builder, system-map of a code project). Never in upstream. |
| `references/method-paper.md` | Long-form notes on arXiv:2603.16021. |
| `references/reference-integrity.md` | Move-safety checklist. Upstream folded the short version into Restructure mode; the examples still link this file. |
| `references/jake-mode.md` | Boundary notes from Jake Van Clief (KLRIjQHptxo): dissolve, navigate, borrow, sync-first, steer taste. Companion only, reachable solely from `SKILL.md` References; no standalone trigger. |
| `assets/templates/agentic-factory/` | Whole workspace starter for the Agentic factory. `entry.md` is copied to `AGENTS.md` by the CLI. |
| `assets/templates/jake-brand/`, `assets/templates/jake-cohort/` | Jake-mode starter trees copied by `scripts/jake_init.py`. |
| `assets/templates/kem-contract.md` | `Actor` / `Step type` / `Proof`, plus the Kem rules around gates. |
| `scripts/icm_architect.py` | `init` / `validate` / `doctor` / `map`, plus optional graph memory. |
| `scripts/jake_init.py` | Jake-mode `brand` / `cohort` starter scaffolder (copies `assets/templates/jake-*/`). Companion only; run from this skill. |
| `scripts/jake_audit.py` | Jake-mode delivery-factory lint (entry size/pointers, borrow-layer, taste gates, sync info). |
| `tests/test_icm_architect.py` | CLI tests. |
| `tests/test_jake_mode.py` | Jake-mode scaffold/audit tests. |

## Edits inside upstream files

- `SKILL.md`
  - Forms table: one extra row for the Agentic factory.
  - Restructure step 4: pointer to `references/reference-integrity.md`.
  - Walk test: one extra check — a `check.md` older than its input marks the stage `STALE`.
  - Guardrails: one extra bullet, anti-patterns seen in the wild.
  - Available scripts: one extra bullet for `scripts/jake_init.py` / `scripts/jake_audit.py`.
  - Build steps 2 and 4: Jake-mode gate hooks (dissolve question; borrow scan + taste points).
  - References: one bullet for `references/jake-mode.md` (gated companion).
  - `## Local extensions` section at the end, including the Jake-mode delivery factory.
- `README.md`: rewritten; upstream install table kept, local extensions documented.
- `scripts/icm_architect.py`: accepts both `## Check` and the older `## Human check`; scaffolds `## Check`; copies the factory's `entry.md` to `AGENTS.md`.

## Deliberately dropped

- `references/build-mode.md`, `restructure-mode.md`, `walk-test.md`, `guardrails.md`: upstream moved this prose into `SKILL.md` and `references/core.md`.
- `assets/templates/AGENTS.md`, `node.md`, `schema.md`: replaced by upstream's `entry.md`, `context-map-node.md`, `context-map-schema.md`. `entry.md` also stops a harness auto-loading a template as instructions.
