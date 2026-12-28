---
name: repo-doctor
description: "Audit/scaffold repo routing, README drift, hooks, and comment baselines."
compatibility: "Requires Python 3.10+. Stdlib only. Composes readme_check, comment_census, guard-hooks, git-sync, and optional kem-skill-fix subprocess."
---

# Repo Doctor (`repo-doctor`)

Your repository health, ICM routing, README-drift, hook, and comment-baseline doctor.

**What it's good for:**
- **Catching drift in code**: broken `AGENTS.md` map paths, bloated routers (>60 lines), copied `CLAUDE.md`/`GEMINI.md`, broken links across every `README.md` (via `readme_check.py`), stale filenames inside README layout trees, active skills omitted from root `README.md`, satellite-bundle mirror drift (`skills-bundles.json` README + `surface/`), missing git hooks, tier `3A` `hook_audit` conflicts, and missing comment-ratchet baselines.
- **Installing mechanical gates safely**: dry-run-by-default scaffolding of a starter `AGENTS.md`, `readme-check.json`, `@AGENTS.md` pointers, `.apiv/` gitignore, `.kem-no-comments-baseline.json`, and missing `guard-hooks` pre-commit + `git-sync` pre-push hooks.
- **Coordinating skills repos without coupling**: when `SKILL.md` files exist, `repo_doctor.py audit` invokes `../kem-skill-fix/scripts/skill_fix.py` as a subprocess and degrades cleanly to a `warn` finding (`skill-fix-unavailable`, `skill_fix_status: "unconfigured"`) if that sibling skill is absent or fails.

For standalone 6-tier `SKILL.md` audits, decision applies, and per-skill state ledgers, see [kem-skill-fix](../kem-skill-fix/SKILL.md).

## Step map (D/P/H)

- [D] Audit routing, READMEs, satellite bundles, hooks, comment census, and optional skill subprocess — `scripts/repo_doctor.py audit <repo>`
- [D] Standalone ICM routing + README/bundle drift audit — `scripts/audit.py <repo>`
- [D] Safe-auto mechanical apply (dry-run default; pass `--write` to install missing gates/hooks) — `scripts/repo_doctor.py apply <repo> --write`
- [P] Audit and patch stale `README.md` / `AGENTS.md` prose (counts, directory trees, workflow claims) against live disk state, or delegate comment cleanup to `kem-no-comments`
- [D] Default loop mechanical steps: `scripts/repo_doctor.py audit <repo>` → `scripts/repo_doctor.py apply <repo> --write` → run control proof → commit via `git-sync guarded-commit`
- [P] Default loop prose step: patch stale prose against disk before running the control proof
- [H] Operator sign-off only for folder moves, source edits, or deleting comments

## Run it

```bash
python3 glitch-cat/repo-doctor/scripts/repo_doctor.py audit <repo> [--max-skills N] [--json] [--observe] [--no-trace] [--no-verify]
python3 glitch-cat/repo-doctor/scripts/repo_doctor.py apply <repo> [--pointers] [--no-comment-baseline] [--write] [--json]
python3 glitch-cat/repo-doctor/scripts/audit.py <repo> [--json] [--observe]
```

Exit codes: `0` clean or warnings only (or `--observe`), `1` error-severity findings / failed apply step, `2` fatal usage error (including unknown flags).

## Config precedence (`ignore` entries)

`scripts/audit.py` reads the first existing config file at the repo root (first match wins, requiring both `check` and `reason` on each entry):

1. `repo-doctor.json`
2. `kem-icm.json` (legacy fallback)
3. `repo-fixup.json` (legacy fallback)

## What `audit` checks (auto-detected)

- **Plain code repo** (no active `SKILL.md`): `AGENTS.md` (≤60 lines + map paths exist), 1-line `GEMINI.md`/`CLAUDE.md` pointers, single `CONTEXT.md` owner, `README.md` face + layout-tree filenames + live `readme_check.py` run (if `readme-check.json` exists), missing git hooks (when `.git` exists), `.apiv/` gitignore, local tier `3A` `hook_audit`, `.verify/` / `REVIEW.md`, and read-only comment census.
- **Skills repo** (active `SKILL.md` found): adds active-skill coverage in root `README.md`, satellite bundle README + `surface/` checks (if `skills-bundles.json` exists), and spawns `skill_fix.py audit <paths> --json --no-state` (passing `--no-trace` / `--no-verify` when requested) concurrently inside `ThreadPoolExecutor`. If `skill_fix.py` is missing, times out, fails to parse, or exits outside `0`/`1`, `repo-doctor` emits a `warn` finding `skill-fix-unavailable`, keeps `errors` unaffected, sets `skill_reports=[]`, `skills_scanned=0`, `skills_total=<count>`, and `skill_fix_status="unconfigured"`. On the happy path, `skill_fix_status` is omitted.

## Safe-auto contract (`apply`)

`apply` is **`--dry-run` by default** and only writes mechanical files when `--write` is passed:
1. Starter `AGENTS.md` from `assets/AGENTS-router.md` if missing (never overwrites an existing router).
2. `readme-check.json` (plain or skills template from `assets/`) if missing.
3. `GEMINI.md` / `CLAUDE.md` one-line `@AGENTS.md` pointer stubs if missing. Never overwrites existing files.
4. `.apiv/` appended to `.gitignore` if `.apiv/` exists and is unignored.
5. `.kem-no-comments-baseline.json` ratchet baseline when absent (default; skip with `--no-comment-baseline`).
6. Missing git hooks when `.git/` exists: `guard-hooks` `pre-commit` and `git-sync` `pre-push` (never overwrites an existing hook).

`repo-doctor` **never** auto-deletes source comments (`kem-no-comments`), blindly overwrites prose (`[P]` patches it against disk), applies `SKILL.md` decisions (`kem-skill-fix`), or restructures folders (`icm-architect`).

## Prove every installed gate

After any fixup, run a clean pass plus one mutated negative control per gate (ghost router path, broken README link, copied pointer, growing comment count, or surviving mutant via `kem-mode/scripts/mutate.py`). Stamp `Verified-by:` on the commit.
