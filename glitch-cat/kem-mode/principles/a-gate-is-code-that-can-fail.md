# A Gate Is Code That Can Fail the Work

**Apply when:** Building a gate, check, or review step — make it code with a pass condition and a loop-back edge, not a rubric — or watching a check come back red, where you hold red as red and no model may relabel it old or not-mine.

**Rule:** A quality gate is not a rubric, a checklist, or a vibe. It is executable code that can fail the work and send it back around.

**Why:** A rubric is an opinion. A gate is a fact. If the gate cannot fail, the work was never gated.

**In practice:**
- Every gate needs an input, a pass condition, and a loop-back edge.
- A gate that always passes is decoration — cut it or make it real.
- A gate that cannot decide fails closed: ambiguity routes to the human, never past the gate.
- Sequence the gates by cost: design review first, then code, then security — so a one-line fix does not send the security review round again.
- A new gate ships in observe first: it records what it would have blocked without blocking, until its false-positive set is read and the promotion criterion is written down. Observe is a calibration window with an end date, never a permanent log-only mode, and it never changes how ambiguity routes. During that window the gate still fails closed on ambiguity, routing undecidable cases to the human and deferring only finding decisions while calibrating so the gate does not become permanent decoration.
- Red is red: no model may relabel a failing check as "old", "pre-existing", or "not mine" — if a check is noisy, fix it in code. It applies the moment a check has gone red and a model argues it is not the model's fault.

**Kem:** *"A model is probabilistic. So if you stack models on top of model to check each other, you've got a roulette wheel checking a roulette wheel."* — Software Factory Reaction [00:37]
**Kem:** *"That's what we call a quality gate, meaning that there's code that can fail the work and when it fails that piece goes back around."* — 5 Agents Writing the Same File [01:18]
