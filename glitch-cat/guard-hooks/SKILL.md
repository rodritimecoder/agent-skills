---
name: guard-hooks

description: >
  Deterministic pre-execution guardrails and protected-file locks. Halts destructive commands such
  as force push and drop table, tier-gates and audits recursive rm, and blocks unauthorised
  deletion or mutation of KeepMD, STATE.md,.env and secrets — in code, whatever the model is told.
  Use when a command must be refused no matter what the agent was persuaded to do, to stop a wipe
  or a force push, to protect credentials and state files, or to add a hook that always runs rather
  than an instruction that might not.

compatibility: "Requires git to install the pre-commit hook and the optional commit-msg hook."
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

## Step map (D/P/H)

- [D] Command/path-tier gate — `bin/guard-hooks`
- [D] Comment/stamp/exam gates — `bin/guard-hooks`
- [D] Hook-writer audit — `scripts/hook_audit.py`
- [H] Approve escalated rm/bypass

---

## Available scripts

Bundled CLI scripts, referenced relative to the skill root. Run `<command> --help`
for flags and exit codes; structured data goes to stdout, diagnostics to stderr.

- `scripts/guard.py` — Deterministic Guard Hooks (Kem Glitch Architecture).
- `scripts/hook_audit.py` — Hook-writer inventory + conflict gate (`[--root DIR] [--json]`).
- `bin/guard-hooks` — Compiled Rust gate (the authoritative implementation).
- `guard_hooks.py` — Omni CLI wrapper; `--omni-schema` prints the command schema.

## 🏛️ Skill vs. Hook

| | |
| :--- | :--- |
| **A skill** | Instructions the model may follow — and may not. It is a request. |
| **A hook** | Code that always runs, whatever the model was told. It is a gate. |

Stops: force push, `drop table`, `chmod 777`, SIGKILL, secret leaks and
relative-path rm (always); recursive rm by path tier (scratch allowed +
audited, home/protected/unclassified escalated or denied); unauthorised
deletion/mutation of protected files (`KeepMD`, `STATE.md`, `.env`, secrets)
blocked as before.

---

## 🛡️ Path tiers

Recursive-rm targets: deterministic path-string logic, first-match-wins
over ordered tiers; worst decision wins across targets.

| Tier | Paths | Decision |
| :--- | :--- | :--- |
| **protected** | `AGENTS.md`, `CONTEXT.md`, `STATE.md`, `.agent_state.json`, `.env`, `.agent_keys.env`, `id_rsa`, `id_ed25519`, `*.pem`, `*.key`, `ports.json`, `ports.py` (matched on basename OR full path) | **deny** (hard stop) |
| **scratch** | `$TMPDIR/**`, `/tmp/**`, `~/.t3/worktrees/**` | **allow-audit** (permitted, one ledger entry per decision) |
| **home** | `~/**`, `$HOME/**` | **escalate** (denied + "ask the operator" message + ledger entry) |
| *(no tier matches)* | anything else | **escalate** (default-deny for the unclassified) |

- Tier roots (`/`, `/tmp`, `$HOME`, `~/.t3/worktrees`) are unclassified
  → escalate.
- Relative-path rm (`./x`, `.`, `..`) denied as before; force push,
  `git reset --hard HEAD~`, drop-table, `chmod 777`, secret-leak and
  protected-file rules stay hard everywhere.
- A config without `path_tiers` behaves as v1.

**Audit ledger**: each tier decision/bypass appends one JSONL entry
(`{"at","decision","tier","command","reason"}`) to `$GUARD_AUDIT_LOG` else
`~/.local/state/guard-hooks/decisions.jsonl`; append failure never changes
a decision.

**Bypass**: `guard-hooks allow --reason "<text>" -- <command>` — reason
mandatory (missing → exit 2); overrides ONLY unclassified default-deny;
protected/home/forbidden stay hard; all attempts logged.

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

# 6. Install the git hook (refuses to clobber a differing existing hook)
guard-hooks install-git-hook

# 7. Opt in to the comment gate: the pre-commit hook then runs check-comments
guard-hooks install-git-hook --comments

# 8. Also install the Verified-by commit-msg hook (observe by default; enforce via config/env)
guard-hooks install-git-hook --comments --stamp
```

### Hook audit, installer safety, SIGKILL

- `scripts/hook_audit.py [--root DIR] [--json]` — writer inventory per hook point + conflict gate (config drift, unguarded overwrites, hardcoded paths, dropped `--comments`, unwritten pre-push claims); exit 1 on conflicts. Details: `--help`.
- Both installers refuse to overwrite a differing existing `pre-commit`/`commit-msg` (identical = success no-op).
- SIGKILL forms (`kill -9/-SIGKILL/-s 9/--signal 9`, `pkill -9`) are forbidden — root rule: never `kill -9`. String match blocks quoted mentions; `allow` never overrides forbidden patterns. The `KeepMD` asymmetry vs path tiers is intentional.

---

## 🧹 Comment gate (`check-comments`) — enforcement only

The **policy and cleanup workflow live in the `kem-no-comments` skill** (`glitch-cat/kem-no-comments/`:
categorise tautology/excuse/stale/decision-record, fresh reviewer, encodings, census
ratchet; principle `no-code-comments` in kem-mode). This section is only the
deterministic gate that skill — and the opt-in pre-commit hook — call.

Diff gate over **added body lines only** of a unified diff (default
`git diff --cached -U3`, or `--diff <file>`); deletions and headers ignored.
A line is a comment if trimmed it starts with `//`, `/*`, `#` (not `#!`) or `--`,
or sits in a `/* … */` block opened earlier in the hunk; bare `*` never opens one.
Exit `1` prints one `path:line: <text>` per violation; exit `0` means clean.

```bash
guard-hooks check-comments                                  # staged diff (what the hook runs)
guard-hooks check-comments --diff fix.patch --json          # saved patch, machine-readable
```

The keep-list is config, not prose: `comment_keep_list` in `config.json` (license
headers, tool directives, shebang) plus doc comments attached to a public/exported
definition. Full semantics: `guard-hooks check-comments --help`.

### Scope it to code (`hooks/pre-commit`)

The gate is **language-blind** (markdown `## Heading` and YAML `# note` count as
comments), so on prose/mixed repos use the scoped variant — only staged code files
reach the gate:

```bash
cp glitch-cat/guard-hooks/hooks/pre-commit .git/hooks/pre-commit
chmod 755 .git/hooks/pre-commit
```

Writes `.git/hooks/pre-commit` directly (existing `pre-push` keeps running);
fail-closed if `guard-hooks` off `PATH`.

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
