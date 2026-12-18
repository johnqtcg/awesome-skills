#!/usr/bin/env bash
# Run all regression checks for the oracle-migration skill.
#
# Stage 3 is the one that matters most: the golden fixtures are fed to the real checker
# and its output is compared against per-fixture expectations, so a fixture can no longer
# pass by restating its own conclusion.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEST_DIR="${SCRIPT_DIR}/tests"

echo "[1/6] Syntax check of the shipped scripts"
# compile() in memory rather than py_compile: py_compile writes bytecode, and macOS's
# system Python puts it under ~/Library/Caches, which a sandboxed run cannot write --
# the stage then failed on a permission error that said nothing about the scripts.
python3 -c 'import sys; [compile(open(p, encoding="utf-8").read(), p, "exec") for p in sys.argv[1:]]' \
  "${SCRIPT_DIR}/lint_migration.py" "${SCRIPT_DIR}/mutation_sweep.py"
NOT_RUN=""

# Discovered, not enumerated. Naming the files individually meant a new test module
# (test_server_harness.py) sat in the directory without ever being run by the runner.
echo "[2/6] Test suite (contract, fact-drift guards, golden scenarios, server harness)"
python3 -m pytest "${TEST_DIR}" -q --no-header

echo "[3/6] Coverage document matches the live suite"
python3 "${TEST_DIR}/report_coverage.py" --check

echo "[4/6] Checker self-test: a known-bad script must exit 1, a clean one must exit 0"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/oracle-migration-regression.XXXXXX")"
trap 'rm -rf "${TMP}"' EXIT

cat >"${TMP}/bad.sql" <<'SQL'
ALTER TABLE orders ADD CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users(id);
SQL
cat >"${TMP}/good.sql" <<'SQL'
ALTER SESSION SET DDL_LOCK_TIMEOUT = 3;
ALTER TABLE orders ADD (tracking_id VARCHAR2(50));
SQL

if python3 "${SCRIPT_DIR}/lint_migration.py" "${TMP}/bad.sql" >/dev/null 2>&1; then
  echo "FAIL: checker exited 0 on a script with critical findings" >&2
  exit 1
fi
if ! python3 "${SCRIPT_DIR}/lint_migration.py" "${TMP}/good.sql" >/dev/null 2>&1; then
  echo "FAIL: checker exited non-zero on a clean script" >&2
  exit 1
fi

echo "[5/6] Mutation sweep (are the assertions load-bearing?)"
if [ "${SKIP_MUTATION_SWEEP:-0}" = "1" ]; then
  echo "      skipped via SKIP_MUTATION_SWEEP=1"
  NOT_RUN="${NOT_RUN} mutation-sweep"
else
  python3 "${SCRIPT_DIR}/mutation_sweep.py"
fi

# The probe script exits 0 when ORACLE_TEST_DSN is unset ("not requested"). That is
# not a pass: no server was asked. CI runs pytest directly, not this runner, so the
# runner can afford to say so in its exit code (3, as pg-migration's does).
echo "[6/6] Server verification (skipped unless ORACLE_TEST_DSN is set)"
bash "${SCRIPT_DIR}/verify_against_server.sh"
[ -z "${ORACLE_TEST_DSN:-}" ] && NOT_RUN="${NOT_RUN} server-verification"

echo ""
if [ -n "${NOT_RUN}" ]; then
  echo "oracle-migration skill regression checks INCOMPLETE (exit 3)."
  echo "  Everything that ran passed. Not run:${NOT_RUN}."
  echo "  Server verification: ORACLE_TEST_DSN=... ORACLE_ALLOW_DDL=1 bash scripts/verify_against_server.sh"
  exit 3
fi
echo "oracle-migration skill regression checks passed."
