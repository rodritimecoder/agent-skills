# Claim Map (`references/coverage.md`)

Every capability claim this skill makes, mapped to a named test or to an explicit reason it is
not tested. `tests/test_coverage_map.py` fails when a row loses its proof, cites a method that
does not exist, or marks an `untested:` row as `pass`.

- `Proof` is exactly `test:<method_name>` (a method in `tests/test_*.py`) or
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
| Journey `fill`, `press`, `eval`, and `wait` steps dispatch as documented | hands | test:test_19_fill_press_eval_wait_steps | pass |
| `verify-app eyes` executes journey flags in exact CLI order | hands | test:test_s07_eyes_cli_flags_preserve_order | pass |
| ARIA role targets drive actions and capture an ARIA snapshot | hands | test:test_s08_aria_role_click_and_snapshot | pass |
| A failed request (status >= 400) behind a healthy screen fails the eyes layer with HTTP status and URL | eyes | test:test_12_failed_request_is_named | pass |
| `expect.text` is matched case-insensitively and `case_sensitive` still fails it | eyes | test:test_15_text_transform_is_matched_case_insensitively | pass |
| `expect.eval` passes and fails on its own expressions | eyes | test:test_17_eval_expectations | pass |
| Shrink-to-fit layout is named as a layout problem | eyes | test:test_16_shrink_to_fit_is_named | pass |
| Viewport strings parse into width, height, scale, and the mobile flag; an invalid one raises `Dependency` | eyes | test:test_05_viewport_parsing | pass |
| Console errors and uncaught exceptions fail the eyes layer | eyes | test:test_19b_console_error_and_exception_caught | pass |
| Identical PNGs pass with zero changed pixels | pixels | test:test_01_identical_pngs_pass | pass |
| Changed pixels fail with a bounding box and a diff image | pixels | test:test_02_changed_pixels_fail_with_box | pass |
| Tolerance absorbs anti-aliasing and a tighter tolerance fails | pixels | test:test_03_tolerance_absorbs_antialiasing | pass |
| A size change between baseline and after is a failure, not a crash | pixels | test:test_04_size_change_is_a_failure_not_a_crash | pass |
| The full gate compares the run screenshot against the baseline in `pass.json` | pixels | test:test_14_full_gate_pass_and_fail | pass |
| A new or changed baseline is approved by a human; the gate never auto-accepts one | pixels | untested:no automated human-approval provenance | untested |
| The Storybook walker isolates the one broken story | states | test:test_13_storybook_walker_isolates_the_broken_story | pass |
| Storybook states run inside the full gate and a clean walk passes | states | test:test_14_full_gate_pass_and_fail | pass |
| Sentry with no token reports `unconfigured`, never `pass`, and marks `gate: partial` | errors | test:test_30b_unconfigured_sentry_marks_gate_partial | pass |
| Sentry queries unresolved issues and fails above `max_issues` | errors | test:test_31_sentry_threshold_pass_and_fail | pass |
| CLI surface runner checks exit code, stdout/stderr, JSON paths, and output files | cli | test:test_s01_cli_surface_pass_and_fail | pass |
| HTTP surface runner checks status and JSON response bodies | http | test:test_s02_http_surface_pass_and_fail | pass |
| Five questions define `pass.json` and the skeleton starts with five unanswered | gate | test:test_06_five_questions_and_skeleton | pass |
| Unanswered questions leave the gate partial | gate | test:test_07_unanswered_gate_is_partial | pass |
| `doctor` reports all five layers with no app and no browser | gate | test:test_08_doctor_needs_no_app | pass |
| `doctor` hands/eyes follow the CDP endpoint (live positive, down negative) | gate | test:test_08b_doctor_hands_and_eyes_follow_cdp | pass |
| A run whose only layers are skipped or unconfigured is `unconfigured`, not pass | gate | test:test_30_unconfigured_layers_are_not_a_pass | pass |
| A mixed run keeps a skip visible in `verify.json` beside passing layers | gate | test:test_32_mixed_pass_and_skip_visibility | pass |
| A journey failure names the 1-based step and action in the raised `Dependency` | gate | test:test_29_journey_failure_names_the_step | pass |
| A problem appended by a journey step carries the `step N (<action>): ` prefix | gate | test:test_29_journey_failure_names_the_step | pass |
| Exit codes map as documented: 0 pass, 1 fail, 2 usage, 3 dependency down, 4 unconfigured | gate | test:test_33_cli_exit_codes_1_2_3 | pass |
| Non-loopback URLs are refused unless `--allow-remote` is passed | gate | test:test_s03_remote_url_guard_refuses_until_allow_remote | pass |
| `forge` reads the repo interview: surface, run command, harness, routes, open questions | forge | test:test_20_interview_reads_the_repo | pass |
| `forge` defaults to the portable `.agents/skills/` directory with no harness opt-in | forge | test:test_20b_defaults_to_the_portable_agents_directory | pass |
| Static `.html` pages become features and `404.html` is skipped | forge | test:test_20c_static_html_pages_become_features | pass |
| `forge --apply` writes a six-heading skill, the feature contract, an executable shim, and a pass skeleton | forge | test:test_21_apply_writes_a_six_heading_skill_and_a_feature_contract | pass |
| Pure CLI repos do not emit a false Playwright open question and seed a `cli` pass | forge | test:test_s13_forge_cli_repo_omits_playwright_gap_and_seeds_cli_pass | pass |
| An empty repo names every open question and exits 4 instead of guessing | forge | test:test_22_empty_repo_names_every_open_question | pass |
| Regenerating never overwrites a hand-edited `SKILL.md` | forge | test:test_23_apply_is_idempotent_for_an_existing_skill | pass |
| Adoption adds the `## Verification` line exactly once | forge | test:test_23b_adoption_line_lands_once_in_the_instruction_file | pass |
| Adoption extends an existing `## Verification` section instead of duplicating it | forge | test:test_23c_adoption_extends_an_existing_verification_section | pass |
| `maintain` catches missing skills, heading/link drift, and unmapped new surfaces | forge | test:test_s14_maintain_detects_clean_and_drift | pass |
| `control` passes only when the gate is seen red and the restore is byte-identical | control | test:test_24_control_passes_when_red_is_seen_and_restore_is_exact | pass |
| `control` fails when the gate stays green on a broken feature | control | test:test_25_control_fails_when_the_gate_stays_green | pass |
| `control` fails when the gate never goes green again after the restore | control | test:test_26_control_fails_when_green_never_returns | pass |
| `control` refuses ambiguous finds, credential files, and paths outside the repo | control | test:test_27_control_refuses_ambiguous_protected_and_outside_targets | pass |
| `control` rejects exit-3 dependency crashes as red and supports `--reload` + `--cmd` | control | test:test_s15_control_rejects_exit3_crash_and_supports_reload_and_cmd | pass |
| `control` bypasses stale same-second same-size `.pyc` bytecode cache via isolated `PYTHONPYCACHEPREFIX` | control | test:test_s25_control_ignores_stale_same_size_pyc | pass |
| `--from-ref` reads immutable pass specs from git history and ignores working-tree edits | stack | test:test_s04_from_ref_reads_immutable_base | pass |
| `--runs N` flags inconsistent multi-run outcomes as `flaky` | stack | test:test_s05_runs_repeated_detects_flaky | pass |
| `run` emits a commit-bound `Verified-by:` trailer when passing | stack | test:test_s06_attestation_trailer_includes_git_sha | pass |
| `diff` runs old vs new commands, localizes JSON divergences, and enforces allowlists | stack | test:test_s09_diff_oracle_match_divergence_and_allowlist | pass |
| `affected` maps changed files to pass watch globs and feature source citations | stack | test:test_s10_affected_checks_maps_diff_to_passes_and_features | pass |
| `replay` measures past-incident recall against verification gates | stack | test:test_s11_replay_incidents_measures_recall | pass |
| `audit` inspects all 8 lifecycle stages and exits 4 on any checking gap | stack | test:test_s12_audit_stack_flags_gaps_and_passes_covered | pass |
| `audit` sdlc view on an empty repo reads gap/nothing for every stage and `self_checked` is empty | stack | test:test_s16_audit_sdlc_empty_repo_all_nothing | pass |
| `audit` sdlc view lists self-checked stages (`align`, `plan`) for a self-only `.apiv` plan | stack | test:test_s17_audit_sdlc_self_only_plan_is_self_checked | pass |
| `audit` sdlc align/plan read human/separate_reviewer on a signed plan with a filled §7 Findings line | stack | test:test_s18_audit_sdlc_signed_part7_plan_is_human_and_separate | pass |
| `audit` sdlc verify grades `pass.json` only as partial/self_only | stack | test:test_s19_audit_sdlc_pass_only_verify_is_self_only | pass |
| `audit` sdlc verify grades REVIEW.md-only and CODEOWNERS-only as partial/separate_reviewer | stack | test:test_s20_audit_sdlc_review_and_codeowners_only_verify_are_separate_partial | pass |
| `audit` sdlc implement grades tests without mutation/property evidence as partial/code | stack | test:test_s21_audit_sdlc_tests_without_adv_is_partial_code | pass |
| `audit` sdlc view leaves the 8-stage covered/gaps/exit semantics unchanged | stack | test:test_s22_audit_sdlc_full_fixture_preserves_top_level_semantics | pass |
| `check-commit` verifies fresh `schema: 1` `verify.json` `treeSha` against the git tree and rejects stale staged trees | stack | test:test_s23_check_commit_gate_fresh_and_stale | pass |
| `review-brief` emits a deterministic transcript-free review brief, `.diff` sidecar, and `review.json` schema | stack | test:test_s24_review_brief_writes_bounded_brief_and_diff | pass |
