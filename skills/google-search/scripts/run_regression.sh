#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TESTS_DIR="${SCRIPT_DIR}/tests"

echo "=== Google Search Skill — Regression Tests ==="
echo ""

# Set PYTHON to an interpreter that has pytest (requirements.txt pins pytest>=8,<9), e.g.
#   PYTHON=/usr/bin/python3 bash scripts/run_regression.sh
PYTHON="${PYTHON:-python3}"
if ! "${PYTHON}" -m pytest --version >/dev/null 2>&1; then
    echo "NOTE: ${PYTHON} has no pytest module, so the test gates cannot run."
    echo "      Install it (pip install 'pytest>=8,<9') or point PYTHON at an interpreter"
    echo "      that has it. Nothing was tested; this is not a pass."
    exit 1
fi

echo "--- Semantic Lint: skill docs ---"
"${PYTHON}" "${SCRIPT_DIR}/lint_search_report.py"
echo ""

echo "--- Semantic Lint: self-test (does each rule fire?) ---"
"${PYTHON}" "${SCRIPT_DIR}/lint_search_report.py" --self-test
echo ""

echo "--- Contract Tests ---"
"${PYTHON}" -m pytest "${TESTS_DIR}/test_skill_contract.py" -v --tb=short "$@"
echo ""

echo "--- Golden Scenario Tests ---"
"${PYTHON}" -m pytest "${TESTS_DIR}/test_golden_scenarios.py" -v --tb=short "$@"
echo ""

echo "--- Lint Mutation Tests (does the linter catch reintroduced defects?) ---"
"${PYTHON}" -m pytest "${TESTS_DIR}/test_lint_mutations.py" -v --tb=short "$@"
echo ""

echo "--- Forward Eval: grade the grader (no model needed) ---"
"${PYTHON}" "${SCRIPT_DIR}/eval_forward.py" --self-test
"${PYTHON}" -m pytest "${TESTS_DIR}/test_forward_eval.py" -v --tb=short "$@"
echo ""

echo "--- Mutation sweep: does each contract check fail when its rule is broken? ---"
"${PYTHON}" "${SCRIPT_DIR}/mutation_sweep.py"
echo ""

echo "=== All offline tests complete ==="
echo ""
echo "The live behavioural eval is NOT part of this run: it needs an authenticated CLI and"
echo "an unsandboxed shell. To execute it (same model for both arms):"
echo ""
echo "    python3 scripts/eval_forward.py --run --model sonnet --repeat 3 --jobs 4 --out eval_out"
echo ""
echo "Everything above grades this skill's TEXT. Only that command grades its BEHAVIOUR."
