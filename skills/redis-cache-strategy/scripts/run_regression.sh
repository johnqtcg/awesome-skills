#!/usr/bin/env bash
# Run all regression checks for the redis-cache-strategy skill.
#
# Deliberately NOT `set -e`: a gate that reports "unavailable" (exit 3) must be
# reported as SKIPPED and must not be able to masquerade as a pass, and a single
# failing gate must not hide the results of the ones after it. The verdict is
# computed at the bottom from explicit counters.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEST_DIR="${SCRIPT_DIR}/tests"

failed=0
skipped=0
declare -a SKIPPED_GATES=()

# run_gate <name> <cmd...>
#   exit 0 -> pass · exit 3 -> gate unusable, SKIP (not a pass) · else FAIL
run_gate() {
    local name="$1"; shift
    echo ""
    echo "=== ${name} ==="
    "$@"
    local rc=$?
    case "${rc}" in
        0) echo "--- ${name}: PASS" ;;
        3) echo "--- ${name}: SKIPPED (gate unusable, rc=3)"
           skipped=$((skipped + 1)); SKIPPED_GATES+=("${name}") ;;
        *) echo "--- ${name}: FAIL (rc=${rc})"
           failed=$((failed + 1)) ;;
    esac
    return 0
}

cd "${SKILL_DIR}" || exit 1

# pytest is a declared dependency of the suite, not part of the skill. Without
# it gates 4, 5 and 8 cannot run, which is "unusable" (exit 3, SKIPPED), not a
# defect in the skill -- they used to report FAIL, which read as a broken skill
# and pointed at the wrong fix.
have_pytest() { python3 -c 'import pytest' 2>/dev/null; }
pytest_gate() {
    if ! have_pytest; then
        echo "pytest is not importable by $(command -v python3); pip install -r requirements.txt"
        return 3
    fi
    python3 -m pytest "$@"
}

# The linter's own selftest runs FIRST: a dead rule reports "clean", so a green
# lint run means nothing until every rule is proven to still fire.
run_gate "1/9 Linter selftest (every rule fires on its own violating input)" \
    python3 scripts/lint_cache_docs.py --selftest

run_gate "2/9 Semantic doc lint (SKILL.md + references)" \
    python3 scripts/lint_cache_docs.py

run_gate "3/9 Go snippet compile gate" \
    python3 scripts/check_go_snippets.py

run_gate "4/9 Contract tests (SKILL.md structure + reference files)" \
    pytest_gate "${TEST_DIR}/test_skill_contract.py" -q

run_gate "5/9 Golden scenarios (fixtures drive the real checker)" \
    pytest_gate "${TEST_DIR}/test_golden_scenarios.py" -q

# The model-facing gates. Neither runs a model here: both check that the
# measuring apparatus works, so that a real run means something. The runs
# themselves are opt-in (`--run`) and exit 3 without a model runner.
run_gate "6/9 Model-eval grader calibration (each axis separates, alone)" \
    python3 scripts/model_eval.py --calibrate

run_gate "7/9 Trigger corpus is well-formed and discriminating" \
    python3 scripts/trigger_eval.py --check

# Slowest gate, and the one that proves the gates above are not decorative.
# Each mutation reintroduces a defect that actually shipped.
run_gate "8/9 Mutation sweep (prove each gate catches its defect)" \
    python3 scripts/mutation_sweep.py

run_gate "9/9 Coverage doc is generated, not hand-maintained" \
    python3 scripts/gen_coverage.py --check

echo ""
echo "========================================"
if [ "${skipped}" -gt 0 ]; then
    echo "SKIPPED gates (${skipped}): ${SKIPPED_GATES[*]}"
fi
if [ "${failed}" -gt 0 ]; then
    echo "redis-cache-strategy regression: FAILED (${failed} gate(s))"
    exit 1
fi
if [ "${skipped}" -gt 0 ]; then
    echo "redis-cache-strategy regression: INCOMPLETE — ${skipped} gate(s) could not run"
    exit 3
fi
echo "redis-cache-strategy regression: passed (9/9 gates)"
