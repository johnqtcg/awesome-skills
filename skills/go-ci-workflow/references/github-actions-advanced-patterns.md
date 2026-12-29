# GitHub Actions Advanced Patterns

Use this file when the workflow needs more than a simple core gate.

## 1) Permissions

Default to least privilege:

```yaml
permissions:
  contents: read
```

Add extra scopes only when required. Do not default to broad write permissions.

**Declaring a `permissions:` block sets every scope you did not list to `none`.**
It replaces the default token grant, it does not add to it. This is the single
most common permissions mistake:

```yaml
# WRONG — contents is now `none`, so actions/checkout fails with a 403
publish:
  permissions:
    packages: write

# CORRECT — re-list every scope the job needs
publish:
  permissions:
    contents: read
    packages: write
```

The same replacement rule applies between levels: a job-level `permissions:`
block **overrides** the workflow-level block for that job rather than merging
with it. A job that escalates one scope must restate the ones it still needs.

Common permission escalations and when they apply:

| Permission | When Needed |
|-----------|-------------|
| `contents: write` | Release jobs that create tags or push commits |
| `packages: write` | Publishing container images to GHCR |
| `pull-requests: write` | Bots that comment on PRs (coverage reports, lint summaries) |
| `issues: write` | Bots that create or update issues |
| `security-events: write` | Uploading SARIF results to Security tab |

Set permissions at job level rather than workflow level when only specific jobs need escalation:

```yaml
permissions:
  contents: read

jobs:
  ci:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    # inherits workflow-level contents: read
    steps: ...

  publish:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
      packages: write
    steps: ...
```

### GITHUB_TOKEN vs Custom Tokens

- `GITHUB_TOKEN` is automatically provided, scoped to the repository, and expires after the job.
- Use it for all operations that stay within the same repository.
- Use a custom PAT or GitHub App token only when the workflow must access other repositories, trigger workflows in other repos, or bypass branch protection rules.
- Never store `GITHUB_TOKEN` in secrets — it is already available as `${{ github.token }}`.

## 2) Fork PR Safety

Assume fork PRs cannot safely access secrets.

Gate secret-dependent jobs with event and repo checks:

```yaml
api-integration:
  # Skips the runs that do not get Actions secrets: fork PRs and anything
  # Dependabot triggers. Runs on push, schedule, workflow_dispatch and
  # same-repository PRs by people — every run where the secret is present.
  if: >-
    github.actor != 'dependabot[bot]' &&
    (github.event_name != 'pull_request' ||
     github.event.pull_request.head.repo.full_name == github.repository)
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

    - name: Run integration tests
      run: make test-api-integration
      env:
        API_TOKEN: ${{ secrets.API_TOKEN }}
```

The same-repo comparison is what excludes forks; the event clause is what keeps every other event running; the actor clause excludes Dependabot. **Do not drop any of the three:**

- The fork check alone is **false on `push` and `schedule`** — there is no `pull_request` in the event, so the job silently stops running on `main`. A skipped job counts as passing for a required status check, so nothing turns red.
- Listing trusted events (`github.event_name == 'push' || …`) drops whichever ones you forgot — typically `schedule`, the nightly sweep the secret-dependent job was meant for.
- Without the actor clause, every Dependabot PR passes the same-repo check and runs the job with an empty secret, because Dependabot-triggered runs get only Dependabot secrets (`workflow-quality-guide.md` §12). If the job has to run on those PRs, add the secret as a Dependabot secret and drop the clause instead.

**`pull_request_target` warning:**

- `pull_request_target` runs in the context of the base branch and can access secrets.
- This is dangerous if the workflow checks out PR code (`actions/checkout` with `ref: ${{ github.event.pull_request.head.sha }}`).
- Avoid `pull_request_target` unless the trust model is explicitly understood and justified.
- If you must use it, never run untrusted PR code with access to secrets.

### Recommended Trigger Split for Open-Source Repos

```yaml
on:
  pull_request:      # fork-safe: runs core gate without secrets
  push:
    branches: [main] # trusted: runs all jobs including secret-dependent
```

This gives fork contributors fast feedback on the core gate while keeping secrets safe.

## 3) Reusable Workflows

Use `workflow_call` only when:

- duplication is real across repos or multiple workflows
- inputs are stable
- secret handling is clear

Do not extract reusable workflows for a one-off repository just for style.

```yaml
# .github/workflows/reusable-go-ci.yml
on:
  workflow_call:
    inputs:
      module-dir:
        description: directory holding the module's go.mod ('.' for the root)
        required: false
        type: string
        default: '.'
    secrets:
      API_TOKEN:
        required: false

jobs:
  ci:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-go@v7
        with:
          go-version-file: ${{ inputs.module-dir }}/go.mod
          cache: true
          # Required whenever the module may sit below the root — setup-go only
          # looks for go.mod in the root and fails the step otherwise (see
          # workflow-quality-guide.md §3). go.mod is listed too: a module with
          # no dependencies has no go.sum.
          cache-dependency-path: |
            ${{ inputs.module-dir }}/go.mod
            ${{ inputs.module-dir }}/go.sum
      - run: make install-tools
        working-directory: ${{ inputs.module-dir }}
      - run: make ci
        working-directory: ${{ inputs.module-dir }}
```

Caller side:

```yaml
jobs:
  call-ci:
    uses: ./.github/workflows/reusable-go-ci.yml
    with:
      module-dir: services/api
    secrets: inherit
```

The input is the module **directory**, not a path to its `go.mod`: an expression
cannot take the dirname of a path, and three settings need it (`go-version-file`,
`cache-dependency-path`, `working-directory`).

Use `secrets: inherit` only when the caller trusts the callee fully. Otherwise pass individual secrets explicitly.

## 4) Composite Actions

Use composite actions to share steps across jobs within the same repository, when reusable workflows are too heavy:

```yaml
# .github/actions/setup-go-env/action.yml
name: Setup Go Environment
description: Set up Go with a correct cache key, then install the repo's pinned tools
inputs:
  module-dir:
    required: false
    default: '.'
runs:
  using: composite
  steps:
    - uses: actions/setup-go@v7
      with:
        go-version-file: ${{ inputs.module-dir }}/go.mod
        cache: true
        cache-dependency-path: |
          ${{ inputs.module-dir }}/go.mod
          ${{ inputs.module-dir }}/go.sum
    - name: Install tools
      shell: bash
      working-directory: ${{ inputs.module-dir }}
      run: make install-tools
```

Usage:

```yaml
jobs:
  ci:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v7          # FIRST — see below
        with:
          persist-credentials: false
      - uses: ./.github/actions/setup-go-env
      - run: make ci
```

**Check out before the local action, and never inside it.** `uses: ./…` is read
from the job's workspace, which is empty until `actions/checkout` runs — so the
step fails with the action file not found. For the same reason a local composite
action cannot be the thing that checks out its own repository: it is unreachable
until that has already happened.

When to choose composite actions over reusable workflows:

| | Composite Action | Reusable Workflow |
|-|-----------------|-------------------|
| Scope | Step-level sharing | Full job sharing |
| Secrets access | Inherits from caller job | Explicit `secrets:` |
| Runner | Runs on caller's runner | Own `runs-on:` |
| Best for | DRY step sequences | Cross-repo or multi-job extraction |

## 5) Matrix Strategy

Use matrices when they add clear confidence:

- multiple Go versions only if the project supports them intentionally
- multiple modules or apps when they are truly independent
- OS matrix only when portability matters

Avoid large matrices that slow PR feedback without adding meaningful signal.

For multi-module repos, use `fail-fast: false` to ensure one module failure does not mask others:

```yaml
strategy:
  fail-fast: false
  matrix:
    module: [services/api, services/worker, pkg/shared]
```

## 6) Self-Hosted Runners

*Trust-boundary claims below track GitHub's "Security hardening for GitHub Actions" guide; verified 2026-09-17.*

**Rule zero: a self-hosted runner must almost never serve a public repository.** A self-hosted runner has no guarantee of running in an ephemeral clean VM and can be *persistently* compromised by untrusted code in a workflow — and on a public repo **any** user can open a pull request to run that code on your machine. If a public repo needs self-hosted capacity, put the work behind an approval-gated build service, not behind a runner label.

**Private and internal repos are not automatically safe.** Anyone who can fork and open a PR — generally anyone with read access — can compromise the runner, and that includes reading secrets and the `GITHUB_TOKEN`, which may carry write access to the repository. Environments with required reviewers do **not** isolate the job: the review gates the secret, it does not sandbox the machine.

**"Destroy the runner after each job" is weaker than it looks.** There is no way to guarantee a self-hosted runner executes only one job, so a job sharing the machine can read another's secrets — any secret passed as a command-line argument is visible to `ps x -w`. Treat ephemerality as defence in depth, never as the boundary itself.

**Labels are not a security boundary.** `runs-on: self-hosted` is a routing hint that any workflow in scope may request. A runner registered at organization or enterprise level can receive workflows from every repository in scope, so one compromise has org-wide blast radius. Constrain reachability with **runner groups**, and limit which repositories may register repo-level runners.

**Audit what the host can reach.** The runner inherits the machine's ambient credentials: SSH keys, cloud CLI profiles, kubeconfigs, and — most commonly missed — the cloud metadata endpoint (`169.254.169.254`). Anything the host can reach, a PR author can reach.

### Go-specific assumptions that break

| GitHub-hosted assumption | On self-hosted |
|---|---|
| Clean `GOMODCACHE` / `GOCACHE` per job | Persist across jobs; a poisoned module cache survives into the next run |
| Preinstalled toolchain matches `ubuntu-latest` | Whatever is on the box; `setup-go` still installs, but the tool cache and `PATH` differ |
| Workspace is empty at checkout | `actions/checkout` cleans the workspace — not `$HOME`, `/tmp`, or Docker layers |
| `docker build` starts from a cold daemon | Shares a daemon and layer cache with every other job on that host |

State these assumptions explicitly in the workflow whenever you target a self-hosted label, and prefer `runs-on: ubuntu-latest` for anything that does not genuinely need the host.

Do not silently reuse GitHub-hosted assumptions on self-hosted runners.

## 7) Artifacts and Reports

Publish artifacts when they help diagnosis:

- coverage reports
- HTML or JUnit reports
- build artifacts only if needed for downstream validation

```yaml
- name: Upload coverage
  if: always()
  uses: actions/upload-artifact@v7
  with:
    name: coverage-report
    path: coverage.out
    retention-days: 7
```

## 8) Concurrency and Timeouts

- set `concurrency` to cancel redundant runs
- set reasonable `timeout-minutes` per job
- do not rely on GitHub defaults for expensive jobs

**Cancel PR runs, not `main` runs.** A blanket `cancel-in-progress: true` also
cancels in-flight runs on `main` when commits land back-to-back, so a merged
commit can end up with no completed CI run at all — and if anything downstream
(release, deploy, coverage upload) keys off that run, it never happens. Gate the
cancellation on the event instead:

```yaml
concurrency:
  # one group per PR; per-commit on push so main runs never collide
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

**Key the PR group on the PR number, not `github.head_ref`.** `head_ref` is the
bare source-branch name, without the fork owner: two contributors' fork PRs both
opened from `patch-1` (or from their own `main`) land in one group and cancel
each other's runs.

Use the unconditional `cancel-in-progress: true` only for workflows that never
run on a protected branch.

Recommended timeouts:

| Job Type | Timeout |
|---------|---------|
| Core gate (`make ci`: fmt + vet + lint + cover) | 15 min |
| Docker build | 10 min |
| Integration tests | 20 min |
| E2E tests | 30 min |
| Vulnerability scan | 10 min |

## 9) Service Containers

Use GitHub Actions `services:` for integration tests that need databases, caches, or message brokers:

```yaml
api-integration:
  runs-on: ubuntu-latest
  timeout-minutes: 20
  services:
    postgres:
      image: postgres:16-alpine
      env:
        POSTGRES_PASSWORD: testpass
        POSTGRES_DB: testdb
      ports:
        - 5432:5432
      options: >-
        --health-cmd="pg_isready"
        --health-interval=10s
        --health-timeout=5s
        --health-retries=5
    redis:
      image: redis:7-alpine
      ports:
        - 6379:6379
      options: >-
        --health-cmd="redis-cli ping"
        --health-interval=10s
        --health-timeout=5s
        --health-retries=5
  steps:
    - uses: actions/checkout@v7
      with:
        persist-credentials: false
    - uses: actions/setup-go@v7
      with:
        go-version-file: go.mod
        cache: true
    - name: Run integration tests
      run: make test-api-integration
      env:
        DB_HOST: 127.0.0.1
        DB_PORT: 5432
        REDIS_ADDR: 127.0.0.1:6379
```

Key rules:

- Always set `options:` with health checks so the job waits for the service to be ready.
- Use `127.0.0.1` (not `localhost`) with mapped ports on the runner.
- Pass connection details via environment variables, not hardcoded in test code.
- Keep service container versions pinned (e.g., `mysql:8.0`, not `mysql:latest`).
- Service containers are only available on Linux runners (`ubuntu-*`).

Common service container images for Go projects:

| Dependency | Image | Health Check |
|-----------|-------|-------------|
| PostgreSQL | `postgres:16-alpine` | `pg_isready` |
| MySQL | `mysql:8.0` | `mysqladmin ping -h localhost` |
| Redis | `redis:7-alpine` | `redis-cli ping` |
| Kafka | `confluentinc/cp-kafka:7.6.0` + broker `env:` (see below) | `kafka-broker-api-versions --bootstrap-server localhost:9092` |
| MongoDB | `mongo:7` | `mongosh --eval "db.runCommand('ping')"` |

**Kafka is the one row that does not work as a bare image.** The other images
start with at most a password variable; a `cp-kafka` broker refuses to start
without either a ZooKeeper connect string or a KRaft configuration (process
roles, node id, controller quorum, listeners, cluster id). Copy the `env:` block
for the exact pinned image version from Confluent's KRaft quick-start rather
than assembling it by hand, and keep the health check — it is what tells you
the broker came up. This skill's tests do not start any service container.
