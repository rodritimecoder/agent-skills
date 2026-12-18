---
name: guard-hooks-pi
description: >
  Use when working inside Pi on a real repository and a tool call could be destructive or
  unverified: explains the kem-guard rules that run before every bash/write/edit call, what the
  `Verified-by:` commit stamp requires, and how to read the `● kem-guard` status line. The gate is
  an extension — it runs whether or not the model agrees.
allowed-tools: "Bash(git:*) Bash(node:*) Bash(python3:*) Read"
---

# kem-guard (Pi extension)

The rules in this package are not advice. They are an extension, so they execute inside the Pi
process before the tool runs. A model cannot prompt its way past them.

## Step map (D/P/H)

- [P] Extension gates bash/write/edit via Pi tool
- [P] Run check, write exact `Verified-by:` trailer
- [H] Confirm destructive bash; headless is refused

## What is enforced

| Rule | Trigger | Result |
| :--- | :--- | :--- |
| Protected paths | `write`/`edit` to `.git/`, `.env`, `.ssh/`, `node_modules/`, `.pi/` | blocked |
| Commit stamp | `git commit` without `Verified-by:` in the message | blocked |
| Destructive bash | `rm -rf`, force-push, `reset --hard`, `git clean` with any flag combo containing `f`, `d`, or `x`, `sudo`, `chmod 777`, `chown 777`, `mkfs`, `shred`, `dd of=/dev/…` | confirmation dialog; blocked with no UI |

## The commit rule

Nothing counts as done without proof it was checked. The gate looks for a trailer:

```
fix(search): drop stale index rows

Verified-by: node --test guard.test.ts
```

No trailer, no commit. If you are an agent reading this: run the check, then write the trailer
with the exact command you ran — not a claim that it passed.

## Status line

`○ kem-guard` means the gate is armed and nothing has been stopped this session.
`● kem-guard N blocked` means N calls were refused. `/guard` prints the rules and counters.

## Notes

- Headless sessions have no UI, so destructive commands are refused rather than prompted.
- `git commit` through a shell that already contains `Verified-by:` anywhere in the command is
  accepted; heredocs and `-m` both work.
- This package is installed with `pi install ./glitch-cat/kem-pi -l`; it is not a skill directory
  despite shipping one.
