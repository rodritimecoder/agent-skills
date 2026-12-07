# Measure, Then Claim

**Apply when:** Reporting a speed or quality win — give the baseline, method, metrics, and cost, and say whether it is a benchmark or an eval.

**Rule:** No benchmark without a method, a baseline, a metric set, and the cost. "It's faster" is not a number. And know which instrument you are holding: a benchmark measures capability, an eval measures reliability.

**Why:** He calls the cost out as the elephant in the room and shows no numbers. The saving is not the point — the evaluations and the training set are the asset, and you keep measuring them.

**In practice:**
- Report baseline, method, metrics, winner, and why the winner wins.
- Pick the instrument before the run: a benchmark answers *can it do the thing at all*, an eval answers *does it keep doing it on your data when it matters*. Quoting a capability score to argue trustworthiness is the error, not the measurement.
- Every step saves its own artifact, so the evidence survives teardown and a reviewer can re-run it.
- Latency and cost are first-class axes, not an afterthought: tokens, wall clock, dollars.
- The more you measure, the better it gets. That is how a personal build becomes how enterprise systems are built.
- Route by complexity: easy → local and free, moderate → mid-tier, hard → frontier. Train the classifier on your own labelled prompts, not someone else's.
- Shadow-verify the cheap answers behind the response; when the cheap answer fails, the expensive one replaces it before anyone notices, and the failure becomes training data.
- Every request therefore becomes an evaluation.
- If the strongest model gives the same wrong answer every time, your prompt is the bug, not the model.

**Kem:** *"The bigger lesson is not the saving, which is great, thirty to forty percent, but it's that when you design systems like this, the work is in the evaluations and the training set. You put the work in upfront so you don't need to do it later and you keep measuring."* — Self-Calibrating Eval Router [01:40]

**Chase Aldridge:** *"benchmarks are for capability, evals are for-"* … *"reliability."* — Glitch Cat Club LIVE, AI Practitioner Summit [08:12], [08:14], [08:15] *(interrupted twice by Kem — the [08:14] stamp is cited so one window spans both fragments; this record's transcript is `transcript-live-diarized.md` and it has no `transcript.md`, so `notes-index cite` reports `missing_transcript` for it)*
