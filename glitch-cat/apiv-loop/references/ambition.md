# Ambition (Align Only, Enforced Across Checkpoints)

Load during **Align** beside `references/align-and-plan.md`, and verify the stated `Metric` at every checkpoint. It answers two questions: **how big should the target be, and did the build actually move it?**

Sources: `DgpsiYcgOqp` and `Rpgo6f6eRyw` — verbatim quotes and timestamps live in [`SOURCES.md`](../SOURCES.md).

---

## Prerequisite gate: when to run a 10× spike vs skip it

A 10× "delusional" pass is ONLY legitimate when **verification, benchmarking, and observability already exist** (`Rpgo6f6eRyw` [08:55]). Without a real verifier, a long autonomous run is just an unmeasured bet.

- **Run a 10× ambition spike** when the target is an open design/performance/simplification problem *and* a real benchmark/verifier already measures the thing you want to improve.
- **Skip the 10× spike** on straight ports, parity rewrites, or fixed-contract tasks where redesign is out of scope: write `Ambition: N/A — <reason>` in `## Alignment`, and still set a concrete `Metric we will actually measure` (e.g., differential match rate, LOC ceiling, wall-clock/tokens, latency).

### Before you trust the benchmark: wobble + Pareto (manual pre-spike check)

No engine automates this — it is a short manual check the planner runs before any spike numbers are believed (source quotes in `SOURCES.md`, `DfUt_qCNo9c`):

- **Wobble:** score the *same* version a few times (re-run the verifier/benchmark 3+ times). If the spread is wider than the effect you are chasing, you are climbing noise — fix the measuring, not the results, and re-check before spiking.
- **Pareto:** name the guardrail metric(s) in the `Metric we will actually measure` line that must not regress while the target improves (e.g. latency up while throughput climbs is a trade to decide in Align, not discover at close). A checkpoint that moves the target by breaking a guardrail is red, however good the headline number looks.

---

## The rule (when ambition applies)

Set the target an order of magnitude past what feels realistic, then make the plan honest about the slice of it you will actually ship.

A cautious ask does not stay cautious by accident: the model learned what is possible from human work, so it inherits our own guess about how much can be done, and a small ask is happily answered inside the design that already exists. Ask for ten percent and you get an optimisation of the incumbent. Ask for ten times and the design has to be reconsidered, because there is no version of it that reaches the number.

## Two lines in the plan before anything else

Write both into the plan's `## Alignment` block, and make them falsifiable:

- **Ambition** — the number that sounds impossible stated plainly ("reopen in under 200 ms", "delete half the code without breaking a test"), or `N/A — <reason>` for straight ports/parity builds. It is the target, not the commitment.
- **Metric we will actually measure** — the one the problem is judged by, and where it is read from (required on every plan).

The metric is where this goes wrong quietly. A run can hit the ambition and improve nothing, because the measurement belonged to a neighbouring problem: a startup timed from scratch reports a faster launch while the reopen the user complained about never moved. If the metric is not the problem, the win is not the win — `fix-the-measuring-not-the-results`.

## Enforce the metric at every checkpoint (no checkbox theater)

Writing an `Ambition` or `Metric` line in `## Alignment` is **not** compliance.

- Measure `Metric we will actually measure` at **every checkpoint** and write the live reading (plus wall-clock / token cost when tracked) into `## Progress`.
- If a checkpoint blows past a stated ceiling (for example, a line-count budget, latency target, or match threshold), **stop before committing** — trim, run a salvage pass, or reopen `## Alignment`. Never ship 3× over target simply because the line existed in the header.

## Run it as a spike, never as the deliverable (salvage + clean rebuild)

When the target size or design is an open question, spend one bounded Align pass answering the ambition in full — then treat the output as ore, not as code to merge:

1. **Bound it.** Set a hard stop point before the run: token budget, turn limit, or the first build that reaches the number.
2. **Record what it proved.** The design it reconsidered, the number it reached, and the path it found go into `## 2. Read first`.
3. **Salvage / distil as a named pass.** Hand the over-built run (e.g., 37k lines for +86%) to a fresh second pass with one job: answer **"what here transfers?"** and keep only the minimal clean changes that moved the metric (~300 lines for +67%). That distilled delta is the only thing that enters `## 3. Tasks`.
4. **Delete the spike run and rebuild cleanly (never nudge-patch).** No branch, no directory, no "we'll clean it later". Avoid iterative nudge loops ("square-box pathology", where every nudge appends code instead of simplifying — `Rpgo6f6eRyw` [14:29]–[15:31]): keep a messy exploratory prototype strictly as a visual/behavioral reference, then rebuild cleanly in one fresh pass.

An ambition pass that reaches 68% of its target in a three-hundred-line delta is a success; a pass that ships the un-distilled 36k-line run — or ignores its own metric — is a failure with a good number attached.

## Where it sits against the rest of the catalogue

- `define-done-first` — the verifier, metric, and acceptance criteria come *before* the delusional prompt; never the reverse.
- `start-low-step-up` — about **model tier**, not target size. Cheap model, big target is a normal pairing.
- `prototype-the-decision` — proves a reversible *how*; this pass proves *how big the what can be*. Both are discarded; neither is deliverable.
- `measure-then-claim` — report the distilled delta's measured effect and tokens/wall-clock cost at every checkpoint.

## What it does not license

- Irreversible work — migrations, deletions, public contracts — still stops and grills.
- The ambition pass never runs without a real verifier/benchmark, never on a branch anyone intends to merge, and never against production data.
- A plan that reaches Align exit without a `Metric we will actually measure` has not aligned; send it back.

---

## Align exit check

- [ ] `Ambition` (or `N/A — <reason>`) and `Metric we will actually measure` are both written in `## Alignment`, both falsifiable.
- [ ] If a 10× spike ran: its verifier existed first, its stop point and finding are in `## 2. Read first`, and its spike code is deleted.
- [ ] If a benchmark/judge gates the spike: the wobble re-score and the Pareto guardrail are recorded in `## 2. Read first` (same-version spread vs chased effect; guardrails that must not regress).
- [ ] Only the distilled delta — not the raw spike — appears in `## 1. Goal and done` and `## 3. Tasks`, and `## 4. Checkpoints` records the Metric check at every checkpoint.
