# State the Invariant First

**Apply when:** Writing tests for a business rule — state the invariant as one falsifiable sentence before picking examples, then let a property generator attack it.

**Rule:** State the invariant first, as one falsifiable rule, before you write any example test. Then run a property generator against it to hunt for the cases you forgot.

**Why:** Example tests only check the inputs the author thought to write down. When an agent writes both the code and the example cases, both share the same blind spots. Stating the rule first separates the specification from the sample inputs, and a property generator explores boundaries, duplicates, and orderings that hand-picked examples miss.

**In practice:**
- Write the business rule as one falsifiable sentence before writing any test cases (for example, a customer can never be charged twice for the same order).
- Feed that invariant to a property generator — Hypothesis for Python, fast-check for JS/TS, or proptest for Rust — so the generator invents inputs to try to break it.
- Keep example tests for known regressions and end-to-end user journeys (`give-it-hands-and-eyes`), and use property tests for rules that must hold across all inputs.
- When a generator finds a counter-example, shrink it to the minimal failing input and keep that case as a regression test alongside the property.

**Kem:** *"A property test checks a rule like a customer can never be charged twice for the same order."* — The Verification Stack [01:00]

*"And a free tool like Hypothesis of Python invents a hundred different orders to try to break it."* — same reel [01:00]
