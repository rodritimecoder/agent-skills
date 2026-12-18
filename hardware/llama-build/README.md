# llama-build — Keep the upstream llama.cpp checkout and its llama-server binaries current, and remember its patches

Keep the upstream llama.cpp checkout and its llama-server binaries current, remember model-specific patches, and map every build, fork and prebuilt dist to the launcher or rig macro that serves it. Use when the user wants to update llama.cpp, rebuild llama-server, check is my llama build stale / which binary the rig is using, ask where a build lives or which fork produced a binary, or record a patch for a model.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/llama_build.py`

## Layout

```
llama-build/
├── README.md
├── patches/
│   ├── README.md
│   ├── ledger.json
│   ├── navidc-ocr-11ee4f54.patch
│   ├── nemotron-3.5-rerank-8b-8f06d408.patch
│   └── nemotron-3.5-rerank-native-rerank.patch
├── scripts/
│   └── llama_build.py
├── CONTEXT.md
└── SKILL.md
```

## Related

- [CONTEXT.md](./CONTEXT.md)
- Domain: [hardware](../../README.md)
- Repo root: [README.md](../../README.md)
