# Unit-Test Skill — Rule-to-Scenario Coverage Matrix

Maps each core rule/section in SKILL.md to its golden fixture and contract test, plus a behavioral eval layer (`test_behavioral_killer.py`) that executes real Go to prove the skill's killer-case and `-race` claims actually work — not just that their rule text exists. Use this to identify coverage gaps when adding new rules.

## Contract Tests (`test_skill_contract.py`)

This table is `UnitTestSkillContractTests`. The other classes of the file pin later fixes and
have their own sections below.

| Rule / Section | Test | Status |
|----------------|------|--------|
| Frontmatter name | `test_skill_name_is_valid` | ✅ |
| Coverage threshold 80% | `test_coverage_threshold_consistent_at_80` | ✅ |
| Scorecard incremental mode | `test_scorecard_boundary_for_incremental_mode` | ✅ |
| One place says which scorecard applies | `test_one_place_says_which_scorecard_ends_a_response` | ✅ |
| Scorecard Light mode | `test_scorecard_boundary_for_light_mode` | ✅ |
| Repository config | `test_repo_config_section_and_example_exist` | ✅ |
| Killer Case definition | `test_killer_case_definition_section_exists` | ✅ |
| Killer Case 4 components | `test_killer_case_four_components` | ✅ |
| Defect-First Workflow 5 categories | `test_defect_first_workflow_five_risk_categories` | ✅ |
| Boundary checklist 12 items | `test_boundary_checklist_has_twelve_items` | ✅ |
| Anti-examples >= 8 | `test_anti_examples_minimum_count` | ✅ |
| Anti-examples expanded (snapshot + impl details) | `test_anti_examples_expanded_count` | ✅ |
| Bug-Finding 7 techniques | `test_bug_finding_techniques_seven_entries` | ✅ |
| Target Type Adaptation 5 types | `test_target_type_adaptation_five_types` | ✅ |
| Reporting integrity | `test_reporting_integrity_section_exists` | ✅ |
| Output killer case report | `test_output_expectations_include_killer_case_report` | ✅ |
| Go Version Gate | `test_go_version_gate_exists`, `test_go_version_gate_covers_key_features` | ✅ |
| Generated Code Exclusion | `test_generated_code_exclusion_patterns` | ✅ |
| Multi-Package Coverage | `test_multi_package_coverage_guidance`, `CoverageScopeGuardTests` (5) | ✅ |
| High-Signal Budget (mode-aware) | `test_high_signal_test_budget_range`, `test_mode_aware_case_budget` | ✅ |
| Test Structure parallel safety | `test_test_structure_parallel_safety` | ✅ |
| Workflow version + exclusion steps | `test_workflow_includes_version_and_exclusion_steps` | ✅ |
| Workflow step 0 mode selection | `test_workflow_step_zero_mode_selection` | ✅ |
| Incremental Mode 3 flows | `test_incremental_mode_three_flows` | ✅ |
| Output version/exclusion info | `test_output_expectations_include_version_and_exclusion` | ✅ |
| Output includes mode | `test_output_expectations_include_mode` | ✅ |
| Light mode output reduction | `test_light_mode_output_reduction` | ✅ |
| Scorecard weight tiers | `test_scorecard_has_weight_tiers`, `test_scorecard_critical_items` | ✅ |
| SKILL.md line budget (≤ 510; 500 → 520 in round 5, back to 510 in round 7, see the test's comment) | `test_skill_md_stays_within_line_budget`, `test_the_line_budget_still_constrains_the_file`, `test_coverage_md_states_the_budget_the_test_enforces` | ✅ |
| boundary-scorecard.md reference exists | `test_boundary_scorecard_reference_exists` | ✅ |
| boundary-scorecard.md PASS criteria | `test_boundary_scorecard_has_pass_criteria` | ✅ |
| Shuffle guidance | `test_shuffle_guidance_exists` | ✅ |
| Fuzzing collaboration | `test_fuzzing_collaboration_guidance` | ✅ |
| PR-diff scoped testing | `test_pr_diff_scope_section_exists` | ✅ |
| JSON summary output | `test_json_summary_exists` | ✅ |
| Execution Modes section | `test_execution_modes_section_exists` | ✅ |
| Mode selection criteria | `test_mode_selection_table_exists` | ✅ |
| Mode requirements table | `test_mode_requirements_table_exists` | ✅ |
| Mode declaration required | `test_mode_declaration_required` | ✅ |
| Light Scorecard 7 checks | `test_light_scorecard_exists` | ✅ |
| Light Scorecard Critical items | `test_light_scorecard_critical_items` | ✅ |
| Light Boundary Check 5 items | `test_light_boundary_check_exists` | ✅ |
| Mode-aware Killer Case | `test_mode_aware_killer_case` | ✅ |
| Mode-aware Defect Workflow | `test_mode_aware_defect_workflow` | ✅ |
| Property-Based Testing section | `test_property_based_testing_section_exists` | ✅ |
| Property-Based Testing quick ref | `test_property_based_testing_quick_reference` | ✅ |
| Property-Based Testing mode applicability | `test_property_based_testing_mode_applicability` | ✅ |
| Property-Based Testing reference file | `test_property_based_testing_reference_exists` | ✅ |
| JSON summary gated to Standard+Strict | `test_json_summary_gated_to_standard_strict` | ✅ |
| Config mode key documented | `test_config_mode_key_documented` | ✅ |
| Config mode is floor not override | `test_config_mode_is_floor_not_override` | ✅ |
| Config example has mode key | `test_config_example_has_mode_key` | ✅ |
| Workflow step 6 mode-aware budget | `test_workflow_step_six_mode_aware_budget` | ✅ |
| Strict target count not universal | `test_strict_target_count_is_not_universal` | ✅ |
| Target count decides neither Light nor Strict | `test_target_count_decides_neither_light_nor_strict` | ✅ |
| Collection transforms excluded from Light | `test_collection_transforms_excluded_from_light`, `test_light_description_excludes_collection_transforms` | ✅ |
| Invariant pattern in mode selection | `test_invariant_pattern_in_mode_selection` | ✅ |
| Invariant patterns the same in all three lists | `test_invariant_patterns_are_the_same_in_every_list` | ✅ |
| Light mode auto-promotes on invariant | `test_light_mode_auto_promotes_on_invariant` | ✅ |
| Workflow step 12 gated | `test_workflow_step_twelve_gated` | ✅ |
| Trivial commutativity excluded | `test_trivial_commutativity_excluded` | ✅ |
| Light scorecard N/A handling | `test_light_scorecard_na_handling` | ✅ |
| Incremental mode is mode-aware | `test_incremental_mode_is_mode_aware` | ✅ |
| No force-Light config path in PBT | `test_no_force_light_config_path_in_pbt` | ✅ |
| Config example comment matches floor | `test_config_example_comment_matches_floor_semantics` | ✅ |
| Incremental add-tests flow mode-aware | `test_incremental_add_tests_flow_is_mode_aware` | ✅ |

## Golden Fixtures (`test_golden_scenarios.py`)

`GoldenScenarioRuleCoverageTests` has one test per fixture: the rules the fixture names must be
in SKILL.md or the references.

### Test Generation (should produce tests)

| ID | Scenario | Target Type | Mode | Techniques Verified |
|----|----------|-------------|------|---------------------|
| 001 | Pure function with slice boundary | Package-level functions | Standard | Off-by-One, Collection Mapping |
| 002 | Service method with repo dependency | Service interface | Standard | Dependency Error Propagation, Mutation-Resistant |
| 003 | Handler with goroutine fan-out | Service interface | Strict | Concurrency, Race detection, Error fan-in |
| 006 | List transform method | Service interface | Standard | Collection Mapping, Off-by-One |
| 007 | HTTP handler with JSON body | HTTP handler | Standard | Mutation-Resistant, Dependency Error |
| 008 | CLI command runner with flags | CLI command/runner | Standard | Dependency Error, Off-by-One |
| 009 | Auth middleware pass/block/error | Middleware | Strict | Branch Completeness, Mutation-Resistant |
| 010 | Simple pure function (Light mode) | Package-level functions | Light | Mutation-Resistant |
| 011 | Encode/Decode roundtrip (property-based) | Package-level functions | Standard | Property-Based Testing, Roundtrip |
| 012 | Concurrent map read/write (race trigger) | Service interface | Strict | Concurrency, Race detection |
| 013 | Payment service (scorecard tier weighting) | Service interface | Standard | Mutation-Resistant, Dependency Error |
| 014 | Event serializer (Strict, property required) | Package-level functions | Strict | Property-Based Testing, Roundtrip |
| 015 | Order FSM (Strict state machine) | Service interface | Strict | Branch Completeness, Context cancellation |

### Exclusions (should NOT produce tests)

| ID | Scenario | Exclusion Reason |
|----|----------|-----------------|
| 004 | Protobuf generated file | generated_code |
| 005 | Trivial getter with no logic | anti_example |

## Behavioral Eval (`test_behavioral_killer.py`)

Every test above is a **documentation-contract** check — it asserts a rule
*string* is present, not that the skill's advice actually works. This layer
(`BehavioralKillerTests`) executes real Go to validate the skill's two headline claims on
fixed fixtures:

| Test | Proves |
|------|--------|
| `test_generated_test_compiles_and_vets` | a killer-case test in the skill's pattern compiles and passes `go vet` |
| `test_killer_case_passes_on_correct_impl` | the killer case passes on a correct slice-transform |
| `test_killer_case_kills_mutation` | the killer case **fails** on an off-by-one that drops the last element — it really kills the mutation |
| `test_weak_assertion_misses_mutation` | an existence-only (`len != 0`) assertion **passes** on the same mutation — the concrete reason mutation-resistant assertions (Critical #5) are mandatory |
| `test_race_detector_catches_real_race` | `go test -race` flags a genuine unsynchronised shared write (validates go-core MUST #10) |
| `test_shipped_pr_discovery_pipeline_resolves_packages` | the PR-discovery pipeline **as shipped** in `references/pr-diff-scoping.md` (only its file-name source swapped) resolves changed files → package import paths for real (guards the macOS `xargs -d` / bare-path-`go list` bug). Replaced a hand-typed copy of the pipeline in round 9 |
| `test_synctest_timeout_example_runs_and_kills_a_missing_deadline` | the synctest example in `references/concurrency-testing.md` runs as shipped on Go 1.25+, a one-hour fake wait takes no real time, and with the deadline dropped the killer subtest fails with the documented message |
| `test_synctest_turns_a_hang_into_a_deadlock_failure` | the documented claim that a dropped deadline plus an upstream waiting only on `ctx.Done()` fails with `deadlock: all goroutines in bubble are blocked` instead of hanging |
| `test_injected_wait_example_runs_and_kills_a_flat_backoff` | the pre-1.25 injected-wait example runs as shipped and fails with `waits = [1s 1s], want [1s 2s]` on a flat backoff |
| `test_uncovered_block_command_lists_only_the_missed_blocks` | the SKILL.md command for a target's never-executed blocks lists exactly the one missed block of `target.go` and nothing from other files |
| `test_uncovered_block_command_holds_on_a_merged_profile` | the same command on a `-coverpkg` profile lists nothing for a function another package's tests cover fully, although the profile also holds zero records for its blocks |
| `test_shipped_overlay_kill_recipe_fails_the_mutant_and_never_edits_the_source` | the shipped kill check runs as written: the mutant fails, the clean run passes, the source bytes are unchanged |
| `test_shipped_overlay_necessity_recipe_replaces_the_test_file_too` | the shipped necessity check runs as written, with the mutant and the reduced test file both in the overlay |
| `test_overlay_key_must_match_gos_view_of_the_path` | behind an explicit symlink, an overlay key from `$PWD` applies and one from `$(pwd -P)` is ignored without a word — the fourth fake-kill row |
| `test_removing_an_assertion_can_still_leave_the_mutation_caught` | that **"kills the mutation" and "this assertion is indispensable" are different claims**: with the dropped-tail mutation applied, deleting the length assertion still fails — the identity assertion catches it. So the old mandatory "if this assertion is removed the bug escapes" statement was false for this very test |
| `test_coverpkg_console_line_lies_while_the_profile_tells_the_truth` | runs the **shipped** § Multi-Package Coverage recipe on a 2-package module where `lib` has no `_test.go`: the console prints `covfix/lib coverage: 0.0%` while the merged profile reports `lib.Add` at 100%. Both halves are pinned, which is why "has no `_test.go`" is no longer an exclusion reason |

**What this does NOT prove — read before trusting it.** These tests validate the
*methodology the skill prescribes*, on hand-authored fixtures. They do **not** by
themselves prove an LLM driving the skill emits such a test — that is what the
skill-output grader (below) adds, and a full guarantee still needs the opt-in
live run. They also cover a small set of defect shapes (dropped-tail, data race,
PR discovery); others (mapping-key swap, nil-deref, context leak) are still only
asserted as doc text, not executed. The value is narrow but real: the skill's
central promise — "a killer case catches the defect it names; a weak assertion
does not" — is executable and regression-guarded instead of asserted in prose.

Skips (never fails) only on genuine **environment** failures — `go` absent, no
writable temp dir, or a trivial known-good program failing to compile (a broken
or mismatched toolchain). The harness drops any inherited `GOROOT` so a stale
one can't poison the build, and the readiness check is a real `go build` of a
trivial program, not a version probe. A *fixture* compile/assertion failure is
never skipped — it surfaces as a real failure. So CI without a working Go
toolchain stays green, while a real regression still fails loudly.

## Regression Guards (`test_skill_contract.py::EngineeringReliabilityGuardTests`)

Guards for the correctness fixes, so a future edit that breaks them fails loudly
(the reviewer's point: "the rules are right now, but nothing catches a regression").
Each pins a rule that was previously wrong:

| Guard | Pins |
|-------|------|
| `test_no_xargs_d_in_any_command` | no fenced command uses GNU-only `xargs -d` (prose may still name it as the pitfall) |
| `test_pr_discovery_uses_portable_readloop` | discovery uses the portable `while IFS= read` + `./`-prefix + `go list "$d"` form |
| `test_pr_discovery_documents_dot_prefix_reason` | the "bare path = import path" reason is documented |
| `test_target_count_not_standalone_trigger_in_table` | the Mode-Selection *table cell* says count is not a standalone Strict trigger |
| `test_mode_rule_says_risk_not_count` | the risk-driven-not-count-driven rule is present |
| `test_table_driven_requires_two_plus_cases` | table-driven is gated to 2+ cases in both the mode table and the scorecard |
| `test_race_precedence_documented` | `race.required config > PR scope > mode default` + the `false` override are documented |
| `test_case_budget_is_soft_ceiling_not_minimum` | budgets are soft ceilings, not minimums to pad to |

### `CoverageScopeGuardTests` — round-4 coverage-scope fix

The skill used to say a package with no `_test.go` "reports 0% — exclude it from gate
calculations". Under `-coverpkg` that console line is not the package's coverage, so the
rule discarded genuinely covered code *and* hid genuine gaps. Every guard below is scoped
to § Multi-Package Coverage, so a mention elsewhere in SKILL.md cannot satisfy it.

| Guard | Pins |
|-------|------|
| `test_gate_number_is_read_from_the_merged_profile` | the gate number comes from `go tool cover -func`, not the console |
| `test_console_zero_percent_is_documented_as_misleading` | the section explains *why* the 0.0% line is unusable |
| `test_absence_of_a_test_file_is_not_an_exclusion_reason` | the rejecting sentence is the one that names `_test.go`, and it routes to "coverage gap" |
| `test_old_exclude_because_zero_percent_rule_is_gone` | the reverted wording cannot come back |
| `test_valid_exclusions_are_enumerated_by_reason` | exclusions are justified by reason (generated / `cmd/**` / out of scope / vendored) |

### `KillLabelSweepTests` — every copy, not the cited one

Round 4 fixed SKILL.md and left `bug-finding-techniques.md` shipping a second **report
template** that produced an unlabelled claim. Round 5 retired the blanket "if this
assertion is removed…" sentence from 10 places across SKILL.md and four references. The
sweep walks every asset and splits prose, non-`go` fences and `go` fences, because the
three carry different obligations.

| Guard | Pins |
|-------|------|
| `test_indispensability_wording_only_where_the_check_is_defined` | any remaining discussion of removing an assertion sits with the necessity check that decides it — the unverifiable mandate cannot return under a new heading |
| `test_every_killer_case_report_template_carries_the_kill_label` | every fenced report template (identified by `Defect hypothesis:`) carries the mandatory `Kill:` status; plus anti-vacuity that the sweep found a template at all |
| `test_go_template_comments_state_the_kill_check` | all 7 in-code comments state the kill check instead of asserting indispensability |

### `KillerCaseVerificationGuardTests` — round-4/5 evidence fix

"If this assertion is removed, the known bug can escape detection" is a claim about a
defect that is *not in the code*. Nothing required running anything, so a hypothesis was
reported in the grammar of a result. Round 4 made the report carry a verification label.
Round 5 retired the sentence — "kills the mutation" and "this assertion is indispensable" are
different claims — and named the label after the claim it carries: `Kill: Verified` /
`Kill: Unverified`. `test_retired_verification_label_cannot_return` keeps the round-4 spelling
off the shipped surface.

| Guard | Pins |
|-------|------|
| `test_hard_rule_requires_a_kill_label` | the Hard Rules bullet demands `Kill: Verified` / `Kill: Unverified` |
| `test_unverified_kill_is_labelled_a_hypothesis_not_a_result` | the skill says plainly that unverified ≠ demonstrated |
| `test_hard_rule_forbids_an_unchecked_necessity_claim` | the rule forbids the indispensability claim without its own check **and** explains the distinction |
| `test_killer_case_definition_component_four_is_the_kill_check` | component 4 is the kill check; necessity is separate and optional |
| `test_workflow_step_twelve_requires_execution` | step 12 says "by executing it", injects the defect with `go test -overlay`, and asks for no revert, because the source file is never edited |
| `test_output_expectations_report_the_kill_status` | the report format carries the kill status and gates the necessity claim |
| `test_reference_separates_the_two_experiments` | § Verifying the Kill ships both procedures with **different conclusions**, says a still-failing test *refutes* necessity, and states that necessity is a property of an (assertion, defect) pair |
| `test_scorecard_item_eleven_scores_the_kill_status` | scorecard #11 scores the kill status; an honest `Unverified` PASSES, an unlabelled claim FAILS, and a necessity claim is not required |

### `SkipIsNotCoverageGuardTests` / `HypothesisMustBeCheckableGuardTests` — round 6

Both round-6 holes were skill-level rules as well as grader bugs: the same confusion
marks a boundary item `Covered` on the strength of a case that skipped, or writes into a
hypothesis a contract the assertions cannot see.

| Guard | Pins |
|-------|------|
| `test_reporting_integrity_says_a_skip_is_not_verification` | Reporting Integrity states `--- SKIP` is discovered, not verified — and blocks `Kill: Verified` on it |
| `test_anti_examples_reject_skip_as_a_pass` | `t.Skip()`-to-pass is an anti-example |
| `test_boundary_checklist_marks_a_skipped_case_as_a_gap` | a skipped case does not make its checklist item `Covered` |
| `test_each_hypothesis_must_name_the_change_that_violates_it` | the workflow requires a mutation per hypothesis, and calls an unmutatable hypothesis "not checkable as written" |
| `test_supplying_the_input_is_not_verification` | the rule names its concrete counterexample (`var out []string`), not just the abstraction |
| `test_anti_examples_reject_length_only_nil_coverage` | `len(nil) == 0` is named as the reason a length assertion cannot verify a nil-vs-empty contract |
| `test_reference_documents_the_nil_versus_empty_trap` | `bug-finding-techniques.md` documents the trap and routes the decision through the **contract**, not the current implementation |

## Skill-Output Eval (`test_llm_skill_eval.py`)

Grades an actual **skill-driven response** — the layer the earlier ones could not
reach. `grade(output, fixture)` scores: correct mode, real defect hypotheses, the
report contract (scorecard + required report markers + a JSON summary), and the
behavioral check — a Go test that compiles, PASSES on the correct source, and FAILS
on the mutation. `LiveSkillEval` installs the skill in a scratch module, invokes
`/unit-test`, and grades the test file the model wrote through the same `grade()`, gated
on `UNIT_TEST_SKILL_EVAL_CMD` (skipped otherwise). See `llm_eval/README.md`.
`GraderSelfTest` proves that the grader passes the good exemplar and rejects each broken
variant of it for the intended reason.

Round 7 made this layer a **corpus** rather than a single case.
`EveryFixtureDiscriminatesTest` discovers every `llm_eval/*/meta.json` and requires each
fixture's `good.md` to pass and its `bad.md` to fail, with a floor of 2 fixtures so an empty glob cannot read as
green; the live arm runs the same corpus. The second fixture, `service_mapping`, is a
Service-interface target, which puts four techniques under execution that were previously
only asserted as doc text: dependency-error **wrapping** (`%w` vs `%v` — the mutated error
carries an identical message and only `errors.Is` can see the difference), no-partial-
payload on error, wrong-key mapping (a self-link preserves length, order and every ID),
and terminal-branch completeness.

### Round-4: two ways the grader used to pass a broken response

**1. A response whose Go code did not compile came back as a SKIP.** `_GoRunner` now
returns three states, and only a genuine environment fault skips:

| Outcome | Meaning | On the correct source | On the mutated source |
|---------|---------|----------------------|----------------------|
| `PASSED` | the binary ran, tests passed | required | **not a kill** — weak assertion |
| `FAILED` | the binary ran, a test failed | graded as a failure | the kill |
| `NO_RUN` | nothing ran (build/vet error, or no test function) | graded as a failure — for a test-generation skill this is the headline defect | **invalid mutation**: a kill cannot be credited |
| *skip* | `go` absent, no temp dir, unresolved module download, or an exit with neither a diagnostic nor a test result | not a grade | not a grade |

`preflight()` builds a trivial known-good program first, so a compiler diagnostic
afterwards is about the *code*, not the toolchain. Note also that `go test` exits 0
and prints an `ok` line for `[no tests to run]` — success by exit status and by
prefix, executing nothing. That is `NO_RUN`.

**2. A `json` fence containing the literal text `NOT JSON` scored as a pass.** The
block is now parsed and cross-checked by `grade_json_summary`, mutation-tested by
`JsonSummaryContractTests` (go-free, so it runs everywhere):

| Check | Rejects |
|-------|---------|
| parses, and is an object | `NOT JSON`, a bare array, a missing block |
| required sections/fields (from `meta.json`, incl. every `targets[]` entry) | a summary too thin to ingest |
| `summary.score` is `N/M` and equals the sum of the tier counts | a score that contradicts its own scorecard |
| `summary.pass` equals the tier verdict | `pass: true` with a Critical FAIL or a tier below minimum |
| `coverage.met` agrees with `line_pct` and `gate`; below the gate it may be true only with `coverage.unreachable` entries, each `file.go:line — reason` | a met-gate claim the numbers refute |
| `coverage.measured: false` goes with `null` for `line_pct` and `met`, and with `null` in place of `true` for `summary.pass`; `true` goes with values | a number or a PASS for a run that measured nothing, a PENDING for one that did, a PENDING over tier counts that already fail |
| `race.clean` implies `race.executed` | a clean race result that was never run |
| `summary.score` also appears in the prose | a report whose human and machine verdicts disagree |

The tier minimums **and tier sizes** are **parsed out of
`references/boundary-scorecard.md`**, not copied into the grader — a second copy of a
documented threshold drifts silently. A reference that stops stating them, or that is
internally inconsistent (tiers not summing to the grand total), raises rather than
grading against a guess. Both raises have their own test, because a mutation run showed
the second guard was unbound: the test asserting the shipped reference *is* consistent
stayed true whether or not the guard fired, so deleting the guard survived. An `assert`
in shipped code with no test that makes it fire is not a check.

**Round 5: two more ways a semantically wrong report scored clean.**

*Wrong types disabled the checks.* Every consistency rule used to be guarded by an
`isinstance` test, so `"critical_pass": "three"` skipped the score and verdict
comparisons entirely and graded clean. Types are now validated first, from the fixture's
`json_field_types` (which is also the required-field list — one list, not two), and the
consistency rules then run unconditionally. `int` rejects `true`, since `bool` is an
`int` subclass in Python. Ranges are checked too: tier totals must match the scorecard's
tier sizes, `*_pass` must lie in `0..total`, percentages in `0..100`, `cases >= 1`.

*Coverage and the verdict were not linked.* A report could state `line_pct: 20`,
`met: false` and `13/13 PASS` — every field locally consistent, the verdict impossible.
The coverage gate is Critical item 13, so a **measured** miss (the restricted N/A covers
only *unmeasured* coverage) must show as a failed Critical item and an overall FAIL.

| Round-5 check | Rejects |
|---------------|---------|
| declared type per field | `"critical_pass": "three"`, `"critical_pass": true` |
| tier totals vs. the scorecard's tier sizes | `standard_total: 4` when the tier has 5 items |
| `0 <= *_pass <= *_total`, `0 <= pct <= 100`, `cases >= 1` | counts and percentages outside their range |
| `met: false` with a measured miss ⇒ Critical FAIL ⇒ overall FAIL | 20% coverage reported as 13/13 PASS |

### Round-5/6: report vs. code (`_grade_report_matches_code`, `_grade_mutations`)

Format checks never look at the code, so the exemplar itself claimed 5 cases and
hypotheses H1+H2 while shipping a single 3-element input — and passed. `run()` now uses
`go test -v`, so what the toolchain did is observable.

Round 6 then found two ways a case could satisfy the round-5 checks while verifying
nothing, both reproduced against the shipped exemplar:

| Round-6 hole | What passed | Fix |
|--------------|-------------|-----|
| **Skipped counted as executed** — the collector took PASS, FAIL and SKIP alike | making the two H2 subtests `t.Skip()`, changing nothing else → `(True, [])` | `case_results` keeps each case's **status**; `verified_cases` drops SKIPs. A hypothesis needs a matching case that reached a verdict, and this fixture reports any skip at all (`allow_skipped_cases: false`) |
| **A hypothesis with no mutation** — H2 promised "empty but NON-NIL" and only H1 had one | changing the implementation to `var out []string` left all four exemplar cases passing: `len(nil) == 0` | **every hypothesis owns a mutation**, and the emitted test must kill each. "Covered" now means the stated behaviour is asserted, not that the input was supplied |

| Check | Rejects |
|-------|---------|
| `sum(targets[].cases)` equals the cases that ran | "5 cases" over a file that runs 1 |
| each hypothesis's `case_pattern` matches a **verified** case | a `t.Skip()`ped case standing in as coverage |
| any skip, unless the fixture allows it | a case reporting `--- SKIP` for a pure function |
| each hypothesis's mutation is killed | a hypothesis stated in prose and unasserted in code |
| `coverage.line_pct` is the coverage of the gated code in that run's profile, with one point of tolerance that must not lift it over the gate (`_grade_line_pct`; `MeasuredLinePctTests` need no Go) | "85%" for a test that covers 100% or 40%; a profile without any statement is reported, not read as agreement |
| below the gate, `coverage.unreachable` lists every block of the gated code that the emitted test never ran, read from that run's profile (`_grade_unreachable_blocks`; matching rules in `UnreachableListTests`, which need no Go) | one listed block that excuses other untested branches |

`case_results` counts leaves only — a parent test containing subtests is a group,
not a case. This is not semantic analysis; it compares things that already have to agree.
It assumes the response's fenced Go block is the complete test for the target, which is
what the eval prompt asks for.

The fixture's three parallel lists (`hypothesis_keywords` / `required_case_patterns` /
`mutation`) collapsed into one `hypotheses` array, each entry carrying its wording, its
required case, its mutation and its `contract_evidence`. They could disagree — and did:
H2 appeared in two of the three and had no mutation, which is exactly how its promise
went unverified.

**`validate_fixture` — the other direction of the same error.** Asserting a behaviour the
code under test never promised is a defect too: it invents a requirement. The round-6
mutation run found nothing checked this — deleting the non-nil contract from `sut.go`'s
doc comment left the exemplar passing. Each hypothesis now declares `contract_evidence`,
a regex that must match the source, and a fixture whose hypothesis is not grounded (or
declares no evidence at all) fails before any response is graded.

**Honesty:** the CI self-test proves the *grader* works; it does not prove a live
model passes. Only the opt-in live run does — that is the standing ceiling.

### Round 7 — the guards that could not fail

An external evaluation ran **eight mutations against SKILL.md; six survived.** Not
obscure ones: the coverage-gate number in the section that defines it, the
Mode-Requirements cell that makes a killer case mandatory in Standard, the Light
scorecard's PASS bar and both its tier minimums, and five reference pointers rewritten to
a file that does not exist. The full 166-test suite stayed green through all six.

The cause is one pattern, and it is the pattern this skill's own Critical item 5 is
about: **an assertion satisfied by an unrelated match.** `assertIn(">= 80%", skill)` over
a 500-line document is green as long as *any* occurrence survives, so editing the one
that decides the gate changes nothing. Where the assertion was scoped, it checked the row
*label* and never the cell. The Go-executing layers were never affected — they run code,
and code cannot be satisfied by a coincidence.

| Guard (`NormativeValueGuardTests`) | Pins | Mutation it was shown to kill |
|---|---|---|
| `test_coverage_gate_number_is_pinned_inside_its_policy_section` | the gate, sliced to § Coverage Gate Policy, and that the section states exactly one gate | `>= 80%` → `>= 75%` there only |
| `test_mode_requirements_cells_are_pinned` | every normative cell of the Mode-Requirements table, parsed | `Killer Case per target` Standard → `Skip` |
| `test_mode_requirements_has_no_unpinned_row` | the exact row set, so a new row must be pinned | re-adding `Removal Risk Statement` |
| `test_light_scorecard_pass_bar_is_pinned_and_consistent` | the PASS bar with denominators **derived** from the table's own Tier column, plus satisfiability | `total >= 6/7` → `3/7`; tier minimums → 0 |
| `test_case_budget_is_the_same_number_in_all_three_places` | the three copies of the per-mode budget must agree | `3-6` → `1-99` in the mode table |
| `test_json_summary_fields_match_every_eval_fixture` | SKILL.md's JSON example and every fixture's `json_field_types` are one schema | a field documented in one and not the other |
| `test_scorecard_tiers_agree_between_skill_and_reference` | SKILL.md's tier lists vs. the reference the grader parses | Critical `5, 11, 13` → `5, 11, 12` |

| Guard (`ShippedSurfaceIntegrityTests`) | Pins |
|---|---|
| `test_every_reference_pointer_resolves` | every `references/*.md` pointer in SKILL.md **and** in each reference resolves on disk; anti-vacuity floor of 5 pointers |
| `test_every_reference_file_is_reachable` | the other direction — a reference nobody points at is never loaded |
| `test_retired_verification_label_cannot_return` | the round-5 rename: `Kill:`, never `Verification:` |
| `test_retired_removal_risk_requirement_cannot_return` | the retired sentence may be *named as retired* and nowhere else — the allow-list is the safe shape, so an unrecognised mention fails |
| `test_the_kill_label_is_spelled_one_way_everywhere` | anti-vacuity for the two above: the replacement label must actually be present |

**Two live contradictions were removed from the shipped text**, both survivors of round 5:

- SKILL.md carried `| Removal Risk Statement | Skip | Required | Required |` — a
  `Required` cell for an obligation retired two rounds earlier, defined nowhere else, and
  contradicted by the Hard Rules three screens above it. Replaced by the requirement that
  is real (`Kill: Verified`/`Unverified`).
- `killer-case-patterns.md`'s header described a component the templates do not carry and
  named the label `Verification: Verified`. A model reading the reference before SKILL.md
  would emit a label scorecard item 11 scores as *unlabelled*, i.e. a FAIL.

Round-7 mutation run: **10 mutations, 10 killed**, against a verified-effective harness
(a control mutation was killed and an unchanged baseline was green first).

## Round 8 — execution layer (2026-09-25)

Rounds 4–7 hardened the grader and the doc contract. None of them touched what the skill lets
the agent *run*. Three defects, each reproduced before the fix:

| Guard | Defect it pins |
|---|---|
| `ToolApprovalSurfaceTests` | `allowed-tools` pre-approved `go test*`, `go build*`, `go vet*`, `go list*`, `git diff*`, `go tool cover*`, `sort *`. Reproduced: `go vet -vettool=<script>` and `go test -exec <script>` ran an arbitrary script (and `go test -exec` printed `ok` with no test run); `git diff --output=<file>` and `sort -o <file>` wrote arbitrary files. No shell command is pre-approved now: the allow-list `SAFE_BASH_RULES` is empty. `test_edit_is_granted_wherever_write_is` pins the other direction: `Write` was granted without `Edit`, so an installed run could not add cases to an existing test file |
| `KillCheckNeverEditsTheSourceTests` + the two executed `test_shipped_overlay_…` tests | the kill check `cp`-ed the source to `/tmp`, mutated it in place and copied it back — an interrupted session ships the defect, and the sandbox refuses the `/tmp` backup. It now uses `go test -overlay`; the behavioral tests run the shipped recipe and assert the mutant fails, the clean run passes and the source bytes are unchanged. Both were mutation-checked: dropping `-overlay` fails both; dropping the test-file `Replace` entry fails the necessity test |
| `test_sandbox_build_cache_workaround_is_documented` | in Claude Code's sandbox the default build cache is unwritable (`go test` → `operation not permitted`); this skill's own harness set `GOCACHE` while SKILL.md told the agent nothing |

Two tests pinned the old flow and were rewritten, not deleted: they required step 12 to say
"revert" and the reference to say "Revert every mutation"; now step 12 must not.

## Round 9 — coverage scope, time, size (2026-12-04)

From a fresh review; each finding was reproduced or read from the shipped text first.

| Guard | Defect it pins |
|---|---|
| `CoverageGateScopeTests` | the gate was the package total as a Critical item: good tests for one function in a package of untested code FAILED, and "add cases until the gate is met" led into code nobody asked about. Now each **test target** must reach the gate (package total reported); package scope only for package-wide tasks or `coverage.scope: package`. Light incremental scored coverage while Standard incremental did not, and its "N/A with rationale" contradicted L7's restricted N/A — both incremental variants now score coverage only when the task adds tests. Scope reaches the config example and the JSON (`coverage.scope`). § Coverage Gate Policy is the one place that assigns a scope (`test_only_the_policy_assigns_a_scope`) |
| `test_rejects_an_unknown_coverage_scope`, `test_rejects_a_report_without_a_coverage_scope` | the grader checks the new field; both eval fixtures declare it |
| `TimeDependentCodeGuideTests` + 3 executed examples | "isolate time" had no technique behind it. `references/concurrency-testing.md` § Time-Dependent Code: `testing/synctest` (1.25; Go 1.24.0 had only the `GOEXPERIMENT` `Run` form — measured) and an injected wait below it; the version gate gained `t.Context` (1.24) and `testing/synctest` (1.25) |
| `test_an_ignored_overlay_is_named_as_a_fake_kill` + `test_overlay_key_must_match_gos_view_of_the_path` | found while writing this round's own overlay tests: go takes the directory from `$PWD` when valid, and silently ignores a key that is not its path for the file — the mutant never builds, the test passes, and check B would report a necessity that does not exist |
| `test_pr_diff_scope_section_exists` (rewritten) | the PR-Diff section, used only in a CI/PR context, moved to `references/pr-diff-scoping.md` behind a pointer; `Bash(dirname *)` left `allowed-tools` because `dirname` only ever runs inside that pipeline, whose other stages ask anyway (`SAFE_BASH_RULES` is now empty) |
| `RegressionEntryPointTests` | `run_regression.sh` ran a validator from `$HOME/.codex` whenever the file existed; without PyYAML there it exited at step 1 and no test ran. The external validator is now opt-in (`SKILL_CREATOR_VALIDATOR`); the suite checks the frontmatter. Seen failing against the old script |

Every new guard was mutation-checked: 12 edits to SKILL.md, the references and the grader,
each applied exactly once in a scratch copy, each turned its test red (12/12).

Kept on purpose: the per-mode case budget's three copies — round 7 chose to keep them and
pins their agreement (`test_case_budget_is_the_same_number_in_all_three_places`).

## First live run, and what it needed (2026-12-14)

| Guard | Defect it pins |
|---|---|
| `UnrunnableEnvironmentTests` | with `go` denied, the model wrote "Scorecard: not scored" and no JSON. SKILL.md now says that both are still due, with `PENDING (not run)` in place of PASS (a FAIL that the code alone shows stays FAIL), and the JSON can carry "not measured" |
| `ExemplarQuotedLineTests` | the good exemplars quoted `file.go:line` numbers from before a comment was added; each quoted line must now be the function, or the call that reports the quoted message |
| `test_grade_rejects_a_scorecard_that_was_not_scored` | another run wrote "Scorecard: not computed", and the grader accepted it because the word was there; it now wants an `N/13` result |
| `test_mode_is_declared_in_a_form_a_grader_can_read` | the model wrote "Standard mode", which the grader could not read |
| `LiveHarnessWiringTests` | the live harness pasted SKILL.md into the prompt and listed the expected outputs; it now installs the skill and sends a one-line request |
| `SkipDecoratorPlacementTests` | a helper inserted above a test class took the class's `skipIf`, and 16 tests crashed on a runner without Go |

## Coverage Summary

| Metric | Count |
|--------|-------|
| Total golden fixtures | 15 |
| Test generation (positive) | 13 |
| Exclusions (negative) | 2 |
| Target types covered (rule text) | 5/5 (Service, Function, Handler, CLI, Middleware) |
| Target types covered (**executed** skill-output grading) | 2/5 (Function, Service) — round 7 lifted this from 1/5 |
| Modes covered | 3/3 (Light 1, Standard 7, Strict 5) |
| Skill-output eval fixtures | 2 (`slice_transform`, `service_mapping`) |
| Reference documents (`references/*.md`) | 6 |

Per-file test counts are deliberately **not** listed here. A hand-maintained total is
a second copy of a number the suite already knows, and it goes stale on the next
commit while still reading as authoritative. Get the current figures from the suite:

```bash
python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v   # names + total
```

**Runtime.** The suite is minutes, not seconds: every skill-output grading compiles and
runs a Go module per hypothesis mutation, each with its own empty build cache, and round 7
added a second fixture with four of them. Expect roughly 4 minutes on an idle machine; a
loaded one has taken 16. That is past the default timeout of a single agent shell call, so
run it in the background or raise the timeout — and read the final `OK` / `FAILED` line,
because a truncated transcript that stops mid-test looks exactly like a pass.

## Gap Analysis

When adding a new rule to SKILL.md or references:

1. Add a golden fixture that exercises the rule.
2. Add a contract test that verifies the rule text exists.
3. Update this matrix. `CoverageMatrixTests` fails when it names a test that does not exist or
   leaves out a test class.

### Known Coverage Gaps (TODO for future fixtures)

| Scenario | Category | Priority |
|----------|----------|----------|
| **Defect-seeded A/B**: no measurement shows that the methodology finds more bugs. The one comparison of defect detection (2026-09-19; its report is not in the repository) found both arms level on seeded bugs. The 2026-03 A/B measured reports, not detection: 12 of the 13 without-skill failures were methodology-level, with identical core-path coverage. So "prioritize bug discovery over test volume" has no measured support yet | effect | **High** |
| Live LLM skill-output eval wired to a backend (grader + opt-in hook exist, and the live arm now runs every fixture; needs a CI-available model) | behavioral | Medium |
| Skill-output fixtures for the remaining 3 target types (HTTP handler, CLI, middleware) and for Light and Strict modes — round 7 took this from 1 fixture to 2 | behavioral | Medium |
| Skill-output fixtures for the untested defect shapes (nil-deref, context leak, concurrency) | behavioral | Medium |
| gRPC handler target type | target_type | Low |
| Golden file / snapshot test anti-example | anti_example | Low |
| Fuzzing + unit test collaboration example | technique | Low |
| Shuffle-dependent test detection | technique | Low |

Closed since last revision: PR-diff scope now has an executable fixture
(`test_shipped_pr_discovery_pipeline_resolves_packages`); the round-2/3 correctness fixes
now have regression guards; skill-output grading exists (self-tested in CI).

Closed in round 4: an uncompilable response is graded as a failure instead of skipped;
an uncompilable mutation can no longer be credited as a kill; the JSON summary is
parsed and cross-checked instead of merely fence-matched; the multi-package coverage
rule is executed against a real 2-package module; the killer-case removal-risk
statement carries a verification status. Every round-4 rule was mutation-checked —
each guard was broken in turn and the matching test failed (17/17), with a skipped
test counted as SURVIVED, not as a kill.