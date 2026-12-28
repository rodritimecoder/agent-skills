---
name: kem-mrsi-loop
description: "MRSI performance loop: measure, rank, split, improve."
compatibility: "Python 3.10+ stdlib CLI; composes kem-observe JSON and kem-apiv-loop."
---

# Kem MRSI Loop (`kem-mrsi-loop`)

**Measure → Rank → Split → Improve** for speed and latency optimization. One gitignored JSONL ledger (`.mrsi/<slug>.jsonl`) holds every timing run and keep/discard decision; sibling `kem-observe` supplies agent-skill traces/tokens, and sibling `kem-apiv-loop` runs parallel disjoint fixes.

## When to run it

Use this loop when optimizing slow scripts, skills, builds, or older-model tooling. Skip it for one-line tweaks or before behaviour works. Set a bold target hill first and freeze the behaviour check (`--check`) before editing anything.

## Step map (D/P/H)

- [D] Serial timing, `kem-observe` JSON ingest, bottleneck ranking, monotonic keep/discard gate — `scripts/mrsi.py`
- [P] Cut parallel file-disjoint fix slices (via `kem-apiv-loop`) and implement candidate optimizations one change at a time
- [H] Set the target hill, choose which ranked bottlenecks to attack, and sign off on tradeoff changes

## The four steps

1. [D] **Measure (normal run, serialized):** run the target the way it is normally used via `scripts/mrsi.py measure`, recording every step under an exclusive lock (`<ledger>.lock`) so concurrent runs never skew timings. Use `--repeat 3` when jitter is likely; `wobble: true` flags noisy baselines. For agent skills, capture or read existing `kem-observe --json` outputs (`sessions`, `show`, `mcp`, `episodes`) and `scripts/mrsi.py ingest` them into the ledger.
2. [D] **Rank (slowest × frequency):** run `scripts/mrsi.py rank` to sort steps descending by `median_ms * frequency` because throughput is bounded by the bottleneck. Start at rank #1, not the easiest tweak.
3. [P] **Split (parallel fixes, serial measurement):** when multiple independent bottlenecks touch disjoint files and each fix can verify its own behaviour, fan them out in parallel through `kem-apiv-loop` (`brief.py` / isolated worktrees). Keep all timing and `gate` runs strictly serial under the lead and `<ledger>.lock`.
4. [D] **Improve (one change at a time):** make one change, run `scripts/mrsi.py gate` against the frozen `--check` command, and keep only changes that are strictly faster (at least `--min-gain-pct` better) with zero regressions and non-overlapping wobble bounds. Repeat until `--patience` consecutive discards (plateau) or `--max-rounds`.

## Commands (`scripts/mrsi.py`)

`--json` is global and works before or after the subcommand. Exit codes: `0` pass / `keep`, `1` failed run / `discard` / corrupt or symlink ledger, `2` usage / missing baseline or ledger.

| Command | Purpose |
| :--- | :--- |
| `measure --ledger <p> --step <s> [--freq N] [--repeat N] [--wobble-pct P] [--check CMD] [--check-timeout S] [--timeout S] [--cwd DIR] [--target PATH] [--target-ms MS \| --target-factor X] -- <cmd...>` | Validate inputs first, lock `<p>.lock`, run `<cmd...>` `N` times, record median/min/max/spread/wobble + full SHA-256 + optional frozen `--check` (`shlex.split`, no shell; wrap pipes in `sh -c '...'`) + optional bigger-hill target (`--target-ms > 0` or `--target-factor > 1.0`). Failed runs stay in the ledger for audit without overwriting baselines. |
| `ingest --ledger <p> --from <file\|->` | Normalize enveloped or flat `kem-observe --json` (`sessions`, `show` non-root spans, `mcp` `p50LatencyMs`, `episodes` `skill`/`anchor`) into the same MRSI JSONL ledger. |
| `rank --ledger <p> [--top N] [--format table\|md\|json] [--all]` | Latest passing run per step (or `--all`, including failed/discarded records), sorted descending by `median_ms * frequency`, showing share `%` and wobble flag `!`. |
| `gate --ledger <p> --step <s> [--min-gain-pct 5.0] [--repeat N] [--wobble-pct P] [--patience 2] [--max-rounds 10] [--check CMD] [--check-timeout S] [--allow-wobble] [--freq N] [--timeout S] [--cwd DIR] [--target-ms MS \| --target-factor X] -- <cmd...>` | Enforce the baseline's frozen `--check` verbatim, carry forward (or override) the hill target (`target_met`, `target_remaining_ms` — informational, never discards a monotonic win), compare candidate against latest passing baseline for `<s>`, append `keep`/`discard`, emit `plateau: true` after `--patience` consecutive discards, stop without appending at `--max-rounds` (reset on new passing `measure`), and exit `0` only on `keep`. |

## Quick recovery

| Situation | Action |
| :--- | :--- |
| `wobble: true` on baseline or candidate | Increase `--repeat`, isolate background load, or fix the measuring harness before optimizing (`fix-the-measuring-not-the-results`). |
| `discard` (`regression`) | Revert the candidate change immediately; never weaken `--check`. |
| `discard` (`no_gain`) or `plateau: true` | Stop optimizing that step and move to the next ranked bottleneck or raise the target hill. |
| Missing baseline on `gate` (exit `2`) | Run `measure` for that `--step` first so there is a real baseline in the ledger. |
| Corrupt or symlink ledger (exit `1`) | Inspect the reported `<path>:<line>`; do not overwrite history blindly. |

## AGENTS.md rule

For performance optimization, run `mrsi.py measure` -> `rank` -> parallel disjoint fixes via `kem-apiv-loop` -> serial `mrsi.py gate` with a frozen `--check`. Never run timing benchmarks in parallel or claim a speedup without a ledgered baseline.

Provenance and vault citations live in [SOURCES.md](SOURCES.md).
