---
name: kem-observe
description: "Local Langfuse tracing across harnesses."
compatibility: "Python 3.10+, Node >=22, OpenCode >=2.0.4, Podman Compose; Linux loopback."
allowed-tools: "Bash(kem-observe:*) Bash(opencode:*) Read"
---

# Kem Observe

A thin operator skill around local **Langfuse v4.85.0**, the official
**`@langfuse/opencode-observability-plugin@0.7.0`**, **`@langfuse/pi-observability-plugin`**
(Pi harness), and **`agy-observe`** (Antigravity CLI hook adapter with transcript-backed
parity). Langfuse captures the trace tree and renders the stock UI. This skill adds no viewer,
capture plugin, trace database, or model traffic proxy. It also reads the local Pi context
ledger (`context.jsonl`, written by Pi's `context-window` extension) read-side via
`kem-observe context` — body-free token/name/path rows, no Langfuse dependency.

## Step map (D/P/H)

- [D] Setup/doctor/verify lifecycle — `_tools/kem_observe.py`
- [P] Run a fresh turn; judge nonce trace in stock UI
- [H] Sign up once; decide disable for sensitive sessions

## Operating contract

1. Run `kem-observe setup`. It performs preflight, creates the private deployment, starts
   Langfuse, waits for readiness, enables the official OpenCode plugin, and runs doctor.
2. Open `http://127.0.0.1:3000` and sign up once. The first normal account is added to
   organization `kem-observe`, project `local`, with `VIEWER` access. No default password is
   shipped.
3. Use OpenCode normally. Do not hand-edit `opencode.json(c)` or the managed credentials.
4. Prove a fresh turn with `kem-observe verify --nonce <unique-nonce>`. Success requires a
   root `opencode.turn` containing the nonce and a child `GENERATION`, queried through
   `GET /api/public/v2/observations`.
5. Inspect the result in the stock Langfuse UI. `kem-observe last [--session SES_ID]` prints the
   newest turn (or that session's newest turn) as a timeline link; `kem-observe open --last
   [--session SES_ID]` opens it directly in the waterfall view. Use
   `kem-observe disable` before a session whose prompts, reasoning, or tool data must not be
   stored.

## Using traces — the Kem loop, and this skill's boundary

When a run misbehaves, open its trace before reprompting: `kem-observe last`, then the stock
UI timeline. Find the earliest wrong step (prompt, tool, or context), fix that one step, and
rerun — one trace explains one run; reliability needs evaluation across many runs (`observability-trace`).

`kem-observe episodes [--skill NAME] [--trace ID] [--since TIME]` segments recent turns read-side:
a `skill` tool call anchors explicitly, a `SKILL.md` read anchors inferred, `[kem mode:skill:<id>]`
matches at turn level (`anchorKind: skill-injected-turn` — injected ≠ invoked), and unanchored turns
become whole-turn episodes. Each rolls up duration, generations, tools, tokens, errors, `firstError`,
and cross-run `episodeSummary` (count, traces, median duration/tokens, total errors). With `--skill`,
it scans up to 200 newest traces (`tracesExamined`/`tracesTruncated`). Segmentation is inference over
existing observations, never new capture. `kem-observe doctor` checks deployment/plugin health, not
Claude Code's `/doctor` prompt audit.

`diff` and `evaluate` are explicit-invoke only (reads stay side-effect free; `diff` never captures).
`diff` aligns `GENERATION`/`TOOL` step keys and surfaces `firstDivergence`; semantic judgement stays
with the operator in the stock UI. `evaluate` runs the skill's registry check against **today's**
code and records its exit-mapped score with provenance comment:
`check: <argv> (exit <n>|timeout|error, <seconds>s, commit <short-sha>[+dirty]|unknown) :: <bounded redacted tail>`.
A recorded `0.0` (including runner `OSError` / `runner-error`) exits `0` when recorded; `scoreSummary`
aggregates per score name, while the full comment stays on the episode and ledger.

Boundary: this CLI owns capture proof, episode rollup, read-side alignment, read-side context
ledger views, and explicit `evaluate` scoring; `record_score` never runs checks. After running a
skill's own checks (never self-grade), record with
`kem-observe score --trace ID --name verification --value 1|0 --comment TEXT [--skill NAME]`.
Scores POST to Langfuse and append to the local ledger (the CLI source of truth in `events_only`
mode). It reads plugin-captured session observations, never creator-vault ASR transcripts.
`kem-observe context [last|history|diff|details]` reads only the local body-free Pi context
ledger (no service, deploy, or Langfuse calls); corrupt lines fail closed naming `<path>:<line>`.

## Commands

| Command | Purpose |
| :-- | :-- |
| `kem-observe setup [--force] [--allow-env-override]` | Full private deployment and OpenCode enablement |
| `kem-observe up` | Start containers and wait for readiness |
| `kem-observe down` | Stop/remove containers; never remove volumes |
| `kem-observe status [--json]` | Read-only service and OpenCode config summary |
| `kem-observe doctor [--json]` | Versions, ports, health, permissions, ownership, env warnings |
| `kem-observe open [--last | --trace ID | --session SES_ID] [--harness opencode|pi|agy|all]` | Open `http://127.0.0.1:3000`, the newest turn's timeline, one trace's timeline, or a session's newest turn |
| `kem-observe last [--since TIME] [--session SES_ID] [--harness opencode|pi|agy|all] [--json]` | Newest turn (or that session's newest): time, duration, tokens, tool count, timeline URL |
| `kem-observe episodes [--skill NAME] [--trace ID] [--since TIME] [--harness opencode|pi|agy|all] [--json]` | Read-side skill-episode segmentation + rollup over recent turns |
| `kem-observe score --trace ID --name NAME --value N --comment TEXT [--skill NAME] [--json]` | Record a caller-supplied external check as a trace score (POST + local ledger) |
| `kem-observe diff --trace ID --trace ID [--skill NAME] [--json]` | Read-side alignment of two traces' `GENERATION`/`TOOL` steps (repeat `--trace` exactly twice); no capture, writes nothing |
| `kem-observe evaluate --skill NAME --trace ID [--observation ID] [--force] [--json]` | Explicitly run a skill's registry check and record its exit-mapped value as a trace score (with provenance comment) |
| `kem-observe context [last|history|diff|details] [--session S] [--limit N] [--json]` | Read-only views over the local Pi context ledger: newest row, history, turn-to-turn diff, per-item details |
| `kem-observe sessions [--since W] [--harness H] [--json]` | List sessions from local JSONL traces (`KEM_OBSERVE_HOME`, zero daemon) |
| `kem-observe session <id> [--harness H] [--json]` | List local JSONL traces belonging to one session |
| `kem-observe show <trace|last> [--span <#N|ID>] [--all] [--harness H] [--json]` | Inspect a local JSONL trace's span table or single span with `[mcp:...]` tags |
| `kem-observe artifact <trace|last> --span <#N|ID> [--harness H] [--json]` | Print local artifact path(s) recorded on a span (no log dump) |
| `kem-observe mcp [--since W] [--group G] [--session S] [--harness H] [--json]` | Aggregate MCP calls, latency, errors, and timeouts across local traces |
| `kem-observe capture [on|off|status] [--json]` | Inspect or toggle the local trace capture kill switch (`capture-disabled`) |
| `kem-observe prune [--max-days D] [--max-mb M] [--dry-run] [--json]` | Delete only old/oversized files under `<home>/traces` and `<home>/artifacts` |
| `kem-observe verify [--nonce N] [--since TIME] [--json]` | Run a nonce prompt and prove the v4 observation tree |
| `kem-observe disable` | Remove only the managed plugin entry and owned credentials |
| `kem-observe enable [--force]` | Reinstall/configure the pinned official plugin |

`--json` is global and may appear before or after the command. Exit codes are `0` pass,
`1` runtime failure, `2` usage, and `3` missing dependency/unconfigured. API keys and
environment secrets are never printed.

## Safety invariants

- Deployment root: `~/.local/share/kem-observe/langfuse/` (`0700`); compose/env files are
  `0600`. Only `127.0.0.1:3000:3000` and `127.0.0.1:9090:9000` are published.
- Pi context ledger: `context.jsonl` (`0600`, `KEM_OBSERVE_CONTEXT_LEDGER` override) stores
  only token counts, names and paths — never prompt/assistant/thinking/tool bodies; the
  `context` reader is read-only and never creates the directory or ledger.
- `up` detects a container that reports `running` with no live process, removes that
  container, recreates its service, and reports the names in `recovered`; it never touches
  volumes. Readiness fails fast on that state instead of waiting out the timeout.
- Managed credentials: `~/.config/opencode/opencode-langfuse.json` (`0600`) plus its SHA-256
  ownership sidecar. `disable` removes credentials only when that hash still matches.
- Conflicting `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` values make `setup` fail unless
  `--allow-env-override` is explicit. Doctor always warns.
- The environment file and Langfuse volumes are one recovery unit. Lost env with surviving
  fixed-name volumes must be restored, not silently re-secreted.
- `down` and `disable` never delete volumes. Manual volume destruction is documented only in
  `README.md` and requires an explicit backup decision.
- Do not expose either loopback port to the tailnet in v1.

## Multi-harness support (OpenCode, Pi, Agy)

- **OpenCode / T3-through-OpenCode:** managed directly by `kem-observe setup/enable/disable`
  via `@langfuse/opencode-observability-plugin@0.7.0` (root observation `opencode.turn`).
- **Pi (`--harness pi`):** uses the official `@langfuse/pi-observability-plugin` configured
  in the Pi harness (root observations `Conversational Turn` and `Subagent Turn`).
- **Antigravity (`--harness agy`):** uses the standalone `agy-observe` hook adapter
  (root observation `agy.turn`), enriching generations and tool spans from the turn's
  `transcriptPath` JSONL slice (tokens, thinking, assistant output, tool output, exit code).
- **`--harness all`:** scans across all three harnesses' root turn names; `diff` accepts any
  root in `ALL_TURN_NAMES`.

`kem-observe` defaults to `--harness opencode` for backwards compatibility. No T3-specific
capture code exists.

## AGENTS.md rule

Use `kem-observe` for lifecycle operations; never mutate real HOME/OpenCode config from tests.
Use fake modules and temporary HOME directories for checks. Preserve unrelated OpenCode
configuration, secrets, and Langfuse volumes. Claims require the CLI tests plus a real nonce
trace with root `opencode.turn` and child `GENERATION`.
