#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# Point PYTHON at another interpreter if the default one lacks pytest:
#   PYTHON=/usr/bin/python3 bash scripts/run_regression.sh
PYTHON="${PYTHON:-python3}"

echo "============================================"
echo "  readme-generator skill regression suite"
echo "  python: ${PYTHON}"
echo "============================================"

run_suite() {
  local label="$1" file="$2"
  echo ""
  echo "${label}"
  if "${PYTHON}" -c "import pytest" >/dev/null 2>&1; then
    "${PYTHON}" -m pytest "${SKILL_DIR}/scripts/tests/${file}" -v
  else
    echo "  pytest not installed for ${PYTHON}; running the same tests with unittest"
    "${PYTHON}" "${SKILL_DIR}/scripts/tests/${file}"
  fi
}

# Frontmatter is checked by test_skill_contract.py::TestFrontmatterSchema against Claude Code's
# documented fields. skill-creator's quick_validate.py checks the claude.ai upload subset instead;
# run it only when asked, and never let "could not run" read as a verdict either way.
if [[ -n "${SKILL_CREATOR_VALIDATOR:-}" ]]; then
  echo ""
  echo "[opt-in] skill-creator quick_validate (claude.ai upload subset)"
  if ! out="$("${PYTHON}" "${SKILL_CREATOR_VALIDATOR}" "${SKILL_DIR}" 2>&1)"; then
    if grep -qE 'ModuleNotFoundError|ImportError' <<<"${out}"; then
      echo "  could not run (missing module) — skipped, NOT a pass:"
    else
      echo "  validator rejected the skill:"; echo "${out}" | sed 's/^/    /'; exit 1
    fi
  fi
  echo "${out}" | sed 's/^/    /'
fi

run_suite "[1/6] Contract tests"                    test_skill_contract.py
run_suite "[2/6] Golden scenario tests"             test_golden_scenarios.py
run_suite "[3/6] Discovery script behavioral tests" test_discovery_script.py
run_suite "[4/6] Forward evaluation (grader)"       test_forward_eval.py
run_suite "[5/6] Live A/B harness plumbing"         test_model_eval.py

echo ""
echo "[6/6] Mutation sweep: does each check added on 2026-12-15 fail when its rule is broken?"
"${PYTHON}" "${SCRIPT_DIR}/mutation_sweep.py"

echo ""
echo "============================================"
echo "  All regression checks passed"
echo "============================================"
echo ""
echo "  NOT part of this run: the live A/B (a model writes README.md with and without the"
echo "  skill; both are graded by lint_readme.py). It needs an authenticated CLI, run outside"
echo "  the tool sandbox:"
echo "      python3 scripts/model_eval.py --repeat 3 --jobs 4"
echo "      python3 scripts/model_eval.py --trigger --repeat 2"
