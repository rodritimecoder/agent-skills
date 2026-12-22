# agent-desktop — accessibility-tree control for native apps

Drive native desktop apps through the OS accessibility tree (AT-SPI2 on Linux) with snapshot JSON, `@ref` handles, and headless semantic actions: `status` → `snapshot` → `click @ref` → fresh `snapshot` to verify. A thin house contract over the upstream Rust binary [`vercel-labs/agent-desktop`](https://github.com/vercel-labs/agent-desktop) (pinned v1.4.1, not vendored); web content stays on [`agent-browser`](../agent-browser/README.md) over CDP.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
npm install -g agent-desktop@1.4.1    # external binary, pinned; or use the release archive
agent-desktop status
agent-desktop snapshot --app gnome-calculator -i --compact
agent-desktop click @s...:e7
agent-desktop snapshot --app gnome-calculator -i --compact
```

Entry points:
- `scripts/agent_desktop.py` — transparent wrapper over the upstream binary
- `scripts/smoke.py` — live control probe (clean pass + mutated negative control; needs a graphical session)

## Layout

```
agent-desktop/
├── README.md
├── SKILL.md
└── scripts/
    ├── agent_desktop.py
    └── smoke.py
```

## Related

- Domain: [multimodal](../../README.md)
- Sibling browser hands: [agent-browser](../agent-browser/README.md)
- Repo root: [README.md](../../README.md)
