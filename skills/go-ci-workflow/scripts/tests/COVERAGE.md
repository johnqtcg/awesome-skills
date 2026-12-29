# Go-CI-Workflow Skill — Test Coverage Matrix

Counts below are re-derived from the suite, not hand-maintained. Re-run
`python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v` after any
change and update the table.

## Test Files and Counts

| File | Tests | What it validates |
|------|------:|-------------------|
| `test_skill_contract.py` | 94 | Frontmatter **and its auto-approval surface as a reviewed allow-list** (writes and execution such as `make`, `yq eval -i`, `docker build -o`, `actionlint -shellcheck=` must prompt), the build-tag rule, SKILL.md structure, per-gate body content, all reference-file contracts, action/tool/Go-version currency (incl. the golangci-lint **installer** pin), cross-document timeout consistency, cross-reference integrity, run-regression fail-closed **and success-path** behaviour, discovery-script surface, the no-login `latest_tag` re-verify recipe **executed** against canned `git ls-remote` output; the shared-target contract with go-makefile-writer (`make ci` content, retired `ci-api-integration`) |
| `test_golden_yaml.py` | 41 | Supply chain: every checkout sets `persist-credentials: false`, the golangci installer comes from the binary's own tag, Make-driven jobs never pin a tool a second time, tagged vet/lint use one tag set. Structural + semantic validation of **every** YAML block in **every** reference; fork guards **evaluated** per event and per actor (fork PRs and Dependabot-triggered `pull_request`/`push` runs must be skipped); every step that reads the repository (local action, `make`/`go`, setup-go's cache) must follow a checkout in its job; every job installs, before it calls them, Go and the tools that its targets need; the inline fallback and SKILL.md's core gate contain what `make ci` runs; schedules are nightly; an example's assumptions name every `make` target it calls; the fallback format gate **executed** (+ actionlint when installed); every integration / vulnerability / fuzz job parsed and checked to call `make test-api-integration` / `make vuln` / `make fuzz` (fuzz: schedule only, crashers uploaded; govulncheck: push and schedule only, evaluated) |
| `test_discover_script.py` | 27 | `discover_ci_needs.sh` behaviour against real fixture repos, including the silent-corruption paths: apostrophes, unreadable directories, `.git` leakage, bad roots, GNUmakefile; **every** explicit Make target (it used to report only CI lane names, so `install-tools`/`test`/`lint`/`build` were invisible) with assignments, special, pattern and computed targets excluded; custom `//go:build` / `// +build` tags in `*_test.go` headers, with platform/toolchain tags, **negated tags** (`!integration`, `!(a || b)`), body comments, non-test files and vendor dropped; `X ::= y` is not a target; `install-risk` rows for Makefile installers fetched from a moving ref (`HEAD`/`master`/`main`, `releases/latest`, `@latest`) |
| `test_golden_scenarios.py` | 12 | 12 golden fixtures, each bound to the SKILL.md section and the scenario-scoped references that must honour it |
| `test_live_eval_harness.py` | 27 | The live A/B harness and its grader — offline: scenario derivation, treatment assertion, good-vs-bad discrimination, control axes |
| **Total** | **201** | Two tests are environment-gated, and `run_regression.sh` derives the allowed skip count from what it found: `test_actionlint_when_available` (no `actionlint`) and `test_format_gate_decides_correctly_on_every_shell` (no `go`) |

## Discriminating Power — Measured, Not Claimed

A test count is not a guarantee. The suite is graded by mutation: inject a
defect, confirm the suite goes red. **The harness is committed** —
`scripts/mutation_sweep.py` — so every number below is reproducible:

```bash
python3 scripts/mutation_sweep.py --verify   # anchors only
python3 scripts/mutation_sweep.py            # full sweep
```

Measured 2026-12-08: **46 of 48 killed, 2 expected survivors, 0 errored**, every
outcome matching its registered expectation. Six mutations were added for that day's
fixes (Dependabot clause dropped from the fork guard, a job running `make` before
checkout, govulncheck on PRs, the probe reporting `!integration` / `X ::= y` / missing a
`HEAD/install.sh`), and three anchors repointed after the text they bind changed; the
Dependabot and govulncheck kills were attributed by hand to the test written for them.
2026-12-07: 40 of 42. Three anchors were repointed after the
round-4 fixes and three mutations added (probe back to an allow-list of names, build
tags ignored, a checkout that persists the token). 2026-12-04: 38 of 40 (earlier the
same day: 33 of 35; 2026-09-17:
27 of 29). The five newest pin the contract with go-makefile-writer: the integration lane's
target name, `make vuln`, the fuzz job's schedule gate, discovery of the lane targets, and
what §4 says `make ci` runs. The six
added mutations reproduce the defects fixed that day — see *Copyable-YAML
semantics* below — and `stale_tool_pin` was re-anchored on govulncheck after
golangci-lint stopped being a `go install`.

**Read that number correctly.** The committed registry is a *regression*
harness, not an unbiased estimate of discriminating power: its mutations were
chosen from defects actually found, so a high kill rate says those specific
defects cannot come back — it does not say the suite would catch an arbitrary
new one. An independent audit on 2026-09-17 ran a broader 58-mutation set and
measured roughly **50% fail-open overall, and ~91% on pure prose-semantic
inversions**, while the structural/YAML/version-pin domain measured near 0%.
Both figures are true; they answer different questions. The two registered
`SURVIVE` entries exist to keep that honest — they are prose inversions the
suite deliberately does not guard, and a sweep reporting them as killed would
mean someone had added a phrase-matcher that will eventually deceive itself.

Caught, verified by the sweep: a secret handed to an unguarded `pull_request`
job; a fork guard inverted in YAML or prose; `contents: read` → `write`;
`cancel-in-progress` ungated, set to `true`, or **inverted to `!=`**; a deleted
`concurrency` block; a gutted gate body; a stale action major or tool pin, in
YAML or in prose; an unattributed `@vN`; an invalid runner label or permission
scope; a broken `.md` cross-reference; pruning regressions in the probe; **a
job discovery filter keyed on the field it validates**; **a stale or
end-of-life Go matrix**; **timeout prose drifting from the §8 table**; **the
two shape taxonomies drifting apart**; **a runner backdoor, a removed test-count
floor, or a removed skip ceiling**; **§3's setup-go cache claim reverting** and
**§6's self-hosted trust-boundary content being gutted**.

Deliberately **not** caught: renaming a gate heading's style (`### 4)` →
`####`). The suite matches gate *names*, which are a real contract the golden
fixtures key on, but no longer pins the heading prefix — an earlier version
broke on harmless restyling while ignoring two empty gate bodies.

## What Each Layer Proves — and What It Does Not

These tests validate the skill's **authored artifacts** (SKILL.md,
references, scripts). They are deterministic and offline, and they do **not**
measure generation quality. That measurement lives in `scripts/run_live_eval.sh`,
which is a separate, human-run layer — see *Live evaluation* below.

### `test_skill_contract.py` (94)

- `TestFrontmatter` — `name`/`description` present; no unsupported frontmatter keys.
- `TestSkillMdStructure` — 350-line budget, 5 mandatory gates (matched by name,
  not heading style), **per-gate body assertions scoped to each gate's own
  section**, 6 repository shapes, execution paths, output contract,
  cross-reference to `$go-makefile-writer`.
- `TestWorkflowQualityGuide` — 15 baseline sections, §16 action pinning (both
  tiers, Dependabot, re-verify step), §11 tool-pin table with its own re-verify
  instruction, `cache-dependency-path` guidance.
- `TestAdvancedPatterns` — 9 advanced sections, and §6 (a named Gate 3 load
  target) must carry the trust-boundary facts, scoped to §6's own body: the
  public-repository prohibition, why per-job destruction is not a boundary,
  runner groups, and `GITHUB_TOKEN` exposure. It shipped as nine content-free
  bullets that every heading-level assertion happily passed.
- `TestRepositoryShapes` — 6 shapes; multi-module matrix sets
  `cache-dependency-path`; `go.work` documented; path-filter job carries
  `pull-requests: read`; path-filter × required-status-check interaction.
- `TestActionVersionCurrency` — §16 is the single source of truth; every
  `uses:` pin must match it; denylist against known-stale majors.
- `TestToolVersionCurrency` — §11 is the single source of truth for `go install`
  pins. Checks the install paths, the versions, prose mentions of a tool
  version, and rejects any `@vN` written without naming its action.
- `TestGoVersionCurrency` — §13 is the single source of truth for Go matrix
  majors; every literal must match it; declared majors may not be end-of-life.
  Go ships a major every ~6 months, faster than actions or tools, and this was
  the one pin class with no re-verify discipline.
- `TestTimeoutConsistency` — the §8 timeout table is the source of truth and
  the always-loaded prose is derived from it, not a second hardcoded copy.
- `TestCrossReferences` — every `` `*.md` `` pointer resolves; every shipped
  reference is named by SKILL.md.
- `TestRunRegression` — runner is fail-closed; a failing validator aborts with
  its exit code; and the **success path** is executed against a generated stub
  suite (no recursion): a clean run passes and names the tests it ran, a
  collapsed discovery fails, unaccounted skips fail, and a skip-flavoured
  environment variable has no effect. Until these, only the abort path had
  ever run, so a backdoor around the test step was undetectable.
- `TestDiscoveryScript` — the categories listed in the script's header are the ones it
  prints; pruning, `go-workspace`, `toolchain`, app-vs-library signals present in the
  script source.

### `test_golden_yaml.py` (41)

Extracts every ```yaml``` block from **every** `references/*.md` and classifies
it before applying rules (complete workflow = `jobs:` **and** a trigger;
otherwise a fragment). Asserts: parses; workflow has name + trigger + jobs;
every job has `runs-on` + numeric `timeout-minutes`; runner labels are real;
permissions declared, scopes valid, `contents: write` absent; `cancel-in-progress`
event-gated everywhere; `pull_request` workflows declare `concurrency`; fork
guards are `==` not `!=`, read from the **parsed** `if:`; secrets on a
`pull_request` workflow are fork-guarded; no `@latest`; no hardcoded Go version
outside a matrix; declared Go versions are plausible; matrix/subdir setup-go
sets `cache-dependency-path`. With `actionlint` installed it additionally lints
each complete workflow.

`workflow_call` workflows are exempt from the `name` and `permissions` rules —
they inherit both from the caller.

#### Copyable-YAML semantics (added 2026-12-04)

Every rule above checks what a block *is*. Seven shipped defects passed all of
them, because each was about what a copied block *does*:

| Test | Defect it reproduces |
|---|---|
| `test_fork_guards_admit_trusted_events_and_reject_forks` | §12 recommended the same-repo check **alone** — false on push/schedule, so the job silently stopped running on main (a skipped job passes a required check); advanced §2 listed `push` and forgot `schedule`. A small GitHub-expression evaluator judges every guard — YAML `if:` **and** inline prose `` `if: …` `` — against push, schedule, workflow_dispatch, a same-repo PR and a fork PR. `test_expression_evaluator_matches_github_semantics` checks the evaluator first. |
| `test_workspace_steps_come_after_a_checkout` (+ `test_workspace_need_classifier`) / `test_composite_action_does_not_check_out_its_own_repo` | the composite-action usage ran `uses: ./…` with no checkout before it, and the composite checked out its own repo. 2026-12-08: the test covered `uses: ./` only, while the fork-guard job in advanced §2 ran `make` as its only step and the §13 matrix job set up Go (cache on) with no checkout — widened to every step that reads the repository; red on the old §2 |
| `test_every_job_installs_the_tools_it_calls` (+ `test_missing_tools_classifier`) | seven example jobs ran `make ci`, or a target like it, with no `make install-tools` before it, two of them without setup-go; a fresh runner has no golangci-lint. `TARGET_NEEDS` says what each target needs and is compared with go-makefile-writer's golden Makefiles when that skill sits alongside |
| `test_schedules_run_nightly_as_the_text_says` | the main golden example ran on Mondays only, while its text said nightly |
| `test_assumptions_name_every_make_target_the_example_calls` | the main golden example called `make vuln` without naming the target among its assumptions |
| `test_setup_go_cache_path_always_resolves` | the reusable workflow and composite set a non-root `go-version-file` with no `cache-dependency-path` (fails by §3's own claim); and `…/go.sum`-only lists fail for a dependency-free module, which has no go.sum. The old test matched only `${{ matrix.` — narrower than the rule. |
| `test_concurrency_group_is_unique_per_pull_request` | `github.head_ref` (a bare branch name) in 7 groups: two fork PRs from `patch-1` cancelled each other |
| `test_no_step_level_go_cache_override` | §10 set `GOCACHE` on a step — setup-go saves only the dirs `go env` reported during its own step |
| `test_golangci_lint_is_not_built_from_source` | 7 `go install` builds of golangci-lint, which upstream does not support |
| `FormatGateExecutionTests` | the fallback gate `test -z "$(gofmt -l .)"` exits 0 on unparsable code under both Actions shells. The shipped `run:` script is **executed** against clean / unformatted / unparsable / invalid-`testdata` fixtures. The nested-testdata case caught the first fix, which passed package dirs to gofmt — gofmt recurses into directories. |

Job discovery keys off `steps:`/`uses:` and excludes composite actions via
`runs.using`. It must **never** key off `runs-on`: doing so made the rule its
own precondition, so a job missing `runs-on` was dropped from the check that
requires it — `repository-shapes.md` §5 shipped a `docker-build` job GitHub
would reject, exempt because it was more broken. Pinned by
`test_jobmap_fallback_is_not_keyed_on_the_field_it_validates`, which uses
synthetic input so a compliant corpus cannot mask a revert.

### `test_discover_script.py` (27)

Executes the probe against real temp repos: Makefile without ci targets, no
`scripts/` dir, go.mod-only, empty, bad root, vendored modules, dependency
trees across **all** probes, monorepo Dockerfiles below depth 2, `go.work`,
`toolchain`, app/library heuristic, rich repo firing every category that the script's
header declares, TSV shape.

### `test_golden_scenarios.py` (12)

Every assertion binds a fixture field to the skill text that must honour it:
declared shapes/gates/execution paths/output fields must exist in the SKILL.md
section that owns them, and parity levels must sit on the fallback ladder.
`skill_rules_that_must_fire` is searched only in SKILL.md plus the references
that scenario's `load_references` declares — so a rule living in a file the
skill would not open for that scenario is a visible gap, not a silent pass.
A guard also rejects a fixture that declares conditional references but whose
rules are all satisfiable by SKILL.md alone (it would be testing nothing).

## Live Evaluation — the generation layer

`scripts/run_live_eval.sh` is the only layer that puts a model in the loop. It
runs the 12 golden fixtures through a with-skill and a without-skill arm and
grades the responses structurally, on four axes reported separately: **shape**
(Gate 1 vocabulary), **parity** (every job labelled `make target` / `repo task` /
`inline fallback`), **contract** (the 9 Output Contract items in a label
position), **integrity** (the `Not run in this environment` literal with a reason
and next commands). A single blended number would hide which axis moved.

It needs a CLI supplied via `GO_CI_WORKFLOW_EVAL_CMD`, so it does not run in CI.
It can run from inside a Claude Code session, but not inside its tool sandbox: there
the nested `claude -p` cannot read `~/.claude/.credentials.json` and prints "Not logged
in". That message is the sandbox, not a missing login — an earlier version of this file
concluded no session could ever run the harness, and that is why nothing was recorded.

Three properties make the result trustworthy rather than decorative:

- **A setup failure exits 3 and grades nothing.** A missing command, an empty
  response, or an installation leak is not a score of zero — those are
  indistinguishable in a blended report, and a zero reads as "the skill
  failed".
- **The with-skill arm asserts its treatment.** The response must carry
  vocabulary only SKILL.md defines (≥2 gate names, ≥1 execution-path label). If
  the skill did not actually load, the arm aborts as a setup failure instead of
  silently becoming a second control arm and producing a bogus null result.
- **The grader is proven to discriminate.** `--dry-run` replays three committed
  recordings with no model: a good response, a defective twin differing only in
  two planted defects, and an untreated response. The planted axes must each
  move by a full 1.00 **and the two control axes must stay exactly equal** — so
  the grader is shown to respond to the defect rather than to length or tone.
  The untreated recording must trigger the abort. A grader that cannot fail is
  worthless, and a treatment guard that is never exercised is not a guard.

`scripts/live_eval_grader.py` is a file of its own, so it can be linted, imported and
tested directly. `run_live_eval.sh` copies it into its work directory and runs the copy.

## Coverage Summary

| Category | Total | Tested | Coverage |
|---------|-------|--------|----------|
| Mandatory gates (heading **and** body) | 5 | 5 | 100% |
| Repository shapes | 6 | 6 | 100% |
| Job types (core/docker/integration/e2e/vuln/static) | 6 | 6 | 100% |
| Trigger types (PR/push/schedule/workflow_call) | 4 | 4 | 100% |
| Execution paths (make/repo-task/inline) | 3 | 3 | 100% |
| WQG sections (incl. §11 tool pins, §16 action pins) | 16 | 16 | 100% |
| Advanced pattern sections | 9 | 9 | 100% |
| Golden fixtures (scenario-scoped) | 12 | 12 | 100% |
| Reference files with YAML validated | 6 | 6 | 100% |
| YAML blocks parsed | 46 | 46 | 100% |

## Known Gaps

| Gap | Priority | Notes |
|-----|----------|-------|
| Prose semantics can still be inverted | **High** | Rewriting a guidance sentence to say the opposite while keeping its keywords. Measured on 2026-09-17 at ~91% survival across 22 such mutations — including inverting the secret fork-gate rule, endorsing `pull_request_target` with secrets, inverting the `permissions`-replacement rule, and hollowing out the Local Parity and Execution Integrity gates. An earlier revision of this file called it "the one mutation that survives"; that understated it by more than tenfold. Two representative inversions are registered in `mutation_sweep.py` with `expected=SURVIVE` so the gap stays visible rather than being quietly claimed as covered. A general phrase-matcher is not the fix — it is satisfied by any rewrite reusing the words. What does work, and is applied to the two highest-stakes claims (§3 setup-go cache, §6 self-hosted trust boundary), is binding a specific known defect to a section-scoped assertion. Everything else is a code-review responsibility. |
| No measured generation result yet | **High** | `scripts/run_live_eval.sh` exists and its grader is verified offline, but **no A/B measurement has been recorded**. The blocker this row used to name — "a nested session cannot provide an authenticated terminal" — was a misdiagnosis: run the harness outside the tool sandbox and the existing login works. It costs 12 scenarios × 2 arms of model calls. Until it is run and committed, nothing here says the skill improves a model's output — only that the artifacts are internally sound; the test count and the mutation score measure the artifacts. |
| actionlint is optional, not required | Medium | Without it, `${{ }}` expression and context semantics are unverified; the run says so (WARNING + qualified success line). **First actually executed 2026-09-17**, and it failed immediately for two reasons unrelated to the YAML: the test linted illustrative fragments as if they were workflows, and invoking bare `actionlint` with `cwd=tmp` exits 3 ("no project was found") before linting anything — so the test could never have passed. Both fixed; all 6 complete workflows lint clean. Install the release binary if `go install` is blocked by a proxy. **2026-12-07**: v1.7.7 run on the 6 complete workflows (clean) and, as a one-off, on all 17 job fragments wrapped into a minimal workflow by indentation: the only findings were a deliberately elided `steps: '...'` example and an aggregator fragment whose `needs:` names jobs from the block before it. |
| Versions are point-in-time | Low | Action majors, tool pins and Go majors verified 2026-12-08 with `git ls-remote` (no login); setup-go cache behaviour read from v7.0.0 source 2026-09-17 and re-checked 2026-12-08 (v7.1.0 changes no cache code). The currency tests keep examples internally consistent with §11/§16 but cannot detect that upstream shipped a newer release — re-verify at generation time. |
| Always-loaded context is large | Low | SKILL.md + `workflow-quality-guide.md` + `golden-examples.md` load on every call: ~53.5 KB on 2026-12-08, up from ~49 KB after the Dependabot, install-risk and re-verify fixes. Splitting the optional jobs (§5–§9, §13) into an on-demand file would cut it, at the cost of rewiring the `§N` cross-references and the section-scoped tests; not done. |
| discover script is a probe, not a classifier | Low | app-vs-library is a heuristic; Taskfile/mage task bodies, CGO, codegen, private modules and cross-platform needs are not inferred; Dockerfiles are found only 4 levels deep; only the documented PRUNE list is excluded. All limits are declared in the script's own LIMITS block, and SKILL.md requires manual confirmation. |
