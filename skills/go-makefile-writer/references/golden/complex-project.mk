# Golden Makefile — Complex Project
#
# Project layout:
#   cmd/api/main.go
#   cmd/consumer/sync/main.go
#   cmd/consumer/notify/main.go
#   cmd/cron/cleanup/main.go
#   cmd/migrate/main.go
#   internal/...
#   go.mod, Dockerfile, docker-compose.yml
#
# Tools: golangci-lint, swag, mockgen
# Features: code generation, Docker, cross-compilation, build-tagged tests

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

# Container
IMAGE_NAME  ?= $(shell basename $(CURDIR))
IMAGE_TAG   ?= $(VERSION)

# Cross-compilation target for build-linux: `make build-linux LINUX_ARCH=arm64`.
LINUX_ARCH ?= amd64

# Pinned tool versions. golangci-lint: discover the repo's existing pin first
# (CI workflow / .golangci.version / .tool-versions), then install via the official
# binary installer below — its docs state `go install` from source is not guaranteed.
# golangci-lint tracks only the two most recent Go minor releases; keep this current.
GOLANGCI_LINT_VERSION ?= v2.15.0
GOVULNCHECK_VERSION   ?= v1.10.0
SWAG_VERSION          ?= v1.16.4
MOCKGEN_VERSION       ?= v0.5.0

# Coverage threshold
COVER_MIN ?= 80

# The custom build tags of the test files, comma-separated (`integration,e2e`).
# `vet` and `lint` pass them: a file whose tag is not passed is skipped, so a
# change that breaks that test would still pass `ci`. `:=`, not `?=`: a TEST_TAGS
# in the environment must not change what the gate compiles.
# No tagged test file in the repo: leave out the variable and both flags.
TEST_TAGS := integration

# ---------- build ----------

build-api: ## Build API binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/api ./cmd/api

build-consumer-sync: ## Build consumer-sync binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/consumer-sync ./cmd/consumer/sync

build-consumer-notify: ## Build consumer-notify binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/consumer-notify ./cmd/consumer/notify

build-cron-cleanup: ## Build cron-cleanup binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/cron-cleanup ./cmd/cron/cleanup

build-migrate: ## Build migrate binary
	@mkdir -p $(BIN_DIR)
	$(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/migrate ./cmd/migrate

build-all: build-api build-consumer-sync build-consumer-notify build-cron-cleanup build-migrate ## Build all binaries

# ---------- run ----------

run-api: build-api ## Run API server
	./$(BIN_DIR)/api

run-consumer-sync: build-consumer-sync ## Run consumer-sync
	./$(BIN_DIR)/consumer-sync

run-consumer-notify: build-consumer-notify ## Run consumer-notify
	./$(BIN_DIR)/consumer-notify

run-cron-cleanup: build-cron-cleanup ## Run cron-cleanup
	./$(BIN_DIR)/cron-cleanup

run-migrate: build-migrate ## Run database migration
	./$(BIN_DIR)/migrate

# ---------- cross-compile ----------

build-linux: ## Build all binaries for Linux, LINUX_ARCH (default amd64), static
	@mkdir -p $(BIN_DIR)
	CGO_ENABLED=0 GOOS=linux GOARCH=$(LINUX_ARCH) $(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/api-linux-$(LINUX_ARCH) ./cmd/api
	CGO_ENABLED=0 GOOS=linux GOARCH=$(LINUX_ARCH) $(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/consumer-sync-linux-$(LINUX_ARCH) ./cmd/consumer/sync
	CGO_ENABLED=0 GOOS=linux GOARCH=$(LINUX_ARCH) $(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/consumer-notify-linux-$(LINUX_ARCH) ./cmd/consumer/notify
	CGO_ENABLED=0 GOOS=linux GOARCH=$(LINUX_ARCH) $(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/cron-cleanup-linux-$(LINUX_ARCH) ./cmd/cron/cleanup
	CGO_ENABLED=0 GOOS=linux GOARCH=$(LINUX_ARCH) $(GO) build $(BUILD_FLAGS) -o $(BIN_DIR)/migrate-linux-$(LINUX_ARCH) ./cmd/migrate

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

# ---------- code generation ----------

swagger: ## Generate Swagger docs
	@command -v swag >/dev/null || (echo "swag not found on PATH; run 'make install-tools' and put $$(go env GOPATH)/bin on PATH" && exit 1)
	swag init -g cmd/api/main.go -o docs

generate: ## Run all code generation (go generate + swagger)
	$(GO) generate ./...
	$(MAKE) swagger

# `git status --porcelain` reports an untracked file as the same `?? path` line
# no matter how its CONTENTS change, and `git diff` skips untracked files
# entirely — so a generator that rewrote an already-untracked file used to pass
# this check. Hashing every modified-or-untracked file closes that hole, and
# `git hash-object` needs no external checksum tool (shasum/sha1sum differ
# across platforms).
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

# ---------- ci ----------

# No `test` here: cover-check -> cover already runs the full suite with -race,
# so listing it too would run every test twice.
ci: fmt-check vet lint cover-check generate-check ## Run full CI pipeline locally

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

# ---------- container ----------

docker-build: ## Build Docker image
	docker build -t $(IMAGE_NAME):$(IMAGE_TAG) \
		--build-arg VERSION=$(VERSION) --build-arg COMMIT=$(COMMIT) .

docker-push: ## Push Docker image to registry
	docker push $(IMAGE_NAME):$(IMAGE_TAG)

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
	$(GO) install github.com/swaggo/swag/cmd/swag@$(SWAG_VERSION)
	$(GO) install go.uber.org/mock/mockgen@$(MOCKGEN_VERSION)
	$(GO) install golang.org/x/vuln/cmd/govulncheck@$(GOVULNCHECK_VERSION)

check-tools: ## Verify required tools are installed
	@failed=0; \
	for tool in golangci-lint swag mockgen govulncheck; do \
		command -v $$tool >/dev/null || { echo "$$tool not found"; failed=1; }; \
	done; \
	[ $$failed -eq 0 ] || { echo "run 'make install-tools' and put $$(go env GOPATH)/bin on PATH"; exit 1; }

# ---------- clean ----------

clean: ## Remove build artifacts (generated files only — never hand-written docs)
	rm -rf $(BIN_DIR) coverage.out
	rm -f docs/docs.go docs/swagger.json docs/swagger.yaml

# ---------- phony ----------

.PHONY: test-short help \
	build-api build-consumer-sync build-consumer-notify build-cron-cleanup build-migrate build-all \
	run-api run-consumer-sync run-consumer-notify run-cron-cleanup run-migrate \
	build-linux \
	fmt fmt-check tidy test test-norace test-api-integration bench fuzz cover cover-check vet lint vuln \
	swagger generate generate-check \
	ci check-fast docker-build docker-push \
	version install-tools check-tools clean

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "%-28s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
