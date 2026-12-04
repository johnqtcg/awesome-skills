#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "[1/2] Validate skill frontmatter"
# The suite below checks the frontmatter. An external validator runs only when asked for:
# the old default, $HOME/.codex/skills/.system/skill-creator/scripts/quick_validate.py, lives
# outside this repository, and where it existed without PyYAML it stopped this script before
# a single test ran (2026-12-04).
if [[ -n "${SKILL_CREATOR_VALIDATOR:-}" ]]; then
  python3 "${SKILL_CREATOR_VALIDATOR}" "${SKILL_DIR}"
else
  echo "external validator not requested (set SKILL_CREATOR_VALIDATOR to run one)"
fi

echo "[2/2] Run regression tests"
python3 -m unittest discover -s "${SKILL_DIR}/scripts/tests" -p "test_*.py" -v

echo "unit-test skill regression checks passed"
