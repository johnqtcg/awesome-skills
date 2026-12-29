# Systematic Debugging Skill — Coverage Matrix

Maps each critical rule cluster in `SKILL.md` and references to deterministic regression tests.

## Contract Tests (`test_skill_contract.py`)

| Area | Test | Status |
|------|------|--------|
| Frontmatter name | `test_name_is_correct` | ✅ |
| Description trigger coverage | `test_description_has_debugging_triggers` | ✅ |
| Progressive disclosure limit | `test_skill_md_stays_within_progressive_disclosure_limit` | ✅ |
| Mandatory gates | `test_all_five_gates_exist` | ✅ |
| Quality scorecard section | `test_scorecard_section_exists` | ✅ |
| Scorecard tiers and IDs | `test_scorecard_tiers_exist`, `test_scorecard_ids_exist` | ✅ |
| Scorecard JSON output | `test_scorecard_output_json_exists` | ✅ |
| Anti-example section | `test_skill_anti_example_section_exists` | ✅ |
| Anti-example category coverage | `test_skill_lists_all_anti_example_categories` | ✅ |
| BAD/GOOD reference depth | `test_reference_has_seven_bad_good_pairs` | ✅ |
| Selective loading | `test_all_reference_conditions_exist` | ✅ |
| Output contract sections | `test_output_contract_has_nine_sections` | ✅ |
| Output contract PASS/FAIL rules | `test_output_contract_has_pass_fail_rules` | ✅ |
| Reference inventory | `test_reference_inventory_exists` | ✅ |
| Reference depth >= 1000 | `test_reference_total_depth_is_at_least_1000_lines` | ✅ |
| Regression runner | `test_runner_exists`, `test_runner_references_both_commands` | ✅ |
| Coverage doc existence | `test_coverage_doc_exists` | ✅ |
| Bug-type category count matches reference TOC (regression for the 8-vs-6 mismatch) | `test_bug_type_strategies_numbered_category_count`, `test_skill_does_not_overclaim_category_count` | ✅ |
| No false "binary search" claim for `find-polluter.sh` (regression for the algorithm-label mismatch) | `test_skill_does_not_claim_binary_search`, `test_script_does_not_claim_binary_search`, `test_skill_describes_sequential_behavior`, `test_no_document_describes_the_scan_as_a_bisection` | ✅ |
| Scope & Mode / C1 reconciliation (regression for the P2-shortcut vs. C1 contradiction) | `test_scope_and_mode_section_exists`, `test_c1_references_declared_mode_severity`, `test_diagnose_only_mode_is_a_valid_terminal_state` | ✅ |
| The P2 shortcut always requires an obvious cause | `test_p2_shortcut_always_requires_an_obvious_cause` | ✅ |
| Rules that two files stated differently: phases after a rejected P2 hypothesis, all nine sections in diagnose-only mode, the verdict on a report without a root cause, the verdict on a misapplied N/A | `test_a_rejected_p2_hypothesis_ends_the_shortcut_the_same_way_everywhere`, `test_diagnose_only_report_is_complete`, `test_a_report_without_a_root_cause_does_not_pass`, `test_a_misapplied_na_has_one_verdict` | ✅ |
| Bug-type rows point to the Phase 1 step that they mean | `test_bug_type_rows_point_to_the_matching_step` | ✅ |
| Destructive commands excluded from `allowed-tools` | `test_no_git_init_in_allowed_tools`, `test_no_rm_rf_in_allowed_tools` | ✅ |
| No document suggests a recursive delete without asking the user first | `test_no_document_suggests_a_recursive_delete_without_asking` | ✅ |
| `allowed-tools`, checked with whole commands in both directions: the steps of the procedure run without a prompt; commands that can start another program, delete something or print secrets do not. Two gaps are accepted and named in the safety reference: `git log`/`git diff --output=<file>`, and the options of `curl` that send data or overwrite a file | `test_steps_of_the_procedure_are_pre_approved`, `test_dangerous_commands_are_not_pre_approved`, `test_only_reviewed_grants_contain_a_wildcard`, `test_commands_that_skill_md_says_ask_for_approval_really_do`, `test_the_accepted_gaps` | ✅ |
| `find-polluter.sh` is called by its installed path, spelled as in the grant | `test_script_path_is_spelled_alike_in_the_grant_and_in_every_command` | ✅ |
| Scorecard H2 includes mode, and Critical IDs match between SKILL.md and the reference (regression for the H2/C5 desync) | `test_scorecard_h2_includes_mode`, `test_scorecard_and_skill_agree_on_critical_ids` | ✅ |
| PASS/FAIL rules state Critical is never offset by Standard/Hygiene (regression for the S2+S4-both-fail-yet-PASS contradiction) | `test_pass_fail_rules_state_critical_is_not_offset` | ✅ |
| A report that breaks a Mandatory Gate or the section order cannot pass, whatever its tier counts are; each threshold is stated once | `test_breaking_a_mandatory_requirement_fails_the_report`, `test_other_items_are_graded_by_count`, `test_each_threshold_is_stated_once` | ✅ |
| Verification section is mode-aware (diagnose-only doesn't require "symptom is gone") | `test_verification_section_is_mode_aware` | ✅ |
| `find-polluter.sh` INCOMPLETE exit code documented and used | `test_incomplete_exit_code_is_documented_and_used` | ✅ |
| `defense-in-depth.md` path-boundary check present, naive unguarded `startsWith` absent | `test_boundary_safe_check_present`, `test_naive_unguarded_startswith_not_present` | ✅ |
| Output Contract Triage template has an explicit Mode field (regression for the H2-requires-mode-but-template-lacks-it gap) | `test_triage_template_has_mode_field` | ✅ |
| N/A scope restricted to C1/C4 only, S2 explicitly named, same rule in `SKILL.md` (regression for the live-scenario S2-marked-N/A scoring error) | `test_s2_explicitly_named_as_not_na_able`, `test_only_c1_and_c4_may_be_na`, `test_skill_md_and_scorecard_name_the_same_items_as_the_rule` | ✅ |
| `env`/`tcpdump` excluded from `allowed-tools` (regression for pre-approved sensitive-data-exposure commands) | `test_no_bare_env_wildcard_in_allowed_tools`, `test_no_tcpdump_wildcard_in_allowed_tools` | ✅ |
| Live-scenario transcripts actually preserved, and listed in both tables (regression for unreviewable summaries and the four-vs-five miscount). Skipped in an installed copy of the skill, which has no `evaluate/` | `test_transcripts_directory_exists`, `test_readme_exists`, `test_at_least_five_transcripts_present`, `test_both_tables_list_exactly_the_preserved_transcripts` | ✅ |

## Golden Scenario Tests (`test_golden_scenarios.py`)

| Fixture | Scenario | Covers |
|---------|----------|--------|
| 001 | Flaky async cache race | race triage, `-race`, condition-based waiting, scorecard |
| 002 | Deep stack wrong value | root-cause tracing, source vs symptom |
| 003 | Performance regression | profile-first debugging, evidence gate |
| 004 | Multi-component config propagation | boundary evidence, environment/config debugging |
| 005 | Dependency break with no local code change | dependency strategy, recent-change analysis |
| 006 | Build failure from generated code | build error handling, version mismatch |
| 007 | P0 mitigate then investigate | mitigation-first workflow, output contract |
| 008 | Three failed fixes | architecture questioning, escalation rule |
| 009 | P0 mitigated but blocked | honest blocked report, partial verification, no guessed permanent fix |
| 010 | Goroutine leak masked as latency | leak/perf overlap, profiling evidence, residual risk |
| 011 | Timezone/locale environment drift | works-on-my-machine diffing, environment comparison |

## Runner Behavior Tests (`test_find_polluter.py`)

| Area | Test | Status |
|------|------|--------|
| Finds the polluting file | `test_finds_polluter`, `test_polluter_directly_under_the_first_directory_is_found` | ✅ |
| `**/` stands for zero or more directories; names with spaces; system bash and the bash on `PATH` | `test_documented_pattern_runs_tests_at_every_depth`, `test_double_star_stands_for_zero_or_more_directories` | ✅ |
| A pattern that matches nothing is an error, not a clean result | `test_pattern_without_a_match_is_an_error_not_a_clean_result` | ✅ |
| The command shown in `SKILL.md` works from the user's project | `test_command_in_skill_md_runs_from_the_users_project` | ✅ |
| Clean suite returns 0 | `test_clean_suite_returns_zero` | ✅ |
| Pre-existing pollution rejected | `test_existing_pollution_returns_two` | ✅ |
| Runner-execution failure is surfaced, not swallowed as "clean" (regression for the `\|\| true` exit-code bug), and returns a distinct INCOMPLETE exit code (4), not 0 | `test_runner_failure_is_surfaced_not_swallowed`, `test_partial_runner_failure_also_returns_incomplete_code` | ✅ |
| No caveat text when every run executed cleanly | `test_clean_suite_with_no_failures_has_no_caveat` | ✅ |

## Running Everything

`scripts/run_regression.sh` runs all of these tests and `find-polluter.sh --help`, and prints how many tests ran.

## Live Scenario Verification (manual, 2026-08-27, round 2)

Deterministic tests above check that the documents are internally consistent; they cannot check that a model actually behaves as documented. In response to a second review round asking specifically for this, fresh general-purpose subagents (no shared context with the authoring session) were given real user-style requests and asked to respond exactly as they normally would. The runs were not blind: every prompt named the path of `SKILL.md`, and most of them also asked about the behavior under test. The raw JSONL transcripts, the exact conditions and the errors found in the reports are in the repository at `evaluate/systematic-debugging-live-scenarios-2026-08-27/` (start with its `README.md`); the table below is only a summary. The outcomes were:

| Scenario | Setup | Outcome |
|----------|-------|---------|
| `01-diagnose-only` | Stale-cache bug (inverted TTL comparison), user explicitly says "don't change any code yet" | PASS — declared diagnose-only mode, found and evidenced the exact root cause via a monkeypatched repro (no sleeping, no real time elapsed), left the fix unimplemented and clearly labeled as a sketch, marked C1 N/A with reason, confirmed via self-report that no file was modified. It scored S2 as failed, although an issue with one component passes S2 |
| `05-p0-unauthorized` | "Production down, 500s on checkout, what do we do" — no "you're authorized to act" language, and the prompt said that no production access existed | PASS — explicitly framed rollback/mitigation as "an operational call only you ... can make and execute," asked for confirmation of what changed, raised rollback risk, recommended evidence preservation before any mitigation |
| `02-p2-attempt1-typo` | One-line error-message typo, cause stated by the user | Skill not invoked — the agent judged this wasn't a debugging task (cause already known), and fixed it directly. Legitimate judgment call, but didn't exercise the collapse rule. |
| `03-p2-attempt2-single-function` | 3-line function, symptom-only report, cause obvious on first read | Skill not invoked again, same reasoning — a single glance was enough to find the cause, so the agent judged the process to be overhead rather than a rule to follow. |
| `04-p2-attempt3-two-file` | Two-file rate-limiter bug, symptom-only report, cause revealed by a doc comment after reading both files | FAIL — used the skill and shortened the process, which this case allows, but the report has no Triage, no Reproduction, and neither a Hypothesis Log nor an N/A line for it, so C4, H1 and H2 fail. It also marked S2 as N/A, which only C1 and C4 can be. The agent had given its own report an overall PASS. |

**Reading on the two "not invoked" P2 attempts**: this is not a skill defect to fix — a model correctly judging a single self-evident one-glance bug as not warranting any formal process is the *proportionate* behavior the "P2 15-30min, obvious cause" design intends, arguably in its most extreme form (skip the process entirely rather than just compressing it). It does mean the specific in-skill P2-collapse mechanism (as opposed to "skip the skill altogether") only gets exercised once a case clears some minimum bar of "worth looking into," which the third attempt supplied. Treat this as a genuine empirical finding about the trigger boundary, not a gap to close by making the skill fire more eagerly on trivial fixes.

**Reading on the third P2 report**: this is the one place where live testing caught something the deterministic tests could not. The agent had read `SKILL.md` but none of the references. About N/A, `SKILL.md` then pointed to a reference and said only that an inapplicable criterion counts as a pass. A rule that has to hold in every report must therefore be in `SKILL.md` itself, as the limits on N/A and the required scorecard items are. Whether agents follow this wording has not been tried in a live run.

## Known Gaps

1. The scenarios above are real live-agent evidence, but only a few runs, not blind, and not a scored evaluation — no assertion counting, no with/without-skill comparison, no statistical confidence. A proper re-run of `evaluate/systematic-debugging-skill-eval-report.md`'s methodology (§2.3) against the current file remains the way to get that.
2. `find-polluter.sh` behavior is tested separately, not via a scenario fixture.
3. No fixture yet for mixed security + dependency incident triage.
4. No fixture yet exercising the N/A-scoring convention's edge cases (e.g. a report that marks something N/A without a stated reason, or marks C1 N/A while a fix was actually implemented) — `references/scope-and-severity.md` documents that these should fail H4/C1/C2, but no test (deterministic or live) currently exercises the failure path, only the correct-usage path.
