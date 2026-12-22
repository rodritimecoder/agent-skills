# Verification Gotchas & Diagnostics (`references/gotchas.md`)

Common edge cases, pitfalls, and failure modes when running or configuring the verification gate.

---

### Environment & Setup
- **`doctor` first, and read it**: `hands`/`eyes` need a live CDP target on `:9222` (`python3 multimodal/agent-browser/scripts/cdp_browser.py start`), `pixels` needs ffmpeg, and `states` needs a Storybook answering `/index.json`. A missing dependency exits `3`, which is an environment gap, not a test failure.
- **Observations start when the gate attaches**: CDP sessions record events during and after attachment. Start the gate before triggering the journey.
- **Auth flows are yours**: The gate does not perform login credentials entry for you; configure storage state, pre-seed test sessions, or use token URLs.
- **Sentry silence is not proof**: With no `SENTRY_AUTH_TOKEN`, the `errors` layer reports `status: "unconfigured"`, never `pass` — and `run` surfaces `unconfigured` in `verify.json` and marks `gate: "partial"`. Absence of reports is not absence of failures.
- **Loopback-only by default**: `eyes`, `states`, `run`, and `http` refuse non-loopback URLs unless `--allow-remote` is passed, preventing generated tests from driving live production accounts.

### Geometry & Viewports
- **One viewport per answer**: `390x844` is the standard mobile viewport. Testing on desktop proves nothing about mobile. Without `<meta name="viewport">`, Chrome on mobile lays out at 980px and reports false passes while visual viewports are cut off.
- **Touch is decided by the viewport, not the app**: width < 768 is mobile and the gate dispatches trusted touch events (`touchStart`, `touchEnd`); wider viewports dispatch mouse events. `Emulation.setTouchEmulationEnabled` is reset on every run, so a reused tab cannot carry touch state into the next desktop run.
- **Cut-off targets are caught before clicking**: The click is dispatched, but `viewport` in `problems` flags that the element center falls outside viewport bounds.
- **Occluded clicks**: Before clicking, the gate calls `elementFromPoint`. If a cookie banner, header, or loading overlay covers the button center, the finding is `occluded` and names the covering element.
- **Responsive shrink-to-fit vs overflow**: When content exceeds declared width, Chrome may expand the layout viewport and shrink-to-fit (`page needs 1150px but viewport is 390px ... read at 34% size`). A plain narrow window reports `horizontal_overflow`. Both are layout bugs; inspect `layout` in `verify.json`.

### Text & DOM
- **`innerText` vs Markup**: CSS `text-transform: uppercase` changes rendered characters. `expect.text` matches case-insensitively by default. Set `case_sensitive: true` only when casing is explicitly under test.
- **Canvas / WebGL apps**: Canvas elements lack DOM text nodes. Use `expect.eval` to assert internal state variables (`nodeCount`, store state), and let the pixel layer handle visual assertions.

### Journeys & Failures
- **Failures name the step**: a step that throws becomes `Dependency("step N (<action>): ...")`, and problems appended by that step get the same `step N (<action>): ` prefix. The action is the logged label (`click #pay`, `fill #email`, `press Enter`, `eval`, `wait 800ms`), so a red report points at one line of `pass.json`.
- **A journey failure is not a verdict**: `probe()` raises `Dependency` for a missing selector or bad viewport instead of writing a report; the CLI turns that into exit `3`. A run that never attached is not a failed app.

### Pixels & Baselines
- **Baselines are deliberate decisions**: `max_changed: 0.0` requires pixel-for-pixel identity (ideal for refactors/bug fixes). UI redesigns require newly committed baselines.
- **A human approves a new baseline**: the gate compares; it never auto-accepts a changed screenshot as the new baseline. Committing the diff is a review decision, not a retry. Auto-accept turns the pixel layer into a smoke test.
- **Tolerance absorbs anti-aliasing**: Default tolerance `8` handles subpixel font rendering differences across GPU rasterizers without triggering false positives.

### Scaffolding, Exam Lock & Control
- **`forge` is dry-run until `--apply`**: Without `--apply`, `forge` only prints findings. If questions remain unanswered, `--apply` exits `4` (partial gate) while still generating scaffolds.
- **`forge` never overwrites existing `SKILL.md`**: Hand modifications in target repos are preserved.
- **`forge` reads routes, not intentions**: It discovers route files and decorators; human engineers still formulate the assertions.
- **`--from-ref` fails closed**: Passing `--from-ref origin/main` reads `pass.json` strictly from git history and never falls back to the working tree.
- **`--runs N` flags flakes as failure**: Any run mix (`0 < passes < N`) turns `verdict` to `flaky` and exits `1`.
- **`control` requires exact single match & real assertion failure**: `--find` must appear exactly once in `--file`, and mutations that crash with exit `3` (`EXIT_DEPENDENCY`) fail `control` rather than faking a caught assertion.
- **A green `control` is not proof of everything**: It proves a single assertion fails when broken. Run `verify-app maintain .` and `verify-app replay` to keep coverage honest.
