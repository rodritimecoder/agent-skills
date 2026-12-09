# state-compactor — Zero-loss state protocol for long agent sessions

Zero-loss state protocol for long agent sessions: continuous writes to `.agent_state.json` and STATE.md while the context is still sharp, so a fresh window can be rehydrated with 100% fact parity, plus cgate for context-gated reading of large files through a local LLM. Use when a long session is getting confused or drifting, to keep the facts straight across a compaction, to hand state to a subagent, or to slice a huge file instead of reading it whole.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/cgate.py`
- `scripts/compactor.py`

## Layout

```
state-compactor/
├── README.md
├── bin/
│   └── cgate
├── cgate-rs/
│   ├── src/
│   ├── .gitignore
│   ├── Cargo.lock
│   └── Cargo.toml
├── hooks/
│   └── agy_state_compactor_hook.py
├── opencode-plugin/
│   └── state-compactor-bridge.js
├── scripts/
│   ├── cgate.py
│   ├── compactor.py
│   └── test_bridge.py
├── tests/
│   ├── handover_cap.test.mjs
│   └── test_agy_state_compactor_hook.py
├── SKILL.md
└── state_compactor.py
```

## Related

- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
