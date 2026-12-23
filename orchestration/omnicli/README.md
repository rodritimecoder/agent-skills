# omnicli — Exec-only Code Mode gateway over the workstation tool catalog

Pi-compatible Code Mode gateway over the workstation skill/tool catalog. One model-facing tool, `codemode{code}`, runs one JavaScript plan in QuickJS-WASM — no Node, filesystem, network, or timers — and only what the script returns or prints enters context. Tool calls run as host subprocesses; use `isolate-run` or `subagent-spaces` for untrusted or host-mutating work.

## Surface

Loaded by your agent harness from the skill surface. The agent contract is [`SKILL.md`](./SKILL.md) — read it before invoking anything here.

- Harness tool: `codemode{code}`. `code` is the raw body of an async function (not JSON, no fence).
- Inside the plan, only **policy-enabled** tools exist. Discover in memory:
  - `ALL_TOOLS` — rendered declarations for the enabled tools
  - `api(...)` — a namespace, a tool by name, or `{ query, namespace? }`
  - `searchTools(q, { limit?, namespace? })` — BM25 over name, description and parameters
  - `describeTool(name)` / `describeNamespace(name)` — exact contract declarations
  - `searchSkills(q, { limit? })` — `SKILL.md`-body FTS5 (with in-memory fill); returns `[{ name, description, location }]` where `location` is the `SKILL.md` path to read natively
- Execute with `await tools.<name>(args)`; typed local models are `models.*` (`classify`, `generateImages`, registry queries).
- Output: `text()`, `image()`, `console.log()`, `exit()`, `return`; `store(k, v)` / `load(k)` persist JSON across calls in a session; printed output is capped by the output-token budget and the full text spills to a temp file.
- Optional first line: `// @options: {"max_output_tokens": 10000, "timeout_ms": 60000}`.

## CLI

```bash
omnicli exec [script|-] [-c JS] [--session ID] [--timeout SEC] [--timeout-ms MS]
             [--max-output-tokens N] [--max-calls N] [--out FILE] [--quiet] [--json]
omnicli index [--check] [--rebuild] [--no-contracts] [--json]
omnicli enable|disable <tool_id|--all> [--json]
omnicli policy [<tool_id>|enable <id>|disable <id>] [--json]
omnicli status [--json]
```

`exec` is the default verb; Python plans (`--lang py`, `.py`) are retired and exit `2`. Catalog state is `catalog.db` under `~/.local/share/omnicli/`; `index --check` compares its fingerprint against `SKILL.md` files, tool scripts and the builder, and `index --rebuild` extracts contracts from Python argparse probes, Node `parseArgs` probes, `--help` or `--omni-schema`. Per-tool enablement lives in `policy.json` beside the catalog, default-closed for new tools, with changes appended to `policy.log.jsonl`.

## Faces

| Face | What it exposes | Guardrails |
| :--- | :--- | :--- |
| CLI (`omnicli.mjs`) | `omnicli exec` and the verbs above | 300 s per tool call; call budget (`--max-calls`, default 100); output-token budget |
| OpenCode plugin (`plugin/omnicli-route.js`) | `codemode` tool + route system line | `bash`/`shell` commands checked by `guard-hooks`; reply capped at 16,000 B |
| Antigravity hook (`hooks/agy_omnicli_hook.py`) | route system line | injected at session start/first call and every 25th invocation |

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
├── README.md
├── REVIEW.md
├── CONTEXT.md
├── SKILL.md
├── omnicli.mjs
├── hooks/agy_omnicli_hook.py
├── lib/{catalog,codemode,mcp,models,pi-discovery,policy}.mjs
├── plugin/{omnicli-route.js,omnicli-route.test.mjs}
├── tests/ (node:test suites, pi-parity, bench)
└── package.json
```

## Related

- [CONTEXT.md](./CONTEXT.md)
- [SKILL.md](./SKILL.md)
- Domain: [orchestration](../../README.md)
- Repo root: [README.md](../../README.md)
