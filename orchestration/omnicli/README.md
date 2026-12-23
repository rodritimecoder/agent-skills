# omnicli — thin workstation catalog for Pi-native Code Mode

Pi-native Code Mode workstation catalog. The local Pi package registers namespace `omnicli` (policy-enabled catalog tools + `omnicli__search_skills`) at `exposure: codemode` on `session_start`; Pi's native `codemode` + `tool_search` host the plan. Non-Pi hosts use the thin `omnicli exec` runtime (QuickJS via `@earendil-works/pi-codemode`). Canonical machine architecture: repo-root `CONTEXT.md` § Discovery.

## Surface

Agent contract: [`SKILL.md`](./SKILL.md).

- Pi host: `api("omnicli")` lists enabled tools; schemas use `contract.inputSchema`; identifiers are deterministic with `_2`/`_3` dedup; the catalog is built once when missing and warns when stale; disabled tools are unregistered and policy is re-checked before spawn (`lib/tool-exec.mjs`).
- `omnicli__search_skills { query, limit? }` → SQLite FTS5 over `SKILL.md` bodies, returning `{ name, description, location }` for native reads.
- CLI/plugin plan (`omnicli exec`): discovery globals `ALL_TOOLS`, `api(...)`, `searchTools`, `describeTool`/`describeNamespace`, `searchSkills`; `models.*`; `text()`, `image()`, `console.log()`, `exit()`, `return`, `store`/`load`; optional `// @options: {"max_output_tokens": 10000, "timeout_ms": 60000}`.

## CLI

```bash
omnicli exec [script|-] [-c JS] [--session ID] [--timeout SEC] [--timeout-ms MS]
             [--max-output-tokens N] [--max-calls N] [--out FILE] [--quiet] [--json]
omnicli index [--check] [--rebuild] [--no-contracts] [--json]
omnicli enable|disable <tool_id|--all> [--json]
omnicli policy [<tool_id>|enable <id>|disable <id>] [--json]
omnicli status [--json]
```

`exec` is the default verb; Python plans exit `2`. Catalog state is `catalog.db` under `~/.local/share/omnicli/`; `policy.json` beside it is fail-closed (`policy.log.jsonl` audit).

## Faces

| Face | Contract | Guardrails |
| :--- | :--- | :--- |
| Pi package (`pi/index.mjs`) | namespace `omnicli` tools + `omnicli__search_skills` at `exposure: codemode` | policy re-check before spawn; 300 s timeout; 16 MB cap |
| CLI (`omnicli.mjs`) | `omnicli exec` and verbs above | call budget (default 100); output-token budget; policy re-check |
| OpenCode plugin (`plugin/omnicli-route.js`) | `codemode` tool + route line | `bash`/`shell` checked by `guard-hooks`; reply capped 16,000 B |
| Antigravity hook (`hooks/agy_omnicli_hook.py`) | route line | first call + every 25th invocation |

## MCP via mcpfs

MCP servers reach the workspace through `openai/mcpfs` (read-only FUSE mount), not an `omnicli` MCP server. Prerequisites: `/dev/fuse`, `fusermount3`, `mountpoint`, and `mcpfs-fusefs` (`MCPFS_FUSE_BIN`, default `~/src/mcpfs/target/release/mcpfs-fusefs`). Mounts live under `~/.local/share/omnicli/mcpfs/<name>` (`OMNICLI_MCPFS_ROOT` overrides the root).

```bash
orchestration/omnicli/scripts/mcpfs-mount.sh up --trusted docs https://host.example/mcp
orchestration/omnicli/scripts/mcpfs-mount.sh up --trusted local stdio:// -- python3 server.py
~/.local/share/omnicli/mcpfs/docs/search --tools 'query'
~/.local/share/omnicli/mcpfs/docs/tools/<tool> --flag value
orchestration/omnicli/scripts/mcpfs-mount.sh down docs
orchestration/omnicli/scripts/mcpfs-mount.sh probe
```

Mounted tools are executable Bash scripts run directly with the user's permissions: **omnicli policy does not gate them**. Mount only trusted MCP servers; use `isolate-run`/`subagent-spaces` for untrusted servers. The helper refuses an unacknowledged mount (`--trusted` or `OMNICLI_MCPFS_TRUSTED=1`), checks FUSE prerequisites, and `down`/`probe` unmount with `fusermount3` and remove the mount root.

## Layout

```
orchestration/omnicli/
├── README.md, CONTEXT.md, SKILL.md, REVIEW.md
├── omnicli.mjs, package.json
├── pi/index.mjs
├── lib/{catalog,codemode,models,policy,tool-exec}.mjs
├── scripts/mcpfs-mount.sh
├── plugin/{omnicli-route.js,omnicli-route.test.mjs}
├── hooks/agy_omnicli_hook.py
└── tests/ (node:test suites, bench)
```

## Related

- [CONTEXT.md](./CONTEXT.md)
- [SKILL.md](./SKILL.md)
- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
