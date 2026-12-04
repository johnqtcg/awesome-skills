#!/usr/bin/env bash
# Single-invocation runner for gated internal-API integration tests.
#
# WHY THIS EXISTS — two tool-runtime facts, not a style preference:
#
#   1. A strict `Bash(go test*)` allowlist matches only a command whose FIRST token is
#      `go test`. The documented form `INTERNAL_API_INTEGRATION=1 ENV=dev … go test …`
#      starts with a variable assignment, so it does NOT match and needs a prompt.
#   2. Separate Bash invocations do not carry env vars forward, so "export … then
#      `go test`" is unreliable: the second call runs with none of the first call's env.
#
# So the env and the run must happen in ONE invocation, behind one allowlist entry:
#   Bash(bash scripts/run_integration.sh*)
#
# Usage:
#   bash scripts/run_integration.sh <env-file> <package> [extra go test args...]
#
#   <env-file>  gitignored file of KEY=VALUE lines.
#               It is parsed as data and is never `source`d: sourcing would execute
#               any shell hidden in a file that holds tenant IDs and tokens.
#   <package>   e.g. ./internal/pkg/client/user
#
# `-count=1` is appended unconditionally: Go caches a passing package result keyed on the
# test binary + consulted env vars + files, none of which include the external service, so
# a cached run never contacts it. See SKILL.md §Execution Integrity Gate.
#
# Exit codes (the same scheme as thirdparty-api-integration-test/scripts/run_vendor_integration.sh):
#   2  usage error, env file missing or malformed
#   3  run gate refused: INTERNAL_API_INTEGRATION missing, or not exactly `1`
#   4  `go test` exited 0 but no test whose name contains `Integration` PASSED
#      (every test skipped, the -run pattern matched nothing, or only other tests ran)
#   *  otherwise `go test`'s own exit status

set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "usage: bash scripts/run_integration.sh <env-file> <package> [go test args...]" >&2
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

# Parse KEY=VALUE as data. No `source`, no command substitution, no globbing.
declare -a ENVS=()
while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%$'\r'}"
    [[ -z "${line// }" ]] && continue
    [[ "${line#"${line%%[![:space:]]*}"}" == \#* ]] && continue
    if [[ "$line" != *=* ]]; then
        echo "malformed line in $ENV_FILE (expected KEY=VALUE): $line" >&2
        exit 2
    fi
    key="${line%%=*}"
    if [[ ! "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
        echo "malformed key in $ENV_FILE: $key" >&2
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

echo "+ go test -tags=integration $PKG -run Integration -v -count=1 $*"
set +e
env "${ENVS[@]}" go test -tags=integration "$PKG" -run Integration -v -count=1 "$@" 2>&1 | tee "$runlog"
status=${PIPESTATUS[0]}
set -e

# One grep per question, each reading the file directly: a `grep | grep -q` pipeline under
# pipefail can SIGPIPE the first grep and turn a real pass into a refusal.
if [[ $status -eq 0 ]]; then
    if ! grep -qE '^( {4})*--- PASS: ' "$runlog"; then
        echo "runner: exit was 0 but no test PASSED (all skipped or none ran) — refusing to report success" >&2
        exit 4
    fi
    if ! grep -qE '^( {4})*--- PASS: [^ ]*Integration' "$runlog"; then
        echo "runner: a test passed, but none whose name contains 'Integration' — the integration tests did not run (check -run)" >&2
        exit 4
    fi
fi
exit "$status"
