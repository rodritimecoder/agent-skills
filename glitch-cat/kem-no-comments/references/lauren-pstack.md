# Lauren Tan (pstack) — the fresh-judge loop this skill adapts

Adapted from Lauren Tan's pstack plugin in `cursor/plugins`:
`/no-comments` skill (`pstack/skills/no-comments/SKILL.md`) and the `comment-sicko`
read-only reviewer agent (`pstack/agents/comment-sicko.md`). MIT License,
© 2026 Lauren Tan — permission is given to use, copy, modify and merge, provided
the copyright notice and this permission notice are included in all copies or
substantial portions. Full license text: https://github.com/cursor/plugins/blob/main/pstack/LICENSE

## The pattern (summary, in our words)

- **Fresh eyes or it doesn't count.** A read-only reviewer who never wrote the code
  judges the comments; its report is dispositioned by the lead, who rejects scope
  escapes, code edits from the reviewer, and unproven keeps.
- **Keep-list is the only leash:** legal/license headers; behavior forced by an
  external dependency/platform/protocol you cannot reshape; lint suppressions only
  when the rule is faulty/pedantic/style-only; doc comments defining a public API
  contract; issue/RFC links explaining a constraint code cannot express. Doubt → dies.
- **Our-code surprises are `MUST KILL`s.** A comment explaining odd behavior in code
  you own flags the exact symbol for rename/extract/type/rearchitecture — fix the
  code so prose is unnecessary; never polish the comment into a shorter alibi.
- **Suppressions are comments.** `eslint-disable`, `@ts-ignore` and kin: look up the
  rule; correctness/safety suppressions die with the symbol they hide.
- **Constraint comments get encoded, then deleted.** "Do not remove", "talk to X
  before changing" → offer the cheapest type/runtime check/test/CI lint, encode on
  approval, then delete. Unapproved → delete and report the constraint open.
- **Scope default:** the caller's files/diff, else diff vs base branch (`main`)
  including the working tree. Report covers deletions, restorations, reruns,
  fixes, encoding offers/encodings, and open work.

## Reviewer brief (spawn with this, fresh context, read every word literally)

> You are a read-only comment reviewer. You did not write this code and must not
> edit anything. Review every comment in the scope (files/diff passed to you).
> Categorise each: tautology, excuse, stale, decision record, or keep-list exception
> (license header, tool directive, public-API doc contract, external-forced behavior,
> constraint link). For every non-keep, name the exact file:line and the action:
> delete, delete + issue (excuse), move to ADR (decision record), or MUST KILL the
> symbol (our-code surprise — name the rename/extract/type that makes prose unneeded).
> Constraint comments ("do not remove", "talk to X first") get an encoding proposal
> (type/test/runtime/lint) instead of a verdict. Report only: counts by category,
> per-comment lines, skips with reasons. Invent nothing; touch no code.
