# Rule-to-Test Coverage Matrix

## Contract Tests (`test_skill_contract.py`)

### `TestSkillMdStructure` (12 tests)

| Test | Verifies |
|------|----------|
| `test_has_workflow_section` | SKILL.md has `## Workflow` |
| `test_workflow_has_four_steps` | 4-step workflow: Inspect → Plan → Compose → Validate |
| `test_has_rules_section` | SKILL.md has `## Rules` |
| `test_has_output_contract` | SKILL.md has `## Output Contract` |
| `test_output_contract_items` | 5 required output items present |
| `test_references_quality_guide` | Quality guide referenced |
| `test_references_pr_checklist` | PR checklist referenced |
| `test_references_discovery_script` | Discovery script referenced |
| `test_references_golden_examples` | Golden examples referenced |
| `test_core_targets_listed` | 7 core targets: help, fmt, tidy, test, cover, lint, clean |
| `test_version_injection_mentioned` | `-ldflags` mentioned |
| `test_ci_target_mentioned` | `ci` target mentioned |

### `TestQualityGuideStructure` (9 tests)

| Test | Verifies |
|------|----------|
| `test_has_all_sections` | All 15 guide sections present |
| `test_has_help_pattern` | awk + MAKEFILE_LIST help pattern |
| `test_has_version_template` | VERSION, COMMIT, BUILD_TIME, LDFLAGS |
| `test_has_antipatterns` | Anti-patterns section exists |
| `test_has_validation_matrix` | Validation matrix section exists |
| `test_has_backward_compatibility` | Backward compatibility section exists |
| `test_cover_check_not_fragile` | Fragile gsub pattern removed |
| `test_fmt_not_git_only` | `go fmt ./...` as primary fmt approach |
| `test_compatibility_notes_present` | Portability notes for CI environments |

### `TestGoldenExamplesExist` (6 tests) + `TestDiscoveryScriptExists` (5 tests) + `TestPrChecklistExists` (1 test)

| Test | Verifies |
|------|----------|
| `test_simple_golden` / `test_complex_golden` | Golden Makefiles: DEFAULT_GOAL, LDFLAGS, PHONY, help, build, test, clean, -race, version |
| `test_complex_has_*` (3 tests) | multi-binary, Docker, generate, cross-compile targets |
| `test_discovery_*` (5 tests) | script exists, executable, target_name output, --json, kind coverage |
| `test_file_exists` (PR checklist) | PR checklist file exists |

### `TestSkillMdSections` — NEW (13 tests)

Covers the 6 SKILL.md sections that previously had no independent contract tests.

| Test | Section | Verifies |
|------|---------|----------|
| `test_skill_md_under_line_budget` | — | SKILL.md ≤ 400 lines |
| `test_anti_patterns_section_exists` | `## Anti-Patterns` | Section header exists |
| `test_anti_patterns_ci_parity_rule` | `## Anti-Patterns` | "mirror CI exactly" + "diverges from the actual CI pipeline" |
| `test_anti_patterns_cgo_rule` | `## Anti-Patterns` | "CGO_ENABLED=0" rule documented |
| `test_go_version_awareness_section_exists` | `## Go Version Awareness` | Section + "Go version: X.Y" output format |
| `test_go_version_awareness_has_table` | `## Go Version Awareness` | 1.18 and 1.21 version entries present |
| `test_execution_modes_section_exists` | `## Execution Modes` | Create + Refactor modes documented |
| `test_execution_modes_refactor_requires_minimal_diff` | `## Execution Modes` | "Minimal-diff edits" rule |
| `test_execution_modes_refactor_backward_compat` | `## Execution Modes` | "keep aliases" + "transition period" rules |
| `test_monorepo_support_section_exists` | `## Monorepo Support` | Section header exists |
| `test_monorepo_support_has_aggregate_targets` | `## Monorepo Support` | test-all, lint-all, build-all documented |
| `test_load_references_section_exists` | `## Load References Selectively` | Section + both reference files mentioned |
| `test_skill_is_model_invocable` | frontmatter | `disable-model-invocation` is **absent** — it hid the skill from the model (inverted 2026-12-04; it used to be required with no stated reason) |

### `TestAllowedTools` (5 tests)

`allowed-tools` is an auto-approval list, not a denylist, so it is checked in both directions.
**2026-12-07:** `make*`, `go mod*`, `go generate*`, `go install*`, `go fmt*`, `go env*` and
`git diff*` were replaced by the commands Inspect and Validate actually run. The old list
auto-approved `make docker-push` (a target this skill generates), `make release`/`deploy`,
`go mod edit`/`tidy`, `go generate`, `go install`, `go fmt`, `go env -w` and
`git diff --output=` — all eleven are now in `FORBIDDEN`, and each was checked to be approved
by the old list. **2026-12-08:** `make build-*`, `go test*` and `go build*` removed too. In
Refactor mode the Makefile is the user's, and `build-*` is a prefix their own side-effect
targets share (`build-and-push`, `build-release`); no prefix can exclude `VAR=` overrides or
`-o`/`-exec`/`-c`. Six rows added to `FORBIDDEN`, each approved by the old list (mutants 15–16
below restore the grants and go red). Building now prompts. Not claimed: that nothing writes —
`go list*` still accepts build flags such as `-toolexec`, and `make -qp*` accepts `-f`; both are
flags of commands the workflow runs, which no prefix pattern can exclude.

| Test | Verifies |
|------|----------|
| `test_patterns_were_parsed` | the frontmatter parser found the patterns (guards the other four) |
| `test_no_pattern_starts_with_a_wildcard` | no `Bash(*…)` — `*` matches separators, so a leading one approves any chained command |
| `test_workflow_commands_are_approved` | every command SKILL.md tells the agent to run is approved |
| `test_dangerous_commands_are_not_approved` | chained commands riding on an approved substring, `go get`, `go run` |
| `test_refactor_mode_can_edit_in_place` | `Edit` is approved, so minimal-diff refactors are not pushed toward whole-file `Write` |

### `TestExampleOutputMatchesTemplate` (2 tests)

| Test | Verifies |
|------|----------|
| `test_listed_targets_are_the_single_binary_templates` | the Create-mode example's target list is exactly the `##` targets of `simple-project.mk` (it had omitted `test-norace`/`test-short`) |
| `test_stated_count_is_the_list_length` | "`make help` — N targets listed" equals the list's length (it said 16 over 19 names) |

## Golden Fixtures (`golden/*.json`)

### Fixture-contract tests (`TestGoldenFixtureContracts`)

Per-fixture contract checks: the fixture is internally well-formed and the rule
it exercises is written down in the docs. **These are not behavioural.** They
read each fixture's own declared `type`/`severity` and grep the prose, so they
pass whether or not the skill can detect anything — every error-propagation
defect fixed in the 2026-09-09 pass existed while this class was green. Real
behaviour, including the failure paths, is in `test_shipped_recipes.py` and
`test_executable_assets.py` (`GoToolchainDiscoveryTests`).

#### True Positives (defects)

| ID | File | Severity | Decision Tested |
|----|------|----------|-----------------|
| GOLDEN-001 | `001_missing_help.json` | high | Missing help target |
| GOLDEN-002 | `002_missing_race.json` | high | Test missing -race flag |
| GOLDEN-003 | `003_missing_ldflags.json` | medium | Build without version injection |
| GOLDEN-004 | `004_no_phony.json` | medium | Missing .PHONY declarations |
| GOLDEN-005 | `005_cross_compile_with_cgo.json` | high | Cross-compile without CGO_ENABLED=0 |
| GOLDEN-006 | `006_target_name_mismatch.json` | low | Target name mismatches cmd/ layout |
| GOLDEN-007 | `007_unpinned_tools.json` | medium | Unpinned tool @latest in CI |
| GOLDEN-012 | `012_ci_target_diverges.json` | high | **CI parity**: ci target diverges from pipeline |
| GOLDEN-013 | `013_refactor_rename_no_alias.json` | medium | **Backward compat**: rename without alias (refactor mode) |
| GOLDEN-014 | `014_monorepo_missing_aggregates.json` | medium | **Monorepo**: multi-module layout missing test-all/lint-all/build-all |
| GOLDEN-015 | `015_tab_vs_space_recipes.json` | high | **Tab-vs-space**: space-indented recipes fail Make parsing |
| GOLDEN-016 | `016_missing_tidy_target.json` | low | **Missing tidy**: no `go mod tidy` + `go mod verify` target |

#### False Positives (acceptable patterns, no defect expected)

| ID | File | Decision Tested |
|----|------|-----------------|
| GOLDEN-008 | `008_good_makefile.json` | Well-formed Makefile — skill must not report defects |
| GOLDEN-009 | `009_custom_help_format_fp.json` | Custom echo help is acceptable |
| GOLDEN-010 | `010_gofmt_variant_fp.json` | `gofmt -w` is an acceptable variant |
| GOLDEN-011 | `011_no_docker_targets_fp.json` | No Docker targets without Dockerfile is correct |

## Shipped-recipe contracts (`test_shipped_recipes.py`)

Every Makefile recipe the skill ships is extracted from **every** asset that
carries it — both golden templates, `SKILL.md`, the quality guide, the PR
checklist — built into a Makefile, and run against fixtures where the right
answer is known. Both halves are asserted: the negative case must fail and the
positive case must pass, so a recipe that always fails cannot satisfy the
contract. Cases run on several shells, because one recipe meets several:

| Leg | Shell | Who gets it | Negative | Positive |
|---|---|---|:-:|:-:|
| as shipped | the template's `SHELL := bash` + `.SHELLFLAGS` — **flags ignored on GNU make 3.81** | a Mac | yes | yes |
| strict | a wrapper `SHELL` that execs `bash -euo pipefail` on any make | Linux, make 4.x | yes | yes |
| posix | plain `/bin/sh`, flags off | a recipe copied out of the header | yes | — |

The strict leg was added 2026-12-04. Before it, a suite run on macOS never saw
`-e`, and `fmt-check`'s `out=$$(…); status=$$?` — which under `-e` exits before
printing the parse error — passed a test whose docstring declared the theory
refuted. With the leg, all three copies went red and were fixed.

| Capability | Negative cases (must fail) | Positive cases (must pass) |
|---|---|---|
| `fmt-check` | unformatted file; file that does not parse — which must also be **named** in the output, on every leg; a real package **next to** a `testdata/` fixture that does not parse / is unformatted (the exclusion must not widen) | gofmt-clean tree; a deliberately invalid `testdata/` fixture, an unformatted file under `vendor/`, `_scratch/` and `.hidden/` (the go tool builds none of them — `gofmt -l .` failed on the first two, 2026-12-07); a tree with no `.go` file (`gofmt` with an empty list would read stdin) |
| `install-tools` | download fails (curl exit 22); download is empty; installer fetched from a ref other than the binary's version (every copy fetched `HEAD/install.sh` until 2026-12-08 — red on all three, seen 2026-12-08) | installer downloads and runs |
| `generate-check` | rewritten tracked file; rewritten **untracked** file; further change to an already-dirty file; generator deletes a tracked file; generator itself fails | no-op generator; unrelated pre-existing dirt; unrelated pre-existing **deletion** |
| `cover-check` | real module at 50%, threshold 90 | same module, threshold 10 |
| `vet` | a copylocks finding; the same finding with **inherited `GOFLAGS=-json`** — under it `go vet` prints JSON and exits 0, and `make vet`/`ci` passed (measured 2026-12-08; all three copies now pass `-json=false`) | vet-clean tree, with and without `GOFLAGS=-json` |
| `vet` and `lint` in a block whose recipes run `go test -tags=…` | a test file behind that tag does not compile — also with another `TEST_TAGS` exported in the environment. Stand-in tools, so it runs without Go; `vet` again with the real toolchain | the tagged tests compile |
| `check-fast` | with **inherited `GOFLAGS=-json`** a failing test must still fail **and a green suite must pass** — every line becomes JSON, so no `--- PASS:` line matched and the gate failed on green (2026-12-08); a failing test **next to a passing package** (so the evidence check cannot mask an ignored exit status); **no test ran at all** (`go test` exits 0); a failing test with **inherited `GOFLAGS`** `-run=^$`, `-skip=.` and `-run=^$ -bench=.` (go prints `ok … [no tests to run]`, and with `-bench` not even that marker — the `ok`-line check shipped until 2026-12-07 passed all three); the failure must sit in the **last 40 lines** of output with 60 passing tests in a later package (what the Stop hook shows the agent); a `go vet` finding **outside `go test`'s built-in vet subset** (copylocks — a printf finding fails `go test` too and would hide a lost `go vet` line); an unformatted file (via the `fmt-check` prerequisite) | formatted, vet-clean module whose test passes |
| `check-tools`, `lint`, `swagger`, `vuln` | the recipe's **own** first guarded tool absent, the rest present | every guarded tool present |
| `fuzz` | a crash in the **first** package's target while a later target passes (the loop must not forget it); **no Fuzz target at all** — and the output must say "no Fuzz targets found" (without the check an empty list still fails, but by accident, on `go test ""`); a listing failure in a package **other than** the target's (so the list is not empty and only the status check can catch it) | two clean targets, `FUZZTIME=20x` |
| `test-api-integration` | every Integration test skipped (`go test` exits 0); a **parent whose subtests all skipped** (`go test` prints `--- PASS` for it, and both copies accepted that line until 2026-12-29); `-run Integration` selects nothing; a failing Integration test **next to a passing one** (so only the exit-status check can catch it) | a gate-checking Integration test passes — it fails unless the target set `INTERNAL_API_INTEGRATION=1` itself — also with inherited `GOFLAGS=-json`; one subtest passes next to a skipped one. A stand-in `go` replays recorded result lines, so the cases about subtests also run without Go |
| any `for x in $(VAR)` loop | first item fails and a later one succeeds; empty list. `tidy-all` is picked up here: its failing module carries an **unresolvable import**, because `go mod tidy` exits 0 on a syntax error (measured) — the fixture's own mutant (mutant 13) proves that file is load-bearing | every item succeeds |

Prerequisites are pulled from the same document, so `cover-check: cover` runs
against a profile the shipped `cover` target produced rather than a stand-in.
The guarded tool for each tool-presence recipe is read out of the recipe itself
— a fixture hiding `golangci-lint` proves nothing about `swagger`, which guards
`swag`.

Three tests guard the harness rather than the skill, because a contract that
matches nothing passes silently:

| Test | Guards against |
|---|---|
| `RecipeExtractionTests` | the extractor finding no recipes in a source |
| `test_every_loop_variable_has_a_fixture` | a new loop variable iterating zero times and passing |
| `RecipeContractCoverageTests` | a new recipe shipping with neither a contract nor a written reason |
| `test_single_command_claims_hold` | an exemption that says "single command" while the recipe composes commands |
| `test_covered_by_claims_resolve_to_a_real_test` | an exemption naming a test class that does not exist, or never mentions the recipe |
| `test_every_guard_recipe_names_a_tool` | a tool-presence fixture that hides nothing |
| `RecipesLiveWhereTheyAreRunTests` | a recipe written where the extractor does not look: a make-escaped (`$$`) shell loop in **inline code** (SKILL.md's tidy one-liner was one — it broke the loop and empty-list rules, measured exit 0 on a failing module, and nothing ran it), or a fence holding recipes that is not tagged `make` |

Accounting is **per copy** and each category's claim is itself checked, because
the previous table asserted in prose that `cover-check` and `check-tools` were
covered by `GoldenMakefileExecutionTests` — which has neither a threshold test
nor a tool-presence test. Both now have real contracts.

`ModuleListAgreementTests` pins the two implementations that cannot be merged —
`discover_go_entrypoints.sh --modules` (a generation-time tool in the skill
directory) and the monorepo Makefile in `SKILL.md` (which ships into the user's
repo and must stand alone) — to the same answer on five repo shapes, including
`GOWORK=off`, which is where they had silently diverged.

`DuplicatedCapabilityTests` asserts that every copy of a multi-copy recipe still
contains the construct that decides pass/fail, that every `go build` line uses
`$(BUILD_FLAGS)` (a copy passing `-ldflags` alone drops `-trimpath`), that no
`cover-check` calls `bc` (absent on Alpine; its fallback fails with a false reason), and that
`test-api-integration` is the recipe that api-integration-test ships (compared when that skill
sits alongside).
For `check-fast` the deciding constructs are the `'^--- PASS: '` count, `-count=1 -v`
and the `fmt-check` + `vet` prerequisites (read from the prerequisite list, not the text: the
`##` description also says "fmt-check, vet", so a substring check passed with both deleted); `test_evidence_reader_never_exits_early` also pins
that no evidence reader is `grep -q` (`grep -c` and `grep -v` read all input; under pipefail an
early-exiting reader can SIGPIPE the writer and fail a passing run — too timing-bound
to provoke in a fixture). The six `check-fast` guards were each seen failing on a
one-edit mutant of the template, 2026-12-04.

`CiRunsSuiteOnceTests` counts `go test` on recipe lines only — `vet`'s `##` description mentions
`go test` and was miscounted as a second run. `TestToolPinsAgree` (contract tests) pins one
golangci-lint and one govulncheck version across this skill and requires them to equal the rows
of go-ci-workflow's pinned-tools table when that skill sits alongside (skipped otherwise). It
reads only that table, which go-ci-workflow names its single source and binds its own examples
to; grepping its example installs instead went red when 8acd0cf moved govulncheck's install into
`make install-tools` without changing the version. Seen failing 2026-12-07 on four one-edit
mutants of the table (either row bumped, the govulncheck row deleted, a second row at another
version). M2 mutation check,
2026-12-04: 12 one-edit mutants of the templates (ci running the suite twice, check-fast losing
vet, fuzz forgetting an early failure / an empty list / the listing status, the integration
target accepting all-skip / not setting the gate / ignoring go test's status, check-tools never
setting its flag, two pin drifts), each applied exactly once — 12/12 killed by the test written
for it (the empty-list mutant first SURVIVED: the list still failed by accident, so the test now
also requires the "no Fuzz targets found" message).

| Class | Verifies |
|---|---|
| `CiRunsSuiteOnceTests` | every shipped `ci` runs `go test` exactly once over its prerequisite closure (`test` + `cover` ran it twice); the static count is cross-checked against `make -n ci` |
| `GoldenVariablesAreUsedTests` | every variable a golden template defines is read somewhere (`PLATFORMS` was not) |
| `ShellFlagsFactTests` | `.SHELLFLAGS` is honoured or ignored as SKILL.md says for this host's make version; the strict leg really enables `pipefail`; SKILL.md states the 3.82 requirement |

## Coverage Summary

| Metric | Count |
|--------|-------|
| Total golden fixtures | 16 (12 TP defects + 4 FP) |
| Contract tests (`test_skill_contract.py`) | 69 |
| Golden-review tests (`test_golden_reviews.py`) | 24 |
| Executable-asset tests (`test_executable_assets.py`) | 46 |
| Shipped-recipe contract tests (`test_shipped_recipes.py`) | 83 |
| Behaviour-grader self-tests (`test_behaviour_grader.py`) | 9 |
| **Total** | **231** |

These counts are checked against live discovery by
`test_skill_contract.py::TestCoverageCountsAreNotStale`, so a stale figure
fails the regression instead of quietly misreporting coverage. Discovery is not
execution: `run_regression.sh` runs each file as a script, so a test class placed
after the `if __name__ == "__main__":` block is counted here and never run.
`TestRunnerReachesEveryTest` fails on any code after the guard (2026-12-07: three
appended tests had read as 35/35 while the runner ran 32).

Executable-asset tests run real `make` / `go` / `git` (skipped when a toolchain is
absent). Coverage:
- golden Makefiles execute (`help`, dry-run `build-*`, `test`);
- `discover_go_entrypoints.sh --modules` lists `go.work` `use` modules via the toolchain,
  the traditional multi-module repo with **no** `go.work` (scoped `go.mod` search, excludes
  vendor/testdata/examples), and parses `go.work` comments + quoted paths in the no-toolchain
  fallback;
- a real build injects and verifies **all three** `-X` vars (version/commit/buildTime) via a
  `--version` CLI; a fixed `SOURCE_DATE_EPOCH` gives a reproducible `buildTime`; and identical
  source at two different paths produces a **byte-identical** binary (proves `-trimpath`);
- the Go version table's two measured claims run against the local toolchain
  (`GoVersionTableClaimsTests`, 2026-12-07, offline): a `tool` line written by
  `go mod edit -tool` runs under `go tool`, and `go mod tidy -diff` exits 0 on a tidy module,
  non-zero on a stale `require`, and leaves `go.mod` untouched; a third test fails if SKILL.md
  stops making the claims;
- **host-only discovery** (`HostOnlyQueryTests`, 2026-12-08). `go list ./...` answers for the
  host GOOS/GOARCH only and exits 0, so a `//go:build linux` program on a Mac was reported as
  library-only. Fixtures pick the platform the host is NOT, so the tests bite on Linux CI too: a
  program for another OS / another arch / hidden by an exported `CGO_ENABLED=0` is a `confirmed`
  row with a `# host-excluded:` line; an `ignore` generator leaves a library a library and is
  named in an `# excluded:` line; a custom-tag program is reported, not dropped; the scan skips
  what the go tool skips; a FAILED cross query (a `go` shim) is exit 4 + `candidate`, never
  "excluded"; and no cross query runs when nothing is hidden (the shim logs zero calls);
- **the `-race`/cgo claim** (`RaceCgoClaimTests`): `go list -race` with `CGO_ENABLED=0` refuses
  for linux and windows (`-race requires cgo`) and succeeds for darwin — re-measured on every
  host, since `go list` runs cmd/go's check without compiling; SKILL.md must state exactly that;
- `clean` spares hand-written docs; and `generate-check` (a) ignores unrelated pre-existing
  dirt, (b) **fails** when `make generate` errors (`set -e`), and (c) detects a content change
  to an already-dirty file (status+diff snapshot).

## Behaviour grader (`scripts/eval/grade_makefile.py`)

The suites above prove the **templates** right. They cannot show that a model writes a better
Makefile with the skill than without it — and the 2026-09-10 real-repo comparison found that 9 of
10 assertions did not discriminate. The grader measures only behaviour, on three fixture repos it
writes itself (`service`, `monorepo`, `platform`):

- **control** axes (help runs, `test`/`vet` fail when they should, the program builds) are what
  both arms should get right; a difference there means the comparison is confounded;
- **treatment** axes are the [C] rules: `fmt-check` on an unparsable file and next to an invalid
  `testdata/` fixture, `vet` and `check-fast` under inherited `GOFLAGS=-json`, `check-fast` when
  no test ran, `test-all`/`lint-all`/`tidy-all` when EITHER module fails (both orders, so a
  hard-coded module order cannot hide a missing `|| exit 1`), `test-all` with no module at all,
  and a build target for a program the host cannot build.

Every axis is a positive run that must exit 0 plus negative runs that must not, each on a fresh
copy. `test_behaviour_grader.py` grades the grader: the skill's own `simple-project.mk` and
SKILL.md's monorepo block score full marks; 18 one-edit mutants each fail the axis they target,
**and the half they target** (a kill caused by a Makefile that no longer parses is not
attributed); the set of axes with no killing mutant is derived and empty; a Makefile whose every
target succeeds scores zero treatment axes, and one whose every target fails scores zero.
Writing a fixture needs no Go toolchain, because the skills CI runner has none; only grading
does, and the grading tests skip without it.

**Not run: the live comparison.** It needs a model writing Makefiles in an authenticated shell
(nested `claude -p` is sandbox-blocked here). Procedure, per shape, identical for both arms:
`grade_makefile.py fixture <shape> <dir>`, give the arm the text from `grade_makefile.py prompt
<shape>` in `<dir>` (skill installed vs. not), then `grade_makefile.py grade <shape> <dir>`.
Compare treatment passes only when control passes are equal; run several samples per arm.

## Mutation record, 2026-12-08

18 one-edit mutants of this round's fixes, each applied to a copy of the skill with its
applied-count checked (one initially matched 0 times and was voided, then re-targeted):
second pass disabled; cross query without `-e`; the on-host cgo message removed; the scan not
pruning `testdata`; a failed cross query read as "excluded"; `-json=false` dropped from simple's
`vet`, the guide's `vet` and complex's `check-fast`; `tidy-all` without `|| exit 1` and without its
guard; the inline loop put back in prose; a recipe fence retagged `makefile`; the tidy fixture's
unresolvable import removed; the race claim reverted; the `make build-*` and `go test*` grants
restored; the future import dropped. **17 killed. 1 registered survivor:** dropping
`CGO_ENABLED=1` from the cross query — with cgo off, `go list -e` still names a cgo-only package
`main` (measured), so the setting does not decide today's answer; it stays so the answer does
not rest on that quirk.

## Known Coverage Gaps

| Area | Gap | Priority |
|------|-----|----------|
| Skill effect | The behaviour grader exists and is self-tested, but **no live with/without-skill run has been graded with it** (see Behaviour grader) | High |
| Golden review fixtures | Still keyword-in-docs only; they show the vocabulary exists, not that a review finds the defect. The behaviour grader is the measurement that can | Medium |
| Missing `cover` target | No fixture for project without `cover` target | Low |