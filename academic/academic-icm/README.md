# academic-icm — a whole university course needs one hub

A whole university course needs one hub: pull Canvas LMS courses, modules, assignments and grades (canvas-cli), grab Zoom cloud lecture recordings and slide keyframes (zoom-recorder), then build Cornell notes, Anki TSV decks and an interactive study portal with spaced-repetition review. CLI `academic-icm` subcommands: canvas, zoom, graph index/search/recall, cornell --anki, srs review, verify (5 gates), smart-check, status, audit, compile, serve --port 8765, stamp-video.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/academic_icm.py`

## Layout

```
academic-icm/
├── README.md
├── modules/
│   └── graph-memory/
├── scripts/
│   └── academic_icm.py
└── SKILL.md
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
