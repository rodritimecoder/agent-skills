# Rules in Code, Not in Context

**Apply when:** A rule must always happen — implement it as a hook, not a prompt the model may forget.

**Rule:** If a rule must always happen, it is not a prompt. It is a hook.

**Why:** Instructions living in the chat fade in quality as the chat grows — that is context rot. A hook attaches to every prompt, scores every reply, and tells the next one what slipped. That is self-correcting.

**In practice:**
- Bucket every rule: always-happens → hook; state → a file only a script can write; procedure → skill; judgment → the project instructions.
- If nobody is checking the reply, it is not a rule.
- A skill you have to remember to invoke is a rule that decays.

**Kem:** *"The machine attaches the rules to every prompt. It scores every reply and tells the next one what slipped. That's self-correcting."* — Standard Technical English [01:56]
