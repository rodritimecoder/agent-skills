# local-llm — Query the local LLM

Query the local LLM: Inkling-2-Mini-GSQ-RCO IQ3_S on port 8080, a zero-cost, offline coder and writer served by the maya-ik2 engine on one RX 9060 XT. Use when the user says "the local llm", "use the local model", or "write a python script" with it, or wants drafting, refactors, long-form text, or any prompt that should not leave the machine — even when they never name the model.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here. The `:8080` server is registered in [`model-layer`](../model-layer/) — read it before starting, swapping or debugging the model.

```bash
python3 scripts/llm_client.py doctor
python3 scripts/llm_client.py "explain ROCm FP4 quantization" --out /tmp/essay.md   # full text on disk, nothing in context
```

Entry points:
- `scripts/llm_client.py`

## Layout

```
local-llm/
├── README.md
├── scripts/
│   └── llm_client.py
├── tests/
│   └── test_local_llm.py
├── SKILL.md
└── config.json
```

## Related

- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
