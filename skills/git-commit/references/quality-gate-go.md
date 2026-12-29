# Quality Gate: Go

Marker: `go.mod` in the repo root (or nearest parent of staged `.go` files).

## Scope Detection

```bash
PKG_COUNT=$(go list ./... | wc -l | tr -d ' ')
CHANGED_PKGS=()   # -z reads names unescaped; the quoted array keeps each path in one piece
while IFS= read -r d; do CHANGED_PKGS+=("./$d"); done < <(
  git diff --cached --name-only -z -- '*.go' \
    | while IFS= read -r -d '' f; do dirname "$f"; done \
    | LC_ALL=C sort -u)
```

**Manifest changes are module-wide.** If the stage touches `go.mod`, `go.sum`, or `go.work*`, ignore `CHANGED_PKGS` and use the full `./...` forms below — a dependency change can affect every package, and for a manifest-only stage `CHANGED_PKGS` is empty (without a package argument `go build`/`go vet` silently run on the current directory only).

## Build

- **<= 20 packages**: `go build ./...`
- **> 20 packages**: `go build "${CHANGED_PKGS[@]}"`

## Static Analysis

- Prefer `golangci-lint run` when available and configured for the repo.
- **<= 20 packages**: `go vet ./...`
- **> 20 packages**: `go vet "${CHANGED_PKGS[@]}"` (scope to changed packages only)

## Tests

- **<= 20 packages**: `go test ./...`
- **> 20 packages**: still prefer `go test ./...` — Go caches unchanged packages
  (`ok ... (cached)`), so a full run is usually cheap, and unlike scoping to
  `CHANGED_PKGS` it **cannot miss a reverse dependency** (a package that imports a
  changed one). Scope to `CHANGED_PKGS` only when a full run is proven too slow, and
  then state explicitly that reverse-dependency tests were skipped.

Note: bash or zsh plus the POSIX utilities `dirname` and `sort` are required. On native Windows without Git Bash/WSL, list changed packages manually.
