---
name: go-ci-workflow
description: Use when creating or refactoring GitHub Actions CI workflows for Go repositories. Covers repository-shape detection, Make-driven delegation with formal fallbacks, Go setup, caching, tool pinning, permissions, reusable workflows, and quality gate design.
allowed-tools: Read, Write, Edit, Grep, Glob, Bash(bash ${CLAUDE_SKILL_DIR}/scripts/discover_ci_needs.sh*), Bash(go version*)
---

# Go CI Workflow Writer

Design GitHub Actions CI workflows for Go repositories that are fast, honest, and aligned with how the repository actually runs locally.

## Use This Skill For

- creating or refactoring `.github/workflows/*.yml` for Go repositories
- reviewing CI workflow PRs for job design, triggers, and safety
- mapping repository structure to CI jobs
- aligning GitHub Actions with Makefile targets or other local task entrypoints
- improving CI job separation, caching, tool pinning, and gate design

Do not use this skill for:

- release or deploy pipelines unless the request explicitly includes them
- non-GitHub CI systems
- pretending a repository has local parity when it does not

## Execution Priority

Use the strongest repo-native execution path available:

1. Prefer Makefile targets such as `ci`, `ci-e2e`, `test-api-integration`, `docker-build`.
2. Fall back to other committed task runners or scripts when Makefile targets do not exist:
   - `Taskfile.yml`
   - `mage`
   - `scripts/*.sh`
   - repo-specific wrapper commands
3. Use controlled inline workflow commands only when the repository has no stable task entrypoint.

When falling back, say so explicitly and recommend the missing local entrypoint needed for parity.

## Load References Selectively

Always load:
- `references/workflow-quality-guide.md` — baseline job templates and patterns.
- `references/golden-examples.md` — annotated workflow YAML for standard service and no-Makefile fallback.

Load on condition:
- `references/repository-shapes.md` — **only when** multiple `go.mod` files detected, or repo has multi-app directories.
- `references/github-actions-advanced-patterns.md` — **only when** request involves `permissions` escalation, fork PR security, reusable workflows, service containers, or self-hosted runners.
- `references/fallback-and-scaffolding.md` — **only when** Makefile targets or repo-native entrypoints are incomplete or missing.
- `references/golden-example-monorepo.md` — **only when** repository shape is monorepo.
- `references/golden-example-service-containers.md` — **only when** integration tests require database or cache service containers.
- `references/pr-checklist.md` — **only when** reviewing an existing workflow PR.

## Operating Model

1. Inspect repository shape and task entrypoints.
2. Decide the honest workflow architecture.
3. Compose workflow YAML with repo-appropriate jobs and safety defaults.
4. Validate syntax, references, and trigger semantics.
5. Report assumptions, fallbacks, and unresolved gaps explicitly.

## Mandatory Gates

### 1) Repository Shape Gate

Before composing a workflow, classify the repository:

- single-module application
- single-module library
- multi-module repository
- monorepo with multiple apps/packages
- Docker-heavy repository
- reusable-workflow candidate

Inspect:

- `go.mod` and nested `go.mod` files
- root and nested `Makefile` / `Taskfile.yml` / `mage` / scripts
- existing `.github/workflows/*.yml`
- Dockerfiles and major app directories
- test layout for unit, integration, and e2e — including build-tagged test files
  (`//go:build integration`), which the probe reports as `build-tag:<tag>` rows

Run `bash ${CLAUDE_SKILL_DIR}/scripts/discover_ci_needs.sh <repo-root>` first, then
confirm by manual inspection. The script is a probe, not a classifier — read the
LIMITS block at its top. It lists every explicit Make target (so `install-tools`,
`test`, `lint` and `build` are visible, not just CI lane names), and reports `install-risk` rows for Makefile installers that fetch a moving reference. It prunes `vendor/`, `node_modules/`, `testdata/`, and
`third_party/`, and finds Dockerfiles only 4 levels below the root; anything
outside that it will miss or over-report.

### 2) Local Parity Gate

Do not claim local parity unless each workflow job maps to a real local entrypoint.

For each job, classify the execution path:

- `make target`
- `repo task`
- `inline fallback`

If a target or entrypoint is missing:

- mark it explicitly
- choose either honest scaffolding or a controlled inline fallback
- recommend the repo-native target that should exist later

### 3) Security and Permissions Gate

Before adding secrets, write permissions, or publish-like jobs, determine:

- whether the workflow runs on `pull_request`, `push`, `workflow_call`, or `schedule`
- whether fork PRs can reach secrets
- the minimum required `permissions`
- whether reusable workflows or self-hosted runners change the trust boundary

Read `references/github-actions-advanced-patterns.md` whenever security or advanced workflow behavior is involved.

### 4) Execution Integrity Gate

Never claim validation happened unless it actually ran.

If syntax or contract validation was not run, output:

- `Not run in this environment`
- reason
- exact commands to run next

If validation did run, report:

- command used
- pass/fail result
- what was or was not verified

### 5) Degraded Output Gate

If the repository lacks sufficient structure for a high-confidence workflow:

- do not fabricate complete parity
- produce a scaffold that is explicit about fallback paths
- list missing targets, missing scripts, and recommended follow-up changes

Use `references/fallback-and-scaffolding.md`.

## Job Architecture Rules

- Keep a fast core gate separate from slow or environment-sensitive jobs.
- Default core gate — what `make ci` runs in a Makefile from `$go-makefile-writer`:
  - formatting check, vet and lint
  - tests
  - coverage threshold when the repository uses one
- The core gate has no build step: vet already fails on a package that does not compile.
  Release binaries and images get their own jobs.
- Split optional jobs when present:
  - Docker build verification
  - integration tests
  - e2e
  - vulnerability scanning
  - extra static analysis
- Set `timeout-minutes` on every job: 15 core gate, 10 docker build, 20 integration, 30 e2e. The table in `references/github-actions-advanced-patterns.md` §8 is the source of truth for these numbers.
- Build-tagged tests (`build-tag:<tag>` rows): a job must run them, and the core gate
  must compile them (`go vet -tags=…`, golangci-lint `--build-tags=…`), because every
  tool skips a tagged file whose tag is unset. See `workflow-quality-guide.md` §6.
- Use `needs:` only when ordering matters.
- Use `concurrency` to cancel redundant runs, but gate the cancellation on the
  event (`cancel-in-progress: ${{ github.event_name == 'pull_request' }}`) so a
  merged commit on a protected branch is never left without a completed run.

## Trigger Rules

Default trigger intent:

- `pull_request`: fast core gate, low-risk verification, no secret-dependent jobs from forks
- `push` to protected branches: broader verification
- `schedule`: expensive or comprehensive sweeps
- `workflow_call`: reusable workflow extraction when multiple repos/jobs genuinely share behavior

Do not force all expensive jobs onto every PR unless the repository risk profile requires it.

## Go Setup and Tooling Rules

- Use `go-version-file: go.mod` — never hardcode Go version. The one exception is a library's Go-version matrix (`workflow-quality-guide.md` §13), whose majors come from that section's table.
- Pin `go install` tool versions exactly, never `@latest`. The pinned versions
  live in `references/workflow-quality-guide.md` §11 — that table is the single
  source of truth, and like §16 for actions it must be re-verified at generation
  time rather than trusted.
- When the repo has `make install-tools`, CI calls it rather than pinning tools a second time — two copies of a pin drift; that includes govulncheck. Every job whose target calls a tool (`make ci`, `make lint`, `make vuln`) runs it first, because jobs do not share a runner. Install golangci-lint with its binary installer fetched from the same tag as the binary, never `HEAD` and never `go install` (upstream does not support source builds). See §11.
- That rule holds inside the Makefile too: CI runs whatever `install-tools` downloads. Every `install-risk` row from the probe (a `HEAD`/`master`/`main` installer URL, `releases/latest`, `@latest`) is a finding — fix it in the Makefile with `$go-makefile-writer` and report it, rather than adding a second, pinned install step to the workflow.
- Pin third-party actions and **re-verify the latest major at generation time** — do not trust an embedded version number. Standard repos pin the major tag (`actions/checkout@v7`); high-security repos pin a full commit SHA with a `# vX.Y.Z` comment and let Dependabot/Renovate bump it. See `references/workflow-quality-guide.md` §16.
- When `go.mod` is not at the repo root (sub-directory module, matrix over modules, `go.work` workspace), set `cache-dependency-path` on `setup-go` — with `cache: true` and no such path the step **fails**, because it looks for `go.mod` in the repository root only and does not honour `working-directory`. See `references/workflow-quality-guide.md` §3. Treat a `go.work` repo as one workspace, not as independent modules.

## Advanced GitHub Actions Rules

Use `references/github-actions-advanced-patterns.md` when needed.

At minimum:

- set minimal `permissions` (prefer job-level over workflow-level for escalations)
- set `persist-credentials: false` on every `actions/checkout` unless the job pushes (§16)
- guard secret-dependent jobs with actor, event and repo checks — fork PRs and Dependabot-triggered
  runs both get no Actions secrets (`workflow-quality-guide.md` §12)
- use matrices only when they add clear value
- prefer reusable workflows only when duplication is real and inputs/secrets are manageable
- prefer composite actions over reusable workflows for step-level sharing within one repo
- use service containers for integration tests that need databases or caches
- use path filters for monorepo selective job triggering
- distinguish GitHub-hosted vs self-hosted runner assumptions

## Validation Checklist

Validate as much as the environment allows:

- YAML shape reviewed
- every referenced target or script exists
- trigger logic matches intended cost and trust model
- secret-dependent jobs are not exposed to unsafe events
- tool versions are pinned
- cache and concurrency are configured intentionally

Only the discovery probe and `go version` are pre-approved. `actionlint`, `yq`, `make`
and `go test` run under the user's permission settings, because each admits a flag
that writes files or runs a program (`yq eval -i`, `actionlint -shellcheck=`, any
`make` target). If available, run:

```bash
actionlint
yq eval . .github/workflows/ci.yml
bash ${CLAUDE_SKILL_DIR}/scripts/discover_ci_needs.sh .
```

## Output Contract

When generating or refactoring a workflow, always return:

- changed files
- repository shape classification
- job list and execution path for each job (`make target`, `repo task`, or `inline fallback`), including which job compiles and which runs each build-tagged test set
- trigger configuration
- permissions and secret assumptions
- tool versions used
- missing targets or missing local entrypoints
- validation performed
- recommended follow-up work when parity is incomplete

## Resources

- Use `scripts/discover_ci_needs.sh` to inspect repository shape and CI needs.
- See "Load References Selectively" above for when to load each reference file.
- Cross-reference `$go-makefile-writer` when Makefile targets should be added or repaired.

## Skill Maintenance

Run regression before publishing changes:

```bash
scripts/run_regression.sh
```
