# verification — Verification Stack runner and repo harness generator

Verification Stack runner and repo harness generator: prove changes like a user instead of marking your own work. Runs web CDP hands-and-eyes (trusted touch/mouse/keyboard, ARIA roles & snapshots, console/network capture), pixel diff, Storybook state crawl, and Sentry errors. Also CLI & HTTP surfaces, immutable `--from-ref` passes, `--runs N` flake checks, differential old-vs-new oracles (`diff`), and mutation self-tests (`control`). Further layers — diff-fired checks (`affected`), past-incident replay (`replay`), 8-stage lifecycle audits (`audit`), git-tree commit gating (`check-commit`), transcript-free reviewer briefs (`review-brief`), and repo-local `verify-<app>` generation (`forge` + `maintain`) — are documented in [`SKILL.md`](./SKILL.md).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here. The CLI is installed as `verify-app`; first check the runtime layers with `verify-app doctor --json`.

Entry points:
- `scripts/verify.py`

## Layout

```
verification/
├── README.md
├── modules/ (13 entries)
├── references/
│   ├── architecture.md
│   ├── coverage.md
│   ├── forge.md
│   ├── gotchas.md
│   ├── pass-schema.md
│   └── stack-commands.md
├── scripts/
│   └── verify.py
├── tests/
│   ├── fixture_app.py
│   ├── test_coverage_map.py
│   ├── test_stack.py
│   └── test_verification.py
├── .gitignore
└── SKILL.md
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
