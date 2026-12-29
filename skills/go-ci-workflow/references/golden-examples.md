# Golden Examples

Use these as shape references for final output. Each example includes full context, job architecture, and annotated workflow YAML.

> **Action versions** in these examples (`checkout@v7`, `setup-go@v7`, …) were verified current on 2026-12-08. They are a starting point, not permanent truth — re-verify the latest major and choose your pinning tier (major tag vs. full commit SHA) per `workflow-quality-guide.md` §16 before copying into a repository.

## Table of Contents

1. [Standard Service Repository (Full Parity)](#1-standard-service-repository-full-parity)
2. [No Makefile Fallback (Scaffold)](#2-no-makefile-fallback-scaffold)
3. [Fork PR Security (Guarded Secrets)](#3-fork-pr-security-guarded-secrets)

Additional examples (load only when needed):
- `golden-example-monorepo.md` — monorepo with multiple modules and matrix jobs
- `golden-example-service-containers.md` — service with MySQL/Redis integration tests

## 1) Standard Service Repository (Full Parity)

- **Repository shape**: single-module service
- **Execution path**: all jobs via `make` targets (full parity)
- **Jobs**:
  - `ci` via `make ci COVER_MIN=80`
  - `docker-build` via `make docker-build`
  - `govulncheck` via `make install-tools` + `make vuln`
- **Trigger config**: PRs run `ci` and `docker-build`; pushes to main and the nightly schedule run all three jobs
- **Local parity**: full
- **Assumptions**: Makefile has `ci`, `docker-build`, `vuln` and `install-tools` targets. CI installs tools through `make install-tools`, so the golangci-lint pin lives only in the Makefile — a second copy in the workflow is how the two drift apart

### Complete Workflow

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
  schedule:
    - cron: '0 3 * * *'  # Nightly at 03:00 UTC

concurrency:
  # per-PR group (by number: head_ref is a bare branch name, so two forks'
  # `patch-1` would share it); per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

permissions:
  contents: read

jobs:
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

  govulncheck:
    name: Dependency Vulnerability Check
    runs-on: ubuntu-latest
    if: github.event_name == 'push' || github.event_name == 'schedule'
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

### Output Summary

| Field | Value |
|-------|-------|
| Repository shape | single-module service |
| Jobs | ci, docker-build, govulncheck |
| ci execution path | `make target` → `make ci COVER_MIN=80` |
| docker-build execution path | `make target` → `make docker-build` |
| govulncheck execution path | `make target` → `make install-tools` + `make vuln` |
| Trigger | PR: ci + docker-build; push to main and nightly schedule: all jobs |
| Permissions | `contents: read` |
| Tool versions | golangci-lint and govulncheck: pinned once, by the Makefile's `install-tools` |
| Missing targets | none |
| Validation | YAML reviewed, make targets verified |

---

## 2) No Makefile Fallback (Scaffold)

- **Repository shape**: single-module library
- **Execution path**: inline fallback (no Makefile, no task runner)
- **Local parity**: partial — not full
- **Follow-up**: add `make ci`, move tool install versions into committed entrypoint

### Complete Workflow

```yaml
# FALLBACK WORKFLOW — no Makefile or task runner detected.
# Local parity: PARTIAL. Recommend adding `make ci` for full parity.
name: CI

on:
  push:
    branches: [main]
  pull_request:

concurrency:
  # per-PR group (by number: head_ref is a bare branch name, so two forks'
  # `patch-1` would share it); per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

permissions:
  contents: read

jobs:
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

      # golangci-lint's docs do not support `go install` builds — use the
      # released binary via its installer, at the §11 pin. Downloaded to a
      # file, not piped: under the default `bash -e` a failed `curl | sh`
      # still exits 0, because a pipeline reports only `sh`'s status.
      - name: Install golangci-lint
        run: |
          curl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/v2.15.0/install.sh -o "$RUNNER_TEMP/golangci-lint-install.sh"
          sh "$RUNNER_TEMP/golangci-lint-install.sh" -b "$(go env GOPATH)/bin" v2.15.0

      # INLINE FALLBACK — no make target available.
      # Branch on gofmt's exit STATUS: on a file that does not parse it prints
      # nothing to stdout and exits 2, so `test -z "$(gofmt -l .)"` passes a
      # broken tree. FILES, not directories: gofmt recurses into any directory
      # it is given, testdata/ included, where deliberately invalid Go files
      # are legitimate — and testdata/ normally sits inside a package dir.
      - name: Check formatting
        run: |
          files=$(find . -name '*.go' -not -path '*/testdata/*' -not -path './vendor/*')
          [ -n "$files" ] || { echo "no Go files found"; exit 1; }
          status=0
          out=$(gofmt -l $files 2>&1) || status=$?
          if [ -n "$out" ]; then echo "$out"; fi
          if [ "$status" -ne 0 ]; then echo "gofmt could not parse the files above"; exit "$status"; fi
          if [ -n "$out" ]; then echo "gofmt needed on the files above"; exit 1; fi

      # INLINE FALLBACK
      - name: Vet
        run: go vet ./...

      # INLINE FALLBACK
      - name: Lint
        run: golangci-lint run ./...

      # INLINE FALLBACK
      - name: Run tests
        run: go test -race -coverprofile=coverage.out ./...
```

### Output Summary

| Field | Value |
|-------|-------|
| Repository shape | single-module library |
| Jobs | ci |
| ci execution path | `inline fallback` — no make target |
| Trigger | PR + push to main |
| Permissions | `contents: read` |
| Local parity | partial |
| Missing targets | `make ci`, `make lint`, `make test` |
| Recommended follow-up | add root `Makefile` with `ci` target; move golangci-lint version into `install-tools` target |

## 3) Fork PR Security (Guarded Secrets)

- **Repository shape**: single-module service
- **Security challenge**: external contributors submit PRs from forks, and Dependabot opens PRs from same-repo branches; neither run gets the repository's Actions secrets
- **Jobs**: `ci` (always runs) — secret-dependent upload step guarded by `if:` condition
- **Trigger**: `pull_request` only
- **Permissions**: `contents: read` (minimum required; no escalation)
- **Local parity**: full for core gate; partial for fork and Dependabot PRs (secret steps skipped by the guard)
- **Assumptions**: Makefile has `ci`, `coverage-upload` and `install-tools` targets; `make ci` runs the full gate without secrets; `CODECOV_TOKEN` is needed only for the coverage upload

### Complete Workflow

```yaml
name: CI — Fork PR Safe

on:
  pull_request:

permissions:
  contents: read

concurrency:
  # per-PR group (by number: head_ref is a bare branch name, so two forks'
  # `patch-1` would share it); per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  ci:
    name: Core Gate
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

      - name: Run CI
        run: make ci COVER_MIN=80

      # Skips the runs that get no Actions secrets: fork PRs and Dependabot PRs
      # (same-repo branches, but Dependabot secrets only). The event clause keeps
      # the step running if this workflow later gains `push` or `schedule`: the
      # fork check alone is false there (no pull_request in the event).
      - name: Upload Coverage
        if: github.actor != 'dependabot[bot]' && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository)
        env:
          CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}
        run: make coverage-upload
```

### Output Summary

| Field | Value |
|-------|-------|
| Repository shape | single-module service |
| Jobs | `ci` |
| `ci` execution path | `make target` (full parity) |
| Trigger | `pull_request` |
| Permissions | `contents: read` |
| Fork PR guard | the canonical guard on the Upload Coverage step: not Dependabot AND (event clause OR same-repo check) |
| Local parity | full (core gate); partial (secret steps skipped for fork and Dependabot PRs) |
| Missing targets | none |
| Recommended follow-up | never use `pull_request_target` for CI; see `github-actions-advanced-patterns.md` § 2) Fork PR Safety |
