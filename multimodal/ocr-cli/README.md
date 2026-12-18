# ocr-cli — LightOnOCR-3-0.8B OCR hub on :8082

LightOnOCR-3-0.8B OCR hub on :8082: transcribe documents, PDFs, slides, screenshots and scans into Markdown, with optional grounding that returns typed blocks, 0-1000 boxes, figure crops and chart tables. Use this skill when you need to read text out of an image, screenshot or scanned page, to OCR a PDF or slide deck, or to pull figures out of a page.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
ocr-cli/
├── README.md
├── modules/
│   ├── fix_escaped_dollars.py
│   ├── grounding.py
│   ├── ocr_engine.py
│   └── postprocess_ocr_markdown.py
├── tests/
│   ├── test_ocr.py
│   ├── test_ocr_start.py
│   ├── test_page_scale.py
│   └── test_postprocess.py
├── SKILL.md
└── ocr.py
```

## Related

- Domain: [multimodal](../../README.md)
- Repo root: [README.md](../../README.md)
