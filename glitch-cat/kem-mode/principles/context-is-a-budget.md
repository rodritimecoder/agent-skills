# Context Is a Budget

**Apply when:** Loading context into the window — spend tokens deliberately, put critical instructions at the sinks, and clear stale ones.

**Rule:** Every token you load spends attention you needed. Treat the window as a budget with a price per token, and know when to clear it.

**Why:** Loosely, every token in the window is weighed against every other one, and the fact you actually care about gets a thinner slice. That is context rot. More stuff, less accuracy.

**In practice:**
- Put critical instructions at the attention sinks — the start or the end of the window, never the middle.
- Know when to clear. Your failed attempts and your angry corrections are in the window too, and they get re-read on every call.
- Caching is not memory. It is a cheaper re-read of the same tokens, and the tokens still count.
- Structure folders so grep works; good folder structure works because grep works.

**Kem:** *"Loosely, every token in the window is weighed against every other one. And the model has to pick the next word, right? So more tokens pulling on that probability and the fact you actually care about what gets a thinner slice, that's the bit that matters and that's what causes this idea of context rock, right?"* — Memory Context Management [01:31] *(ASR: `context rock` = context rot)*

**Kem:** *"Every time you send a message to make that prediction, the model reads everything in its context window and it weighs every one of those tokens against the others."* — Attention & Prompting [00:20]
