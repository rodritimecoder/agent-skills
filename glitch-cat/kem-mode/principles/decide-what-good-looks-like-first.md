# Decide What Good Looks Like Before You Build

**Apply when:** Starting a build — write the test jobs and acceptance criteria, awkward ones included, before any code — or writing tests for a business rule, where the invariant is stated as one falsifiable sentence before picking examples, and a property generator is then let loose to attack it.

**Rule:** Evaluation is the step most people leave far too late. Write the test jobs first — including the awkward ones.

**Why:** You cannot optimise a thing you have not defined, and you cannot tell a fix from a regression without a baseline. You never go live with anything until you have evaluated it.

**In practice:**
- Write the jobs, including the ones you expect to fail and the ones that are awkward to set up.
- Judge with code where the answer is computable; judge with a second model where it takes judgement; and check that judge too.
- Sign off the acceptance criteria before the build so the target is fixed while the work happens.
- Holdout tests are their own rule, in `hold-out-the-tests` — registered before dispatch, kept outside the builder's tree.
- State each business rule as one falsifiable invariant before picking examples, then feed it to a property generator (Hypothesis, fast-check, proptest) to hunt for counter-examples — whenever you write tests for a business rule, state the invariant first, as one falsifiable sentence.
- Keep example tests for known regressions and end-to-end user journeys (`give-it-hands-and-eyes`), and use property tests for rules that must hold across all inputs.
- When a generator finds a counter-example, shrink it to the minimal failing input and keep that case as a regression test alongside the property.
- For design and knowledge work, do the same with intent: before any worker builds, answer who it is for and what great means, and pull references. Adding more models does not help, because they converge; the differentiator is the intent and taste you bring in up front. Kem calls this alignment phase experimental, so treat it as a method to test, not a result.
- The work is in the evaluations and the training set. You put the work in upfront so you do not need to do it later, and you keep measuring.
- A check you have never seen fail is a guess: `mutate-the-test` breaks the code on purpose to prove the check bites, and `give-it-hands-and-eyes` drives the real app when the check has to look at something code cannot read.

**Kem:** *"That's evaluation, the step most people leave far too late. Before you build, decide what good looks like and write test jobs, even awkward ones included."* — Demystifying Orchestration [02:11]

*"More models are never the answer. They all just kind of converge, especially with knowledge and design work."* — Glitch Orchestra: alignment first [00:31]

*"A property test checks a rule like a customer can never be charged twice for the same order."* — The Verification Stack [01:00]

*"And a free tool like Hypothesis of Python invents a hundred different orders to try to break it."* — same reel [01:00]
