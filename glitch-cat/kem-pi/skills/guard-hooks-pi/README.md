# guard-hooks-pi — Pi guard rails for destructive or unverified tool calls

Working inside Pi on a real repository and a tool call could be destructive or unverified: explains the kem-guard rules that run before every bash/write/edit call, what the `Verified-by:` commit stamp requires, and how to read the `● kem-guard` status line. The gate is an extension — it runs whether or not the model agrees.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
guard-hooks-pi/
├── README.md
└── SKILL.md
```

Parent package: `../guard.ts`, `../guard.test.ts`, `../package.json` (the `kem-pi` package one level up from `skills/`).

## Related

- Domain: [glitch-cat](../../../README.md)
- Repo root: [README.md](../../../../README.md)
