# kem-skill-fix — six-tier SKILL.md auditor/applier (`skill_fix.py`)

Audit one or more `SKILL.md` files against the fix-your-harness tiers — tag/scriptify, trace, verify-for-real, fresh judge, prune, hooks — then apply agent/operator-decided tag, prune, and hook fixes from a `decisions.json`, maintaining a per-skill `.skill-fix-state.json` ledger beside each skill. The script never decides fixes itself; an abort on drift is a stop, not a partial write.

Contract: [SKILL.md](./SKILL.md) — commands, parallel batch audit, exit codes, state protocol, and shared dependencies (`tag_steps` in kem-mode, `hook_audit` in guard-hooks, `verify-app` in verification, `kem-observe` for tier 1A).

- Core: `scripts/skill_fix.py` (audit/apply/state, parallel `audit_batch`, `--self-test` 23 cases) plus `scripts/skill_fix_trace.py`, `scripts/skill_fix_verify.py`, and `scripts/skill_fix_hooks.py`.
- Doctrine home: [`../kem-mode/references/fix-your-harness.md`](../kem-mode/references/fix-your-harness.md) — kem-mode's step map points here for the executable procedure.
- Repo-level sibling: [`../repo-doctor/SKILL.md`](../repo-doctor/SKILL.md) — handles repo routing, README drift, hooks, and comment-census baselines, and dispatches per-skill audits here.
- Tests: `tests/` — control probes per module (`python3 -m unittest discover -s glitch-cat/kem-skill-fix/tests -v`).
