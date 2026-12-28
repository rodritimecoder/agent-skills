---
name: kem-skill-fix
description: >
  Audit a SKILL.md with the six-tier fix-your-harness pipeline (tag/scriptify,
  trace, verify-for-real, fresh judge, prune, hooks), apply decided tag/prune/
  hook fixes from a decisions.json, and maintain the per-skill .skill-fix-
  state.json ledger. Use for "audit this skill", "tag my SKILL.md", "fix your
  harness", "skill-fix this", or "which bundled scripts does this skill never
  name". The script never decides tags or prunes itself — an agent or the
  operator decides, kem-skill-fix applies and verifies.
compatibility: "Requires Python 3.10+. Stdlib only. Imports tag_steps from the kem-mode skill (shared step-tag gate); reads guard-hooks via hook_audit.py."
---

# Kem Skill Fix (`kem-skill-fix`)

Audit one or more `SKILL.md` files against the six tiers of Kem's Dec 9 reel
(`DguyuIaA-hN`): 1B tag/scriptify · 1A trace · 2B verify-for-real · 2A fresh
judge · 3B prune · 3A hooks — then apply decided fixes and verify for real. The
tiers are kem-mode doctrine; the full rationale lives in
[`../kem-mode/references/fix-your-harness.md`](../kem-mode/references/fix-your-harness.md).
This skill is the executable procedure; kem-mode stays the doctrine home.

## Step map (D/P/H)

- [D] Audit (parallel batch when given multiple skills) — `scripts/skill_fix.py audit <SKILL.md>...`
- [P] Decide tags/prunes/hooks into a decisions.json (agent or operator)
- [D] Apply — `scripts/skill_fix.py apply <SKILL.md> --decisions <json> --write`
- [D] Re-audit to prove the tag check and tiers pass — `scripts/skill_fix.py audit <SKILL.md>...`
- [H] Operator sign-off on principle choices

## Run it

```
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py audit <SKILL.md>... [--json] [--no-state] [--no-trace] [--no-verify] [--strict] [--strict-tiers] [--guard-root DIR] [--fresh-verdict PATH] [--since ISO]
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py apply <SKILL.md> --decisions <json> [--write] [--checker-session <id>] [--no-state]
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py state <SKILL.md> [--json]
python3 glitch-cat/kem-skill-fix/scripts/skill_fix.py --self-test
```

Exit codes: `0` ok (audit: tag check passed; `--strict-tiers` also fails on
any fail|gap tier), `1` tag check failed / unreadable skill error / apply
aborted, `2` usage error (including any missing CLI path, checked before
auditing).

## How it works

- **Batch audit (`audit_batch`):** resolves `git_top` per skill directory
  (cached upward walk supporting worktree `.git` files), computes tiers 1A/3A
  once per batch and deep-copies onto every report, pre-warms `verify_run_cache`
  under a lock, runs per-skill `audit_file` in parallel, isolates unreadable
  files into error reports without stopping sibling skills, and skips ledger
  updates for error entries.
- **Pass 1 (tag/scriptify):** tag_steps evaluation ([D] script resolution),
  semantic candidates — [P] steps worded as scriptable imperatives
  overlapping an unreferenced bundled script — and bundled scripts the skill
  never names.
- **Pass 2 (verify for real):** runs the skill's own gates — tag check and
  bundled-script self-tests/smoke — plus tier 2B verify-app and tier 2A
  fresh-judge checks; records a stamped report. A judge sharing the author's
  context is not a judge: agent/self-checked stages fail.
- **Pass 3 (prune/hookify, read-only in audit):** stale path/principle/script
  references and duplicate long list lines — hook candidates.

`apply` inserts/replaces `[D]/[P]/[H]` tags, prunes lines, and records hook
candidates from a `decisions.json` written by an agent or the operator. The
script never decides tags or prunes itself, and aborts unchanged on drift:
stale expect-text, tag/prune overlap on one line, or a checker session equal
to the builder session.

## State

Audit/apply maintain a per-skill ledger `.skill-fix-state.json` beside the
`SKILL.md` (state-compactor protocol: facts superseded in place by key, open
tasks derived from the latest audit, rounds capped). `--no-state` opts out.
`state` prints the compact handover rendered from the ledger — never from
chat history. A `check_packet` stamps spec path + sha256 + builder session so
a fresh-context checker can be validated against the builder.

## Dependencies (shared homes, not copies)

- `tag_steps.py` — kem-mode's step-tag gate (`../kem-mode/scripts/`).
  `skill_fix.py` imports it from there; it does not vendor a copy.
- `hook_audit.py` — guard-hooks skill (`../guard-hooks/scripts/`), located via
  `--guard-root` (default resolves sibling `glitch-cat/guard-hooks`); tier 3A
  degrades to `unconfigured` without it.
- `verify-app` — verification skill (`../verification/scripts/`), for tiers
  2A/2B when a pass file exists.
- `kem-observe` — kem-observe skill (`../kem-observe/_tools/`), for tier 1A
  unless `--no-trace` is set.

## Guardrails

- The script applies decided fixes; it never invents them. Decisions come
  from an agent brief or the operator, in `decisions.json`.
- Apply validates edited lines and aborts unchanged on any mismatch — drift
  is a stop, not a partial write.
- `mode_cite` is deliberately not run by audit: it gates artifacts, not
  SKILL.md files.

## Relationship to neighbouring skills

| Need | Owner |
| :--- | :--- |
| Six-tier doctrine (why tags/tiers/hooks) | `kem-mode` ([`fix-your-harness.md`](../kem-mode/references/fix-your-harness.md)) |
| Per-skill SKILL.md audit/apply/state | `kem-skill-fix` (here) |
| Repo-level routing/readme/gate fixup | [`repo-doctor`](../repo-doctor/SKILL.md) — dispatches per-skill audits here |
| Step-tag gate as a standalone check | `kem-mode` ([`tag_steps.py`](../kem-mode/scripts/tag_steps.py)) |

## References

- `scripts/skill_fix.py` — audit/apply/state CLI (parallel `audit_batch` +
  imports the three sibling modules below); `--self-test` is the 23-case
  smoke suite.
- `scripts/skill_fix_trace.py` — tier 1A trace. `scripts/skill_fix_verify.py`
  — tiers 2B/2A. `scripts/skill_fix_hooks.py` — tier 3A hook audit.
- `tests/` — control probes per module, driven through the real CLI.
