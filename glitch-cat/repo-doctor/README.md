# repo-doctor — Repo Health, Routing, README Drift & Hook Auditor

Audits any code repo or skills repo read-only across ICM routing, live
`readme-check` + layout-tree + root-skill coverage, satellite bundle mirrors
(`skills-bundles.json`), missing git hooks, tier `3A` `hook_audit` status, and
comment-ratchet status — then installs missing mechanical gates safely
(`--dry-run` default; `apply --write` scaffolds a starter `AGENTS.md`,
pointers, `readme-check.json`, `.apiv/` gitignore, comment baseline, and
guard-hooks/git-sync hooks) without blindly overwriting prose or deleting
source comments.

Config ignores resolve in order: `repo-doctor.json` > `kem-icm.json` (legacy) >
`repo-fixup.json` (legacy). When active `SKILL.md` files are present,
`scripts/repo_doctor.py audit` invokes `../kem-skill-fix/scripts/skill_fix.py`
as a subprocess with graceful `skill-fix-unavailable` degradation when absent.

Contract: [SKILL.md](./SKILL.md).

## Layout

```
repo-doctor/
├── SKILL.md
├── README.md
├── assets/                    # AGENTS router, pointer stub, readme-check profiles, maintenance runbook
├── scripts/
│   ├── repo_doctor.py         # audit + safe-auto apply CLI (dry-run default)
│   └── audit.py               # ICM routing, readme-check, skill-coverage, and bundle-drift auditor
└── tests/
    ├── test_audit.py          # ICM routing, 3-tier config precedence, readme-gate, and bundle-drift tests
    └── test_repo_doctor.py    # subprocess boundary, hook_3a, CLI, and safe-auto tests
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
- Comment cleanup (fresh reviewer): [kem-no-comments](../kem-no-comments/README.md)
- Guard hooks: [guard-hooks](../guard-hooks/README.md)
- Workspace restructuring: [icm-architect](../../academic/icm-architect/README.md)
