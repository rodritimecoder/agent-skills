---
name: verification

description: >
  Verification Stack runner and repo harness generator: prove changes like a user instead of
  marking your own work. Runs web CDP hands-and-eyes (trusted touch/mouse/keyboard, ARIA roles &
  snapshots, console/network capture), pixel diff, Storybook state crawl, Sentry errors, CLI &
  HTTP surfaces, immutable `--from-ref` passes, `--runs N` flake checks, differential old-vs-new
  oracles (`diff`), mutation self-tests (`control`), diff-fired checks (`affected`), past-incident
  replay (`replay`), 8-stage lifecycle audits (`audit`), and repo-local `verify-<app>` lifecycle
  (`forge` + `maintain`). Complements `agent-browser` (agent-facing browser protocol/policy;
  `playwright` is its CDP transport actuator), `apiv-loop` (workflow),
  and `guard-hooks` (commit stamp & exam locks).

metadata:
  bins: verify-app
compatibility: "Python 3.10+ stdlib only. Chromium CDP on :9222 (transport: `playwright-rs daemon start` — the `playwright` actuator under the `agent-browser` protocol) for web hands/eyes/states, `ffmpeg` for pixel diff, `git` for `--from-ref`/`affected`, optional Storybook & `SENTRY_AUTH_TOKEN`."
allowed-tools: "Bash(verify-app:*) Bash(python3:*) Bash(playwright-rs:*) Bash(ffmpeg:*) Read Write"
---

# Verification Stack (`verification`)

**"Verification isn't a single step — it's a stack, and you never let the agent mark its own work."**

Sources: [`DfAIPrAtteM`](https://www.instagram.com/reel/DfAIPrAtteM/) · [`DfCsHxbtV3J`](https://www.instagram.com/reel/DfCsHxbtV3J/) · [`DfSJyHpNyBe`](https://www.instagram.com/reel/DfSJyHpNyBe/) · [`DgVK_JVtzDU`](https://www.instagram.com/reel/DgVK_JVtzDU/) · [`DgXrTEBAGWv`](https://www.instagram.com/reel/DgXrTEBAGWv/) · [`DgkilgfATtA`](https://www.instagram.com/reel/DgkilgfATtA/).

## Step map (D/P/H)

- [D] Doctor, run, diff, control — `scripts/verify.py`
- [P] Define hands/eyes journey, pass, expectations
- [P] Judge failures, flake, partial layers from evidence
- [H] Accept partial/unconfigured — never call it pass

---

## Available scripts

- `scripts/verify.py` (`verify-app`) — Verification Stack CLI entrypoint.
- `modules/` — `verify_common.py`, `cdp_lite.py`, `surface_web.py`, `surface_cli.py`, `pixels.py`, `observability.py`, `differential.py`, `stack_ops.py`, `verify_forge.py`, `verify_control.py`.

## 📚 Late-Binding References

| Topic | Reference | Contents |
| :--- | :--- | :--- |
| **Architecture** | [references/architecture.md](references/architecture.md) | Trust ladder, 8-stage stack, non-loopback guard, CDP & ARIA substrate |
| **Pass Contract** | [references/pass-schema.md](references/pass-schema.md) | Web (`hands`/`eyes`/`pixels`/`states`/`errors`), CLI, and HTTP schemas + `verify.json` |
| **Stack Commands** | [references/stack-commands.md](references/stack-commands.md) | `diff` oracle, `--from-ref`, `--runs`, `affected`, `replay`, `audit`, `maintain` |
| **Forge & Control** | [references/forge.md](references/forge.md) | Multi-surface `forge`, `maintain`, `--adopt`, strict `control` |
| **Gotchas** | [references/gotchas.md](references/gotchas.md) | Viewports, occluded clicks, ordered CLI flags, Sentry silence, exam locking |
| **Claim Map** | [references/coverage.md](references/coverage.md) | Every capability mapped to a test in `tests/` (`test_coverage_map.py`) |

---

## 🧱 The Stack & Subcommands

| Stage | Subcommand | What it catches |
| :--- | :--- | :--- |
| **Doctor** | `verify-app doctor --json` | Missing Chromium CDP (`:9222`), `ffmpeg`, Storybook, or `SENTRY_AUTH_TOKEN` |
| **Scaffold / Upkeep** | `verify-app forge . --apply --adopt` · `verify-app maintain .` | Guessed checks and rotting `verify-<app>` feature maps |
| **Hands & Eyes (Web)** | `verify-app eyes --url ...` · `verify-app run` | Cut-off/occluded buttons, failed XHR/fetch, console errors, horizontal overflow, ARIA drift |
| **CLI & HTTP** | `verify-app run --pass .verify/cli-pass.json` | Wrong exit codes, missing stdout/stderr/JSON fields, missing created files, bad HTTP payloads |
| **Pixels & States** | `verify-app pixels` · `verify-app states` | Subtle visual regressions (`ffmpeg`) and broken isolated Storybook states |
| **Live** | `verify-app errors --org ... --project ...` | Unresolved Sentry issues in production |
| **Exam Lock & Flake** | `verify-app run --from-ref origin/main --runs 3` | Builders weakening `.verify/pass.json` in their own diff, and non-deterministic flakes |
| **Mutation Control** | `verify-app control --file ... --find ... --replace ...` | Vacuous / false-green gates (`exit 1` required — `exit 3` runtime crash fails) |
| **Differential Oracle** | `verify-app diff --old-cmd ... --new-cmd ... --inputs ...` | Semantic drift during rewrites (`the-old-system-is-the-oracle`) |
| **Diff Selection & Recall** | `verify-app affected` · `verify-app replay --incidents ...` | Unmapped changed files and blind spots in past-incident detection |
| **Gap Audit** | `verify-app audit .` | Stages in the 8-stage lifecycle checked by *"nothing"* or *"the agent itself"*, plus the SDLC `align`/`plan`/`implement`/`verify` view (`sdlc` + `self_checked`) naming self-checked stages |

---

## 🛠️ Quick Commands

```bash
# 0. Check runtime layers
verify-app doctor --json

# 1. Audit which of the 8 lifecycle stages still lack an independent check
verify-app audit .

# 2. Prove a web journey (flags run in CLI order; ARIA roles & snapshots supported)
verify-app eyes --url http://127.0.0.1:3000/cart --viewport 390x844 \
  --fill "#email" "buyer@example.com" \
  --click "role=button[name='Place order']" \
  --expect-text "Order confirmed" \
  --expect-request "/api/checkout:200" \
  --aria-snapshot .verify/artifacts/cart.aria.txt \
  --screenshot .verify/artifacts/cart.png

# 3. Run the immutable exam from main across 3 runs to rule out flakes, and emit Verified-by trailer
verify-app run --pass .verify/pass.json --from-ref origin/main --runs 3

# 4. Differential oracle for a rewrite / migration
verify-app diff --old-cmd "python3 legacy.py" --new-cmd "./target/release/app" --inputs cases.json

# 5. Fault-injection control (must fail red with exit 1, restore byte-exact, pass green)
verify-app control --file src/app.js --find "Order confirmed" --replace "Order failed" --pass .verify/pass.json

# 6. Select passes matching changed files & verify historical incident recall
verify-app affected --repo .
verify-app replay --incidents .verify/incidents.json --min-recall 1.0
```

**Exit codes:** `0` pass · `1` gate/assertion fail · `2` usage · `3` dependency down · `4` unconfigured/partial.

---

## Boundary Map

| Concern | Owner |
| :--- | :--- |
| Executable verification (`run`, `diff`, `control`, `affected`, `replay`, `audit`, `forge`, `maintain`) | **this skill (`verify-app`)** |
| Agent browser protocol (atomic steps, host facts, policy) & interactive exploration | `agent-browser` (`agent-browser-step`) over the `playwright` CDP transport (`playwright-rs`); codegen/locator driver remains underneath in `playwright` |
| Enforcing `Verified-by:` commit stamps & blocking builder edits to `.verify/` / `REVIEW.md` | `guard-hooks` (`check-stamp`, `check-exam`) |
| Plan -> Clear -> 3-round repair cap -> commit loop | `apiv-loop` |
| Independent code review | fresh-context subagent review, findings in `REVIEW.md` |

---

## AGENTS.md Rule

```markdown
## Verify, don't claim
Before calling any change done, prove it with the Verification Stack:
verify-app run --pass .verify/pass.json --from-ref origin/main
- "Done" without a tool call is a claim. Exercise the real surface (`web`, `cli`, `http`) first.
- Never mark your own exam: run `--from-ref` against the base branch and stamp commits with the emitted `Verified-by:` trailer.
- A skipped or `unconfigured` layer leaves the gate `partial` — never report it as full pass.
- A check never seen failing (`verify-app control`) is decoration; a flaky check fails.
```
