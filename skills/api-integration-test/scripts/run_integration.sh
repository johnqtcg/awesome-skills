#!/usr/bin/env bash
# Single-invocation runner for gated internal-API integration tests.
#
# Usage, from the TARGET REPOSITORY ROOT (so a relative package resolves against that repo):
#
#   bash ${CLAUDE_SKILL_DIR}/scripts/run_integration.sh <env-file> <package> [extra go test args...]
#
#   <env-file>  gitignored file of KEY=VALUE lines, parsed as data and never `source`d.
#   <package>   e.g. ./internal/pkg/client/user
#
# This script ships with the skill, not with the repository under test. A bare
# `scripts/run_integration.sh` names the TARGET repository's directory: either missing, or a
# different program that the tool allowlist would then approve without a prompt.
#
# WHY A WRAPPER — two tool-runtime facts, not a style preference:
#
#   1. `go test` is not auto-approved: an allowlist pattern cannot exclude a flag, and
#      `go test -exec=<program>` runs any program and skips every check below. This script
#      restricts the arguments, so it is the form that runs without a permission prompt.
#   2. Separate Bash invocations do not carry env vars forward, so "export … then `go test`"
#      runs the test with none of the exported variables.
#
# Exit codes (thirdparty-api-integration-test's runner uses 2, 3 and 4 the same way; its 3 also
# covers a missing sandbox/account allowlist and a production target, and it adds 5 for a
# credential value in the output of a green run):
#   2  usage error; env file missing or malformed; a refused env key; a disallowed extra arg
#   3  run gate refused: INTERNAL_API_INTEGRATION missing, or not exactly `1`
#   4  `go test` exited 0 but no LEAF test under an `…Integration…` test PASSED: every test or
#      every subtest skipped, the -run pattern matched nothing, or only other tests ran
#   *  otherwise `go test`'s own exit status

set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "usage: bash \${CLAUDE_SKILL_DIR}/scripts/run_integration.sh <env-file> <package> [go test args...]" >&2
    exit 2
fi

ENV_FILE="$1"; shift
PKG="$1"; shift

if [[ ! -f "$ENV_FILE" ]]; then
    echo "env file not found: $ENV_FILE" >&2
    echo "create it with the variables listed by the Configuration Completeness Gate," >&2
    echo "and add it to .gitignore — it holds tenant IDs and may hold tokens." >&2
    exit 2
fi

# The package must be a package path, never a flag smuggled into the package slot.
if [[ "$PKG" == -* || ! "$PKG" =~ ^[A-Za-z0-9._/@~-]+(\.\.\.)?$ ]]; then
    echo "invalid package argument (a package path like ./... or ./internal/x, not a flag): $PKG" >&2
    exit 2
fi

# Extra args: a STRICT ALLOWLIST. `go test` accepts flags that change which program runs
# (-exec, -toolexec), what is built (-overlay, -modfile, -ldflags, -gcflags), or what the run
# proves (-count, -json, -list, -c, -args, and every `-test.*` binary-flag form). Only
# run-selection flags and a bounded -timeout pass; everything else is refused.
timeout_ok() {
    # `0*` keeps a leading zero out of the number: bash would read 07000 as octal 3584.
    [[ "$1" =~ ^0*([0-9]{1,9})(s|m|h)$ ]] || return 1
    local n="${BASH_REMATCH[1]}" secs
    case "${BASH_REMATCH[2]}" in
        s) secs=$n ;;
        m) secs=$((n * 60)) ;;
        h) secs=$((n * 3600)) ;;
    esac
    [[ $secs -ge 1 && $secs -le 3600 ]]
}
i=1
while [[ $i -le $# ]]; do
    a="${!i}"
    case "$a" in
        -v | -race | -short | -failfast) ;;
        -run=* | -skip=* | -shuffle=*) ;;
        -run | -skip | -shuffle)
            i=$((i + 1))
            if [[ $i -gt $# || "${!i}" == -* ]]; then
                echo "flag $a requires a value" >&2
                exit 2
            fi
            ;;
        -timeout=*)
            if ! timeout_ok "${a#-timeout=}"; then
                echo "-timeout must be a whole number of s/m/h between 1s and 1h (0 disables it): $a" >&2
                exit 2
            fi
            ;;
        *)
            echo "refuse disallowed go test arg: $a" >&2
            echo "allowed: -run/-skip/-shuffle <value>, -timeout=<1s..1h>, -v, -race, -short, -failfast" >&2
            exit 2
            ;;
    esac
    i=$((i + 1))
done

# Keys the env file may NOT set. Parsing instead of `source`ing stops shell execution inside
# the file; exporting an arbitrary key walks straight back into it. Measured on Go 1.26.1, each
# of these made a test that calls t.Fatal report `--- PASS` with exit 0, by running another
# program in place of the test binary:
#   GOFLAGS=-exec=<script>                       the flag arrives through the environment
#   GOENV=<file whose GOFLAGS=-exec=<script>>    the go command's own config file
#   HOME=<dir>   (macOS; XDG_CONFIG_HOME on Linux) moves the default GOENV file
# Go's variables are refused by SHAPE, not by a hand-written list: a list missed GOENV, and
# `go help environment` also documents GOCACHEPROG and GOAUTH, which run commands.
# The behavioral suite checks this against `go help environment` on the local toolchain — that
# check is how GCCGOTOOLDIR, the one documented name outside the shape, got onto the list.
# `ENV` is deliberately allowed: it is this skill's required environment label, and it only
# matters to an interactive POSIX sh, which nothing here spawns.
env_key_is_refused() {
    case "$1" in
        GO_* | CGO_*) return 0 ;;
        CC | CXX | AR | FC | GCCGO | GCCGOTOOLDIR | PKG_CONFIG) return 0 ;;
        PATH | SHELL | BASH_ENV | IFS | HOME | XDG_CONFIG_HOME | LD_* | DYLD_* | GIT_*) return 0 ;;
    esac
    [[ "$1" =~ ^GO[A-Z0-9]*$ ]]
}

# Parse KEY=VALUE as data. No `source`, no command substitution, no globbing. On a bad line
# report the line NUMBER only — the file may hold a token.
declare -a ENVS=()
lineno=0
while IFS= read -r line || [[ -n "$line" ]]; do
    lineno=$((lineno + 1))
    line="${line%%$'\r'}"
    [[ -z "${line// }" ]] && continue
    [[ "${line#"${line%%[![:space:]]*}"}" == \#* ]] && continue
    if [[ "$line" != *=* ]]; then
        echo "malformed line $lineno in $ENV_FILE (expected KEY=VALUE)" >&2
        exit 2
    fi
    key="${line%%=*}"
    if [[ ! "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
        echo "malformed key on line $lineno in $ENV_FILE" >&2
        exit 2
    fi
    if env_key_is_refused "$key"; then
        echo "refuse env key '$key' on line $lineno in $ENV_FILE: it can change which program runs" >&2
        echo "or how it is built. Set toolchain and build variables in your shell or CI job." >&2
        exit 2
    fi
    ENVS+=("$line")
done < "$ENV_FILE"

# The run gate must be present AND exactly `1`, or every test skips and CI goes green blind.
# The LAST assignment wins, as it does for `env` below. The raw value is compared, because the
# raw value is what the tests read: `INTERNAL_API_INTEGRATION="1"` reaches them as `"1"`.
# `${ENVS[@]+...}`: bash 3.2 treats an empty array as unbound under `set -u`.
gate=""
gate_set=0
for line in ${ENVS[@]+"${ENVS[@]}"}; do
    if [[ "$line" == INTERNAL_API_INTEGRATION=* ]]; then
        gate="${line#INTERNAL_API_INTEGRATION=}"
        gate_set=1
    fi
done
if [[ $gate_set -eq 0 ]]; then
    echo "$ENV_FILE does not set INTERNAL_API_INTEGRATION — the suite would skip entirely" >&2
    exit 3
fi
if [[ "$gate" != "1" ]]; then
    echo "INTERNAL_API_INTEGRATION must be exactly 1 to run integration tests (got: $gate)" >&2
    exit 3
fi

# Capture while still streaming, then decide from the output: `go test` exits 0 when every
# test SKIPs or the -run pattern matches nothing, and neither contacted the service.
# mktemp gets an explicit template under $TMPDIR: bare `mktemp` on macOS ignores $TMPDIR.
runlog="$(mktemp "${TMPDIR:-/tmp}/run_integration.XXXXXX")"
trap 'rm -f "$runlog"' EXIT

# -json=false: an inherited GOFLAGS=-json (CI jobs set it for test reports) turns every result
# line into JSON, and the verdict below would see no PASS at all.
echo "+ go test -json=false -tags=integration $PKG -run Integration -v -count=1 $*"
set +e
env ${ENVS[@]+"${ENVS[@]}"} go test -json=false -tags=integration "$PKG" -run Integration -v -count=1 "$@" 2>&1 | tee "$runlog"
status=${PIPESTATUS[0]}
set -e

# A PARENT test reports `--- PASS` when every one of its subtests SKIPs, so "some PASS line
# names an Integration test" is not evidence that anything ran. Count LEAF results only: go
# prints the subtests of a test right below it and indented deeper, so a result is a leaf when the
# next one is not deeper. The names cannot tell: `GET /v1/users` and `GET /v1/users/42` may be
# siblings. A result also counts after text that a test printed without a newline. The Makefile
# target in references/advanced-patterns.md carries the same program; the contract suite
# compares them. LC_ALL=C: macOS awk aborts on output that is not valid UTF-8, such as a logged
# binary response body.
# Prints: ok | other (only non-Integration leaves passed) | none (no leaf passed).
# leaf-verdict-begin
leaf_verdict() {
    LC_ALL=C awk 'function leaf() { split(name, s, "/"); if (s[1] ~ /Integration/) { r = "ok" } else if (r == "none") { r = "other" } } BEGIN { r = "none" } /--- (PASS|FAIL|SKIP): [^ ]+ \([0-9.]+s\)$/ { sub(/^.*[^ ] *--- /, "--- "); match($0, /^ */); d = RLENGTH; if (name != "" && d <= depth) leaf(); depth = d; name = ($2 == "PASS:") ? $3 : "" } END { if (name != "") leaf(); print r }' "$1"
}
# leaf-verdict-end

if [[ $status -eq 0 ]]; then
    case "$(leaf_verdict "$runlog")" in
        ok) ;;
        other)
            echo "runner: a test passed, but none whose name contains 'Integration' — the integration tests did not run (check -run)" >&2
            exit 4
            ;;
        *)
            echo "runner: exit was 0 but no test PASSED (every test or every subtest skipped, or none ran) — refusing to report success" >&2
            exit 4
            ;;
    esac
fi
exit "$status"
