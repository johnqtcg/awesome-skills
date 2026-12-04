# PR-Diff Scoped Testing

> Referenced from [SKILL.md](../SKILL.md) § Tool Approval and Sandbox. Load it when testing in a CI / PR review context.

- **Base ref is the PR's target branch, not a hardcoded name.** Use `BASE="${PR_BASE:-origin/main}"` with a merge-base three-dot range. Resolve changed files → package patterns with a `./` prefix: a bare `internal/foo` is read by `go` as an *import path* (`package internal/foo is not in std`); the `./` prefix makes it a directory.
  ```bash
  BASE="${PR_BASE:-origin/main}"
  git diff --name-only "$BASE...HEAD" -- '*.go' \
    | while IFS= read -r f; do printf './%s\n' "$(dirname "$f")"; done \
    | sort -u \
    | while IFS= read -r d; do go list "$d" 2>/dev/null; done
  ```
  Portable (no GNU-only `xargs -d`, which fails on BSD/macOS `xargs`); `IFS= read -r` keeps paths intact; empty diff yields no packages. Assumes gofmt-standard paths (no newlines in filenames).
- **Changed packages ≠ their dependents.** `go list` resolves *forward* imports only — there is no flag for "who imports X". Testing changed packages alone can miss a regression in a caller. To include direct dependents, filter `go list -f '{{.ImportPath}} {{join .Imports " "}}' ./...` for each changed import path. If you skip that, run changed packages only and **state explicitly in the report that dependent packages were not covered** — do not imply the command above already includes them.
- Run `go test -race` on the resulting package set. The test targets are the functions the diff adds or changes, and the coverage gate applies to them (SKILL.md § Coverage Gate Policy) — not to the whole repo, and not to the rest of each changed package.
- If a changed package has no `_test.go` file, flag it as a gap.

Discovery uses `git`, `dirname`, `sort`, and `go list`; none of them is pre-approved (SKILL.md § Tool Approval and Sandbox), so each asks once. The optional dependents step also uses `grep`.
