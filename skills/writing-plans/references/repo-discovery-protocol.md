# Repo Discovery Protocol

Run this protocol before writing any file paths into a plan.

## Step 1: Project Structure

Use the Glob and Read tools — they need no shell permission:

```
Glob  *                       → top-level files and directories
Glob  .github/workflows/*     → CI config (empty result = no GitHub Actions)
```

Identify:
- Source directories: `src/`, `lib/`, `cmd/`, `internal/`, `pkg/`, `app/`
- Test directories: `test/`, `tests/`, `__tests__/`, co-located `_test.go`
- Config: `Makefile`, `Dockerfile`, `docker-compose.yml`
- Docs: `docs/`, `README.md`, `CONTRIBUTING.md`, `CLAUDE.md`

## Step 2: Tech Stack Detection

| File | Indicates |
|---|---|
| `go.mod` | Go — check version, module path |
| `package.json` | Node — check framework, test runner, monorepo (workspaces) |
| `pyproject.toml` / `setup.py` | Python — check framework, test runner |
| `Cargo.toml` | Rust |
| `pom.xml` / `build.gradle` | Java/Kotlin |
| `Makefile` | Available make targets (test, lint, build, ci) |

Read the detected config file to extract:
- Language version
- Key dependencies
- Test command (`scripts.test`, `make test`, etc.)
- Build command

## Step 3: Test Convention Discovery

```
# Glob patterns for test files (adapt to the detected language)
# Go:    **/*_test.go
# Node:  **/*.test.{ts,tsx,js} or **/__tests__/**
# Python: **/test_*.py or **/*_test.py
```

Read 1-2 representative test files to learn:
- Test framework and assertion library
- Helper/fixture patterns
- Naming conventions

## Step 4: CI/Build Discovery

Check for:
- `.github/workflows/*.yml` — GitHub Actions
- `Makefile` — local build targets
- `Dockerfile` — containerized build
- `.gitlab-ci.yml`, `Jenkinsfile`, `bitbucket-pipelines.yml`

Extract: what gates exist before merge (lint, test, build, coverage)

## Step 5: Commit Convention Discovery

```bash
git log --oneline -10
```

Check for:
- Conventional Commits (`feat:`, `fix:`, `chore:`)
- Scope patterns (`feat(auth):`)
- Co-author conventions

## Path Verification Rules

After discovery, when writing paths in the plan:

| Status | Meaning | How to Verify |
|---|---|---|
| `[Existing]` | File exists NOW | Verified via Glob or Read |
| `[New]` | Will be created | Parent directory verified to exist |
| `[Inferred]` | Based on project convention | Pattern matches but file not directly checked |
| `[Speculative]` | Degraded mode guess | No verification possible |

**Hard rule**: NEVER present a `[Speculative]` path as `[Existing]`.

`scripts/lint_plan.py --repo <project-root>` re-checks the labels mechanically: every `[Existing]`
path must exist and every `[New]` path must not.

## Where Plans Are Saved

While reading `CLAUDE.md`/`AGENTS.md`/`CONTRIBUTING.md` and `.claude/settings.json`, note any plan
location they state — SKILL.md § Plan Save Location uses it.