#!/usr/bin/env bash
#
# discover_doc_scope.sh — deterministic scope discovery for the `update-doc` skill.
#
# Answers the four questions the skill must resolve before editing any document:
#   1. which files actually changed (worktree, staged, untracked, and base..HEAD)
#   2. what language dominates the repository
#   3. which command source is authoritative (Makefile > task runner > package
#      scripts > native toolchain > CI)
#   4. what documentation and doc-CI already exist
#
# Deliberately does NOT use `set -e`. Every probe here is expected to come back
# empty on some legitimate repository shape — an absent Makefile is a finding to
# report, not a reason to abort. A `set -e` runner would die on the first empty
# probe and report nothing at all.
#
# Usage: discover_doc_scope.sh [--base <ref>] [--repo <path>]
#
# Exit codes:
#   0  report emitted (always terminated by the `=== END ===` sentinel)
#   3  usage error — no report emitted
#
# A caller must treat the run as successful only when exit status is 0 AND the
# final line is `=== END ===`. A truncated report means the script died midway.

set -uo pipefail

BASE_REF=""
REPO_PATH="."

while [ $# -gt 0 ]; do
  case "$1" in
    --base)
      [ $# -ge 2 ] || { echo "error: --base needs a value" >&2; exit 3; }
      BASE_REF="$2"; shift 2 ;;
    --repo)
      [ $# -ge 2 ] || { echo "error: --repo needs a value" >&2; exit 3; }
      REPO_PATH="$2"; shift 2 ;;
    -h|--help)
      echo "Usage: discover_doc_scope.sh [--base <ref>] [--repo <path>]"; exit 0 ;;
    *)
      echo "error: unknown argument: $1" >&2; exit 3 ;;
  esac
done

cd "$REPO_PATH" 2>/dev/null || { echo "error: cannot enter $REPO_PATH" >&2; exit 3; }

# Count lines without depending on `wc`'s platform-specific leading whitespace.
count_lines() { awk 'END { print NR }'; }

exists() { [ -e "$1" ]; }

# Extensions that count as source. Shared by language detection and by the
# NEW_SOURCE calculation so the two can never disagree about what "a source
# file" means.
SOURCE_EXT_RE='^(go|py|js|jsx|ts|tsx|java|kt|rb|rs|cs|php|swift|scala)$'

only_source_files() {
  # Filter a newline-separated path list down to source files.
  grep -v '^$' | while IFS= read -r path; do
    ext="${path##*.}"
    case "$path" in
      *.*) printf '%s\n' "$ext" | grep -qE "$SOURCE_EXT_RE" && printf '%s\n' "$path" ;;
    esac
  done
}

TAB="$(printf '\t')"

# json_paths <file> — walk a JSON document character by character, tracking
# whether we are inside a string, and print:
#   K<TAB><object path><TAB><key>       for every object key
#   A<TAB><array path><TAB><string>     for every string element of an array
# The top-level object's path is empty; `"scripts": {...}` has path "/scripts".
#
# Every earlier reader here scanned forward to the first `}` or `]`. Script
# values routinely contain both — `prettier --write "src/**/*.{ts,tsx}"` — so the
# scan stopped inside a value and every script after it vanished, turning a real
# `npm run build` into `build: NOT_FOUND`. Braces inside strings must not count.
json_paths() {
  [ -f "$1" ] || return 0
  awk '
    { buf = buf $0 "\n" }
    END {
      n = length(buf); depth = 0; i = 1
      while (i <= n) {
        c = substr(buf, i, 1)
        if (c == "\"") {
          s = ""; i++
          while (i <= n) {
            c = substr(buf, i, 1)
            if (c == "\\") { s = s substr(buf, i + 1, 1); i += 2; continue }
            if (c == "\"") break
            s = s c; i++
          }
          i++
          if (depth > 0 && type[depth] == "o" && want_key[depth]) {
            printf "K\t%s\t%s\n", path[depth], s
            key[depth] = s
          } else if (depth > 0 && type[depth] == "a") {
            printf "A\t%s\t%s\n", path[depth], s
          }
          continue
        }
        if (c == "{" || c == "[") {
          up = depth; depth++
          type[depth] = (c == "{") ? "o" : "a"
          if (up == 0) path[depth] = ""
          else if (type[up] == "o") path[depth] = path[up] "/" key[up]
          else path[depth] = path[up] "/[]"
          want_key[depth] = 1
        } else if (c == "}" || c == "]") {
          if (depth > 0) depth--
        } else if (c == ":") {
          if (depth > 0) want_key[depth] = 0
        } else if (c == ",") {
          if (depth > 0 && type[depth] == "o") want_key[depth] = 1
        }
        i++
      }
    }' "$1" 2>/dev/null
}

# json_keys <file> <object path> — keys of one object, e.g. "/scripts".
json_keys() {
  json_paths "$1" | awk -F "$TAB" -v p="$2" '$1 == "K" && $2 == p { print $3 }'
}

# ----------------------------------------------------------------------------
# repo
# ----------------------------------------------------------------------------
echo "=== SECTION: repo ==="

IS_GIT=no
if git rev-parse --git-dir >/dev/null 2>&1; then
  IS_GIT=yes
fi

if [ "$IS_GIT" = yes ]; then
  echo "STATUS: OK"
  echo "ROOT: $(git rev-parse --show-toplevel 2>/dev/null)"
  head_sha="$(git rev-parse --short HEAD 2>/dev/null)"
  echo "HEAD: ${head_sha:-NONE}"
else
  # Not a failure. The skill has a documented degraded path: fall back to
  # explicit file evidence when no git range is available.
  echo "STATUS: DEGRADED_NO_GIT"
  echo "ROOT: $(pwd)"
  echo "HEAD: NONE"
fi
echo

# ----------------------------------------------------------------------------
# diff_scope — four independent sources
# ----------------------------------------------------------------------------
echo "=== SECTION: diff_scope ==="

emit_source() {
  # emit_source <label> <payload>
  local label="$1" payload="$2" n=0
  if [ -n "$payload" ]; then
    n="$(printf '%s\n' "$payload" | count_lines)"
  fi
  echo "SOURCE $label: $n"
  if [ -n "$payload" ]; then
    printf '%s\n' "$payload" | sed 's/^/  /'
  fi
}

if [ "$IS_GIT" = yes ]; then
  if [ -z "$BASE_REF" ]; then
    for candidate in origin/HEAD origin/main origin/master main master; do
      if git rev-parse --verify --quiet "$candidate" >/dev/null 2>&1; then
        BASE_REF="$candidate"
        break
      fi
    done
  fi

  if [ -n "$BASE_REF" ] && git rev-parse --verify --quiet "$BASE_REF" >/dev/null 2>&1; then
    echo "BASE_REF: $BASE_REF"
    # On the default branch after a commit is pushed, origin/HEAD already
    # contains HEAD, so `<base>...HEAD` is empty by construction: the committed
    # change the user is asking about is outside every source. Say so, rather
    # than let an empty range read as "nothing changed".
    if git merge-base --is-ancestor HEAD "$BASE_REF" >/dev/null 2>&1; then
      echo "HEAD_IN_BASE: yes"
    else
      echo "HEAD_IN_BASE: no"
    fi
  else
    # Shallow clone, detached CI checkout, or a repo with no upstream. The
    # base..HEAD source is unavailable; the other three still are.
    echo "BASE_REF: NOT_RESOLVED"
    BASE_REF=""
  fi

  worktree="$(git diff --name-only 2>/dev/null)"
  staged="$(git diff --cached --name-only 2>/dev/null)"
  untracked="$(git ls-files --others --exclude-standard 2>/dev/null)"
  base_range=""
  staged_added=""
  base_added=""
  if [ -n "$BASE_REF" ]; then
    base_range="$(git diff --name-only "${BASE_REF}...HEAD" 2>/dev/null)"
    base_added="$(git diff --name-only --diff-filter=A "${BASE_REF}...HEAD" 2>/dev/null)"
  fi
  staged_added="$(git diff --cached --name-only --diff-filter=A 2>/dev/null)"
  # Deletions, with rename detection off so a moved file's OLD path counts:
  # docs that cite it are stale either way. A path that exists again on disk
  # (deleted then re-created) is not gone.
  deleted="$( {
      git diff --name-only --no-renames --diff-filter=D 2>/dev/null
      git diff --cached --name-only --no-renames --diff-filter=D 2>/dev/null
      [ -n "$BASE_REF" ] && \
        git diff --name-only --no-renames --diff-filter=D "${BASE_REF}...HEAD" 2>/dev/null
    } | grep -v '^$' | sort -u | while IFS= read -r path; do
        [ -e "$path" ] || printf '%s\n' "$path"
      done )"

  emit_source worktree    "$worktree"
  emit_source staged      "$staged"
  emit_source untracked   "$untracked"
  emit_source base_range  "$base_range"

  all="$(printf '%s\n%s\n%s\n%s\n' "$worktree" "$staged" "$untracked" "$base_range" \
        | grep -v '^$' | sort -u)"
  total=0
  [ -n "$all" ] && total="$(printf '%s\n' "$all" | count_lines)"
  echo "TOTAL_UNIQUE: $total"
  if [ -n "$all" ]; then
    printf '%s\n' "$all" | sed 's/^/  /'
  fi

  # `git diff --name-only` reports adds and modifications identically, so the
  # union above cannot answer "did this change introduce a new source file?" —
  # the question the lightweight/full output-mode rule turns on. Recompute it
  # from adds only: untracked files, staged adds, and base-range adds.
  # A file added on the branch and later moved or removed is not a new file
  # now; listing a path that does not exist sends the reader nowhere.
  new_source="$(printf '%s\n%s\n%s\n' "$untracked" "$staged_added" "$base_added" \
        | only_source_files | sort -u | while IFS= read -r path; do
            [ -e "$path" ] && printf '%s\n' "$path"
          done)"
  new_count=0
  [ -n "$new_source" ] && new_count="$(printf '%s\n' "$new_source" | count_lines)"
  echo "NEW_SOURCE: $new_count"
  if [ -n "$new_source" ]; then
    printf '%s\n' "$new_source" | sed 's/^/  /'
  fi

  # The mirror of NEW_SOURCE. Removing a worker or an endpoint leaves docs that
  # describe something that no longer exists, and only a deletion says so; in
  # the union above it looks exactly like an edit.
  deleted_source="$(printf '%s\n' "$deleted" | only_source_files | sort -u)"
  deleted_count=0
  [ -n "$deleted_source" ] && deleted_count="$(printf '%s\n' "$deleted_source" | count_lines)"
  echo "DELETED_SOURCE: $deleted_count"
  if [ -n "$deleted_source" ]; then
    printf '%s\n' "$deleted_source" | sed 's/^/  /'
  fi

  if [ "$total" -eq 0 ]; then echo "SCOPE: EMPTY"; else echo "SCOPE: CHANGES"; fi

  # The mechanical half of output-mode Rule 2, decided here rather than left to
  # the agent. In a live run the agent saw `NEW_SOURCE: 1`, reasoned "only one
  # section changes", and chose lightweight anyway. A prose rule competes with
  # the agent's sense of how big the change is; a verdict line does not.
  if [ "$new_count" -gt 0 ] || [ "$deleted_count" -gt 0 ]; then
    echo "LIGHTWEIGHT_ALLOWED: no (NEW_SOURCE: $new_count, DELETED_SOURCE: $deleted_count)"
  else
    echo "LIGHTWEIGHT_ALLOWED: maybe (the other Rule 2 conditions decide)"
  fi
else
  echo "BASE_REF: NOT_RESOLVED"
  emit_source worktree ""
  emit_source staged ""
  emit_source untracked ""
  emit_source base_range ""
  echo "TOTAL_UNIQUE: 0"
  echo "NEW_SOURCE: 0"
  echo "DELETED_SOURCE: 0"
  # Without git nothing is known about what changed; that is not "no change".
  echo "SCOPE: UNKNOWN"
  echo "LIGHTWEIGHT_ALLOWED: no (scope unknown without git)"
  untracked=""
fi
echo

# ----------------------------------------------------------------------------
# language
# ----------------------------------------------------------------------------
echo "=== SECTION: language ==="

if [ "$IS_GIT" = yes ]; then
  # `git ls-files` alone lists only TRACKED files. A brand-new module that has
  # not been added yet would then be discovered by the diff scope but invisible
  # to language detection — so DOMINANT would keep pointing at the old language
  # and the wrong evidence-command block would be loaded for the very change
  # being documented. Union in the untracked set.
  file_list="$(printf '%s\n%s\n' "$(git ls-files 2>/dev/null)" "$untracked" \
    | grep -v '^$' | sort -u)"
else
  file_list="$(find . -type f -not -path '*/.git/*' 2>/dev/null | sed 's|^\./||')"
fi

ext_counts="$(printf '%s\n' "$file_list" \
  | sed -n 's/.*\.\([A-Za-z0-9_]*\)$/\1/p' \
  | grep -E "$SOURCE_EXT_RE" \
  | sed -e 's/^jsx$/js/' -e 's/^tsx$/ts/' \
  | sort | uniq -c | sort -rn)"

DOMINANT=GENERIC
if [ -n "$ext_counts" ]; then
  top_ext="$(printf '%s\n' "$ext_counts" | head -1 | awk '{print $2}')"
  case "$top_ext" in
    go)      DOMINANT=go ;;
    py)      DOMINANT=python ;;
    js|ts)   DOMINANT=node ;;
    java|kt) DOMINANT=java ;;
    rs)      DOMINANT=rust ;;
    rb)      DOMINANT=ruby ;;
    cs)      DOMINANT=csharp ;;
    *)       DOMINANT=GENERIC ;;
  esac
fi
echo "DOMINANT: $DOMINANT"
echo "COUNTS:"
if [ -n "$ext_counts" ]; then
  printf '%s\n' "$ext_counts" | awk '{print "  " $2 " " $1}'
else
  echo "  (none)"
fi

# A repo is polyglot when a second language holds a meaningful share. Doc
# structure for a polyglot monorepo differs from a single-language service, so
# this is a routing input, not trivia.
POLYGLOT=no
if [ -n "$ext_counts" ]; then
  langs_over_10pct="$(printf '%s\n' "$ext_counts" | awk '
    { c[NR] = $1; e[NR] = $2; total += $1 }
    END { n = 0; for (i = 1; i <= NR; i++) if (total > 0 && c[i] * 10 >= total) n++; print n }')"
  [ "${langs_over_10pct:-0}" -ge 2 ] && POLYGLOT=yes
fi
echo "POLYGLOT: $POLYGLOT"
echo

# ----------------------------------------------------------------------------
# command_sources — priority order, highest first
# ----------------------------------------------------------------------------
echo "=== SECTION: command_sources ==="

PRIMARY=NONE
note_source() {
  # note_source <kind> <path>
  echo "  $1: $2"
  [ "$PRIMARY" = NONE ] && PRIMARY="$1"
}

found_any=no
for f in Makefile makefile GNUmakefile; do
  if exists "$f"; then note_source makefile "$f"; found_any=yes; break; fi
done
for f in Taskfile.yml Taskfile.yaml; do
  if exists "$f"; then note_source taskfile "$f"; found_any=yes; break; fi
done
for f in justfile Justfile .justfile; do
  if exists "$f"; then note_source justfile "$f"; found_any=yes; break; fi
done
if exists package.json; then
  if json_keys package.json "" | grep -qx scripts; then
    note_source package-scripts package.json; found_any=yes
  fi
fi
for f in go.mod Cargo.toml pyproject.toml pom.xml build.gradle build.gradle.kts Gemfile; do
  if exists "$f"; then note_source native "$f"; found_any=yes; fi
done
ci_files="$(ls .github/workflows/*.yml .github/workflows/*.yaml 2>/dev/null; \
            ls .gitlab-ci.yml Jenkinsfile 2>/dev/null)"
if [ -n "$ci_files" ]; then
  printf '%s\n' "$ci_files" | while IFS= read -r f; do
    [ -n "$f" ] && echo "  ci: $f"
  done
  [ "$PRIMARY" = NONE ] && PRIMARY=ci
  found_any=yes
fi
[ "$found_any" = no ] && echo "  (none)"
echo "PRIMARY: $PRIMARY"

# ---------------------------------------------------------------------------
# Command-level resolution.
#
# PRIMARY answers "which wrapper does this repo mostly use". It cannot answer
# "where is the install command defined", which is what a document actually
# needs: a Makefile holding only a `lint` target still makes PRIMARY=makefile
# while `npm run build` remains the only real build command. Resolve each
# documentation-relevant command kind independently, walking the same priority
# ladder and reporting the first source that genuinely defines it.
# ---------------------------------------------------------------------------

# A rule line names one or more targets before a single or double colon. An
# assignment also has a colon right after the name (`LINT := golangci-lint`,
# `X ::= y`, `X :::= y`), and reading it as a target turned a variable into
# `make LINT`.
list_make_targets() {
  [ -f "$1" ] || return 0
  grep -E '^[a-zA-Z0-9_][a-zA-Z0-9_.-]*([[:space:]]+[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*[[:space:]]*(:([^:=]|$)|::([^:=]|$))' \
      "$1" 2>/dev/null \
    | sed -E 's/[[:space:]]*:.*//' | tr -s ' \t' '\n\n' | grep -v '^$' | sort -u
}

# just recipes take parameters (`test *ARGS:`, `deploy env='dev':`), and `:=`
# is just's assignment, as in make. Keep the recipe name only.
list_just_recipes() {
  [ -f "$1" ] || return 0
  sed -nE 's/^@?([A-Za-z0-9_][A-Za-z0-9_-]*)([[:space:]][^:]*)?:([^=].*)?$/\1/p' "$1" 2>/dev/null \
    | sort -u
}

list_pkg_scripts() {
  json_keys "$1" "/scripts" | grep -v '^$' | sort -u
}

# Task names are the keys one level under `tasks:`, at whatever indent the file
# uses. Assuming two spaces made a four-space Taskfile report no tasks at all.
# Names may be namespaced (`docker:build`) or quoted.
list_taskfile_tasks() {
  [ -f "$1" ] || return 0
  awk '
    /^tasks:[[:space:]]*(#.*)?$/ { t = 1; ind = -1; next }
    !t { next }
    /^[[:space:]]*(#.*)?$/ { next }
    {
      n = 0
      while (substr($0, n + 1, 1) == " ") n++
      if (n == 0) { t = 0; next }
      if (ind < 0) ind = n
      if (n != ind) next
      line = substr($0, n + 1)
      if (match(line, /^"[^"]+":/)) { print substr(line, 2, RLENGTH - 3); next }
      if (match(line, /^[A-Za-z0-9_.:-]+:([[:space:]]|$)/)) {
        k = substr(line, 1, RLENGTH)
        sub(/:[[:space:]]*$/, "", k)
        print k
      }
    }' "$1" 2>/dev/null | sort -u
}

# Per-directory target inventories. Resolution runs against a directory so the
# root and each workspace module go through the identical ladder — a module with
# its own Makefile must not be labelled "makefile" wholesale, which would
# reintroduce the repo-level PRIMARY problem one level down.
collect_targets_for() {
  d="$1"
  DIR_MK="$(for f in Makefile makefile GNUmakefile; do list_make_targets "$d/$f"; done)"
  DIR_TASK="$(for f in Taskfile.yml Taskfile.yaml; do list_taskfile_tasks "$d/$f"; done)"
  DIR_JUST="$(for f in justfile Justfile .justfile; do list_just_recipes "$d/$f"; done)"
  DIR_PKG="$(list_pkg_scripts "$d/package.json")"
}

# up_dirs <dir> — the directory, then each parent up to the repo root ".".
up_dirs() {
  local dir="$1"
  while :; do
    printf '%s\n' "$dir"
    [ "$dir" = "." ] && return
    case "$dir" in */*) dir="${dir%/*}" ;; *) dir="." ;; esac
  done
}

# lock_manager <dir> <lockfile=manager>... — the manager named by the nearest
# lockfile, walking up from <dir>. A workspace keeps ONE lockfile at its root;
# looking only inside the member reported `npm run build` for a pnpm member.
lock_manager() {
  local start="$1"; shift
  up_dirs "$start" | while IFS= read -r dir; do
    for pair in "$@"; do
      [ -f "$dir/${pair%%=*}" ] && echo "${pair#*=}"
    done
  done | head -1
}

NODE_LOCKS="pnpm-lock.yaml=pnpm yarn.lock=yarn bun.lockb=bun bun.lock=bun package-lock.json=npm"
PY_LOCKS="uv.lock=uv poetry.lock=poetry pdm.lock=pdm Pipfile.lock=pipenv"

# The lockfile names the package manager. Reporting `npm run build` for a repo
# with a pnpm-lock.yaml is a fabricated command, not a stylistic choice.
# The lists are word-split on purpose: each word is one lockfile=manager pair.
node_runner_for() {
  case "$(lock_manager "$1" $NODE_LOCKS)" in
    pnpm) echo "pnpm run" ;;
    yarn) echo "yarn" ;;
    bun)  echo "bun run" ;;
    *)    echo "npm run" ;;   # npm lockfile, or none: npm ships with Node
  esac
}

node_install_for() {
  # No lockfile: the manager is genuinely unknown. Emit nothing so the kind
  # falls through to NOT_FOUND rather than guessing npm.
  local m
  m="$(lock_manager "$1" $NODE_LOCKS)"
  [ -n "$m" ] && echo "$m install"
}

# A Python lockfile names the environment manager the same way, and a bare
# `pytest` is not what a uv or poetry project runs: its dependencies live in
# the managed environment, so the documented command is `uv run pytest`.
python_runner_prefix() {
  local m
  m="$(lock_manager "$1" $PY_LOCKS)"
  [ -n "$m" ] && printf '%s run ' "$m"
}

python_install_for() {
  case "$(lock_manager "$1" $PY_LOCKS)" in
    uv)     echo "uv sync" ;;
    poetry) echo "poetry install" ;;
    pdm)    echo "pdm install" ;;
    pipenv) echo "pipenv install" ;;
    *) [ -f "$1/requirements.txt" ] && echo "pip install -r requirements.txt" ;;
  esac
}

has_go_main() {
  # `go run .` needs a main package in the target directory. A library module
  # has none, and the command would fail.
  ls "$1"/*.go >/dev/null 2>&1 || return 1
  grep -lE '^package main([[:space:]]|$)' "$1"/*.go >/dev/null 2>&1
}

has_pytest_evidence() {
  d="$1"
  [ -f "$d/pytest.ini" ] && return 0
  [ -f "$d/conftest.py" ] && return 0
  grep -qiE '(^|[^a-z])pytest' "$d/requirements.txt" 2>/dev/null && return 0
  grep -qE '\[tool\.pytest|(^|[^a-z])pytest' "$d/pyproject.toml" 2>/dev/null && return 0
  return 1
}

# Only commands the toolchain guarantees from the manifest alone are emitted
# unconditionally. Anything that depends on project shape (a main package, a
# chosen test runner, a package manager) needs its own evidence, or the kind is
# reported NOT_FOUND. Filling it from convention is what the skill forbids.
native_command_for() {
  kind="$1"; d="$2"
  case "$kind" in
    build)
      [ -f "$d/go.mod" ]     && { echo "go build ./..."; return; }
      [ -f "$d/Cargo.toml" ] && { echo "cargo build"; return; }
      [ -f "$d/pom.xml" ]    && { echo "mvn package"; return; } ;;
    test)
      [ -f "$d/go.mod" ]     && { echo "go test ./..."; return; }
      [ -f "$d/Cargo.toml" ] && { echo "cargo test"; return; }
      [ -f "$d/pom.xml" ]    && { echo "mvn test"; return; }
      has_pytest_evidence "$d" && { echo "$(python_runner_prefix "$d")pytest"; return; } ;;
    # No native lint. `go vet` always runs, but whether it is this project's
    # lint is a convention; a repo whose CI runs golangci-lint was documented as
    # `go vet ./...` because the native rung outranks CI. Lint comes from a
    # wrapper or CI, or it is NOT_FOUND.
    run)
      { [ -f "$d/go.mod" ] && has_go_main "$d"; }        && { echo "go run ."; return; }
      { [ -f "$d/Cargo.toml" ] && [ -f "$d/src/main.rs" ]; } && { echo "cargo run"; return; } ;;
    install)
      [ -f "$d/go.mod" ]         && { echo "go mod download"; return; }
      [ -f "$d/Cargo.toml" ]     && { echo "cargo fetch"; return; }
      if [ -f "$d/pyproject.toml" ] || [ -f "$d/requirements.txt" ]; then
        local py
        py="$(python_install_for "$d")"
        [ -n "$py" ] && { echo "$py"; return; }
      fi
      [ -f "$d/package.json" ]   && { node_install_for "$d"; return; } ;;
  esac
  return 0
}

# CI is the last resort, so an over-eager match here is the most likely source
# of a fabricated command. Two guards:
#   1. Match the command TEXT, not the raw line. Every GitHub Actions step
#      literally contains `run:`, so matching the line made the `run` kind
#      resolve to whatever the first step happened to be.
#   2. Skip environment-setup steps. `apt-get install` is not the project's
#      install command.
# Extract the command lines a CI file runs.
#
# GitHub Actions: `run: cmd` and the block form `run: |` / `run: >` whose body
# is indented under the key — reading only the same line missed every
# multi-line step, which is the common shape for anything beyond one command.
# GitLab CI: `script:` / `before_script:` / `after_script:` list items.
# Jenkins: `sh 'cmd'` / `sh "cmd"`.
ci_step_commands() {
  wf="$1"
  [ -f "$wf" ] || return 0
  awk '
    {
      ind = 0
      while (substr($0, ind + 1, 1) == " ") ind++

      if (inblock) {
        if ($0 ~ /^[[:space:]]*$/) next
        if (ind > key_indent) {
          line = $0; sub(/^[[:space:]]+/, "", line)
          if (line != "") print line
          next
        }
        inblock = 0
      }
      if (inlist) {
        if ($0 ~ /^[[:space:]]*-[[:space:]]*/ && ind > key_indent) {
          line = $0
          sub(/^[[:space:]]*-[[:space:]]*/, "", line)
          gsub(/^["\x27]|["\x27]$/, "", line)
          if (line != "") print line
          next
        }
        if ($0 !~ /^[[:space:]]*$/ && ind <= key_indent) inlist = 0
      }

      if ($0 ~ /^[[:space:]]*-?[[:space:]]*run:[[:space:]]*[|>][-+]?[[:space:]]*$/) {
        key_indent = ind; inblock = 1; next
      }
      if ($0 ~ /^[[:space:]]*-?[[:space:]]*run:[[:space:]]*[^[:space:]]/) {
        line = $0
        sub(/^[[:space:]]*-?[[:space:]]*run:[[:space:]]*/, "", line)
        print line; next
      }
      if ($0 ~ /^[[:space:]]*(before_script|after_script|script):[[:space:]]*$/) {
        key_indent = ind; inlist = 1; next
      }
      if ($0 ~ /^[[:space:]]*sh[[:space:]]+["\x27]/) {
        line = $0
        sub(/^[[:space:]]*sh[[:space:]]+["\x27]/, "", line)
        sub(/["\x27][[:space:]]*$/, "", line)
        if (line != "") print line
      }
    }' "$wf" 2>/dev/null
}

# ci_match_key <command> — one line per chain segment: the single token that
# carries the segment's meaning. The kind is matched against that token only.
#
# Matching a kind word anywhere in the text failed four times over, each time
# one level deeper: the YAML key `run:`, then `npm run build`, then
# `cd web && npm run build`, then `golangci-lint run`, `uv run pytest` and
# `go test -run X` — all reported as the project's run command. Any token can
# carry a kind word, so instead of listing the tokens that must NOT count, name
# the one position that does:
#   make|task|just <target>          -> target
#   npm|pnpm|yarn|bun [run] <script> -> script (`npm test`, `pnpm run build`)
#   go|cargo|mvn|gradle|... <sub>    -> subcommand (`go run` keeps run)
#   anything else                    -> the program's own name
# Launchers that only execute another command (`uv run`, `npx`, `bash x.sh`,
# `python -m`, `env`) are skipped first, so `uv run pytest` is keyed by pytest.
# Chains are split on && || ; | and navigation/env-only segments dropped.
ci_match_key() {
  printf '%s\n' "$1" \
    | sed -e 's/&&/;/g' -e 's/||/;/g' \
    | tr ';|' '\n\n' \
    | awk '
      function base(w) { sub(/.*\//, "", w); return w }
      # First word at or after i that is not a flag or an assignment.
      function arg(i) {
        for (; i <= NF; i++) if ($i !~ /^[-+]/ && $i !~ /=/) { at = i; return $i }
        at = NF + 1; return ""
      }
      {
        s = 1
        while (s <= NF && $s ~ /^[A-Za-z_][A-Za-z0-9_]*=/) s++
        if (s > NF) next
        t = base($s)
        if (t ~ /^(cd|pushd|popd|export|source|\.)$/) next
        while (1) {
          t = base($s); nx = $(s + 1)
          if (t == "env") { s++; while (s <= NF && ($s ~ /=/ || $s ~ /^-/)) s++; continue }
          if (t ~ /^(uv|poetry|pipenv|pdm|hatch|rye)$/ && nx == "run") { s += 2; continue }
          if (t ~ /^(npx|bunx)$/) { arg(s + 1); s = at; continue }
          if (t ~ /^(pnpm|yarn)$/ && (nx == "exec" || nx == "dlx")) { s += 2; continue }
          if (t ~ /^python[0-9.]*$/ && nx == "-m") { s += 2; continue }
          if (t ~ /^(python[0-9.]*|bash|sh|zsh)$/) { arg(s + 1); s = at; continue }
          break
        }
        if (s > NF) next
        t = base($s)
        if (t ~ /^(make|gmake|task|just)$/) { print arg(s + 1); next }
        if (t ~ /^(npm|pnpm|yarn|bun)$/) {
          # Workspace selectors take a value (`pnpm --filter web run build`);
          # skip the pair so the value is not read as the script name.
          i = s + 1
          while (i <= NF && $i ~ /^-/) {
            if ($i ~ /^(--filter|-F|--prefix|-C|--dir|--workspace|-w)$/) i++
            i++
          }
          k = arg(i)
          if (k == "run" || k == "run-script") k = arg(at + 1)
          print k; next
        }
        if (t ~ /^(go|cargo|dotnet|mvn|mvnw|gradle|gradlew|deno|mix|manage\.py)$/) {
          print arg(s + 1); next
        }
        print t
      }'
}

ci_command_for() {
  [ -n "$ci_files" ] || return 0
  printf '%s\n' "$ci_files" | while IFS= read -r wf; do
    [ -n "$wf" ] || continue
    ci_step_commands "$wf" \
      | grep -vE '(^|[^a-z])(apt|apt-get|yum|dnf|apk|brew|choco|pacman|sudo)([^a-z]|$)' \
      | while IFS= read -r cmd; do
          [ -n "$cmd" ] || continue
          if printf '%s\n' "$(ci_match_key "$cmd")" \
             | grep -iqE "(^|[^a-zA-Z])($1)([^a-zA-Z]|$)"; then
            printf '%s\n' "$cmd"
          fi
        done
  done | grep -v '^$' | head -1
}

# resolve_command_kind <kind> <synonyms> <dir> <indent> [allow_ci]
resolve_command_kind() {
  kind="$1"; syn="$2"; d="${3:-.}"; indent="${4:-  }"; allow_ci="${5:-yes}"
  collect_targets_for "$d"
  node_run="$(node_runner_for "$d")"
  for pair in "makefile|make|$DIR_MK" \
              "taskfile|task|$DIR_TASK" \
              "justfile|just|$DIR_JUST" \
              "package-scripts|$node_run|$DIR_PKG"; do
    src="${pair%%|*}"; rest="${pair#*|}"; runner="${rest%%|*}"; names="${rest#*|}"
    [ -n "$names" ] || continue
    hit="$(printf '%s\n' "$names" | grep -iE "^($syn)$" | head -1)"
    if [ -n "$hit" ]; then
      echo "${indent}$kind: $src ($runner $hit)"
      return
    fi
  done
  hit="$(native_command_for "$kind" "$d")"
  if [ -n "$hit" ]; then echo "${indent}$kind: native ($hit)"; return; fi
  if [ "$allow_ci" = yes ]; then
    hit="$(ci_command_for "$syn")"
    if [ -n "$hit" ]; then echo "${indent}$kind: ci ($hit)"; return; fi
  fi
  echo "${indent}$kind: NOT_FOUND"
}

resolve_all_kinds() {
  d="$1"; indent="$2"; allow_ci="$3"
  resolve_command_kind build   'build|compile|dist|bundle'          "$d" "$indent" "$allow_ci"
  resolve_command_kind test    'test|tests|check|unit|spec'         "$d" "$indent" "$allow_ci"
  resolve_command_kind lint    'lint|vet|style'                     "$d" "$indent" "$allow_ci"
  resolve_command_kind run     'run|start|dev|serve|server'         "$d" "$indent" "$allow_ci"
  resolve_command_kind install 'install|deps|setup|bootstrap|tidy'  "$d" "$indent" "$allow_ci"
}

echo "RESOLVED:"
resolve_all_kinds "." "  " yes

# Per-module resolution. A root wrapper frequently covers only some modules, and
# each module gets the same per-command treatment as the root — reporting a
# module as simply "makefile" would repeat the PRIMARY mistake at module level.
# CI is not consulted per module: a workflow step cannot be attributed to one
# module without more evidence than a name match.
# Workspace members come from the workspace manifests first, then from the
# conventional container directories. A go.work `use ./api` or a Cargo
# `members = ["crates/foo"]` puts modules outside packages/apps/services, and
# those were previously invisible.
# Read one array key out of Cargo.toml's [workspace] table. Handles both the
# inline form (`members = ["a", "b"]`) and the multi-line form.
cargo_array_values() {
  key="$1"
  [ -f Cargo.toml ] || return 0
  awk -v key="$key" '
    /^\[/ { inws = ($0 ~ /^\[workspace\]/); next }
    !inws { next }
    {
      if ($0 ~ "^[[:space:]]*" key "[[:space:]]*=") { collecting = 1 }
      else if (collecting && $0 ~ /^[[:space:]]*[A-Za-z_-]+[[:space:]]*=/) { collecting = 0 }
      if (!collecting) next
      line = $0
      while (match(line, /"[^"]*"/)) {
        v = substr(line, RSTART + 1, RLENGTH - 2)
        if (v != "") print v
        line = substr(line, RSTART + RLENGTH)
      }
      if ($0 ~ /\]/) collecting = 0
    }' Cargo.toml 2>/dev/null
}

# Directories a workspace manifest explicitly excludes. An excluded crate still
# has a Cargo.toml, so nothing downstream would otherwise filter it out.
list_workspace_exclusions() {
  if [ -f Cargo.toml ]; then
    cargo_array_values exclude
  fi
  if [ -f pnpm-workspace.yaml ]; then
    sed -nE 's/^[[:space:]]*-[[:space:]]*"?!([^"[:space:]]+)"?[[:space:]]*$/\1/p' \
      pnpm-workspace.yaml 2>/dev/null
  fi
}

list_workspace_members() {
  if [ -f go.work ]; then
    sed -nE 's|^[[:space:]]*use[[:space:]]+\.?/?([^[:space:]]+).*$|\1|p' go.work 2>/dev/null
    sed -nE 's|^[[:space:]]*\.?/?([a-zA-Z0-9_./-]+)[[:space:]]*$|\1|p' \
      <(sed -n '/^use[[:space:]]*($/,/^)/p' go.work 2>/dev/null | grep -v '^use\|^)') 2>/dev/null
  fi
  if [ -f Cargo.toml ]; then
    # `members` and `exclude` are separate keys. Harvesting every quoted string
    # in the [workspace] table treated an excluded crate as a member.
    cargo_array_values members
  fi
  if [ -f pnpm-workspace.yaml ]; then
    # A `!`-prefixed entry is a negation, not a package path.
    sed -nE 's/^[[:space:]]*-[[:space:]]*"?([^"[:space:]]+)"?[[:space:]]*$/\1/p' \
      pnpm-workspace.yaml 2>/dev/null | grep -v '^!'
  fi
  if [ -f package.json ]; then
    # npm/yarn `"workspaces": [...]` and yarn's object form
    # `"workspaces": {"packages": [...]}`. Read through the JSON scanner: a
    # forward scan to the first `]` stopped inside any value containing one.
    json_paths package.json \
      | awk -F "$TAB" '$1 == "A" && ($2 == "/workspaces" || $2 == "/workspaces/packages") { print $3 }'
  fi
  for parent in packages apps services modules; do
    [ -d "$parent" ] || continue
    for dir in "$parent"/*/; do
      [ -d "$dir" ] && printf '%s\n' "${dir%/}"
    done
  done
}

# Expand a possible glob to existing directories, without the manifest filter —
# an exclusion list must resolve the same paths the member list does.
expand_globs() {
  while IFS= read -r entry; do
    [ -n "$entry" ] || continue
    entry="${entry#./}"
    for candidate in $entry; do
      [ -d "$candidate" ] && printf '%s\n' "${candidate%/}"
    done
  done
}

drop_excluded() {
  if [ -z "${EXCLUDED:-}" ]; then cat; return; fi
  grep -vxF -f <(printf '%s\n' "$EXCLUDED")
}

# Expand a possible glob ("crates/*") and keep only real directories that carry
# a manifest or a command source — a bare directory is not a module.
expand_members() {
  while IFS= read -r entry; do
    [ -n "$entry" ] || continue
    entry="${entry#./}"
    for candidate in $entry; do
      [ -d "$candidate" ] || continue
      if [ -f "$candidate/go.mod" ] || [ -f "$candidate/Cargo.toml" ] \
         || [ -f "$candidate/package.json" ] || [ -f "$candidate/pyproject.toml" ] \
         || [ -f "$candidate/Makefile" ] || [ -f "$candidate/justfile" ] \
         || [ -f "$candidate/Taskfile.yml" ]; then
        printf '%s\n' "${candidate%/}"
      fi
    done
  done
}

echo "MODULES:"
module_count=0
EXCLUDED="$(list_workspace_exclusions | expand_globs | sort -u)"
MEMBERS="$(list_workspace_members | expand_members | sort -u | drop_excluded)"
if [ -n "$MEMBERS" ]; then
  while IFS= read -r mod; do
    [ -n "$mod" ] || continue
    echo "  $mod:"
    resolve_all_kinds "$mod" "    " no
    module_count=$((module_count + 1))
    if [ "$module_count" -ge 10 ]; then
      echo "  (truncated at 10 modules)"
      break
    fi
  done <<MEMBERS_EOF
$MEMBERS
MEMBERS_EOF
fi
[ "$module_count" -eq 0 ] && echo "  (none)"
echo

# ----------------------------------------------------------------------------
# project_type
# ----------------------------------------------------------------------------
echo "=== SECTION: project_type ==="
echo "SIGNALS:"

sig_service=0; sig_library=0; sig_cli=0; sig_monorepo=0

if exists Dockerfile || exists docker-compose.yml || exists compose.yaml; then
  echo "  container-manifest"; sig_service=$((sig_service + 1))
fi
if [ -d deployments ] || [ -d k8s ] || [ -d charts ] || [ -d helm ]; then
  echo "  deploy-manifests"; sig_service=$((sig_service + 1))
fi
if [ -d cmd ]; then
  echo "  cmd-dir"; sig_cli=$((sig_cli + 1)); sig_service=$((sig_service + 1))
fi
if exists src/main.rs; then
  echo "  rust-bin-entry"; sig_cli=$((sig_cli + 1))
fi
if [ -d packages ] || [ -d apps ] || [ -d services ]; then
  echo "  workspace-dirs"; sig_monorepo=$((sig_monorepo + 2))
fi
if exists pnpm-workspace.yaml || exists lerna.json || exists nx.json || exists turbo.json; then
  echo "  js-workspace-config"; sig_monorepo=$((sig_monorepo + 2))
fi
if exists go.work; then
  echo "  go-workspace"; sig_monorepo=$((sig_monorepo + 2))
fi
if grep -qE '^[[:space:]]*\[workspace\]' Cargo.toml 2>/dev/null; then
  echo "  cargo-workspace"; sig_monorepo=$((sig_monorepo + 2))
fi
# A `bin` entry means readers install and run it; `main`/`exports` without `bin`
# means readers import it. The distinction is what separates CLI docs from
# library docs, so it must not collapse into one "has an entrypoint" signal.
# Top-level keys only: `"bin"` also appears nested (`directories.bin`), and a
# grep over the whole file counted those.
pkg_top_keys="$(json_keys package.json "")"
if printf '%s\n' "$pkg_top_keys" | grep -qx bin; then
  echo "  package-bin-entry"; sig_cli=$((sig_cli + 2))
elif printf '%s\n' "$pkg_top_keys" | grep -qxE 'main|exports'; then
  echo "  package-lib-entry"; sig_library=$((sig_library + 1))
fi
if exists setup.py || grep -qE '^[[:space:]]*\[project\]' pyproject.toml 2>/dev/null; then
  echo "  python-package-manifest"; sig_library=$((sig_library + 1))
fi
# A Go module with no command entrypoint and no container manifest is consumed by
# `import`, not by running it.
if exists go.mod && [ ! -d cmd ] && ! exists main.go && ! exists Dockerfile; then
  echo "  go-library-shape"; sig_library=$((sig_library + 2))
fi
if grep -qE '^[[:space:]]*\[lib\]' Cargo.toml 2>/dev/null || exists src/lib.rs; then
  echo "  rust-library-shape"; sig_library=$((sig_library + 2))
fi
# POLYGLOT is reported on its own because it changes how a module index is
# written, but it deliberately does NOT score toward monorepo. A service that
# happens to embed a second language would otherwise be routed as a monorepo on
# that signal alone whenever nothing else scored. The monorepo verdict comes
# from workspace structure.
if [ "$POLYGLOT" = yes ]; then
  echo "  polyglot (reported, not scored)"
fi

LIKELY=UNKNOWN
best=0
for pair in "monorepo:$sig_monorepo" "service:$sig_service" "cli:$sig_cli" "library:$sig_library"; do
  name="${pair%%:*}"; score="${pair##*:}"
  if [ "$score" -gt "$best" ]; then best="$score"; LIKELY="$name"; fi
done
[ "$best" -eq 0 ] && echo "  (none)"
echo "LIKELY: $LIKELY"
echo "SCORES: monorepo=$sig_monorepo service=$sig_service cli=$sig_cli library=$sig_library"
echo

# ----------------------------------------------------------------------------
# docs
# ----------------------------------------------------------------------------
echo "=== SECTION: docs ==="
doc_list="$(ls README.md README.rst CHANGELOG.md CONTRIBUTING.md 2>/dev/null; \
            find docs -maxdepth 2 -name '*.md' 2>/dev/null | sort)"
if [ -n "$doc_list" ]; then
  printf '%s\n' "$doc_list" | sed 's/^/  /'
else
  echo "  (none)"
fi
# Module READMEs. The workflow updates them, and a change inside a module is
# usually documented there, so an inventory without them hid the most likely
# target. Taken from the same file list as language detection (tracked plus
# untracked), so ignored dependency trees never appear.
module_docs="$(printf '%s\n' "$file_list" \
  | grep -iE '^[^/]+/(.*/)?readme\.(md|rst)$' \
  | grep -vE '^docs/|(^|/)(node_modules|vendor|third_party)/' | sort)"
echo "MODULE_DOCS:"
if [ -n "$module_docs" ]; then
  printf '%s\n' "$module_docs" | head -30 | sed 's/^/  /'
  n_docs="$(printf '%s\n' "$module_docs" | count_lines)"
  [ "$n_docs" -gt 30 ] && echo "  (truncated: $n_docs total)"
else
  echo "  (none)"
fi
if [ -d docs/CODEMAPS ]; then echo "CODEMAPS: present"; else echo "CODEMAPS: absent"; fi
echo

# ----------------------------------------------------------------------------
# ci
# ----------------------------------------------------------------------------
echo "=== SECTION: ci ==="
if [ -n "$ci_files" ]; then
  printf '%s\n' "$ci_files" | sed 's/^/  /'
else
  echo "  (none)"
fi
doc_ci=absent
if [ -n "$ci_files" ]; then
  if printf '%s\n' "$ci_files" | while IFS= read -r f; do
       [ -n "$f" ] && grep -lE 'markdownlint|lychee|linkcheck|docs?-drift|mkdocs' "$f" 2>/dev/null
     done | grep -q .; then
    doc_ci=present
  fi
fi
echo "DOC_CI: $doc_ci"
echo

echo "=== END ==="
