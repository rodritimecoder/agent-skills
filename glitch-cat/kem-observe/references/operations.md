# `kem-observe` — Operations, Safety, and Harness Reference

Detailed reference extracted verbatim from [`../SKILL.md`](../SKILL.md) to keep the JIT-loaded skill body under the 10,000-character loader budget.

## Detailed trace analysis contract

`kem-observe episodes [--skill NAME] [--trace ID] [--since TIME]` segments recent turns read-side: a `skill` tool call anchors explicitly, a `SKILL.md` read anchors inferred, `[kem mode:skill:<id>]` matches at turn level (`anchorKind: skill-injected-turn` — injected ≠ invoked), and unanchored turns become whole-turn episodes. Each rolls up duration, generations, tools, tokens, errors, `firstError`, and cross-run `episodeSummary` (count, traces, median duration/tokens, total errors). With `--skill`, it scans up to 200 newest traces (`tracesExamined`/`tracesTruncated`). Segmentation is inference over existing observations, never new capture. `kem-observe doctor` checks deployment/plugin health, not Claude Code's `/doctor` prompt audit.

`diff` and `evaluate` are explicit-invoke only (reads stay side-effect free; `diff` never captures). `diff` aligns `GENERATION`/`TOOL` step keys and surfaces `firstDivergence`; semantic judgement stays with the operator in the stock UI. `evaluate` runs the skill's registry check against **today's** code and records its exit-mapped score with provenance comment: `check: <argv> (exit <n>|timeout|error, <seconds>s, commit <short-sha>[+dirty]|unknown) :: <bounded redacted tail>`. A recorded `0.0` (including runner `OSError` / `runner-error`) exits `0` when recorded; `scoreSummary` aggregates per score name, while the full comment stays on the episode and ledger.

Boundary: this CLI owns capture proof, episode rollup, read-side alignment, read-side context ledger views, and explicit `evaluate` scoring; `record_score` never runs checks. After running a skill's own checks (never self-grade), record with `kem-observe score --trace ID --name verification --value 1|0 --comment TEXT [--skill NAME]`. Scores POST to Langfuse and append to the local ledger (the CLI source of truth in `events_only` mode). It reads plugin-captured session observations, never creator-vault ASR transcripts. `kem-observe context [last|history|diff|details]` reads only the local body-free Pi context ledger (no service, deploy, or Langfuse calls); corrupt lines fail closed naming `<path>:<line>`.

## Safety invariants

- Deployment root: `~/.local/share/kem-observe/langfuse/` (`0700`); compose/env files are `0600`. Only `127.0.0.1:3000:3000` and `127.0.0.1:9090:9000` are published.
- Pi context ledger: `context.jsonl` (`0600`, `KEM_OBSERVE_CONTEXT_LEDGER` override) stores only token counts, names and paths — never prompt/assistant/thinking/tool bodies; the `context` reader is read-only and never creates the directory or ledger.
- `up` detects a container that reports `running` with no live process, removes that container, recreates its service, and reports the names in `recovered`; it never touches volumes. Readiness fails fast on that state instead of waiting out the timeout.
- Managed credentials: `~/.config/opencode/opencode-langfuse.json` (`0600`) plus its SHA-256 ownership sidecar. `disable` removes credentials only when that hash still matches.
- Conflicting `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY` values make `setup` fail unless `--allow-env-override` is explicit. Doctor always warns.
- The environment file and Langfuse volumes are one recovery unit. Lost env with surviving fixed-name volumes must be restored, not silently re-secreted.
- `down` and `disable` never delete volumes. Manual volume destruction is documented only in `README.md` and requires an explicit backup decision.
- Do not expose either loopback port to the tailnet in v1.

## Multi-harness support (OpenCode, Pi, Agy)

- **OpenCode / T3-through-OpenCode:** managed directly by `kem-observe setup/enable/disable` via `@langfuse/opencode-observability-plugin@0.7.0` (root observation `opencode.turn`).
- **Pi (`--harness pi`):** uses the official `@langfuse/pi-observability-plugin` configured in the Pi harness (root observations `Conversational Turn` and `Subagent Turn`).
- **Antigravity (`--harness agy`):** uses the standalone `agy-observe` hook adapter (root observation `agy.turn`), enriching generations and tool spans from the turn's `transcriptPath` JSONL slice (tokens, thinking, assistant output, tool output, exit code).
- **`--harness all`:** scans across all three harnesses' root turn names; `diff` accepts any root in `ALL_TURN_NAMES`.

`kem-observe` defaults to `--harness opencode` for backwards compatibility. No T3-specific capture code exists.
