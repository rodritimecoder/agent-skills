# Matt Pocock — sort every code comment, then ban comments

Source: Matt Pocock (@mattpocockuk), "Prompt of the day", X, 2026-11-20 —
https://x.com/mattpocockuk/status/2123798388227403983 ("I'm sold - comments considered harmful").
Verbatim prompt; replace `<my codebase | this section of the code>` with your target.

```text
Take a look at every code comment in <my codebase | this section of the code>.

Categorise each comment as:

- Tautology: simply repeats what is already visible from the code
- Excuse: many comments allow the agent to get away with a hacky implementation, which then gets propagated through the code
- Stale: references code or implementation information that is no longer relevant
- Decision Record: documents an important, non-obvious decision about the code

For each comment, take this action:

- Tautology/Stale: delete the comment
- Excuse: delete the comment and file an issue to fix the hacky implementation
- Decision Record: move it into an ADR

Once this is done:

- Create a lint rule banning comments for <my codebase | this section of the code>
- Take a ratchet approach, assuming not all comments will be deleted this PR
- Create a /delete-comment skill in this repository so we can repeat this process later
- Estimate for me how many lines of code we'll shed by deleting all comments
```

This skill is that repeatable `/delete-comment` skill, generalised: Matt's four
categories and actions, driven by a fresh reviewer instead of the author, with the
ratchet made executable (`scripts/comment_census.py` baseline + lint rule).
Modelled actions: an excuse is deleted and logged as a work item (report list by
default, file issues only when the caller opts in); a decision record moves to an
ADR (`docs/adr/` in the target repo) and the comment is deleted — a one-line
pointer back is allowed only when the workaround breaks without it, said in the
report, never as a default pattern. Default scope is the caller's files or diff,
otherwise the current diff against the base branch (`main`) including the working
tree; a whole-codebase pass names the tree explicitly.
