# decision-model — Calibrated decision and visual grounding engine for the :8083 slot

Calibrated decision and visual grounding engine for the :8083 slot. Use this skill when you need a calibrated yes/no, a categorical choice, a numeric score, a visual bounding box, or a performance/memory question about a decision candidate — which model is loaded, how fast it runs, its RAM/VRAM needs, or whether it runs on ONNX or CPU.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/decision_model.py`

## Layout

```
decision-model/
├── README.md
├── modules/
│   ├── eval_golden.py
│   ├── gguf_meta.py
│   ├── glide_serve.py
│   ├── h2o_serve.py
│   ├── pplx_decider.py
│   └── valen_int4_serve.py
├── scripts/
│   └── decision_model.py
├── tests/
│   ├── test_box_gate.py
│   ├── test_h2o_v2_pins.py
│   ├── test_model_guard.py
│   └── test_payload_images.py
├── CONTEXT.md
├── SKILL.md
└── requirements-dev.txt
```

## Related

- [CONTEXT.md](./CONTEXT.md)
- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
