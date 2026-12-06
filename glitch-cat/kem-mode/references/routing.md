# Routing by task shape

This is the L3 reference behind `/kem-mode`. Match the task shape, then load each principle you named:
`omnicli exec -c 'console.log(readResource("kem-mode", "principles/<slug>.md"))'` (OpenCode: `tools.omnicli.exec`).
For an alphabetical slug / apply-when lookup use `principles/INDEX.md`.
The `Then` column names principles to read alongside the primary in `Load first`.

| Task shape | Load first | Then |
| :--- | :--- | :--- |
| New agent feature / skill | `start-with-a-workflow`, `tag-every-step` | `a-gate-is-code-that-can-fail`, `decide-what-good-looks-like-first` |
| Routing, dispatch, or skill selection | `start-with-a-workflow`, `rules-in-code-not-context` | `a-gate-is-code-that-can-fail`, `these-are-just-software` |
| Agent framework or model API treated as special | `these-are-just-software`, `code-decides` | `rules-in-code-not-context`, `start-with-a-workflow` |
| Choosing tools, models, libraries, or dependencies | `foundations-over-shiny-objects` | `model-the-domain`, `start-low-step-up` |
| Bug that keeps coming back | `the-poison-sits-upstream`, `a-gate-is-code-that-can-fail` | `measure-then-claim` |
| Multi-phase build / APIV methodology | `fail-back-to-align`, `decide-what-good-looks-like-first` | `apiv-loop`, `hold-out-the-tests`; on failure re-align, never patch |
| Parallel / multi-agent work | `isolate-before-you-parallelise`, `start-with-a-workflow` | `contain-the-swarm` |
| Review or judge of someone else's work | `fresh-context-judges` | `hold-out-the-tests`, `check-the-judge-too` |
| A test or gate that has never failed | `mutate-the-test`, `a-gate-is-code-that-can-fail` | `measure-then-claim`, `hold-out-the-tests` |
| Memory / retrieval / RAG | `model-the-domain`, `context-poisoning` | `context-is-a-budget`, `never-let-a-summary-be-the-handoff` |
| Answering from notes or documents | `cite-what-you-claim` | `hold-out-the-tests`, `fresh-context-judges` |
| Performance or cost | `rules-in-code-not-context`, `measure-then-claim` | `start-low-step-up` |
| Iterative optimization / hill-climbing | `fix-the-measuring-not-the-results`, `decide-what-good-looks-like-first` | `give-it-hands-and-eyes`, `fresh-context-judges`; drive the loop with `apiv-loop`, score before you iterate |
| Long-running session losing state | `never-let-a-summary-be-the-handoff`, `rules-in-code-not-context` | `label-provenance` |
| "It's done" with no evidence | `give-it-hands-and-eyes`, `measure-then-claim` | `decide-what-good-looks-like-first`, `a-commit-must-say-how-it-was-verified` |
| Invariants or property tests | `state-the-invariant-first`, `decide-what-good-looks-like-first` | `mutate-the-test`, `hold-out-the-tests` |
| Rewrites and migrations | `the-old-system-is-the-oracle`, `hold-out-the-tests` | `measure-then-claim` |
| Adopting rules from repeated incidents | `a-miss-becomes-a-candidate-rule`, `a-gate-is-code-that-can-fail` | `rules-in-code-not-context`, `fresh-context-judges` |
| Unsure which way to go, reversible work | `prototype-the-decision` | `decide-what-good-looks-like-first` |
| Writing or reviewing code, or a `check-comments` failure | `no-code-comments` | `a-gate-is-code-that-can-fail`, `rules-in-code-not-context` |

Every principle above has at least one row. When no row fits, name the principle directly: the table is the default route, not a whitelist.
