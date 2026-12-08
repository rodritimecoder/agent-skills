---
description: Load the kem-mode contract and run it on the task.
---

# /kem-mode

Run Kem's operating contract on the task at the bottom of this prompt. Load the contract
with the native read tool.

## 1. Load the contract — one read

```
read ~/src/my-agent-skills/glitch-cat/kem-mode/SKILL.md
```

Do **not** `cat` or `grep` the skill directory to discover files: read the exact path. Read it
once — do not re-read the skill for each move.

## 2. Run the six moves

Apply the contract from the loaded body, in order:

1. **Name the job and the actor** — only you, the agent, or code. Say which owns each part.
2. **Tag the steps** — deterministic, probabilistic, or human-in-the-loop.
3. **Decide what good looks like** — write the test jobs before the build, awkward ones too.
4. **Fix the harness first** — routes, roots, gates and the stop condition as code.
5. **State the done-check** — what proves it, what artifact proves it, what the control is.
6. **Cite the principle** — every plan and report that leaned on one carries its citation.

## 3. Browse the catalogue, then load by slug

The loaded body carries the **Kem skills — trigger table** and the six-bucket router pointing
to `references/routing.md` and `principles/INDEX.md`. The catalogue is the list: one line per
principle with when it applies and its source reel. Emit it first so the operator can browse
it by hand:

```
read ~/src/my-agent-skills/glitch-cat/kem-mode/principles/INDEX.md
```

When a task matches a trigger in the table, or a move/operator names a principle, load only
that target file on demand:

```
read ~/src/my-agent-skills/glitch-cat/<name>/SKILL.md
# or for a principle:
read ~/src/my-agent-skills/glitch-cat/kem-mode/principles/<slug>.md
# or the full task-shape routing matrix:
read ~/src/my-agent-skills/glitch-cat/kem-mode/references/routing.md
```

Use the exact skill name from the trigger table or the slug as it appears in
`principles/INDEX.md` — for example `code-decides` or `the-poison-sits-upstream`.
Load on demand; never load the whole corpus: a rule only comes in when it is needed.

## 4. Cite what you claim

Every plan, plan change and final report that leaned on a principle carries its citation
where the choice was made and again in the report, in this exact shape:

```
principle: <slug> — changed: <decision>
```

No citation, no claim.

## 5. Apply it to the task

Run the six moves on this task and deliver the result with its citations:

$ARGUMENTS
