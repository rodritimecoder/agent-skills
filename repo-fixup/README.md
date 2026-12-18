# repo-fixup — ICM routing and docs-drift fixer-upper for code repos

Audit any repo read-only (router, pointer stubs, README face, installed gates), propose minimal docs/config fixes behind an approval gate, install a drift gate behind every fix, prove it with control runs, then commit and push — composing `icm-architect`, `readme-check`, and `github-architect` instead of duplicating them.

Contract: [SKILL.md](./SKILL.md) — the audit→propose→apply→gate→control→commit sequence, check table, and non-goals.

- Auditor: `scripts/audit.py` (stdlib, read-only; `--json`, `--observe` calibration mode).
- Profile: optional repo-root `repo-fixup.json` with `{"ignore": [{"check": "...", "reason": "..."}]}` suppresses named checks for documented repo-specific choices; entries without a reason are ignored.
- Templates: `assets/` — AGENTS router skeleton, GEMINI/CLAUDE pointer stub, plain/skills `readme-check.json` profiles, maintenance runbook stub.
- Tests: `tests/test_audit.py` — synthetic clean repo plus one mutated fixture per load-bearing check.
- Proving ground: creator-vault (its `vault/readme_sync.py` router leg is the pattern this skill generalises).
