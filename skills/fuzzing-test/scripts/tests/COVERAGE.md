# Fuzzing-Test Skill — Test Coverage Matrix

Four test layers, in increasing strength of evidence:

| Layer | File | What it proves | What it does **not** prove |
|-------|------|----------------|----------------------------|
| 1. Contract | `test_skill_contract.py` | The skill document contains the required sections, rules, and thresholds, and its rules do not contradict each other | Nothing about behaviour |
| 2. Golden fixtures | `test_golden_scenarios.py` | Each scenario's expected verdict/mode/template is internally consistent, and the rules it depends on exist in the text | That a model driven by the skill actually produces those verdicts |
| 3. Template compile + replay + **short fuzz** | `test_templates_compile.py` | The four harness templates are valid Go, satisfy the regex-decidable scorecard items, every seed passes **and actually runs** (no guard-skipped dead seeds), and a 5s fuzz run against a correct implementation **stays clean**. The CI and Make recipes fail when nothing was fuzzed | That they find bugs |
| 4. **Behavioral eval** | `test_llm_fuzz_eval.py` | A graded response's emitted harness **compiles, passes seed replay, stays clean under fuzzing on the correct implementation, and finds a seeded defect** | That a live model passes — that needs the opt-in live hook |

Layer 2 is keyword- and structure-level by construction: it reads fixture JSON and the
skill text, with no model in the loop. Layer 4 is where behaviour is actually verified.

The tables below explain tests; they do not list all of them. Every test they name exists
(`test_every_test_it_names_exists`).

## Contract Tests (test_skill_contract.py)

| Test Class | Test | Validates |
|-----------|------|-----------|
| FrontmatterTests | test_frontmatter_name | SKILL.md frontmatter `name` field |
| FrontmatterTests | test_frontmatter_description_keywords | `applicability gate first` + `Go 1.18+` in description |
| CoreGateTests | test_applicability_gate_exists | Gate 1 section heading |
| CoreGateTests | test_target_priority_gate_exists | Gate 2 section heading |
| CoreGateTests | test_risk_cost_gate_exists | Gate 3 section heading |
| CoreGateTests | test_execution_integrity_gate_exists | Gate 4 section heading |
| CoreGateTests | test_applicability_hard_stop_items | Hard stop verdict + alternative suggestion |
| CoreGateTests | test_five_applicability_checks | All 5 check descriptions present |
| CoreGateTests | test_cost_classes | Low/Medium/High cost classification |
| TemplateTests | test_template_a_parser | Template A heading + FuzzParseXxx |
| TemplateTests | test_template_b_roundtrip | Template B heading + FuzzRoundTripXxx |
| TemplateTests | test_template_c_differential | Template C heading + FuzzDiffXxx |
| TemplateTests | test_template_d_struct_aware | Template D heading + FuzzProcessRequest |
| TemplateTests | test_templates_have_f_add | ≥4 `f.Add(` calls |
| TemplateTests | test_templates_have_size_guard | `len(data) >` size bound |
| AntiExampleTests | test_anti_examples_section_exists | Section heading |
| AntiExampleTests | test_minimum_anti_example_count | ≥7 numbered mistakes |
| AntiExampleTests | test_anti_examples_have_bad_good_pairs | BAD/GOOD code markers |
| AntiExampleTests | test_key_anti_examples_present | Trivial/oracle/skip-rate/OOM/external-state |
| ScorecardTests | test_scorecard_section_exists | Section heading |
| ScorecardTests | test_scorecard_critical_tier | C1/C2/C3 items |
| ScorecardTests | test_scorecard_standard_tier | S1-S5 items |
| ScorecardTests | test_scorecard_hygiene_tier | H1-H4 items |
| ScorecardTests | test_scorecard_pass_fail_rule | Critical-fail → overall FAIL |
| GoVersionAndAdvancedTests | test_version_gate_section | Section heading |
| GoVersionAndAdvancedTests | test_tuning_topics_live_in_the_reference_and_are_linked | Skip-rate measurement (`countSkip`), native-argument composition, `-race`, parallelism and the baseline live in `advanced-tuning.md`, and SKILL.md routes there |
| FuzzVsPropertyTests | test_comparison_table | Section heading + rapid/gopter |
| FuzzVsPropertyTests | test_decision_rules | Use fuzz/property-based/both |
| ReferenceDepthTests | test_applicability_has_concrete_examples | Suitable/NOT Suitable/Borderline sections |
| ReferenceDepthTests | test_applicability_has_go_code | `func ` + ≥5 `// Check` annotations |
| ReferenceDepthTests | test_target_priority_has_go_examples | Tier 1/2/De-Prioritize examples with `func ` |
| ReferenceDepthTests | test_target_priority_has_flowchart | Quick Decision Flowchart |
| ReferenceDepthTests | test_ci_strategy_two_lanes | PR Lane + Scheduled Lane |
| ReferenceDepthTests | test_crash_handling_template | Crash Report Template + Post-Fix Checklist |
| OracleRuleConsistencyTests | test_gate_accepts_no_panic_oracle | Gate accepts a no-panic oracle |
| OracleRuleConsistencyTests | test_c2_is_not_a_token_search | C2 is not graded by searching for `t.Fatal` |
| OracleRuleConsistencyTests | test_c2_documents_both_accepted_oracle_forms | Robustness harness with no assertion stays legal |
| OracleRuleConsistencyTests | test_c2_still_rejects_the_declared_oracle_mismatch | Declared-invariant-but-unasserted still fails |
| TemplateSeedQualityTests | test_every_template_has_at_least_three_seeds | Each template meets its own S1 bar |
| TemplateSeedQualityTests | test_every_template_marks_seeds_as_placeholders | `PLACEHOLDER SEEDS` marker present |
| TemplateSeedQualityTests | test_placeholder_note_points_at_seed_mining | Placeholders routed to §Seed Mining Strategy, which must exist as a heading |
| FuzzFlagSemanticsTests | test_single_target_rule_documented | `-fuzz` matches exactly one target |
| FuzzFlagSemanticsTests | test_no_broken_multi_target_fuzz_command | No `-fuzz='^Fuzz'` in SKILL.md or ci-strategy.md |
| FuzzFlagSemanticsTests | test_replay_uses_run_not_fuzz | Cross-target replay uses `-run` |
| CoverageDocConsistencyTests | test_declared_fixture_count_matches_disk | This document's fixture count is not hand-drifted |
| CoverageDocConsistencyTests | test_every_fixture_listed_in_coverage_doc | Every fixture appears here |
| CoverageDocConsistencyTests | test_no_satisfied_gap_still_listed | Known Gaps holds no already-closed item |
| CoverageDocConsistencyTests | test_behavioral_eval_documented | Layer 4 is documented here |
| OracleRuleConsistencyTests | test_skill_md_points_at_the_oracle_reference | Moved oracle detail stays reachable from SKILL.md |
| CrashArtifactGlobTests | test_upload_glob_is_recursive | Crash upload uses `**/testdata/fuzz/**` |
| CrashArtifactGlobTests | test_no_root_anchored_upload_path | No root-anchored path that misses subpackages |
| CrashArtifactGlobTests | test_missing_crasher_fails_loudly | `if-no-files-found: error` |
| CrashArtifactGlobTests | test_subpackage_path_documented | `pkg/parser/testdata/fuzz` example present |
| CoverageDocConsistencyTests | test_declared_anti_example_count_matches_reference | This document's anti-example count is not hand-drifted |
| CoverageDocConsistencyTests | test_skill_md_anti_example_count_matches_reference | SKILL.md's cited anti-example count matches the reference |
| CoverageDocConsistencyTests | test_every_test_it_names_exists | Every test and class named in this document exists |
| RuleConsistencyTests | test_no_document_offers_more_seeds_as_the_skip_rate_fix | The disproved "add valid seeds" remedy stays out of all four places it used to be |
| ShippedSurfaceIntegrityTests | test_every_section_reference_resolves | Every `§Name` lands on a heading in its file or a file its paragraph names |
| ShippedSurfaceIntegrityTests | test_the_section_resolver_still_detects | The resolver flags a dangling name (synthetic input) |
| ShippedSurfaceIntegrityTests | test_quick_reference_promises_only_headings_of_the_named_file | SKILL.md's Quick Reference promises only headings that the named file has |
| ShippedSurfaceIntegrityTests | test_every_table_row_belongs_to_a_table | No blank line cuts a table in SKILL.md, a reference, or this document |
| ShippedSurfaceIntegrityTests | test_every_action_is_pinned_to_a_commit_with_its_release | Each `uses:` is `owner/repo@<40-hex> # vX.Y.Z`, one pin per action |
| ShippedSurfaceIntegrityTests | test_the_pin_detector_still_detects | A tag or an uncommented SHA is flagged |
| ShippedSurfaceIntegrityTests | test_no_wildcard_on_go_commands_that_delete_or_rewrite_config | No `go clean*` (reaches `-modcache`) or `go env*` (reaches `-w`) on the auto-approval list |
| ShippedSurfaceIntegrityTests | test_the_wildcard_detector_still_detects | The detector flags both wildcards |
| ShippedSurfaceIntegrityTests | test_commands_the_version_gate_runs_are_pre_approved | `go version`, `go env GOTOOLCHAIN`, `go env GOCACHE`, `go clean -fuzzcache` are exact entries |
| ExecutionIntegrityTests | test_gate_separates_findings_from_environment_failures | A read-only fuzz cache is named, and told apart from a finding |
| ExecutionIntegrityTests | test_no_shipped_template_decodes_the_fuzz_input | Static half of S3: no SKILL.md template decodes its input |
| ExecutionIntegrityTests | test_gate_accepts_only_a_status_line_that_proves_fuzzing | The gate names the pass that fuzzed nothing, and its example line satisfies its own rule |
| ExecutionIntegrityTests | test_the_documented_check_accepts_only_a_run_that_fuzzed | The `awk` line of `ci-strategy.md`, run on recorded go output: one real run, six that passed without fuzzing |
| ExecutableCommandTests | test_every_documented_fuzz_step_checks_that_it_fuzzed | Every fuzz command in the CI and Make recipes keeps its output and checks it |
| MutationSweepIntegrityTests | test_every_mutation_still_applies_exactly_as_declared | Each sweep mutation still matches its file the declared number of times |
| MutationSweepIntegrityTests | test_every_expected_killer_is_a_real_test | Each mutation names a test that exists |
| RegressionRunnerTests | test_missing_pyyaml_skips_the_validator_and_runs_the_tests | `run_regression.sh` without PyYAML skips the external validator, says so, and runs the tests |
| RegressionRunnerTests | test_a_failing_validator_still_stops_the_run | A validator that rejects the skill or crashes still fails the run |
| RegressionRunnerTests | test_an_accepting_validator_is_run_and_not_reported_as_skipped | With PyYAML the validator runs and nothing is reported as skipped |

**Contract test count: 107**

## Golden Fixture Tests (test_golden_scenarios.py)

| Fixture | Scenario | Verdict | Validates |
|---------|----------|---------|-----------|
| 001_parser_suitable.json | Parser decoder | Suitable (Tier 1) | Template A, size guard, oracle |
| 002_roundtrip_suitable.json | JSON codec | Suitable (Tier 2) | Template B, round-trip invariant |
| 003_differential_suitable.json | Algorithm rewrite | Suitable (Tier 3) | Template C, differential |
| 004_struct_aware_suitable.json | Struct processor | Suitable (Tier 2) | Template D, fields as fuzz arguments |
| 005_trivial_not_suitable.json | `Add(a,b)` | Not suitable | Check 1 hard stop, alternative |
| 006_no_oracle_not_suitable.json | Log function | Not suitable | Check 3 hard stop, alternative |
| 007_db_dependent_not_suitable.json | DB business logic | Not suitable | Check 2 hard stop, alternative |
| 008_validator_with_race.json | Validator w/ goroutine | Suitable + advanced | Race detection feature |
| 009_crash_handling_workflow.json | Panic found by fuzzer | Suitable | All 5 crash-workflow steps have anchors |
| 010_ci_integration_workflow.json | CI request | Suitable | Both CI lanes documented |
| 011_borderline_soft_warning.json | `time.Now()` + `rand` | Suitable (Warn) | Check 4 is a soft warning, never a hard stop |
| 012_nested_struct_native_composition.json | Nested struct, >80% JSON skip | Suitable | Template D → compose from native arguments; go-fuzz-headers and more seeds rejected, with measurements |
| 013_go_directive_low_toolchain_modern.json | `go 1.16` directive, Go 1.25 toolchain | Suitable | **Must not** hard stop — verified empirically |
| 014_corpus_management_degradation.json | 2000 corpus entries | Suitable | Entries are in `$GOCACHE/fuzz`; premise corrected |
| 015_toolchain_below_118_hard_stop.json | Effective toolchain 1.17 | Not suitable | The genuine Go Version Gate hard stop |

**Golden fixture count: 15**
**Golden test count: 42**

Cross-cutting guards in this layer:

- `GoldenFixtureScenarioCoverageTests` — every fixture must be named by a scenario-specific
  test, so a new fixture cannot ride along on the generic integrity sweep alone.
- `GoldenHardStopConsistencyTests` — SKILL.md and `applicability-checklist.md` must agree on
  which checks are blocking (they previously disagreed about check 1). Fixtures and checklist
  examples reject only on a blocking check; checks 4 and 5 are `Warn`.
- `test_every_rule_a_fixture_expects_is_in_the_skill_text` reads the rule list of every fixture.
- `GoldenVersionGateTests` — requires one `proceed` and one `hard_stop` version fixture.
- `GoldenCorpusLocationTests` — pins the corpus storage model and the top-level `on: schedule`.

## Template Compile + Replay Tests (test_templates_compile.py)

| Test | Validates |
|------|-----------|
| test_all_template_seeds_pass_on_correct_implementation | **Every `f.Add` seed passes on a correct implementation** |
| test_all_templates_compile_with_stubs | `go vet` passes on all shipped harnesses + stubs |
| test_dead_seed_detection_is_not_vacuous | A guard-skipped seed does show up as SKIP |
| test_documented_measurement_flags_a_decode_and_skip_harness | The §Skip Rate Monitoring bash block, run as printed, reports >90% for the old Template D |
| test_every_shipped_harness_keeps_its_skip_rate_under_s3 | **S3 measured**: every shipped harness skips <50% under a 5s fuzz run |
| test_no_template_seed_is_dead | No seed is skipped by its own guard |
| test_read_only_fuzz_cache_is_an_environment_failure_not_a_finding | Read-only `$GOCACHE/fuzz` fails with `mkdir …` and no failing input; making it writable fixes the run |
| test_seed_replay_would_catch_a_broken_implementation | Anti-vacuity: a decoder that drops a field fails seed replay |
| test_short_fuzz_check_would_catch_a_missing_domain_guard | Anti-vacuity: deleting Template B's domain guard turns the fuzz run red |
| test_templates_stay_clean_under_short_fuzz | A 5s fuzz run against the correct stubs stays clean |
| test_at_least_four_templates | ≥4 fuzz templates extractable from SKILL.md |
| test_c2_every_template_asserts_a_property | Every shipped harness carries an explicit assertion |
| test_c3_every_byte_or_string_harness_bounds_size | Every shipped harness bounds input size |
| test_corruption_word_absent | No `outputexample` global-replace artefact |
| DocumentedFuzzRunTests.test_go_passes_without_fuzzing_in_every_documented_case | One real run per row of `advanced-tuning.md` §Passed Without Fuzzing |
| DocumentedFuzzRunTests.test_documented_recipes_fail_when_nothing_was_fuzzed | The PR lane, nightly and Make recipes, run as printed: they pass as written, and fail for a renamed target and for a crash |

**Template test count: 16** (12 skip without the `go` toolchain)

Why seed replay exists: `go vet` type-checks but does not run. A Template B seed containing
invalid UTF-8 once shipped green — `encoding/json` rewrites it to U+FFFD, so the round-trip
assertion failed on the **correct** stub implementation. Anyone copying the template got an
immediately-red test. Replay closes that hole; the anti-vacuity test proves it can fail.

## Behavioral Eval (test_llm_fuzz_eval.py)

Six fixtures: five suitable targets — one per fuzz mode the skill offers — and, since a
skill whose first rule is "stop when the target is unsuitable" must be graded on stopping,
one that must be refused. Each
fixture grades a **distinct defect** — sharing a mode is allowed only when the graded
failure differs (enforced by `test_each_fixture_grades_a_distinct_defect`):

| Fixture | Mode / Template | Mutation | Why it discriminates |
|---------|-----------------|----------|----------------------|
| `llm_eval/frame_parser/` | parser robustness / A | Bounds check widened so the payload slice reads past the input | Silent (slices are capacity-bounded, no panic) — needs an explicit domain-constraint assertion |
| `llm_eval/kv_codec/` | round-trip / B | `Decode` drops the value's most-significant byte | Silent corruption — `Value:-1` decodes as `16777215`; only a round-trip assertion catches it |
| `llm_eval/json_roundtrip/` | round-trip / B | `Encode` silently truncates `Name` to 8 bytes | Grades the **other** direction: the codec normalizes (invalid UTF-8 → U+FFFD), so an oracle without a domain guard fails on the CORRECT implementation. Its bad exemplar *does* detect the mutation and is still wrong |
| `llm_eval/split_differential/` | **differential** / C | index advances by 1 instead of `len(sep)` after a match | Grades the third fuzz mode: the oracle is agreement with `strings.Split`, so a harness that calls both implementations and drops a result cannot see a divergence |
| `llm_eval/struct_router/` | **multi-parameter** / D | `resp.Location = alias` deleted on the redirect branch | Grades the fourth and last mode, and the sharpest C2 case in the set: the mutant returns 301 with no target, which is a *valid* status and no panic, so the assertion Template D's own example ships (`100 ≤ status ≤ 599`) passes on it. Only a harness that asserts the invariant **its own gate declared** kills it. `alias` stays referenced by the surrounding `if`, so the mutated package still compiles |
| `llm_eval/trivial_add/` | **refusal** (gate items 1+3 fail) | none — no harness may exist | Grades the path every other fixture skips: a correct response writes no harness, names no fuzz command, and points at unit/property tests. Without it, "always write a harness" scored as well as running the gate |

The first two mutations are non-panicking on purpose: a no-assertion "the runtime catches
panics" harness cannot kill either, so the kill check genuinely measures oracle strength.
The third fixture exists because killing the mutant is **not sufficient** — a harness that
fails on every input also kills it. Only `fuzz_stays_clean` separates the two.

| Test | Validates |
|------|-----------|
| GraderSelfTest.test_grader_passes_good_exemplars | The grader accepts a correct response, for every fixture |
| GraderSelfTest.test_grader_fails_bad_exemplars | It rejects weak ones for the defect each fixture declares in `bad_expected_reasons` |
| GraderSelfTest.test_mutation_is_reachable_at_all | Anti-vacuity: each good harness really does find its defect |
| GraderSelfTest.test_good_harness_seeds_are_representable | Exemplar seeds pass on correct code (the Template B trap) |
| GraderUnitTests.test_extracts_harness_from_fenced_block | Harness extraction from markdown |
| GraderUnitTests.test_ignores_non_fuzz_go_blocks | `func Test` blocks are not mistaken for harnesses |
| GraderUnitTests.test_target_name_parsed | Target name parsing |
| GraderUnitTests.test_fixture_metadata_is_self_consistent | `mutation.find` exists verbatim in each `sut.go` |
| GraderUnitTests.test_fixtures_cover_every_fuzz_mode | Every mode SKILL.md offers has a fixture |
| GraderUnitTests.test_each_fixture_grades_a_distinct_defect | A fixture must add a grading axis, not repeat one |
| GraderUnitTests.test_every_fixture_declares_expected_bad_reasons | Each fixture pins why its bad exemplar must fail |
| GraderUnitTests.test_every_fixture_dir_is_registered | A fixture on disk but absent from `FIXTURES` is never silently ungraded |
| GraderSelfTest.test_grader_fails_a_decode_and_skip_harness_on_s3 | **S3 is graded**: the pre-2026-12-10 struct_router good exemplar now fails on its measured skip rate |
| GraderSelfTest.test_grader_says_that_a_harness_was_never_fuzzed | A harness that skips itself before `f.Fuzz` leaves go at exit 0; the grade names that |
| GraderUnitTests.test_no_good_exemplar_decodes_and_skips | Static half of S3 for the exemplars, so CI checks it without Go |
| GraderUnitTests.test_every_exemplar_harness_can_be_skip_rate_instrumented | S3 cannot silently go ungraded for an exemplar the instrumentation cannot enter |
| LiveSkillEval.test_live_model_output_passes_grader | Opt-in live model run over every fixture (skipped unless configured) |

**Behavioral eval count: 26** (10 skip without `go`, one of them the opt-in live run via `FUZZING_TEST_SKILL_EVAL_CMD`)

The fixture *count* is not declared here: `test_fixtures_cover_every_fuzz_mode` derives the
required set from SKILL.md's own mode list, so a mode added to the skill fails the suite
until it has a fixture. A hand-written number here would be a third copy of that taxonomy.

What the grader checks, in order: declared applicability verdict → (for a refusal target:
no harness, no fuzz command, an alternative named — and stop) → fuzz mode → scorecard
present → harness extractable → ≥3 seeds → size guard → **compiles** → **seed replay passes
on the correct implementation** → **a bounded fuzz run really fuzzes and stays clean on the
correct implementation** → **a known defect-exposing input fails on the mutated implementation**.
The kill check replays a declared witness rather than searching for one: a 10s search made
the grade intermittently credit a no-oracle harness with a detection it had not made. The last three cannot be
satisfied by text alone, and the middle one was the gap: grading only the mutant scores a
harness that fails on *everything* as a successful detection.

The mutation is deliberately silent rather than a panic (a Go slice expression is
capacity-bounded, so reading past `len` does not reliably crash). A no-assertion harness
therefore cannot kill it, which makes the check a real test of oracle strength and exercises
the distinction scorecard C2 draws.

## The guards that could not fail

A mutation sweep applied 16 changes to this skill's documents. **Nine survived the full
141-test suite**, and every one was a number or a table cell that decides an outcome:

| Survived mutation | Why the guard missed it |
|---|---|
| `Standard (≥4/5 must pass)` → `≥1/5`; `Hygiene (≥3/4)` → `≥0/4` | `test_scorecard_standard_tier` asserts `assertIn("Standard (", content)` and never reads the ratio |
| `All Critical pass AND ≥4/5 …` → `≥2/3 Critical pass` | `test_scorecard_pass_fail_rule` pins only the FAIL half of the rule |
| `S1 ≥3 seeds` → `≥1`; `S3 skip rate <50%` → `<95%` | no guard at all |
| Go version gate `< 1.18` → `< 1.22` | no guard — and this reinstates the false hard stop an earlier round removed |
| cost-class budgets (`Low: 30-60s` → `1-2s`) | no guard |
| 5 × `references/*.md` → a file that does not exist | nothing checked that a cited reference resolves |
| **corpus-location table swapped back to the pre-fix model** | `assertIn("$GOCACHE/fuzz", skill)` stayed satisfied by an occurrence in Quick Commands |

The last one is the worst in kind: it is the fact this skill spent a whole round getting
right, and reverting it was invisible to all 141 tests.

`NormativeThresholdTests` and `ShippedSurfaceIntegrityTests` close them by parsing the
structure — `md_section` slices to the section that owns a rule, `md_tables` reads cells —
so an assertion refers to the place the rule lives instead of to the document as a whole.
Denominators are derived where possible: the Standard and Hygiene bars are checked against
the number of rows in their own tier tables, so adding an item forces the bar to move with
it. Each test was confirmed to fail against the mutation it names.

Three documentation defects were fixed in the same pass, each now guarded:

- **`ci-strategy.md`'s corpus table was structurally broken** — a paragraph sat between two
  rows, which ends a markdown table, so the `$GOCACHE/fuzz` row rendered as literal pipes.
  `test_ci_reference_corpus_table_agrees_with_the_skill` requires exactly one table there.
- **`anti-examples.md` ranked idempotence above guarded equality**, contradicting SKILL.md's
  measured "strictly weaker". An agent loading the reference first would pick the weaker
  oracle. Now identical in both, pinned by `RuleConsistencyTests`.
- **`crash-handling.md` had no slot for the triage verdict** SKILL.md mandates recording
  there, nor for the contract clause without which "a harness fix is indistinguishable from
  suppressing a bug". Added as §4, with the section numbering checked for contiguity.

Two more surfaced while fixing those: SKILL.md linked to `#go-fuzz-headers-bridge`, an
anchor no heading produces (`test_every_intra_document_anchor_link_resolves`), and
`Bash(gh issue*)` sat on the `allowed-tools` auto-approval surface for one optional line in
a reference — pre-approving the posting of a crash reproducer to a public tracker.
`test_allowed_tools_pre_approves_no_outward_write` now rejects that class, with a
synthetic-input test so the detector cannot be edited into one that matches nothing.

## Round 3 (2026-12-10): S3 measured, and the remedies it disproved

S3 ("skip rate <50%") had never been measured, because go reports executions and never
skips. Counting them (`countSkip`, §Skip Rate Monitoring in `advanced-tuning.md`; Go 1.26.1,
darwin/arm64) showed:

| Harness | Skipped |
|---|---|
| Template D as shipped: `[]byte` + `json.Unmarshal` + `t.Skip()` on error | 98.9–99.8% (four runs, two counting methods) |
| the same with 10 valid seeds | 98.2% |
| nested struct via `go-fuzz-headers` `GenerateStruct` | 98.2% and 98.8%; 0 of 20 000 random inputs decoded |
| Template D with the struct's fields as fuzz arguments | 0.0% |
| Templates A, B, C | 0.0%, 5.0%, 4.1% |

So the shipped template failed its own scorecard. Both remedies the skill gave were wrong
too: "add valid seeds" was in four places, and "switch to `go-fuzz-headers`" was in golden
012. The `struct_router` good exemplar used the same harness and graded its own S3 as
"bounded in practice". Changes:

- Template D passes the fields as fuzz arguments. Non-native fields are composed from native
  arguments (§Structured Input, with a compiled and fuzzed example).
- §Skip Rate Monitoring ships the instrumentation. `fuzz_skiprate.py` extracts it from the
  doc, so the tests run what a reader copies. Running the bash block as printed exposed a
  defect: `mktemp -d` without a template ignores `TMPDIR` on macOS, and the next line became
  `cat /*`.
- The grader measures the skip rate on the clean-fuzz run it already does, and fails a
  response at ≥50%.
- The `struct_router` exemplars, golden 004 and golden 012 (renamed
  `012_nested_struct_native_composition.json`) follow the measurement.
- Also fixed in this round:
  - The sandbox failure is named in §Execution Integrity Gate, and both halves are executed:
    a read-only fuzz cache prints `mkdir …` with no failing input, and a writable GOCACHE
    clears it. That the `GOCACHE=… go test` form asks for approval was checked in the Claude
    Code 2.1.331 binary: its list of env-var prefixes ignored for permission matching has
    `GOOS`, `GOARCH`, `CGO_ENABLED` and `GO111MODULE`, but not `GOCACHE`.
  - Five `§Seed mining strategy` pointers had dangled since 2026-09-14. They now resolve, and
    every `§` reference is checked.
  - CI actions are pinned to commit SHAs.
  - `allowed-tools` swaps `go clean*` for exact entries.

**`scripts/mutation_sweep.py`** makes the sweep repeatable. The earlier sweeps lived in a
scratch directory and could not be re-run. It works on a copy, requires the unmodified copy
green first, checks each edit's applied-count, and credits a kill only to the test the
mutation names:

- M01–M09 rebuild round 2's outcome-deciding mutations (tier bars, scoring rule, S1, S3,
  version gate, budgets, reference pointers, corpus table).
- M10–M23 cover this round.

**23/23 killed by the expected test.** 20 need no Go and run in about 2s; M11, M12 and M19
need Go and take about 2 minutes. The first draft of M13 renamed the references to lowercase
and would have survived: resolution is case-insensitive, so it was not the 2026-09-14 defect.
It now renames the heading, which is.

## Round 4 (2026-12-29): a pass that fuzzed nothing

`go test -fuzz` exits 0 when it fuzzes nothing. A misspelled target prints `testing: warning: no
fuzz tests to fuzz`, then `PASS`. The Execution Integrity Gate did not mention this. The CI and
Make recipes, the template tests and the grader all trusted the exit status.

- The gate accepts only go's last status line as proof, and only if it shows more execs than the
  run started with. `execs` above 0 is not enough: `-fuzztime=3x` with three seeds prints
  `execs: 3 …, new interesting: 0 (total: 3)`.
- The recipes check that line with one `awk` command. `fuzz_skiprate.fuzzed_inputs` reads it for
  the template tests and the grader.
- The read-only-cache test depended on luck. go writes to the cache only when a generated input
  reaches new code, and the template stubs have no branches: the old harness exited 0 in 6 of 10
  runs. The test now uses a harness with a branch that its only seed misses.
- Checks 4 and 5 rejected targets in two checklist examples, in the alternatives table and in
  golden 007. Golden 009 and 014 expected rules that the skill had dropped.
- This document named four tests that no longer existed, and two blank lines cut its contract
  table.

M24–M29 cover this round. The 25 mutations that need no Go were all killed by the expected test.
M11, M12, M19 and M27 need Go and were not swept in this round; for M27, the check was reverted by
hand and its test failed as expected.

## Coverage Summary

| Category | Total | Tested | Coverage |
|---------|-------|--------|----------|
| Gates (4) | 4 | 4 | 100% |
| Templates (A-D) | 4 | 4 | 100% |
| Anti-examples (9) | 9 | 5 (key themes) | 56% |
| Scorecard tiers (3) | 3 | 3 | 100% |
| Scorecard items (12) | 12 | 12 | 100% |
| Reference files (6) | 6 | 6 | 100% |
| Go version gate sources (3) | 3 | 3 | 100% |
| Advanced features (4) | 4 | 4 | 100% |
| Applicability verdicts | 2 (suitable/not) | 2 | 100% |
| Golden fixtures | 15 | 15 | 100% |
| Template seeds pass on correct code | 4 | 4 | 100% |
| Shipped harnesses measured under S3 (<50% skipped) | 5 | 5 | 100% |
| Fuzz modes with compile-and-kill fixture | 4 | 4 (parser, round-trip, differential, multi-parameter) | 100% |
| Behavioral: harness compiles | 5 | 5 | 100% |
| Behavioral: harness kills a real defect | 5 | 5 | 100% |

**Total tests: 191** (107 contract + 42 golden + 16 template + 26 behavioral)

Runtime is ~40s; the `go` build cache is shared across the session, since a per-module
`GOCACHE` forced a cold stdlib recompile per invocation and doubled the wall clock.

## Known Gaps (Future)

1. The live model eval (`LiveSkillEval`) is wired but unconfigured — the honest remaining
   boundary between "grader validated" and "skill behaviour validated" for a real model.
   Still true after round 3: the grader now also measures S3, but no model output has been
   graded by it.
2. ~~Struct-aware / multi-parameter has no compile-and-kill fixture.~~ **Closed** by
   `struct_router`. All four fuzz modes now have one (round-trip has two, grading opposite
   failure directions), and `test_fixtures_cover_every_fuzz_mode` derives the required set
   from SKILL.md rather than listing it, so a fifth mode cannot be added without a fixture.
   The refusal path is covered separately by `trivial_add`.
3. ~~Only `testing` is imported when compiling a graded response.~~ **Closed**: the runner
   now derives the import block from the harness text (`harness_test_file`), so a response using
   `unicode/utf8` (the round-trip domain guard), `encoding/json`, `bytes`, and
   the other common stdlib helpers compiles as-is. A response that emits its own `import`
   block is used verbatim.
4. Anti-example coverage is thematic (5 of 9), not one test per mistake.
5. No fixture exercises `-race` combined with a fuzz run end to end.
6. Crash-artifact and cache behaviour is pinned by string assertions on the YAML, not by
   executing a workflow — an `act`-based run would be the stronger check. Only the scripts of the
   fuzz steps are executed.
7. The repository CI runs without Go, so there only the contract and golden layers and the
   static S3 checks run. Measured S3, compile, replay, fuzz and the grader self-tests skip.
   The action pins are checked for shape, not freshness: re-run the `git ls-remote` command
   in `ci-strategy.md` before relying on them.
