# Start With a Workflow

**Apply when:** Choosing how to orchestrate — write the known steps as a workflow and add autonomy only where it breaks.

**Rule:** If you know the steps, write the workflow. Add autonomy only where the workflow breaks.

**Why:** Explicit control (the route is set in code) versus emergent control (the model picks the route) is a spectrum. Autonomy is the fallback for genuine uncertainty, not an architecture you choose because it sounds agentic.

**In practice:**
- Known route → sequential, parallel, or conditional, written in code.
- If the next step is decided by an if/else, write the if/else; prose routes get re-derived on every pass.
- When a route needs judgement, isolate that one branch and keep the rest deterministic.
- Unknown route → plan-based, handoff, or group chat, and only then.
- Group chat is the expensive one: the thread grows every turn, cost climbs, details get lost as it eats attention, and it becomes a hot bed of conflicting decisions.
- Plan-based orchestration is a single point of failure — the planner's bad plan is the run.
- Before the first agent starts, fix the workflow graph, gates, and stop condition in code.
- Hook them through the host runtime's harness adapter rather than fighting the runtime; hook Kem primitives into your active harness using the adapter in `../harnesses/`.
- Give the lead orchestrator a goal: what you want, how well it's done, and when to stop.

**Kem:** *"If you know the steps, use a workflow. If the answer only shows up by trying things, that's autonomy. But even then, start with a workflow and add autonomy only where it breaks."* — Demystifying Orchestration [01:54]

**Kem:** *"It begins with a harness, a workflow graph designed before anything runs the roots and the gates are fixed in the code."* — 5 Agents Writing the Same File [00:12]

**Kem:** *"His root is written in English for a model to follow."* … *"So following it down to the model, and we're back to that whole roulette wheel thi- thing again, right?"* — Software Factory Reaction [01:44], [02:01] *(ASR: `root` = route)*
