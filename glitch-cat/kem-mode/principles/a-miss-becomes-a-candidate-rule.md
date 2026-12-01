# A Miss Becomes a Candidate Rule

**Apply when:** Adding or retiring a reviewer or lint rule after a miss — require a repeated diff-identifiable failure, three adversarial checks, human approval, and routine pruning.

**Rule:** Never promote a single bad afternoon straight into a permanent rule. Treat a repeated miss as a candidate rule, let three separate agents try to disprove it, require human approval to adopt it, and prune the rulebook routinely.

**Why:** Adding a rule after every isolated miss bloats the rulebook until noise drowns out signal. Requiring recurrence, adversarial falsification rather than a vote, human sign-off, and periodic pruning keeps every rule tied to real defects that survived scrutiny.

**In practice:**
- Follow the full funnel: a repeated miss (occurring in at least two PRs and identifiable from a diff) becomes a candidate (`t0136s`), three separate agents try and fail to disprove it (`t0139s`), and a human approves the rule change in a PR.
- Separateness is load-bearing: three runs of the same model with the same framing is one opinion counted three times, not three independent attempts to break the rule.
- The reel compresses this pipeline and drops the two-occurrence precondition and the human approval step; keep both preconditions in the actual adoption workflow.
- Prune the rules on a routine (`t0028s`): retire rules that no longer catch real misses or duplicate stronger checks in code so the rulebook does not grow unbounded.

**Kem:** *"And a repeated miss only becomes a new rule once three separate agents have failed to disprove it."* — The Verification Stack [02:02]
