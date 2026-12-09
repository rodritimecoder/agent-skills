# Offline token bench — three representations, one known answer

This bench prices the **same paged join** under four representations of the same
work and prints a table that would be wrong if the sandbox stopped holding the
data. It is deterministic, offline and key-free: the dataset is synthetic, the
services are emulated in-process, the plan program runs under `node` against a
snapshot, and only the transcript's input tokens are counted.

The task: count customs-hold shipments for platinum-tier EMEA accounts by delay
bucket (`0-3`, `4-7`, `8-14`, `15+`) and post the counts to `#freight-ops`.
There is no server-side aggregate, so every arm must read the same 4 account
pages and 20 shipment pages and do the join client-side.

| arm | what is in the transcript |
| :--- | :--- |
| `static` | 120 tool schemas in the system prompt, then the 25 calls |
| `discover` | one `tool_search` turn returning 3 contracts, then the same 25 calls |
| `plan` | one short `omnicli exec` plan that pages inside the sandbox; only its return value and the post reach the transcript |
| `leak` | the same plan with every page left in its return value (the G3 control) |

Metric: `ledger.tokens_for` counts `"role: content"` lines; `input_tokens()` sums
that over the history visible at each assistant turn. This is the provider's
per-turn input bill, assuming stateless re-sending with no prompt cache and no
truncation. A turn's own completion is not charged as input to itself.

## Run it

From `orchestration/omnicli` (the venv interpreter has `transformers`; system
`python3` does not):

```sh
.venv/bin/python tests/bench/run.py --gate
.venv/bin/python tests/bench/run.py --gate --json /tmp/opencode/bench-run.json
.venv/bin/python tests/bench/run.py --estimate --gate      # fallback counter
```

A normal run prints the table, one compact JSON summary, then `PASS` or
`FAIL <gates>`. A failed gate exits 1 with or without `--gate`; `--gate` is the
documented form. `wall_ms` is measured by the arms but never printed or
serialised, so the JSON is byte-stable across runs. `--json PATH` writes the
same summary to disk. `--estimate` switches `ledger.ESTIMATE` to the labelled
`ceil(len / 4)` fallback before any transcript is counted; the table header then
reads `input tokens (estimate)` and the JSON says `"tokenizer":"estimate"`.
The real counter loads `AI/models/perplexity-ai/pplx-decider-flash-v1.2` on the AI volume
with `local_files_only=True`; a missing mount is a hard error, not a silent
fallback.

## Observed headline (real tokenizer, scale 1)

```text
| arm | input tokens | turns | calls | answer |
| :--- | ---: | ---: | ---: | :--- |
| static | 1177637 | 25 | 25 | total=42 0-3=9 4-7=7 8-14=8 15+=18 |
| discover | 954547 | 26 | 26 | total=42 0-3=9 4-7=7 8-14=8 15+=18 |
| plan | 358 | 2 | 2 | total=42 0-3=9 4-7=7 8-14=8 15+=18 |
| leak | 79754 | 2 | 2 | total=42 0-3=9 4-7=7 8-14=8 15+=18 |
```

Scale 4 (the same arms, four times the data): `plan` 358 → 362 (×1.011) while
`leak` 79,754 → 317,969 (×3.987). Estimate mode gives `static=844057`,
`discover=584210`, `plan=330`, `leak=46911`, and every gate still passes.

At 4x the data the comparison stops being about price. `static`'s later turns
need 329,188 input tokens in a single request, past a 262,144-token window, while
`plan` stays at 231. The unbounded representation does not just cost more, it
stops fitting. (`leak` at 4x is 317,838, also past that window.)

## The five gates

All five must pass for `PASS`.

| gate | assertion | what it proves |
| :--- | :--- | :--- |
| **G1** answers | every arm, including `leak`, returns `backend.expected()` at scale 1 | the bytes were actually read, joined and bucketed; dropping the in-program region predicate changes the answer (97, not 42) |
| **G2** headline | `plan < discover < static` input tokens | the three-arm ordering (turn-count driven; see the honesty note below) |
| **G3** bounded result | `leak / plan >= 10` at the same turn count | representation: only where the bytes live changed, so this isolates the bounded-return claim |
| **G4** scaling | `plan(4x)/plan(1x) < 1.5` **and** `leak(4x)/leak(1x) > 1.5` | differential: the flat path stays flat while the unbounded path grows with the data |
| **G5** determinism | two scale-1 runs emit identical per-arm `tokens` | the measurement is repeatable; `wall_ms` is excluded by never entering the JSON |

G4 reuses `plan` and `leak`; it does not invent a third arm.

## Controls

Each control applies exactly one mutation to a real run of the shipped code
(`gate` is the exception: it is explicitly a gate-level unit control) and
asserts the named gate turns red. **Exit 1 is success for a control.**

```sh
.venv/bin/python tests/bench/run.py --control leak       # G3 must be FAIL
.venv/bin/python tests/bench/run.py --control no-region  # G1 must be FAIL
.venv/bin/python tests/bench/run.py --control reseed     # G5 must be FAIL
.venv/bin/python tests/bench/run.py --control gate       # G2 and G4 must be FAIL
```

Observed, all exit 1:

| control | mutation | red gate | observation |
| :--- | :--- | :--- | :--- |
| `leak` | plan arm re-run as `arms.plan_arm(leak=True)` | G3 | `leak=79754 plan=79754 ratio=1.0` |
| `no-region` | plan arm re-run with `extra_flags=("--no-region",)` | G1 | plan answer `total=97` vs expected `42` |
| `reseed` | `dataset.SEED` +1 between two scale-1 runs (restored afterwards) | G5 | all four token columns differ (`static` 1177637 → 1177773) |
| `gate` | scale-1/scale-4 measurement set with `plan` tokens replaced by `static` tokens | G2, G4 | `plan_ratio=13.193` (> 1.5) and `plan` no longer `< discover` |

The `gate` control proves the gate logic itself: hand `evaluate` a mutation and
it reports `FAIL`, without touching the arms.

## Limitations, stated plainly

- **No live model.** The work is fixed; only where the bytes live varies. This
  measures representation, not model competence, and needs no key.
- **Input tokens only.** Completions are not charged, so the plan arm's emitted
  program is not counted. Charging it would add roughly 1.5–2 K input tokens and
  leave every gate green.
- **Local mock, no sandbox.** The backend is in-process and the plan program runs
  under plain `node`, so sandbox isolation is not exercised. That is covered by
  `tests/test_exec.py`.
- **No vendor `defer_loading` arm.** `discover` is a stand-in for provider
  retrieval, not a measurement of a specific vendor feature.
- **No latency or dollar claims.** `wall_ms` exists on the arm results for the
  table only; it is not serialised and a mock backend cannot support a latency
  or cost claim.

## What the three-arm ratio does *not* say

Do not claim the `static`/`discover`/`plan` spread isolates representation.
Turn count dominates it: `discover` sits within about 10–26% of `static`
because both pay for 25–26 round trips, while `plan` pays for 2. The three-arm
ordering is reported as a turn-count-driven headline (G2). The representation
tests are **G3** (same turn count, pages in the result) and **G4** (the flat
path stays flat as the data grows).
