# Routing by task shape

This is the L3 reference behind `/kem-mode`. Match the task shape, then load each principle you named:
`omnicli exec -c 'console.log(readResource("kem-mode", "principles/<slug>.md"))'` (OpenCode: `tools.omnicli.exec`).
For an alphabetical slug / apply-when lookup use `principles/INDEX.md`.
The `Then` column names principles to read alongside the primary in `Load first`.

| Task shape | Load first | Then |
| :--- | :--- | :--- |
| New agent feature / skill | `fix-the-harness-first`, `tag-every-step` | `a-gate-is-code-that-can-fail`, `decide-what-good-looks-like-first` |
| Routing, dispatch, or skill selection | `write-the-route-in-code`, `rules-in-code-not-context` | `a-gate-is-code-that-can-fail`, `these-are-just-software` |
| Agent framework or model API treated as special | `these-are-just-software`, `code-decides` | `move-jobs-to-code`, `fix-the-harness-first` |
| Choosing tools, models, libraries, or dependencies | `foundations-over-shiny-objects` | `model-the-domain`, `start-low-step-up` |
| Bug that keeps coming back | `the-poison-sits-upstream`, `never-let-a-model-overrule-code` | `measure-then-claim` |
| Multi-phase build / APIV methodology | `fail-back-to-align`, `decide-what-good-looks-like-first` | `apiv-loop`, `hold-out-the-tests`; on failure re-align, never patch |
| Parallel / multi-agent work | `isolate-before-you-parallelise`, `start-with-a-workflow` | `narrow-lens-owned-files`, `contain-the-swarm` |
| Review or judge of someone else's work | `fresh-context-judges`, `check-the-judge-too` | `hold-out-the-tests` |
| A test or gate that has never failed | `mutate-the-test`, `a-gate-is-code-that-can-fail` | `always-run-the-control`, `hold-out-the-tests` |
| Memory / retrieval / RAG | `model-the-domain`, `context-poisoning` | `context-is-a-budget`, `never-let-a-summary-be-the-handoff` |
| Answering from notes or documents | `cite-what-you-claim` | `hold-out-the-tests`, `fresh-context-judges` |
| Performance or cost | `move-jobs-to-code`, `always-run-the-control` | `measure-then-claim`, `dont-spawn-an-agent-for-a-tiny-job`, `start-low-step-up` |
| Iterative optimization / hill-climbing | `fix-the-measuring-not-the-results`, `decide-what-good-looks-like-first` | `give-it-hands-and-eyes`, `check-the-judge-too`; drive the loop with `apiv-loop`, score before you iterate |
| Long-running session losing state | `never-let-a-summary-be-the-handoff`, `rules-in-code-not-context` | `label-provenance` |
| "It's done" with no evidence | `give-it-hands-and-eyes`, `measure-then-claim` | `always-run-the-control`, `decide-what-good-looks-like-first`, `a-commit-must-say-how-it-was-verified` |
| Invariants or property tests | `state-the-invariant-first`, `decide-what-good-looks-like-first` | `mutate-the-test`, `hold-out-the-tests` |
| Rewrites and migrations | `the-old-system-is-the-oracle`, `hold-out-the-tests` | `measure-then-claim`, `always-run-the-control` |
| Adopting rules from repeated incidents | `a-miss-becomes-a-candidate-rule`, `a-gate-is-code-that-can-fail` | `rules-in-code-not-context`, `check-the-judge-too` |
| Unsure which way to go, reversible work | `prototype-the-decision` | `decide-what-good-looks-like-first` |

Every principle above has at least one row. When no row fits, name the principle directly: the table is the default route, not a whitelist.
