# Provenance

Every principle in `principles/` is a distillation of something Kem actually said. This file
maps each one back to the reel, the timestamp, and the mined transcript it came from.

Method: vault entries under `/run/media/rodri/AI/creator-vault/kem_glitch/` were read in full
(transcript + notes + visuals), and the recurring doctrine was extracted per talk,
then merged across talks by frequency and by whether the point was load-bearing in his
argument. A principle survived if it appeared as a rule he states, not as an example he
passes through. Where the paraphrase and the quote disagree, the quote wins.

**Coverage note:** the principle set is derived from the entries mined through
**2026-11-17**, plus the post-2026-11-17 entries listed under `Talks mined` and the
`observability-trace` recurrences (`DgIQsbqNxdf`, `Dg5J76ytJ6S`). The remaining entries mined
since 2026-11-18 are not yet folded into the principles; the 2026-11-30 pstack reel contributed
the catalogue mechanism (recorded under "Mechanism provenance") and the principle
`no-code-comments`. The 2026-12-09 reel added a second verbatim quote to `tag-every-step`; no
new principle. `observability-trace` was minted 2026-12-13 from recurrence across `DgIQsbqNxdf`
(2026-11-24), `DguyuIaA-hN` (2026-12-09) and `Dg5J76ytJ6S` (2026-12-13), promoting the vault's
`candidate:observability-trace` with operator approval. `2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq`
minted `swarm-when-it-splits`. `2026-12-27_video_by_kem_glitch_DhdMSgPtvgn` minted
`measure-rank-split-improve`, promoting the vault's `candidate:measure-rank-split-improve` with
operator approval. On 2026-12-28, operator approval promoted five further vault candidates:
`native-memory-maintenance` (`DcI_-FStEqz`, `DezGALzNCuf`, `Dfr4vU4tkTO`),
`align-before-planning` (`DgAgLrRAbga`, `DgFpBfqtyqH`), `screen-is-the-harness`
(`DgaZAnMtWq5`, `Dg2kHl_Ntic`), `references-over-words` (`DfPlX30teKG`, `Dg2kHl_Ntic`), and
`delusional-prompting` (`DgpsiYcgOqp`).

**Transcript fidelity note:** reel ASR is rough (stutters, misheard words, dropped articles).
A quote is still verbatim, warts included: a transcription fault is resolved in `[brackets]` or in a
note beside the citation, never by editing the quoted words. A quote that changes the wording is a
defect even when the wording is obviously wrong, because the next reader cannot tell a repair from a
misreading — which is how a dozen principles in this library came to quote sentences Kem did not say
(repaired 2026-12-02). If a quote will not fit `notes-index cite`'s three-block window, split it with an
ellipsis and cite each fragment; do not shorten the words to fit.

## Principle → source

| Principle | Reel | Reel ID | Timestamp | Vault entry |
| :--- | :--- | :--- | :---: | :--- |
| `code-decides` | 5 Agents Writing the Same File | `DeZUVT1t5vQ` | 01:30 | `2026-10-12_5_agents_writing_same_file_worktree_DeZUVT1t5vQ` |
| `these-are-just-software` | Demystifying Orchestration | `DerYoQDt8nI` | 02:45 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `tag-every-step` | Eval Pipelines & Propagation Risk | `DeHK65INHqh` | 00:09 | `2026-10-05_eval_pipeline_and_propagation_risk_DeHK65INHqh` |
| `gates-can-fail` | 5 Agents Writing the Same File | `DeZUVT1t5vQ` | 01:18 | `2026-10-12_5_agents_writing_same_file_worktree_DeZUVT1t5vQ` |
| `rules-in-code-not-context` | Standard Technical English | `DclKZARteCP` | 01:56 | `2026-08-28_standard_technical_english_DclKZARteCP` |
| `isolate-before-fan-out` | Demystifying Orchestration | `DerYoQDt8nI` | 01:31 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `fresh-context-judges` | Agentic Engineering 7 Step Loop | `DehIT3lNgHC` | 01:24 | `2026-10-15_agentic_engineering_7_step_loop_DehIT3lNgHC` |
| `contain-the-swarm` | ASTRA Agent Swarm in the Lab | `DdEIFNNt07f` | 01:58 | `2026-09-09_astra_agent_swarm_in_the_lab_DdEIFNNt07f` |
| `start-with-a-workflow` | Demystifying Orchestration | `DerYoQDt8nI` | 01:54 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `context-is-a-budget` | Memory = Context Management | `DdME5hsNRju` | 01:31 | `2026-09-12_memory_context_management_sessions_DdME5hsNRju` |
| `pass-state-not-summary` | Autonomous State File Compaction | `DdyqnietB8C` | 01:39 | `2026-09-27_autonomous_state_file_compaction_DdyqnietB8C` |
| `context-poisoning` | Memory = Context Management | `DdME5hsNRju` | 01:12 | `2026-09-12_memory_context_management_sessions_DdME5hsNRju` |
| `the-poison-sits-upstream` | Eval Pipelines & Propagation Risk | `DeHK65INHqh` | 01:54 | `2026-10-05_eval_pipeline_and_propagation_risk_DeHK65INHqh` |
| `model-the-domain` | Graph Memory Rant & Fallacies | `DcTIPKyt7Am` | 00:59 | `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am` |
| `define-done-first` | Demystifying Orchestration | `DerYoQDt8nI` | 02:11 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `measure-then-claim` | Self-Calibrating Eval Router | `DdWLJa2tjq6` | 01:40 | `2026-09-16_self_calibrating_eval_router_and_shadow_verifier_DdWLJa2tjq6` |
| `label-provenance` | Claude Projects Beta Architecture | `DejvUBotWJD` | 01:06 | `2026-10-16_claude_projects_beta_architecture_DejvUBotWJD` |
| `foundations-over-shiny-objects` | Memory in AI (Kem's inaugural Instagram post, identified 2026-12-11) | `DaCtZ6FtkjI` | 03:57 | `2026-06-26_video_by_kem_glitch_DaCtZ6FtkjI` |
| `start-low-step-up` | Which Effort? Which Model? Routing via Tests | `De4PXaltWfP` | 00:39 | `2026-10-24_which_effort_which_model_routing_De4PXaltWfP` |
| `give-it-hands-and-eyes` | Verification: Hands and Eyes | `DfAIPrAtteM` | 00:49 | `2026-10-27_verification_hands_and_eyes_DfAIPrAtteM` |
| `cite-what-you-claim` | LLM Wikis vs Plain Claude Code | `DfFSZDvN6oV` | 01:59 | `2026-10-29_karpathy_llm_wikis_DfFSZDvN6oV` |
| `mutate-the-test` | Do You Even Mutate Tests Bro? | `DfSJyHpNyBe` | 01:55 | `2026-11-03_mutation_testing_for_ai_code_DfSJyHpNyBe` |
| `fix-the-measuring-not-the-results` | Hill-Climbing Loops: How to Set Them Up Properly | `DfUt_qCNo9c` | 02:23 | `2026-11-04_hill_climbing_loops_lets_begin_DfUt_qCNo9c` |
| `fail-back-to-align` | How I develop with AI (APIV) | `Dfhog8VtWDx` | 01:47 | `2026-11-09_how_i_develop_with_ai_and_when_i_look_for_somethin_Dfhog8VtWDx` |
| `the-old-system-is-the-oracle` | The Verification Stack | `DgXrTEBAGWv` | 01:24 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `verified-commit` | The Verification Stack | `DgXrTEBAGWv` | 01:43 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `earn-the-rule` | The Verification Stack | `DgXrTEBAGWv` | 02:02 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `prototype-the-decision` | The Verification Stack | `DgXrTEBAGWv` | 00:20 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `start-with-a-workflow` | 5 Agents Writing the Same File | `DeZUVT1t5vQ` | 00:12 | `2026-10-12_5_agents_writing_same_file_worktree_DeZUVT1t5vQ` |
| `gates-can-fail` | Software Factory Reaction | `DeuDOdTNhuu` | 00:37 | `2026-10-20_software_factory_reaction_to_zazencodes_DeuDOdTNhuu` |
| `start-with-a-workflow` | Software Factory Reaction | `DeuDOdTNhuu` | 01:44 | `2026-10-20_software_factory_reaction_to_zazencodes_DeuDOdTNhuu` |
| `fresh-context-judges` | Demystifying Orchestration | `DerYoQDt8nI` | 02:20 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `check-the-judge` | Demystifying Orchestration | `DerYoQDt8nI` | 02:20 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `state-the-invariant-first` | The Verification Stack | `DgXrTEBAGWv` | 01:00 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `define-done-first` | The Verification Stack | `DgXrTEBAGWv` | 01:00 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `hold-out-the-tests` | How I Develop With AI | `DemLMidtxxj` | 01:40 | `2026-10-17_how_i_develop_with_ai_high_level_DemLMidtxxj` |
| `no-code-comments` | Poteto's pstack: Prove It Works, Then Steer With Principle Skills | `DgVK_JVtzDU` | 01:53 | `2026-11-29_pstack_verification_and_principle_skills_DgVK_JVtzDU` |
| `red-is-red` | Software Factory Reaction | `DeuDOdTNhuu` | 01:27 | `2026-10-20_software_factory_reaction_to_zazencodes_DeuDOdTNhuu` |
| `one-lens-per-agent` | Army of Agents Working Like a Real Org | `DctOcUANi1k` | 01:17 | `2026-08-31_army_of_agents_real_org_DctOcUANi1k` |
| `always-run-the-control` | Demystifying Orchestration | `DerYoQDt8nI` | 02:28 | `2026-10-19_demystifying_orchestration_DerYoQDt8nI` |
| `code-decides` | Software Factory Reaction | `DeuDOdTNhuu` | 01:09 | `2026-10-20_software_factory_reaction_to_zazencodes_DeuDOdTNhuu` |
| `no-subagent-for-tiny-jobs` | Claude Projects Beta Architecture | `DejvUBotWJD` | 01:25 | `2026-10-16_claude_projects_beta_architecture_DejvUBotWJD` |
| `observability-trace` | Agent Observability: Traces, Debugging, and Evaluation | `DgIQsbqNxdf` | 00:00 | `2026-11-24_video_by_kem_glitch_DgIQsbqNxdf` |
| `swarm-when-it-splits` | Swarm the Planet | `DhNvRPGt7Aq` | 01:30 | `2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq` |
| `measure-rank-split-improve` | Performance Optimization: Measure, Rank, Split, Improve | `DhdMSgPtvgn` | 01:24 | `2026-12-27_video_by_kem_glitch_DhdMSgPtvgn` |
| `native-memory-maintenance` | Do You Need a Graph? | `DcI_-FStEqz` | 01:42 | `2026-08-17_do_you_need_a_graph_short_answer_prob_not_DcI_-FStEqz` |
| `native-memory-maintenance` | SQLite FTS Index for Native Memory Search | `DezGALzNCuf` | 00:44 | `2026-10-22_sqlite_fts_index_for_native_memory_search_DezGALzNCuf` |
| `native-memory-maintenance` | Tier List for My Reels | `Dfr4vU4tkTO` | 00:56 | `2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO` |
| `align-before-planning` | Heart to Heart About Alignment and Intent | `DgAgLrRAbga` | 00:18 | `2026-11-21_lets_have_a_heart_to_heart_about_alignment_and_int_DgAgLrRAbga` |
| `align-before-planning` | Simple Multi-Agent Orchestration | `DgFpBfqtyqH` | 00:00 | `2026-11-23_as_promised_here_is_the_explanation_on_how_to_do_t_DgFpBfqtyqH` |
| `screen-is-the-harness` | Design Your Own Screen for Claude Code | `DgaZAnMtWq5` | 00:00 | `2026-12-01_design_your_own_screen_for_claude_code_DgaZAnMtWq5` |
| `screen-is-the-harness` | Astra 6.3 Design Benchmarks | `Dg2kHl_Ntic` | 01:05 | `2026-12-12_video_by_kem_glitch_Dg2kHl_Ntic` |
| `references-over-words` | Design Pack Workflow | `DfPlX30teKG` | 00:22 | `2026-11-02_design_pack_workflow_DfPlX30teKG` |
| `references-over-words` | Astra 6.3 Design Benchmarks | `Dg2kHl_Ntic` | 00:19 | `2026-12-12_video_by_kem_glitch_Dg2kHl_Ntic` |
| `delusional-prompting` | Delusional Prompting | `DgpsiYcgOqp` | 00:45 | `2026-12-07_video_by_kem_glitch_DgpsiYcgOqp` |

### `Dfhog8VtWDx` additional feeds

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `define-done-first` | "I wouldn't reach for BMAD for everything, certainly not small changes, but for a bigger build or when a whole team has to agree... AI tends to turn unstated assumptions into code, and BMAD makes the important decisions explicit, leaving a written record at each step, like the brief, PRD and architecture" | 02:12 | `2026-11-09_how_i_develop_with_ai_and_when_i_look_for_somethin_Dfhog8VtWDx` |
| `fail-back-to-align` | "Anything that's off goes back to the align. I never patch it. It's a loop" | 01:47 | `2026-11-09_how_i_develop_with_ai_and_when_i_look_for_somethin_Dfhog8VtWDx` |
| `check-the-judge` | "I open a fresh window and I run my execution skill with the plan argument. Its orchestrator writes no code... writes a strict brief for each sub-agent and checks everything they return against the actual files" | 01:07 | `2026-11-09_how_i_develop_with_ai_and_when_i_look_for_somethin_Dfhog8VtWDx` |

### `Dfr4vU4tkTO` tier list — ordering, not new mechanisms

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `foundations-over-shiny-objects` | "They sound technical and clever, so you may feel like you're missing something, but for most people, they add zero value" | 01:15 | `2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO` |
| `mutate-the-test` | "That includes proving its own test, which is mutation testing" | 02:30 | `2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO` |
| `fail-back-to-align` | "That leaves S-tier, and it's really one thing, which is your development workflow. It starts with alignment so the model understands your intent before it builds anything" | 01:51 | `2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO` |

### 2026-11 batch — provenance additions, no new principles

Both reels are marked as feeding `kem-thought` in the vault, but their doctrine maps onto rules
already listed below. They add quotes, not principles.

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `fix-the-measuring-not-the-results` | "Models judge much better from comparison, in particular visual comparison, than they do from words, right?" | 00:30 | `2026-11-14_an_edit_from_the_live_design_lab_we_had_this_week_DfudeDMtl2P` |
| `give-it-hands-and-eyes` | "So it presses every button, it types in every field, it tries everything on the keyboard" | 02:06 | `2026-11-14_an_edit_from_the_live_design_lab_we_had_this_week_DfudeDMtl2P` |
| `fix-the-measuring-not-the-results` | "It only kind of climbs the hill you put it on." | 01:37 | `2026-11-16_hill_climbing_with_ai_model_councils_worth_it_DfzniXyNI_i` |
| `foundations-over-shiny-objects` | "So unless you're deep in autonomy with tokens to burn, you'll get the same or better quality by being clear in your alignment." | 02:29 | `2026-11-16_hill_climbing_with_ai_model_councils_worth_it_DfzniXyNI_i` |

### `Df2XtROtvML` additional feeds — attention as a measured weight

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `context-is-a-budget` | "Every time you send a message to make that prediction, the model reads everything in its context window and it weighs every one of those tokens against the others." | 00:20 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `context-is-a-budget` | "The longer your session, the more tokens there are to weigh and the more chances for one of them to tip the answer. Keep your session short, keep what you store for the model clean and precise." | 02:31 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `context-poisoning` | "That weighting is called attention. This means every single word you prompt changes the answer. Now that's both the useful ones and the ones you didn't intend." | 00:36 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `context-poisoning` | "More than half of what lands in my message is filler. And the model's answer, Australia does not have a capital city, which is of course wrong." | 01:35 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `context-poisoning` | "The next time you get angry and swear at your model, remember those words, get weighted too." | 02:48 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `the-poison-sits-upstream` | "Now let's see what happens when I delete a single word, coffee. And the correct answer, Canberra is back. That is how sensitive the model's answer really is under the hood to a single token." | 01:55 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |
| `the-poison-sits-upstream` | "Now most of the time you'll get away with it. The problem is you never know which time you won't." | 02:13 | `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` |

### `DgXrTEBAGWv` additional feeds

This reel summarises Addy Osmani's `claude.dev` article (https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification, 2026-11-16, on screen at frame `t0015s`). The on-screen tile `"WATCH, THEN BLOCK"` (frame `t0028s`, not spoken; `off -> observe -> enforce` rollout with a two-blocks-per-session escape hatch in the article) is folded into `gates-can-fail` rather than given a separate principle file; the fail-open two-block escape hatch is recorded here only, not in the principle. The full rule-adoption preconditions for `earn-the-rule` (pattern in at least two PRs, diff-identifiable, and human PR approval) also come from the article.

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `fresh-context-judges` | "And it comes down to a simple rule, which is never let the agent mark its own work" | 01:43 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `gates-can-fail` | "The AI reviewer reads its rules from the main branch so a change can never rewrite the rules it's judged by." | 02:02 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `define-done-first` | "your job shifts from reading every diff to defining what done looks like and reviewing the evidence." | 02:23 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |
| `check-the-judge` | "They even test the reviewer by replaying past incidents to see if it would have caught them." | 02:02 | `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` |

### `observability-trace` recurrences — Dec 9 deployment and Dec 13 restatement

| Principle | Quote | Time | Vault entry |
| :--- | :--- | :---: | :--- |
| `observability-trace` | "For advanced, run LangFuse, which is free and open source in a docker container on your own machine." | 00:24 | `2026-12-09_video_by_kem_glitch_DguyuIaA-hN` |
| `observability-trace` | "The traces show you what happened, which is observability, and evaluation tells you whether your fixes are working." | 00:48 | `2026-12-09_video_by_kem_glitch_DguyuIaA-hN` |
| `observability-trace` | "you trace every run so you can see exactly what it did, and you evaluate it against what good looks like" | 00:39 | `2026-12-13_video_by_kem_glitch_Dg5J76ytJ6S` |

## Talks mined

Every vault entry that produced at least one principle is listed below (52 rows, including this
reel's mechanism provenance), all under `/run/media/rodri/AI/creator-vault/kem_glitch/`. Apart from
`2026-11-21_lets_have_a_heart_to_heart_about_alignment_and_int_DgAgLrRAbga`,
`2026-11-23_as_promised_here_is_the_explanation_on_how_to_do_t_DgFpBfqtyqH`,
`2026-11-24_video_by_kem_glitch_DgIQsbqNxdf` (cited in `observability-trace` above),
`2026-11-29_pstack_verification_and_principle_skills_DgVK_JVtzDU`,
`2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv`,
`2026-12-01_design_your_own_screen_for_claude_code_DgaZAnMtWq5`,
`2026-12-07_video_by_kem_glitch_DgpsiYcgOqp`,
`2026-12-09_video_by_kem_glitch_DguyuIaA-hN`,
`2026-12-12_video_by_kem_glitch_Dg2kHl_Ntic`,
`2026-12-13_video_by_kem_glitch_Dg5J76ytJ6S` (cited in `observability-trace` above),
`2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq`, and
`2026-12-27_video_by_kem_glitch_DhdMSgPtvgn`, the entries mined since 2026-11-18 are not yet folded into the principle set:

| Vault entry | Topic | Feeds |
| :--- | :--- | :--- |
| `2026-10-12_5_agents_writing_same_file_worktree_DeZUVT1t5vQ` | Worktrees, claims, merge | `code-decides`, `start-with-a-workflow`, `gates-can-fail` |
| `2026-10-15_agentic_engineering_7_step_loop_DehIT3lNgHC` | The 7-step loop, three actors, fresh-context judges | `code-decides`, `fresh-context-judges` |
| `2026-09-27_autonomous_state_file_compaction_DdyqnietB8C` | State files, compaction limits | `pass-state-not-summary` |
| `2026-10-05_eval_pipeline_and_propagation_risk_DeHK65INHqh` | D/P/H tagging, step artifacts, propagation risk | `tag-every-step`, `the-poison-sits-upstream` |
| `2026-10-16_fast_frontend_uat_with_jev` | Model-backed UAT, decision models | `fresh-context-judges` |
| `2026-09-21_jev_decision_engine_DdjOqRYNZZi` | Decision primitives, context cleanup | `fresh-context-judges` |
| `2026-10-09_jev_review_and_decision_types_ByzBzHZwz1Y` | bool / choice / score primitives | `fresh-context-judges` |
| `2026-06-26_video_by_kem_glitch_DaCtZ6FtkjI` | Memory in AI inaugural post (identified 2026-12-11; formerly the unmatched `2026-10-16_inaugural_post_unidentified` capture): foundations vs tooling, folder structure, grep | `foundations-over-shiny-objects`, `context-is-a-budget`, `model-the-domain` |
| `2026-09-18_building_a_semantic_cache_DdbQeb5t2u0` | Semantic cache, shadow verification, "never go live unevaluated" | `define-done-first`, `measure-then-claim` |
| `2026-10-02_claude_code_mods_and_glitch_orchestra_Dd_vZqINEtW` | The conductor pattern | `rules-in-code-not-context` |
| `2026-10-16_claude_projects_beta_architecture_DejvUBotWJD` | Provenance envelopes, memory file, routing | `label-provenance`, `rules-in-code-not-context` |
| `2026-10-11_dynamic_agent_swarms_and_contracts_DeW6_fqt-cq` | Goal / contract / hard budget | `contain-the-swarm` |
| `2026-08-21_graph_memory_rant_and_fallacies_DcTIPKyt7Am` | Ontology, duplicates, hybrid | `model-the-domain` |
| `2026-09-12_memory_context_management_sessions_DdME5hsNRju` | Goldfish, rot, poisoning, attention sinks | `context-is-a-budget`, `context-poisoning` |
| `2026-07-27_regression_test_suite_parallel_lanes_DbSgqTXt-3c` | Parallel lanes, blast radius | `isolate-before-fan-out` |
| `2026-09-16_self_calibrating_eval_router_and_shadow_verifier_DdWLJa2tjq6` | Routing, shadow eval, harvest failures | `measure-then-claim` |
| `2026-10-17_how_i_develop_with_ai_high_level_DemLMidtxxj` | Holdouts, validation before review, intent | `hold-out-the-tests` |
| `2026-08-31_army_of_agents_real_org_DctOcUANi1k` | Personas, narrow lens, owned files | `isolate-before-fan-out` |
| `2026-09-09_astra_agent_swarm_in_the_lab_DdEIFNNt07f` | Swarm containment, the OpenAI×Hugging Face incident | `contain-the-swarm` |
| `2026-10-19_demystifying_orchestration_DerYoQDt8nI` | Two questions, six patterns, state axis | `these-are-just-software`, `start-with-a-workflow`, `measure-then-claim` |
| `2026-09-05_graph_engineering_and_loops_Dc6Edv7txCZ` | Vocabulary discipline, scraping ethics | `foundations-over-shiny-objects` |
| `2026-08-15_graph_is_not_obsidian_DcEBQNPNPzs` | Modelling is the work | `model-the-domain` |
| `2026-10-20_software_factory_reaction_to_zazencodes_DeuDOdTNhuu` | Gates must not be agent verdicts | `rules-in-code-not-context`, `gates-can-fail`, `start-with-a-workflow` |
| `2026-08-28_standard_technical_english_DclKZARteCP` | Rules as hooks, self-correction | `rules-in-code-not-context` |
| `2026-10-24_which_effort_which_model_routing_De4PXaltWfP` | Task definition, SWE-bench testing, effort costs, optimistic escalation | `start-low-step-up`, `code-decides` |
| `2026-10-27_verification_hands_and_eyes_DfAIPrAtteM` | The trust ladder, hands and eyes, Playwright/DevTools/image diff/Storybook/Sentry, the five questions and the CLI | `give-it-hands-and-eyes` |
| `2026-10-29_karpathy_llm_wikis_DfFSZDvN6oV` | LLM wikis benchmarked, ICM at baseline cost, the cite-your-source hook (70% → 92.5%) | `cite-what-you-claim`, `measure-then-claim`, `foundations-over-shiny-objects` |
| `2026-11-03_mutation_testing_for_ai_code_DfSJyHpNyBe` | Mutation testing for AI code, breaking code on purpose, sycophantic test detection | `mutate-the-test`, `hold-out-the-tests`, `measure-then-claim` |
| `2026-11-04_hill_climbing_loops_lets_begin_DfUt_qCNo9c` | Hill-climbing loops, Anthropic 4 scoring methods, steadiness test, Pareto tension | `fix-the-measuring-not-the-results`, `fresh-context-judges`, `give-it-hands-and-eyes` |
| `2026-11-09_how_i_develop_with_ai_and_when_i_look_for_somethin_Dfhog8VtWDx` | APIV methodology: align, plan, implement, verify in a loop from intent | `define-done-first`, `hold-out-the-tests`, `fresh-context-judges` |
| `2026-11-13_tier_list_for_my_reels_based_on_what_builds_reliab_Dfr4vU4tkTO` | 117 reels ranked on output gain; S-tier is the development workflow starting with alignment | `foundations-over-shiny-objects`, `fail-back-to-align`, `native-memory-maintenance` |
| `2026-11-14_an_edit_from_the_live_design_lab_we_had_this_week_DfudeDMtl2P` | Comparison beats words; a behaviour checker presses every button and checks latency | `fix-the-measuring-not-the-results`, `give-it-hands-and-eyes` |
| `2026-11-16_hill_climbing_with_ai_model_councils_worth_it_DfzniXyNI_i` | Model councils measured: seven runs and nearly twice as long vs one model, one pass with good context; climbs only the hill you put it on | `foundations-over-shiny-objects`, `fix-the-measuring-not-the-results` |
| `2026-11-17_do_you_really_understand_attention_and_how_it_impa_Df2XtROtvML` | Attention as a measured weight, context rot, a single distractor token flipping the answer | `context-is-a-budget`, `context-poisoning`, `the-poison-sits-upstream` |
| `2026-11-29_pstack_verification_and_principle_skills_DgVK_JVtzDU` | Poteto's pstack: verification before autonomy, one skill per principle with auto-invocation off, naming the principle and the choice it changed, the comment ban | mechanism provenance for `cite-what-you-claim` and `gates-can-fail`; no new principle |
| `2026-11-30_verification_stack_never_mark_own_work_DgXrTEBAGWv` | The verification stack: property and differential tests, per-commit verification stamp, immutable reviewer rules, incident replay, rule adoption and pruning | `define-done-first`, `the-old-system-is-the-oracle`, `verified-commit`, `earn-the-rule`, `state-the-invariant-first`, plus `"WATCH, THEN BLOCK"` folded into `gates-can-fail` |
| `2026-10-28_build_your_own_verification_skill_DfCsHxbtV3J` | A generator skill that builds a project's own verification skill, tool-approval card, breaks one feature on purpose before hand-over (reel `DfCsHxbtV3J`) | `give-it-hands-and-eyes`, `mutate-the-test` |
| `2026-10-31_model_swap_after_first_edit_DfKd11FNwNW` | Mid-session model swap re-benchmarked on SWE-bench Pro: the saving is starting cheap, not swapping (reel `DfKd11FNwNW`) | `start-low-step-up` |
| `2026-08-17_do_you_need_a_graph_short_answer_prob_not_DcI_-FStEqz` | The retrieval cost ladder: folders and keyword, index file, RAG, graph (reel `DcI_-FStEqz`) | `foundations-over-shiny-objects`, `native-memory-maintenance` |
| `2026-08-30_free_cerberus_rag_system_DcqtyTStpsw` | Index the question, one exact quote per entry, 67 MB embedding beats 640 MB (reel `DcqtyTStpsw`) | `foundations-over-shiny-objects`, `cite-what-you-claim` |
| `2026-10-04_glitch_orchestra_conductor_rotation_DeEyZPEtkyH` | State, board and cache; rotate the conductor instead of compacting (reel `DeEyZPEtkyH`) | `pass-state-not-summary`, `contain-the-swarm` |
| `2026-10-06_glitch_orchestra_alignment_first_DeKBMCQNRXU` | Alignment phase and references before any worker builds, still experimental (reel `DeKBMCQNRXU`) | `define-done-first` |
| `2026-12-09_video_by_kem_glitch_DguyuIaA-hN` | Skills as a chain of D/P/H steps; turn deterministic steps into in-skill scripts; Langfuse traces, verification skill, hooks over repeated instructions (reel `DguyuIaA-hN`) | `tag-every-step` |
| `2026-12-21_video_by_kem_glitch_DhNvRPGt7Aq` | Swarm the Planet: swarms multiply verifiable work, not create it; CPU/memory/tokens/sandbox/test cost per agent; trust ladder (reel `DhNvRPGt7Aq`) | `swarm-when-it-splits` |
| `2026-12-27_video_by_kem_glitch_DhdMSgPtvgn` | Performance optimization: measure, rank, split, improve; bigger target + verification; parallel fixes with serialized tests under a lead; audit older-model builds (reel `DhdMSgPtvgn`) | `measure-rank-split-improve` |
| `2026-10-22_sqlite_fts_index_for_native_memory_search_DezGALzNCuf` | SQLite FTS index for native memory search: incremental timer refresh + search-first rule (reel `DezGALzNCuf`) | `native-memory-maintenance` |
| `2026-11-02_design_pack_workflow_DfPlX30teKG` | Design pack workflow: images and mood boards over written design briefs (reel `DfPlX30teKG`) | `references-over-words` |
| `2026-11-21_lets_have_a_heart_to_heart_about_alignment_and_int_DgAgLrRAbga` | Alignment and intent: restate goal in model's own words before planning; sycophancy caveat (reel `DgAgLrRAbga`) | `align-before-planning` |
| `2026-11-23_as_promised_here_is_the_explanation_on_how_to_do_t_DgFpBfqtyqH` | Simple multi-agent orchestration: align first, one plan file, fresh lead session (reel `DgFpBfqtyqH`) | `align-before-planning` |
| `2026-12-01_design_your_own_screen_for_claude_code_DgaZAnMtWq5` | Headless `stream-json` events, custom UI surface, permission cards, subscription terms (reel `DgaZAnMtWq5`) | `screen-is-the-harness` |
| `2026-12-07_video_by_kem_glitch_DgpsiYcgOqp` | Delusional prompting: 10× target forces redesign, spike distilled to lean diff, measure the right metric (reel `DgpsiYcgOqp`) | `delusional-prompting` |
| `2026-12-12_video_by_kem_glitch_Dg2kHl_Ntic` | Visual references over hand-typed SVG coordinates; temporality and motion vs stills (reel `Dg2kHl_Ntic`) | `references-over-words`, `screen-is-the-harness` |

## Known gaps

Eight confirmed reels are catalogued in `creator-vault/kem_glitch/REELS_LEDGER.md` but still unmined:
`DcYcP6Jt1Dt`, `DeCFmY4Nav7`, `DePJAUftlJD`, `DdZHdUENhZw`, `DcimG9JtYGp`, `DdoXhBeggot`,
`Dd6Zhg-tdP0`, and `DeMSV1jNYem`, plus an unidentified ~2026-11-01 design reel and the YouTube
short `vON6uszVf3M` ("The AI DEATH Loop and Adversarials"),
which is likely architecturally dense. When these are mined, expect additions around
adversarial loops, knowledge-graph setup, and data-safety tooling — and expect this suite's
principle set to be revised upward rather than rewritten.

Three further vault entries are on disk but cited by no principle. Two were read for
principles and added none, because their substance lives in a skill: the graph-hype inaugural
post (`2026-10-16_inaugural_post_unidentified`, identified 2026-12-11 as `DaCtZ6FtkjI`, covered by
`model-the-domain`) and the JEV capture duplicate
(`2026-10-16_unmatched_fast_frontend_uat_jev_capture`, `jev-decision` *(archived)* and
`frontend-uat` *(archived)*). Only `2026-10-25_ai_practitioner_summit` (two event recordings, 19 KB of notes) is still
unreviewed in depth.

## Mechanism provenance

The catalogue-and-cite mechanism this suite now runs on, and the comment ban its gate enforces,
come from one reel: **Poteto's pstack: Prove It Works, Then Steer With Principle Skills**, reel
`DgVK_JVtzDU`, vault entry
`kem_glitch/2026-11-29_pstack_verification_and_principle_skills_DgVK_JVtzDU/`. This section records the
mechanism: it is why `principles/INDEX.md` exists, why
`scripts/mode_cite.py` requires a named principle and the choice it changed, and why the
`check-comments` gate fails a diff that adds a code comment. The rule that check enforces is
promoted out of this section to `principles/no-code-comments.md` — a rule you can name is
steerable, and the gate alone could not be.

| Claim | Quote | Time |
| :--- | :--- | :---: |
| Each principle is its own skill with auto-invocation off; one catalogue skill lists them all with a line on when each applies. | "Each principle is its own skill with auto-invocation switched off, and one main skill triggered by a slash command lists them all with a line on when each applies." | 01:26 |
| The agent must name the principle it applied, along with the choice it changed. | "When one applies, the agent reads it in full and has to name it along with the choice it changed." | 01:26 |
| He ported the pattern into his own system and reports it working. | "Her rules are pretty good and I brought the idea into my own system and honestly it's worked." | 01:53 |
| The comment ban the gate enforces: a code comment fails the checks. | "A smaller one that I quite liked is that her checks fail if an agent writes a code comment." | 01:53 |
| Why comments fail: the code is the record, and agents anchor on stale prose. | "I suspect she's right because the code is the best record of what's going on and agents tend to anchor on old comments." | 01:53 |

Quotes are verbatim from the vault note at
`/run/media/rodri/AI/creator-vault/kem_glitch/2026-11-29_pstack_verification_and_principle_skills_DgVK_JVtzDU/`
(`notes.md`, provenance rows at [01:26] and [01:53], transcribed as spoken).
