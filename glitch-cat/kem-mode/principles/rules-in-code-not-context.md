# Rules in Code, Not in Context

**Apply when:** A rule must always happen — implement it as a hook, not a prompt the model may forget — or handing a job to an agent, where you push it one rung down the stack, from model to harness to script to code — or reaching for a subagent, where a script or local model handles the job when it is small and deterministic.

**Rule:** If a rule must always happen, it is not a prompt. It is a hook.

**Why:** Instructions living in the chat fade in quality as the chat grows — that is context rot. A hook attaches to every prompt, scores every reply, and tells the next one what slipped. That is self-correcting.

**In practice:**
- Bucket every rule: always-happens → hook; state → a file only a script can write; procedure → skill; judgment → the project instructions.
- If nobody is checking the reply, it is not a rule.
- A skill you have to remember to invoke is a rule that decays.
- Treat every agent task as a job in transit: each pass, push one job down the stack from model → harness → script → code.
  - Write the job list down. For each job, name the actor that currently owns it.
  - "Can this be a script?" is a question with a yes answer most of the time.
  - Do not add a second agent to fix a problem the first agent's code could have caught.
  - A job that runs in code runs ten thousand times for the price of one — the goal is always moving away from probabilism to determinism.
- Each spawned agent starts with nearly fifty thousand tokens of instructions and tools re-read every step, so deterministic work under a minute gets a script or local model, never a subagent.
  - Agents are expensive at rest. A tiny job gets a script, a regex, or a small local model.
  - The main session conducts; it dispatches rather than executes everything itself.
  - The model has no memory — every call starts from nothing. The illusion of memory is the harness handing back the whole conversation.

**Kem:** *"The machine attaches the rules to every prompt. It scores every reply and tells the next one what slipped. That's self-correcting."* — Standard Technical English [01:56]

**Kem:** *"The goal is moving jobs from the model to code."* — Software Factory Reaction [01:09]

**Kem:** *"Each agent I measured started with nearly fifty thousand tokens of instructions and tools and every step rereads them almost all of it cached and cheat, but it's why you shouldn't spawn an agent for a tiny job."* — Claude Projects Beta [01:25] *(ASR: `cheat` = cheap)*
