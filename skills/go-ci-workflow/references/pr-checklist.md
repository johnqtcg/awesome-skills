# CI Workflow PR Checklist

Use this checklist for quick and reliable review of GitHub Actions CI workflow PRs.

## 1) Scope and Intent
- PR description states what jobs changed and why.
- New/removed/renamed jobs are explicitly listed.
- Breaking changes (removed triggers, changed conditions) are called out.

## 2) Trigger Configuration
- `push` branches include `main` (and other protected branches if applicable).
- `pull_request` triggers core gate jobs.
- `schedule` cron syntax is valid and uses UTC.
- `concurrency` group is set to cancel redundant runs, keyed on
  `github.event.pull_request.number` — not `github.head_ref`, a bare branch name
  that two fork PRs from `patch-1` share.

## 3) Go Setup
- `go-version-file: go.mod` used (NOT hardcoded version).
- `cache: true` enabled in `actions/setup-go`.
- A `go-version-file` below the root has `cache-dependency-path`, and that list
  names the module's `go.mod` (a dependency-free module has no `go.sum`).
- Each job sets up Go independently (no shared state assumption).
- Every local action (`uses: ./…`) comes after `actions/checkout` in its job.

## 4) Local Parity
- Every CI job delegates to a repo-native entrypoint — a `make` target, or a
  committed task runner (`Taskfile.yml`, `mage`, `scripts/*.sh`) when the repo
  uses one instead of Make. See SKILL.md § Execution Priority.
- If inline fallback exists, it is explicitly labeled as fallback.
- The corresponding target/task exists locally, so a developer can reproduce the
  job with one command.
- Configuration overrides (e.g., `COVER_MIN`) passed as Make variables or task
  arguments — not duplicated as literals in the workflow.

## 5) Tool Management
- All `go install` commands use exact pinned versions (no `@latest`).
- When the Makefile has `install-tools`, CI calls it — no second copy of a pin
  in the workflow.
- The Makefile's `install-tools` downloads from pinned references only: no
  `…/HEAD/install.sh`, `releases/latest`, or `@latest` (the probe's
  `install-risk` rows). CI runs that recipe, so a mutable URL there undoes every
  pin in the workflow.
- golangci-lint comes from its binary installer (downloaded to a file, then
  run), not `go install`.
- Every job whose target calls a tool (`make ci`, `make lint`, `make vuln`) installs the
  tools first, in the same job: jobs do not share a runner. Other jobs install none.

## 6) Job Architecture
- Core gate job is fast and comprehensive: `make ci` (fmt-check + vet + lint + cover-check); `vuln` and fuzzing run in their own push/schedule jobs.
- Expensive jobs (e2e, integration) are separate from core gate.
- Conditional execution (`if:`) used for expensive/optional jobs.
- Jobs are independent unless explicitly linked with `needs:`.

## 7) Secret and Security
- Secrets use `${{ secrets.* }}` (never hardcoded).
- Secret-dependent jobs gated with all three clauses —
  `github.actor != 'dependabot[bot]' && (github.event_name != 'pull_request' || <same-repo check>)` —
  so `push` and `schedule` still run them, and fork and Dependabot runs (which
  get no Actions secrets) skip them. The same-repo check alone skips `push` and
  `schedule`; without the actor check every Dependabot PR fails on an empty
  secret, unless the secret is also stored as a Dependabot secret.
- On a private repository, check whether *Send secrets to workflows from pull
  requests* is on: then fork PRs do receive secrets and the `if:` is the only
  control between fork code and the secret.
- No sensitive data in job logs.
- `actions/*` pinned to the majors in `workflow-quality-guide.md` §16 (that
  table is the single source of truth — do not copy a version from here), or to
  a full commit SHA for high-security repos.
- `permissions` minimized for the workflow or job.

## 8) Caching and Performance
- Go module cache enabled via `actions/setup-go`.
- No step-level `GOCACHE`/`GOMODCACHE` override — setup-go saves only the dirs
  `go env` reported during its own step (job-level `env:` if one is truly needed).
- `concurrency` group prevents redundant runs.
- Reasonable `timeout-minutes` set for each job.

## 9) Validation Evidence
Minimum evidence:
- YAML is syntactically valid.
- All referenced `make` targets exist.
- Tool versions are pinned and match Makefile.
- Fallback-based jobs are labeled and justified.

Recommended evidence:
- Workflow run passes on a test branch.
- Conditional jobs trigger correctly.
- Cache is effective (visible in logs).

## 10) Review Output Standard
- Findings are prioritized (High → Medium → Low).
- Each finding has: `location + impact + evidence + recommendation`.
- If no issues: explicitly state "No actionable findings found" and list residual risks.
