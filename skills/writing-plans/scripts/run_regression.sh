#!/usr/bin/env bash
# writing-plans regression: linter rules → contract/rule tests → golden grading → eval harness
# wiring → mutation sweep.
# PYTHON selects the interpreter (default python3); it must have pytest installed.
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
TESTS="$SKILL_DIR/scripts/tests"

echo "=== writing-plans skill regression ==="
echo "Skill directory: $SKILL_DIR"
echo "Python: $("$PYTHON" --version 2>&1)"

if ! "$PYTHON" -c "import pytest" 2>/dev/null; then
  echo "NOTE: $PYTHON cannot import pytest. Install it (pip install 'pytest>=8,<9') or rerun with"
  echo "      PYTHON=/path/to/python3-with-pytest bash scripts/run_regression.sh"
  exit 1
fi

echo ""
echo "--- Gate 1: lint_plan.py rule tests ---"
"$PYTHON" -m pytest -q -p no:cacheprovider "$TESTS/test_lint_plan.py"

echo ""
echo "--- Gate 2: contract and cross-document rule tests ---"
"$PYTHON" -m pytest -q -p no:cacheprovider "$TESTS/test_skill_contract.py" "$TESTS/test_skill_rules.py"

echo ""
echo "--- Gate 3: golden fixtures, examples and templates graded by lint_plan.py ---"
"$PYTHON" -m pytest -q -p no:cacheprovider "$TESTS/test_golden_scenarios.py"

echo ""
echo "--- Gate 4: model_eval.py wiring and graders (offline, fake claude) ---"
"$PYTHON" -m pytest -q -p no:cacheprovider "$TESTS/test_model_eval.py"

echo ""
echo "--- Gate 5: mutation sweep (every mutant must be killed) ---"
"$PYTHON" "$SKILL_DIR/scripts/mutation_sweep.py"

echo ""
echo "=== All gates passed ==="
