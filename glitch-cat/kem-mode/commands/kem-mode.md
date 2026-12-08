---
description: Load the kem-mode contract through omnicli and run it on the task.
---

# /kem-mode

Run Kem's operating contract on the task at the bottom of this prompt. Load the contract
through **omnicli**, not from disk.

## 1. Load the contract — one `omnicli exec` plan, one read

Run exactly one plan:

```js
text(await readSkill("kem-mode"));
```

`text(...)` is the Code Mode output primitive: it carries the body back to the caller. Skill
reads are async in the QuickJS-WASM runtime, so `await` is required — a bare `readSkill(...)`
hands you a promise, not the contract.

Do **not** read `glitch-cat/kem-mode/SKILL.md` by absolute path, and do not `cat` or `grep`
it: that bypasses the validated skill loader. Call `readSkill` once — do not re-read the
skill for each move.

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

```js
text(await readResource("kem-mode", "principles/INDEX.md"));
```

When a task matches a trigger in the table, or a move/operator names a principle, load only
that target file on demand:

```js
text(await readSkill("<name>"));
// or for a principle:
text(await readResource("kem-mode", "principles/<slug>.md"));
// or the full task-shape routing matrix:
text(await readResource("kem-mode", "references/routing.md"));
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
