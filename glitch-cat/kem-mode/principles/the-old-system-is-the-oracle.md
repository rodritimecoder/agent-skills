# The Old System Is the Oracle

**Apply when:** Rewriting or migrating a system that must keep existing behaviour — run old and new side by side on identical inputs and treat any unexplained difference as a bug.

**Rule:** When moving a system onto new code or rewriting it to behave the same, run the old implementation and the new one side by side on identical inputs. Any unexplained difference is a bug.

**Why:** Semantic drift during a rewrite rarely shows up in a diff or in unit tests written for the new code alone. The old system already encodes edge cases, implicit defaults, and legacy quirks that no specification wrote down; using it as the oracle turns every divergence into a concrete defect before cutover.

**In practice:**
- Feed identical inputs to both the old system and the new code and compare their outputs automatically.
- Normalise non-semantic noise before diffing — timestamps, generated request IDs, and non-deterministic ordering — so real divergences stand out.
- Maintain an explicit allowlist for intended behavioural deltas; every difference outside that allowlist is treated as a bug until fixed or explicitly approved.
- Keep the differential harness running until the old path is retired, since it only works while both implementations can still execute.

**Kem:** *"Third, differential tests, which you need when you're moving a system onto new code or rewriting it, and it should behave exactly the same."* — The Verification Stack [01:00]

*"You run the old one and the new one side by side and any difference is labeled a bug."* — same reel [01:24]
