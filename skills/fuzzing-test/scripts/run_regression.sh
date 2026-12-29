#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VALIDATOR="${SKILL_CREATOR_VALIDATOR:-$HOME/.codex/skills/.system/skill-creator/scripts/quick_validate.py}"

echo "[1/2] Validate skill frontmatter"
if [[ -f "${VALIDATOR}" ]] && ! python3 -c "import yaml" >/dev/null 2>&1; then
  # A missing dependency of the validator says nothing about the skill, and stopping here
  # would keep every test below from running.
  echo "SKIPPED: quick_validate needs PyYAML (python3 -m pip install -r requirements.txt)"
elif [[ -f "${VALIDATOR}" ]]; then
  python3 "${VALIDATOR}" "${SKILL_DIR}"
else
  echo "validator not found at ${VALIDATOR}; skip quick_validate"
fi

echo "[2/2] Run regression tests"
python3 -m unittest discover -s "${SKILL_DIR}/scripts/tests" -p "test_*.py" -v

echo "fuzzing-test skill regression checks passed"
