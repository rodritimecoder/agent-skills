# guard-hooks — Deterministic pre-execution guardrails and protected-file locks

Deterministic pre-execution guardrails and protected-file locks. Halts destructive commands such as force push and drop table, tier-gates and audits recursive rm, and blocks unauthorised deletion or mutation of KeepMD, STATE.md, .env and secrets — in code, whatever the model is told.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
guard-hooks check "rm -rf <path>"   # would this destructive command be allowed? (audited)
guard-hooks protect KeepMD          # lock a file against deletion/mutation
```

Entry points:
- `scripts/guard.py`
- `scripts/hook_audit.py`
- `bin/guard-hooks`
- `guard_hooks.py`

OpenCode harness binding: symlink `opencode-plugin/guard-hooks.js` into `~/.config/opencode/plugins/guard-hooks.js`. The plugin id is `guard-hooks`; it hooks `execute.before` for `bash`/`shell` only and fails closed through `guard-hooks check -- <command>` (`GUARD_BIN` overrides the binary). Plugin test: `node --test glitch-cat/guard-hooks/tests/guard_plugin.test.mjs`.

## Layout

```
guard-hooks/
├── README.md
├── bin/
│   └── guard-hooks
├── guard-rs/
│   ├── src/
│   ├── .gitignore
│   ├── Cargo.lock
│   └── Cargo.toml
├── hooks/
│   ├── commit-msg
│   └── pre-commit
├── opencode-plugin/
│   └── guard-hooks.js
├── scripts/
│   ├── guard.py
│   └── hook_audit.py
├── tests/
│   ├── guard_plugin.test.mjs
│   ├── test_comments.py
│   ├── test_detection.py
│   ├── test_hook_audit.py
│   └── test_stamp_and_exam.py
├── SKILL.md
├── config.json
└── guard_hooks.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
