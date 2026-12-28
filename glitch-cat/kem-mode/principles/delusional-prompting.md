# Delusional Prompting

**Apply when:** Optimizing speed, size, or architecture against a measurable benchmark — ask for a 10× redesign target instead of a cautious 10% tweak, then distill the experiment back to the minimal change that matters.

**Rule:** Define and verify the right real-world metric first, push for a bold order-of-magnitude target to force architectural rethinking, and treat the oversized output as an experiment to distill into a small, verified diff.

**Why:** Models inherit cautious human guesses from training data. Asking for 10% keeps the existing design and tunes around the edges; asking for 10× forces the model to reconsider the design altogether. Hitting the literal headline number is never the point — discovering the real lever is.

**In practice:**
- Nail down what success looks like and verify you are measuring the real problem (for example, reopen latency rather than cold start) before prompting for a big number.
- State a bold target and a hard stop point; allow exploratory code to exceed production size while proving what is possible.
- Treat the first big result as a spike, not shippable code — extract only the highest-impact changes into a lean diff and verify against the frozen metric.
- Record provenance for third-party framing on-reel (Lauren Tan, Addy Osmani, Theo, Moonshot Lab) rather than inventing local measurements.

**Kem:** *"Well, it means asking for a result that sounds impossible, like make this a hundred times faster or delete half the code without breaking anything instead of asking for what feels realistic."* — Delusional Prompting [00:45]

**Kem:** *"The head of Alphabet's Moonshot Lab claims a ten times improvement is often easier to realize than a ten percent one. That's because if we ask for ten percent, the model generally keeps the design it already has and aims to optimize it. But when we ask for ten times, it has to reconsider the design altogether."* — [01:26]

**Kem:** *"And third, treat whatever comes back as an experiment."* — [02:06]
