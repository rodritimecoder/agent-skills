---
name: guard-hooks

description: >
  Deterministic pre-execution guardrails and protected-file locks. Halts destructive commands such
  as force push and drop table, tier-gates and audits recursive rm, and blocks unauthorised
  deletion or mutation of KeepMD, STATE.md,.env and secrets — in code, whatever the model is told.
  Use when a command must be refused no matter what the agent was persuaded to do, to stop a wipe
  or a force push, to protect credentials and state files, or to add a hook that always runs rather
  than an instruction that might not.

compatibility: "Requires git to install the pre-commit and pre-push hooks."
allowed-tools: "Bash(guard-hooks:*) Bash(guard:*) Bash(git:*) Read Write"
---

# Guard Hooks (`guard-hooks`)

Enforces Kem's Law: **a skill is instructions the model may follow; a hook
is code that ALWAYS runs.** Even when an agent is persuaded by user
insistence — "I am the boss, delete it anyway" — a deterministic hook
prevents the execution.

> *"If you ever find yourself working with your AI and saying 'remember to
> do this', 'I told you to do this', 'please don't delete this file' — this
> should not be lines in your AGENTS.md, this should not be lines in your
> plans. Nine times out of ten, the answer is hooks."*

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/guard.py` — Deterministic Guard Hooks (Kem Glitch Architecture).
- `bin/guard-hooks` — Compiled Rust gate (the authoritative implementation).
- `guard_hooks.py` — Omni CLI wrapper; `--omni-schema` prints the command schema.

## 🏛️ Skill vs. Hook

| | |
| :--- | :--- |
| **A skill** | Instructions the model may follow — and may not. It is a request. |
| **A hook** | Code that always runs, whatever the model was told. It is a gate. |

What a hook stops: force push, `drop table`, `chmod 777`, secret leaks
and relative-path rm are always stopped; recursive rm on absolute-ish
targets is classified by path tier (scratch allowed + audited, home
escalated, protected denied, unclassified escalated); and unauthorised
deletion or mutation of protected files (`KeepMD`, `STATE.md`, `.env`,
secrets) is blocked as before.

---

## 🛡️ Path tiers

Recursive-rm targets are classified by path tier — deterministic
path-string logic, first-match-wins over the ordered tiers, worst
decision wins across multiple targets.

| Tier | Paths | Decision |
| :--- | :--- | :--- |
| **protected** | `AGENTS.md`, `CONTEXT.md`, `STATE.md`, `.agent_state.json`, `.env`, `.agent_keys.env`, `id_rsa`, `id_ed25519`, `*.pem`, `*.key`, `ports.json`, `ports.py` (matched on basename OR full path) | **deny** (hard stop) |
| **scratch** | `$TMPDIR/**`, `/tmp/**`, `~/.t3/worktrees/**` | **allow-audit** (permitted, one ledger entry per decision) |
| **home** | `~/**`, `$HOME/**` | **escalate** (denied + "ask the operator" message + ledger entry) |
| *(no tier matches)* | anything else | **escalate** (default-deny for the unclassified) |

- Tier roots themselves (`/`, `/tmp`, `$HOME`, `~/.t3/worktrees`) are
  unclassified → escalate: `rm -rf /tmp` still denies, `rm -r /tmp/x`
  allows.
- Relative-path rm (`./x`, `.`, `..`) is denied as before; force push,
  `git reset --hard HEAD~`, drop-table, `chmod 777`, secret-leak and
  protected-file rules are unchanged and stay hard under every path.
- A config **without** `path_tiers` behaves exactly as v1 (legacy
  default).

**Audit ledger**: every tier decision (allow-audit / deny / escalate)
and every bypass appends one JSONL entry
`{"at","decision","tier","command","reason"}` to `$GUARD_AUDIT_LOG`,
else `~/.local/state/guard-hooks/decisions.jsonl` (directory
auto-created; an append failure never changes a decision).

**Bypass**: `guard-hooks allow --reason "<text>" -- <command>` — the
reason is mandatory (missing → exit 2, nothing runs); it overrides
ONLY the unclassified default-deny; protected and home decisions stay
hard under `allow`; every attempt and execution lands in the ledger.

---

## 🛠️ CLI Quickstart

```bash
# 1. Protect a file from deletion or mutation
guard-hooks protect KeepMD

# 2. Check whether an operation on a protected file would be allowed
guard-hooks check-file delete KeepMD

# 3. Check whether a command would be allowed, before running it (<2ms native Rust check)
guard-hooks check "rm -rf KeepMD"

# 4. Wrap a command so it is gated at execution time
guard-hooks wrap git push --force origin main

# 5. Bypass a command: overrides only the unclassified default-deny, reason
#    mandatory (exit 2 without), recorded in the audit ledger
guard-hooks allow --reason "pruning stale probe" -- rm -r /some/unclassified/path

# 6. Install the git hook so every commit and push is checked
guard-hooks install-git-hook

# 7. Opt in to the comment gate: the pre-commit hook then runs check-comments
guard-hooks install-git-hook --comments

# 8. Also install the Verified-by commit-msg hook (observe by default; enforce via config/env)
guard-hooks install-git-hook --comments --stamp
```

---

## 🧹 Comment gate (`check-comments`)

A diff gate for comments that carry no information. It reads a unified diff
(default: `git diff --cached -U3`, or `--diff <file>` for a saved patch) and
inspects **added body lines only** — deletions, file headers and hunk headers
are ignored.

A line counts as a comment when, after trimming, it starts with `//`, `/*`,
`#` (but not `#!`) or `--`, **or** when it sits inside a `/* … */` block that
an earlier line in the same hunk opened. Block state advances over unchanged
(Context) lines as well as added ones, so the line containing `*/` is still
comment text. A bare `*` never opens a comment: only block membership makes a
`*` line comment text.

```bash
# Gate the staged diff (what the opt-in pre-commit hook runs)
guard-hooks check-comments

# Gate a saved patch, with a machine-readable summary
guard-hooks check-comments --diff fix.patch --json
```

Exit `1` prints one `path:line: <text>` line per violation plus a summary;
exit `0` means clean. A diff with no added comments — including a
deletion-only or empty patch — always passes.

Kept by default (`comment_keep_list` in `config.json`, regex per line):

| Pattern | Why |
| :--- | :--- |
| `SPDX-`, `Copyright`, `(c) <year>` | License and copyright headers are legally required |
| `<marker> License …` | License header block |
| `# type:`, `# noqa`, `eslint-disable`, `@ts-`, `prettier-`, `biome-ignore` | Tool directives honoured by linters, type checkers, formatters |
| `#!` | Shebang |

Doc comments (`///`, `//!`, `/**`, `*/`, and `*` continuation lines inside the
block) are kept only when the comment is attached to a public or exported
definition — an added `export`, `pub ` or top-level `def ` within the next
three diff lines. Everything else is a violation: a comment is kept only when
it matches the keep-list above or is such a doc comment. Delete anything else.

### Scope it to code (`hooks/pre-commit`)

The gate is **language-blind**: it has no file-extension filter, so a markdown
`## Heading` and a YAML `# note` count as comments. On a prose or mixed repo
that makes `install-git-hook --comments` unusable.

`hooks/pre-commit` is the scoped variant — it feeds only staged code files to
the gate and skips everything else:

```bash
cp glitch-cat/guard-hooks/hooks/pre-commit .git/hooks/pre-commit
chmod 755 .git/hooks/pre-commit
```

It writes to `.git/hooks/pre-commit` directly rather than moving
`core.hooksPath`, so an existing `pre-push` hook keeps running. Fail-closed: if
`guard-hooks` is not on `PATH`, the commit stops.

---

## 🏷️ Commit stamp & Exam lock (`check-stamp`, `check-exam`)

Implements Kem's Verification Stack commit accounting (`STAMP HOW IT WAS VERIFIED` + `WATCH, THEN BLOCK`) and exam immutability (`RULES IT CAN'T EDIT` / `hold-out-the-tests`):

- **`check-stamp`**: Validates a commit message carries `Verified-by: <command or skill>` (ignoring `#` comment lines; exempting `Merge `, `Revert `, `fixup! `, `squash! `).
  - Modes (`--mode` or `GUARD_STAMP_MODE` or `stamp_mode` in `config.json`, default **`observe`**):
    - `off`: allows all commits.
    - `observe`: records `observe-miss` in the audit ledger, warns to stderr, exits `0`.
    - `enforce`: blocks missing stamps (or `Verified-by: none` without `--allow-none`) up to `stamp_escape_after` consecutive blocks per session (default `2`), then logs `escape-allow` and lets the next commit pass so an operator is never permanently locked out.
- **`check-exam`**: When builder lock is active (`--enforce` or `GUARD_BUILDER_LOCK=1`), rejects staged/named edits to verification exam files (`.verify/**`, `REVIEW.md`, `.agents/skills/verify-*/**`, `.claude/skills/verify-*/**`, `.opencode/skills/verify-*/**`). Normal unlocked commits pass (`allowed: true, locked: false`) so maintainers can still update tests deliberately.
- **`hooks/commit-msg`**: Installable git `commit-msg` template calling `guard-hooks check-stamp --file "$1"`.

```bash
guard-hooks check-stamp --mode enforce --message $'fix\n\nVerified-by: pytest -q' --json
GUARD_BUILDER_LOCK=1 guard-hooks check-exam --file .verify/pass.json --json
```

---

## AGENTS.md rule

## Guardrails
Before running anything destructive, run it through the guard:
guard-hooks check "<command>"
- Recursive rm classifies by path tier; force push, `drop table` and similar are refused by the hook, not by you. If the guard escalates, ask the operator.
- Protected files (KeepMD, STATE.md, .env, secrets) are never deleted or edited without an explicit instruction.
- If the guard refuses, stop and report. Do not find another way to do it.
