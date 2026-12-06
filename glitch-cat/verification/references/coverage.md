# Claim Map (`references/coverage.md`)

Every capability claim this skill makes, mapped to a named test or to an explicit reason it is
not tested. `tests/test_coverage_map.py` fails when a row loses its proof, cites a test that does
not exist, or marks an `untested:` row as `pass`.

- `Proof` is exactly `test:<method_name>` (a method in `tests/test_verification.py`) or
  `untested:<reason>`.
- `Status` is exactly `pass` or `untested`. A `test:` row must be `pass`; an `untested:` row must
  be `untested`. A skipped or unconfigured check is never a pass.

| Claim | Layer | Proof | Status |
| :--- | :--- | :--- | :--- |
| A clean journey reaches the target and satisfies text + request expectations | hands | test:test_11_fixed_page_passes | pass |
| A target cut off by the declared viewport is caught before the click | hands | test:test_10_cut_off_button_is_caught | pass |
| A target covered at its centre is caught and the covering element is named | hands | test:test_18_covered_button_is_named | pass |
| A mobile viewport (width < 768) dispatches trusted touch events | hands | test:test_28_mobile_dispatch_is_touch | pass |
| A desktop viewport dispatches mouse after a mobile run, because touch emulation is reset every run | hands | test:test_28_mobile_dispatch_is_touch | pass |
| Journey `fill`, `press`, `eval`, and `wait` steps dispatch as documented | hands | untested:no fixture journey exercises fill, press, or eval; wait appears only incidentally in another journey | untested |
| A failed request (status >= 400) behind a healthy screen fails the eyes layer | eyes | test:test_12_failed_request_is_named | pass |
| `expect.text` is matched case-insensitively and `case_sensitive` still fails it | eyes | test:test_15_text_transform_is_matched_case_insensitively | pass |
| `expect.eval` passes and fails on its own expressions | eyes | test:test_17_eval_expectations | pass |
| Shrink-to-fit layout is named as a layout problem | eyes | test:test_16_shrink_to_fit_is_named | pass |
| Viewport strings parse into width, height, scale, and the mobile flag; an invalid one raises `Dependency` | eyes | test:test_05_viewport_parsing | pass |
| Console errors and uncaught exceptions fail the eyes layer | eyes | untested:no fixture test raises a console error or an uncaught exception | untested |
| Identical PNGs pass with zero changed pixels | pixels | test:test_01_identical_pngs_pass | pass |
| Changed pixels fail with a bounding box and a diff image | pixels | test:test_02_changed_pixels_fail_with_box | pass |
| Tolerance absorbs anti-aliasing and a tighter tolerance fails | pixels | test:test_03_tolerance_absorbs_antialiasing | pass |
| A size change between baseline and after is a failure, not a crash | pixels | test:test_04_size_change_is_a_failure_not_a_crash | pass |
| The full gate compares the run screenshot against the baseline in `pass.json` | pixels | test:test_14_full_gate_pass_and_fail | pass |
| A new or changed baseline is approved by a human; the gate never auto-accepts one | pixels | untested:no automated human-approval provenance | untested |
| The Storybook walker isolates the one broken story | states | test:test_13_storybook_walker_isolates_the_broken_story | pass |
| Storybook states run inside the full gate and a clean walk passes | states | test:test_14_full_gate_pass_and_fail | pass |
| Sentry with no token reports `unconfigured`, never `pass` | errors | test:test_30_unconfigured_layers_are_not_a_pass | pass |
| Sentry queries unresolved issues and fails above `max_issues` | errors | untested:no SENTRY_AUTH_TOKEN configured — absence of reports is not absence of failures | untested |
| The five questions define `pass.json` and the skeleton starts with five unanswered | gate | test:test_06_five_questions_and_skeleton | pass |
| Unanswered questions leave the gate partial | gate | test:test_07_unanswered_gate_is_partial | pass |
| `doctor` reports all five layers with no app and no browser | gate | test:test_08_doctor_needs_no_app | pass |
| A run whose only layers are skipped or unconfigured is `unconfigured`, not pass | gate | test:test_30_unconfigured_layers_are_not_a_pass | pass |
| A mixed run keeps a skip visible in `verify.json` beside passing layers | gate | untested:no test asserts a passing layer alongside a skipped layer | untested |
| A journey failure names the 1-based step and action in the raised `Dependency` | gate | test:test_29_journey_failure_names_the_step | pass |
| A problem appended by a journey step carries the `step N (<action>): ` prefix | gate | test:test_29_journey_failure_names_the_step | pass |
| Exit codes map as documented: 0 pass, 1 fail, 2 usage, 3 dependency down, 4 unconfigured | gate | untested:only exits 0 and 4 are asserted directly; 1, 2, and 3 have no test | untested |
| `forge` reads the repo interview: surface, run command, harness, routes, open questions | forge | test:test_20_interview_reads_the_repo | pass |
| `forge` defaults to the portable `.agents/skills/` directory with no harness opt-in | forge | test:test_20b_defaults_to_the_portable_agents_directory | pass |
| Static `.html` pages become features and `404.html` is skipped | forge | test:test_20c_static_html_pages_become_features | pass |
| `forge --apply` writes a six-heading skill, the feature contract, an executable shim, and a pass skeleton | forge | test:test_21_apply_writes_a_six_heading_skill_and_a_feature_contract | pass |
| An empty repo names every open question and exits 4 instead of guessing | forge | test:test_22_empty_repo_names_every_open_question | pass |
| Regenerating never overwrites a hand-edited `SKILL.md` | forge | test:test_23_apply_is_idempotent_for_an_existing_skill | pass |
| Adoption adds the `## Verification` line exactly once | forge | test:test_23b_adoption_line_lands_once_in_the_instruction_file | pass |
| Adoption extends an existing `## Verification` section instead of duplicating it | forge | test:test_23c_adoption_extends_an_existing_verification_section | pass |
| `control` passes only when the gate is seen red and the restore is byte-identical | control | test:test_24_control_passes_when_red_is_seen_and_restore_is_exact | pass |
| `control` fails when the gate stays green on a broken feature | control | test:test_25_control_fails_when_the_gate_stays_green | pass |
| `control` fails when the gate never goes green again after the restore | control | test:test_26_control_fails_when_green_never_returns | pass |
| `control` refuses ambiguous finds, credential files, and paths outside the repo | control | test:test_27_control_refuses_ambiguous_protected_and_outside_targets | pass |
