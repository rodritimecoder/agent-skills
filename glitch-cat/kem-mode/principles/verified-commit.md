# A Commit Must Say How It Was Verified

**Apply when:** Landing a commit or checkpoint — stamp the commit message with the command or skill that verified it.

**Rule:** Every commit carries a trailer stating how it was verified (`Verified-by: <command or skill>`). A commit without verification proof can be blocked.

**Why:** Test output inside a chat session or an ephemeral log disappears once the branch lands, leaving no audit trail of which changes were checked and which slipped through unchecked. Recording the verifier on every commit makes verification coverage queryable across history and gives a gate something concrete to enforce.

**In practice:**
- Append `Verified-by: <command or skill>` to every checkpoint and landing commit, naming the exact check that ran (for example `Verified-by: /verify` or `Verified-by: pytest -q`).
- Reserve `Verified-by: none` strictly for commits a human explicitly approved without running a check; it keeps an unchecked commit visible and queryable, never as a label an agent may use to wave through unverified work.
- Once a gate reads the trailer, commits missing `Verified-by:` or carrying `none` without approval become blockable in code (`t0122s`; `guard-hooks` is that future enforcement home, not built in this slice).
- Bind the stamp to the revision being landed: a passing check on an earlier commit does not verify a later edit.
- The mechanical form of this rule — the trailer required on every checkpoint commit — lives in `apiv-loop` §4/§5; this file is the rule you cite, not the procedure.

**Kem:** *"I know every commit is stamped with how it was verified and a commit with no verification can then be blocked."* — The Verification Stack [01:43]
