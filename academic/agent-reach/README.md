# agent-reach — Internet and social-media research router

Internet and social-media research router. Use this skill when the user asks to find or research anything online — even without saying "web search" — including tech and community subjects such as Linux distributions, GPU and driver stacks, open-source projects, products, or public sentiment.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/reach_filter.py`

## Layout

```
agent-reach/
├── README.md
├── references/
│   ├── career.md
│   ├── dev.md
│   ├── finance.md
│   ├── search.md
│   ├── social.md
│   ├── video.md
│   └── web.md
├── scripts/
│   └── reach_filter.py
├── tests/
│   └── test_reach_filter.py
└── SKILL.md
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
