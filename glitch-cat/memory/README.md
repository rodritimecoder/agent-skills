# memory — Four-layer agent memory over plain markdown

Four-layer agent memory over plain markdown: transcripts, notes, a linked wiki, and a small injected header. A second agent (observer) turns session logs into observations; a dreamer consolidates them offline, cross-references notes against the transcripts they cite, builds one wiki page per entity, and promotes durable facts into a budgeted header — correcting wrong notes instead of stacking them.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

## Layout

```
memory/
├── 01_transcripts/
├── 02_notes/
├── 03_wiki/
│   ├── entities/
│   └── topics/
├── 04_context/
├── README.md
├── _templates/
│   ├── entity.md
│   └── note.md
├── _tools/
│   ├── agy_ingest.py
│   ├── cycle.sh
│   ├── dreamer.py
│   ├── links.py
│   ├── mem.py
│   ├── memory-capture.js
│   └── observer.py
├── references/
├── tests/
│   ├── test_agy_ingest.py
│   ├── test_capture.mjs
│   └── test_gates.py
├── AGENTS.md
├── CONTEXT.md
└── SKILL.md
```

## Related

- [AGENTS.md](./AGENTS.md)
- [CONTEXT.md](./CONTEXT.md)
- Domain: [glitch-cat](../../README.md)
- Repo root: [README.md](../../README.md)
