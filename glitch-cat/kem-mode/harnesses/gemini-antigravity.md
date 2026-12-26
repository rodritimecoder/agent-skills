# 🚀 Hooking Kem Doctrine into Gemini & Antigravity CLI (`gemini-antigravity.md`)

> *"A skill is instructions the model may follow; a hook is code that ALWAYS runs."*  
> — Kem Glitch, *Rules in Code, Not Context*

Antigravity (Google DeepMind's agentic CLI engine powering Gemini agents) provides high-performance orchestration primitives: native Python workflow graphs (`run_workflow`), dynamic subagent provisioning (`define_subagent`, `invoke_subagent`), isolated git workspaces (`branch` / `share`), surgical file replacement, and reactive messaging.

---

## 🏛️ Antigravity Host Invariants

1. **Native Python Workflow Execution (`run_workflow`):** Antigravity injects Python primitives (`pipeline`, `parallel`, `agent`, `phase`, `log`) into inline workflow scripts. This is the optimal execution environment for Kem's multi-step pipelines.
2. **Dynamic Subagent Definition:** Custom roles can be registered on-the-fly with `define_subagent` (specifying tool permissions and system prompts) and invoked via `invoke_subagent`. `invoke_subagent` selects by **tier only** (`inherit|flash_lite|flash|pro`) — it cannot target an exact model ID or cross providers, so a named Gemini model in T3 Code must go through `delegate_task` with `target.providerInstanceId: "antigravity"` instead. `agy --print` is a one-shot runner, not a subagent: reserve it for headless shell pipelines.
3. **Workspace Isolation (`Workspace` parameter):**
   - `"inherit"` (default): uses parent workspace.
   - `"branch"`: creates an isolated git clone branched from parent.
   - `"share"`: shares underlying object storage like a git worktree (`hg share` / `git worktree`).
4. **Surgical File Edits:** Use `replace_file_content` for single contiguous edits. Avoid full-file rewrites on existing codebases.
5. **Reactive Resumption:** The system resumes execution when background subagents report back or background commands finish. Never poll `manage_task` or run `sleep` commands.
6. **New-Session Handoff:** use the `conversations` skill to create a new conversation with the handoff prompt as its initial prompt, report its link/ID, and stop the launching session; if unavailable, print the prompt for the user.
7. **Artifact Storage:** Conversation-scoped persistent artifacts belong in `<appDataDir>/brain/<conversation-id>/`, with scratch data in `.../scratch/`.

---

## APIV Implement → Native `swarm` Binding

Scoped **strictly** to executing a reviewed `kem-apiv-loop` `.apiv/<slug>.md` plan whose `How it runs:` dispatches parallel slices (≥ 2 disjoint, self-verifiable slices per `swarm-when-it-splits`). **Standalone `/swarm` stays untouched** for non-APIV Antigravity work; this binding authorizes calling `swarm` **only** during the Implement phase of a reviewed `kem-apiv-loop` plan.

- **Size the swarm from the plan** (no hardcoded cap of 4): 1 builder per disjoint slice (`workspace: "share"` or `"branch"`), plus **~1 independent Reviewer per 2–4 builders** (`workspace: "inherit"`). Split into channels past ~8 workers or 2+ independent areas when the tool offers `channel`. *(Role mapping to AGY `/swarm` native names: `lead` → `@coordinator`, `reviewer` → `@verifier`, `builder` → `@s<N>-<area>`.)*
- **Keep teams flat (Artefact 17 §5):** builders must **not** nest sub-sub-agents or run `git`. Each brief is public and self-contained: `TASK`, `FILES` (only those), `BAR`, `REPORT`, `no git`. Brief only verified paths/facts (state unknowns instead of inventing workarounds), name only tools the worker has, and skip redundant scouting waves when slice authors already read their own files. Only the Lead may use `tasks` (sharded slices) or `fork` (warm replacement).
- **Handoff & verification:** Builder finishes in `share`/`branch` and pings its Reviewer directly → `inherit` Reviewer (`@verifier`) reads that branch's real disk diff **in parallel** (pipelined, never queued behind the Lead checkout), runs the `BAR`, applies a 1-line breaking mutation + exact reverse edit, and pings only the owning builder on red (3-round cap), waking `@coordinator` only on pass, blocker, or escalation → Lead writes no production code, pulls pre-verified green diffs in dependency order, runs the batch gate once, and alone commits each slice with `Verified-by: <cmd|skill>`.
- **Board & wake etiquette:** idle workers stay `waiting` (free sleep — never `kill` just to pause; `kill` is permanent and deletes `share`/`branch` workspaces). Cite earlier posts by `#seq` (never copy-paste diffs). Treat `@name` as a wakeup doorbell, never a CC (during repair rounds, builder and reviewer `@mention` only each other). Start final completion posts with `[done]`, and post the Lead's final `[done] <summary>` with **no `@`** so any stall monitor goes dormant. On quota exhaustion (`status` still shows `waiting`), switch the worker's model in-place with `swarm{action:"model"}` instead of killing and re-adding it.
- **Optional Overview / stall safety:** add a `monitor` only if the whole team risks going quiet; write `.system_generated/swarm/plan.json` if the Swarm UI Overview is in use. No `board.py` boilerplate (`glitch-cat/kem-apiv-loop/scripts/`) is required on Antigravity unless you want a portable `.apiv/<slug>/board.jsonl` or `viz.py` artifact.

---

## 🪝 Deterministic `[kem mode]` Hook

`glitch-cat/kem-mode/hooks/agy_kem_mode_hook.py` is wired into `~/.gemini/config/hooks.json` under `"kem-mode"` (`PreInvocation` and `PreToolUse`):

- **Preamble injection (`PreInvocation`):** Injects the 4-line `[kem mode]` preamble once per session (re-injects on compaction, every 25 invocations, or on session restart), pointing to `read ~/src/my-agent-skills/glitch-cat/kem-mode/principles/<slug>.md`.
- **Explicit `/kem-mode <task>` trigger (`PreInvocation`):** When `lastUserInput` starts with `/kem-mode`, injects the six-moves contract with the native read of `~/src/my-agent-skills/glitch-cat/kem-mode/SKILL.md` once per command turn.
- **JIT name-to-context injection (`PreInvocation`):** When the user prompt explicitly names a principle slug (e.g., `code-decides`), a hyphenated Kem skill (e.g., `kem-apiv-loop`, `kem-no-comments`), or a single-word skill with an explicit cue (`use verification`, `` `/verification` ``, `` `verification` ``), injects up to 3 bounded bodies once per turn and logs `kind="principle:<slug>"` / `kind="skill:<name>"`.
- **Shell safety gate (`PreToolUse`):** Intercepts `run_command`, `bash`, `shell`, `execute_command`, and `run_terminal_command` and runs `guard-hooks check -- <command>`, failing closed if the binary is unavailable and logging denials as `kind="guard:deny"` / `"guard:unavailable"`.
- **Kill switches:** Set `KEM_MODE_OFF=1` to disable both hooks and logging, or `KEM_MODE_GUARD_OFF=1` to bypass only the `PreToolUse` shell guard.
- **Control gate:** Verify Antigravity receipts in `~/.local/share/kem-mode/injections.jsonl` with:
  ```bash
  python3 glitch-cat/kem-mode/scripts/skill_usage.py --harness antigravity --expect-injection
  ```

---

## ⚙️ Implementing Kem's 6 Moves in Antigravity

### 1. Start with a Workflow (`start-with-a-workflow`)
Kem's Fourth Principle states: *"The workflow graph, the roots, the gates, and the stop condition get written in code before the first agent starts."*

In Antigravity, write the execution graph directly in Python using `run_workflow`:

```python
# kem_pipeline.py executed via run_workflow
phase("scaffold_and_gates")
# Step 1 [D]: Deterministic gate creation
log("Writing holdout assertions...")

phase("parallel_slices")
# Step 2 [P]: Parallel builder workers in isolated workspaces
workers = [
    {"role": "auth_slice", "task": "Build token refresh in src/auth/"},
    {"role": "db_slice", "task": "Add user token table migration in src/db/"}
]

async def build_slice(item):
    worker = agent(
        prompt=item["task"],
        role=item["role"],
        workspace="branch"  # Isolated git branch
    )
    return await worker

results = await parallel(workers, build_slice)

phase("verification_and_judge")
# Step 3 [D]: Run deterministic test runner
log("Running test lane...")

# Step 4 [P]: Fresh-context judge evaluating results
scorecard_schema = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
        "rejection_reasons": {"type": "array", "items": {"type": "string"}}
    },
    "required": ["verdict"]
}

judge = agent(
    prompt=f"Evaluate worker outputs against holdout criteria. Results: {results}",
    schema=scorecard_schema,
    role="Fresh-Context Judge"
)
verdict = await judge
log(f"Judge verdict: {verdict}")
```

### 2. Spawning Fresh-Context Judges (`fresh-context-judges`)
When not using `run_workflow`, invoke a fresh judge via `invoke_subagent`:
1. Use `define_subagent` if custom tools are needed, or call `invoke_subagent` with `TypeName: "research"` or `"self"`.
2. **Never** include previous chat turns, builder apologies, or conversation rationalizations in the judge prompt.
3. Pass **only**:
   - The diff path or commit SHA
   - The test ledger path (`step_02_tests.json`)
   - The holdout criteria and scorecard schema
4. Require typed JSON output: `{"verdict": "PASS"|"FAIL", "failed_checks": [...]}`.

### 3. Isolated Parallel Coding (`isolate-before-fan-out`)
When invoking parallel subagents via `invoke_subagent`:
```json
{
  "Subagents": [
    {
      "TypeName": "self",
      "Role": "Auth Backend Slice",
      "Workspace": "branch",
      "Prompt": "Implement refresh token logic in src/auth/. Do not touch other directories."
    },
    {
      "TypeName": "self",
      "Role": "UI Modal Slice",
      "Workspace": "branch",
      "Prompt": "Implement token expired modal in src/components/. Do not touch other directories."
    }
  ]
}
```
Setting `Workspace: "branch"` guarantees neither worker corrupts the other's uncommitted edits.

### 4. Context Rot Shield & Compaction (`state-compactor`)
Long Antigravity sessions can compact automatically. To ensure zero loss of critical engineering facts:
1. Maintain `.agent_state.json` and `STATE.md` at root for every milestone.
2. Store intermediate test results and gate proofs in `<appDataDir>/brain/<conversation-id>/scratch/`.
3. When inspecting large files, use `cgate` (from `state-compactor`) to AST-slice definitions instead of viewing 2,000 lines into context.

### 5. Deterministic Guard-Hooks (`guard-hooks`)
Before running destructive shell commands in `run_command`, invoke the guard check:
```bash
python3 /home/rodri/src/my-agent-skills/glitch-cat/guard-hooks/scripts/guard_check.py --command "$CMD"
```
If the command matches forbidden patterns (`rm -rf /`, `git push --force`, mutation of `.env` or `STATE.md`), halt immediately in code.

---

## 🚫 Antigravity Anti-Patterns to Avoid

| Anti-Pattern | Why It Breaks Antigravity | Kem Fix |
| :--- | :--- | :--- |
| Overwriting entire files with `write_to_file` on existing modules | High token cost; prone to wiping unrelated functions | Use `replace_file_content` targeting exact contiguous line ranges |
| Setting `Workspace: "inherit"` for concurrent coding workers | Both workers edit the same working tree simultaneously, producing merge collisions | Set `Workspace: "branch"` or `"share"` |
| Polling `manage_task` or running `sleep` commands in background | Wastes tool turns and exhausts timeouts | Rely on Antigravity's automatic reactive resumption |
| Slurping entire 100k-token logs into `view_file` | Context poisoning and rapid context window exhaustion | Pipe commands to disk (`> step_NN.log`) and read summaries or grep targets |
| Omitting the stop condition in `run_workflow` | Agents can run recursive loops without bounding criteria | Set strict schemas and step boundaries |
