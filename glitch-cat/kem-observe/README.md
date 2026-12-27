# kem-observe

Skill contract: [SKILL.md](./SKILL.md). Detailed trace segmentation, safety invariants, and multi-harness notes: [references/operations.md](./references/operations.md).

Local Langfuse v4 operations for OpenCode (inherited by T3 delegates using the OpenCode
provider), plus read-side queries for Pi (`@langfuse/pi-observability-plugin` and the local
Pi context ledger) and Antigravity (`agy-observe`). Langfuse owns capture, the trace tree,
token/cost data, and the stock UI. This skill is the deployment and lifecycle wrapper around
local Langfuse and the official OpenCode observability plugin.

**There is no custom viewer and no custom capture code.** Do not add a SQLite trace store,
a capture plugin, or a Langfuse clone. Model traffic is not rerouted through an AI gateway.

## Pinned stack and prerequisites

- Langfuse server **4.85.0**, local Podman Compose project `kem-observe-langfuse`.
- Official plugin **`@langfuse/opencode-observability-plugin@0.7.0`**.
- Python 3.10+, Node >=22, OpenCode >=2.0.4, and Podman Compose.
- Loopback ports `3000` and `9090` free.

| Service | URL |
| :-- | :-- |
| Stock Langfuse UI/API | `http://127.0.0.1:3000` |
| MinIO | `http://127.0.0.1:9090` |

Only those two host ports are published, both on `127.0.0.1`. Database/cache ports stay
inside the Compose network. There is no tailnet exposure in v1.

## Quick start

```bash
kem-observe setup
kem-observe doctor
kem-observe open
```

After a turn, jump straight to its waterfall:

```bash
kem-observe last          # time · duration · tokens · tools · timeline URL
kem-observe open --last   # same trace, opened in Langfuse's Timeline view
kem-observe last --session SES_ID   # that session's newest turn, not just the newest overall
kem-observe open --session SES_ID   # open that session's newest turn in the Timeline view
```

`last` selects the newest turn for `environment=development` and `userId=rodri` from
Observations API v2, then rolls up generation usage and tool/error counts for that trace.
Pass `--harness {opencode,pi,agy,all}` (default `opencode`) on `last`, `open`, or `episodes`
to target OpenCode (`opencode.turn`), Pi (`Conversational Turn` / `Subagent Turn`),
Antigravity (`agy.turn`), or all three. It is a lookup and a URL, not a viewer. With
`--session SES_ID` the `sessionId` filter is applied by Observations API v2, so a newer
builder or nonce turn cannot displace the turn you are joining — an unmatched session reports
failure instead of silently showing a different turn.

Reading a trace follows the Kem loop (kem-mode `observability-trace`): open the failed run's
trace before reprompting, find the earliest wrong step (prompt, tool, or context), fix that
one step, and rerun. One trace explains one run — reliability needs evaluation across many
runs. The CLI does capture, proof, and rollup, plus explicit-invoke `diff`/`evaluate`
(below); judging which step was wrong stays with the operator/agent in the stock UI. The
traces it reads are plugin-captured session observations, never
creator-vault transcripts.

`kem-observe episodes [--skill NAME] [--trace ID] [--since TIME]` is the read-side version of
Kem's “run your skill, every run becomes a trace”: it segments recent turns at skill anchors
(`skill` tool invocation = explicit; `read` of a `SKILL.md` = inferred; no anchor = one
labelled whole-turn episode) and rolls up duration, generations, tools, tokens, errors, and a
`firstError` pointer (where it broke) per episode, plus a cross-run `episodeSummary` (count,
traces, median duration/tokens, total errors) for inconsistency across runs, newest first,
over at most the 20 newest turns in the window. It writes nothing.
`kem-observe open --trace ID` opens one specific trace's timeline (vs `--last` for the newest,
or `--session SES_ID` for that session's newest).

### Context ledger views (Pi, read-only)

The Pi `context-window` extension appends one schema-v1 JSONL row per qualifying request to
`context.jsonl` in the deployment root (`0600`; override with `KEM_OBSERVE_CONTEXT_LEDGER`,
`~` expanded). Rows carry token counts, the nine context categories, and per-section /
per-skill / per-context-file / per-tool estimates — names, paths and token counts only,
never prompt, assistant, thinking or tool content. `kem-observe context` reads it without
creating or modifying files:

```bash
kem-observe context                    # last (newest row overall)
kem-observe context history --limit 10 --session SES_ID
kem-observe context diff --session SES_ID
kem-observe context details --session SES_ID --json
```

Unfiltered `last`/`details` pick the newest row overall and report `session: null`;
`history` lists all sessions newest-first; `diff` without `--session` compares the newest
two rows of the newest row's session. `diff` reports category deltas plus `added` /
`removed` / `changed` per-skill, per-context-file and per-tool entries. Missing/empty ledger,
unknown session, `diff` with fewer than two rows, and corrupt lines exit `1` (corrupt errors
name `<path>:<line>`); bad arguments exit `2`.

Scoring is explicit and caller-supplied: after a skill's own checks run (tests, verify, exit
codes — never the model's self-grade), record the outcome with
`kem-observe score --trace ID --name verification --value 1 --skill NAME --comment "…"`. The
score is POSTed to Langfuse for UI visibility and appended to a local ledger
(`scores.jsonl`, 0600) — needed because this events_only deployment has no score-read API, so
the ledger is what `episodes` aggregates into `scoreSummary` (count/mean/min/max per name).
`score` itself runs no checks and assigns no values; `evaluate` (below) is the explicit
invoker that runs a registered check and supplies its exit-mapped value.

### Diff and evaluate (explicit invoke only)

```bash
kem-observe diff --trace A --trace B [--skill NAME]
kem-observe evaluate --skill NAME --trace ID [--observation ID] [--force]
```

`diff` is read-side alignment inference over existing observations (no capture, writes
nothing): it aligns `GENERATION`/`TOOL` steps by `(type, name)` key — tool inputs are not
compared, so equal means key-equal, not identical runs — resynchronising after inserts or
deletes, and surfaces `firstDivergence`. With `--skill` it uses the first matching episode
only (span disclosed in the output `scope`). `evaluate` runs the skill's check from
`eval-registry.json` (argv only, never a shell) and records the exit-mapped value through
the same score path; its provenance comment carries argv, exit/timeout/error (runner
failure → `0.0`), duration, and git commit (`+dirty` when dirty, `unknown` on git
failure) — the check runs today's code, not episode-time code.
Unknown skill exits 3 with no score; a duplicate is refused unless `--force`. Neither
command runs on reads: `last`/`episodes` stay side-effect free.

`setup` runs preflight, ensures deployment files and secrets, starts Langfuse with a bounded
readiness wait, enables the official OpenCode plugin, and runs doctor. On first use, sign up
in the stock UI. Headless initialization creates organization `kem-observe` and project
`local`; default organization/project IDs and `VIEWER` roles place the first normal signup in
that project. Langfuse ships no default password.

Run OpenCode normally, then prove a fresh turn:

```bash
NONCE="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
cd /tmp/opencode
opencode run "Reply with exactly: kem-lf-smoke-$NONCE"
kem-observe verify --nonce "$NONCE"
kem-observe open
```

`verify` runs its own nonce prompt, then queries `GET /api/public/v2/observations` with raw
I/O, usage, trace context, bounded timestamps, environment/user filters, and cursor
pagination. Because ingestion is asynchronous, it polls the proof once per second for up to
30 seconds while running the nonce prompt only once. It succeeds only when a trace has root
`opencode.turn` whose raw input contains the nonce and at least one child `GENERATION`. It
returns trace IDs and stock UI URLs; on timeout it exits 1 with the last proof preserved. It
never falls back to the removed legacy trace API.

## Command contract

| Command | Side effects | Prerequisites |
| :-- | :-- | :-- |
| `setup [--force] [--allow-env-override]` | Ensure deployment/secrets; `up`; credentials + `configure`; doctor | Python, Node, OpenCode, Podman Compose, free ports |
| `up` | Create/start containers; recreate a container whose process is gone; bounded readiness wait | Deployment initialized |
| `down` | Stop/remove containers only; never `-v` | Podman Compose |
| `status [--json]` | Read-only service/config summary | None |
| `doctor [--json]` | Read-only versions, ports, health, permissions, ownership, env warnings | None |
| `open [--last | --trace ID | --session SES_ID] [--harness opencode|pi|agy|all]` | Open `http://127.0.0.1:3000`, the newest turn's timeline, one trace's timeline, or a session's newest turn | Service healthy |
| `last [--since TIME] [--session SES_ID] [--harness opencode|pi|agy|all] [--json]` | Read the newest turn (or that session's newest) and roll up its usage; print a timeline URL | Service and tracing enabled |
| `episodes [--skill NAME] [--trace ID] [--since TIME] [--harness opencode|pi|agy|all] [--json]` | Segment recent turns into skill episodes and roll up each; read-only | Service and tracing enabled |
| `score --trace ID --name NAME --value N --comment TEXT [--skill NAME] [--observation ID] [--json]` | POST a caller-supplied check result as a trace score + append to local ledger | Service and tracing enabled |
| `diff --trace A --trace B [--skill NAME] [--json]` | Read-only alignment of two traces' steps (repeat `--trace` exactly twice; `--skill` = first matching episode only); writes nothing | Service and tracing enabled |
| `evaluate --skill NAME --trace ID [--observation ID] [--force] [--json]` | Run the skill's registry check (argv only) and record its exit-mapped value as a trace score + ledger entry, with provenance comment | Registered skill in `eval-registry.json`; service and tracing enabled |
| `context [last|history|diff|details] [--session S] [--limit N] [--json]` | Read-only views over the local Pi context ledger (newest row, history summaries, turn-to-turn category/item diff, per-item details) | Local `context.jsonl` or `KEM_OBSERVE_CONTEXT_LEDGER` |
| `sessions | session <id> | show <trace|last> [--span REF] [--all] | artifact <trace|last> --span REF` | Read-only zero-daemon inspection of local Schema v1 JSONL traces (`_tools/local_traces.py` + `_tools/mcp_tags.py`); never creates files | Local `KEM_OBSERVE_HOME/traces` |
| `mcp [--since W] [--group G] [--session S] [--harness H] [--json]` | Aggregate MCP calls, latency, errors, and timeouts across local JSONL traces | Local `KEM_OBSERVE_HOME/traces` |
| `capture [on|off|status] | prune [--max-days D] [--max-mb M] [--dry-run]` | Toggle local `capture-disabled` kill switch; prune only `<home>/traces` and `<home>/artifacts` | Local `KEM_OBSERVE_HOME` |
| `verify [--nonce N] [--since TIME] [--json]` | Run nonce prompt(s); query Observations API v2; return proof | Service and tracing enabled |
| `enable [--force]` | Recover credentials from deployment env; install official plugin via CLI; write owned credentials; reload/await plugin | Initialized deployment |
| `disable` | Remove only managed plugin/credentials; reload; preserve data/config | None |

`--json` is global: `kem-observe --json status` and `kem-observe status --json` are equivalent.
Every command emits one envelope with `ok`, `command`, `exit`, `data`, and `error`. Exit codes:

- `0` — pass.
- `1` — runtime failure.
- `2` — usage error.
- `3` — missing dependency or unconfigured deployment.

For `setup` and `enable`, `--force` backs up and replaces unowned
Langfuse credentials; for `evaluate`, `--force` allows recording a duplicate score.
`--allow-env-override` is accepted only by `setup`; without it,
conflicting `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` variables fail closed. When explicit,
it waives only preflight's exact dual-key credential override error; every other preflight
error still stops setup. Doctor always warns about those variables. Public keys, secret
keys, passwords, tokens, and known env secret values are redacted from JSON and text output.

With no running OpenCode server, reload means "applies on next start." With a server, the
integration uses `opencode reload` and a bounded `opencode plugin list` readiness wait.

## Files and ownership

| Path | Owner / mode | Purpose |
| :-- | :-- | :-- |
| `~/.local/share/kem-observe/langfuse/` | skill, `0700` | Compose/env deployment root |
| `~/.local/share/kem-observe/langfuse/docker-compose.yml` | skill, `0600` | Pinned local stack |
| `~/.local/share/kem-observe/langfuse/.env` | skill, `0600` | Generated secrets and init settings |
| `~/.local/share/kem-observe/langfuse/context.jsonl` | written by Pi `context-window` extension, read by skill; `0600` | Per-request context snapshot ledger (token counts, names/paths only; no content bodies) |
| `~/.config/opencode/opencode.json(c)` | operator, preserved | Official `opencode plugin add/remove` mutates only the managed entry after a private backup |
| `~/.config/opencode/opencode-langfuse.json` | skill when sidecar matches, `0600` | `publicKey`, `secretKey`, loopback `baseUrl`, `environment=development`, `userId=rodri` |
| adjacent ownership sidecar | skill, `0600` | SHA-256 of the credential bytes |

Existing unowned credentials cause a refusal with backup instructions. `enable --force` or
`setup --force` may replace them only after a private backup. `disable` removes credentials
only when the ownership hash matches; it never removes unrelated OpenCode keys, plugins, or
providers. Standalone `enable` recovers the key pair from the persistent deployment env via
`deploy.credentials()`, so it can recreate the managed credential file after `disable`.

## Privacy boundary

The official plugin sends completed OpenCode telemetry to the local Langfuse project,
including **prompts, assistant messages, reasoning output, and tool inputs and outputs**.
Loopback and local storage reduce exposure; they do not make sensitive content safe to keep.
Disable tracing before work that must not be persisted. Trace data remains in Langfuse's
persistent named volumes until the operator explicitly destroys them.

The local Pi context ledger is separate and deliberately body-free: rows store only names,
paths and token counts (no prompt, assistant, thinking or tool content), file mode `0600`
in a `0700` directory; `kem-observe context` reads it read-only and never creates it.

## Environment and volume recovery are coupled

The generated `.env` contains the secrets that protect the database and other backing
services. The fixed Compose project name lets the deployment detect surviving volumes. If
`.env` is lost while any managed volume exists, startup refuses silent secret rotation:
restore the matching env and volume backup together. Do not generate a fresh env and point it
at old volumes.

Back up the deployment root (including `.env`) and every fixed-name Langfuse volume as one
recovery set. Store the set privately. Restoring only volumes, or only `.env`, is not a
supported recovery path.

## Disable, stop, and manual volume removal

These operations are intentionally different:

```bash
kem-observe disable   # tracing only; preserves Langfuse data
kem-observe down      # containers only; preserves volumes
```

Neither command passes `-v`. Manual volume destruction is irreversible and is **not** part
of normal disable/down. After taking a verified backup, the exact default procedure is:

```bash
kem-observe down
podman compose \
  --project-name kem-observe-langfuse \
  --env-file "$HOME/.local/share/kem-observe/langfuse/.env" \
  --file "$HOME/.local/share/kem-observe/langfuse/docker-compose.yml" \
  down --volumes
```

That removes the Compose project's containers, network, and named volumes. A later
`kem-observe setup` starts a fresh data set. Do not run this procedure merely to restart,
upgrade, disable tracing, or recover a missing env file.

## Multi-harness support (OpenCode, Pi, Agy)

- **OpenCode / T3-through-OpenCode:** loads the global OpenCode configuration and official
  `@langfuse/opencode-observability-plugin@0.7.0` (`opencode.turn`).
- **Pi (`--harness pi`):** uses `@langfuse/pi-observability-plugin` (`Conversational Turn` /
  `Subagent Turn`), queried read-side by `kem-observe`.
- **Antigravity (`--harness agy`):** uses the standalone `agy-observe` hook adapter
  (`agy.turn`), exporting OTel spans over loopback OTLP/HTTP and enriching generations and
  tool spans from the turn's `transcriptPath` JSONL slice (tokens, thinking, assistant output,
  tool output, exit code). Install/check it from its own checkout (`agy-observe install`,
  `agy-observe status --json`).
- **Cross-harness `diff`:** accepts any root observation in `ALL_TURN_NAMES`.

No T3-specific capture code is added. v1 does not promise full T3 subagent-tree parity; the
required OpenCode proof is a real delegate turn with its own nonce.

## Layout and checks

```text
glitch-cat/kem-observe/
├── _tools/kem_observe.py       # operator CLI
├── _tools/local_traces.py      # zero-daemon local JSONL trace reader/pruner
├── _tools/mcp_tags.py          # read-side MCP span classifier/aggregator
├── templates/                  # C1-A deployment template (separate owner)
├── tests/test_cli.py
├── tests/test_deploy.py
├── tests/test_local_traces.py
├── tests/test_opencode.py
├── tests/test_provenance.py
├── SKILL.md
├── SOURCES.md
├── README.md
├── CONTEXT.md
└── AGENTS.md
```

C1-C checks never deploy services or mutate real HOME:

```bash
python3 -m unittest discover -s glitch-cat/kem-observe/tests -p 'test_cli.py'
python3 -m unittest discover -s glitch-cat/kem-observe/tests -p 'test_deploy.py'
python3 -m unittest discover -s glitch-cat/kem-observe/tests -p 'test_opencode.py'
python3 -m unittest discover -s glitch-cat/kem-observe/tests -p 'test_provenance.py'
python3 -m json.tool cli-manifest.json >/dev/null
test "$(readlink -f kem-observe)" = "$(pwd)/glitch-cat/kem-observe"
test -x glitch-cat/kem-observe/_tools/kem_observe.py
glitch-cat/kem-observe/_tools/kem_observe.py --help >/dev/null
```

The top-level `kem-observe` link is the portable skill-discovery link to the directory. The
executable CLI is installed as `~/.local/bin/kem-observe` by `sync-skills` from
`cli-manifest.json`.
