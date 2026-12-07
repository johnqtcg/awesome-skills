#!/usr/bin/env bash
# Static regression checks for the monitoring-alerting skill.
#
# Scope, stated up front so "passed" is never read as more than it is: everything here
# except the promtool/amtool stages is a check on the skill's own *text and fixtures*.
# It proves the rules are written correctly, the arithmetic in them is right, and the
# assertions guarding them actually bite. It does not prove a real Prometheus accepts
# the rules, and it says nothing about what an agent does with them at runtime.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEST_DIR="${SCRIPT_DIR}/tests"
cd "${SKILL_DIR}"

FAIL=0
# PYTHON=/path/to/python3 picks the interpreter: the default python3 may lack pytest/PyYAML
# (seen 2026-12-07: Homebrew 3.15 had neither, /usr/bin/python3 had both).
PY="${PYTHON:-python3}"

run() {
    local label="$1"; shift
    echo "--- ${label} ---"
    if "$@"; then
        echo "  OK"
    else
        echo "  FAIL: ${label}"
        FAIL=1
    fi
    echo ""
}

run "Semantic doc lint (burn-rate arithmetic, matcher syntax, runbook coverage)" \
    "${PY}" scripts/lint_monitoring_docs.py

run "Doc lint graded against the defects it was written for" \
    "${PY}" scripts/lint_monitoring_docs.py --self-test

run "TOC generator self-test" \
    "${PY}" scripts/gen_toc.py --self-test

run "Reference TOCs up to date (headings vs. anchors)" \
    "${PY}" scripts/gen_toc.py

run "Forward-eval grader calibrated against known-verdict answers" \
    "${PY}" scripts/eval_forward.py --self-test

# pytest discovers every test_*.py, so newly added test files can never be silently
# skipped (explicit per-file lists repeatedly caused exactly that across this repo's
# skills).
echo "--- Test suite (contract + golden + yaml artifacts + lint mutations) ---"
if "${PY}" -m pytest "${TEST_DIR}" -q; then
    echo "  OK"
else
    echo "  FAIL: pytest"
    FAIL=1
fi
echo ""

# ── External validators ────────────────────────────────────────────────────────
# These are the only stages that execute the artifacts rather than reading them.
# When they are absent the suite still passes -- so the count is printed explicitly.
# A silent skip here is how "106 passed, 1 skipped" got read as "the rules are
# validated", when the skipped test was the *only* mechanical validation in the run.
echo "--- External validators (promtool / amtool) ---"
EXTERNAL_TOTAL=2
EXTERNAL_RAN=0
for tool in promtool amtool; do
    if command -v "${tool}" >/dev/null 2>&1; then
        echo "  ${tool}: present ($(command -v "${tool}"))"
        EXTERNAL_RAN=$((EXTERNAL_RAN + 1))
        if [ "${tool}" = "promtool" ]; then
            # Temporal behaviour, not just syntax: does the alert fire when it should and
            # stay silent when it should not. Run explicitly so the output is visible even
            # though the pytest suite also covers it.
            if (cd tests/promtool && promtool test rules rules_test.yml >/dev/null); then
                # Count derived from the file, not written here: this line said "5 temporal
                # cases" after the file had grown to 8 -- the same prose-count drift COVERAGE.md
                # documents, in the script that reports on it.
                N_CASES=$(grep -c '^  - interval:' tests/promtool/rules_test.yml)
                echo "    promtool test rules: SUCCESS (${N_CASES} temporal cases)"
            else
                echo "    promtool test rules: FAILED"
                FAIL=1
            fi
        else
            # amtool's checks (check-config on every routing fragment, routes test on the
            # severity mapping) run inside the pytest stage above, in AmtoolTests.
            echo "    amtool: exercised by the pytest stage (AmtoolTests)"
        fi
    else
        echo "  ${tool}: NOT INSTALLED — its checks were skipped, not passed"
    fi
done
echo "  ${EXTERNAL_RAN}/${EXTERNAL_TOTAL} external validators ran"
if [ "${EXTERNAL_RAN}" -eq 0 ]; then
    echo "  NOTE: zero artifacts were executed. Everything green above is a text-level"
    echo "        result. To close this gap:"
    echo "          promtool: copy it out of a Prometheus release tarball,"
    echo "            https://github.com/prometheus/prometheus/releases (prometheus-<ver>.<os>-<arch>.tar.gz)"
    echo "            ('go install' cannot build it: prometheus's go.mod has replace/exclude directives)"
    echo "          amtool:   go install github.com/prometheus/alertmanager/cmd/amtool@latest"
fi
echo ""

echo "=== Conclusion ==="
if [ "${FAIL}" -ne 0 ]; then
    echo "FAIL — some checks did not pass"
    exit 1
fi
if [ "${EXTERNAL_RAN}" -eq 0 ]; then
    echo "PASS (text layer only) — rules are internally correct and guarded;"
    echo "     promtool/amtool did not run, so no artifact was executed."
else
    echo "PASS — text layer plus ${EXTERNAL_RAN}/${EXTERNAL_TOTAL} external validators."
fi
exit 0
