# Go CI Workflow Quality Guide

## Table of Contents

1. [Job Set](#1-job-set)
2. [Trigger Strategy](#2-trigger-strategy)
3. [Go Setup Pattern](#3-go-setup-pattern)
4. [Core Gate Job](#4-core-gate-job)
5. [Docker Build Job](#5-docker-build-job)
6. [Integration Test Job](#6-integration-test-job)
7. [E2E Test Job](#7-e2e-test-job)
8. [Vulnerability Scanning Job](#8-vulnerability-scanning-job)
9. [Static Analysis Extras](#9-static-analysis-extras)
10. [Caching Strategy](#10-caching-strategy)
11. [Tool Installation](#11-tool-installation)
12. [Secret Management](#12-secret-management)
13. [Matrix Strategy](#13-matrix-strategy)
14. [Robustness and Anti-Pattern Rules](#14-robustness-and-anti-pattern-rules)
15. [Validation Checklist](#15-validation-checklist)
16. [Action Version & Supply-Chain Pinning](#16-action-version--supply-chain-pinning)

## 1. Job Set

Recommended baseline:
- `ci` — core gate: `make ci` = fmt-check + vet + lint + cover-check (+ generate-check with codegen); cover-check runs the `-race` suite once
- `docker-build` — container image verification (when Dockerfile present)

Optional high-value additions:
- `api-integration` — API/service integration tests
- `e2e` — end-to-end journey tests (conditional: push/schedule)
- `govulncheck` — dependency vulnerability scanning via `make vuln` (not part of `make ci`: it needs network)
- `fuzz` — scheduled fuzzing of every `Fuzz*` target via `make fuzz` (schedule only; seed corpora already run in `make ci`)
- `fieldalignment` — struct field alignment check
- `release` — automated release (tags only)

When the repository is a monorepo or multi-module repo, adapt the job set rather than forcing a single root job. See `repository-shapes.md`.

## 2. Trigger Strategy

```yaml
on:
  push:
    branches: [main]
  pull_request:
  schedule:
    - cron: '0 3 * * *'  # Nightly at 03:00 UTC
```

Guidelines:
- `push` to main: run all jobs.
- `pull_request`: run core gate + docker-build. Skip expensive jobs (e2e) unless critical.
- `schedule`: nightly comprehensive sweep (govulncheck, e2e, fuzz, full suite).
- Tag-based triggers (`on: push: tags: ['v*']`) for release jobs only.

Add concurrency control to cancel redundant PR runs:

```yaml
concurrency:
  # per-PR group (by number: head_ref is a bare branch name, so two forks'
  # `patch-1` would share it); per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

For secret-dependent jobs, also consider event trust boundaries and `permissions`. See `github-actions-advanced-patterns.md`.

## 3. Go Setup Pattern

Always use `go-version-file` to read Go version from `go.mod`:

```yaml
- name: Set up Go
  uses: actions/setup-go@v7
  with:
    go-version-file: go.mod
    cache: true
```

Never hardcode Go version in the workflow. The `go.mod` file is the single source of truth.
For multi-module repositories, be explicit about which `go.mod` governs each job.

**Cache key correctness — `cache-dependency-path`.** *Behaviour verified against `actions/setup-go@v7.0.0` source on 2026-09-17; re-checked 2026-12-08 against `v7.1.0`, which changes no cache code. Like the version tables in §11 and §16, re-verify before relying on it — this default changed in v6.3.0.*

With `cache: true` and no `cache-dependency-path`, `setup-go` hashes **`go.mod`** — not `go.sum` — and finds it with a **non-recursive listing of `GITHUB_WORKSPACE`**, i.e. the repository root only. A step-level or job-level `working-directory` does not move where it looks. Two consequences:

- **No `go.mod` at the repo root and the step fails outright**, it does not silently miss: `Dependencies file is not found in <workspace>. Supported file pattern: go.mod`. Sub-directory modules, matrices over modules, and `go.work` repos with no root module all hit this.
- **The default key tracks `go.mod` only.** A dependency change that touches just `go.sum` produces the same key, so the newly required modules are downloaded on every run and never make it into the saved cache — a silent, permanent partial cache miss.

Set `cache-dependency-path` whenever the module is not at the root, or whenever you want the key to track `go.sum`. Its value goes straight to `hashFiles()`, so globs and multi-line lists work; if it resolves to no file the step fails with `Some specified paths were not resolved, unable to cache dependencies.`

**Always list a file that is guaranteed to exist** — the module's `go.mod`, or `go.work` for a workspace — next to the `go.sum` files. A module with no external dependencies has **no `go.sum`**, so a path list naming only `go.sum` fails the step on exactly the small modules a matrix tends to include. The hash covers every listed file that does exist, so the key still moves when `go.sum` does.

```yaml
# Module in a subdirectory (e.g. matrix over modules)
- uses: actions/setup-go@v7
  with:
    go-version-file: ${{ matrix.module }}/go.mod
    cache: true
    cache-dependency-path: |
      ${{ matrix.module }}/go.mod
      ${{ matrix.module }}/go.sum

# go.work workspace — hash every module's go.sum so the key changes when any moves
- uses: actions/setup-go@v7
  with:
    go-version-file: go.mod
    cache: true
    cache-dependency-path: |
      go.work
      go.work.sum
      **/go.sum
```

## 4. Core Gate Job

The primary quality gate. Must be fast and comprehensive:

```yaml
ci:
  name: Format · Vet · Lint · Test
  runs-on: ubuntu-latest
  timeout-minutes: 15
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Install tools
      run: make install-tools

    - name: Run CI gate
      run: make ci COVER_MIN=80
```

Key principles:
- Install tools through the repository's own `make install-tools` when it has one: the Makefile then holds the only copy of every pin, and CI cannot drift from it. Pin tools in the workflow only when there is no such entrypoint (§11).
- Every job starts on a fresh runner. A job whose target calls a tool (`make ci`, `make lint`, `make vuln`) installs the tools first, in the same job; a job that needs no tool installs none.
- Delegate to `make ci` — fmt-check + vet + lint + cover-check (+ generate-check with codegen), go-makefile-writer's `ci` target. It runs the `-race` suite once, inside cover-check; it does not run `vuln` (network) or build release binaries — give those their own jobs.
- Pass configuration overrides (like `COVER_MIN`) as Make variables.
- If the repository does not have `make ci`, either use another committed task entrypoint or mark the job as fallback.

### Non-Make task runners (the `repo task` execution path)

Make is the default, not a requirement. When the repository already standardises
on another committed runner, delegate to **that** — mirroring the repo beats
importing a Makefile it does not have. This is the `repo task` path in the
Output Contract; classify the job as `repo task`, not `make target`.

The runner binary is a pinned tool like any other, so install it with the same
exact-version rule as §11:

```yaml
    # Taskfile.yml — go-task/task
    - name: Install task
      run: go install github.com/go-task/task/v3/cmd/task@v3.55.0
    - name: Install the tools that the gate calls
      run: task install-tools
    - name: Run CI gate
      run: task ci

    # magefile.go — magefile/mage
    - name: Install mage
      run: go install github.com/magefile/mage@v1.17.2
    - name: Install the tools that the gate calls
      run: mage installTools
    - name: Run CI gate
      run: mage ci

    # committed shell entrypoint
    - name: Install the tools that the gate calls
      run: ./scripts/install-tools.sh
    - name: Run CI gate
      run: ./scripts/ci.sh
```

The middle step stands for the repository's own install task, whatever its name.
Without one, install golangci-lint and the other tools inline (§11) and list the
missing entrypoint in the output.

Re-verify these tool versions at generation time exactly as §16 requires for
actions — they rot the same way. A committed `scripts/ci.sh` needs no runner
binary, which makes it the cheapest parity entrypoint for a repo that has neither
Make nor a task runner.

Only after none of these exist does the job become an `inline fallback` — see
`fallback-and-scaffolding.md`.

## 5. Docker Build Job

Verifies the container image builds successfully without pushing:

```yaml
docker-build:
  name: Docker Image Build
  runs-on: ubuntu-latest
  timeout-minutes: 10
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Build image
      run: make docker-build
```

For multi-app Dockerfiles with build args:

```yaml
    - name: Build web image (default APP)
      run: make docker-build

    - name: Build CLI image
      run: docker build -f Dockerfile --build-arg APP=mycli -t myapp:cli-ci .
```

## 6. Integration Test Job

For API and service-to-service integration tests:

```yaml
api-integration:
  name: API Integration
  runs-on: ubuntu-latest
  timeout-minutes: 20
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Run API integration tests
      run: make test-api-integration
```

Integration tests should be:
- Opt-in via the run gate `INTERNAL_API_INTEGRATION=1`, which the `test-api-integration` target sets itself: invoking the target is the opt-in. The target environment (`API_BASE_URL`, `TEST_TENANT_ALLOWLIST`, ...) comes from the job's `env:`.
- In a separate `tests/integration/` directory.
- Run through `make test-api-integration` — the one name go-makefile-writer and api-integration-test also use. The target fails when no Integration test passed, so a job whose tests all skipped (target env missing) is red, not green.

### Build-tagged tests

Many Go repositories keep integration and e2e tests beside their package instead, behind a
build constraint (`//go:build integration`). The probe reports each custom tag as a
`test-type  build-tag:<tag>  <first file>` row. A tagged file is invisible to `go test`,
`go vet` and golangci-lint unless the tag is passed, so two things must both hold:

1. **A job runs the tagged tests** — the Make target that does, or inline
   `go test -tags=integration ./...` in the lane that owns that environment.
2. **The core gate compiles them**, even though it does not run them. In a Make-driven
   repo the `vet` and `lint` targets do it: `$go-makefile-writer` lists the tags once, in
   `TEST_TAGS`, and passes them in both. An inline-fallback job passes them itself, after
   the step that installs golangci-lint:

   ```yaml
   - name: Vet tagged test files
     run: go vet -tags=integration,e2e ./...
   - name: Lint tagged test files
     run: golangci-lint run --build-tags=integration,e2e
   ```

   Without this, nothing compiles a tagged test until its lane runs — often nightly — so
   a refactor that breaks it is merged green. When the `vet` and `lint` targets of an
   existing Makefile do not pass the tags, list that as a missing local entrypoint
   (`$go-makefile-writer`) rather than adding a second, inline copy to the workflow.

Report the tags and which job compiles and runs each one in the output.

## 7. E2E Test Job

End-to-end tests are expensive. Run conditionally:

```yaml
e2e:
  name: E2E Journey
  runs-on: ubuntu-latest
  timeout-minutes: 30
  if: github.event_name == 'push' || github.event_name == 'schedule'
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Run E2E tests
      run: make ci-e2e
```

Key principles:
- Use `if:` condition to skip on PRs (unless explicitly needed).
- E2E tests should have their own `make ci-e2e` target.
- Consider running E2E only on nightly schedule for maximum efficiency.
- For fork PRs, keep secret-dependent e2e off by default.

### Scheduled Fuzz Job

`make ci` already replays every `Fuzz*` target's seed corpus — `go test` runs seeds as
ordinary tests. What a PR run never does is *search*. That belongs on the schedule:

```yaml
fuzz:
  name: Scheduled Fuzz
  runs-on: ubuntu-latest
  timeout-minutes: 30
  if: github.event_name == 'schedule'
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Fuzz every target
      run: make fuzz FUZZTIME=60s

    - name: Upload crashers
      if: failure()
      uses: actions/upload-artifact@v7
      with:
        name: fuzz-crashers
        path: '**/testdata/fuzz/**'
```

Key principles:
- Delegate to `make fuzz` (go-makefile-writer): `-fuzz` accepts one target per
  invocation, so the target lists the `Fuzz*` targets and fuzzes them one at a time,
  and it fails on an empty list rather than reporting zero targets as success.
- Budget the job: `FUZZTIME` × number of targets must fit inside `timeout-minutes`.
- Upload the crashers. Go writes each failing input to `testdata/fuzz/<Target>/`;
  committed, it becomes a seed that every later `make ci` replays.
- A PR-time fuzz lane (short, non-blocking) is the fuzzing-test skill's call; see its
  CI strategy reference.

## 8. Vulnerability Scanning Job

```yaml
govulncheck:
  name: Dependency Vulnerability Check
  # Push and nightly only (§2): it downloads the vulnerability database, and a
  # new advisory would otherwise turn unrelated PRs red.
  if: github.event_name == 'push' || github.event_name == 'schedule'
  runs-on: ubuntu-latest
  timeout-minutes: 10
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Install tools
      run: make install-tools

    - name: Run govulncheck
      run: make vuln
```

The Makefile's `GOVULNCHECK_VERSION` is the only copy of the pin: the job installs through `make install-tools` and runs `make vuln`, the same entrypoints as a local run. (This section used to pin govulncheck in the workflow as well and ask for the two pins to be kept equal — a second copy, against §11.) Without a Makefile, install it inline at the version in the §11 table. `vuln` is deliberately not part of `make ci`, because govulncheck downloads the vulnerability database; the `if:` above runs it on push and on the nightly schedule, matching `golden-examples.md` §1.

## 9. Static Analysis Extras

Optional jobs for additional quality checks:

```yaml
fieldalignment:
  name: Struct Field Alignment Check
  runs-on: ubuntu-latest
  timeout-minutes: 10
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - name: Set up Go
      uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true

    - name: Install fieldalignment
      run: go install golang.org/x/tools/go/analysis/passes/fieldalignment/cmd/fieldalignment@v0.53.0

    - name: Run fieldalignment
      run: $(go env GOPATH)/bin/fieldalignment ./...
```

**Report, never `-fix`, on serialization structs.** A failing fieldalignment gate
invites `fieldalignment -fix ./...`, which reorders struct fields — and for a
struct that is marshalled to JSON or generated from Proto, field order is part of
the wire output (`encoding/json` emits fields in declaration order). Consumers
that prefix-match a body, sign it, or compare golden files break silently.
Exclude API/serialization packages from the gate, or make the job informational
(`continue-on-error: true`), before adding it.

Other useful extras:
- `gosec` standalone (if not covered by golangci-lint)
- `nilaway` for nil-safety analysis
- `deadcode` for unused code detection

## 10. Caching Strategy

`actions/setup-go@v7` caches the module cache and the build cache when `cache: true` is set. Leave `GOCACHE` and `GOMODCACHE` alone in CI.

**Never override them on a step.** setup-go decides *which directories* to save by running `go env GOMODCACHE` and `go env GOCACHE` during its own step, and saves exactly those afterwards. A `GOCACHE` set later on a `run:` step sends every build to a directory that is never saved — CI gets slower with no error anywhere. If a custom location is genuinely required, set it in the **job-level** `env:` so setup-go sees the same value:

```yaml
jobs:
  ci:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    env:
      GOCACHE: /tmp/gocache   # job level: setup-go resolves and saves this path
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-go@v7
        with:
          go-version-file: go.mod
          cache: true
      - run: make install-tools
      - run: make ci
```

setup-go does not cache golangci-lint's own analysis cache (`GOLANGCI_LINT_CACHE`); add an explicit `actions/cache` step for it only if lint time shows it matters.

## 11. Tool Installation

Pin exact versions, in **one** place. When the repository has `make install-tools`, CI calls it and the Makefile is the only copy of every pin. A workflow that pins the same tool a second time drifts from the Makefile the first time someone bumps only one of them.

When there is no such entrypoint, pin in the workflow. **golangci-lint is the exception to `go install`:** its install docs state a source build "isn't guaranteed to work", so install the released binary through its installer — downloaded to a file, not piped, because under the default `bash -e` a failed `curl | sh` still exits 0:

```yaml
# CI workflow — only when the repo has no install-tools target
- name: Install golangci-lint
  run: |
    curl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/v2.15.0/install.sh -o "$RUNNER_TEMP/golangci-lint-install.sh"
    sh "$RUNNER_TEMP/golangci-lint-install.sh" -b "$(go env GOPATH)/bin" v2.15.0
```

```make
# Makefile — the single source of truth when it exists
GOLANGCI_LINT_VERSION ?= v2.15.0
```

### Pinned tool versions used throughout this skill (single source of truth)

Same contract as §16 for actions: every `go install` in every example — and every
golangci-lint installer call, which takes the version as its last argument — must
use the version in this table, and `TestToolVersionCurrency` fails if they drift.
The golangci-lint row's path identifies the tool; it is not installed from it.

| Tool | Install path | Pinned | Latest verified |
|------|--------------|--------|-----------------|
| golangci-lint | `github.com/golangci/golangci-lint/v2/cmd/golangci-lint` | `v2.15.0` | 2026-12-08 |
| govulncheck | `golang.org/x/vuln/cmd/govulncheck` | `v1.10.0` | 2026-12-08 |
| fieldalignment | `golang.org/x/tools/go/analysis/passes/fieldalignment/cmd/fieldalignment` | `v0.53.0` | 2026-12-08 |
| task | `github.com/go-task/task/v3/cmd/task` | `v3.55.0` | 2026-12-08 |
| mage | `github.com/magefile/mage` | `v1.17.2` | 2026-12-08 |

Rules:
- Every `go install` in CI must use an exact version tag — never `@latest`.
- When the Makefile has `install-tools`, CI calls it instead of pinning a second copy.
- Prefer `go install` for Go tools that ship no installer (govulncheck, task, mage). golangci-lint does ship one and does not support source builds — use it.
- Never `curl … | sh`: download to a file first, so a failed download fails the step.
- Fetch the installer from the **same tag as the binary** (`…/golangci-lint/v2.15.0/install.sh`),
  never `HEAD`, `master` or `main`. Pinning the version argument while running whatever
  `HEAD/install.sh` is today pins the binary and leaves the script that downloads it mutable.
- **The rule covers the Makefile too.** When CI calls `make install-tools`, the
  Makefile's recipe *is* what CI runs, so a `HEAD/install.sh` or an unpinned `@latest`
  install there defeats every pin in the workflow. The discovery probe reports such lines as
  `install-risk` rows. Fix them in the Makefile (`…/golangci-lint/$(GOLANGCI_LINT_VERSION)/install.sh`,
  via `$go-makefile-writer`) and list the change in the output; do not paper over it
  with a second, correctly pinned install step in the workflow.
- Three of the pinned releases declare `go 1.26` or later in their `go.mod`
  (govulncheck `v1.10.0` and fieldalignment's x/tools `v0.53.0`: `go 1.26.0`; task
  `v3.55.0`: `go 1.26.8`), so `go install` needs a Go 1.26+ toolchain, or
  `GOTOOLCHAIN=auto` to download one. On an older toolchain pin an earlier release
  rather than the table's. (Read from each tag's `go.mod` on 2026-12-08.)
- **Re-verify before generating**, exactly as §16 requires for actions — these
  rot on the same clock. The table records when it was last checked, not a
  guarantee that it is still current. `git ls-remote` needs no login or token:
  ```bash
  # Highest vX.Y.Z release tag of a GitHub repository. The exact-match grep drops
  # pre-releases and sub-module tags (x/tools also carries gopls/vX.Y.Z).
  latest_tag() {
    git ls-remote --tags --refs "https://github.com/$1.git" \
      | sed 's|.*refs/tags/||' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1
  }
  latest_tag golangci/golangci-lint   # golangci-lint
  latest_tag golang/vuln              # govulncheck
  latest_tag golang/tools             # fieldalignment
  latest_tag go-task/task             # task
  latest_tag magefile/mage            # mage
  ```
  With an authenticated `gh`, `gh api repos/golangci/golangci-lint/releases/latest --jq .tag_name`
  gives the same answer. If the real latest is higher, prefer it and update the
  table and every example together.

## 12. Secret Management

For jobs that need secrets (deploy, push, API keys):

```yaml
- name: Run integration tests
  run: make test-api-integration
  env:
    API_TOKEN: ${{ secrets.API_TOKEN }}
```

**The rule GitHub enforces by default, stated plainly:** a `pull_request` run from a **fork** receives **no secrets at all** and a **read-only `GITHUB_TOKEN`**, and cannot write to the base branch's cache scope. A `pull_request` run from a **branch in the same repository** receives secrets normally — **unless Dependabot triggered it**.

Two exceptions decide what the guard must look like:

- **Dependabot runs are treated like fork runs.** Its branches live in the same repository, so the same-repo check passes, but a run that Dependabot triggers (`pull_request`, `push` and a few other events) gets a read-only token and **only Dependabot secrets** — Actions secrets are empty. The restriction survives a re-run by a human. This skill's §16 recommends Dependabot, so every repository that follows it has these runs.
- **A private or internal repository can opt in to sending secrets to fork PRs** (Settings → Actions → *Fork pull request workflows*: "Send secrets … to workflows from pull requests"). With that on, the platform no longer withholds them, and the `if:` is the only thing keeping fork-authored code away from the secret.

What an `if:` is for, then: on a default-configured repository, a fork or Dependabot run that reaches a secret-dependent step gets an **empty** secret and fails somewhere confusing (a 401 from an API, a blank registry password), so the guard skips the job cleanly. On a repository that opted in, the guard is the access control.

Rules:
- Never echo or log secrets.
- Use `${{ secrets.* }}` for all sensitive values.
- Guard secret-dependent jobs with **all three clauses** — the Dependabot
  check, the event clause and the same-repo check — so the job skips exactly
  the runs that lack the secret:
  `if: github.actor != 'dependabot[bot]' && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository)`.
  Dropping any one of them is wrong. The same-repo check alone is **false on
  `push` and `schedule`** (there is no `pull_request` in the event), so the job
  quietly stops running on `main` — and a skipped job passes a required check.
  The event check alone also skips same-repo PRs, where the secret is present.
  Without the actor check, every Dependabot PR runs the job with an empty
  secret and fails. (`github.actor` keeps the original triggering actor on a
  re-run, which is the same rule GitHub applies to the restriction.)
- If the job must run on Dependabot PRs too, store the secret a second time as
  a **Dependabot secret** (Settings → Secrets and variables → Dependabot) and
  drop the actor clause — say so in a comment next to the `if:`.
- **`pull_request_target` is the real exposure.** It runs in the *base* branch's
  context with full secrets and a writable token. Never combine it with a
  checkout of the PR head SHA: that executes fork-authored code with your
  secrets. See `github-actions-advanced-patterns.md` §2.
- Document required secrets in the workflow file as comments.

## 13. Matrix Strategy

For testing across multiple Go versions (libraries only):

### Supported Go majors (single source of truth)

Go's support policy covers the **two most recent majors** — an older major receives no security fixes, so a matrix pinned to one is testing an unsupported toolchain. Go ships a new major roughly every six months, which is faster than either the actions in §16 or the tools in §11, so this table rots first.

| Toolchain | Supported majors | Latest verified |
|-----------|------------------|-----------------|
| `go` | `1.26`, `1.27` | 2026-12-08 |

Every Go-version matrix in this skill uses these majors. When you bump this row, bump every example too — `scripts/tests/test_skill_contract.py::TestGoVersionCurrency` fails if they drift apart, and that failure is the reminder to re-verify.

**Re-verify before generating**, exactly as for §16 — do not trust the numbers above:

```bash
# Newest Go release; it and the major before it are the supported pair.
git ls-remote --tags --refs https://github.com/golang/go.git \
  | sed 's|.*refs/tags/||' | grep -E '^go1\.[0-9]+(\.[0-9]+)?$' | sort -V | tail -1
# or: curl -s 'https://go.dev/dl/?mode=json' | grep -o '"version": *"go[0-9.]*"' | head -2
```

```yaml
ci:
  strategy:
    matrix:
      go-version: ['1.26', '1.27']
  runs-on: ubuntu-latest
  timeout-minutes: 15
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false

    - uses: actions/setup-go@v7
      with:
        go-version: ${{ matrix.go-version }}

    - name: Install tools
      run: make install-tools

    - name: Run CI gate
      run: make ci
```

Use matrix only when:
- Library projects that must support multiple Go versions.
- NOT for application projects (use `go-version-file: go.mod` instead).

## 14. Robustness and Anti-Pattern Rules

Robustness:
- All jobs must be independent unless explicitly linked with `needs:`.
- Each job checks out code and sets up Go independently.
- No shared state between jobs (use artifacts for passing data if needed).
- Set `timeout-minutes` on every job: 15 core gate, 10 docker build, 20 integration, 30 e2e (source of truth: `github-actions-advanced-patterns.md` §8).
- Use `continue-on-error: true` only for informational jobs (not gates).

Anti-patterns to avoid:
- Inline `go test`, `go build` commands instead of `make` targets.
- Hardcoded Go version (`go-version: '1.22'`) instead of `go-version-file: go.mod`.
- Tool installation with `@latest` in CI.
- All tests in a single job (slow, no parallelism).
- E2E tests running on every PR (expensive, flaky).
- Missing `concurrency` control (redundant runs waste resources).
- Secrets exposed to fork PRs.
- CI behavior that cannot be reproduced locally.
- Tool versions differing between CI and Makefile.
- Missing `cache: true` in Go setup.

## 15. Validation Checklist

Minimum:
- YAML syntax is valid (no tabs, correct indentation).
- Every `make` target referenced exists in Makefile.
- Tool versions match between CI and Makefile.
- `go-version-file: go.mod` used (not hardcoded).

Recommended:
- Run with `act` locally for dry-run verification.
- Push to a test branch and verify all jobs pass.
- Verify conditional jobs (`if:`) trigger correctly.
- Confirm cache is working (check "Post Set up Go" step logs).

## 16. Action Version & Supply-Chain Pinning

Third-party actions run with access to your repository token. Their versions move, and a "golden example" that hard-codes a version silently rots the moment upstream ships a new major. Treat the versions below as a **starting point that must be re-verified at generation time**, not as permanent truth.

### Pinned versions used throughout this skill (single source of truth)

| Action | Pinned major | Latest verified |
|--------|--------------|-----------------|
| `actions/checkout` | `v7` | 2026-12-08 |
| `actions/setup-go` | `v7` | 2026-12-08 |
| `dorny/paths-filter` | `v4` | 2026-12-08 |
| `actions/upload-artifact` | `v7` | 2026-12-08 |

Every YAML example in this skill uses these majors. When you bump a row here, bump every example too — `scripts/tests/test_skill_contract.py::TestActionVersionCurrency` fails if they drift apart, and that failure is the reminder to re-verify.

> `setup-go@v6+` reads the `toolchain` directive from `go.mod` and changed its cache-key behaviour; it also requires a reasonably recent runner. Do not pair a `v7` example with a pinned ancient runner image.

### Re-verify before generating

Newer majors ship often. Before writing a workflow, confirm the current release rather than trusting any embedded number:

```bash
# Latest release tag for an action — no login needed (latest_tag is defined in §11)
latest_tag actions/setup-go
latest_tag actions/checkout
# With an authenticated gh instead:
gh api repos/actions/setup-go/releases/latest --jq .tag_name
gh api repos/actions/checkout/releases/latest --jq .tag_name
```

Or read the releases page (e.g. `https://github.com/actions/setup-go/releases`). If the latest major is higher than the table, prefer it and update the table + examples together.

### Do not leave the token on disk

Every `actions/checkout` in this skill sets `persist-credentials: false`. By default
checkout persists the job's token on the runner's disk so later `git` commands can
reuse it — where every later step can also read it: a third-party tool, a downloaded
installer, a `make` target from the repository. A CI job that never pushes needs no
persisted credential. Keep the default only in a job that pushes, and give that job
nothing else to run. (`scripts/tests/test_golden_yaml.py` checks every checkout step.)

### Two pinning tiers — pick by repository risk

- **Standard repositories — pin the major tag** (`actions/checkout@v7`). Simple, readable, and auto-receives patch/minor security fixes. This is what the examples use.
- **High-security / regulated repositories — pin the full 40-char commit SHA, with the human-readable version in a trailing comment.** A moved tag cannot then swap the code under you (tags are mutable; a SHA is not):

  ```yaml
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      persist-credentials: false
  - uses: actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5 # v7.1.0
    with:
      go-version-file: go.mod
  ```

  Resolve the commit SHA for a tag with `git ls-remote https://github.com/actions/checkout.git refs/tags/v7.0.1 'refs/tags/v7.0.1^{}' | tail -1` — the `^{}` line, present only for an annotated tag, is the commit that tag points at. GitHub org/repo policy can *require* SHA pins for all actions — honour that setting when it is on.

### Keep pins fresh automatically

SHA pins are safe but freeze you on old code unless something bumps them. Commit a Dependabot config so upgrades arrive as reviewable PRs (Dependabot preserves the `# vX.Y.Z` comment when it rewrites the SHA):

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: "/"
    schedule:
      interval: weekly
```

Renovate is an equivalent choice with finer-grained grouping. Either way, never let a SHA-pinned repo run for months with no update path — an unpatched action is its own supply-chain risk.
