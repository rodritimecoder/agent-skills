# omnicli

Thin workstation catalog over Pi-native Code Mode. Pi imports the local package `pi/index.mjs` (`pi.skills: []`) and on `session_start` registers namespace `omnicli` at `exposure: codemode`: every policy-enabled catalog tool plus `omnicli__search_skills` (FTS5 over `SKILL.md` bodies, returns `{name, description, location}`). Identifiers come from `toCodemodeIdentifier(raw_id)` with deterministic `_2`/`_3` collision suffixes and `search_skills` reserved; schemas use `contract.inputSchema` or an open object fallback; a missing catalog is built once, stale state warns. `lib/tool-exec.mjs` re-checks `policy.decide` immediately before spawn and caps each tool call at 300 s / 16 MB.

Non-Pi hosts use the thin `omnicli exec` runtime (`lib/codemode.mjs`, `@earendil-works/pi-codemode` sandbox, discovery globals, `models.*`, store/spill) or the OpenCode plugin. MCP servers mount through `scripts/mcpfs-mount.sh` (`mcpfs` FUSE, trusted servers only, no omnicli policy gate); port facts live in root `CONTEXT.md`/`ports.json`.

```
omnicli {exec,index,enable,disable,policy,status}   # exec is the CLI equiv. of codemode
```

| Path | Holds |
|---|---|
| `pi/index.mjs` | Pi namespace registration + `omnicli__search_skills` |
| `lib/` | catalog (SQLite + FTS5 docs), tool-exec (policy check + spawn), codemode (thin sandbox runtime), models, policy |
| `scripts/mcpfs-mount.sh` | mcpfs up/down/probe with FUSE checks and trusted-only refusal |
| `plugin/`, `hooks/` | OpenCode/Antigravity routing; OpenCode checks `bash`/`shell` via `guard-hooks` |
| `tests/` | node:test suites, bench |

Catalog/policy state lives under `~/.local/share/omnicli/`. `local/*` retired: inference is `models.*` plus standalone skills. Ports/models/state: root `CONTEXT.md`.
