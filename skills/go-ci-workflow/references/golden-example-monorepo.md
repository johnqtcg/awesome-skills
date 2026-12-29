# Golden Example — Monorepo With Multiple Modules

Load this file only when the repository is a monorepo or multi-module project.

- **Repository shape**: monorepo
- **Execution path**: mixed root `make` target + per-module matrix
- **Jobs**:
  - `lint` via root `make lint`
  - `test` via matrix over module paths
  - `docker-build` via per-app `make docker-build`
- **Follow-up**: extract reusable workflow only if another repo needs the same matrix

## Complete Workflow

```yaml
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
  lint:
    name: Lint (root)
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

      # The Makefile owns the golangci-lint pin; a second copy here would drift.
      - name: Install tools
        run: make install-tools

      - name: Run lint
        run: make lint

  test:
    name: Test (${{ matrix.module }})
    runs-on: ubuntu-latest
    timeout-minutes: 15
    strategy:
      fail-fast: false
      matrix:
        module: [services/api, services/worker]
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false

      - name: Set up Go
        uses: actions/setup-go@v7
        with:
          go-version-file: ${{ matrix.module }}/go.mod
          cache: true
          cache-dependency-path: |
            ${{ matrix.module }}/go.mod
            ${{ matrix.module }}/go.sum

      # `make ci` lints too, and this job does not share the `lint` job's runner.
      - name: Install tools
        run: make install-tools

      - name: Run tests
        working-directory: ${{ matrix.module }}
        run: make ci

  docker-build:
    name: Docker (${{ matrix.app }})
    runs-on: ubuntu-latest
    timeout-minutes: 10
    strategy:
      matrix:
        app: [api, worker]
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false

      - name: Build image
        run: make docker-build APP=${{ matrix.app }}
```

## Output Summary

| Field | Value |
|-------|-------|
| Repository shape | monorepo with multiple apps |
| Jobs | lint, test (matrix), docker-build (matrix) |
| lint execution path | `make target` → `make lint` |
| test execution path | `make target` → per-module `make ci` |
| docker-build execution path | `make target` → `make docker-build APP=<app>` |
| Trigger | PR + push to main |
| Permissions | `contents: read` |
| Missing targets | none |
| Follow-up | extract reusable workflow only if duplication is real |
