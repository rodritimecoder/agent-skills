# blood — Blood language skill

Write, test and ship Blood code, or work on the Blood compiler: `.blood` files, `package.blood` / `workspace.blood` manifests, Blood store directories, `@derive`, the compiler under `compiler/`, and Blood diagnostics. Vendored from upstream [`anomalyco/blood`](https://github.com/anomalyco/blood) `skills/blood/` at commit `52ab5606` (MIT License).

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before writing or testing Blood code. Supporting material: [`references/language.md`](./references/language.md), [`references/errors.md`](./references/errors.md), [`references/traps.md`](./references/traps.md), and worked programs in [`examples/`](./examples/).

The skill drives the `blood` CLI, which must be installed separately (`blood --version`); upstream install steps live in the skill's Install section.

## Layout

```
blood/
├── README.md
├── SKILL.md
├── examples/
└── references/
```

## Related

- Domain: [engineering](../../README.md)
- Repo root: [README.md](../../README.md)
