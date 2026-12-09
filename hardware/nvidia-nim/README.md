# nvidia-nim — hosted frontier inference or autonomous subagent execution is needed through NVIDIA NIM / API Catalog

Hosted frontier inference or autonomous subagent execution is needed through NVIDIA NIM / API Catalog — batched bash, calibrated decide routing, batched embeddings, and multi-key failover with token reduction. Direct inference and autonomous subagent execution via NVIDIA NIM / API Catalog (integrate.api.nvidia.com) for hosted frontier models including GLM-5.3 (z-ai/glm-5.3-flash), Llama 3.3 70B, DeepSeek R1/V3, and Nemotron.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/nim_catalog.py`
- `scripts/nim_client.py`

## Layout

```
nvidia-nim/
├── README.md
├── scripts/
│   ├── nim_catalog.py
│   └── nim_client.py
├── tests/
│   ├── test_nim_catalog.py
│   └── test_nim_client.py
├── .env
├── .env.example
├── .gitignore
├── SKILL.md
└── catalog.json
```

## Related

- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
