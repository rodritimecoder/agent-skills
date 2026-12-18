---
name: kem-no-comments
description: >
  Strip code comments before review. Spawn a fresh read-only comment reviewer (Comment Sicko
  pattern) who never wrote the code, categorise every comment (tautology / excuse / stale /
  decision record), fix root causes, encode claimed constraints as types/tests/lint, move
  decision records to ADRs, file excuses as issues, and ratchet with a lint rule plus a
  comment census baseline. Use when asked to remove comments, run a comment cleanup, stop
  comments coming back, or before review on code an agent wrote. Principle: no-code-comments.
---

# No Comments (`kem-no-comments`)

Spawn a fresh comment reviewer. Act on accepted findings. The author never judges their
own comments — a comment's writer will defend it, and the next agent will copy it.

Sources: Matt Pocock's sort-and-ban prompt ([references/matt-prompt.md](references/matt-prompt.md)),
Lauren Tan's pstack `/no-comments` + Comment Sicko ([references/lauren-pstack.md](references/lauren-pstack.md)),
Kem reel `Dgz-LxpIbaK` (sort → enforce → ratchet) in the creator vault. Principle:
`no-code-comments` in kem-mode.

## Step map (D/P/H)

- [D] Census, ratchet baseline, and diff gate — `scripts/comment_census.py` plus guard-hooks `check-comments`
- [P] Fresh reviewer categorises; lead dispositions; root-cause fixes
- [H] Constraint encodings (type/test/lint instead of a comment) need approval

## Scope

Use the caller's files or diff. Otherwise the current diff against the base branch
(default `main`), including the working tree. For a whole-codebase pass, name the
tree explicitly — that is Matt's prompt shape, and it is a bigger, deliberate job.

## Procedure

1. **Census first.** `python3 scripts/comment_census.py census <scope>` — record the
   count before touching anything. No baseline yet? The after-count becomes it (step 8).
2. **Spawn the reviewer.** Fresh-context read-only subagent that never wrote the code
   (the Comment Sicko pattern — brief in [references/lauren-pstack.md](references/lauren-pstack.md)).
   Pass scope only; do not restate its rules or your preferences. It reports, never edits.
   Its only keeps: legal/license headers, tool directives (`# noqa`, `eslint-disable`
   for style-only rules, type directives), doc comments defining a public API contract,
   behavior forced by an external dependency you cannot change, and links that explain
   a constraint code cannot express. When unsure a keep applies, the comment dies.
3. **Disposition the report.** Reject scope escapes, code edits from the reviewer,
   and keeps without proof the thing is unchangeable. Our-code surprises are not keeps:
   a comment explaining weird behavior in *our* code flags the exact symbol `MUST KILL`
   for rename/extract/type — the fix is in the code, never a polished comment.
4. **Fix root causes, smallest first.** Trivial accepted flags directly (delete dead
   path, drop parameter, use the real API). Shape-changing fixes get one design pass
   for the accepted set, then implement. Never bolt on symptom guards.
5. **Encode constraints before deleting them.** A comment saying "do not remove" /
   "talk to X before changing" is a claimed constraint: offer the cheapest type,
   runtime check, test, or lint rule that enforces it. Encode first, delete second.
   Needs operator approval ([H] above); if declined, delete and report it open.
6. **Apply Matt's actions by category** ([references/matt-prompt.md](references/matt-prompt.md)):
   - Tautology / Stale → delete.
   - Excuse → delete + log the hack as an issue to fix properly (report list by
     default; file actual issues only when the caller opts in).
   - Decision Record → move to an ADR (`docs/adr/` in the target repo), delete the
     comment. One-line pointer back is allowed only when the workaround breaks without
     it — say so in the report; that's a judgement call, not a pattern.
7. **Verify.** Re-run the reviewer on the result if any keep was restored or any
   disposition was contested; run the repo's tests; run `guard-hooks check-comments`
   on the diff. A comment cleanup that breaks behavior was a deletion the evidence
   didn't support — restore from git, re-categorise, report the miss.
8. **Ratchet so they don't come back.** Install the cheapest enforceable rule for the
   stack ([references/lint-ratchet.md](references/lint-ratchet.md)) and write the census
   baseline: `comment_census.py gate <scope> --baseline .kem-no-comments-baseline.json --write-baseline`.
   The count only goes down from here; the gate fails if it grows.
9. **Report.** Deletions by category, restored comments (with exception proof),
   reruns, root-cause fixes, encodings offered/applied, excuses filed or listed,
   ADRs created, lines of code shed (Matt's estimate step), baseline count, open work.

## Boundaries

- The reviewer is read-only and the lead is the only editor — same shape as APiV.
- Never rephrase a bad comment into a plausible one. Delete, encode, ADR, or keep
  with proof. A shorter alibi is still a lie with better PR.
- Suppressions that catch real bugs (`eslint-disable` on a correctness rule,
  `# noqa` hiding a real error) are comments too: kill the suppression, fix or
  `MUST KILL` the symbol.
- Whole-codebase passes are ratchet-shaped by design: clean what this pass can,
  baseline the rest, let the count only fall.
