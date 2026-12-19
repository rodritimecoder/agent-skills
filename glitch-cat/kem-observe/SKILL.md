---
name: kem-observe
description: >
  Operate local Langfuse observability for OpenCode, Pi, and Antigravity (`agy`) harnesses.
  Use when setting up, checking, proving, opening, or disabling local tracing. Langfuse owns
  capture and the stock UI; this skill manages the deployment, official OpenCode plugin config,
  and read-side queries across OpenCode, Pi, and `agy-observe`.
compatibility: "Python 3.10+, Node >=22, OpenCode >=2.0.4, Podman Compose; Linux loopback."
allowed-tools: "Bash(kem-observe:*) Bash(opencode:*) Read"
---

# Kem Observe

A thin operator skill around local **Langfuse v4.85.0**, the official
**`@langfuse/opencode-observability-plugin@0.7.0`**, **`@langfuse/pi-observability-plugin`**
(Pi harness), and **`agy-observe`** (Antigravity CLI hook adapter with transcript-backed
parity). Langfuse captures the trace tree and renders the stock UI. This skill adds no viewer,
capture plugin, trace database, or model traffic proxy.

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
rerun — one trace explains one run, so a reliability claim needs evaluation across many runs,
never a single trace (kem-mode principle `observability-trace`).

`kem-observe episodes [--skill NAME] [--trace ID] [--since TIME]` segments recent turns into
skill episodes read-side: a `skill` tool invocation anchors an episode (explicit), a read of a
`SKILL.md` anchors one (inferred), a harness-injected `[kem mode:skill:<id>]` marker matches
at turn level (`anchorKind: skill-injected-turn` — turn-level/inferred attribution; injected
is not invoked), and a turn with no anchor is one labelled whole-turn episode. Each episode
rolls up duration, generations, tools, tokens, errors, and `firstError` (where it broke); the
response also carries a cross-run `episodeSummary` (count, traces, median duration/tokens,
total errors) for spotting inconsistency across runs. With `--skill`, the scan examines up to
the 200 newest traces, and `tracesExamined`/`tracesTruncated` report the slice examined.
`kem-observe open --trace ID` opens one specific trace's timeline. Segmentation is inference
over existing observations, never new capture. Note `kem-observe doctor` checks
deployment/plugin health — it is not Claude Code's `/doctor` prompt audit, which only checks
instructions (Dec 13 reel).

`kem-observe diff --trace A --trace B [--skill NAME]` and
`kem-observe evaluate --skill NAME --trace ID [--observation ID] [--force]` are
explicit-invoke only: neither runs inside a read (`last`/`episodes`/`open` stay
side-effect free), and `diff` never captures. `evaluate` provenance is honest about what it
ran: its comment is
`check: <argv> (exit <n>|timeout|error, <seconds>s, commit <short-sha>[+dirty]|unknown) :: <bounded redacted tail>`
(argv, exit, timeout, or error, duration, git commit with `+dirty` when the tree was dirty or
`unknown` if git fails or the injected `git_sha` raises or returns a non-string/empty value,
and a bounded, secret-redacted output tail). The check runs **today's** code, not the code as it
stood at episode time — the recorded commit is what makes that visible. A recorded `0.0`
is a successful recording (CLI exit `0` when the score records) whose
`check.value`/`check.detail` carries the check failure, including a runner `OSError`
recorded as `0.0` with a `runner-error` detail; `episodes` `scoreSummary`
aggregates per score name and drops argv/commit, while the full comment survives on the
episode's scores and in the ledger.

Boundary: this skill/CLI does capture, proof, episode/turn rollup, and read-side trace
alignment, and — only when `evaluate` is explicitly invoked — registry-check evaluation.
`diff` is read-side alignment inference over existing observations (no capture): it aligns
`GENERATION`/`TOOL` step keys and surfaces `firstDivergence`, but judging which step was
semantically wrong stays with the operator/agent in the stock UI. `evaluate` runs the
skill's registry check and supplies the exit-mapped value to `record_score`; `record_score`
itself still never runs checks or assigns values. Scoring
on reads (`episodes`/`last`) remains caller-supplied only, and reads stay side-effect
free: after running a skill's own checks (tests, verify, exit codes — never the model's
self-grade), record the result with
`kem-observe score --trace ID --name verification --value 1|0 --comment TEXT [--skill NAME]`.
The score is POSTed to Langfuse and appended to the local ledger; `episodes` attaches ledger
scores to episodes and aggregates a per-name `scoreSummary`. (This deployment's events_only
mode has no score-read API, so the ledger is the CLI's source of truth.) It never reads
vault transcripts: the traces it reads are the plugin-captured session observations (prompts,
reasoning, tool inputs/outputs), a different record from creator-vault ASR transcripts.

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
| `kem-observe verify [--nonce N] [--since TIME] [--json]` | Run a nonce prompt and prove the v4 observation tree |
| `kem-observe disable` | Remove only the managed plugin entry and owned credentials |
| `kem-observe enable [--force]` | Reinstall/configure the pinned official plugin |

`--json` is global and may appear before or after the command. Exit codes are `0` pass,
`1` runtime failure, `2` usage, and `3` missing dependency/unconfigured. API keys and
environment secrets are never printed.

## Safety invariants

- Deployment root: `~/.local/share/kem-observe/langfuse/` (`0700`); compose/env files are
  `0600`. Only `127.0.0.1:3000:3000` and `127.0.0.1:9090:9000` are published.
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
