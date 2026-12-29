---
title: go-ci-workflow skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-ci-workflow Skill Design Rationale

`go-ci-workflow` is a design and refactoring framework for GitHub Actions CI in Go repositories. Its core idea is: **you do not start by writing a workflow YAML that merely looks standard; you first determine what shape the repository has, how it runs locally, which tasks belong in the PR gate, and which parts must be degraded or deferred, and only then translate those facts into an honest, maintainable, reproducible CI structure.** That is why the skill turns Repository Shape, Local Parity, Security and Permissions, Execution Integrity, Degraded Output, and structured reporting into one explicit path. It also guards against runs that turn green although one of their checks never ran.

## 1. Definition

`go-ci-workflow` is used for:

- creating or refactoring `.github/workflows/*.yml`,
- mapping repository structure to CI job design,
- making GitHub Actions reuse Makefile targets or other committed local entrypoints whenever possible,
- designing the split between core gate, integration, e2e, docker-build, vulnerability scan, and similar jobs,
- producing an honest fallback workflow when the repository lacks a Makefile or task runner,
- reviewing existing CI workflows for triggers, permissions, safety, and local equivalence.

Its output is not only YAML. It also includes:

- repository shape classification,
- the execution path of each job,
- trigger configuration,
- permissions and secret assumptions,
- tool versions used,
- missing local entrypoints or task targets,
- actual validation status,
- follow-up recommendations when parity is incomplete.

From a design perspective, it is closer to a Go CI architecture decision system than to a GitHub Actions template generator.

## 2. Background and Problems

The main problem this skill addresses is not "people do not know GitHub Actions syntax." The deeper problems in Go-repository CI are usually these:

- CI drifts away from the way the repository runs locally,
- repository shape is misclassified, so the workflow architecture does not fit the repository,
- no explicit degradation exists, so a repo with no stable entrypoints still gets represented as if full local parity existed.

Without a clear framework, the most common distortions fall into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Repository shape is never checked first | Monorepos, multi-module repos, services, and libraries all get forced into the same template |
| Makefile or local entrypoints are not reused first | Local and CI execution drift apart, making debugging harder |
| Job splitting is poorly designed | Everything is packed into one job, or expensive jobs are forced into every PR |
| The Go version is hardcoded, or a tool version is pinned in two places | `go.mod`, the Makefile, and CI fall out of sync, and upgrades become uncontrolled |
| Engineering details such as concurrency, timeout, or cache are omitted | Builds are slower and redundant runs waste resources |
| Permissions and secret boundaries are unclear | Fork PR safety is ignored and the workflow trust model remains vague |
| No job is responsible for tests behind a build tag | Nothing compiles them, so a refactor that breaks them is still merged |
| A job passes although its check did not run | The required check is green while the code is broken |
| The repo lacks stable entrypoints but the workflow still pretends local parity is complete | CI appears polished, but no local reproduction path actually exists |
| Output is unstructured | Teams cannot see why the workflow was designed this way or what is still missing |

The design logic of `go-ci-workflow` is to make "how does this repository actually run?" explicit before deciding "what should the CI look like?"

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `go-ci-workflow` skill | Asking a model to "write a Go CI workflow" | Manually copying a generic GitHub Actions template |
|-----------|------------------------|--------------------------------------------|----------------------------------------------------|
| Repository-shape detection | Strong | Weak | Weak |
| Reuse of Make / local entrypoints | Strong | Medium | Weak |
| Local parity awareness | Strong | Weak | Weak |
| Degradation handling | Strong | Weak | Weak |
| Job architecture | Strong | Medium | Medium |
| Trigger cost control | Strong | Medium | Weak |
| Permissions and secret boundary handling | Strong | Medium | Weak |
| Auditability of output | Strong | Weak | Weak |

Its value is not only that it can write a workflow. Its value is that it turns CI design from template copying into a repository-driven engineering decision process.

## 4. Core Design Rationale

### 4.1 The Repository Shape Gate Must Come Before Workflow Design

The first Mandatory Gate in `go-ci-workflow` is the Repository Shape Gate. It requires the repository to be classified first as one of the following:

- single-module application,
- single-module library,
- multi-module repository,
- monorepo with multiple apps/packages,
- Docker-heavy repository,
- reusable-workflow candidate.

This is critical because CI architecture does not exist independently from repository shape. Services and libraries differ in their matrix, Docker, and integration needs: for example, only a library that supports several Go versions needs a version matrix, and it gets no Docker job unless it ships an image. Single-module and multi-module repositories also differ substantially in `go.mod`, caching, paths, and job ownership.

If this first step is wrong, later job splitting, trigger strategy, and path filtering will all rest on a false premise.

Two cases are settled explicitly. A repository with a root `go.work` is one workspace whose modules build together, not a set of independent modules. A missing Makefile is not a shape at all: it can occur together with any of the six, so the Local Parity Gate (4.3) handles it in addition to the shape.

### 4.2 It Uses a Discovery Script to Gather Repository Facts First

The skill explicitly requires `scripts/discover_ci_needs.sh` to run first so it can collect:

- every explicit Makefile target, not only the usual CI names,
- alternative repo task entrypoints,
- Dockerfiles,
- `integration` / `e2e` directory signals, and custom build tags in test files,
- Go module structure, including `go.work` and the `toolchain` directive,
- a hint about whether the repository is an application or a library,
- current workflow files,
- tool clues explicitly referenced by Makefiles and shell scripts under `scripts/`,
- Makefile installers that download from a moving reference such as `HEAD` (see 4.8).

The value of this design is that it converts "repository state" from model inference into reproducible evidence. That avoids two common failures:

- the model assumes `make ci` exists when it does not,
- the model assumes the repo is single-module when nested `go.mod` files are present.

This is one reason `go-ci-workflow` is more reliable than a prompt that merely knows GitHub Actions syntax. It inspects repository facts before making architecture decisions.

The script is a probe, not a classifier. Its limits are listed at the top of the file, and the skill requires a manual check of the result. What the script does guarantee is that an interrupted or partly unreadable scan can be recognized:

- a finished run always ends with a `probe-complete` row, so truncated output cannot be read as "nothing found",
- unreadable paths produce a `partial-scan` row, and if no `package main` was found in the rest of the tree, the script reports `undetermined` instead of calling the repository a library.

The second rule comes from a real defect: an earlier version discarded read errors, and an unreadable `cmd/` turned an application into a library without any warning.

### 4.3 The Local Parity Gate Is Central to the Skill

One of the most important design choices in `go-ci-workflow` is the Local Parity Gate. It requires every job to state which execution path it uses:

- `make target`,
- `repo task`,
- `inline fallback`.

This matters because many CI workflows can run, but still fail the maintainability test of "how you run locally is how CI runs." The Local Parity Gate solves practical questions such as:

- can a developer reproduce the failure path directly,
- is CI behavior constrained by the same local entrypoints,
- will CI gradually drift from local scripts as the repository evolves.

One of the clearest differences in the March 2026 evaluation also comes from this layer: all three runs with the skill marked whether CI is equivalent to local execution, and none of the three runs without it did.

### 4.4 It Prefers Make-Driven Delegation vs. Inline Commands

Execution Priority is explicit:

1. prefer Makefile targets,
2. then use committed task runners or scripts,
3. use controlled inline fallback only last.

This is a mature engineering choice. The problem with inline commands is not that they never work. The problem is that they make it easier for:

- local and CI behavior to drift,
- parameters, versions, and environment variables to fragment,
- maintainers to lose track of the repository's canonical entrypoint.

That is why the skill's default goal is not "put commands into the workflow." It is "make the workflow reuse what the repository already treats as the canonical entrypoint." Only when the repository lacks such entrypoints does the skill degrade to inline fallback, and even then it requires that incompleteness to be reported explicitly.

Make is the default, not a requirement. If a repository already uses `Taskfile.yml`, `mage`, or a committed script, the skill delegates to that and treats it as full parity, because following the repository is better than importing a Makefile it does not have.

The targets that jobs call also keep the names that related skills use. `go-makefile-writer` generates `make ci`, `make vuln`, and `make fuzz`, and `make test-api-integration` is the name that both `go-makefile-writer` and `api-integration-test` use. The integration job once called a target that neither of those skills provided, so the regression suite now checks these names.

### 4.5 Degraded Output Gate

When a repository lacks a Makefile, repo task runner, stable script entrypoints, or complete local execution paths, `go-ci-workflow` explicitly requires:

- not pretending full parity exists,
- producing a scaffold or inline fallback,
- listing missing targets, scripts, and recommended follow-up work.

Parity is graded in three levels. At full parity, every job maps to an entrypoint the repository already has. At partial parity, some jobs need inline steps. At the scaffold level, the repository has no stable entrypoints, and the workflow can only be partially trusted until the follow-up work is done.

This is a very important design choice because many CI generation approaches fail not by being incomplete, but by **packaging temporary executability as if it were structurally complete**. Scenario 3 in the evaluation is the clearest example: with-skill marks `inline fallback` and `Local parity: PARTIAL`, while without-skill writes a normal-looking workflow without telling the reader that no repo-native entrypoint exists.

That scenario also shows the largest gap in the evaluation: 8 of 8 assertions passed with the skill, against 0.5 of 8 without it. Three of the eight measure degradation itself; the others cover shape detection, the report, and general practices such as version pinning.

### 4.6 The Trigger Rules Emphasize Cost and Trust Boundaries

`go-ci-workflow` does not assume every job should run on every PR. It distinguishes between:

- `pull_request`: core gate, low-risk verification, no secret-dependent jobs from forks,
- `push` to protected branches: broader verification,
- `schedule`: expensive or comprehensive sweeps,
- `workflow_call`: only when there is real reuse value.

This reflects a mature principle: **trigger strategy is where cost modeling and trust modeling intersect.**

If the PR gate is too heavy, feedback slows down. If a secret-dependent job runs on a fork PR, it normally fails on an empty secret, and in a private repository that sends secrets to forks it would expose them (see 4.7). Trigger design is therefore not merely syntax work; it is cost and trust-boundary design.

Two jobs show how the principle is applied. `govulncheck` runs on push and on the schedule but not on PRs, because it downloads the vulnerability database and a newly published advisory would turn unrelated PRs red. Fuzzing runs only on the schedule: `make ci` already replays the seed corpus on every PR, and the search for new inputs needs its own time budget for each target.

### 4.7 The Security and Permissions Gate Is More Than "Add `contents: read`"

The skill does not reduce security to "put a permissions line in the file." It first requires determining:

- which event triggers the workflow,
- whether fork PRs can reach secrets,
- what the minimum permissions are,
- whether reusable workflows or self-hosted runners change the trust boundary.

This is important because the risk in GitHub Actions does not come only from what the job runs. It also comes from **who triggers it, inside which boundary, and with access to which secrets or write scopes**.

That is why the skill still emphasizes `permissions: contents: read` even in simple scenarios, yet asks for advanced-pattern references in more complex ones. The goal is not merely to be "a bit safer"; it is to make the workflow's trust boundary explicit during design.

The guard on secret-dependent jobs is a good example. By default, GitHub gives no Actions secrets to a `pull_request` run from a fork or to a run that Dependabot triggers, so a job that needs a secret fails there with a confusing error, such as a 401 from an API. The skill's guard therefore has three parts:

- skip runs that Dependabot triggers,
- keep every event other than `pull_request`,
- on a pull request, require the branch to come from the same repository.

None of the three can be dropped. The same-repository check alone, for example, is false on `push` and `schedule`, so the job would silently stop running on `main`, and nothing would turn red, because a skipped job does not fail a required check. If a private repository has opted in to sending secrets to fork pull requests, this guard is the actual access control. The real exposure is `pull_request_target`, which runs with full secrets and a writable token and must never check out the pull request's code.

Two more rules protect the same boundary. Every checkout sets `persist-credentials: false` unless the job pushes, because `actions/checkout` otherwise leaves the job's token on the runner's disk, where a third-party tool or a downloaded installer can read it. A self-hosted runner must almost never serve a public repository, because any user can open a pull request and run code on that machine.

### 4.8 Go Setup and Tool Pinning Are Unified Rules

`go-ci-workflow` uses the following default rules for Go and tool versions:

- using `go-version-file: go.mod` by default,
- avoiding a hardcoded Go version unless a library genuinely needs an explicit compatibility matrix,
- pinning exact versions for `go install` tools, and installing golangci-lint with its binary installer, fetched from the same tag as the binary, because upstream does not support source builds,
- calling `make install-tools` when the repository has it, because a second copy of a version in the workflow drifts from the first, and calling it in every job whose target needs one of the tools, because jobs do not share a runner,
- pinning third-party actions by major tag, or by full commit SHA in high-security repositories,
- setting `cache-dependency-path` when `go.mod` is not at the repository root, because `setup-go` looks for it only there and the step fails otherwise.

This solves two very real problems:

- the repository upgrades Go but CI stays behind, or CI jumps ahead on its own,
- CI and local tool versions diverge, so lint, vulncheck, or codegen results drift.

From a maintenance perspective, both the Go version and tool versions should have a clear source of truth whenever possible. CI should not invent an arbitrary second version policy when the repository already defines one.

The rule also covers the Makefile. When CI calls `make install-tools`, that recipe is what CI runs, so an installer fetched from `HEAD` or a tool installed at `@latest` undoes every pin in the workflow. The golden Makefiles in `go-makefile-writer` once had this problem. The discovery script therefore reports such installers as `install-risk` rows, and the skill requires them to be fixed in the Makefile and listed in the report, instead of adding a second, pinned install step to the workflow.

The version numbers in the skill's own examples are only a starting point. Tables in `workflow-quality-guide.md` record the Go, tool, and action versions and when each was last checked, and tests keep the examples equal to those tables. Tests cannot notice a newer upstream release, however, so the skill must look up the current versions before it writes a workflow.

### 4.9 The Job Architecture Rules Split the Core Gate from Slow Jobs

The skill explicitly requires:

- keeping the core gate fast,
- separating slow, environment-sensitive, or expensive jobs,
- using `needs:` only when ordering truly matters,
- setting timeouts on every job,
- using concurrency to cancel redundant PR runs, but not runs on protected branches, so that every merged commit gets a completed run.

This is highly operational. Many CI anti-patterns are not about missing tools; they are about wrong job granularity:

- one oversized job makes failures harder to localize,
- slow jobs block fast feedback,
- expensive jobs run on every PR without justification.

Making job-architecture rules explicit means bringing feedback speed, cost control, and debuggability into workflow design at the same time.

The core gate itself is `make ci`. As `go-makefile-writer` defines it, that means `fmt-check`, `vet`, `lint`, and `cover-check`, plus `generate-check` when the repository generates code; the test suite runs once, inside `cover-check`. `make ci` does not build release binaries. Those builds, like image builds, integration tests, e2e, vulnerability scans, and fuzzing, are separate jobs.

Tests behind a build tag need a rule of their own. Many Go repositories keep integration and e2e tests next to the package, behind a line such as `//go:build integration`, and `go test`, `go vet`, and golangci-lint all skip such files unless the tag is passed. The skill therefore requires that one job runs the tagged tests and that the core gate at least compiles them. Without the second requirement, a refactor that breaks a tagged test is merged green, and the failure appears only when its own job runs, often at night. A tag that appears only in negated form, such as `!integration`, needs neither, because those files already run without it.

In a repository that uses Make, the `vet` and `lint` targets pass the tags. `go-makefile-writer` writes them that way when the repository has tagged test files, and lists the tags once, in `TEST_TAGS`. If the two targets of an existing Makefile do not pass the tags, the skill reports a missing local entrypoint instead of adding a second, inline copy of the commands to the workflow.

### 4.10 References Are Loaded Selectively by Scenario

The references in `go-ci-workflow` are clearly layered. Under the current `SKILL.md` contract:

- `workflow-quality-guide.md` and `golden-examples.md` serve as the foundational references,
- `repository-shapes.md` is loaded only for monorepos or multi-module repos,
- `github-actions-advanced-patterns.md` is loaded only for complex trust-boundary or advanced workflow behavior,
- `fallback-and-scaffolding.md` is loaded only when local entrypoints are missing,
- monorepo, service-container, and PR-review scenarios also have separate assets.

This shows that the skill cares about context-cost discipline. A standard repository should not pay for the full monorepo, service-container, and self-hosted-runner playbook unless the scenario actually requires it. This "core rules always on, heavy details on demand" structure is a key part of production-grade skill design.

The benefit is limited, though, because the files that are always loaded are themselves large. The March 2026 evaluation already named the size of the references as the main risk, and these files have grown since then. `scripts/tests/COVERAGE.md` records a possible improvement, which is to move the optional job templates into a file that is loaded on demand. This has not been done; it would mean rewiring the cross-references and the tests that depend on the current section numbers.

### 4.11 Honest-Reporting Output Contract

The Output Contract requires:

- changed files,
- repository shape classification,
- execution path per job, including which job compiles and which job runs the build-tagged tests,
- trigger configuration,
- permissions and secret assumptions,
- tool versions used,
- missing targets or entrypoints,
- validation performed,
- follow-up work when parity is incomplete.

The value here is that workflow changes become more than YAML diffs. They become explicit records of design premises, runtime entrypoints, and known gaps. That matters for:

- team review,
- later maintenance,
- diagnosing why CI behavior differs from local behavior.

The evaluation shows this as well: in the two scenarios with a Makefile, the base model passed 80% and 92% of the assertions, but it produced no structured report in any of the three scenarios.

"Validation performed" has a gate of its own, the Execution Integrity Gate: the skill must never claim a validation that did not run. If it did not run, the report says `Not run in this environment`, gives the reason, and lists the exact commands to run next. Some validation commands may need the user's approval before they can run. The skill pre-approves only its own discovery script and `go version`; `actionlint`, `yq`, `make`, and `go test` run under the user's permission settings, because each of them accepts an option that writes files or runs another program.

### 4.12 A Job Must Not Pass When Its Check Did Not Run

Several rules in the references exist for the same reason: in GitHub Actions, a run can be green although nothing was checked. Each rule addresses one concrete way this happens:

- **A command hides the failure.** On a file that does not parse, `gofmt -l` prints nothing to stdout and exits 2, so the common `test -z "$(gofmt -l .)"` passes broken code. `curl … | sh` exits 0 even when the download fails, because the pipeline reports only the status of `sh`. The fallback example therefore branches on the exit status of `gofmt`, and it downloads the installer to a file before running it.
- **The job is skipped.** A skipped job does not turn a required check red. A secret guard that is false on `push` and `schedule` therefore stops the job on `main` without anyone noticing (see 4.7).
- **A path filter in a monorepo skips too much.** If the job that detects changes fails, the jobs behind it are skipped and none of them reports a failure. The skill therefore makes one job that always runs the only required check. It lists the detection job in its `needs:` and accepts only `success` and `skipped` as results.
- **No test ran.** `make test-api-integration` fails when no integration test passed, and `make fuzz` fails when it finds no target. A job whose tests were all skipped is therefore red.

### 4.13 The YAML Examples Are Tested by What They Do

The workflow YAML in the references is meant to be copied, so a defect in an example ends up in real repositories. The regression suite therefore parses every YAML block in `references/` and checks it against the rules in `SKILL.md`, such as a timeout on every job and minimal permissions.

Checking the form was not enough. Several examples passed all of these checks and were still wrong, because the defect was in what the copied block does. The suite now also checks behavior: it evaluates each secret guard for every event and for Dependabot, runs the formatting step on clean and broken files, and confirms that every step that reads the repository comes after a checkout.

The limits are recorded in `scripts/tests/COVERAGE.md`. The tests check the skill's own files, not what a model writes after reading them. They are also weak on prose: in a September 2026 audit, about 91% of the changes that reversed the meaning of a written rule went unnoticed, while almost every change to YAML structure or version pins was caught. The wording of a rule therefore still depends on human review.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, references, script behavior, and evaluation report, the skill addresses the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Repository shape is misread | Repository Shape Gate + discovery script | Detects repo type before choosing workflow architecture |
| An interrupted or partly unreadable scan looks complete | `probe-complete` and `partial-scan` rows | Shows when the evidence is incomplete |
| CI drifts from local execution | Execution Priority + Local Parity Gate | Reuses Makefile or repo-native entrypoints first |
| Missing local entrypoints are hidden | Degraded Output Gate | Makes fallback paths and parity gaps explicit |
| Too many expensive jobs run on PRs | Trigger Rules + Job Architecture Rules | Splits jobs by cost and risk |
| Permissions and secret assumptions stay vague | Security and Permissions Gate | Makes the trust boundary explicit |
| Go and tool versions diverge | Go Setup and Tooling Rules + `install-risk` rows | Keeps `go.mod`, Makefile, and CI consistent |
| Redundant runs waste resources | concurrency + timeout + intentional `needs:` | Controls cost and improves feedback speed |
| Build-tagged tests are never compiled | `build-tag` rows + the rule that the core gate compiles them | A change that breaks them fails on the PR, as long as the core gate passes the tags |
| A job passes although its check did not run | Exit-status checks + complete secret guard + one required job that always runs | A check that failed or did not run does not show up as green |
| Validation is claimed but never ran | Execution Integrity Gate | The report gives the reason and the commands to run |
| Workflow changes are hard to audit | Output Contract | Exposes shape, paths, triggers, gaps, and validation status |

## 6. Key Highlights

### 6.1 It Puts "How Does the Repository Actually Run?" Before "How Should CI Look?"

This is the most important design decision in the skill. CI is treated as a mapping of the repository's runtime model, not as an independent template.

### 6.2 Its Make-Driven Delegation Is Deliberately Strong

In the two evaluation scenarios that had a Makefile, the prompts already named its targets or the problems to fix, and the base model used most of the existing Make targets too. When it wrote the CI from scratch, however, it still built the image with an inline `docker build`, although `make docker-build` existed. `go-ci-workflow` allows inline commands only when the repository has no stable entrypoint.

### 6.3 Its Degradation Handling Is Unusually Honest

This is also where the evaluation showed the largest gap. The skill does not confuse "we can make it run inline" with "the repository has full local parity."

### 6.4 It Has Real Engineering Awareness of GitHub Actions Trust Boundaries

Permissions, fork and Dependabot PRs, secret access, the token that checkout stores, workflow triggers, reusable workflows, and self-hosted runners are all treated as first-class design concerns rather than footnotes.

### 6.5 Its Output Contract Is Built for Long-Term Maintenance

Workflow changes are easy to forget once only the YAML diff remains. Structured output fills in the missing rationale layer.

### 6.6 The Current Version Is Closer to a CI Design Methodology Than to a YAML Writer

The evaluation supports only part of this view. It was made in March 2026 on the version of that time, with three scenarios: 35 of 35 assertions passed with the skill and 23.5 of 35 without it. The largest gaps were in degradation handling, local-equivalence markers, and the Output Contract. Make-driven delegation differed much less, because the prompts for the two scenarios with a Makefile already contained much of the needed information. Monorepo and security scenarios were not tested. For everything added since then, such as the handling of build tags, the current secret guard, and the `install-risk` check, the effect on a model's output has not been measured.

A script for this measurement now exists: `scripts/run_live_eval.sh` runs the golden scenarios with and without the skill and scores repository shape, execution path, Output Contract, and validation wording separately. Its grader has been checked offline, but no comparison has been recorded yet. The view that the current version is not just "better at writing YAML" but provides a fuller Go CI design methodology therefore rests on its references, discovery script, and tests, not on a measurement.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Creating GitHub Actions CI for a new Go repository | Yes | This is the core use case |
| Refactoring a weak existing CI workflow | Yes | It systematically detects anti-patterns and local-drift issues |
| A Makefile-driven Go service | Very suitable | This is one of its strongest fits |
| A Go repo that uses Taskfile, mage, or committed scripts instead of Make | Yes | Those entrypoints count as full parity |
| A Go repo without a Makefile or task runner | Yes | But it will enter an honest degraded path |
| A monorepo or multi-module Go repository | Yes | It needs the extra repository-shape references |
| A non-GitHub CI system | No | That is outside the skill's scope |
| A release or deployment pipeline | Not by default | Unless the user explicitly asks for that |

## 8. Conclusion

The real strength of `go-ci-workflow` is not that it knows GitHub Actions syntax. It is that it systematizes the engineering judgments most often skipped in Go CI design: identify repository shape first, confirm local entrypoints and trust boundaries, then choose job architecture, trigger layering, tool-version sources, and degraded paths, make sure that no job passes without its check, and finally record the full design premise and known gaps in a structured report.

From a design perspective, the skill embodies a clear principle: **good CI is not what merely looks standardized; good CI matches how the repository actually runs, and when full parity is not possible, it says so explicitly.** That is why it is especially well suited to workflow design and refactoring in Go repositories.

## 9. Document Maintenance

This document should be updated when:

- the Execution Priority, Mandatory Gates, Trigger Rules, Go Setup and Tooling Rules, Output Contract, or Job Architecture Rules in `skills/go-ci-workflow/SKILL.md` change,
- key rules in `skills/go-ci-workflow/references/workflow-quality-guide.md`, `golden-examples.md`, `repository-shapes.md`, `github-actions-advanced-patterns.md`, or `fallback-and-scaffolding.md` change,
- the output fields, completion rows, classification logic, or tool-detection logic in `skills/go-ci-workflow/scripts/discover_ci_needs.sh` change,
- key supporting conclusions in `evaluate/go-ci-workflow-skill-eval-report.md` change, or the first live comparison made with `skills/go-ci-workflow/scripts/run_live_eval.sh` is recorded,
- the skill is substantially refactored around local parity, fallback behavior, or advanced GitHub Actions safety strategy.

Review quarterly; review immediately if the gates, fallback logic, or discovery script of `go-ci-workflow` changes substantially.

## 10. Further Reading

- `skills/go-ci-workflow/SKILL.md`
- `skills/go-ci-workflow/references/workflow-quality-guide.md`
- `skills/go-ci-workflow/references/golden-examples.md`
- `skills/go-ci-workflow/references/golden-example-monorepo.md`
- `skills/go-ci-workflow/references/golden-example-service-containers.md`
- `skills/go-ci-workflow/references/repository-shapes.md`
- `skills/go-ci-workflow/references/github-actions-advanced-patterns.md`
- `skills/go-ci-workflow/references/fallback-and-scaffolding.md`
- `skills/go-ci-workflow/references/pr-checklist.md`
- `skills/go-ci-workflow/scripts/discover_ci_needs.sh`
- `skills/go-ci-workflow/scripts/run_live_eval.sh`
- `skills/go-ci-workflow/scripts/tests/COVERAGE.md`
- `evaluate/go-ci-workflow-skill-eval-report.md`
