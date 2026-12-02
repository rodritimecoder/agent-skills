# A Judge Gets a Fresh Context

**Apply when:** Judging work code cannot check — hand it to a second agent in a fresh context, never the author — or trusting a model's verdict as the final word, where the judge is verified with code or an independent second check.

**Rule:** Where code cannot check, a second agent judges — in a fresh context, never the author, never a continuation of the same thread.

**Why:** An agent that built the thing is not an unbiased judge of it. Context is the bias. A reviewer who never opened the artifact and passed it anyway has told you nothing.

**In practice:**
- The judge gets the spec and the artifact, not the author's reasoning.
- Self-reported verification is not verification.
- You do not get to be the judge of your own work, and neither does the agent that built it.
- The judge is a model too — when you are trusting a model's verdict as the final word, the judge needs a check, and never let the last word be an unverified opinion. A model can write all these checks, but it is still a model: you only know the judge is right if something independent confirms it.
- Code judges where the answer is computable; a second model judges where it takes judgement.
- Where the judge's verdict is expensive, sample it against code on a known-answer set.
- Calibrate it: a decision engine with a known error rate beats a confident paragraph.
- **A second model earns its cost only when it sees different evidence.** Two models handed the same context converge on the same plausible answer — which is why `a-gate-is-code-that-can-fail` calls it a roulette wheel checking a roulette wheel. Add a judge when it is anchored to code on a known-answer set, or when it is given different evidence: fresh context, a replayed incident, a falsification attempt (`a-miss-becomes-a-candidate-rule`). More judges on the same evidence is noise with a bill.

**Kem:** *"Where code truly can't check something, we bring in a judge — a second agent in a fresh context."* — Agentic Engineering 7 Step Loop [01:24]

**Kem:** *"Check answers with code or a second model as the judge where it takes judgment — and check the judge too."* — Demystifying Orchestration [02:20]
