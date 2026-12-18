# No Code Comments

**Apply when:** Writing or reviewing code — before adding a comment, or when the `check-comments` gate names one.

**Rule:** The code is the record. Delete a comment that narrates history, restates the signature, or explains what the code used to do — do not rephrase it. Keep one only when it carries a *why* the code cannot: a workaround for an external bug, a deliberate invariant, a legal header, a tool directive.

**Why:** A stale comment is context rot persisted into the repo, and it is worse than rot in a window because it ships. Lauren Tan's measured take is that ninety-nine times out of a hundred an agent's comment "describes some historical thing that is actually totally irrelevant to the code", and the next agent anchors on the prose instead of reading the code. Deleting is the only fix that does not leave a smaller lie behind.

**In practice:**
- Delete, do not rephrase. A reworded history comment keeps the tax and changes the lie.
- The gate is the 99%. You are the remaining 1%. `check-comments` sees the diff; it cannot tell a real *why* from a plausible-sounding story, so that call stays yours.
- The keep-list is the honest "99%", not a loophole: SPDX and copyright headers, `# type:`, `# noqa`, `eslint-disable`, `@ts-`, `prettier-`, `biome-ignore`, shebangs, and `///` / `/** */` above an added `export`, `pub ` or top-level `def `. Anything else defaults to deletion.
- Ask what breaks if the comment rots. One that would be wrong in six months is already wrong.
- Mechanism: `guard-hooks check-comments` runs the gate; `glitch-cat/guard-hooks/hooks/pre-commit` is the code-scoped variant that skips markdown and YAML, and its failure message carries this rule so the reason arrives at the moment of the offence.
- Sort before you delete (Matt Pocock's prompt, via the Dec 11 reel): tautology or stale → delete; excuse (a hack the comment apologizes for) → delete the comment and log the hack as work to fix properly — an excuse comment teaches the next agent to copy the hack; decision record → move it into an ADR, not a longer comment.
- Encode, don't annotate: anything a comment was telling the agent becomes something code enforces — a type, a test, or a lint rule (`rules-in-code-not-context`). The error message then tells the agent how to fix the root cause instead of leaving a hack in place.
- Ratchet: a lint rule fails on any new comment and a census baseline makes the total only go down (skill: `kem-no-comments`, `scripts/comment_census.py`). Cleanup that can regrow is a postponement, not a fix.

**Kem:** *"A smaller one that I quite liked is that her checks fail if an agent writes a code comment... I suspect she's right because the code is the best record of what's going on and agents tend to anchor on old comments."* — Poteto's pstack: Prove It Works, Then Steer With Principle Skills [01:53]

**Kem:** *"an agent can ignore a comment, but it can't ignore an enforceable rule"* … *"anything a comment was telling your agent should become a check it can't ignore"* — Your Code Comments Are Teaching Your Agent to Cheat [01:52], [02:39]

**The number:** Lauren Tan's estimate, quoted on screen at her masterclass 37:10 — 99% of agent-written comments describe a historical detail irrelevant to the code.
