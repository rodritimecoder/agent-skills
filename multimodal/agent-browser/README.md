# agent-browser — atomic-step browser protocol for agents

Drive a browser one atomic step at a time (observation + intention + script → perception bundle) with stale detection, host-enforced policy, and a host-owned facts sidecar: `session open` → `step` → `session close` over the existing playwright CDP transport. The main browser skill for Pi (where it runs disabled, behind its Pi extension); in T3 Code the preview pane is its extra surface.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here. This skill owns the protocol in two modes: CDP mode (default) over [`playwright`](../playwright/README.md) transport, and T3 preview mode via the [`t3-preview` extra](./references/t3-preview.md) when the harness offers `preview_*` tools.

```bash
playwright-rs daemon start            # transport on :9222
agent-browser-step session open --session shop --url http://localhost:3000/cart
agent-browser-step step --session shop --input step.json
agent-browser-step session close --session shop
```

Entry points:
- `bin/agent-browser-step`
- `scripts/t3_locate.py` (`t3-locate`, T3 preview mode only)
- `extensions/pi/` (Pi extension: `agent_browser_session`/`agent_browser_step` tools; the skill is disabled in Pi)

## Layout

```
agent-browser/
├── README.md
├── SKILL.md
├── bin/
│   └── agent-browser-step
├── extensions/
│   └── pi/
├── references/
│   └── t3-preview.md
├── scripts/
│   └── t3_locate.py
└── tests/
    ├── test_agent_browser.py
    └── test_t3_locate.py
```

## Related

- Domain: [multimodal](../../README.md)
- Repo root: [README.md](../../README.md)
