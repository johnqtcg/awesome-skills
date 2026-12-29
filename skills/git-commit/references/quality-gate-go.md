# Quality Gate: Go

Marker: `go.mod` in the repo root (or nearest parent of staged `.go` files).

## Scope Detection

```bash
PKG_DIRS=$(go list -f '{{if .GoFiles}}{{.Dir}}{{end}}' ./...)   # what `go build` accepts by name
PKG_COUNT=$(printf '%s\n' "$PKG_DIRS" | grep -c .)
CHANGED_PKGS=() TAG_FILES=() UNMAPPED=   # -z reads names unescaped; quoted arrays keep each path in one piece
while IFS= read -r d; do
  p=$PWD/$d; TAG_FILES+=(":(glob)$d/*.go")
  if printf '%s\n' "$PKG_DIRS" | grep -qxF -- "${p%/.}"; then CHANGED_PKGS+=("./$d")
  else UNMAPPED=1; echo "UNMAPPED: ./$d"; fi
done < <(
  git diff --cached --name-only --no-renames -z -- '*.go' \
    | while IFS= read -r -d '' f; do dirname "$f"; done \
    | LC_ALL=C sort -u)
if [ "$PKG_COUNT" -le 20 ] || [ -n "$UNMAPPED" ] || [ "${#CHANGED_PKGS[@]}" -eq 0 ] \
  || ! git diff --cached --quiet -- '*go.mod' '*go.sum' 'go.work*'; then
  CHANGED_PKGS=(./...) TAG_FILES=('*.go' ':!vendor/')
fi
git grep --cached -h '^//go:build' -- "${TAG_FILES[@]}" | LC_ALL=C sort -u   # see "Files behind a build tag"
```

- **Manifest changes are module-wide.** If the stage touches `go.mod`, `go.sum`, or `go.work*`, use the full `./...` forms below — a dependency change can affect every package.
- **Empty-set rule**: an empty set or an `UNMAPPED:` directory means `./...` too. Without a package argument `go build`/`go vet` silently run on the current directory only, and a command fails when it names a deleted package (whose importers can be anywhere) or one with nothing but tests or tagged files. If the directory belongs to **another module** (a nearer `go.mod`), `./...` does not reach it: run this page there as well.

## Build

- **<= 20 packages**: `go build -o /dev/null ./...`
- **> 20 packages**: `go build -o /dev/null "${CHANGED_PKGS[@]}"`

**Keep `-o /dev/null`** (Windows: `-o NUL`): Go then compiles and links but writes no file. Without it, a selection that is one `main` package leaves an executable in the repository. `go vet` and `go test` do not replace this step: both pass a `main` package without `func main`.

## Static Analysis

- Prefer `golangci-lint run` when available and configured for the repo.
- **<= 20 packages**: `go vet ./...`
- **> 20 packages**: `go vet "${CHANGED_PKGS[@]}"` (scope to changed packages only)
- **Files behind a build tag** (`//go:build integration`) are skipped by every other command on this page, so a change that breaks them still passes. Scope Detection prints the constraint lines in use. For each: `go vet -tags=<tags> ./...`, or `go vet -tags=<tags> "${CHANGED_PKGS[@]}"` above 20 packages.
  - `<tags>` is the names on the line, separated by commas. `||` separates alternatives: run once for each (`mysql || postgres` is two runs), because both at once can fail correct code.
  - Leave out what is negated, a whole `!(…)` group included, and names Go sets itself (operating system, architecture, `unix`, `cgo`, `race`, `go1.N`). Skip an alternative with no name left, or with `ignore` or `tools` (`go vet` cannot load those files).
  - A file for another operating system stays unchecked; say so in the report.

## Tests

- **<= 20 packages**: `go test ./...`
- **> 20 packages**: still prefer `go test ./...` — Go caches unchanged packages
  (`ok ... (cached)`), so a full run is usually cheap, and unlike scoping to
  `CHANGED_PKGS` it **cannot miss a reverse dependency** (a package that imports a
  changed one). Scope to `CHANGED_PKGS` only when a full run is proven too slow, and
  then state explicitly that reverse-dependency tests were skipped.

Note: bash or zsh plus the POSIX utilities `dirname` and `sort` are required. On native Windows without Git Bash/WSL, list changed packages manually.
