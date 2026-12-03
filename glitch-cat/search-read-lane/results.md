# search-read-lane — PoC results

15 notes · 5 questions · 6.3 ms

Evidence-level scoring: an arm passes when the injected facts contain every required
fact and none of the forbidden (superseded / draft / out-of-window) ones.

| # | Question (as-of) | Gold | baseline | budget | gate | lane |
| :-- | :--- | :--- | :--- | :--- | :--- | :--- |
| q1 | A customer wants an £800 refund in March. Who signs it off? (2026-03-15) | Marcus Webb | **FAIL** · £250, Head of Support | **FAIL** · £250, Head of Support | **FAIL** · Sarah Chen is the Ops Manager | PASS · 3f/3files |
| q2 | A customer wants a £300 refund in March. Who approves it? (2026-03-15) | Customer Support | **FAIL** · £250, Head of Support | PASS · 3f/2files | PASS · 3f/3files | PASS · 2f/2files |
| q3 | A customer wants an £800 refund in November. Who signs it off? (2026-11-10) | Sarah Chen | **FAIL** · £250, £1,000 | **FAIL** · £250 | **FAIL** · Sarah Chen is the Ops Manager | PASS · 3f/3files |
| q4 | At what amount does a refund need Ops Manager sign-off? (2026-11-10) | £500 | **FAIL** · £250, £1,000 | **FAIL** · £250 | PASS · 3f/2files | PASS · 3f/3files |
| q5 | Who covers Sarah Chen's sign-offs, and for which dates? (2026-03-15) | Marcus Webb, 1–31 March | **FAIL** · £250 | **FAIL** · £250 | **FAIL** · 1–31 March | PASS · 3f/2files |

## Summary

| arm | pass | forbidden facts injected | files read (avg) | facts injected (avg) | chars (avg) |
| :-- | --: | --: | --: | --: | --: |
| `baseline` | 0/5 | 9 | 5.0 | 11.0 | 612 |
| `budget` | 1/5 | 5 | 2.2 | 3.0 | 163 |
| `gate` | 2/5 | 0 | 2.6 | 3.0 | 170 |
| `lane` | 5/5 | 0 | 2.6 | 2.8 | 137 |

## Lane trace

- **q1** — gated: refunds-policy-2024-superseded.md: status=superseded, refunds-policy-2026-draft.md: status=draft; hops: Ops Manager -> org-ops-manager.md, Sarah Chen -> ooo-march-sarah.md
- **q2** — gated: refunds-policy-2024-superseded.md: status=superseded, refunds-policy-2026-draft.md: status=draft; hops: Customer Support -> customer-ops-handbook.md
- **q3** — gated: refunds-policy-2024-superseded.md: status=superseded, refunds-policy-2026-draft.md: status=draft, ooo-march-sarah.md: expired 2026-03-31; hops: Ops Manager -> org-ops-manager.md, Sarah Chen -> team.md
- **q4** — gated: refunds-policy-2024-superseded.md: status=superseded, refunds-policy-2026-draft.md: status=draft, ooo-march-sarah.md: expired 2026-03-31; hops: Ops Manager -> org-ops-manager.md, Sarah Chen -> team.md
- **q5** — gated: refunds-policy-2024-superseded.md: status=superseded, refunds-policy-2026-draft.md: status=draft; hops: Sarah Chen -> ooo-march-sarah.md, Marcus Webb -> team.md
