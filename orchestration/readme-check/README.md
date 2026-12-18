# readme-check — generic README drift checker (`readme-check`)

The one checker for every repo's public README face: broken relative links, machine-local absolute paths, missing landing pages, and stale skill/domain catalogue rows — driven by a small `readme-check.json` per repo instead of a forked script per repo.

Contract: [SKILL.md](./SKILL.md) — config schema, profiles, finding codes, and consumer wiring.

- Generic core: `readme_check.py` (plain profile: H1 + links + local paths over any `scan_files`).
- Skills profile: marker-dir READMEs, two-way domain tables, marker links, root domain mentions.
- Consumers so far: this repo (root `readme-check.json`, run by `sync-skills verify`) and creator-vault (its `./readme-check` runs its semantic checker plus this lint leg). The historical entry point `orchestration/omnicli/tests/check_readmes.py` remains as a legacy-profile shim.
- Calibration: `--observe` reports WARN and exits 0, so a new profile can be observed before it gates.
