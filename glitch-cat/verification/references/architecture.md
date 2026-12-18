# Architecture — the verification gate

Source: Reel [`DfAIPrAtteM`](https://www.instagram.com/reel/DfAIPrAtteM/), 02:37.
Vault entry: `2026-10-27_verification_hands_and_eyes_DfAIPrAtteM`.

---

## 1. The trust ladder

The reel's claim is causal, not motivational:

```
   check the work ──► trust ──► longer jobs ──► more autonomy
        ▲                                            │
        └────────────── more work to check ◄──────────┘
```

> *"That's what moves you up the trust ladder so it can run on its own for longer and hand
> back verified work."* — [00:20]

Autonomy is spent against verification, the way CPU time is spent against a benchmark. An
agent that cannot check its own work forces a person into the loop at the end of every job,
which caps the job length at "the size a person will review". An agent that checks the way
a person checks returns verified work, and the review becomes a read instead of a hunt.

This is why verification belongs in the harness rather than in the prompt: the trust has to
survive the next session, the next model, and the next agent on the same repo.

---

## 2. Why "without tools" fails, mechanically

The reel's demo is a button cut off in mobile view. Two failure modes, both real:

1. **Intent is not the artifact.** Reading the source tells you the author's model of the
   layout. The rendered box depends on viewport, `box-sizing`, padding, the viewport meta
   tag, and the font. A model reviewing its own diff is checking intent against intent.
2. **The click never reaches the target.** A cut-off button is still in the DOM, still has a
   bounding box, and still answers `querySelector`. A DOM assertion passes; a person gets
   nothing. Only input dispatched at real coordinates, or a geometric check against the
   declared viewport, catches it.

The gate therefore dispatches trusted input through CDP `Input.dispatchMouseEvent` — or
`Input.dispatchTouchEvent` on a mobile viewport, because a tap is not a mouse click — and
checks the element's box against the declared viewport *before* the click lands. That
finding is `kind: "viewport"` and reads like this against the fixture:

```
#pay is cut off on this viewport: centre (470, 144) in 390x844, 230px hidden
```

No model involved. Geometry.

The same page can also fail the other way round: the element is exactly where it should be
and something else is painted over it. `elementFromPoint` at the target's centre answers
that before the click is dispatched, and the report names the covering element. A button
that is visible, sized, and inside the viewport can still be unreachable.

---

## 3. Layer contract

Each layer is `[D]` deterministic — no generative step, so a failure is attributable.

| Layer | Input | Observable | Fails when |
| :--- | :--- | :--- | :--- |
| `hands` | `api.url`, `journey[]`, `api.viewport` | trusted input log with per-step ms | element missing, zero-size, cut off, or covered by another element; journey step throws |
| `eyes` | same session | `Runtime.consoleAPICalled`, `Runtime.exceptionThrown`, `Log.entryAdded`, `Network.responseReceived`, `Network.loadingFailed`, `window.innerWidth` vs `document.scrollWidth` | any console/exception/log error, any response ≥ 400, any expectation unmet, layout wider than the declared viewport |
| `pixels` | baseline PNG + after PNG | changed count, ratio, bounding box, diff PNG | size changed, or ratio > `max_changed` |
| `states` | `<storybook>/index.json` | one render per story, per-story problems | any story mounts with an error |
| `errors` | Sentry API | unresolved issues in the window | count > `max_issues` |

`[H]` human turns are exactly two: approving a new baseline — committed deliberately, never
auto-accepted — and reading `verify.json` when a layer fails for a reason the report cannot name.

### Input and journey contract

The input path follows the viewport, because a mobile run whose click arrives as a mouse event
proves nothing about a person tapping glass:

- **Mobile** (`width < 768`, the mobile flag returned by `_parse_viewport`) — two
  `Input.dispatchTouchEvent` calls at the element centre: `touchStart`, then `touchEnd` with an
  empty `touchPoints`.
- **Desktop** — `Input.dispatchMouseEvent`: `mouseMoved`, `mousePressed`, `mouseReleased`.
- **Reset every run** — `Emulation.setTouchEmulationEnabled` is sent unconditionally: enabled with
  `maxTouchPoints: 1` for mobile, disabled otherwise. Without the disabled branch a reused tab
  carries touch state into the next desktop run and turns its mouse click into touch.

Journey failures name where they broke. Steps are numbered 1-based, and the label is the action as
it is logged (`click <sel>`, `fill <sel>`, `press <key>`, `eval`, `wait <n>ms`). A step that raises
becomes `Dependency("step N (<action>): ...")`. Problems appended by that step get the same
`step N (<action>): ` prefix, so the text points at one line of `pass.json`.

### Observation substrate

CDP events are collected on a hand-rolled WebSocket (`modules/cdp_lite.py`), not through a
JS shim, for one reason: **a shim only sees what happens after it is installed.** Console
output, uncaught exceptions and network failures that occur during the load — the ones that
matter — happen before any shim could run. Protocol events arrive from the first frame.

The client is stdlib-only: HTTP upgrade, masked frames, ping/pong, fragment
reassembly, request/response correlation, plus `Accessibility.getFullAXTree` and
`DOM.resolveNode` for ARIA role targeting (`role=<role>[name=<label>]`) and `--aria-snapshot`
dumps. Target URLs default to loopback (`localhost`, `127.0.0.1`, `::1`, `*.localhost`,
`file://`) unless `--allow-remote` is explicitly passed.

---

## 4. Evidence format

`run` writes `<artifacts>/verify.json` and prints one line:

```json
{
  "name": "cart-mobile",
  "url": "http://localhost:3000/cart",
  "viewport": "390x844",
  "verdict": "fail",
  "gate": "full",
  "exit": 1,
  "failed": ["hands", "eyes", "pixels"],
  "skipped": [],
  "unconfigured": ["errors"],
  "unanswered": [],
  "attestation": {
    "head_sha": "4c6a41d9",
    "dirty": false,
    "pass_sha256": "...",
    "trailer": null
  },
  "layers": {
    "hands": {"status": "fail", "steps": 1, "problems": [...]},
    "eyes": {"status": "fail", "detail": "2 request(s), 3 problem(s)", "problems": [...]},
    "pixels": {"status": "fail", "detail": "18943 px changed (5.7550%)", "box": {...}, "diff": "..."},
    "states": {"status": "pass", "detail": "1/1 states clean"},
    "errors": {"status": "unconfigured", "detail": "set SENTRY_AUTH_TOKEN..."}
  }
}
```

Rules the format enforces:

- **`verdict` never absorbs a skip or `unconfigured` layer.** A layer that did not run is
  `skip` or `unconfigured`, and `gate: "partial"` names it — an unconfigured Sentry check is
  never silently marked `full`.
- **`gate` is separate from `verdict`.** `full` means all questions were answered and no
  layer was skipped or unconfigured; `partial` lists the open ones. Both can be `pass`.
- **`failed` names the layers, not the symptoms.** The symptom is inside the layer report.
- **`exit` is in the file as well as the process.** A CI job that captures only the artifact
  still gets the verdict.
- **`attestation.trailer` binds the pass to git HEAD** when `verdict == "pass"`. Passing
  `--from-ref origin/main` reads `pass.json` from the base branch (`pass_source`).

---

## 5. Why a CLI and not a prompt

> *"It answers them and those answers become a skill with its own CLI, which is just a
> simple command your agent runs to check your app instead of making it up each time."*
> — [02:01]

A prose instruction ("check the UI after changes") is re-interpreted every session: which
URL, which viewport, which assertion, whether a warning counts. That drift is invisible
until a bug ships through a gate that had quietly loosened. `pass.json` freezes the answers;
`verify.py run` replays them; the exit code is the same question answered the same way.

The five questions are the schema, one per layer:

1. Which journey does a person actually perform, and on which viewport? → `api`, `journey`
2. What must be on screen at the end, in the exact words that prove it? → `expect.text`
3. What must be true behind the screen — which request, status, or record? → `expect.requests`
4. What did it look like before, and which pixels must not move? → `pixels`
5. Which real-user error already happened, and how do we see the next one first? → `errors`

The reel does not enumerate these five; they are derived from its five layers, and the
vault note marks them as derived rather than quoted.

---

## 6. Boundaries

- **`agent-browser`** (multimodal) — the agent-facing browser protocol/policy (atomic step
  loop, host-owned facts, URL/consent gates). This is the entry point agents should drive a
  browser through; the surfaces below are actuators behind it.
- **`playwright`** (multimodal) — the CDP transport actuator under `agent-browser`: locators,
  AI-mode refs, headed browser for a human, Playwright Codegen for recording a journey once.
  This skill consumes the same CDP endpoint and does not reimplement either layer.
- **`guard-hooks`** — deterministic refusals, `check-stamp` (`Verified-by:` commit gate), and `check-exam` (blocking builder edits to `.verify/` and `REVIEW.md`).
- **`apiv-loop`** — Align -> Plan -> Clear -> Run/Verify loop owning `PROTOTYPE THE DECISION`, `3 ROUNDS, THEN A PERSON`, and checkpoint execution.
- **`parallel-test-lane`** — parallelism and blast radius for test suites (`mutate.py` unit mutations). Orthogonal: it can run `verify-app run` per lane.

### SDLC self-check view in `audit`

`verify-app audit` also returns an `sdlc` view — `align`, `plan`, `implement`, `verify`, each
`{status, checked_by, evidence, fill_with}` — plus `self_checked`, the stable-ordered list of
stages whose `checked_by` is `self_only`. This view is additional: the original 8-stage
`covered`/`partial`/`gaps`/`exit` semantics are unchanged, and `sdlc` never feeds the exit code.

Detectors (deterministic heuristics, with limits):

- **`align`** — any `.apiv/*.md` with a `## Alignment` section whose Restatement line is filled
  (non-empty after stripping template `<...>` tokens and the placeholders
  `todo`/`tbd`/`none`/`n/a`/`...`) **and** whose plan text contains sign-off wording
  (`signed off|sign-off|signed by|approved by`, case-insensitive) reads
  `covered`/`human`; a filled Alignment without sign-off reads `partial`/`self_only`; no plan or
  unfilled Alignment reads `gap`/`nothing`. *Limit:* the sign-off check is wording, not
  provenance — it proves the words are present, not who wrote them.
- **`plan`** — any `.apiv/*.md` whose `## 7.` section (up to the next `##`) has a filled
  `Findings:` line (≥20 non-placeholder characters after `Findings:`, ignoring `>`-quoted
  template lines) reads `covered`/`separate_reviewer`; `.apiv` present without it, or
  `AGENTS.md`/`PLAN.md` evidence only, reads `partial`/`self_only`; nothing reads
  `gap`/`nothing`. *Limit:* a filled Findings line is a heuristic proxy for a separate review,
  not proof of one.
- **`implement`** — reuses the build stage's evidence: `covered`/`code` only with tests **and**
  mutation/property/control evidence (`has_adv`); tests without it read `partial`/`code`;
  no tests read `gap`/`nothing`.
- **`verify`** — `REVIEW.md` **and** `.verify/pass.json` read `covered`/`separate_reviewer`;
  `REVIEW.md` only or `.github/CODEOWNERS` only reads `partial`/`separate_reviewer` (mirroring
  the 8-stage review stage — CODEOWNERS names a separate reviewer, so it is graded separate
  even though assigning ownership is not itself a review); `pass.json` only reads
  `partial`/`self_only`; neither reads `gap`/`nothing`.

This is the observability/evaluation split: `audit` owns the evaluation judgement (*who checked
each stage*), while trace capture — timelines, tokens, cost — is owned by `kem-observe`
(local Langfuse). Use `kem-observe` for the trace source and this view for whether a stage was
checked by anyone other than its author; the audit does not read Langfuse.

---

## 7. Forge — the gate is constructed, not distributed

Reel `DfCsHxbtV3J` refuses the obvious sequel to this skill. The demand after the first reel
was for a downloadable gate; the reel answers *"there isn't one skill I can hand you because
verification only works when it's built for your own project."* So the portable artifact is
the **interview**, and the gate is built per repo.

The five questions become answers read from the codebase, not from the user:

| Question | Evidence `forge` accepts | If missing |
| :--- | :--- | :--- |
| **Surface** | framework markers, `bin`, `[[bin]]`, `android/`/`ios/`, server deps | `unknown` + open question |
| **Run** | `package.json` scripts (`dev`→`start`→`serve`), Makefile targets, `[project.scripts]`, compose, `manage.py` | open question |
| **Drive** | existing Playwright/Cypress config, `pytest`, `vitest` | proposal, marked *not installed* |
| **Observe** | route files, route decorators, command entry points | empty feature map + open question |
| **Isolate** | `.env.example`, compose file | open question about shared state |

The rule is the same as the runtime's: **a question that cannot be answered is a layer the
gate does not have, and it says so.** `forge` exits `4` with the gaps at the top of the
generated `SKILL.md`; it never fills them with a plausible guess.

The generated skill is deliberately thin and **harness-agnostic**. It is written to
`.agents/skills/verify-<app>/` by default — a path OpenCode discovers and any harness that
reads `SKILL.md` can follow — with `--harness opencode`/`--harness claude`/`--out` as
opt-ins. It carries the six headings from the artifact's section 2 (`Launch`, `Doctor`,
`Drive`, `Evidence`, `Cleanup`, `Helpers`), a feature map of `README.md` plus one page per
detected entry point (top 3–5), and a `scripts/verify` shim that `exec`s the global
`verify-app`, so the runtime has exactly one implementation and each repo carries only its
own answers.

The artifact's contract is followed literally where it is checkable:

| Artifact requirement | How the generator satisfies it |
| :--- | :--- |
| Launch reaches usable from an empty data dir, incl. migrations and seed; ready means usable, not just answering | `Launch` states the requirement and the detected command, and says the command was not executed |
| Doctor: process up, right build, port owned by us, auth valid | `Doctor` lists all four and requires the run's own port/data dir |
| Drive: existing harness first; stable handles over coordinates | `Drive` orders existing harnesses before generic recipes and names ARIA/prompt/route handles |
| Evidence: real user path, side effects, mocks only at a production boundary, dry-runs verified by observation | `Evidence` carries each standard verbatim in substance |
| Cleanup: never kill by name, never remove proof | `Cleanup` states both |
| Helpers: executable, invocation shown | `scripts/verify` is mode `0755` and every command is listed |
| Feature map: `README.md` + 3–5 pages, four H2 ending in `Gotchas` | Rendered exactly that way; seeded pages declare themselves unproven |
| Prove before hand-over: one mapped feature end to end, evidence survives cleanup | `Helpers` carries the run order, and the base-not-executed caveat is in `Launch` |

`--adopt` closes the loop where skill discovery does not exist: one line under
`## Verification` in `AGENTS.md`, idempotent and extended in place, so an agent that reads
the project's instruction file finds the gate even if its harness never learned about
skills. Nothing in the generated body names a harness, and nothing depends on Claude Code.

---

## 8. Control — the gate must be seen failing

> *"It breaks one feature on purpose to make sure it can catch it and then puts it back
> exactly as it was, because a check you've never seen fail doesn't prove anything."*
> — [01:21]

This is `measure-then-claim` applied to the verification skill itself. The mechanism is
three assertions in one command:

```
unique --find  →  mutate  →  gate must fail  →  restore bytes  →  gate must pass
                                   │                  │                 │
                              the red is the      SHA-256 must      the baseline is
                              whole point         match exactly     green again
```

Without the third step a "self-test" can leave the repo broken. Without the first, a find
string that appears twice mutates a code path the gate never touched, and the green result is
meaningless. Without the middle step the command is a smoke test that proves the gate runs,
not that it can fail — which is the failure mode the reel names.

`control` writes `verify.json`'s sibling, `control.json`, and exits `0` only when all three
hold. It refuses paths outside the repo, `.env*`, and key material, because a control run
that mutates a credential is a worse bug than the one it was testing for.

---

## 9. Verification of this skill

`tests/` (`test_verification.py`, `test_stack.py`, `test_coverage_map.py`), stdlib `unittest`:
Every capability claim in this skill is mapped to a named test or an explicit `untested:`
marker in [coverage.md](coverage.md). That table — not a hand-maintained list here — is the
source of truth, and the checker fails when a row loses its proof, cites a method that does
not exist, or marks an `untested:` row as `pass`.

Live tests skip — not fail — when nothing answers on `:9222`, because a stopped daemon is
not a broken gate.

Run it:

```bash
playwright-rs daemon start && playwright-rs open about:blank
python3 -m unittest discover -s glitch-cat/verification/tests -p 'test_*.py'
playwright-rs close && playwright-rs daemon stop
```
