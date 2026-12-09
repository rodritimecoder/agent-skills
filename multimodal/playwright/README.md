# playwright — drive a real browser through official Playwright

Drive a real browser through official Playwright — attach over CDP, act on accessible locators, generate interactive code, take screenshots, or evaluate JavaScript. Agent-facing browser control through official Playwright: CDP attach, locator actionability, AI-mode accessibility refs, interactive codegen, screenshots, and JavaScript evaluation.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
playwright-rs daemon start
playwright-rs open "http://localhost:3000"
python3 scripts/desktop_cdp.py doctor   # who owns which port; is the browser real?
```

Entry points:
- `scripts/desktop_cdp.py`

## Layout

```
playwright/
├── README.md
├── bin/
│   ├── fast-cdp
│   ├── playwright-cli.js
│   └── playwright-rs
├── references/
│   └── playwright-rs.md
├── scripts/
│   └── desktop_cdp.py
├── tests/
│   ├── test_click_waits.py
│   └── test_desktop_cdp.py
└── SKILL.md
```

## Related

- Domain: [multimodal](../../README.md)
- Repo root: [README.md](../../README.md)
