# openrouter-free — a task needs hosted inference without spending paid quota

A task needs hosted inference without spending paid quota — free-tier coding loops, batching several shell commands into one cloud request, embeddings, speech synthesis and bulk typed yes/no/score decisions — or when the local GPU is busy. Delegates autonomous coding subagent loops, compound bash batching, text embeddings and TTS to verified free OpenRouter endpoints (NVIDIA Nemotron Ultra/Lightning, Inception Mercury Decide, Fish Audio, LFM Embed) with Homelab priority and Gemini failover.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/catalog_sync.py`
- `scripts/or_agent.py`

## Layout

```
openrouter-free/
├── README.md
├── scripts/
│   ├── catalog_sync.py
│   └── or_agent.py
├── tests/
│   ├── test_catalog_sync.py
│   └── test_openrouter_free.py
├── SKILL.md
└── catalog.json
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
