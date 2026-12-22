# Fail Back to Align

**Apply when:** Verification finds something off — reopen the intent and align again; never patch the output in place.

**Rule:** When verification finds something off, go back to align. Never patch the output in place.

**Why:** A failure after a build is usually a misalignment, not a bug. A corrective patch by the same builder retries the same intent it already misunderstood, so it can only converge on its own preconceptions. APIV treats the failure as intent that was never made explicit: restate what is being built and what is not, then run the loop again.

**In practice:**
- A failed gate is a signal to reopen intent, not a ticket for the builder to try harder.
- Keep the failed artefact as evidence of the mismatch; do not quietly amend it.
- Escalate to BMAD only for bigger builds or whole-team agreement, where unstated assumptions need a written record (brief, PRD, architecture). Not for small changes.
- **Not every red gate is a misalignment.** This rule owns the failure that questions the intent or the oracle: the test is missing or wrong, or the same requirement has now failed twice. A first failure against a trusted test, on a task whose intent is already written down, is `start-low-step-up`'s case — step the tier up and retry the same intent. The test: if you cannot name the sentence of the intent that was misunderstood, it is not a misalignment yet.
- The loop procedure itself lives in `kem-apiv-loop` (`SKILL.md`, Align -> Plan -> Implement -> Verify); this principle owns when to reopen Align rather than patch.

**Kem:** *"Anything that's off goes back to the align. I never patch it. It's a loop"* — How I develop with AI and when I look for something more robust [01:47]
