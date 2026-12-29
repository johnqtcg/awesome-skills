# readme-generator Skill — Test Coverage Matrix

**Total: 387 tests** — 133 contract + 43 golden-scenario + 72 discovery-behavioral +
115 forward-eval + 24 model-eval. None is skipped: the live model run is a separate script
(`scripts/model_eval.py`), and its plumbing is tested against a fake `claude`.

These numbers are pinned by `test_skill_contract.py::TestCoverageDocIsCurrent`, which
counts the live suite and fails when this file drifts. The previous version of this
document claimed 151 tests and documented a `TestAgentsConfig` class that did not exist —
a stale coverage doc reads as coverage, so it is now machine-checked.

## What each layer can and cannot prove

| Layer | Proves | Does **not** prove |
|-------|--------|--------------------|
| Contract (`test_skill_contract.py`) | The skill documents a rule, references resolve, templates satisfy their own matrix | That a model follows any of it |
| Golden scenarios (`test_golden_scenarios.py`) | Fixture metadata is self-consistent and the concepts it names exist in the skill | Anything about produced output |
| Discovery behavior (`test_discovery_script.py`) | The router classifies 20+ real repo shapes correctly and never dies mid-probe | — (this layer runs real code against real fixtures) |
| Forward eval (`test_forward_eval.py`) | The grader distinguishes a grounded README from a fabricated one, for stated reasons | That a **live model** produces grounded READMEs — that needs `scripts/model_eval.py` |
| Model-eval plumbing (`test_model_eval.py`) | The live A/B stages the skill without the answer READMEs, verifies each arm's treatment from its transcript, refuses to score errors, and splits fabrication from this skill's structure rules | Anything about a real model — that is the live run (§6) |
| Mutation sweep (`scripts/mutation_sweep.py`) | Each check added on 2026-12-15 fails when its rule is broken (28/28, each by its named test) | Checks added at any other time |

Layers 3 and 4 execute code against materialized repositories. Layers 1 and 2 are
document-structure checks; they are cheap and catch drift, but they are not evidence of
behavior and are not counted as such here.

**`GoldenExamplesSurviveTheGrader` closes the tightest loop available without a model**:
the golden examples are what the model is *shown* as calibrated output, and the grader is
what its output is *checked* with. If an exemplar fails the grader, the skill teaches
something it then penalises. On its first run this caught two real defects in
`golden-library.md` — commentary that had leaked inside the fenced README (modelling the
meta-language the skill forbids, and citing a `testdata/` path the example repo lacks), and
a missing Documentation Maintenance section that Template B had gained but the golden
example had not.

## 1. Contract Tests (`test_skill_contract.py`) — 133

| # | Class | Tests | Covers |
|---|-------|-------|--------|
| 1 | TestFrontmatter | 3 | Name, description keywords, description length |
| 2 | TestGates | 6 | 5 gates present, gate count, project types listed |
| 3 | TestAntiExamples | 4 | Section exists, BAD/GOOD count ≥ 7, topic coverage, code blocks |
| 4 | TestScorecard | 10 | 3-Tier section, type-aware Standard applicability, "Applies to" column ↔ `lint_readme.STANDARD_SCOPE`, all 14 items, the three items needing a human, output format |
| 5 | TestSelectiveLoading | 3 | Section exists, all refs listed, loading conditions |
| 6 | TestBadgeStrategy | 3 | Section, detection order, private-repo fallback |
| 7 | TestEvidenceMapping | 3 | Section, table format, `Not found in repo` rule |
| 8 | TestLightweightMode | 3 | Section, trigger conditions, required sections |
| 9 | TestChineseBilingual | 3 | Section, keep-English rule, heading style |
| 10 | TestUpdateTriggers | 3 | SKILL.md routes to the matrix; matrix lives in checklist.md with ≥ 10 rows |
| 11 | TestTemplatesRef | 4 | File exists, 5 templates, depth, no verification status |
| 12 | TestGoldenExamplesRef | 7 | File, ToC, ≥ 5 examples, types, evidence mappings, repo signals, depth |
| 13 | TestCommandPriorityRef | 6 | File, priority ladder, language patterns, conflict resolution, extraction, depth |
| 14 | TestChecklistRef | 6 | File, 3 phases, mistakes by type, refactor checklist, trigger matrix, depth |
| 15 | TestStructuralIntegrity | 7 | Workflow steps, evidence targets, monorepo, navigation, E2E, output style, community files |
| 16 | TestOutputContract | 4 | Section, 9 mandatory fields, JSON block, field count |
| 17 | TestDiscoverScript | 7 | Exists, executable, referenced in skill/loading/workflow, 10 dimensions, TSV |
| 18 | TestVersionRules | 7 | Section, Go/Node/Python/Rust rules, How to Apply, depth |
| 19 | TestDegradationPatterns | 5 | Section, 4 levels, degraded in skill, depth, evidence column |
| 20 | TestCrossCuttingIntegrity | 5 | SKILL.md ≤ 600 and ≤ 400 lines, refs exist, no orphaned reference, total content ≥ 1500 |
| 21 | TestTemplateRequiredSections | 5 | Each template satisfies its type's matrix; no foreign sections; License fallback present; no verification language |
| 22 | TestLintReadmeScript | 6 | Linter exists, wired into the workflow, every finding code has a severity; the live harness exists, has a baseline arm and is named where the gap is reported |
| 23 | TestCoverageDocIsCurrent | 3 | This file's totals match the live suite; no phantom class names |
| 24 | TestGoldenSectionOrders | 2 | Golden section orders satisfy the same per-type matrix |
| 25 | TestToolGrants | 6 | No repo command (make, gh api, test runners, the target repo's own same-named scripts, the measured `bash -c …` / `python3 -c …` injections) is auto-approved; a `*` only ends an anchored pattern; every instructed command matches its grant literally; no `<path-to-skill>` or relative invocation; Edit granted; running repo commands is opt-in |
| 26 | TestInstallAndBadgeEvidence | 4 | Install-by-name rows require a registry entry and name the unpublishable markers; SKILL.md states the rule and R014; release badge reads Releases, tags get `github/v/tag`; a Makefile cover target earns no coverage badge |
| 27 | TestEvidencePrecedenceHasOneAnswer | 1 | No reference reopens "omit or mark?" |
| 28 | TestFrontmatterSchema | 3 | Keys are Claude Code's documented fields; name matches the directory; description length |
| 29 | TestRegressionRunner | 2 | Every runner step uses `$PYTHON`; no external validator by default |
| 30 | TestDescriptionTriggers | 1 | The description names the task in Chinese as well |
| 31 | TestCitedTestsExist | 1 | Every `test_*.py::Class` named in SKILL.md, the references, the scripts and this file exists |

## 2. Golden Scenario Tests (`test_golden_scenarios.py`) — 43

Nine fixtures (`golden/00*.json`) describing routing intent per scenario: Go service,
Go library, CLI, monorepo, lightweight internal, private service, Chinese output, stale-README
refactor, degraded no-build.

**Known limitation, stated plainly:** this layer checks that a fixture's declared
expectations are internally consistent and that the concepts it names appear in the skill.
It does not generate or grade a README. That is what layer 4 is for; these fixtures remain
useful as a routing-intent catalogue and as the source of scenario coverage.

## 3. Discovery Script Behavioral Tests (`test_discovery_script.py`) — 72

| # | Class | Tests | Covers |
|---|-------|-------|--------|
| 1 | DiscoveryScriptBehavior | 21 | Empty dir, empty Makefile, comment-only `.env.example`, `.yaml`-only workflows, Go service, GPL license, TSV key spelling, malformed manifests in the publishing probe, publish markers and release workflows — exit 0 + verdict in every case. Make targets and variable names in the spellings real projects use, assignments not taken for targets; targets, variables, workflows, scripts and the test-file count are complete, not cut. The three makefile names, includes, pattern rules and what a makefile may define besides; the four compose file names; env templates by name, and no real `.env*` file, also when a makefile includes it through a glob, a link or another spelling; a `json.py` in the repo is not run |
| 2 | DiscoveryScriptContract | 3 | No errexit/pipefail, `set -u` present, explicit trailing `exit 0` |
| 3 | TestRoutingSync | 6 | SKILL.md routing table ↔ script, both directions: the project types, one minimal repo per workspace signal, one per server framework, the names of the lightweight blockers |
| 4 | RoutingRegressions | 42 | Every shape the router got wrong, plus the lightweight-eligibility boundary (below) |

`RoutingRegressions` covers: Rust binary / library / workspace · Python package / console
script / Django · `packages/`-only monorepo · npm workspaces · single-`packages`-subdir
negative case · root `main.go` as binary · root `main.go` + `internal/` as service · `cmd/`
without `main.go` · Cobra command packages and several programs under `cmd/` in one module ·
`go.work` with several modules · several modules without `go.work`, and `tools/` or `examples/` modules that do not count · Node and Rust servers, and libraries and CLIs that only test
against a server framework · Go library package entrypoint · `package.json` `bin` object · dependency
named `bin-links` (old grep false positive) · `directories.bin` (same) · malformed JSON ·
empty workflows dir · `LICENSE.md` type detection · zero-entrypoint blocker · `go.work` as a
build system · Cargo workspace under `crates/*` reaching READY.

Lightweight eligibility: discovery **never promotes on its own** — a public Go SDK
(`go.mod` + `pkg/`, no CI, few dirs) was being downgraded and losing Installation and API.
It reports `lightweight_eligible` plus a named blocker list (`unclassified`, `monorepo`, `5+
top-level dirs`, `CI present`, `deployment surface`, `public distribution surface` — where
`project_type=library` counts as a public surface by definition). The Audience Gate decides
and records it with `lint_readme.py --type=lightweight`, which is what keeps one value that
generation, the Output Contract, and the linter all read.

## 4. Forward Evaluation (`test_forward_eval.py`) — 115

Fixture repositories are JSON manifests (`forward_eval/*/repo.json`) materialized into a
temp dir per test — not files checked into `skills/`, which would have pytest collecting a
fixture's own `tests/test_core.py`.

| # | Class | Tests | Covers |
|---|-------|-------|--------|
| 4a | FixtureRoutingTest | 3 | Each fixture reaches the effective type, base type, and verdict its manifest declares; scan collects make targets, npm scripts, env vars, workflows |
| 4b | GoServiceGrading | 8 | good.md clean; bad.md raises R001/R003/R004/R005/R006/R007/R008; per-check positive and negative cases |
| 4b | NodeCliGrading | 8 | good.md clean; bad.md raises R002/R004/R005/R008/R010/R011/R012; npm script resolution; package-manager built-ins are not scripts; `./path` equals `path`; type-aware sections |
| 4b | PyLibraryGrading | 6 | good.md clean; bad.md raises R001/R004/R007/R008/R012; toolchain matching; path existence |
| 4b | LightweightGrading | 4 | Effective type is `lightweight` while base stays `cli`; a Template E README is not graded against Template C |
| 4b | RustWorkspaceGrading | 4 | `crates/*` workspace reaches READY with both modules as entrypoints; `cargo --workspace` accepted |
| 4b | PrivateCliGrading | 5 | A `"private": true` CLI: by-name installs (`npm i -g`, `npx`, `pnpm add -g`, `yarn global add`, behind `sudo`) are R014, from-source ones are not; C2 and S5 fail on the bad README |
| 4b | InstallByNameOtherEcosystems | 3 | Cargo `publish = false` and the `Private :: Do Not Upload` classifier; PEP 503 name normalisation; `--path` / `--git` installs stay legitimate; no marker → no finding |
| 4b | ReleaseBadgeEvidence | 2 | `github/v/release` without a Releases workflow is R015; goreleaser / action-gh-release / `gh release create` count; `github/v/tag` is left alone |
| 4b | LiveRunPathRegression | 1 | `./migrations` from a live-run README is an existing directory |
| 4b | FalsePassRegressions | 6 | The five ways a fabricated README scored PASS against v1 of the grader, plus primary-vs-secondary section severity |
| 4b | GraderPropertiesTest | 30 | Build outputs exempt, module paths exempt, slash-separated alternatives exempt, external-repo paths exempt, `scorecard` as topic vs self-report, prose backticks not command-checked, nested fences, severity → exit status, the JSON summary fields SKILL.md credits to the linter |
| 4b | NamesTheRepoDefines | 25 | Targets, npm scripts, bun files, compose files, variables (in every kind of env template), license and workflow badges that the repo has are never flagged, whatever their spelling and number, the options before them, and the directory, package or included makefile that holds them; the one it lacks still is. Programs of npm dependencies, docker `-f` files, paths through the directory of a `git clone`. What only `make` or the reader can settle is printed as `# not checked`, not reported, and leaves C2 and S1 unchecked |
| 4b | RequiredSectionSyncTest | 3 | SKILL.md matrix ↔ `lint_readme.REQUIRED_SECTIONS`: the types and the sections in each row |
| 4b | GoldenExamplesSurviveTheGrader | 7 | Each shipped `references/golden-<type>.md` README, linted **and scorecarded** against its fixture repo; the fixture holds exactly what that file's Repo signals declare; the library example imports a package that its repo has |

The stdout-only live layer that used to sit here (`LiveForwardEval`, `run_live_eval.sh` and its
two plumbing classes) was removed on 2026-12-15: it had no baseline arm, it pointed the model at
`SKILL.md` inside this package — one search away from every `good.md` — and it had never run.
`scripts/model_eval.py` replaces it (§5, §6).

## 5. Live A/B Harness Plumbing (`test_model_eval.py`) — 24

Driven against a fake `claude` that writes a README (or not), emits stream-json and writes a
session transcript with or without the skill in it.

| # | Class | Tests | Covers |
|---|-------|-------|--------|
| 5a | TestStaging | 6 | The skilled arm gets SKILL.md, references and the two scripts but no `scripts/tests` and no `good.md`; the baseline gets the same repo and request; every fixture is a scenario; the lightweight request states the audience; the treatment mark is in SKILL.md and JSON-safe; one isolated command for both arms, no Bash grant |
| 5b | TestGradingSplit | 6 | Every linter code is classified fabrication or structure, exactly once; exemplars grade as declared; the private CLI's by-name install is fabrication; fixture budgets forbid any finding; commands the linter could not check are shown |
| 5c | TestRunOne | 6 | Happy path for both arms; a skilled arm that never loaded the skill, a contaminated baseline, a missing transcript, no README, and a skill edited during the call are all errors, never scores |
| 5d | TestCli | 6 | Exit 0 / 1 / 2 and `--regrade`; unknown id rejected; trigger mode counts loads; trigger prompts cover both languages and both directions |

### Scorecard applicability

`scorecard()` grades the three tiers with four verdicts per item — `PASS`, `FAIL`, `N/A`,
`UNCHECKED` — and reports `passed / applicable`, not `passed / total`.

| Item | Applies to | Why it matters |
|---|---|---|
| S2 Structure | Service, Monorepo, Lightweight | a Library README has no Structure section |
| S3 Configuration | Service, or any type with an env template or `config/` | a Library must not invent one |
| S4 Testing | all — but the **lint** half only when the repo has a linter | otherwise the tier demands a command C2 then flags as fabricated |
| C4, S6, H4 | never machine-scored | routing correctness, audience declaration, and optional-section gating need a human; they are named and excluded, never counted as passes |
| C2, S1 | not machine-scored while a command is `# not checked` | nobody has looked that command up yet |

**S4 resolves what a target runs, not what it is called.** A generic `check` used to count
as a test signal, so `make check-types` running `tsc --noEmit` satisfied "testing commands
included" while running no tests. The scan reads Makefile recipes and `package.json` script
bodies, so `make check` whose recipe is `go test ./...` passes and `make check-types` does
not. Recipe parsing covers all three idiomatic forms — indented recipe, `check: test`
aggregate (resolved recursively, with cycle detection), and `check: ; cmd` inline — plus
escaped-newline continuations, rules that name several targets, pattern rules, conditionals and
included files. A `## comment` on the rule line is not a prerequisite. Handling only the
indented form was a **false negative**:
it could not admit fabrication, but it rejected correct READMEs.

**`machine_result` and `final_result` are distinct.** C4 is a *Critical* item that is never
machine-scored, so a clean run reports `machine_result: PASS` with
`final_result: PENDING_HUMAN_REVIEW`. A machine FAIL stays FAIL — "pending" never softens a
failure. Reporting a single `PASS` while a Critical item sat unjudged was optimistic.

Before this, the tier was a flat six-item list with a `4/6` bar. A correct Library README
built from the skill's own Template B lost S2, S3 and S4 automatically and scored 3/6 —
**the skill could not pass its own Standard tier.** It went unnoticed because the golden
tests ran only the linter and never computed the card; both are now checked.

### Grader check codes

| Code | Severity | Detects |
|------|----------|---------|
| R001 | critical | `make <target>` that no makefile defines where the command may run: the place that `-C` / `-f` names, else the root or a directory the README entered with `cd`; toolchain command with no matching manifest there; docker `-f` file that does not exist |
| R002 | critical | npm/yarn/pnpm/bun script that no `package.json` defines where the command may run (with `-w`, `--filter` or `-r`: in any package); `bun <file>` with no such file |
| R003 | critical | Configuration variable absent from the env template, or no config source at all |
| R004 | critical | Cited path does not exist (build outputs and module paths exempt) |
| R005 | critical | Placeholder residue: `{VAR}`, `OWNER/REPO`, TODO/TBD/FIXME, `your-org` |
| R006 | standard | Verification-state or scorecard language in the README body |
| R007 | critical | Coverage % matching no committed target, benchmark numbers with no committed output, throughput, test counts, latency |
| R008 | critical | Badge whose evidence (workflow file, codecov config, LICENSE) is absent |
| R009 | **critical** | No section **titled** as the type's primary entry path (Quick Start / Installation / Usage / Repository Overview and their aliases). Name-based — see Known Gaps |
| R010 | standard | ToC label/anchor does not match its heading |
| R011 | standard | Double-language heading |
| R012 | standard | A non-primary required section is missing |
| R013 | standard | Project type undetermined — section checks did not run; result is `INCOMPLETE`, never `PASS` |
| R014 | critical | Install-by-name of a package the repo marks unpublishable (npm `"private": true`, Cargo `publish = false`, `Private :: Do Not Upload`) |
| R015 | standard | `github/v/release` badge with no workflow that creates GitHub Releases (a Release made by hand leaves no file, hence not critical) |

### Result states

`summarize()["result"]` is four-valued, because three different situations were previously
all reported as `PASS`:

| Result | Meaning | Exit status |
|---|---|---|
| `FAIL` | a critical finding — the README asserts what the repo does not support | 1 |
| `INCOMPLETE` | something was never graded: the structure (R013, project type unknown) or a command (`# not checked`) | 0 |
| `WARN` | standard findings only — real defects, none of them vetoing | 0 |
| `PASS` | checked, nothing found | 0 |

Exit status keys on `FAIL` alone: the skill's Standard tier tolerates up to two failures by
design, so a warning must not break a caller's gate — but it must not read as clean either.

## 6. Live Run, 2026-12-15

`python3 scripts/model_eval.py --repeat 3 --jobs 4`: Sonnet for both arms, 6 fixtures × 3 × 2 =
36 calls, all completed; skill `941a2d528a7107c4`. The linter shipped that day differs from it only
by the two false-positive fixes below, which can only remove findings. Every failing sample was read
before its verdict was accepted.

| | Baseline | Skilled |
|---|---|---|
| READMEs with a fabrication finding, as run | 2/18 | 0/18 |
| …after fixing the grader | **0/18** | **0/18** |
| Structure findings (this skill's own section names; adherence, not compared) | 29 | 0 |
| Ran discovery and the linter | — | 18/18 |
| Cost / mean time | $0.81 / 11 s | $2.05 / 21 s (2.5×) |

Grader false positives found by reading the answers, each pinned by a test using the exact line:
`npm link` reported as an undefined script (the built-in exemption list had eight words; now the
npm / pnpm / yarn / bun command sets); `./src/cli.js` and `./migrations` reported missing (a
leading `./` was not stripped). A 2-call pilot found the first one.

Trigger probe (`--trigger --repeat 2`, plain requests with the skill installed): loaded on **8/8**
should-trigger prompts (two Chinese, two English) and **0/8** should-not.

What it shows: on these six fixtures neither arm fabricates — including the private CLI, where the
baseline also noticed `"private": true` and avoided the by-name install. The measurable difference
is that the skilled arm runs discovery and the linter and follows this skill's section layout, at
2.5× the cost. It does not show that the skill prevents fabrication a base model would otherwise
make; the fixtures are small and clean enough that the base model does not fabricate.

## Known Gaps

1. **The fabrication axis did not discriminate** (§6). Fixtures where a capable base model does
   fabricate — a large repo with stale docs, conflicting command sources, a Makefile whose targets
   are named for things they do not do — are the next step.
2. **R009 is name-based.** It is Critical and its old message said "a reader cannot get started",
   but it matches heading names: 11 of 18 baseline READMEs were flagged while carrying a working
   path under `Usage`, `Development`, `Crates` or `Building and testing`. The message now says what
   is checked; a content-based check (is there an install or run command near the top?) is open.
3. The grader was corrected after reading this run's answers; it is unproven on answers it has not
   seen.
4. Golden scenarios (layer 2) remain document-level; layer 4 supersedes them for behavior.
5. The grader checks command *existence*, not command *correctness* — a `make test` that is
   defined but broken passes R001. Nothing here executes the documented commands.
6. **The linter is a floor, not the Critical tier.** It catches high-frequency C1/C2
   violations; a plausible-but-wrong prose claim, or a structure description that is stale
   rather than invented, passes clean. SKILL.md states this where the scorecard is defined.
7. Java, Ruby, and .NET have no routing branch and no command snippets.
