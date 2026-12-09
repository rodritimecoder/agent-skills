# doc-layout — Layout-aware document parsing

Layout-aware document parsing: PP-DocLayoutV3 detects all 25 region types (text, titles, formulas, tables, images) with boxes, polygon outlines and reading order; each region is cropped and OCR'd by a VLM; output is normalized Markdown. Uses a torch-free ONNX layout model plus any llama.cpp / OpenAI-compatible vision endpoint.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/doc_layout.py`
- `scripts/render_md.js`

## Layout

```
doc-layout/
├── README.md
├── scripts/
│   ├── doc_layout.py
│   └── render_md.js
├── tests/
│   └── test_doc_layout.py
└── SKILL.md
```

## Related

- Domain: [multimodal](../../README.md)
- Repo root: [README.md](../../README.md)
