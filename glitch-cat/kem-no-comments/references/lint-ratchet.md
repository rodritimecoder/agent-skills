# Lint ratchet — stop comments coming back

Three layers, cheapest first. A ratchet only goes down: existing comments are
baselined, new ones fail.

## 1. Census baseline (this skill, any stack)

```bash
python3 scripts/comment_census.py gate <paths> --baseline .kem-no-comments-baseline.json --write-baseline
python3 scripts/comment_census.py gate <paths> --baseline .kem-no-comments-baseline.json
```

Heuristic line counts (full-line `#` comments; `//` and `/* */` blocks), consistent
across runs — that consistency is the contract. Commit the baseline JSON; lowering
it is the only permitted edit direction. `--write-baseline` refuses an existing
ceiling rise, and the scoped pre-commit hook plus CI run the gate whenever the
baseline exists. `comment-census` is the installed CLI entry point
(`cli-manifest.json`); `repo-doctor apply --write` writes the baseline if absent and
installs the hook.

## 2. Diff gate (agents editing now)

`guard-hooks check-comments` already gates added comment lines in diffs in this
repo family, with the `no-code-comments` keep-list. This is the ratchet for
agent-authored diffs specifically; the census covers the whole tree.

## 3. Ecosystem lint (where the stack has one)

Prefer the stack's native mechanism over a new bespoke rule:

- **JS/TS:** a local ESLint rule reporting `Program` comment tokens outside an
  allowlist regex (license headers, directives). Keep it in-repo and tiny:
  iterate `context.sourceCode.getAllComments()` and report each whose value does
  not match the allowlist. Baseline via `--report-unused-disable-directives`
  discipline is not a substitute — the census baseline carries legacy debt.
- **Python:** no native ban-comments rule exists in ruff/pycodestyle; use the
  census gate in pre-commit (`comment_census.py gate src --baseline ...`) plus
  `guard-hooks check-comments` for diffs.
- **Rust/Go/etc.:** same shape — census in CI, diff gate for agents. Do not invent
  a per-language linter where the census already ratchets; add one only when a
  language's tooling makes it a one-line config.

## Encoding a constraint (instead of commenting it)

Cheapest first: **type** (make the banned state unrepresentable) → **test** (pin
the behavior) → **runtime check** (assert/guard at the boundary) → **lint/CI rule**
(fail the build). The encoding proposal is part of the reviewer's report; the
operator approves; encode lands before the comment dies.
