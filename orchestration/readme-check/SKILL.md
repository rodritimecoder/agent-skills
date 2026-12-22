---
name: readme-check
description: "Check any repo's README files for broken relative links, machine-local absolute paths, missing landing pages, and stale catalogue rows. Use via `readme-check.json`."
metadata:
  bins: readme-check
compatibility: "Requires Python 3.10+. No third-party packages. Consumer repos carry a readme-check.json config."
allowed-tools: "Bash(python3:*) Bash(readme-check:*) Read"
---

# Readme Check (`readme-check`)

One generic checker for the public README face of any repo, driven by a
small `readme-check.json` in the consumer repo root. The core holds no
repo constants: usernames expand from the current user, domains and
patterns come from config, and derived/generated trees are pruned.

## Step map (D/P/H)

- [P] Write `readme-check.json` in the target repo (plain or skills profile)
- [D] Run the checker — `readme_check.py --config <repo>/readme-check.json` (or the `readme-check` wrapper)
- [D] Fix findings in the docs they name; re-run until clean; prove new checks with a mutated fixture — `hooks/install.py`

## Run it

```
readme-check [--config PATH] [--root PATH] [--observe] [--json]
python3 orchestration/readme-check/readme_check.py --config <repo>/readme-check.json
```

Exit codes: 0 clean, 1 findings, 2 fatal (bad config/root). `--observe`
reports WARN and always exits 0 — the calibration mode for a new profile
before promoting it to a gate.

## Config (readme-check.json)

| Key | Default | Meaning |
| :--- | :--- | :--- |
| `scan_files` | `["README.md"]` | basenames linted everywhere (add `INDEX.md`, …) |
| `skip_dirs` | venvs, `node_modules`, `surface`, caches | pruned at any depth |
| `prune_components` | `["archived"]` | any path component with this name prunes the subtree |
| `h1_max_chars` | `140` | first non-empty line must be a `# ` H1 within this |
| `require_h1` | `true` | toggle the H1 rule |
| `abs_path_patterns` | user defaults | regexes; `{user}` expands to the current user |
| `abs_patterns_mode` | `extend` | `extend` adds to `/home/{user}`, `/run/media/{user}` defaults; `replace` uses only yours |
| `require_root_readme` | `false` | root `README.md` must exist |
| `root` | config dir | repo root override, relative to the config file |

Skills profile (`skills` object, all optional except `enabled`):

| Key | Meaning |
| :--- | :--- |
| `marker` | dir marker file, default `SKILL.md` |
| `domains` | explicit domain list, or absent to derive (top-level dirs holding a direct-child marker dir) |
| `require_marker_link` | each skill README must link its sibling marker |
| `domain_table_mode` | `off` · `one_way` (rows present) · `two_way` (+ stale rows fail) |
| `non_skill_row_allowlist` | domain-table links that are legitimately not skills |
| `root_domain_mention` | root README must mention every domain as `<domain>/` |

## Finding codes → fix

| Code | Source of truth | Fix |
| :--- | :--- | :--- |
| `missing-root-readme` | repo root on disk | add root `README.md` landing page |
| `missing-skill-readme` | marker dir on disk | add sibling `README.md` linking `./SKILL.md` |
| `skill-readme-missing-marker-link` | skill contract | link the marker from the README; never copy it |
| `missing-domain-readme` | domains list / derived | add `<domain>/README.md` catalogue page |
| `missing-domain-table-row` | marker dirs on disk | add the row to the domain README table |
| `stale-domain-table-row` | marker dirs on disk | remove the row, or allowlist it if legitimately not a skill |
| `missing-root-domain-mention` | domains list | mention `<domain>/` in root README |
| `broken-relative-link` | filesystem | fix or remove the dead link target |
| `absolute-local-path` | public face rule | rewrite machine-local paths relatively |
| `missing-h1` / `h1-too-long` | README convention | short `# ` H1 as first non-empty line |
| `unreadable-readme` | filesystem | fix encoding/permissions |

Never weaken the config to hide a real drift. Add a check only when a new
structural truth appears, with a fixture test in
`tests/test_readme_check.py` (clean pass + mutated red control).

## Wiring a consumer repo

Minimal wrapper at the consumer root (creator-vault is the exemplar):

```bash
#!/usr/bin/env bash
set -u
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if command -v readme-check >/dev/null 2>&1; then
  exec readme-check --config "$HERE/readme-check.json"
elif [ -f "$HOME/src/my-agent-skills/orchestration/readme-check/readme_check.py" ]; then
  exec python3 "$HOME/src/my-agent-skills/orchestration/readme-check/readme_check.py" --config "$HERE/readme-check.json"
fi
echo "readme-check: canonical checker not found (install via sync-skills cli-manifest or clone my-agent-skills)" >&2
exit 2
```

## Commit-time drift guard

`hooks/git_hook_dispatch.py` is the global git hook dispatcher. Install it
once (it symlinks the standard client hooks into `~/.config/git/hooks` and
sets `git config --global core.hooksPath`):

```bash
python3 orchestration/readme-check/hooks/install.py
```

Every hook first chains the repository's own `.git/hooks/<name>` so
repo-local gates keep running. `pre-commit` and `pre-push` then run the repo
drift adapter, picked in order: `scripts/drift-fix`, `drift-fix`,
`drift-guard`, `readme-check`, else `readme-check --config readme-check.json`
when `readme-check` is on `PATH`.

| Hook | Adapter behaviour |
| :--- | :--- |
| `pre-commit` | Auto-fix deterministic drift (generators, safe row insertion), stage only safe generated files, then block if findings remain |
| `pre-push` | `DRIFT_GUARD_CHECK_ONLY=1`; checks only, never edits files |

Contract for adapters: consume `DRIFT_GUARD_HOOK` and `DRIFT_GUARD_REPO`; exit
`0` clean, nonzero with findings printed; never auto-write semantic prose.
`DRIFT_GUARD_SKIP=1` skips the drift adapter for an emergency commit while
still running repo-local hooks. This repo's adapter is [`scripts/drift-fix`](../../scripts/drift-fix):
it runs `sync-skills propagate` when staged paths touch a skill, stages safe
generated `launchers/` changes, runs `readme-check`, and runs `context_check.py`
only when `CONTEXT.md`/`ports.json`/`AGENTS.md`/harness wiring changed.

## What it does not check

Distribution drift (generated surface, installed commands, harness
copies) belongs to `sync-skills verify`; per-repo semantic contracts
(creator-vault shelves/modes/INDEX) stay in that repo's own checker. A
clean run here proves the README face matches disk — nothing more.
