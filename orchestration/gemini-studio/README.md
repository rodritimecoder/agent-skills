# gemini-studio — a task needs Google AI Studio / Gemini free-tier hosted inference on its own terms

A task needs Google AI Studio / Gemini free-tier hosted inference on its own terms — typed calibrated decisions (JEV-style noul/choice/score via structured JSON output), batched vector embeddings with Gemini Embedding 2, a fast gemini-3.5-flash-lite subagent with bash tool use (500 RPD free), or a hosted Antigravity managed agent that runs bash/python, manages files and searches the web in a Google sandbox. This is the dedicated Gemini path, branched out of openrouter-free's failover tier.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/gemini_studio.py`
- `scripts/install_t3.py`

## Layout

```
gemini-studio/
├── README.md
├── agents/
│   └── gemini-lite.md
├── scripts/
│   ├── gemini_studio.py
│   └── install_t3.py
├── RATE_LIMITS.md
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
