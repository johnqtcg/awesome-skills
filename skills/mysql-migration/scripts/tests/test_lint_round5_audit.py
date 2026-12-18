"""Round-5 audit (2026-12-18): statements the server rejects outright that the
checker reported as clean, and version strings it analysed without saying so.

Probed by hand before the fix — every case below came back "0 critical":
  CREATE FULLTEXT INDEX ... ALGORITHM=INPLACE LOCK=NONE     (CREATE INDEX form)
  ALTER TABLE ... ADD ... STORED, ALGORITHM=INPLACE, LOCK=NONE  (COPY-only op)
  --mysql-version 8.0                                       (printed "8.0.0 [verified]")
  --mysql-version 10.6.12-MariaDB                           (linted as MySQL 10.6)
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import sys

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
LINTER_PATH = SKILL_DIR / "scripts" / "lint_migration.py"
MATRIX = (SKILL_DIR / "references" / "ddl-algorithm-matrix.md").read_text(encoding="utf-8")


def _load_linter():
    spec = importlib.util.spec_from_file_location("mysql_migration_linter_r5", LINTER_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lint = _load_linter()
GUARD = "SET SESSION lock_wait_timeout = 3;\n"


def ids(sql: str, version: str = "8.0.35") -> set[str]:
    return {f.check_id for f in lint.lint_text("m.sql", GUARD + sql, lint.parse_version(version))}


class TestEqualsSignIsOptional:
    """The grammar is ALGORITHM [=] ... and LOCK [=] ...; the checker required the '='."""

    def test_instant_with_lock_none_without_equals(self):
        assert "MM029" in ids("ALTER TABLE t ADD COLUMN c INT, ALGORITHM INSTANT, LOCK NONE;")

    def test_instant_on_57_without_equals(self):
        assert "MM001" in ids("ALTER TABLE t ADD COLUMN c INT, ALGORITHM INSTANT;", "5.7.44")

    def test_explicit_algorithm_without_equals_is_not_implicit(self):
        assert "MM014" not in ids("ALTER TABLE t ADD INDEX i (a), ALGORITHM INPLACE, LOCK NONE;")


class TestCreateIndexForms:
    @pytest.mark.parametrize("sql", [
        "CREATE FULLTEXT INDEX ft ON posts (body) ALGORITHM=INPLACE LOCK=NONE;",
        "CREATE FULLTEXT INDEX ft ON posts (body) LOCK NONE;",
        "CREATE SPATIAL INDEX sp ON places (geo) ALGORITHM=INPLACE LOCK=NONE;",
    ])
    def test_write_blocking_index_with_lock_none(self, sql):
        assert "MM008" in ids(sql)

    @pytest.mark.parametrize("sql", [
        "CREATE FULLTEXT INDEX ft ON posts (body) ALGORITHM=INPLACE LOCK=SHARED;",
        "CREATE INDEX i ON posts (author_id) ALGORITHM=INPLACE LOCK=NONE;",
    ])
    def test_corrected_or_ordinary_index_is_clean(self, sql):
        assert "MM008" not in ids(sql)


# label (must equal a lint.COPY_ONLY label) -> (violating INPLACE statement, version)
COPY_ONLY_CASES = {
    "dropping a primary key on its own":
        ("ALTER TABLE t DROP PRIMARY KEY, ALGORITHM=INPLACE;", "8.0.35"),
    "adding a STORED generated column":
        ("ALTER TABLE t ADD COLUMN total DECIMAL(12,2) AS (price * qty) STORED, "
         "ALGORITHM=INPLACE;", "8.0.35"),
    "changing file-per-table ENCRYPTION":
        ("ALTER TABLE t ENCRYPTION='Y', ALGORITHM=INPLACE;", "8.0.35"),
    "PARTITION BY (partitioning or re-partitioning a table)":
        ("ALTER TABLE t ALGORITHM=INPLACE, PARTITION BY HASH(id) PARTITIONS 4;", "8.0.35"),
    "REMOVE PARTITIONING":
        ("ALTER TABLE t ALGORITHM=INPLACE, REMOVE PARTITIONING;", "8.0.35"),
    "CONVERT TO CHARACTER SET on 5.7":
        ("ALTER TABLE t CONVERT TO CHARACTER SET utf8mb4, ALGORITHM=INPLACE;", "5.7.44"),
}


class TestCopyOnlyOperations:
    def test_every_copy_only_label_has_a_case(self):
        assert set(COPY_ONLY_CASES) == {label for label, _p, _h in lint.COPY_ONLY}

    @pytest.mark.parametrize("label", sorted(COPY_ONLY_CASES))
    def test_inplace_is_reported(self, label):
        sql, version = COPY_ONLY_CASES[label]
        assert "MM031" in ids(sql, version), label

    @pytest.mark.parametrize("label", sorted(COPY_ONLY_CASES))
    def test_the_corrected_copy_form_is_clean(self, label):
        sql, version = COPY_ONLY_CASES[label]
        fixed = sql.replace("ALGORITHM=INPLACE", "ALGORITHM=COPY, LOCK=SHARED")
        assert not ids(fixed, version) & {"MM031", "MM008"}, fixed

    @pytest.mark.parametrize("sql", [
        "ALTER TABLE t ADD COLUMN total DECIMAL(12,2) AS (price * qty) STORED, "
        "ALGORITHM=INPLACE, LOCK=NONE;",
        "ALTER TABLE t DROP PRIMARY KEY, ALGORITHM=INPLACE, LOCK=NONE;",
    ])
    def test_lock_none_on_copy_only_is_also_reported(self, sql):
        assert {"MM008", "MM031"} <= ids(sql)

    def test_instant_on_a_stored_column_is_never_instant(self):
        assert "MM006" in ids("ALTER TABLE t ADD COLUMN c INT AS (a + 1) STORED, ALGORITHM=INSTANT;")

    def test_the_manuals_parenthesised_form_is_recognised(self):
        assert "MM031" in ids("ALTER TABLE t1 ADD COLUMN (c2 INT GENERATED ALWAYS AS (c1 + 1) "
                              "STORED), ALGORITHM=INPLACE;")

    @pytest.mark.parametrize("sql,version", [
        ("ALTER TABLE t ADD COLUMN c INT AS (a + 1) VIRTUAL, ALGORITHM=INPLACE, LOCK=NONE;",
         "8.0.35"),
        ("ALTER TABLE t DROP PRIMARY KEY, ADD PRIMARY KEY (id, region), ALGORITHM=INPLACE, "
         "LOCK=NONE;", "8.0.35"),
        ("ALTER TABLE t ADD PRIMARY KEY (id, region), DROP PRIMARY KEY, ALGORITHM=INPLACE, "
         "LOCK=NONE;", "8.0.35"),
        ("ALTER TABLE t CONVERT TO CHARACTER SET utf8mb4, ALGORITHM=INPLACE, LOCK=SHARED;",
         "8.0.35"),
        ("ALTER TABLE t ADD INDEX i (a) COMMENT 'stored as (x)', ALGORITHM=INPLACE, LOCK=NONE;",
         "8.0.35"),
        ("ALTER TABLE t DROP COLUMN stored_total, ALGORITHM=INPLACE, LOCK=NONE;", "8.0.35"),
        ("ALTER TABLE t ADD COLUMN a INT AS (x) VIRTUAL, ADD COLUMN b INT, ALGORITHM=INPLACE;",
         "8.0.35"),
    ])
    def test_near_misses_stay_clean(self, sql, version):
        assert not ids(sql, version) & {"MM031", "MM008"}, sql


class TestCopyOnlyListIsBoundToTheMatrix:
    """Every matrix row whose best algorithm is COPY needs a decision: checked by MM031,
    covered by another check, or declared undecidable from statement text."""

    ACCOUNTED = {
        "CHANGE column data type": "UNCHECKED: needs the current type (UNCHECKED_BY_DESIGN)",
        "Extend VARCHAR across": "MM010",
        "Shrink": "UNCHECKED: needs the current width",
        "ADD STORED generated column": "adding a STORED generated column",
        "DROP PRIMARY KEY (alone)": "dropping a primary key on its own",
        "CONVERT TO CHARACTER SET": "CONVERT TO CHARACTER SET on 5.7",
        "file-per-table encryption": "changing file-per-table ENCRYPTION",
        "ADD FOREIGN KEY": "MM009",
        "PARTITION BY": "PARTITION BY (partitioning or re-partitioning a table)",
        "REMOVE PARTITIONING": "REMOVE PARTITIONING",
    }

    @staticmethod
    def _copy_rows() -> list[str]:
        rows = []
        for ln in MATRIX.split("\n"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")] if ln.startswith("|") else []
            if len(cells) >= 3 and any("COPY" in c for c in cells[1:3]):
                rows.append(cells[0])
        return rows

    def test_every_copy_row_is_accounted_for(self):
        rows = self._copy_rows()
        assert len(rows) >= len(self.ACCOUNTED), rows
        unaccounted = [r for r in rows if not any(k in r for k in self.ACCOUNTED)]
        assert not unaccounted, f"matrix COPY rows with no checker decision: {unaccounted}"

    def test_mapped_labels_exist_in_the_checker(self):
        labels = {label for label, _p, _h in lint.COPY_ONLY}
        mapped = {v for v in self.ACCOUNTED.values() if not v.startswith(("MM", "UNCHECKED"))}
        assert mapped == labels, (mapped ^ labels)


class TestVersionStrings:
    @pytest.mark.parametrize("raw", ["8.0", "5.7", "8.0.mysql_aurora.3.04.0"])
    def test_a_version_without_patch_number_is_reported(self, raw):
        f = lint.version_input_finding(raw, lint.parse_version(raw))
        assert f is not None and f.check_id == "MM028" and "no patch number" in f.message

    @pytest.mark.parametrize("raw", ["8.0.35", "5.7.44-log", "8.0.35-27"])
    def test_an_exact_version_is_not(self, raw):
        assert lint.version_input_finding(raw, lint.parse_version(raw)) is None

    def test_main_reports_it_in_the_run(self, tmp_path, capsys):
        f = tmp_path / "m.sql"
        f.write_text(GUARD + "ALTER TABLE t ADD INDEX i (a), ALGORITHM=INPLACE, LOCK=NONE;\n",
                     encoding="utf-8")
        lint.main(["--mysql-version", "8.0", "--format", "json", "--fail-on", "never", str(f)])
        found = json.loads(capsys.readouterr().out)["findings"]
        assert any(x["check_id"] == "MM028" and "no patch number" in x["message"] for x in found)

    @pytest.mark.parametrize("raw", ["10.6.12-MariaDB", "10.11.6-MariaDB-1:10.11.6+maria~ubu2204"])
    def test_mariadb_is_refused_not_linted(self, raw, tmp_path, capsys):
        f = tmp_path / "m.sql"
        f.write_text("ALTER TABLE t ADD COLUMN IF NOT EXISTS c INT;\n", encoding="utf-8")
        rc = lint.main(["--mysql-version", raw, str(f)])
        err = capsys.readouterr().err
        assert rc == 2 and re.search(r"MariaDB, not MySQL", err), (rc, err)
