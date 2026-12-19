---
name: kem-icm
description: >
  Audit and safely patch an existing code repo or skill into ICM routing and
  Kem 6-tier compliance (step tags, trace proof, verify-for-real, fresh judge,
  prune, hooks, and read-only comment census with ratchet baseline). Use for
  "kem-icm this", "fix up this repo", "audit this skill", "ICM routing",
  "docs drift", "tag my SKILL.md", or "add readme-check to this repo". Not for
  building/restructuring knowledge workspaces (icm-architect) or blindly
  deleting source comments (kem-no-comments).
compatibility: "Requires Python 3.10+. Stdlib only. Composes tag_steps, comment_census, guard-hooks, verification, and kem-observe."
---

# Kem ICM (`kem-icm`)

Unifies `repo-fixup` (ICM routing + docs drift) and `kem-skill-fix` (Kem's
six-tier audit/apply/state pipeline) under one safe-auto owner, with a
read-only comment census leg (`comment_census.py`) that measures and ratchets
without ever auto-deleting source comments.

## Step map (D/P/H)

- [D] Audit routing, 6-tier skill checks, and comment census — `scripts/kem_icm.py audit <repo>`
- [D] Underlying ICM routing audit — `scripts/audit.py <repo>`
- [D] Underlying 6-tier SKILL.md audit/apply/state — `scripts/skill_fix.py`
- [D] Safe-auto mechanical apply (dry-run default) — `scripts/kem_icm.py apply <repo>` (pass `--write` to apply)
- [P] Decide prose/tag/prune changes (or delegate comment cleanup to `kem-no-comments`)
- [H] Operator sign-off before `--write`, folder moves, or source edits

## Run it

```bash
python3 glitch-cat/kem-icm/scripts/kem_icm.py audit <repo> [--skill PATH] [--json] [--observe] [--no-trace] [--no-verify]
python3 glitch-cat/kem-icm/scripts/kem_icm.py apply <repo> [--pointers] [--write-comment-baseline] [--skill PATH --decisions <json>] [--write] [--json]
python3 glitch-cat/kem-icm/scripts/audit.py <repo> [--json] [--observe]
python3 glitch-cat/kem-icm/scripts/skill_fix.py audit <SKILL.md>... [--strict] [--strict-tiers] [--json]
python3 glitch-cat/kem-icm/scripts/skill_fix.py apply <SKILL.md> --decisions <json> [--write]
python3 glitch-cat/kem-icm/scripts/skill_fix.py state <SKILL.md> [--json]
```

Exit codes: `0` clean or warnings only (or `--observe`), `1` error-severity
findings / aborted apply, `2` fatal usage error.

## Repo auto-detection

- **Plain code repo** (no non-archived `SKILL.md`): runs ICM routing checks
  (`AGENTS.md` ≤60 lines + map paths exist, 1-line `GEMINI.md`/`CLAUDE.md`
  pointers, single `CONTEXT.md` owner, `README.md` face + relative links,
  `readme-check.json`, `.apiv/` gitignore), tier `3A` `hook_audit`, `.verify/` /
  `REVIEW.md` presence, and read-only comment census.
- **Skills repo** (non-archived `SKILL.md` found or `--skill` supplied): adds
  full 6-tier `skill_fix.py audit` — `1B` `[D]/[P]/[H]` tags, `1A`
  `kem-observe` trace, `2B` verify-for-real, `2A` fresh judge, `3B` stale ref
  prune, `3A` hooks.

## Safe-auto contract

`apply` is **`--dry-run` by default** and only writes mechanical files when
`--write` is passed:

1. `readme-check.json` (plain or skills template from `assets/`) if missing.
2. `GEMINI.md` / `CLAUDE.md` one-line `@AGENTS.md` pointer stubs if missing
   (when both are absent or `--pointers` is passed). Never overwrites existing
   files.
3. `.apiv/` appended to `.gitignore` if `.apiv/` exists and is unignored.
4. `.kem-no-comments-baseline.json` ratchet baseline when
   `--write-comment-baseline` is passed.
5. Explicit `decisions.json` forwarded to `skill_fix.py apply` (requires
   `--skill`).

`kem-icm` **never**:
- deletes or rewrites source comments automatically (delegate to
  `kem-no-comments` so a fresh read-only reviewer categorises them first),
- rewrites `AGENTS.md` / `README.md` / `CONTEXT.md` prose,
- moves or restructures directories (`icm-architect` owns that).

## Prove every installed gate

Follow Kem's Law after any fixup: run a clean pass plus one mutated negative
control per installed gate (ghost router path, broken link, copied pointer,
growing comment count, or surviving mutant via `kem-mode/scripts/mutate.py`).
Stamp the result in `REVIEW.md` and commit with `Verified-by:`.

## Dependencies (shared homes, not copies)

- `glitch-cat/kem-mode/scripts/tag_steps.py` — `[D]/[P]/[H]` step-tag gate
- `glitch-cat/kem-mode/scripts/mutate.py` — mutation negative-control runner
- `glitch-cat/kem-no-comments/scripts/comment_census.py` — read-only comment census + ratchet
- `glitch-cat/guard-hooks/scripts/hook_audit.py` — tier `3A` conflict check
- `glitch-cat/verification/scripts/verify.py` — tiers `2B`/`2A`
- `glitch-cat/kem-observe/_tools/kem_observe.py` — tier `1A` trace proof
