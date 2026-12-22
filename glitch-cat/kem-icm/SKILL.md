---
name: kem-icm
description: "Audit and fix code repos or skills for ICM routing, README/bundle drift, and Kem 6-tier compliance (tags, gates, hooks, readme-check). Not for knowledge workspaces (icm-architect) or comment stripping (kem-no-comments)."
compatibility: "Requires Python 3.10+. Stdlib only. Composes tag_steps, readme_check, comment_census, guard-hooks, verification, and kem-observe."
---

# Kem ICM (`kem-icm`)

Your repo health, routing, and README-drift doctor (unifies `repo-fixup` + `kem-skill-fix`).

**What it's good for:**
- **Catching drift in code**: broken `AGENTS.md` map paths, bloated routers (>60 lines), copied `CLAUDE.md`/`GEMINI.md`, broken links across every `README.md` (via `readme_check.py`), stale filenames inside README layout trees, active skills omitted from root `README.md`, satellite-bundle mirror drift (`skills-bundles.json` README + `surface/`), missing git hooks, stale `SKILL.md` refs/tags/hooks (all 6 tiers), and missing comment-ratchet baselines.
- **Installing mechanical gates safely**: dry-run-by-default scaffolding of a starter `AGENTS.md`, `readme-check.json`, `@AGENTS.md` pointers, `.apiv/` gitignore, `.kem-no-comments-baseline.json`, and missing `guard-hooks` pre-commit + `git-sync` pre-push hooks.
- **Guiding prose drift fixes**: scripts catch structural drift; the agent then verifies `README.md` claims (counts, trees, satellite mirrors) against disk and patches stale prose.

## Step map (D/P/H)

- [D] Audit routing, READMEs, satellite bundles, hooks, all skills (6 tiers), and comment census — `scripts/kem_icm.py audit <repo>`
- [D] Underlying ICM routing + README/bundle drift audit — `scripts/audit.py <repo>`
- [D] Underlying 6-tier SKILL.md audit/apply/state — `scripts/skill_fix.py`
- [D] Safe-auto mechanical apply (dry-run default; pass `--write` to install missing gates/hooks) — `scripts/kem_icm.py apply <repo> --write`
- [P] Audit and patch stale `README.md` / `AGENTS.md` prose (counts, directory trees, frontline/workflow claims) against live disk state, or delegate comment cleanup to `kem-no-comments`
- [D] Default loop mechanical steps ("kem-icm this repo"): `scripts/kem_icm.py audit` → `scripts/kem_icm.py apply --write` → run control proof → commit via `git-sync guarded-commit` (auto-push only in this repo or when asked; other repos stay local unless push requested)
- [P] Default loop prose step: patch stale prose against disk before running the control proof
- [H] Operator sign-off only for folder moves, source edits, or deleting comments

## Run it

```bash
python3 glitch-cat/kem-icm/scripts/kem_icm.py audit <repo> [--skill PATH] [--max-skills N] [--json] [--observe] [--no-trace] [--no-verify]
python3 glitch-cat/kem-icm/scripts/kem_icm.py apply <repo> [--pointers] [--no-comment-baseline] [--skill PATH --decisions <json>] [--write] [--json]
python3 glitch-cat/kem-icm/scripts/audit.py <repo> [--json] [--observe]
python3 glitch-cat/kem-icm/scripts/skill_fix.py audit <SKILL.md>... [--strict] [--strict-tiers] [--json]
python3 glitch-cat/kem-icm/scripts/skill_fix.py apply <SKILL.md> --decisions <json> [--write]
python3 glitch-cat/kem-icm/scripts/skill_fix.py state <SKILL.md> [--json]
```

Exit codes: `0` clean or warnings only (or `--observe`), `1` error-severity findings / aborted apply, `2` fatal usage error.

## What `audit` checks (auto-detected)

- **Plain code repo** (no active `SKILL.md`): `AGENTS.md` (≤60 lines + map paths exist), 1-line `GEMINI.md`/`CLAUDE.md` pointers, single `CONTEXT.md` owner, `README.md` face + layout-tree filenames + live `readme_check.py` run (if `readme-check.json` exists), missing git hooks (when `.git` exists), `.apiv/` gitignore, tier `3A` `hook_audit`, `.verify/` / `REVIEW.md`, and read-only comment census.
- **Skills repo** (active `SKILL.md` found or `--skill` supplied): adds active-skill coverage in root `README.md`, satellite bundle README + `surface/` checks (if `skills-bundles.json` exists), and full 6-tier `skill_fix.py audit` across all skills (`1B` tags, `1A` trace, `2B` verify, `2A` fresh judge, `3B` stale refs, `3A` hooks).

## Safe-auto contract (`apply`)

`apply` is **`--dry-run` by default** and only writes mechanical files when `--write` is passed:
1. Starter `AGENTS.md` from `assets/AGENTS-router.md` if missing (never overwrites an existing router).
2. `readme-check.json` (plain or skills template from `assets/`) if missing.
3. `GEMINI.md` / `CLAUDE.md` one-line `@AGENTS.md` pointer stubs if missing. Never overwrites existing files.
4. `.apiv/` appended to `.gitignore` if `.apiv/` exists and is unignored.
5. `.kem-no-comments-baseline.json` ratchet baseline when absent (default; skip with `--no-comment-baseline`).
6. Missing git hooks when `.git/` exists: `guard-hooks` `pre-commit` and `git-sync` `pre-push` (never overwrites an existing hook).
7. Explicit `decisions.json` forwarded to `skill_fix.py apply` (requires `--skill`).

`kem-icm` **never** auto-deletes source comments (`kem-no-comments`), blindly overwrites prose (`[P]` patches it against disk), or restructures folders (`icm-architect`).

## Prove every installed gate

After any fixup, run a clean pass plus one mutated negative control per gate (ghost router path, broken README link, copied pointer, growing comment count, or surviving mutant via `kem-mode/scripts/mutate.py`). Stamp `Verified-by:` on the commit.
