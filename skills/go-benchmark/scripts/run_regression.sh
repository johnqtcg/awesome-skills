#!/usr/bin/env bash
# Run all regression tests for the go-benchmark skill.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEST_DIR="${SCRIPT_DIR}/tests"

echo "All test files (contract + golden + template compilation)"
# pytest discovers every test_*.py, so newly added test files can never be
# silently skipped (explicit per-file lists repeatedly caused exactly that
# across this repo's skills).
# -rs prints the reason for every skip, so "passed" never hides an unexecuted layer (the live
# forward eval, a toolchain the b.Loop table names but this machine has not cached).
if python3 -c 'import pytest' 2>/dev/null; then
  python3 -m pytest "${TEST_DIR}" -v -rs
else
  # pytest is a declared dependency (repo requirements.txt) but an interpreter without it should
  # still run the suite: every test here is plain unittest.
  echo "pytest not importable by $(command -v python3); running unittest discovery instead"
  python3 -m unittest discover -s "${TEST_DIR}" -p 'test_*.py' -v
fi

echo ""
echo "go-benchmark skill regression checks passed."
