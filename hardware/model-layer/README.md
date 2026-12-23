# model-layer — The model layer of this machine

The model layer of this machine: every local model server — llm (:8080), audio (:8081), ocr (:8082), decision (:8083/:8089), embed (:8084), llm-aux (:8091) — with its launcher script, weights files, health check, quirks and the skills that consume it, plus the llama-swap rig (:8000) via llama-rig. Use this skill when you need to start, stop, swap, debug or health-check a local model server, or before writing code that calls one — MUST READ first.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here. Liveness is `llama-rig status`, with a loopback health probe `curl -s http://127.0.0.1:<port>/health` (never infer it from an open port). The slot roster is generated from `ports.json`: a model swap edits the manifest and re-renders — never edit the roster in `SKILL.md`.

Entry points:
- `scripts/llama_rig.py`

## Layout

```
model-layer/
├── README.md
├── config/
│   ├── llama-router.ini
│   ├── llama-swap.yaml
│   └── port_registry.json
├── scripts/
│   └── llama_rig.py
└── SKILL.md
```

## Related

- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
