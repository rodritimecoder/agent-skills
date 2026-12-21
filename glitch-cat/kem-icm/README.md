# kem-icm — Repo Health, README Drift & Kem 6-Tier Auditor

Unified owner replacing `repo-fixup` and `kem-skill-fix`. Audits any code repo
or skills repo read-only across ICM routing, live `readme-check` + layout-tree +
root-skill coverage, satellite bundle mirrors (`skills-bundles.json`), missing
git hooks, Kem's six-tier `SKILL.md` pipeline, and comment-ratchet status — then
installs missing mechanical gates safely (`--dry-run` default; `apply --write`
scaffolds a starter `AGENTS.md`, pointers, `readme-check.json`, `.apiv/`
gitignore, comment baseline, and guard-hooks/git-sync hooks) without blindly
overwriting prose or deleting source comments.

Contract: [SKILL.md](./SKILL.md).

## Layout

```
kem-icm/
├── SKILL.md
├── README.md
├── assets/                    # AGENTS router, pointer stub, readme-check profiles, maintenance runbook
├── scripts/
│   ├── kem_icm.py             # unified audit + safe-auto apply (dry-run default)
│   ├── audit.py               # ICM routing, readme-check, skill-coverage, and bundle-drift auditor
│   ├── skill_fix.py           # 6-tier SKILL.md audit/apply/state CLI
│   ├── skill_fix_hooks.py     # tier 3A hook audit helper
│   ├── skill_fix_trace.py     # tier 1A trace helper
│   └── skill_fix_verify.py    # tiers 2B/2A verify + fresh-judge helper
└── tests/
    ├── test_audit.py          # ICM routing, readme-gate, skill-coverage, and bundle-drift fixtures
    ├── test_kem_icm.py        # unified CLI, comment census, and safe-auto byte-preservation tests
    ├── test_skill_fix.py      # 6-tier audit/apply/state tests
    ├── test_skill_fix_hooks.py
    ├── test_skill_fix_trace.py
    └── test_skill_fix_verify.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
- Comment cleanup (fresh reviewer): [kem-no-comments](../kem-no-comments/README.md)
- Six-tier doctrine: [fix-your-harness.md](../kem-mode/references/fix-your-harness.md)
- Workspace restructuring: [icm-architect](../../academic/icm-architect/README.md)
