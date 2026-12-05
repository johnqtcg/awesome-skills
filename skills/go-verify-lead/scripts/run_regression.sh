#!/usr/bin/env bash
# go-verify-lead regression: every test file under scripts/tests, discovered, not listed.
# Exit 0 only on a green run that actually ran at least MIN_TESTS tests — a discovery
# that collapses to zero files must not read as a pass.
set -euo pipefail
cd "$(dirname "$0")/.."
MIN_TESTS=149

log=$(mktemp "${TMPDIR:-/tmp}/gvl-regression.XXXXXX")
trap 'rm -f "$log"' EXIT
status=0
python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v >"$log" 2>&1 || status=$?
cat "$log"

if [ "$status" -ne 0 ]; then
  echo "go-verify-lead: regression FAILED (unittest exit $status)"
  exit 1
fi
ran=$(sed -n 's/^Ran \([0-9][0-9]*\) tests\{0,1\} in .*/\1/p' "$log" | tail -n 1)
if [ -z "$ran" ] || [ "$ran" -lt "$MIN_TESTS" ]; then
  echo "go-verify-lead: only '${ran:-0}' tests ran, expected at least $MIN_TESTS"
  exit 1
fi
skipped=$(sed -n 's/^OK (skipped=\([0-9][0-9]*\))$/\1/p' "$log" | tail -n 1)
echo "go-verify-lead: regression passed ($ran tests, ${skipped:-0} skipped)"
