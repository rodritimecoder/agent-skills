# `mcp-mounts`

Domain-grouped `mcpfs-fusefs` mount manager with progressive disclosure (`INDEX.md` -> local `search` -> bounded `help` -> timed `call`).

## Files

- [`SKILL.md`](./SKILL.md) — registry schema, commands, and exit codes.
- [`bin/mcp-mounts`](./bin/mcp-mounts) — POSIX launcher shim resolving symlinks to `scripts/mcp_mounts.py`.
- [`scripts/mcp_mounts.py`](./scripts/mcp_mounts.py), [`scripts/config.py`](./scripts/config.py), [`scripts/runtime.py`](./scripts/runtime.py) — stdlib-only CLI, TOML config validator, and FUSE mount lifecycle runtime.
- [`tests/test_mcp_mounts.py`](./tests/test_mcp_mounts.py) — unit and live FUSE integration tests.

- Repo root: [README.md](../../README.md)
