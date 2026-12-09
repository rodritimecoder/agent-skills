# edstem-cli — Read and post on Ed Discussion and Ed Courses

Read and post on Ed Discussion and Ed Courses: list courses, browse and search forum threads, read a thread and its comments, post a question or reply, open cloud IDE workspaces, and list lessons. Use for class forums, threads, course announcements, and assignments.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

Entry points:
- `scripts/ed_cli.py`
- `scripts/ed_ws.js`
- `scripts/workspace_sync.py`

## Layout

```
edstem-cli/
├── README.md
├── references/
│   ├── api_reference.md
│   ├── commands.md
│   └── setup.md
├── scripts/
│   ├── ed_cli.py
│   ├── ed_ws.js
│   └── workspace_sync.py
├── tests/
│   ├── test_ed_cli.py
│   └── test_workspace_sync.py
├── .env
├── .env.example
├── .gitignore
└── SKILL.md
```

## Related

- Domain: [academic](../../README.md)
- Repo root: [README.md](../../README.md)
