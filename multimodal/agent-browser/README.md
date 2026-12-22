# agent-browser — upstream browser CLI contract for agents

Drive a real browser through the upstream Vercel [`agent-browser`](https://github.com/vercel-labs/agent-browser) Rust CLI (pinned v0.45.0, not vendored): `snapshot` returns a compact accessibility tree with `@ref` handles, actions run one command at a time, and the browser stays open between commands. This skill is the thin house contract (loop, policy, routing, CDP notes); upstream owns commands and platform detail via `agent-browser skills get core`.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
npm install -g agent-browser@0.45.0   # external binary, pinned
agent-browser install                 # Chrome for Testing (first run)

agent-browser --args "--no-sandbox" open http://localhost:3000
agent-browser snapshot -i
agent-browser click @e1
agent-browser get text body
agent-browser close
```

Entry points:
- `scripts/agent_browser.py` — transparent wrapper over the upstream binary
- `scripts/cdp_browser.py` — headless Chrome CDP launcher for `:9222` (start/stop/status)
- `scripts/desktop_cdp.py` — headed Chromium on `:9224` with the isolated agent profile
- `scripts/smoke.py` — live control probe (clean pass + reload negative control)

## Layout

```
agent-browser/
├── README.md
├── SKILL.md
├── scripts/
│   ├── agent_browser.py
│   ├── cdp_browser.py
│   ├── desktop_cdp.py
│   └── smoke.py
└── tests/
    └── test_desktop_cdp.py
```

## Related

- Domain: [multimodal](../../README.md)
- Native apps: [agent-desktop](../agent-desktop/README.md)
- Verification gate: [verification](../../glitch-cat/verification/README.md)
- Repo root: [README.md](../../README.md)
