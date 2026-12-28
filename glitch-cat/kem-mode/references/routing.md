# Routing by task shape

This is the L3 reference behind `/kem-mode`. Match the task shape, then load each principle you named:
`read ~/src/my-agent-skills/glitch-cat/kem-mode/principles/<slug>.md` with the native read tool.
For an alphabetical slug / apply-when lookup use `principles/INDEX.md`.
The `Then` column names principles to read alongside the primary in `Load first`.

| Task shape | Load first | Then |
| :--- | :--- | :--- |
| New agent feature / skill | `start-with-a-workflow`, `tag-every-step` | `gates-can-fail`, `define-done-first` |
| Routing, dispatch, or skill selection | `start-with-a-workflow`, `rules-in-code-not-context` | `gates-can-fail`, `these-are-just-software` |
| Agent framework or model API treated as special | `these-are-just-software`, `code-decides` | `rules-in-code-not-context`, `start-with-a-workflow` |
| Choosing tools, models, libraries, or dependencies | `foundations-over-shiny-objects` | `model-the-domain`, `start-low-step-up` |
| Bug that keeps coming back | `the-poison-sits-upstream`, `gates-can-fail` | `measure-then-claim` |
| Agent run failed, slow, costly, or opaque | `observability-trace`, `the-poison-sits-upstream` | `measure-then-claim` |
| Multi-phase build / APIV methodology | `fail-back-to-align`, `define-done-first` | `kem-apiv-loop`, `hold-out-the-tests`; on failure re-align, never patch |
| Parallel / multi-agent work | `isolate-before-fan-out`, `start-with-a-workflow` | `contain-the-swarm`, `swarm-when-it-splits` |
| Review or judge of someone else's work | `fresh-context-judges` | `hold-out-the-tests`, `check-the-judge` |
| A test or gate that has never failed | `mutate-the-test`, `gates-can-fail` | `measure-then-claim`, `hold-out-the-tests` |
| Memory / retrieval / RAG | `model-the-domain`, `context-poisoning` | `context-is-a-budget`, `pass-state-not-summary` |
| Answering from notes or documents | `cite-what-you-claim` | `hold-out-the-tests`, `fresh-context-judges` |
| Performance or cost | `rules-in-code-not-context`, `measure-then-claim` | `start-low-step-up` |
| Performance optimization / bottleneck audit | `measure-rank-split-improve`, `observability-trace` | `fix-the-measuring-not-the-results`, `swarm-when-it-splits`, `measure-then-claim`, `kem-mrsi-loop` |
| Iterative optimization / hill-climbing | `fix-the-measuring-not-the-results`, `define-done-first` | `give-it-hands-and-eyes`, `fresh-context-judges`; score before you iterate |
| Long-running session losing state | `pass-state-not-summary`, `rules-in-code-not-context` | `label-provenance` |
| "It's done" with no evidence | `give-it-hands-and-eyes`, `measure-then-claim` | `define-done-first`, `verified-commit` |
| Invariants or property tests | `state-the-invariant-first`, `define-done-first` | `mutate-the-test`, `hold-out-the-tests` |
| Rewrites and migrations | `the-old-system-is-the-oracle`, `hold-out-the-tests` | `measure-then-claim` |
| Adopting rules from repeated incidents | `earn-the-rule`, `gates-can-fail` | `rules-in-code-not-context`, `fresh-context-judges` |
| Unsure which way to go, reversible work | `prototype-the-decision` | `define-done-first` |
| Writing or reviewing code, or a `check-comments` failure | `no-code-comments` | `gates-can-fail`, `rules-in-code-not-context` |
| A check came back red and a builder calls it old | `red-is-red` | `gates-can-fail`, `verified-commit` |
| Parallel agents with overlapping files | `one-lens-per-agent` | `isolate-before-fan-out`, `contain-the-swarm` |
| Claiming a multi-agent system beats one model call | `always-run-the-control` | `measure-then-claim`, `start-low-step-up` |
| Reaching for a subagent for a tiny job | `no-subagent-for-tiny-jobs` | `code-decides`, `context-is-a-budget` |
| Maintaining folders/notes memory without graph bloat | `native-memory-maintenance` | `context-is-a-budget`, `model-the-domain`, `foundations-over-shiny-objects` |
| Starting work before intent is restated and agreed | `align-before-planning` | `define-done-first`, `fail-back-to-align`, `pass-state-not-summary` |
| Building a custom screen over a headless agent engine | `screen-is-the-harness` | `give-it-hands-and-eyes`, `rules-in-code-not-context`, `guard-hooks` |
| Designing visuals, motion, or creative UI | `references-over-words` | `give-it-hands-and-eyes`, `fix-the-measuring-not-the-results` |
| Pushing past cautious 10% tweaks on a measurable target | `delusional-prompting` | `define-done-first`, `measure-then-claim`, `fix-the-measuring-not-the-results` |

Every principle above has at least one row. When no row fits, name the principle directly: the table is the default route, not a whitelist.
