# github-architect — committing or pushing work, syncing repositories between machines, making a repo private

Committing or pushing work, syncing repositories between machines, making a repo private, shielding secrets before a push, or bootstrapping a fresh workstation from GitHub. Disciplined git-sync protocol (Look, Guard, Commit, Gate, Pull, Push, Report), secret and blob shielding, and zero-drive workstation onboarding, driven by the `github-architect` and `git-sync` CLIs.

## Use

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

```bash
git-sync guarded-commit --repo PATH -m "message"   # path-scoped, secret/blob-shielded commit
sync-skills publish -m "feat(scope): subject"      # commit + push + syndicate + propagate
```

Entry points:
- `scripts/git_sync.py`
- `scripts/github_architect.py`
- `scripts/publication_guard.py`

## Layout

```
github-architect/
├── README.md
├── references/
│   ├── capabilities.md
│   └── commit-messages.md
├── scripts/
│   ├── git_sync.py
│   ├── github_architect.py
│   └── publication_guard.py
├── tests/
│   └── test_github_architect.py
└── SKILL.md
```

## Related

- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
