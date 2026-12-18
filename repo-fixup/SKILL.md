---
name: repo-fixup
description: >
  Fix up an existing code repo into ICM routing compliance: audit the router,
  pointers, README face and installed gates read-only, propose minimal
  docs/config fixes, apply them, install a drift gate behind every fix, prove
  it with control runs, then commit and push. Use for "fix up this repo",
  "make this repo agent-ready", "ICM routing for this repo", "docs drift",
  "audit this repo's docs", or "add readme-check to this repo". Not for
  building/restructuring knowledge workspaces (icm-architect) or prose
  editing without a gate.
compatibility: "Requires Python 3.10+. Stdlib only. Audit is read-only."
---

# Repo Fixup (`repo-fixup`)

The weekly fixer-upper for code repos: bring routing and docs into ICM shape,
then leave a gate behind so the fix cannot silently rot. This skill composes
three existing owners and adds only the sequence — audit (code) → propose
(approval) → apply (docs/config) → install gate → control run → commit/push.
A prose fix with no gate behind it is churn; every fixup ends with a check
that can fail.

## Step map (D/P/H)

- [D] Audit read-only — `scripts/audit.py <repo>`
- [P] Propose fix list; approval gate before any change
- [D] Apply docs/config fixes only, from `assets/` templates
- [D] Install/extend the gate (`readme-check.json` + semantic leg when a derivable truth exists)
- [D] Control runs: clean pass + one mutated fixture per new leg must fail
- [H] Human sign-off on the diff, then commit + push via `github-architect`

## Run the audit

```
python3 scripts/audit.py <repo-root> [--json] [--observe]
```

Exit codes: `0` clean or warnings only, `1` error-severity findings, `2`
fatal (bad root). `--observe` always exits `0` — the calibration mode for a
newly adopted profile before promoting findings to a gate.

| Check | Severity | Truth it enforces |
| :--- | :--- | :--- |
| `router-missing` / `router-bloated` / `router-map-missing` / `router-path` | error/warn | `AGENTS.md` exists, stays a router (≤60 lines), and every path in its `Where Things Live` map exists on disk |
| `pointer-copy` / `pointer-target` / `pointer-missing` | error/warn | `GEMINI.md`/`CLAUDE.md` are one-line pointers to `AGENTS.md`, never a second copy |
| `readme-missing` / `readme-h1` / `readme-link` | error/warn | front-door README exists, opens with an H1, and its relative links resolve |
| `abs-path` | error | no machine-local absolute paths in README/AGENTS unless the repo's own `readme-check.json` opts out (`abs_patterns_mode=replace`, empty patterns) |
| `duplicate-owner` | warn | exactly one file claims to be the contract (`CONTEXT.md`), others route or front-door |
| `gate-missing` / `gate-unmentioned` | warn | `readme-check.json` installed and the route table points at the drift loop |
| `contract-missing` / `apiv-not-ignored` | warn | contract home exists where schema is normative; disposable `.apiv/` state is gitignored |

## Procedure

1. **Audit.** Run `scripts/audit.py <repo>` (add `--json` for machine intake).
   Findings are the work list; a clean audit is the control proving no fixup
   is needed.
2. **Propose.** Present the fix list (finding → file → exact change) and get
   approval. Moves are out of scope by default: if the fix needs a folder
   restructure, stop and hand off to `icm-architect` Restructure mode.
3. **Apply.** Docs and config only, copied from `assets/` templates:
   `AGENTS-router.md` (router skeleton), `pointer-stub.md` (GEMINI/CLAUDE),
   `readme-check.plain.json` / `readme-check.skills.json` (gate config),
   `README-MAINTENANCE.md` (runbook stub). Prose edits are the agent's,
   behind the step-2 approval; code never rewrites prose on its own. One
   home per fact; supersede, never stack conflicting lines.
4. **Install the gate, cheapest tier first.** (a) Enable existing generic
   legs via `readme-check.json`. (b) Upstream a new *generic* leg to
   `readme-check` when the truth is repo-independent (router-paths-exist is
   the worked example). (c) Only then scaffold a tiny per-repo semantic leg
   for truths derivable from that repo alone — copy the pattern from
   creator-vault's `vault/readme_sync.py`, never fork the generic checker.
   Calibrate new legs with `--observe` first; promote to a hard gate after a
   clean run.
5. **Control runs.** Clean pass on the fixed repo, plus one mutated fixture
   per new or retiered leg (ghost router path, copied pointer, broken link)
   that must fail with the named check. A gate that cannot fail is not a
   gate. Encode every live-probe defect as a fixture before repairing.
6. **Commit and push.** Via `github-architect` (`git-sync guarded-commit`,
   path-scoped when siblings are dirty); commit means push in the same step.
   Report: before/after finding counts, gates installed, and what was
   deliberately not gated (e.g. PATH-dependent commands — a false drift is
   worse than the one it catches) and why.

## Guardrails / non-goals

- No source-tree moves, renumbering, or workspace restructuring — that is
  `icm-architect`, approval-heavy by design.
- No speculative `CONTEXT.md` per folder and no new entry-file copies; a tool
  reading another filename gets a one-line pointer.
- Never weaken a checker to make drift disappear; fix the doc or the disk. A deliberate repo-specific choice is recorded in `repo-fixup.json` (`{"ignore": [{"check": "...", "reason": "..."}]}`); entries without a reason are ignored.
- No checks that depend on PATH or machine state; gate on disk truths only.
- Audit never writes to the target repo.

## Relationship to neighbouring skills

| Need | Owner |
| :--- | :--- |
| Design or restructure a knowledge workspace into sequence/shelf/catalog | `icm-architect` |
| Per-skill SKILL.md audit (tags, tiers, prune, hooks) | `kem-skill-fix` — repo-fixup dispatches here for skills repos |
| Generic README-face lint gate (links, abs paths, H1, landing pages) | `readme-check` |
| Commit hygiene and guarded push | `github-architect` |
| This audit, proposal, gate installation, control runs | `repo-fixup` (here) |

## References

- `scripts/audit.py` — the read-only auditor; run it from this skill dir.
- `assets/` — router skeleton, pointer stub, plain/skills `readme-check.json`
  profiles, maintenance runbook stub. Copy, then adapt the placeholders.
- `tests/test_audit.py` — tmp-repo fixtures: one clean, one per mutation.
- Worked example: creator-vault's `vault/readme_sync.py` `check_router` leg
  and `./readme-check` wrapper (semantic leg + generic lint leg in one gate).
