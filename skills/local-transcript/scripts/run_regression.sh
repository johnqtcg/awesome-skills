#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== local-transcript regression tests ==="
if python3 -c 'import pytest, reportlab, docx, opencc' 2>/dev/null; then
  runner=(python3)
elif command -v uv >/dev/null; then
  runner=(uv run --no-project --with 'pytest>=8,<9' --with reportlab --with python-docx
          --with opencc-python-reimplemented python)
else
  echo "Cannot run: python3 lacks pytest/reportlab/python-docx/opencc and uv is not installed." >&2
  exit 2
fi
"${runner[@]}" -m pytest "${SCRIPT_DIR}/tests" -v --tb=short "$@"
