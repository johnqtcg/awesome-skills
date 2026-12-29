# Golden Makefile — Simple Project
#
# Project layout:
#   cmd/api/main.go
#   internal/...
#   go.mod
#
# Tools: golangci-lint
# No code generation, no Docker, no cross-compile, no build-tagged tests.

.DEFAULT_GOAL := help

# Make runs each recipe line in /bin/sh, where a pipeline's exit status is only
# its LAST command's — so `curl ... | sh` reports success even when the download
# failed with nothing to pipe. `pipefail` makes the pipeline fail if any stage
# does; `-u` catches typo'd variables. `.SHELLFLAGS` needs GNU make >= 3.82:
# macOS's /usr/bin/make is 3.81 and ignores it silently (no -e, no pipefail).
# So every recipe below is written to be correct both WITHOUT these flags (a
# Mac, or a recipe copied into a bash-less Makefile) and WITH them (make 4.x on
# Linux) — `-e` changes what a recipe can safely write; see fmt-check.
SHELL       := bash
.SHELLFLAGS := -euo pipefail -c

GO         := go
BIN_DIR    := bin
VERSION    ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo "dev")
COMMIT     := $(shell git rev-parse --short HEAD 2>/dev/null || echo "unknown")
SOURCE_DATE_EPOCH ?= $(shell git log -1 --format=%ct 2>/dev/null || date +%s)
BUILD_TIME := $(shell date -u -d "@$(SOURCE_DATE_EPOCH)" '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u -r "$(SOURCE_DATE_EPOCH)" '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u '+%Y-%m-%dT%H:%M:%SZ')
LDFLAGS    := $(if $(DEBUG),,-s -w) \
	-X main.version=$(VERSION) \
	-X main.commit=$(COMMIT) \
	-X main.buildTime=$(BUILD_TIME)
# -trimpath strips local filesystem paths so identical source builds identically
# regardless of checkout location (one requirement for reproducible binaries).
BUILD_FLAGS := -trimpath -ldflags "$(LDFLAGS)"

# Pinned tool version. Discover the repo's existing pin first (CI workflow /
# .golangci.version / .tool-versions), then install via the official binary
# installer below — its docs state `go install` from source is not guaranteed.
# golangci-lint tracks only the two most recent Go minor releases; keep this current.
GOLANGCI_LINT_VERSION ?= v2.15.0
GOVULNCHECK_VERSION   ?= v1.10.0

# ---------- build ----------

build-api: ## Build API binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/api ./cmd/api

build-all: build-api ## Build all binaries

# ---------- run ----------

run-api: build-api ## Run API server
	./$(BIN_DIR)/api

# ---------- quality ----------

fmt: ## Format Go source files
	$(GO) fmt ./...

# `|| status=$$?`, not `; status=$$?`: under -e a failing `out=$$(...)` exits
# the shell on the spot, and the captured parse error is never printed.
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

tidy: ## Tidy and verify module dependencies
	$(GO) mod tidy
	$(GO) mod verify

test: ## Run all tests with race detection
	$(GO) test -race ./...

test-norace: ## Run the full test suite without -race (cgo-off / platforms without race support)
	$(GO) test ./...

test-short: ## Run only quick tests (skips testing.Short()-gated cases; NOT a race-free equivalent)
	$(GO) test -short ./...

COVER_MIN ?= 80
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
	$(GO) vet -json=false ./...

lint: ## Run golangci-lint
	@command -v golangci-lint >/dev/null || \
		(echo "golangci-lint not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	golangci-lint run

# Not part of `ci`: govulncheck downloads the vulnerability database, so a local
# `make ci` would need network. CI runs it on push and on a schedule.
vuln: ## Report known vulnerabilities reachable from this module (needs network)
	@command -v govulncheck >/dev/null || \
		(echo "govulncheck not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	govulncheck ./...

# ---------- ci ----------

# No `test` here: cover-check -> cover already runs the full suite with -race,
# so listing it too would run every test twice.
ci: fmt-check vet lint cover-check ## Run full CI pipeline locally

# The gate a coding agent's Stop hook runs before the agent may declare work
# done. Faster than `ci` (no lint, no coverage profile) but no weaker on
# evidence: `go test` exits 0 when no test ran, and still prints
# `ok  pkg  [no tests to run]` when GOFLAGS carries `-run=^$` or `-skip=.` (add
# `-bench` and even that marker disappears), so an `ok` line proves nothing. `-v`
# makes every passing test print `--- PASS:`, and at least one is required. The
# per-test RUN/PASS lines are filtered from what is shown, so a failure stays in
# the last lines a Stop hook reports. `grep -c`/`-v`, never `-q`: under pipefail
# `grep -q` exits at the first match and can SIGPIPE `printf`.
# `-json=false`: an inherited GOFLAGS=-json wraps every line in JSON, so no
# `--- PASS:` line would match and a green suite would fail here.
check-fast: fmt-check vet ## Fast gate for agent Stop hooks: fmt-check, vet, race tests that actually ran
	@status=0; out=$$($(GO) test -race -count=1 -v -json=false ./... 2>&1) || status=$$?; \
	printf '%s\n' "$$out" | grep -Ev '^(=== (RUN|PAUSE|CONT|NAME) |[[:space:]]*--- (PASS|SKIP): )' || true; \
	if [ $$status -ne 0 ]; then exit $$status; fi; \
	passed=$$(printf '%s\n' "$$out" | grep -c '^--- PASS: ' || true); \
	if [ "$$passed" -eq 0 ]; then \
		echo "check-fast: go test exited 0 but no test passed - none ran (check GOFLAGS for -run/-skip) or none exist"; exit 1; \
	fi; \
	echo "check-fast: $$passed top-level tests passed"

# ---------- version ----------

version: ## Print embedded version info
	@echo "version=$(VERSION) commit=$(COMMIT) build_time=$(BUILD_TIME)"

# ---------- tools ----------

install-tools: ## Install pinned dev tools (golangci-lint via its official installer)
	@set -e; \
	script=$$(mktemp); trap 'rm -f "$$script"' EXIT; \
	curl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/$(GOLANGCI_LINT_VERSION)/install.sh -o "$$script"; \
	test -s "$$script" || { echo "installer download produced an empty file"; exit 1; }; \
	sh "$$script" -b $$(go env GOPATH)/bin $(GOLANGCI_LINT_VERSION)
	$(GO) install golang.org/x/vuln/cmd/govulncheck@$(GOVULNCHECK_VERSION)

check-tools: ## Verify required tools are installed
	@failed=0; \
	for tool in golangci-lint govulncheck; do \
		command -v $$tool >/dev/null || { echo "$$tool not found"; failed=1; }; \
	done; \
	[ $$failed -eq 0 ] || { echo "run 'make install-tools' and put $$(go env GOPATH)/bin on PATH"; exit 1; }

# ---------- clean ----------

clean: ## Remove build artifacts
	rm -rf $(BIN_DIR) coverage.out

# ---------- phony ----------

.PHONY: test-norace test-short help build-api build-all run-api \
	fmt fmt-check tidy test cover cover-check vet lint vuln \
	ci check-fast version install-tools check-tools clean

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "%-20s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
