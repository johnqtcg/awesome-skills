# Makefile installed into every eval workspace, both arms: the targets the pipeline's
# Stop hook (check-fast) and go-verify-lead's routing look for. The directory list comes
# from `go list`, which skips .claude/ and testdata/ the way the go command does — a bare
# `gofmt -l .` would also walk the pipeline arm's .claude/skills fixtures.
GO ?= go
DIRS = $$($(GO) list -f '{{.Dir}}' ./...)

.PHONY: fmt fmt-check vet test check-fast

fmt:
	gofmt -w $(DIRS)

fmt-check:
	@out=$$(gofmt -l $(DIRS)); if [ -n "$$out" ]; then echo "gofmt needed:"; echo "$$out"; exit 1; fi

vet:
	$(GO) vet ./...

test:
	$(GO) test -race -count=1 ./...

check-fast: fmt-check vet
