# No Subagent for Tiny Jobs

**Apply when:** Reaching for a subagent, where a script or local model handles the job when it is small and deterministic.

**Rule:** A small, deterministic job gets a script, a regex, or a local model, never a subagent.

**Why:** Each spawned agent starts with nearly fifty thousand tokens of instructions and tools re-read every step; agents are expensive at rest.

**In practice:**
- Each spawned agent starts with nearly fifty thousand tokens of instructions and tools re-read every step, so deterministic work under a minute gets a script or local model, never a subagent.
- Agents are expensive at rest. A tiny job gets a script, a regex, or a small local model.
- The main session conducts; it dispatches rather than executes everything itself.
- The model has no memory — every call starts from nothing. The illusion of memory is the harness handing back the whole conversation.

**Kem:** *"Each agent I measured started with nearly fifty thousand tokens of instructions and tools and every step rereads them almost all of it cached and cheat, but it's why you shouldn't spawn an agent for a tiny job."* — Claude Projects Beta [01:25] *(ASR: `cheat` = cheap)*
