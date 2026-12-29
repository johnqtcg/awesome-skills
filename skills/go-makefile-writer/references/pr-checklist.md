# Makefile PR Checklist

Use this checklist for quick and reliable review of Makefile PRs.

## 1) Scope and Intent
- PR description clearly states what changed and why.
- New/removed/renamed targets are explicitly listed.
- Breaking changes are called out.

## 2) Repository Mapping
- Targets map to real `package main` directories, verified with
  `go list -f '{{if eq .Name "main"}}{{.Dir}}{{end}}' ./...` rather than by
  filename. A file called `main.go` may declare any package, a program's file
  may be called anything, and programs exist outside `cmd/`.
- Every module is covered. `go list ./...` never crosses a module boundary, so
  in a multi-module repo the root module's answer is complete only for the root
  module — ask each module, or a nested program silently has no target.
- Naming follows `cmd/<kind>/<name>` → `build-<kind>-<name>` convention.
- No stale targets pointing to deleted paths.

## 3) Backward Compatibility
- Existing widely used targets are preserved when possible.
- Renamed targets provide compatibility aliases.
- Any intentional removals are documented with migration notes.

## 4) Target Quality
- `.PHONY` includes non-file targets.
- `help` output is self-documenting and readable.
- Repeated paths/commands use variables (`GO`, `BIN_DIR`, `LDFLAGS`, etc.).
- Optional tools (`golangci-lint`, `swag`) fail with clear messages when missing.
- Build targets inject version/commit/buildTime via `-ldflags` — **if the project has a binary and no version mechanism of its own**. A library-only repo, or one that already stamps versions elsewhere, is not missing anything here.
- `version` target exists and prints injected variables (**programs only**).
- Tool versions are pinned (not `@latest`) for CI reproducibility.
- Installers are downloaded from the pinned tag (`…/$(GOLANGCI_LINT_VERSION)/install.sh`), not `HEAD`/`master`/`main` — CI runs this recipe.

## 4b) Error propagation — check these by running them, not by reading them

A target that exits 0 when its work failed turns CI green on a broken tree.
Verify each item by making it fail on purpose — and run the failure on GNU make
4.x as well as on a Mac: macOS's make 3.81 ignores `.SHELLFLAGS`, so the two
run the same recipe under different shells.

- **Checks branch on exit status, not just output.** Put a file that does not
  parse in the tree and run `make fmt-check`: it must fail **and name the
  file**. `gofmt -l` prints the parse error to stderr, nothing to stdout, and
  exits 2, so an output-only check passes a tree that does not compile. The
  reverse matters too: a deliberately invalid fixture under `testdata/`, or an
  unformatted file under `vendor/`, must **not** fail it — `gofmt -l .` walks
  both, the go tool builds neither.
- **`check-fast` (or any "tests ran" gate) counts tests, not `ok` lines.** With
  `GOFLAGS=-run=^$` inherited, `go test ./...` exits 0 and prints
  `ok  pkg [no tests to run]`; with `-bench` added the marker disappears. Ask for
  a count of `--- PASS:` lines under `-v`, or `go test -json` pass events.
- **An inherited `GOFLAGS` cannot rewrite a gate's verdict.** Put a vet finding
  in the tree and run `GOFLAGS=-json make vet`: it must fail. Under `-json`,
  `go vet` prints the findings as JSON and exits 0, and a `--- PASS:` count sees
  only JSON lines — pin `-json=false` on both.
- **`vet` and `lint` compile the tagged tests.** Break a call in a test behind a
  custom tag (`//go:build integration`) and run `make vet` and `make lint`: both
  must fail. Without `-tags` / `--build-tags` they skip the file and pass.
- **A status is captured with `|| status=$$?`, not `; status=$$?`.** Under `-e`
  (make 4.x with `.SHELLFLAGS := -euo pipefail -c`) a failing `out=$$(…)` exits
  the shell before the next statement; the target fails with only
  `Error 2` and the captured message is lost.
- **No unguarded pipelines — without relying on `pipefail`.** `curl … | sh`
  reports only `sh`'s status. `.SHELLFLAGS := -euo pipefail -c` fixes that on
  make >= 3.82 only, so a recipe must not pipe a fallible producer into a
  consumer unless it checks the producer itself (download to a file, test it,
  then run it).
- **Loops stop at the first failure.** `|| exit 1` in the body, or an
  accumulator checked after the loop. Break the *first* item and confirm the
  target fails.
- **Staleness checks compare content.** Have the generator rewrite an
  already-untracked file and confirm `make generate-check` fails; a
  status-string comparison cannot see it.
- **Aggregates fail on an empty list.** An empty module or entrypoint list means
  discovery broke, not that there was nothing to do.
- **`go env GOWORK` is handled in all three of its states.** It prints a path, or
  the empty string, or the literal string `off`. `off` is non-empty, so a bare
  emptiness test reads it as a workspace path and asks `go list -m`, which in a
  monorepo with no root `go.mod` answers with nothing at all.
- **A loop body does not end on a test.** `[ -f "$$f" ] && echo …` as the last
  command makes the loop's status that test's. Put a pre-existing deletion in
  the tree — `git ls-files --modified` lists deleted files — and confirm the
  check still passes when the generator changed nothing.
- **A check that could not run has not passed.** Break the tool on purpose
  (a bogus `GOFLAGS`, an unreadable cache) and confirm the result is
  distinguishable from a clean pass, by exit code and not only by a log line.
- **The same recipe in two places behaves the same way.** When a repo keeps a
  Makefile fragment in more than one file — a template plus a doc, a root plus a
  per-service copy — run the failure case against *each* copy. A fix applied to
  one of them leaves the others shipping the defect.

## 5) Safety and Reproducibility
- No machine-specific absolute paths.
- Commands are deterministic across local and CI.
- `run-*` targets do not pollute source directories with ad hoc binaries.
- Cleanup behavior is explicit (`clean` removes known artifacts only).
- Pure-Go cross-compilation uses `CGO_ENABLED=0` for static binaries; cgo builds keep `CGO_ENABLED=1` with a cross toolchain.

## 6) Test and Quality Parity
- `test` target uses `-race` by default (a race-free variant is provided for cgo-off / unsupported platforms). On Linux and Windows `-race` refuses to run with `CGO_ENABLED=0`; on macOS it does not, so a green race run on a Mac with cgo off says nothing about a Linux job that exports `CGO_ENABLED=0`.
- A program the reviewer's host cannot build (`//go:build linux` on a Mac) still has its `build-*` target, with `GOOS`/`GOARCH` set — `go list ./...` on that host does not list it, so a discovery step that trusted it would have dropped the target.
- `lint` target matches team standard.
- Coverage target behavior is clear (`cover`, optional `cover-check` threshold).
- `ci` target combines fmt-check + vet + lint + cover-check (+ generate-check with codegen) and mirrors the actual CI pipeline; it does not also list `test` (cover-check already runs the suite) and does not include `vuln` (network).
- `test-api-integration` (if present) sets `INTERNAL_API_INTEGRATION=1` and fails when no Integration test passed. Go prints `--- PASS` for a parent whose subtests all skipped, so a check that accepts any such line passes a run that contacted nothing.
- `fuzz` (if present) fails on an empty target list.
- `generate-check` target verifies generated code is not stale (if applicable).
- `tidy` target runs `go mod tidy` + `go mod verify` (if present).

## 7) Container and Cross-Compile (if applicable)
- `docker-build` passes `VERSION`/`COMMIT` as build args.
- Image name/tag use overridable variables (`IMAGE_NAME`, `IMAGE_TAG`).
- Cross-compile targets use `GOOS`/`GOARCH` variables, not hardcoded values.
- `PLATFORMS` variable is overridable for different deployment targets.

## 8) Tool Management
- `install-tools` target exists to bootstrap development environment.
- `check-tools` points to `install-tools` in error messages.
- Tool versions pinned in CI context (not `@latest`).

## 9) Validation Evidence
Minimum evidence:
- `make help`
- `make test`
- one representative `build-*`, then run the built binary's `--version` (confirms `-ldflags` injection reached the artifact — `make version` only echoes the Make variables)

Recommended evidence:
- `make lint`
- `make ci`
- one representative `run-*` in a safe environment
- `make cover` or `make cover-check`
- `make generate-check` (if code generation exists)

## 10) Review Output Standard
- Findings are prioritized (High → Medium → Low).
- Each finding has: `location + impact + evidence + recommendation`.
- If no issues: explicitly state "No actionable findings found" and list residual risks.