# tdd-workflow Skill — Test Coverage Matrix

## Contract Tests (`test_skill_contract.py`)

| # | Class | Test | Rule / Section |
|---|-------|------|---------------|
| 1 | TestFrontmatter | test_name_and_description | YAML frontmatter |
| 2 | TestFrontmatter | test_trigger_keywords | TDD in frontmatter |
| 3 | TestCoreGates | test_six_gates_exist | 6 mandatory gates |
| 4 | TestCoreGates | test_defect_hypothesis_gate_has_substance | Hypothesis depth |
| 5 | TestCoreGates | test_killer_case_gate_has_substance | Killer case depth |
| 6 | TestCoreGates | test_coverage_gate_threshold | `>=80%` inside the Coverage Gate section (not anywhere in the file) |
| 7 | TestCoreGates | test_concurrency_gate_race_detection | -race flag |
| 8 | TestAntiExamples | test_anti_examples_section_exists | Anti-Examples section |
| 9 | TestAntiExamples | test_at_least_6_anti_examples | ≥6 Mistakes |
| 10 | TestAntiExamples | test_anti_examples_have_bad_good_code | BAD/GOOD pairs |
| 11 | TestAntiExamples | test_anti_example_big_bang_red | Big-Bang Red |
| 12 | TestAntiExamples | test_anti_example_speculative_code | Speculative code |
| 13 | TestAntiExamples | test_anti_example_refactor_behavior_change | Refactor behavior |
| 14 | TestAntiExamples | test_anti_example_skip_red_evidence | Skip Red |
| 15 | TestAntiExamples | test_anti_example_implementation_details | Impl details |
| 16 | TestAntiExamples | test_anti_example_change_size_mismatch | Size mismatch |
| 17 | TestScorecard | test_scorecard_section_exists | Scorecard section |
| 18 | TestScorecard | test_three_tiers | Critical/Standard/Hygiene |
| 19 | TestScorecard | test_critical_items | C1-C3 |
| 20 | TestScorecard | test_standard_items | S1-S5 |
| 21 | TestScorecard | test_hygiene_items | H1-H4 |
| 22 | TestScorecard | test_decision_rule | PASS/FAIL rule |
| 23 | TestChangeSizeBudget | test_sml_defined | S/M/L sizes |
| 24 | TestChangeSizeBudget | test_concrete_loc_thresholds | LOC numbers |
| 25 | TestAssertionStrategy | test_assertion_style_mentioned | Style mention |
| 26 | TestAssertionStrategy | test_testify_and_stdlib | testify + stdlib |
| 27 | TestCrossReference | test_unit_test_skill_referenced | unit-test xref |
| 28 | TestCrossReference | test_boundary_checklist_referenced | boundary xref |
| 29 | TestReferences | test_all_reference_files_exist | SKILL.md § References lists exactly the files in `references/` |
| 30 | TestTDDWorkflowReference | test_end_to_end_walkthrough | Walkthrough |
| 31 | TestTDDWorkflowReference | test_red_green_refactor_iterations | Iterations |
| 32 | TestTDDWorkflowReference | test_refactor_patterns_table | Refactor table |
| 33 | TestTDDWorkflowReference | test_outside_in_vs_inside_out | Outside-In/Inside-Out |
| 34 | TestTDDWorkflowReference | test_legacy_code_characterization | Legacy code |
| 35 | TestTDDWorkflowReference | test_concrete_go_code_examples | Go code in ref |
| 36 | TestAPILayerReference | test_three_layers | Handler/Service/Repo |
| 37 | TestAPILayerReference | test_scenario_matrices | HTTP status codes |
| 38 | TestAPILayerReference | test_complete_handler_test_example | httptest code |
| 39 | TestAPILayerReference | test_complete_service_test_example | Service test code |
| 40 | TestAPILayerReference | test_layer_ordering_strategies | Outside-In/Inside-Out |
| 41 | TestAPILayerReference | test_naming_patterns | TestXxxHandler etc |
| 42 | TestBoundaryChecklist | test_12_items | ≥12 items |
| 43 | TestBoundaryChecklist | test_key_boundary_types | nil/empty/dep err |
| 44 | TestBoundaryChecklist | test_defect_hypothesis_patterns | Hypothesis patterns |
| 45 | TestBoundaryChecklist | test_killer_case_design_internalized | 4 killer elements (4th = Kill verification) |
| 46 | TestBoundaryChecklist | test_concrete_killer_case_code | Code example |
| 50 | TestGoldenFixtures | test_golden_dir_exists | Directory exists |
| 51 | TestGoldenFixtures | test_at_least_8_fixtures | ≥8 fixtures |
| 52 | TestGoldenFixtures | test_all_fixtures_valid_json | Valid JSON schema |
| 53 | TestGoldenFixtures | test_change_sizes_covered | S/M/L coverage |
| 54 | TestGoldenFixtures | test_change_types_covered | bugfix/feature/refactor |
| 55 | TestOutputContract | test_output_contract_section | Output section |
| 56 | TestEvidenceRulesAgreeWithUnitTest | test_red_for_existing_code_is_an_overlay_run | Workflow step 4: Red for pre-existing code = `go test -overlay` run, never edit the file under test, `-count=1`, `$PWD` key, recipe pointer |
| 57 | TestEvidenceRulesAgreeWithUnitTest | test_unexecuted_red_is_labelled_unverified | `Red: Unverified` in step 4, Execution Integrity Gate and Output Contract |
| 58 | TestEvidenceRulesAgreeWithUnitTest | test_killer_gate_reports_kill_labels | `Kill: Verified` / `Kill: Unverified` in the Killer Case Gate and the contract's `Killer cases` line |
| 59 | TestEvidenceRulesAgreeWithUnitTest | test_coverage_gate_is_per_test_target | per test target, `go tool cover -func`, package scope opt-in, `cover-check` is a different question; no "changed package" |
| 60 | TestEvidenceRulesAgreeWithUnitTest | test_scorecard_c1_requires_an_executed_failing_run | C1 row: executed failing run; hypothesis alone FAIL; Unverified never PASS |
| 61 | TestEvidenceRulesAgreeWithUnitTest | test_scorecard_s4_is_per_test_target | S4 row per test target |
| 62 | TestEvidenceRulesAgreeWithUnitTest | test_golden_characterization_example_uses_an_overlay | golden example: overlay, quoted `--- FAIL`, no revert step, C1 row |
| 63 | TestEvidenceRulesAgreeWithUnitTest | test_boundary_checklist_killer_design_has_kill_verification | boundary checklist element 4 |
| 64 | TestEvidenceRulesAgreeWithUnitTest | test_retired_rules_do_not_reappear_anywhere | every .md and golden .json: no source-editing Red, no hypothesis-as-Red, no changed-package coverage gate, no Removal risk |
| 65 | TestSameVerdictAsUnitTest | test_every_coverage_rule_of_unit_test_applies_here | reads both skills: every bullet of unit-test § Coverage Gate Policy has a counterpart with the same value here; a bullet added there fails this test |
| 66 | TestSameVerdictAsUnitTest | test_package_scope_has_the_same_triggers | reads both skills: when the package total is gated |
| 67 | TestSameVerdictAsUnitTest | test_unverified_kill_is_graded_the_same_way | C2 and unit-test scorecard item 11: an honest `Kill: Unverified` passes, an unlabelled claim fails |
| 68 | TestSameVerdictAsUnitTest | test_a_session_that_ran_nothing_is_pending_not_pass | `PENDING (not run)` in both skills; an unverified Red or kill is named in the verdict |
| 69 | TestGoldenCharacterizationExample | test_case_count_fits_the_stated_budget | the example's case count against its own budget and the S row |
| 70 | TestGoldenCharacterizationExample | test_every_check_and_every_hypothesis_has_an_injected_defect | no check of the function and no hypothesis is left out of the table |
| 71 | TestGoldenCharacterizationExample | test_the_quoted_runs_are_what_go_prints | needs Go: runs the example, injects every defect of its table through an overlay, compares the failing cases, the quoted failure and the coverage lines |
| 72 | TestAPILayerReference | test_first_layer_is_the_same_in_every_file | handler first or service first: `tdd-workflow.md`, the layer template and the golden scenarios |
| 73 | TestFakeTemplate | test_skeleton_records_state_not_calls | the fake skeleton has no call counter |
| 74 | TestTDDWorkflowReference | test_every_case_of_the_walkthrough_is_complete | every case of the walkthrough builds its own `repo` and `svc`, every iteration has a Red output and a Green step, and the quoted line numbers fit the test file |
| 75 | TestSameVerdictAsUnitTest | test_a_failure_the_code_already_shows_is_fail_without_go | both skills: PENDING replaces only PASS, never FAIL |

### Evidence rules aligned with unit-test (2026-12-04)

`TestEvidenceRulesAgreeWithUnitTest` reads each rule from the section that owns it (`md_section`,
`table_row`, `workflow_step`), so a phrase that survives elsewhere in the file cannot satisfy it.
All 9 guards were seen failing on one-edit mutants of a scratch copy (16 mutants, each applied
exactly once, 16/16 killed by the intended test), including three scope mutants that delete a
phrase from its owning section while it still appears in another one.

## Golden Scenario Tests (`test_golden_scenarios.py`)

| # | Fixture | Covers |
|---|---------|--------|
| 1 | 001_s_bugfix_off_by_one | S bugfix, boundary, killer |
| 2 | 002_s_bugfix_error_swallowed | S bugfix, error propagation |
| 3 | 003_m_feature_new_endpoint | M feature, API 3-Layer, handler/service scenarios |
| 4 | 004_m_feature_business_rule | M feature, Inside-Out, table-driven, tier boundaries |
| 5 | 005_l_feature_transfer_funds | L feature, concurrency, full scorecard |
| 6 | 006_refactor_extract_method | Refactor, characterization, no behavior change, C1 from an injected defect |
| 7 | 007_legacy_code_characterization | Legacy code, characterization tests, pinned behavior |
| 8 | 008_concurrency_safety | Concurrency, -race flag, determinism |

## Coverage Summary

| Category | Coverage | Notes |
|----------|----------|-------|
| Frontmatter | 100% | name, description, triggers |
| 6 Mandatory Gates | 100% | All 6 gates verified with depth |
| Anti-Examples | 100% | The mistakes inlined in SKILL.md: BAD/GOOD pairs, each title checked |
| Scorecard (3-tier) | 100% | C1-C3, S1-S5, H1-H4, decision rule |
| Change-Size Budget | 100% | S/M/L with LOC thresholds |
| Assertion Strategy | 100% | testify, stdlib, go-cmp |
| Cross-references | 100% | unit-test, boundary |
| References | 100% | SKILL.md and the directory list the same files |
| TDD Workflow ref depth | 100% | Walkthrough, refactor, Outside-In, legacy |
| API 3-Layer ref depth | 100% | 3 layers, matrices, code, ordering |
| Boundary ref depth | 100% | 12 items, hypothesis, killer design, code |
| Golden coverage (sizes) | 100% | S, M and L each present |
| Golden coverage (types) | 100% | bugfix, feature and refactor each present |
| Output contract | 100% | Section exists |

## Known Gaps

1. **fake-stub-template.md depth**: Only the skeleton is checked (no call counter); the other examples are not
2. **CI integration**: No GitHub Actions workflow tested
3. **Mutation testing**: No tests verify skill detects mutation-resistant assertions in practice
4. **Cross-project validation**: No end-to-end test running skill against a real Go project
5. **JSON machine-readable output**: No test for structured output format
