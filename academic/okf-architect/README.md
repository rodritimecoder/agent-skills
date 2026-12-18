# okf-architect — OKF v0.3 mirror: create, validate, repair and answer from bundles

Open Knowledge Format (OKF v0.3) bundle tooling as a pure upstream mirror: verbatim upstream
validator and scanner, the v0.3 specification, and one folded skill covering both writing bundles
and answering from them.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here. Provenance and the local-files table are in [`UPSTREAM.md`](./UPSTREAM.md).

Entry points:

- `scripts/okf_architect.py` — local shim dispatching `validate` / `scan` (installed as `okf` and `okf-architect`)
- `scripts/validate.py`, `scripts/scan.py` — upstream verbatim

## Layout

```
okf-architect/
├── README.md
├── SKILL.md
├── UPSTREAM.md
├── references/
│   ├── SPEC.md
│   ├── attested-computations.md
│   ├── frontmatter.md
│   ├── migration.md
│   ├── templates.md
│   └── trust.md
├── scripts/
│   ├── okf_architect.py
│   ├── scan.py
│   └── validate.py
└── tests/
    ├── fixtures/acme_retail/
    └── test_okf_v03.py
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
