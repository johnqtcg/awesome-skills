#!/usr/bin/env bash
# All tests of the skill. Exit status: 0 verified, 3 the tests that need typst or poppler did not run, else a failure.
set -euo pipefail

TEST_DIR="$(cd "$(dirname "$0")" && pwd)/tests"

missing=""
command -v "${TYPST_BIN:-typst}" >/dev/null 2>&1 || missing="typst"
for tool in pdftotext pdftohtml pdftoppm; do
  command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
done

python3 -B -m unittest discover -s "$TEST_DIR" -p 'test_*.py' -v

echo
if [ -n "$missing" ]; then
  echo "=== Text checks passed; examples and checker were NOT verified ==="
  echo "  Not found: $missing. The tests that compile the examples or read a PDF were skipped."
  exit 3
fi
echo "=== All tests passed ==="
echo "  Verified with $("${TYPST_BIN:-typst}" --version): every example does what the text next to it"
echo "  says, and every check of check_typst.py reports a faulty document and accepts a correct one."
echo "  A line 'NOT VERIFIED' above names examples whose font or package is not available here."
echo "  Not covered: fonts of Windows and Linux, and whether a model follows the skill."
