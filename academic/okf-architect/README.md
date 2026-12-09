# okf-architect — creating, validating or repairing an Open Knowledge Format (OKF v0.2) bundle with the okf / okf-architect CLI

Creating, validating or repairing an Open Knowledge Format (OKF v0.2) bundle with the okf / okf-architect CLI: design the concept tree, scaffold a spec-compliant bundle, validate existing ones, refresh progressive-disclosure index.md and log.md, and carry provenance, trust tiers (unverified, machine-confirmed, human-reviewed), lifecycle status, stale_after and attested computations in YAML frontmatter. Commands: validate, scaffold, index, viz (static knowledge graph viz.html), compile-tree (CURRICULUM_TREE.md to study portal).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/okf_architect.py`

## Layout

```
okf-architect/
├── README.md
├── references/
│   ├── RFC_CORNELL_VIEWER.md
│   └── SPEC.md
├── scripts/
│   └── okf_architect.py
├── templates/
│   ├── viz/
│   ├── attested_computation_template.md
│   ├── concept_template.md
│   ├── cornell_portal_template.html
│   ├── d3.min.js
│   └── study_workspace_template.html
└── SKILL.md
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
