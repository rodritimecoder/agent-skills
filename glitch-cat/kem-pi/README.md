# `kem-pi` — Glitch Cat guard rails as a Pi package

Pi extensions for the part of the doctrine that has to be **code that always runs**. Skills are
instructions the model may follow; these rules are enforced before the tool executes.

Everything the user sees is Pi's own UI — stock dialogs, themed status line, `/guard` in the
command palette, and resource toggles in `pi config`. No custom chrome.

## Install

```bash
pi install ./glitch-cat/kem-pi -l      # project-local (.pi/settings.json)
pi install ./glitch-cat/kem-pi         # global (~/.pi/agent/settings.json)
```

Then `/reload` in an open session, or restart Pi. `pi config` lists the package's resources and
lets you disable any of them per project.

## What it adds

| File | Contribution |
| :--- | :--- |
| `guard.ts` | extension — protected paths, destructive-command confirmation, `Verified-by:` commit stamp, status line, `/guard` |
| `lane.ts` | extension — `/lane` runs the `search-read-lane` fixture as a control (expects lane 5/5, 0 forbidden) |
| `skills/guard-hooks-pi/` | skill — explains the rules to the model |
| `prompts/verify.md` | `/verify` — run the check, then stamp the commit |

## The three rules

1. **Protected paths** — `write`/`edit` may not touch `.git/`, `.env`, `.ssh/`, `node_modules/`, or
   `.pi/` (so an agent cannot edit the gate that constrains it).
2. **Destructive bash** — `rm -rf`, force-push, `reset --hard`, `git clean -fdx`, `sudo`,
   `chmod 777`, `mkfs`, `dd of=/dev/…`: confirmation with a UI, refusal without one.
3. **Commit stamp** — `git commit` without a `Verified-by: <command>` trailer is refused.

The decision logic is a pure function (`decide`), so the rules are testable without Pi running:

```bash
node --test guard.test.ts
```

## Provenance

- `guard-hooks` — reel `DeMSV1jNYem` (vault: `jev_review_and_decision_types`), "code that ALWAYS runs".
- Commit stamp — reel `DgXrTEBAGWv` (vault: `verification_stack_never_mark_own_work`), "nothing
  counts as done without proof it was checked".
- `/lane` — reel `DgfaY6mg8Ec` (vault: `your_questions_straight_answers`) and
  `glitch-cat/search-read-lane`.

The shell of the code is Pi's own examples (`permission-gate.ts`, `protected-paths.ts`,
`status-line.ts`) — copied rather than re-invented, which is why it looks first-party.

## Trust

An extension runs in the Pi process with your OS permissions and can read prompts, tool calls,
files and session history. Read `guard.ts` — it is ~150 lines and has no dependencies — before
installing it. Do not install a fork you have not read.
