# Start With a Workflow

**Apply when:** Choosing how to orchestrate — write the known steps as a workflow and add autonomy only where it breaks — or sequencing steps, where the route is a program, not prose the model re-derives every pass — or starting a multi-agent run, where the graph, roots, gates, and stop condition are written in code before the first agent starts.

**Rule:** If you know the steps, write the workflow. Add autonomy only where the workflow breaks.

**Why:** Explicit control (the route is set in code) versus emergent control (the model picks the route) is a spectrum. Autonomy is the fallback for genuine uncertainty, not an architecture you choose because it sounds agentic.

**In practice:**
- Known route → sequential, parallel, or conditional, written in code.
- Unknown route → plan-based, handoff, or group chat, and only then.
- Group chat is the expensive one: the thread grows every turn, cost climbs, details get lost as it eats attention, and it becomes a hot bed of conflicting decisions.
- Plan-based orchestration is a single point of failure — the planner's bad plan is the run.
- If the next step is decided by an if/else, write the if/else; prose routes get re-derived on every pass.
- Before the first agent starts, fix the workflow graph, gates, and stop condition in code, and hook them through the host runtime's harness adapter rather than fighting the runtime.
  - Never fight the host runtime. Hook Kem primitives into your active harness using the adapter in `../harnesses/`:
    - **T3 Code**: see `../harnesses/t3-code.md` (ACP delegates, `isolation: "worktree"`, preview tools, reactive wakeups).
    - **Gemini / Antigravity**: see `../harnesses/gemini-antigravity.md` (Python `run_workflow`, `invoke_subagent` branch workspaces).
    - **OpenCode**: see `../harnesses/opencode.md` (local daemons, bash compounding, git worktrees).
    - **Claude Code**: see `../harnesses/claude-code.md` (`.claude/hooks`, `CLAUDE.md` memory budget).
    - **Pi Agent / Boxxy Claw**: see `../harnesses/pi-boxxy.md` (hot-reloaded skills, direct CLI tools).

**Kem:** *"If you know the steps, use a workflow. If the answer only shows up by trying things, that's autonomy. But even then, start with a workflow and add autonomy only where it breaks."* — Demystifying Orchestration [01:54]

**Kem:** *"His root is written in English for a model to follow."* … *"So following it down to the model, and we're back to that whole roulette wheel thi- thing again, right?"* — Software Factory Reaction [01:44], [02:01]

**Kem:** *"It begins with a harness, a workflow graph designed before anything runs. The roots and the gates are fixed in the code."* — 5 Agents Writing the Same File [00:12]
