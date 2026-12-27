---
name: mcp-mounts
description: "Manage mcpfs FUSE mounts, search, help, and calls."
---

# mcp-mounts

Manage domain-grouped `mcpfs-fusefs` mounts with progressive disclosure: inspect `INDEX.md`, run local `search`, read bounded `help`, then invoke `call` with timeout handling.

## Registry & Layout

- Config: `$MCP_MOUNTS_CONFIG` or `${XDG_CONFIG_HOME:-~/.config}/mcpfs/mounts.toml` (`chmod 600`).
- Mount root: `$MCP_MOUNTS_ROOT` or `${XDG_RUNTIME_DIR:-/run/user/<uid>}/mcp` (`0700`, never inside a git repo).
- Index: `<mount_root>/INDEX.md` (updated by `up`, `down`, `refresh`, `list --write-index`).
- State/logs: `$MCP_MOUNTS_STATE` or `${XDG_STATE_HOME:-~/.local/state}/mcpfs` (`<group>.pid`, `<group>.log`, `<group>.meta.json`).

## Config Schema

```toml
[groups.docs]
description = "Documentation lookup"
trust = "ro" # "ro" (default) | "rw"
timeout = 5  # positive seconds (upstream RPC ceiling is 5s)

[groups.docs.servers.api]
uri = "https://example.invalid/mcp"
bearer_token_env = "API_TOKEN" # optional; requires https://
resources = ["memo://index"]   # optional
```

For stdio servers, set `uri = "stdio://"` and `command = ["python3", "srv.py"]` (`command` is rejected for non-stdio URIs).

## Commands

All commands accept `--json` before or after the subcommand.

- `mcp-mounts list [--write-index]` — show groups and live status (read-only by default).
- `mcp-mounts up <group> [--mcpfs-bin PATH]` — validate, reap stale mount, mount detached, refresh `INDEX.md`.
- `mcp-mounts down <group> | --all` — unmount, stop daemon, clear state, refresh `INDEX.md`.
- `mcp-mounts status [group] [--reap]` — inspect status/PID/trust; `--reap` cleans stale mounts.
- `mcp-mounts refresh <group>` — clean `down` then `up`.
- `mcp-mounts search <group> <query> [--tools] [--resources] [--skills] [--limit N]` — local AND search over `<mount>/search` (zero MCP calls).
- `mcp-mounts help <group> <tool> [--full] [--max-chars N]` — read tool header comments without executing.
- `mcp-mounts call <group> <tool> [--timeout S] [--] [args...]` — execute tool with stdin passthrough.
- `mcp-mounts doctor` — check `mcpfs-fusefs`, `/dev/fuse`, `fusermount3`, config perms, stale mounts, and 5s ceiling.

## Exit Codes

`0` ok, `1` runtime/mount/tool error, `2` usage/config error, `3` missing binary/dep/group/tool/unmounted, `124` timed out (`unknown outcome`: verify remote state before retrying).
