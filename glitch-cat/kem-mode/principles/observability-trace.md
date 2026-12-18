# Observability: Open the Trace Before You Reprompt

**Apply when:** Debugging or trusting an agent run — open the failed run's trace before reprompting, and judge reliability across runs, not one trace.

**Rule:** Capture a record while the run happens, then open that run's trace first: find the earliest step that went wrong (prompt, tool, or context), fix that one step, and rerun. A single trace explains one run; only evaluation across many runs says whether the fix works.

**Why:** Agents are probabilistic, so the same prompt can take a different path each time and a rerun will not show the first failure. The final answer hides where the time went, where the tokens went, and where the step broke — reconstructing that after the fact is guesswork, and one explained run is not reliability evidence.

**In practice:**
- Start with the cheapest rung that leaves a record: the session logs already on disk, read back; or a local LangFuse (free and open source, in a docker container on your own machine) connected so every session/run becomes a trace.
- Read the trace as Kem lays it out: timeline for time, per-step tokens for cost, failed steps marked, and diff two runs to see where their paths diverged.
- Fix the earliest wrong input the trace exposes — prompt, tool, or context — one step at a time, then take more traces and compare. In a scripted workflow, trace every run and evaluate it against what good looks like.
- Keep the instruments separate: observability shows you what happened; evaluation tells you whether it is working.

**Kem:** *"So you need a record of what actually happened, and that's what observability gives you."* — Agent Observability [00:00]

**Kem:** *"Or use something like LangFuse, which is free and open source and turns every session into a trace like this one."* — Agent Observability [00:00]

**Kem:** *"The traces show you what happened, which is observability, and evaluation tells you whether your fixes are working."* — [00:48]

**Kem:** *"you trace every run so you can see exactly what it did, and you evaluate it against what good looks like"* — [00:39]
