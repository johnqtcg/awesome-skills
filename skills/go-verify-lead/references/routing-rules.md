# Routing Rules

`scripts/route.py` decides which checks a change needs. The table below mirrors its `RULES`
tuple exactly — `test_skill_contract.py` renders the table from the code and fails on any
difference, so edit `route.py` first and regenerate this table from it.

- **required**: must have a passing record; cannot be waived.
- **expected**: must have a passing record, or a waiver whose reason names why this change
  does not need it.
- **Scope** `package` produces one check per changed package (`unit-test:./calc`); `module`
  produces one check for the whole change.

| Rule | Skill | Policy | Kind | Scope | Routed when |
|---|---|---|---|---|---|
| `baseline` | `go-makefile-writer` | required | cmd | module | any Go change: `make check-fast` when the Makefile has it, else the race suite over ./... |
| `vet` | `go-makefile-writer` | required | cmd | module | any Go change when the Makefile has no `check-fast` (which already runs vet) |
| `vet-tags` | `go-makefile-writer` | expected | cmd | module | a file in the module of any Go change (go.mod included) is behind a `//go:build` tag, which `go vet ./...` and `make check-fast` skip: one check per set of tags |
| `unit-test` | `unit-test` | required | go-test | package | a package with a changed .go file (test files included) |
| `race` | `unit-test` | required | go-test | package | added lines use goroutines, channels, select, sync or atomic: that package's unit-test run must use -race |
| `kill` | `unit-test` | expected | kill | package | a package with a changed non-test .go file: prove a new test catches an injected defect |
| `fuzz` | `fuzzing-test` | expected | fuzz | package | added Parse/Decode/Unmarshal/Read/Scan-style functions, or encoding/*, bufio or strconv imports |
| `api-integration` | `api-integration-test` | expected | go-test | module | HTTP handler/router code, or files under handler(s)/router(s)/api/server/controller(s)/ |
| `thirdparty-integration` | `thirdparty-api-integration-test` | expected | go-test | module | vendor SDK imports, or files under thirdparty/external/integration(s)/ — that skill needs explicit user invocation |
| `e2e` | `e2e-test` | expected | cmd | module | front-end files (.ts .tsx .js .jsx .vue .svelte .html .css .scss) or files under e2e/ or playwright/ |
| `load-test` | `load-test` | expected | cmd | module | k6 scripts (*.k6.js) or files under load/, loadtest/, k6/ or perf/ |
| `benchmark` | `go-benchmark` | expected | cmd | package | an added `func Benchmark` |
| `security-review` | `security-review` | expected | advisory | module | auth/crypto/token/session/password/secret/permission paths, crypto or JWT imports, or a go.mod/go.sum change |
| `go-review` | `go-review-lead` | required | advisory | module | any non-test .go change (the reviewer agents must be dispatched; findings never decide the verdict) |

## Notes

- **What counts as changed:** every path that differs between the working tree and the base
  (staged, unstaged, committed on the branch) plus untracked files. `vendor/`, `testdata/`,
  `node_modules/` are ignored.
- **Generated code** (`// Code generated ... DO NOT EDIT.`) triggers the baseline — it is
  compiled — but no `unit-test` or `kill`: nobody writes tests for generated code.
- **`race` does not add a check.** It adds `-race` to the `must_contain` list of that
  package's `unit-test` check, so a run without `-race` fails that check.
- **`vet-tags` names its check after the tags**: `vet:tags=integration`, run as
  `go vet -tags=integration ./...`. The tags come from every `.go` file of the module that holds the
  change, because a new function signature also breaks a tagged test in another package that was not
  edited. For a module in a subdirectory the check is `vet:./svc:tags=…`, run with `-C svc`.
- **One `vet-tags` check per alternative**: `mysql || postgres` gives two, since both tags at once can
  fail correct code. Negated terms and groups, files marked `ignore` or `tools`, and the terms Go sets
  itself (operating system, architecture, `cgo`, `race`, `go1.N`, …) ask for no tag. So a file for
  another operating system stays unchecked: for `linux && integration` run
  `env GOOS=linux go vet -tags=integration ./...`. A constraint that `route.py` does not decide gives
  the check `vet:tags`, whose signal quotes it: choose the tags, or waive it with the reason.
- **`vet-tags` is `expected`, not `required`**, because the tagged code may need a C library or an
  SDK that this machine lacks.
- **`kill` matches by prefix**: `kill:./calc:upper-bound` and `kill:./calc:empty-input` both
  answer `kill:./calc`. One uncaught mutant fails the package.
- **Signals are heuristics.** They decide what must be *considered*; an expected check that
  genuinely does not apply is waived with its reason, which then appears in the report.
- **Base:** the merge-base with `origin/main`, `origin/master`, `main` or `master`, in that
  order; without any of them, `HEAD`, which verifies only uncommitted changes — the
  `base_label` says which.
