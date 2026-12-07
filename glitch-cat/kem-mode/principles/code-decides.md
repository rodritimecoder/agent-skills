# Code Decides Wherever It Can

**Apply when:** Assigning a decision to an actor — ask whether a script can answer it before you ask a model.

**Rule:** Every decision in the system belongs to exactly one of three actors — you, the agent, or code — and code wins wherever it can hold the verdict.

**Why:** The agent is brilliant, but it is probabilistic and unreliable. Code does the same thing every time, and it is cheap and fast. You are the best verifier because you know what you want, but you are also a bottleneck. So the whole game is putting the verdict in the right actor's hands.

**In practice:**
- Ask "could a script answer this?" before you ask a model.
- Treat every agent task as a job in transit: each pass, push one job down the stack from model → harness → script → code.
- Write the job list down. For each job, name the actor that currently owns it.
- Do not add a second agent to fix a problem the first agent's code could have caught.
- A job that runs in code runs ten thousand times for the price of one.
- Where code truly cannot check something, bring in a judge — a second agent in a fresh context.
- Mark the residue explicitly so it does not creep back into the spine.
- Where the work lives — hook, file, skill, script, instruction — is a placement question, not an authority one: see `rules-in-code-not-context.md`.

**Kem:** *"Your goal in designing this is always that code decides wherever it can. A model strongly judge when it's absolutely necessary."* — 5 Agents Writing the Same File [01:30]–[01:35] *(ASR: `strongly judge` = should only judge)*

**Kem:** *"Only three actors can do work. You, the agent and code. The goal is moving jobs from the model to code."* — Software Factory Reaction [01:09]
