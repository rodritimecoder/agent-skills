---
name: kem-observe
description: "Local Langfuse tracing across harnesses."
compatibility: "Python 3.10+, Node >=22, OpenCode >=2.0.4, Podman Compose; Linux loopback."
allowed-tools: "Bash(kem-observe:*) Bash(opencode:*) Read"
---

# Kem Observe

A thin operator skill around local **Langfuse v4.85.0**, `@langfuse/opencode-observability-plugin@0.7.0`, `@langfuse/pi-observability-plugin` (Pi), and `agy-observe` (Antigravity). Langfuse captures the trace tree and renders the stock UI; this skill adds no viewer, capture plugin, trace database, or model traffic proxy. It also reads the local body-free Pi context ledger (`context.jsonl`) via `kem-observe context`.

## Step map (D/P/H)

- [D] Setup/doctor/verify lifecycle — `_tools/kem_observe.py`
- [P] Run a fresh turn; judge nonce trace in stock UI
- [H] Sign up once; decide disable for sensitive sessions

## Operating contract

1. Run `kem-observe setup`. It performs preflight, creates the private deployment, starts Langfuse, waits for readiness, enables the official OpenCode plugin, and runs doctor.
2. Open `http://127.0.0.1:3000` and sign up once. The first normal account is added to organization `kem-observe`, project `local`, with `VIEWER` access. No default password is shipped.
3. Use OpenCode normally. Do not hand-edit `opencode.json(c)` or the managed credentials.
4. Prove a fresh turn with `kem-observe verify --nonce <unique-nonce>`. Success requires a root `opencode.turn` containing the nonce and a child `GENERATION`, queried through `GET /api/public/v2/observations`.
5. Inspect the result in the stock Langfuse UI. `kem-observe last [--session SES_ID]` prints the newest turn as a timeline link; `kem-observe open --last [--session SES_ID]` opens it in the waterfall view. Use `kem-observe disable` before sensitive sessions.

## Using traces — boundary

When a run misbehaves, open its trace before reprompting: `kem-observe last`, then the stock UI timeline. Find the earliest wrong step (prompt, tool, or context), fix that one step, and rerun — one trace explains one run; reliability needs evaluation across many runs (`observability-trace`).

- `episodes` segments recent turns read-side (explicit `skill`, inferred `SKILL.md` read, `skill-injected-turn`, or whole-turn) and rolls up `episodeSummary`.
- `diff` aligns two traces' `GENERATION`/`TOOL` steps and surfaces `firstDivergence` (side-effect free).
- `evaluate` runs the skill's registry check and records its exit-mapped score with provenance; `score` records a caller-supplied external check without running checks.
- `context` reads only the local body-free Pi context ledger (fails closed on corrupt lines).

Detailed segmentation rules, provenance comment format, safety invariants, and multi-harness details live in [`references/operations.md`](references/operations.md).

## Commands

| Command | Purpose |
| :-- | :-- |
| `kem-observe setup [--force] [--allow-env-override]` | Full private deployment and OpenCode enablement |
| `kem-observe up` | Start containers and wait for readiness |
| `kem-observe down` | Stop/remove containers; never remove volumes |
| `kem-observe status [--json]` | Read-only service and OpenCode config summary |
| `kem-observe doctor [--json]` | Versions, ports, health, permissions, ownership, env warnings |
| `kem-observe open [--last \| --trace ID \| --session SES_ID] [--harness opencode\|pi\|agy\|all]` | Open UI, newest turn, specific trace, or session's newest turn |
| `kem-observe last [--since TIME] [--session SES_ID] [--harness opencode\|pi\|agy\|all] [--json]` | Newest turn: time, duration, tokens, tool count, timeline URL |
| `kem-observe episodes [--skill NAME] [--trace ID] [--since TIME] [--harness opencode\|pi\|agy\|all] [--json]` | Read-side skill-episode segmentation + rollup over recent turns |
| `kem-observe score --trace ID --name NAME --value N --comment TEXT [--skill NAME] [--json]` | Record external check score (POST + local ledger) |
| `kem-observe diff --trace ID --trace ID [--skill NAME] [--json]` | Align two traces' `GENERATION`/`TOOL` steps (no capture, writes nothing) |
| `kem-observe evaluate --skill NAME --trace ID [--observation ID] [--force] [--json]` | Run registry check and record exit-mapped trace score |
| `kem-observe context [last\|history\|diff\|details] [--session S] [--limit N] [--json]` | Read-only views over the local Pi context ledger |
| `kem-observe sessions [--since W] [--harness H] [--json]` | List sessions from local JSONL traces (`KEM_OBSERVE_HOME`, zero daemon) |
| `kem-observe session <id> [--harness H] [--json]` | List local JSONL traces belonging to one session |
| `kem-observe show <trace\|last> [--span <#N\|ID>] [--all] [--harness H] [--json]` | Inspect local JSONL trace span table or single span with `[mcp:...]` tags |
| `kem-observe artifact <trace\|last> --span <#N\|ID> [--harness H] [--json]` | Print local artifact path(s) recorded on a span (no log dump) |
| `kem-observe mcp [--since W] [--group G] [--session S] [--harness H] [--json]` | Aggregate MCP calls, latency, errors, and timeouts |
| `kem-observe capture [on\|off\|status] [--json]` | Inspect or toggle local trace capture kill switch |
| `kem-observe prune [--max-days D] [--max-mb M] [--dry-run] [--json]` | Delete old/oversized files under `<home>/traces` and `<home>/artifacts` |
| `kem-observe verify [--nonce N] [--since TIME] [--json]` | Run a nonce prompt and prove the v4 observation tree |
| `kem-observe disable` | Remove only managed plugin entry and owned credentials |
| `kem-observe enable [--force]` | Reinstall/configure the pinned official plugin |

`--json` is global (before or after command). Exit codes: `0` pass, `1` runtime failure, `2` usage, `3` missing dependency/unconfigured. API keys and secrets are never printed.

## Safety & multi-harness summary

- Loopback only (`127.0.0.1:3000`, `127.0.0.1:9090`); deployment `~/.local/share/kem-observe/langfuse/` (`0700`, files `0600`); `down`/`disable` never delete volumes; no tailnet exposure in v1.
- Managed credentials (`~/.config/opencode/opencode-langfuse.json`, `0600`) are removed only if the SHA-256 ownership sidecar matches.
- Pi context ledger stores only token counts, names, and paths (`0600`).
- Harnesses (`--harness opencode|pi|agy|all`, default `opencode`): `opencode.turn`, `Conversational Turn`/`Subagent Turn`, and `agy.turn` (details in [`references/operations.md`](references/operations.md)).

## AGENTS.md rule

Use `kem-observe` for lifecycle operations; never mutate real HOME/OpenCode config from tests. Use fake modules and temporary HOME directories for checks. Preserve unrelated OpenCode configuration, secrets, and Langfuse volumes. Claims require the CLI tests plus a real nonce trace with root `opencode.turn` and child `GENERATION`.
