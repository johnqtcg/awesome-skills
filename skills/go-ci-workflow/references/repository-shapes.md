# Repository Shapes

Use this file to choose workflow architecture based on repository structure.

## 1) Single-Module Application

Default pattern:

- one core `ci` job
- optional `docker-build`
- optional integration/e2e jobs

Prefer root `Makefile` targets if present.

## 2) Single-Module Library

Prioritize:

- fast test and lint gate
- coverage threshold if the repo uses one
- avoid Docker jobs unless the library actually ships an image

Consider matrix strategy when the library intentionally supports multiple Go versions:

```yaml
strategy:
  matrix:
    go-version: ['1.26', '1.27']
```

Use matrix only for library projects. Application projects should use `go-version-file: go.mod`. The majors above are governed by the table in `workflow-quality-guide.md` §13 — re-verify them at generation time rather than copying.

## 3) Multi-Module Repository

Detect nested `go.mod` files. When a repository contains nested go.mod paths beyond the root, it is a multi-module repository.

Use one of:

- top-level orchestrator target that runs all modules
- matrix over module paths when modules are independent

```yaml
strategy:
  fail-fast: false
  matrix:
    module: [pkg/client, pkg/server, tools/codegen]
steps:
  - uses: actions/checkout@v7
    with:
      persist-credentials: false
  - uses: actions/setup-go@v7
    with:
      go-version-file: ${{ matrix.module }}/go.mod
      cache: true
      # REQUIRED for sub-directory modules. Without it setup-go looks for
      # go.mod in GITHUB_WORKSPACE only (non-recursive) and FAILS the step when
      # the root has none. List go.mod as well as go.sum: a module with no
      # dependencies has no go.sum, and a list that matches no file also fails.
      # See workflow-quality-guide.md §3.
      cache-dependency-path: |
        ${{ matrix.module }}/go.mod
        ${{ matrix.module }}/go.sum
  - name: Install tools
    working-directory: ${{ matrix.module }}
    run: make install-tools
  - name: Test
    working-directory: ${{ matrix.module }}
    run: make ci
```

Do not assume root `go.mod` is enough when nested modules exist. Be explicit about which `go.mod` governs each job. Any time `go-version-file` points below the repo root, set `cache-dependency-path` to that module's `go.mod` and `go.sum` — see `workflow-quality-guide.md` §3.

When a root Makefile orchestrator exists (e.g., `make ci-all`), prefer it over matrix for simpler repos with 2-3 modules.

### `go.work` Workspaces

If the repository has a root `go.work`, the modules build together as one workspace, not as independent modules:

- Build/test from the workspace root (`go test ./...` resolves all `use` modules) unless you deliberately test a module in isolation.
- For caching, hash **every** module's `go.sum` so the key changes when any dependency moves — and list `go.work` too, the one file a workspace always has (`go.work.sum` and every `go.sum` can be absent when no module has dependencies, and a list matching no file fails the step):
  ```yaml
  - uses: actions/setup-go@v7
    with:
      go-version-file: go.mod
      cache: true
      cache-dependency-path: |
        go.work
        go.work.sum
        **/go.sum
  ```
- `discover_ci_needs.sh` emits a `shape  go-workspace  go.work` row when it detects this — do not treat a `go.work` repo as if each module had a fully independent CI.

## 4) Monorepo with Multiple Apps/Packages

Detect:

- multiple apps or services
- multiple task entrypoints
- partial CI ownership across directories

Patterns:

- one main workflow with multiple jobs for moderate monorepos
- reusable workflow or matrix extraction when duplication is real
- path filter for selective job triggering

Be explicit about which apps or packages each job covers.

### Path Filter Pattern

Use path filters to avoid running all jobs when only one service changed. Two approaches:

**Approach A: Native `paths` trigger filter**

```yaml
on:
  pull_request:
    paths:
      - 'services/api/**'
      - 'pkg/shared/**'
      - 'go.mod'
      - 'go.sum'
```

Limitations: native `paths` applies to the entire workflow, not per-job. Use only when the workflow is already scoped to one service.

**Approach B: Per-job path detection with dorny/paths-filter**

```yaml
jobs:
  changes:
    name: Detect changes
    runs-on: ubuntu-latest
    timeout-minutes: 5
    # dorny/paths-filter calls the REST API to diff files on pull_request
    # events; without this read scope it fails on that event. Harmless on push.
    permissions:
      pull-requests: read
      contents: read
    outputs:
      api: ${{ steps.filter.outputs.api }}
      worker: ${{ steps.filter.outputs.worker }}
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: dorny/paths-filter@v4
        id: filter
        with:
          filters: |
            api:
              - 'services/api/**'
              - 'pkg/shared/**'
            worker:
              - 'services/worker/**'
              - 'pkg/shared/**'

  ci-api:
    needs: changes
    if: needs.changes.outputs.api == 'true'
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-go@v7
        with:
          go-version-file: go.mod
          cache: true
      - name: Install tools
        run: make install-tools
      - name: Test API
        run: make ci-api

  ci-worker:
    needs: changes
    if: needs.changes.outputs.worker == 'true'
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-go@v7
        with:
          go-version-file: go.mod
          cache: true
      - name: Install tools
        run: make install-tools
      - name: Test Worker
        run: make ci-worker
```

Always include shared package paths (`pkg/shared/**`, `go.mod`, `go.sum`) in filters that depend on them.

Path filters only when the repo already uses them safely. Do not introduce path filters for repos that have not adopted this pattern yet without explicit justification.

#### Path Filters vs. Required Status Checks

Path filtering and branch-protection *required checks* interact badly, and this is the most common way a "clever" filter bricks the merge button:

- **Whole-workflow `paths:`/`paths-ignore` (Approach A):** when a PR touches nothing in the filter, the workflow never starts, so a required check named after one of its jobs is reported as *Expected — waiting for status* and **never resolves**. The PR is blocked forever with no way to make it pass.
- **Per-job `if:` (Approach B):** the workflow does start, and GitHub reports a job that its own `if:` skipped as *Success*, so a required check on it does not block the PR. The same rule hides a failure: when a job listed in `needs:` fails, the jobs behind it are skipped too, and their required checks pass although nothing ran.

**An aggregation job fixes Approach B only.** Approach A cannot be repaired from inside the workflow: if the whole workflow is filtered out it never starts, so an aggregation job inside it never runs either. For Approach A the required check must be satisfied by a *second* workflow with the same job name and the inverse `paths-ignore`, or you must drop whole-workflow `paths:` and move the filter down to per-job `if:`.

For Approach B, make **one always-running aggregation job the single required check**, and never mark the conditional jobs required:

```yaml
  ci-required:
    name: CI Required
    # Every job whose result gates the merge — INCLUDING the detector itself.
    # Omitting `changes` is the classic fail-open: if the detector errors, the
    # conditional jobs report `skipped`, nothing in the list says `failure`,
    # and a broken run hands branch protection a green required check.
    needs: [changes, ci-api, ci-worker]
    if: always()                 # runs even when upstreams are skipped
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Verify no upstream job failed
        run: |
          results='${{ join(needs.*.result, ' ') }}'
          echo "upstream results: $results"
          # Allow-list, not deny-list: `success` and `skipped` are the only two
          # outcomes that may pass. A deny-list on failure/cancelled lets any
          # result string GitHub adds later through silently.
          [ -n "$results" ] || { echo "no upstream results: needs: is empty or misspelled"; exit 1; }
          for r in $results; do
            case "$r" in
              success|skipped) ;;
              *) echo "upstream job result: $r"; exit 1 ;;
            esac
          done
```

Configure branch protection to require only `CI Required`. It always runs, so it always resolves; it fails when any job that actually executed failed, and when the detector itself failed. Skipped-because-unchanged jobs leave it green.

### Monorepo Job Separation

For moderate monorepos (2-4 services), prefer explicit jobs over matrix:

- explicit jobs are easier to debug and have clearer status checks
- matrix is better when >4 services have truly identical CI steps

## 5) Docker-Heavy Repository

If multiple Dockerfiles or build args exist:

- model image verification as separate jobs
- avoid coupling all image builds into the fast core gate unless required

For multi-app Docker builds:

```yaml
docker-build:
  name: Docker (${{ matrix.app }})
  runs-on: ubuntu-latest
  timeout-minutes: 10
  strategy:
    matrix:
      include:
        - dockerfile: Dockerfile
          app: api
        - dockerfile: Dockerfile.worker
          app: worker
        - dockerfile: Dockerfile.migrate
          app: migrate
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false
    - name: Build ${{ matrix.app }}
      run: docker build -f ${{ matrix.dockerfile }} -t myapp:${{ matrix.app }}-ci .
```

When a `make docker-build` target accepts `APP` or `DOCKERFILE` as a variable, delegate to it instead of inline `docker build`.

## 6) Reusable-Workflow Candidate

The sixth shape in SKILL.md's Repository Shape Gate. Classify a repository here only when duplication is already real — two or more repositories, or two or more jobs in this repository, run genuinely the same steps with only inputs differing.

Signals that the shape applies:

- the same core gate is copy-pasted across repositories in one organisation
- a job body differs only by module path, app name, or a version input
- a platform team already owns a `.github` repository

Signals that it does **not** apply, despite appearances:

- the duplication is step-level and inside one repository — use a **composite action** instead, which is cheaper and keeps the job in the caller's context
- the shared steps need secrets the caller cannot cleanly pass
- there is exactly one consumer today

Two constraints decide most of these calls, and both are easy to discover late:

- a called workflow's `GITHUB_TOKEN` permissions can only be **equal to or more restrictive than** the caller's — a reusable workflow cannot grant itself a scope the caller withheld
- called jobs appear in branch protection as `caller / callee`, so extracting a reusable workflow **renames every required status check** it moves

See `github-actions-advanced-patterns.md` §3 for the `workflow_call` contract and §4 for the composite-action comparison.

## 7) No Makefile or Partial Tasking

This is a **parity condition, not one of the six repository shapes** — it can coexist with any shape above, and it drives Gate 2 (Local Parity) rather than Gate 1. Handle it in addition to the shape classification, never instead of it.

Preferred order:

1. existing scripts or task runner
2. controlled inline fallback
3. recommendation to introduce Makefile or stable task wrapper

Do not pretend full local parity exists when it does not.

When using inline fallback, mark each step clearly:

```yaml
# INLINE FALLBACK — no make target available
- name: Run tests
  run: go test -race ./...
```

Recommend specific targets in the output:

- `make ci` — fmt-check + vet + lint + cover-check (the suite runs once, inside cover-check)
- `make lint` — golangci-lint wrapper
- `make test` — `go test -race -cover ./...`
- `make docker-build` — container image build
