# Go Makefile Quality Guide

## 1. Target Set

Recommended baseline:
- `help`
- `fmt`, `fmt-check`
- `tidy`
- `test`
- `cover`, `cover-check`
- `vet`, `lint`
- `ci` (`fmt-check vet lint cover-check`, plus `generate-check` with codegen)
- `check-fast` (the agent Stop-hook gate: `fmt-check`, `vet`, race tests under `-v` that must print at least one top-level `--- PASS:` line — an `ok` line also appears when no test ran)
- `clean`
- `swagger` (optional)
- `generate`, `generate-check` (when `go generate` or protobuf/wire/mockgen detected)
- `install-tools`, `check-tools`

Programs only — a library-only repo has no binary, so none of these apply:
- `version`
- `build-all` plus per-binary build targets (with `-ldflags` version injection, unless the program already has its own version mechanism)
- per-binary `run-*` targets

Optional high-value additions:
- `test-api-integration` (internal API integration tests: build tag `integration`, sets the `INTERNAL_API_INTEGRATION=1` run gate, fails when no Integration test passed — the name the api-integration-test skill and CI use)
- `fuzz` (when the repo has `Fuzz*` tests: fuzz each target for `FUZZTIME` — the scheduled CI lane; seed corpora already run in `test`)
- `vuln` (govulncheck; needs network for the vulnerability database, so it is not part of `ci` — CI runs it on push and on a schedule)
- `bench` (benchmarks)
- `docker-build`, `docker-push` (when Dockerfile present)
- `build-linux`, `build-all-platforms` (when cross-platform deployment needed)

## 2. Naming Convention

Map `cmd/` directory structure to target names:
- `cmd/api/main.go` → `build-api`, `run-api`
- `cmd/<kind>/<name>/main.go` → `build-<kind>-<name>`, `run-<kind>-<name>`
- `cmd/<name>/main.go` → `build-<name>`, `run-<name>`

Keep lowercase with hyphens and no surprises.

## 3. Help Pattern

Use self-documenting help comments:

```make
help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "%-34s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
```

## 4. Build and Run Patterns

Stamp binaries with version metadata. Drive the timestamp from the commit (or `SOURCE_DATE_EPOCH`) rather than a wall-clock `date`, so the stamp is stable across rebuilds. This is **one input** to reproducibility, not a guarantee of it: byte-for-byte identical binaries also need `-trimpath` (strips local filesystem paths so the build is checkout-location-independent), a fixed toolchain version, and a clean tree. Note that `VERSION` from `git describe --dirty` varies with working-tree state, so a dirty tree is inherently non-reproducible — treat this as *"more reproducible under a fixed checkout + toolchain + SOURCE_DATE_EPOCH"*, not an absolute. Two flag caveats: `-X importpath.name` sets an **existing** package-level string var only (`-X main.version` assumes `var version string` in package `main` — discover the real import path first, a wrong one silently no-ops), and `-s -w` strips the symbol table/DWARF (release builds only). `make version` prints the *Make* variables, not what the binary embeds — verify injection by running the built binary's `--version`.

```make
GO         := go
BIN_DIR    := bin
VERSION    ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo "dev")
COMMIT     := $(shell git rev-parse --short HEAD 2>/dev/null || echo "unknown")
SOURCE_DATE_EPOCH ?= $(shell git log -1 --format=%ct 2>/dev/null || date +%s)
BUILD_TIME := $(shell date -u -d "@$(SOURCE_DATE_EPOCH)" '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u -r "$(SOURCE_DATE_EPOCH)" '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u '+%Y-%m-%dT%H:%M:%SZ')
LDFLAGS    := $(if $(DEBUG),,-s -w) -X main.version=$(VERSION) -X main.commit=$(COMMIT) -X main.buildTime=$(BUILD_TIME)   # DEBUG=1 keeps symbols/DWARF for a debug build
BUILD_FLAGS := -trimpath -ldflags "$(LDFLAGS)"   # -trimpath makes the build checkout-location-independent

build-api: ## Build API binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/api ./cmd/api

version: ## Print version variables
	@echo "version=$(VERSION) commit=$(COMMIT) build_time=$(BUILD_TIME)"
```

Run patterns:
- Option A: build then run from `bin/`.
- Option B: `go run ./cmd/...` for cleaner working tree.
- Avoid leaving ad hoc binaries in source directories.

## 5. Quality Targets

```make
fmt: ## Format Go source files
	$(GO) fmt ./...

tidy: ## Tidy and verify module dependencies
	$(GO) mod tidy
	$(GO) mod verify

test: ## Run all tests with race detection
	$(GO) test -race ./...

test-norace: ## Full test suite without -race — the race-free equivalent for cgo-off / unsupported platforms
	$(GO) test ./...

test-short: ## Quick tests only — skips testing.Short()-gated cases (a smaller set, NOT a race-free equivalent)
	$(GO) test -short ./...

cover: ## Run tests with coverage report
	$(GO) test -race -coverprofile=coverage.out ./...
	$(GO) tool cover -func=coverage.out | tail -n 1

lint: ## Run golangci-lint
	@command -v golangci-lint >/dev/null || (echo "golangci-lint not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	golangci-lint run
```

> **Why `go fmt ./...` instead of `gofmt -w $(git ls-files)`?**
> `go fmt ./...` works consistently in CI containers without a `.git` directory, uses the module-aware formatter, and avoids shell quoting issues with filenames.
> If you need fine-grained control (e.g., formatting only staged files), `gofmt -w $(git ls-files '*.go')` is acceptable but add a git-availability guard.

Coverage gate example:

```make
COVER_MIN ?= 80
cover-check: cover ## Fail if coverage below threshold
	@total=$$($(GO) tool cover -func=coverage.out | awk '/^total:/ {print $$3}' | tr -d '%'); \
	if [ -z "$$total" ]; then echo "no total line in coverage.out"; exit 1; fi; \
	awk -v c="$$total" -v min="$(COVER_MIN)" 'BEGIN { if (c + 0 < min + 0) { printf "coverage %s%% < %s%%\n", c, min; exit 1 } }'
```

> **Compatibility note — compare in awk, not `bc`.** `bc` is missing from Alpine and distroless CI
> images, and the usual `… | bc -l || echo 1` fallback then fails the gate with
> a false reason ("coverage 85% < 80%"). awk is already in the pipeline. The
> `-z` guard covers a shell without `pipefail`, where a failed `go tool cover`
> leaves `total` empty instead of stopping the recipe.

## 6. Integration Tests and Benchmarks

```make
# The custom build tags of the test files, comma-separated; `vet` and `lint` pass them.
TEST_TAGS := integration

# Invoking this target IS the opt-in, so it sets the run gate itself; the target
# environment (API_BASE_URL, TEST_TENANT_ALLOWLIST, ...) comes from the caller.
# Success needs a passing LEAF test under an Integration test: a parent PASSes when
# all of its subtests skip. -json=false: an inherited GOFLAGS=-json hides every result.
test-api-integration: ## Run internal API integration tests; fails if no Integration test passed
	@status=0; out=$$(INTERNAL_API_INTEGRATION=1 $(GO) test -json=false -tags=integration -run Integration -v -count=1 -timeout=300s ./... 2>&1) || status=$$?; \
	printf '%s\n' "$$out"; \
	if [ $$status -ne 0 ]; then exit $$status; fi; \
	verdict=$$(printf '%s\n' "$$out" | LC_ALL=C awk 'function leaf() { split(name, s, "/"); if (s[1] ~ /Integration/) { r = "ok" } else if (r == "none") { r = "other" } } BEGIN { r = "none" } /--- (PASS|FAIL|SKIP): [^ ]+ \([0-9.]+s\)$$/ { sub(/^.*[^ ] *--- /, "--- "); match($$0, /^ */); d = RLENGTH; if (name != "" && d <= depth) leaf(); depth = d; name = ($$2 == "PASS:") ? $$3 : "" } END { if (name != "") leaf(); print r }'); \
	if [ "$$verdict" != ok ]; then \
		echo "test-api-integration: go test exited 0 but no Integration test passed (every test or subtest skipped, or none ran)"; exit 1; \
	fi

bench: ## Run benchmarks (no race detector — intentionally excluded for performance accuracy)
	$(GO) test -bench=. -benchmem -run='^$$' ./...

# Seed corpora already run as ordinary tests in `test` / `cover`; this target is
# the scheduled lane that actually searches. `-fuzz` accepts exactly one target
# per invocation, so targets are listed first and fuzzed one at a time. An empty
# list fails: zero targets fuzzed must not read as "every target was fuzzed".
FUZZTIME ?= 30s
fuzz: ## Fuzz each Fuzz target for FUZZTIME (scheduled CI lane; not part of ci)
	@status=0; list=$$($(GO) test -list '^Fuzz' ./... 2>&1) || status=$$?; \
	if [ $$status -ne 0 ]; then echo "$$list"; exit $$status; fi; \
	pairs=$$(printf '%s\n' "$$list" | awk '/^Fuzz/ { n[++c] = $$1; next } /^ok / { for (i = 1; i <= c; i++) print $$2, n[i]; c = 0 }'); \
	if [ -z "$$pairs" ]; then echo "fuzz: no Fuzz targets found"; exit 1; fi; \
	printf '%s\n' "$$pairs" | while read -r pkg name; do \
		echo "fuzz: $$name in $$pkg for $(FUZZTIME)"; \
		$(GO) test -run='^$$' -fuzz="^$$name\$$" -fuzztime=$(FUZZTIME) "$$pkg" || exit 1; \
	done

cover: ## Run tests with coverage report
	$(GO) test -race -coverprofile=coverage.out ./...
	$(GO) tool cover -func=coverage.out | tail -n 1

cover-check: cover ## Fail if coverage below threshold
	@total=$$($(GO) tool cover -func=coverage.out | awk '/^total:/ {print $$3}' | tr -d '%'); \
	if [ -z "$$total" ]; then echo "no total line in coverage.out"; exit 1; fi; \
	awk -v c="$$total" -v min="$(COVER_MIN)" 'BEGIN { if (c + 0 < min + 0) { printf "coverage %s%% < %s%%\n", c, min; exit 1 } }'

# `-json=false` overrides an inherited GOFLAGS=-json (a CI job that wants JSON
# test reports): under it `go vet` prints findings as JSON and exits 0.
vet: ## Run go vet (analyzers beyond the subset `go test` already runs)
	$(GO) vet -json=false -tags=$(TEST_TAGS) ./...

lint: ## Run golangci-lint
	@command -v golangci-lint >/dev/null || \
		(echo "golangci-lint not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	golangci-lint run --build-tags=$(TEST_TAGS)

# Not part of `ci`: govulncheck downloads the vulnerability database, so a local
# `make ci` would need network. CI runs it on push and on a schedule.
vuln: ## Report known vulnerabilities reachable from this module (needs network)
	@command -v govulncheck >/dev/null || \
		(echo "govulncheck not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	govulncheck ./...
```

`-run='^$$'` matches no test name, so only benchmarks run; without it every unit
test runs first.

**Build-tagged tests.** `go vet ./...` and `golangci-lint run` skip a file whose custom tag
(`//go:build integration`) is not passed, so a change that breaks such a test still passes
`ci`. When the repo has such files, list their tags once in `TEST_TAGS` and pass them in both
targets, as above; go-ci-workflow relies on it to compile the tagged tests on every PR. When
it has none, leave out the variable and both flags, as `lint` in §5 does. Three limits,
measured on Go 1.26.1 and golangci-lint 2.16.0:

- `go vet -tags=…` replaces a `-tags` set in `GOFLAGS`, so repeat those tags in `TEST_TAGS`.
  golangci-lint adds `--build-tags` to the `run.build-tags` of its config file.
- A file behind a negated tag (`!integration`) is left out of the tagged run. If there is
  one, run both commands a second time without tags.
- Files of two tags that do not compile together (each defines `TestMain` in one package)
  need one run per tag instead of one comma-separated list.

## 7. CI and Formatting Gate

```make
# No `test`: cover-check -> cover already runs the full -race suite once.
ci: fmt-check vet lint cover-check ## Run full CI pipeline locally

# `find`, not `gofmt -l .`: gofmt walks every directory, so a deliberately invalid
# fixture under testdata/ or an unformatted file under vendor/ failed the check.
# Pruned here as the go tool skips them: testdata, vendor, and directories
# starting with `.` or `_`. `-exec ... +` batches the files (no ARG_MAX limit, no
# stdin read on a tree with no .go file) and makes find exit non-zero when gofmt does.
fmt-check: ## Check formatting (no write); fails on unformatted OR unparsable files
	@status=0; out=$$(find . \( -name testdata -o -name vendor -o -name '.?*' -o -name '_*' \) -prune \
		-o -type f -name '*.go' -exec gofmt -l {} + 2>&1) || status=$$?; \
	if [ $$status -ne 0 ]; then \
		echo "gofmt could not parse the tree (exit $$status):"; echo "$$out"; exit $$status; \
	fi; \
	if [ -n "$$out" ]; then \
		echo "gofmt needed on:"; echo "$$out"; exit 1; \
	fi
```

> **Check the files the go tool builds, not every `.go` file on disk.** `gofmt -l .` walks every directory, so it fails on a deliberately invalid fixture under `testdata/` (exit 2) and on an unformatted file under `vendor/` (exit 1) while `go vet`, `go test` and `go fmt ./...` are all clean — measured on Go 1.26.1. The recipe prunes what the go tool skips (`testdata`, `vendor`, and directories starting with `.` or `_`) and batches the rest with `find … -exec gofmt -l {} +`, which needs no git, has no `ARG_MAX` limit, never calls `gofmt` with an empty list (that would read stdin), and makes `find` exit non-zero when `gofmt` does.
>
> **Check gofmt's exit status, not only its output.** On a file that does not
> parse, `gofmt -l` prints the error to **stderr**, prints **nothing** on stdout,
> and exits **2**. A recipe written as `test -z "$(gofmt -l .)"` therefore passes
> a tree that does not even compile: the status is discarded and the empty stdout
> reads as "everything is formatted". Capture both, and branch on the status
> first. This is the general shape — any check that inspects a tool's output must
> also check whether the tool succeeded.
>
> **Capture the status with `|| status=$$?`, never `; status=$$?`.** Under
> `-e` — which `.SHELLFLAGS := -euo pipefail -c` turns on under GNU make 4.x — a
> failing `out=$$(…)` exits the shell on the spot. The recipe still fails, but
> the parse error it captured is never printed: the user sees only
> `make: *** [fmt-check] Error 2`. On macOS's make 3.81, which ignores
> `.SHELLFLAGS`, the `;` form looks fine, which is how it survives review there.

The `ci` target should mirror CI exactly so developers catch issues before push.

## 8. Code Generation

```make
generate: ## Run go generate
	$(GO) generate ./...

generate-check: ## Verify generated code is up to date (fails on codegen error; ignores unrelated pre-existing dirt)
	@set -e; \
	snapshot() { \
		git status --porcelain; \
		git diff; \
		git ls-files --modified --others --exclude-standard | LC_ALL=C sort | \
			while IFS= read -r f; do \
				if [ -f "$$f" ]; then echo "$$f $$(git hash-object "$$f")"; fi; \
			done; \
	}; \
	before="$$(snapshot)"; \
	$(MAKE) generate >/dev/null; \
	after="$$(snapshot)"; \
	if [ "$$before" != "$$after" ]; then \
		echo "generated code is stale — run 'make generate' and commit the result:"; \
		git status --porcelain; \
		echo "(files whose contents changed are listed above, or were untracked)"; \
		exit 1; \
	fi
```

> **Use `if`, not `[ -f … ] && …`, as the loop body's last command.**
> `git ls-files --modified` lists **deleted** files too, so `[ -f "$$f" ]` is
> false for them; as the last command in the loop body that makes the whole
> `while` — and therefore the pipeline, and therefore the snapshot function —
> exit non-zero, which `set -e` turns into a failed check. A repo with one
> pre-existing deletion then reports stale codegen no matter what the generator
> did. The deletion itself is still caught: `git status --porcelain` prints
> ` D path` in both snapshots, and a deletion the generator *causes* shows up
> as a difference between them.
>
> **Snapshot the contents, not just `git status`.** `git status --porcelain`
> prints the same `?? path` line no matter what an untracked file *contains*,
> and `git diff` skips untracked files entirely. So a generator that rewrites a
> file which was already untracked — the normal state of generated output in a
> repo that gitignores it, and of any first run — produces two byte-identical
> snapshots and the check passes. Hashing every modified-or-untracked file is
> what makes the comparison see content. `git hash-object` is used rather than
> `sha1sum`/`shasum` because those two are not both present on every platform,
> while git already is (this target cannot run without it).

**Whether a build should run `generate` depends on whether the output is committed:**

- **Committed** (the common case, and what the complex golden assumes): do **not**
  make `build-all` depend on `generate`. Every build would then need the
  generators installed, and could rewrite tracked files as a side effect. Gate
  staleness with `generate-check` in `ci` instead.
- **Gitignored**: the tree does not build without it, so `build-all: generate`
  is correct — and `generate-check` has nothing committed to compare against.

## 9. Container Targets

```make
IMAGE_NAME  ?= $(shell basename $(CURDIR))
IMAGE_TAG   ?= $(VERSION)

docker-build: ## Build Docker image
	docker build -t $(IMAGE_NAME):$(IMAGE_TAG) \
		--build-arg VERSION=$(VERSION) --build-arg COMMIT=$(COMMIT) .

docker-push: ## Push Docker image
	docker push $(IMAGE_NAME):$(IMAGE_TAG)
```

Ensure the Dockerfile uses `CGO_ENABLED=0` for static binaries when building inside containers.

## 10. Cross-Compilation

### Single-binary project

```make
PLATFORMS ?= linux/amd64 linux/arm64 darwin/amd64 darwin/arm64

build-linux: ## Build for Linux amd64 (static)
	@mkdir -p $(BIN_DIR)
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 $(GO) build $(BUILD_FLAGS) \
		-o $(BIN_DIR)/api-linux-amd64 ./cmd/api

build-all-platforms: ## Build for all target platforms
	@mkdir -p $(BIN_DIR)
	@for platform in $(PLATFORMS); do \
		os=$${platform%/*}; arch=$${platform#*/}; \
		echo "Building $$os/$$arch..."; \
		CGO_ENABLED=0 GOOS=$$os GOARCH=$$arch $(GO) build $(BUILD_FLAGS) \
			-o $(BIN_DIR)/api-$$os-$$arch ./cmd/api || exit 1; \
	done
```

### Multi-binary project

For projects with multiple entrypoints, list them in a variable and loop:

**Prefer explicit per-binary targets** — see the [complex-project golden
example](golden/complex-project.mk). They are easier to read, to debug, and to
run one at a time, and each gets its own exit status for free.

If you do need a loop (many entrypoints, generated target lists), pair the name
and the directory in **one** variable so the two can never drift apart, and make
the loop stop at the first failure:

```make
# name:dir pairs — one token per binary keeps the two halves in lockstep.
# Built from the discovery script's confirmed rows (see below the block).
BINARIES := api:cmd/api consumer-sync:cmd/consumer/sync cron-cleanup:cmd/cron/cleanup migrate:cmd/migrate

build-linux: ## Build all binaries for Linux amd64 (static)
	@mkdir -p $(BIN_DIR)
	@for pair in $(BINARIES); do \
		name=$${pair%%:*}; dir=$${pair#*:}; \
		echo "Building $$name from $$dir..."; \
		CGO_ENABLED=0 GOOS=linux GOARCH=amd64 $(GO) build $(BUILD_FLAGS) \
			-o $(BIN_DIR)/$$name-linux-amd64 "./$$dir" || exit 1; \
	done
```

Two things this gets right that a naive loop does not. **`|| exit 1` inside the
body**: without it the loop runs to completion and the target's status is only
the *last* iteration's, so a broken first binary is masked by a working second
one. **Paired tokens**: two parallel lists (`ENTRYPOINTS` + `ENTRYPOINT_DIRS`)
have to be indexed in step, which POSIX `sh` cannot do cleanly — attempts to
fake it with `head -n 1` silently build the same directory every time.

Build `BINARIES` from `scripts/discover_go_entrypoints.sh`. It prints five tab-separated
columns (`kind name target_name dir confidence`), not the list itself; take only
`confirmed` rows, since a `candidate` is a filename guess:

```sh
bash <skill-dir>/scripts/discover_go_entrypoints.sh . \
  | awk -F'\t' '$5 == "confirmed" {printf "%s%s:%s", sep, $3, $4; sep=" "} END {print ""}'
# → api:cmd/api consumer-sync:cmd/consumer/sync migrate:cmd/migrate
```

## 11. Tool Installation

Pin versions for CI reproducibility. Use `@latest` only in local development convenience targets.

Tool-version strategy, in order:
1. **Discover an existing pin first** — a CI workflow (`.github/workflows/*`), `.golangci.version`, or `.tool-versions` (asdf/mise). Match it; do not invent a version.
2. **golangci-lint is now v2** — module path `github.com/golangci/golangci-lint/v2/cmd/golangci-lint`. It tracks only the **two most recent Go minor releases**, so a stale pin can be incompatible with a newer toolchain — keep it current.
3. **Prefer the official binary installer** — golangci-lint's docs state a `go install` from source is *not guaranteed* to work, so install the released binary. `go install` remains fine for tools that ship no installer (swag, mockgen).
4. **Fetch the installer from the binary's own tag** — `…/golangci-lint/$(GOLANGCI_LINT_VERSION)/install.sh`, never `HEAD`. Pinning the version argument while downloading whatever `HEAD/install.sh` is today pins the binary and leaves the script that fetches it mutable. `go-ci-workflow` has CI call `make install-tools`, so this URL is what CI runs too.

```make
# Discover the repo's pin first; golangci-lint supports only the latest two Go minors.
GOLANGCI_LINT_VERSION ?= v2.15.0
GOVULNCHECK_VERSION   ?= v1.10.0
SWAG_VERSION          ?= v1.16.4

install-tools: ## Install pinned dev tools (golangci-lint via its official installer)
	@set -e; \
	script=$$(mktemp); trap 'rm -f "$$script"' EXIT; \
	curl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/$(GOLANGCI_LINT_VERSION)/install.sh -o "$$script"; \
	test -s "$$script" || { echo "installer download produced an empty file"; exit 1; }; \
	sh "$$script" -b $$(go env GOPATH)/bin $(GOLANGCI_LINT_VERSION)
	go install github.com/swaggo/swag/cmd/swag@$(SWAG_VERSION)
	go install golang.org/x/vuln/cmd/govulncheck@$(GOVULNCHECK_VERSION)

check-tools: ## Verify required tools are installed
	@failed=0; \
	for tool in golangci-lint swag govulncheck; do \
		command -v $$tool >/dev/null || { echo "$$tool not found"; failed=1; }; \
	done; \
	[ $$failed -eq 0 ] || { echo "run 'make install-tools' and put $$(go env GOPATH)/bin on PATH"; exit 1; }
```

`install-tools` puts every tool in `$(go env GOPATH)/bin`. If that directory is
not on `PATH`, a fresh install still reads as "not found" — the messages above
say so instead of sending the user back to `install-tools` in a loop.

**Go 1.24+ can pin tools in `go.mod` instead.** `go get -tool <pkg>@<version>`
adds a `tool` line, and `go tool <name>` runs exactly that version — no
`install-tools` step, nothing on `PATH`, and the pin is reviewed with every other
dependency. Measured on Go 1.26.1: `go mod edit -tool=example.com/t/cmd/hello`
then `go tool hello` ran it. Recipes then call `go tool swag init …` rather than
`swag`. Two limits: the tool's dependencies join the module graph (a heavy tool
can force upgrades on your own dependencies), and golangci-lint should stay on
its official binary install, as point 3 above says. Gate it on the toolchain
that runs `make` (`go version`), not only on the `go` directive.

## 12. Robustness Rules

- `SHELL := bash` + `.SHELLFLAGS := -euo pipefail -c` takes effect only on GNU
  make >= 3.82. macOS's `/usr/bin/make` is 3.81 and ignores `.SHELLFLAGS`
  without a warning. Write every recipe to be correct **both** without the flags
  (no `pipefail`: check each stage's status yourself) **and** with them (`-e`:
  capture a status with `|| status=$$?`, never `; status=$$?`). Test on both, or
  force the flags with a wrapper `SHELL` that execs `bash -euo pipefail "$@"`.
- Define `.PHONY` for non-file targets.
- Use variables for repeated commands and paths.
- Check optional tool presence with clear errors.
- Keep shell fragments short and readable.
- Keep commands reproducible across local and CI.

## 13. Anti-Patterns

- Target names not matching `cmd` layout.
- `run-*` leaving binaries around without cleanup.
- Hidden assumptions about local paths or OS-specific tools.
- Overly dynamic Make metaprogramming that reduces readability.
- Missing `help` descriptions.
- Build targets without `-ldflags` version injection — in a program that has no version mechanism of its own (a library has no build targets; a repo that stamps versions another way is not missing anything).
- `ci` target that diverges from actual CI pipeline.
- Generated code not checked for staleness before build.
- Hardcoded `GOOS/GOARCH` without variable override.
- `install-tools` using unpinned `@latest` in production CI (pin versions for reproducibility).
- Test targets missing `-race` entirely — the default `test` should use it. Provide `test-norace` (`go test ./...`, full suite, no race) as the race-free equivalent for cgo-off / unsupported platforms; `test-short` is a *smaller* quick set, not a substitute for it.
- Pure-Go cross-compilation without `CGO_ENABLED=0` (cgo builds need `CGO_ENABLED=1` + a cross toolchain).

## 14. Validation Matrix

Minimum:
- `make help`
- `make test`
- programs only: one `build-*`, then run the built binary's `--version` to confirm the `-X` values reached the artifact (`make version` only echoes the Make variables, not what the binary embeds)

Recommended:
- `make lint`
- `make ci`
- one `run-*` in a safe environment
- `make cover` or `make cover-check`
- `make generate-check` (if code generation exists)

## 15. Backward Compatibility (for Refactors)

- Avoid removing existing targets unless explicitly requested.
- If renaming a target, keep a compatibility alias for at least one transition period.
- Preserve commonly used entry points (for example: `build`, `test`, `lint`, `clean`) unless there is a strong reason not to.
- Document any intentional breaking changes in the output summary.