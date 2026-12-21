# kem-no-comments

Strip code comments before review, the way Matt Pocock's sort-and-ban prompt and
Lauren Tan's pstack `/no-comments` prescribe — with a fresh, read-only comment
reviewer instead of the author, root-cause fixes instead of polished prose,
constraints encoded as types/tests/lint, and a census-baseline ratchet so comments
don't come back.

- **Skill:** [SKILL.md](SKILL.md) — scope, categorise (tautology / excuse / stale /
  decision record), fresh-judge disposition, category actions, ratchet, report.
- **Ratchet script:** [scripts/comment_census.py](scripts/comment_census.py) —
  deterministic comment-line census with a baseline gate (count only goes down).
  Installed as the `comment-census` CLI and run by the scoped pre-commit hook
  and CI whenever `.kem-no-comments-baseline.json` exists.
- **References:** [Matt's verbatim prompt](references/matt-prompt.md) ·
  [Lauren Tan pstack pattern + reviewer brief](references/lauren-pstack.md) ·
  [lint ratchet options](references/lint-ratchet.md).
- **Principle:** `no-code-comments` (kem-mode). Vault provenance: reels
  `Dgz-LxpIbaK` (sort/enforce/ratchet) and `DgVK_JVtzDU` (pstack) in creator-vault.
