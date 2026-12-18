# kem-skill-fix — six-tier SKILL.md auditor/applier (`skill_fix.py`)

Audit any `SKILL.md` against the fix-your-harness tiers — tag/scriptify, trace, verify-for-real, fresh judge, prune, hooks — then apply agent/operator-decided tag, prune, and hook fixes from a `decisions.json`, maintaining a per-skill `.skill-fix-state.json` ledger beside the skill. The script never decides fixes itself; an abort on drift is a stop, not a partial write.

Contract: [SKILL.md](./SKILL.md) — commands, exit codes, state protocol, shared dependencies (`tag_steps` in kem-mode, `hook_audit` in guard-hooks).

- Core: `scripts/skill_fix.py` (audit/apply/state, `--self-test` 23 cases) plus `skill_fix_trace.py`, `skill_fix_verify.py`, `skill_fix_hooks.py`.
- Doctrine home: `glitch-cat/kem-mode/references/fix-your-harness.md` — kem-mode's step map points here for the executable procedure.
- Tests: `tests/` — one control-probe file per module, driven through the real CLI.
- Promoted from `glitch-cat/kem-mode/scripts/` (Dec 2026), then moved here as `glitch-cat/kem-skill-fix` (root symlink `kem-skill-fix` follows the house pattern); `git mv` preserved history, `tag_steps.py` stayed kem-mode-owned.
