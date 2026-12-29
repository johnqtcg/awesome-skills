"""Behavioral tests for scripts/lint_doc.py — the mechanical scorecard layer.

Each test feeds a real markdown document through the linter (imported as a
module for finding-level assertions, plus one subprocess test for the CLI
exit-code contract).
"""

import copy
import datetime
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "lint_doc.py"
spec = importlib.util.spec_from_file_location("lint_doc", SCRIPT)
lint_doc = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = lint_doc
spec.loader.exec_module(lint_doc)


# The staleness check needs a reference date. Pinning it keeps these assertions deterministic:
# with the system date, every "no findings" test would start failing on its own a year after
# GOOD_DOC was written, and the failure would look like a code regression.
TODAY = datetime.date(2026, 6, 15)

GOOD_DOC = """---
title: Deploy Redis Cluster
owner: alice
status: active
last_updated: 2026-06-11
applicable_versions: Redis 7.2+
review_cadence: monthly
---

# Deploy Redis Cluster

**Conclusion first**: run `make deploy-redis` and verify with the steps below.

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| port | int | yes | 6379 | listener port |

```bash
make deploy-redis
```

使用 Redis 集群部署 3 个节点。

## Maintenance

Update when the deploy script or the Redis major version changes.
"""


def checks(findings):
    return {f.check for f in findings}


def config(section, **values):
    cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
    cfg[section].update(values)
    return cfg


def lint(doc, doc_type=None, config=None, today=TODAY):
    """Every test lints against a pinned date — see TODAY."""
    return lint_doc.lint(doc, doc_type, config, today)


class LintDocTests(unittest.TestCase):
    def test_good_doc_has_no_findings(self):
        findings = lint(GOOD_DOC, "task")
        self.assertEqual([], findings, [str(f) for f in findings])

    def test_missing_metadata_is_critical(self):
        doc = "# Title\n\nbody\n"
        findings = lint(doc)
        crit = [f for f in findings if f.severity == lint_doc.CRITICAL]
        self.assertEqual({"metadata"}, {f.check for f in crit})
        # `title` joined the required set: the metadata block names it, but nothing checked it.
        self.assertEqual(4, len(crit), "title, owner, status, last_updated all missing")
        self.assertEqual(
            {"title", "owner", "status", "last_updated"},
            {f.message.split("`")[1] for f in crit},
        )

    def test_all_blank_table_row_is_not_a_separator(self):
        """The separator test was `^\\s*\\|[\\s:|-]+\\|\\s*$`. That class admits spaces and pipes,
        so an entirely blank data row matched it and was SKIPPED — a parameter table with nothing
        filled in produced zero findings and passed the reference-doc Critical gate."""
        body = "| Field | Type |\n|-------|------|\n|       |      |\n"
        findings = lint_doc.check_tables(body, 0, lint_doc.CRITICAL)
        self.assertTrue(findings, "an all-blank data row must be reported, not skipped")
        self.assertTrue(all(f.check == "table-cells" for f in findings))
        self.assertEqual(lint_doc.CRITICAL, findings[0].severity)

    def test_separator_row_recognition(self):
        for line, want in (
            ("|-------|------|", True),
            ("|:------|-----:|", True),
            ("| :---: | ---- |", True),
            ("|       |      |", False),   # blank data row
            ("|   -   |      |", False),   # the blank second cell disqualifies the row
            ("| a | b |", False),
            # GFM §4.10: one hyphen is a delimiter cell, and the outer pipes are optional.
            ("|-|-|", True),
            ("| :-: | - |", True),
            ("--- | ---", True),
            ("---", False),                # thematic break / setext underline: no pipe
        ):
            with self.subTest(line=line):
                self.assertEqual(want, lint_doc.is_separator_row(line))

    def test_empty_reference_table_still_fails_for_a_real_doc(self):
        """End-to-end: the bypass mattered because it let an unfilled data dictionary through."""
        doc = GOOD_DOC + (
            "\n## Parameters\n\n| Field | Type | Required |\n|-------|------|----------|\n"
            "|       |      |          |\n")
        names = [f.check for f in lint(doc, "reference")
                 if f.severity == lint_doc.CRITICAL]
        self.assertIn("table-cells", names)

    def test_calendar_invalid_date_is_critical(self):
        """Shape-only validation let `2026-99-99` through, so any staleness audit built on
        last_updated was unsound."""
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2026-99-99")
        hits = [f for f in lint(doc) if f.check == "date-format"]
        self.assertEqual(1, len(hits), "an impossible calendar date must be rejected")
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)
        self.assertIn("real calendar date", hits[0].message)

    def test_valid_leap_day_accepted(self):
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2024-02-29")
        self.assertEqual([], [f for f in lint(doc) if f.check == "date-format"])

    def test_unclosed_code_fence_is_critical(self):
        """An unclosed fence makes every fence-skipping check blind to the rest of the file."""
        doc = GOOD_DOC + "\n```go\nfunc main() {}\n"
        hits = [f for f in lint(doc) if f.check == "fence-balance"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)

    def test_balanced_fences_accepted(self):
        doc = GOOD_DOC + "\n```go\nfunc main() {}\n```\n"
        self.assertEqual([], [f for f in lint(doc) if f.check == "fence-balance"])

    def test_applicable_versions_warned_when_body_pins_a_version(self):
        # GOOD_DOC already declares the field, so remove it to exercise the check.
        doc = GOOD_DOC.replace("applicable_versions: Redis 7.2+\n", "")
        doc += "\nRequires Redis 7.2.1 or later.\n"
        self.assertIn("applicable-versions", checks(lint(doc)))

    def test_applicable_versions_satisfied_when_declared(self):
        doc = GOOD_DOC + "\nRequires Redis 7.2.1 or later.\n"
        self.assertNotIn("applicable-versions", checks(lint(doc)))

    def test_applicable_versions_not_demanded_without_a_version_mention(self):
        """No false positives on docs that pin nothing."""
        doc = GOOD_DOC.replace("applicable_versions: Redis 7.2+\n", "")
        self.assertNotIn("applicable-versions", checks(lint(doc)))

    def test_bad_status_and_date_are_critical(self):
        doc = GOOD_DOC.replace("status: active", "status: WIP").replace(
            "last_updated: 2026-06-11", "last_updated: June 2026")
        names = checks(lint(doc))
        self.assertIn("status-value", names)
        self.assertIn("date-format", names)

    def test_tbd_table_cell_critical_for_reference(self):
        doc = GOOD_DOC.replace("| yes |", "| TBD |")
        findings = lint(doc, "reference")
        hits = [f for f in findings if f.check == "table-cells"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)

    def test_tbd_table_cell_warning_for_task(self):
        doc = GOOD_DOC.replace("| yes |", "| TBD |")
        findings = lint(doc, "task")
        hits = [f for f in findings if f.check == "table-cells"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.WARNING, hits[0].severity)

    def test_empty_table_cell_detected(self):
        doc = GOOD_DOC.replace("| yes |", "|  |")
        self.assertIn("table-cells", checks(lint(doc, "reference")))

    def test_overweight_title_warned(self):
        doc = GOOD_DOC.replace(
            "# Deploy Redis Cluster",
            "# Deploying And Operating Redis Clusters Across Multiple Production Regions")
        hits = [f for f in lint(doc) if f.check == "title-weight"]
        self.assertTrue(hits, "an over-budget title must warn")
        self.assertEqual(lint_doc.WARNING, hits[0].severity)

    def test_filler_title_warned_at_any_length(self):
        doc = GOOD_DOC.replace("# Deploy Redis Cluster", "# A Guide To Redis")
        hits = [f for f in lint(doc) if f.check == "title-weight"]
        self.assertTrue(any("filler" in f.message for f in hits),
                        "SPA rejects filler regardless of length")

    def test_identifier_prefixed_title_is_not_penalised(self):
        """The skill's own recommended RFC title was 45 chars and tripped its own linter under
        the flat 20-char rule. The ID prefix aids search; it is not padding."""
        doc = GOOD_DOC.replace(
            "# Deploy Redis Cluster",
            "# RFC-042: Migrate to Event-Driven Architecture")
        self.assertEqual([], [f for f in lint(doc) if f.check == "title-weight"],
                         "the skill's own example title must pass its own linter")

    def test_cjk_title_budget_is_not_latin_char_count(self):
        """20 CJK characters carry far more than 20 Latin characters; a single character
        threshold is not comparable across scripts."""
        short_cjk = GOOD_DOC.replace("# Deploy Redis Cluster", "# 部署 Redis 集群")
        self.assertEqual([], [f for f in lint(short_cjk) if f.check == "title-weight"])
        long_cjk = GOOD_DOC.replace(
            "# Deploy Redis Cluster",
            "# 在多个生产区域部署并运维分布式缓存集群的完整操作流程说明")
        self.assertTrue([f for f in lint(long_cjk) if f.check == "title-weight"],
                        "an over-budget CJK title must still warn")

    def test_multiple_h1_warned(self):
        doc = GOOD_DOC + "\n# Second Title\n"
        self.assertIn("single-h1", checks(lint(doc)))

    def test_untagged_code_fence_warned(self):
        doc = GOOD_DOC.replace("```bash", "```")
        self.assertIn("code-fence-lang", checks(lint(doc)))

    def test_pangu_violation_detected_with_line(self):
        doc = GOOD_DOC.replace("使用 Redis 集群部署 3 个节点。", "使用Redis集群部署3个节点。")
        hits = [f for f in lint(doc) if f.check == "pangu-spacing"]
        self.assertEqual(1, len(hits), "one line, one finding")
        self.assertIn("用R", hits[0].message)

    def test_pangu_ignores_inline_code_and_fences(self):
        doc = GOOD_DOC + "\n运行 `make部署target` 命令。\n\n```text\n中文mixed内容\n```\n"
        hits = [f for f in lint(doc) if f.check == "pangu-spacing"]
        self.assertEqual([], [str(f) for f in hits])

    def test_pangu_detected_on_line_with_cjk_slash(self):
        """Regression: URL_RE was \\w-based, and Python \\w matches CJK — prose
        like 读/写 was treated as a path, swallowing surrounding CJK text and
        masking the real violation (使用Redis) on the same line."""
        doc = GOOD_DOC + "\n支持读/写分离且使用Redis部署。\n"
        hits = [f for f in lint(doc) if f.check == "pangu-spacing"]
        self.assertEqual(1, len(hits), [str(f) for f in hits])
        self.assertIn("用R", hits[0].message)

    def test_pangu_still_exempts_real_paths_and_urls(self):
        doc = GOOD_DOC + (
            "\n配置文件位于config/app.yaml中。"
            "\n安装到/usr/local/bin目录,详见 https://example.com/docs 页面。\n"
        )
        hits = [f for f in lint(doc) if f.check == "pangu-spacing"]
        self.assertEqual([], [str(f) for f in hits])

    def test_h1_inside_code_fence_not_counted(self):
        doc = GOOD_DOC + "\n```markdown\n# Not A Real Title\n```\n"
        self.assertNotIn("single-h1", checks(lint(doc)))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.md"
            good.write_text(GOOD_DOC, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(good), "--type", "task"],
                capture_output=True, text=True)
            self.assertEqual(0, proc.returncode, proc.stdout)

            bad = Path(tmp) / "bad.md"
            bad.write_text("# No Metadata At All\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(bad)],
                capture_output=True, text=True)
            self.assertEqual(1, proc.returncode)

            warn_only = Path(tmp) / "warn.md"
            warn_only.write_text(GOOD_DOC.replace("```bash", "```"), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(warn_only), "--strict"],
                capture_output=True, text=True)
            self.assertEqual(1, proc.returncode, "--strict must fail on warnings")

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(Path(tmp) / "missing.md")],
                capture_output=True, text=True)
            self.assertEqual(2, proc.returncode)


class StalenessTests(unittest.TestCase):
    """`last_updated` used to be checked for *shape* only.

    `2000-01-01` produced `0 critical, 0 warning` — so the skill's headline anti-staleness
    claim rested on a field nothing ever compared against a clock.
    """

    def test_a_26_year_old_document_is_reported(self):
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2000-01-01")
        hits = [f for f in lint(doc, "task") if f.check == "staleness"]
        self.assertEqual(1, len(hits), "an ancient last_updated must be reported")
        self.assertIn("days old", hits[0].message)

    def test_active_status_on_a_stale_doc_names_the_remedy(self):
        """`active` asserts the content is correct, so the fix is the status, not just the date."""
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2000-01-01")
        hits = [f for f in lint(doc, "task") if f.check == "staleness"]
        self.assertIn("needs-update", hits[0].message)

    def test_a_status_that_warns_the_reader_is_named(self):
        """Such a document is still reported, but the workflow in docs-as-code.md must be able to
        tell it from one whose author has done nothing."""
        for status, warns in (("needs-update", True), ("deprecated", True), ("active", False),
                              ("draft", False)):
            doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2000-01-01")
            doc = doc.replace("status: active", f"status: {status}")
            hits = [f for f in lint(doc, "task") if f.check == "staleness"]
            with self.subTest(status=status):
                self.assertEqual(1, len(hits))
                self.assertEqual(warns, "already warns the reader" in hits[0].message)

    def test_a_future_date_is_an_error_whatever_the_status(self):
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2030-01-01")
        doc = doc.replace("status: active", "status: needs-update")
        hits = [f for f in lint(doc, "task") if f.check == "staleness"]
        self.assertNotIn("already warns the reader", hits[0].message)

    def test_fresh_document_is_silent(self):
        self.assertEqual([], [f for f in lint(GOOD_DOC, "task") if f.check == "staleness"])

    def test_future_date_is_reported(self):
        """A post-dated document cannot be audited; it also defeats every age comparison."""
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2030-01-01")
        hits = [f for f in lint(doc, "task") if f.check == "staleness"]
        self.assertEqual(1, len(hits))
        self.assertIn("future", hits[0].message)

    def test_declared_cadence_tightens_the_window(self):
        """A monthly-cadence runbook is stale long before the 365-day default fires."""
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2026-01-05")
        monthly = [f for f in lint(doc, "task") if f.check == "staleness"]
        self.assertEqual(1, len(monthly), "161 days > monthly(30) + grace(30)")
        self.assertIn("review_cadence=monthly", monthly[0].message)

        annual = doc.replace("review_cadence: monthly\n", "")
        self.assertEqual(
            [], [f for f in lint(annual, "task") if f.check == "staleness"],
            "without a cadence the same document is inside the 365-day default")

    def test_cadence_window_is_configurable(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["staleness"]["max_age_days"] = 1
        doc = GOOD_DOC.replace("review_cadence: monthly\n", "")
        self.assertTrue([f for f in lint(doc, "task", cfg) if f.check == "staleness"])

    def test_staleness_can_be_switched_off(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["staleness"]["enabled"] = False
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2000-01-01")
        self.assertEqual([], [f for f in lint(doc, "task", cfg) if f.check == "staleness"])

    def test_unparseable_date_is_left_to_the_date_format_check(self):
        """Two findings for one defect is noise; date-format already owns this case."""
        doc = GOOD_DOC.replace("last_updated: 2026-06-11", "last_updated: 2026-99-99")
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "staleness"])


class CadenceValueTests(unittest.TestCase):
    """A cadence the linter did not know was read as "no cadence declared". With `montly` the
    365-day default applied without a word, and a monthly runbook five months overdue produced
    no finding at all."""

    def cadence(self, value, date="2026-01-05"):
        return GOOD_DOC.replace("review_cadence: monthly", f"review_cadence: {value}").replace(
            "last_updated: 2026-06-11", f"last_updated: {date}")

    def test_an_unknown_value_is_reported_with_the_accepted_names(self):
        self.assertEqual({"staleness"}, checks(lint(self.cadence("monthly"), "task")))
        findings = lint(self.cadence("montly"), "task")
        self.assertEqual(["cadence-value"], [f.check for f in findings],
                         "one defect, one finding")
        for part in ("'montly'", "biannually", "monthly", "quarterly", "365 days"):
            self.assertIn(part, findings[0].message)

    def test_a_bad_date_does_not_hide_it(self):
        for date in ("2026-06-11", "2030-01-01", "2026-99-99"):
            with self.subTest(date=date):
                self.assertIn("cadence-value",
                              checks(lint(self.cadence("montly", date), "task")))

    def test_a_repository_can_add_its_own_name_in_any_case(self):
        own = config("staleness", cadence_days={"monthly": 30, "Weekly": 7})
        findings = lint(self.cadence("weekly"), "task", own)
        self.assertEqual(["staleness"], [f.check for f in findings])
        self.assertIn("37-day", findings[0].message)
        self.assertNotIn("cadence-value", checks(lint(self.cadence("Quarterly"), "task")))

    def test_it_is_silent_where_the_cadence_is_not_used(self):
        for cfg in (config("staleness", enabled=False), config("metadata", location="none")):
            self.assertNotIn("cadence-value", checks(lint(self.cadence("montly"), "task", cfg)))


class MaintenanceTriggerTests(unittest.TestCase):
    def test_task_doc_without_a_trigger_is_reported(self):
        doc = (GOOD_DOC.replace("review_cadence: monthly\n", "")
                       .split("## Maintenance")[0])
        hits = [f for f in lint(doc, "task") if f.check == "maintenance"]
        self.assertEqual(1, len(hits))

    def test_a_maintenance_heading_satisfies_it(self):
        doc = GOOD_DOC.replace("review_cadence: monthly\n", "")
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "maintenance"])

    def test_a_declared_cadence_satisfies_it(self):
        doc = GOOD_DOC.split("## Maintenance")[0]
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "maintenance"])

    def test_chinese_heading_satisfies_it(self):
        doc = (GOOD_DOC.replace("review_cadence: monthly\n", "")
                       .replace("## Maintenance", "## 维护与更新触发条件"))
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "maintenance"])

    def test_concept_docs_are_not_asked_for_one(self):
        doc = (GOOD_DOC.replace("review_cadence: monthly\n", "")
                       .split("## Maintenance")[0])
        self.assertEqual([], [f for f in lint(doc, "concept") if f.check == "maintenance"])

    def test_a_maintenance_word_in_prose_does_not_count(self):
        """Only a heading counts — otherwise the word `maintenance` anywhere disables the check."""
        doc = ((GOOD_DOC.replace("review_cadence: monthly\n", "").split("## Maintenance")[0])
               + "\nThis runbook needs maintenance eventually.\n")
        self.assertTrue([f for f in lint(doc, "task") if f.check == "maintenance"])


class ReferenceTableColumnTests(unittest.TestCase):
    """A table reduced to `Field | Description` used to score a perfect pass: every cell
    non-empty, three quarters of the parameter contract absent."""

    HEADER = "\n## Request Parameters\n\n"

    def table(self, header_row, sep, *rows):
        return GOOD_DOC + self.HEADER + "\n".join([header_row, sep, *rows]) + "\n"

    def test_field_and_description_only_is_critical(self):
        doc = self.table("| Field | Description |", "|---|---|", "| user_id | the user |")
        hits = [f for f in lint(doc, "reference") if f.check == "table-columns"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)
        for want in ("type", "required", "default"):
            self.assertIn(want, hits[0].message)

    def test_complete_table_passes(self):
        doc = self.table(
            "| Field | Type | Required | Default | Description |", "|---|---|---|---|---|",
            "| user_id | string | yes | none | the user |")
        self.assertEqual([], [f for f in lint(doc, "reference") if f.check == "table-columns"])

    def test_chinese_columns_are_accepted(self):
        doc = self.table(
            "| 字段 | 类型 | 是否必填 | 默认值 | 说明 |", "|---|---|---|---|---|",
            "| user_id | string | 是 | 无 | 用户标识 |")
        self.assertEqual([], [f for f in lint(doc, "reference") if f.check == "table-columns"])

    def test_error_code_table_is_not_a_parameter_table(self):
        """Error-code, changelog and compatibility tables share a reference doc legitimately."""
        doc = GOOD_DOC + (
            "\n## Error Codes\n\n| Code | HTTP Status | Trigger | Action |\n"
            "|---|---|---|---|\n| E1 | 404 | missing | retry |\n")
        self.assertEqual([], [f for f in lint(doc, "reference") if f.check == "table-columns"])

    def test_non_reference_types_are_untouched(self):
        """The scorecard tags this Critical item `[reference]` only."""
        doc = self.table("| Field | Description |", "|---|---|", "| user_id | the user |")
        for doc_type in ("task", "concept", "troubleshooting", "design", None):
            with self.subTest(doc_type=doc_type):
                self.assertEqual(
                    [], [f for f in lint(doc, doc_type) if f.check == "table-columns"])

    def test_an_unrelated_section_needs_two_columns_before_it_fires(self):
        """Corroboration rule. `Field | Value` under a neutral heading is an explanatory table,
        not an API dictionary — forcing this repository's 987 markdown files through
        `--type reference` produced 39 findings on exactly that shape, and a CRITICAL false
        positive blocks delivery of a correct document."""
        neutral = GOOD_DOC + (
            "\n## How It Works\n\n| Field | Value |\n|---|---|\n| port | 6379 |\n")
        self.assertEqual([], [f for f in lint(neutral, "reference")
                              if f.check == "table-columns"])

        # Two of the four present is itself evidence the author intended a parameter table.
        partial = GOOD_DOC + (
            "\n## How It Works\n\n| Field | Type | Required |\n|---|---|---|\n"
            "| port | int | yes |\n")
        self.assertTrue([f for f in lint(partial, "reference") if f.check == "table-columns"])

    def test_required_column_set_is_configurable(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["tables"]["reference_required_columns"] = ["type"]
        doc = self.table("| Field | Type |", "|---|---|", "| port | int |")
        self.assertEqual([], [f for f in lint(doc, "reference", cfg)
                              if f.check == "table-columns"])


class CommonMarkFenceTests(unittest.TestCase):
    """Five checks each re-derived fence state from `line.startswith("```")`.

    That missed `~~~` entirely, so a `~~~yaml` block was linted as prose — the CJK inside it
    was reported as a pangu violation. It also mis-tracked four-backtick wrappers, so H1s and
    untagged fences *inside* a fenced example counted as real ones.
    """

    def test_pangu_inside_a_tilde_fence_is_not_reported(self):
        doc = GOOD_DOC + "\n~~~yaml\ncache:\n  addr: 使用Redis集群\n~~~\n"
        self.assertEqual([], [f for f in lint(doc) if f.check == "pangu-spacing"])

    def test_untagged_tilde_fence_is_reported(self):
        doc = GOOD_DOC + "\n~~~\nplain text\n~~~\n"
        self.assertIn("code-fence-lang", checks(lint(doc)))

    def test_unclosed_tilde_fence_is_critical(self):
        doc = GOOD_DOC + "\n~~~yaml\nkey: value\n"
        hits = [f for f in lint(doc) if f.check == "fence-balance"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)

    def test_a_backtick_fence_is_not_closed_by_a_tilde_fence(self):
        doc = GOOD_DOC + "\n```yaml\nkey: value\n~~~\n"
        self.assertTrue([f for f in lint(doc) if f.check == "fence-balance"])

    def test_inner_triple_backticks_nest_inside_a_four_backtick_fence(self):
        """CommonMark: a closer needs at least as many backticks as the opener."""
        doc = GOOD_DOC + "\n````markdown\n# Inner H1\n\n```\nuntagged\n```\n````\n"
        names = checks(lint(doc))
        self.assertNotIn("single-h1", names, "an H1 inside a fenced example is not a real H1")
        self.assertNotIn("code-fence-lang", names, "nor is the inner fence a real fence")
        self.assertNotIn("fence-balance", names)

    def test_an_info_string_never_closes_a_fence(self):
        """```go cannot close ``` — so this document has one block, not two."""
        doc = GOOD_DOC + "\n```\nouter\n```go\nstill inside\n```\n"
        self.assertEqual([], [f for f in lint(doc) if f.check == "fence-balance"])

    def test_scan_reports_fence_state_for_delimiters_and_contents(self):
        rows = list(lint_doc.scan("a\n~~~py\nb\n~~~\nc\n"))
        self.assertEqual([False, True, True, True, False], [r[2] for r in rows])


class TitleH1MatchTests(unittest.TestCase):
    def test_divergent_title_and_h1_are_reported(self):
        doc = GOOD_DOC.replace("# Deploy Redis Cluster", "# Configure Kafka Consumer Groups")
        hits = [f for f in lint(doc, "task") if f.check == "title-h1-match"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.WARNING, hits[0].severity)

    def test_matching_title_and_h1_are_silent(self):
        self.assertEqual([], [f for f in lint(GOOD_DOC, "task") if f.check == "title-h1-match"])

    def test_identifier_prefix_difference_is_tolerated(self):
        """`RFC-042: Migrate to X` and `Migrate to X` are the same document."""
        doc = GOOD_DOC.replace(
            "title: Deploy Redis Cluster", "title: 'RFC-042: Deploy Redis Cluster'")
        self.assertEqual([], [f for f in lint(doc, "design") if f.check == "title-h1-match"])

    def test_case_and_trailing_punctuation_are_ignored(self):
        doc = GOOD_DOC.replace("# Deploy Redis Cluster", "# deploy redis cluster.")
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "title-h1-match"])

    def test_check_is_configurable_for_repos_with_a_long_nav_title(self):
        """A deliberate long-sidebar-title convention turns this off rather than losing."""
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["title"]["require_h1_match"] = False
        doc = GOOD_DOC.replace("# Deploy Redis Cluster", "# Something Else Entirely")
        self.assertEqual([], [f for f in lint(doc, "task", cfg)
                              if f.check == "title-h1-match"])


class PanguSpacingTests(unittest.TestCase):
    """The rule is "exactly one space", but only the zero-space case was detected."""

    def wrap(self, line):
        return GOOD_DOC + "\n" + line + "\n"

    def test_two_spaces_are_reported(self):
        hits = [f for f in lint(self.wrap("官方建议 SKILL 控制在  500 行以内。"))
                if f.check == "pangu-spacing"]
        self.assertEqual(1, len(hits))
        self.assertIn("exactly one", hits[0].message)

    def test_inline_code_does_not_fabricate_a_double_space(self):
        """The regression that mattered: exempt spans were deleted rather than replaced, which
        merged the spaces around them. `中 `git-commit` skill` became `中  skill`, and the rule
        reported a double space the author never wrote — 78 findings across this repository,
        every one of them false."""
        for line in (
            "这次 CI 正是由 §8.1 中 `git-commit` skill 的提交触发的。",
            "以下代码交给 `go-code-reviewer` Skill 处理：",
            "### 4.2 `铁律` 要写得这么绝对",
            "见 docs/api/reference.md 的说明。",
        ):
            with self.subTest(line=line):
                self.assertEqual(
                    [], [f for f in lint(self.wrap(line)) if f.check == "pangu-spacing"],
                    "an exempt span must not manufacture a spacing violation")

    def test_four_or_more_spaces_are_left_alone(self):
        """In Markdown that is indentation or column alignment, not prose spacing."""
        self.assertEqual([], [f for f in lint(self.wrap("字段    Redis    值"))
                              if f.check == "pangu-spacing"])

    def test_table_padding_is_not_prose_spacing(self):
        doc = GOOD_DOC + "\n| 名称   | Type |\n|---|---|\n| 端口   | int |\n"
        self.assertEqual([], [f for f in lint(doc) if f.check == "pangu-spacing"])

    def test_a_missing_space_in_a_table_row_is_reported(self):
        """Only the extra-space half ignores table rows. A cell that glues CJK to Latin is
        wrong for the reader wherever it stands."""
        doc = GOOD_DOC + "\n| 名称   | 说明 |\n|---|---|\n| 端口   | 使用Redis默认值 |\n"
        hits = [f for f in lint(doc) if f.check == "pangu-spacing"]
        self.assertEqual(1, len(hits), [str(f) for f in hits])
        self.assertIn("missing space", hits[0].message)
        self.assertEqual(len(doc.splitlines()), hits[0].line)

    def test_multi_space_rule_is_configurable(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["pangu"]["flag_multiple_spaces"] = False
        self.assertEqual([], [f for f in lint(self.wrap("控制在  500 行"), None, cfg)
                              if f.check == "pangu-spacing"])

    def test_pangu_can_be_switched_off_entirely(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["pangu"]["enabled"] = False
        self.assertEqual([], [f for f in lint(self.wrap("使用Redis集群"), None, cfg)
                              if f.check == "pangu-spacing"])


class ConfigTests(unittest.TestCase):
    """Gate 1 says the repository's convention outranks this skill's defaults. Before
    `.techdocrc.json` the linter could not honour that: frontmatter location, the four field
    names and the status vocabulary were all hard-coded, so a repo using footer metadata or a
    `maintainer:` field was told its own standard was a Critical lint failure."""

    def test_defaults_are_unchanged_without_a_config(self):
        cfg, path = lint_doc.load_config(None, Path(tempfile.gettempdir()) / "nowhere.md")
        self.assertIsNone(path)
        self.assertEqual(lint_doc.DEFAULT_CONFIG, cfg)

    def test_alias_lets_a_repo_keep_its_own_field_name(self):
        doc = GOOD_DOC.replace("owner: alice", "maintainer: alice")
        self.assertIn("metadata", checks(lint(doc, "task")))

        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["metadata"]["aliases"] = {"owner": ["maintainer"]}
        self.assertEqual([], [f for f in lint(doc, "task", cfg) if f.check == "metadata"])

    def test_status_vocabulary_is_configurable(self):
        doc = GOOD_DOC.replace("status: active", "status: published")
        self.assertIn("status-value", checks(lint(doc, "task")))

        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["metadata"]["status_values"] = ["published", "wip"]
        self.assertEqual([], [f for f in lint(doc, "task", cfg) if f.check == "status-value"])

    def test_required_field_set_is_configurable(self):
        doc = GOOD_DOC.replace("owner: alice\n", "")
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["metadata"]["required"] = ["title", "status", "last_updated"]
        self.assertEqual([], [f for f in lint(doc, "task", cfg) if f.check == "metadata"])

    def test_footer_metadata_location(self):
        body = ("# Deploy Redis Cluster\n\nBody paragraph.\n\n## Maintenance\n\nOn change.\n"
                "\n---\ntitle: Deploy Redis Cluster\nowner: alice\nstatus: active\n"
                "last_updated: 2026-06-11\n---\n")
        self.assertTrue([f for f in lint(body, "task") if f.check == "metadata"],
                        "with the default frontmatter setting the block is invisible")

        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["metadata"]["location"] = "footer"
        self.assertEqual([], [f for f in lint(body, "task", cfg) if f.check == "metadata"])

    def test_location_none_skips_metadata_and_staleness(self):
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["metadata"]["location"] = "none"
        doc = "# Deploy Redis Cluster\n\nBody.\n\n## Maintenance\n\nOn change.\n"
        names = checks(lint(doc, "task", cfg))
        self.assertNotIn("metadata", names)
        self.assertNotIn("staleness", names)

    # A task document that names a version and carries no metadata block.
    NO_BLOCK = "# Deploy Redis Cluster\n\nRequires Redis 7.2.1.\n"

    def test_location_none_asks_for_no_metadata_field(self):
        """The repository forbids the block, so asking for a field inside it cannot be met. The
        linter still demanded `applicable_versions` and offered a `review_cadence` field."""
        self.assertIn("applicable-versions", checks(lint(self.NO_BLOCK, "task")))
        findings = lint(self.NO_BLOCK, "task", config("metadata", location="none"))
        self.assertEqual(["maintenance"], [f.check for f in findings])
        self.assertNotIn("review_cadence", findings[0].message)
        self.assertIn("review_cadence", " ".join(
            f.message for f in lint(self.NO_BLOCK, "task") if f.check == "maintenance"))

    def test_the_scorecard_drops_the_metadata_items_with_it(self):
        def counts(cfg):
            return lint_doc.scorecard_counts(
                "task", lint_doc.document_conditions(self.NO_BLOCK, cfg))
        default, forbidden = counts(None), counts(config("metadata", location="none"))
        self.assertEqual(((5, 0, 1), (4, 0, 3)), (default["Critical"], default["Hygiene"]))
        self.assertEqual(((4, 0, 2), (3, 0, 4)), (forbidden["Critical"], forbidden["Hygiene"]))
        self.assertEqual(default["Standard"], forbidden["Standard"])

    def test_the_cli_scores_with_the_discovered_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "page.md"
            doc.write_text(self.NO_BLOCK, encoding="utf-8")
            (Path(tmp) / ".techdocrc.json").write_text(
                json.dumps({"metadata": {"location": "none"}}), encoding="utf-8")
            out = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--type", "task", "--scorecard"],
                capture_output=True, text=True).stdout
        self.assertIn("applicable-versions checks SKIPPED", out)
        self.assertIn("metadata allowed=no", out)
        self.assertRegex(out, r"Critical\s+applicable=4 conditional=0 n/a=2")

    def test_a_footer_block_is_not_body_text_for_the_scorecard(self):
        """`applicable_versions` in the footer counted as a body that names a version, so the
        scorecard demanded an item the linter did not."""
        doc = ("# Deploy Redis Cluster\n\nBody.\n\n---\ntitle: Deploy Redis Cluster\n"
               "applicable_versions: Redis 7.2+\n---\n")
        footer = config("metadata", location="footer")
        self.assertFalse(lint_doc.document_conditions(doc, footer)["version-sensitive"])

    def test_title_budget_is_configurable(self):
        doc = GOOD_DOC.replace("# Deploy Redis Cluster", "# Deploy Redis Cluster Everywhere Now")
        cfg = copy.deepcopy(lint_doc.DEFAULT_CONFIG)
        cfg["title"]["budget"] = 4.0
        hits = [f for f in lint(doc, "task", cfg) if f.check == "title-weight"]
        self.assertTrue(hits)
        self.assertIn("> 4", hits[0].message)

    def test_deep_merge_keeps_unmentioned_defaults(self):
        merged = lint_doc.deep_merge(
            lint_doc.DEFAULT_CONFIG, {"metadata": {"required": ["title"]}})
        self.assertEqual(["title"], merged["metadata"]["required"])
        self.assertEqual("status", merged["metadata"]["status_field"],
                         "a partial override must not wipe its siblings")
        self.assertEqual(365, merged["staleness"]["max_age_days"])

    def test_config_is_discovered_by_walking_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".techdocrc.json").write_text(
                json.dumps({"metadata": {"status_values": ["published"]}}), encoding="utf-8")
            nested = root / "docs" / "guides"
            nested.mkdir(parents=True)
            doc = nested / "page.md"
            doc.write_text(GOOD_DOC.replace("status: active", "status: published"),
                           encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--type", "task",
                 "--today", "2026-06-15"],
                capture_output=True, text=True)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            self.assertIn(".techdocrc.json", proc.stdout, "the config in use must be named")

    def test_nearest_config_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".techdocrc.json").write_text(
                json.dumps({"metadata": {"status_values": ["root-only"]}}), encoding="utf-8")
            nested = root / "docs"
            nested.mkdir()
            (nested / ".techdocrc.json").write_text(
                json.dumps({"metadata": {"status_values": ["published"]}}), encoding="utf-8")
            doc = nested / "page.md"
            doc.write_text(GOOD_DOC.replace("status: active", "status: published"),
                           encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--type", "task",
                 "--today", "2026-06-15"],
                capture_output=True, text=True)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)

    def test_unknown_top_level_key_is_rejected(self):
        """A typo'd section would otherwise be silently ignored, and the author would believe
        the repository's convention had been applied."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "rc.json"
            cfg.write_text(json.dumps({"metadta": {}}), encoding="utf-8")
            doc = Path(tmp) / "d.md"
            doc.write_text(GOOD_DOC, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--config", str(cfg)],
                capture_output=True, text=True)
            self.assertEqual(3, proc.returncode)
            self.assertIn("unknown top-level key", proc.stderr)

    def test_malformed_config_exits_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "rc.json"
            cfg.write_text("{not json", encoding="utf-8")
            doc = Path(tmp) / "d.md"
            doc.write_text(GOOD_DOC, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--config", str(cfg)],
                capture_output=True, text=True)
            self.assertEqual(3, proc.returncode)

    def test_bad_today_exits_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "d.md"
            doc.write_text(GOOD_DOC, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--today", "yesterday"],
                capture_output=True, text=True)
            self.assertEqual(3, proc.returncode)

    def test_default_config_passes_its_own_validation(self):
        """A shipped default that its own validator rejects would fail every run."""
        lint_doc.validate_config(copy.deepcopy(lint_doc.DEFAULT_CONFIG), "DEFAULT_CONFIG")

    def test_misshapen_config_fails_loudly(self):
        """Rejecting an unknown *section* is not enough; a wrong *shape* inside a known section
        used to misbehave silently. `{"aliases": {"owner": "maintainer"}}` — a string where a
        list belongs — made resolve_field unpack the string one character at a time, look up
        `m`, `a`, `i`, … and report `metadata missing owner`: a complaint about the very field
        the author had just aliased, with nothing pointing at the config."""
        cases = {
            "aliases as a bare string": {"metadata": {"aliases": {"owner": "maintainer"}}},
            "unknown location": {"metadata": {"location": "sidebar"}},
            "required as a string": {"metadata": {"required": "title"}},
            "numeric field as a string": {"staleness": {"max_age_days": "365"}},
            "cadence_days not an object": {"staleness": {"cadence_days": []}},
            "budget as a string": {"title": {"budget": "20"}},
            "unknown required column": {"tables": {"reference_required_columns": ["colour"]}},
            # Each of these was accepted, and the setting silently did something else.
            "cadence length as a string": {"staleness": {"cadence_days": {"weekly": "7"}}},
            "switch as a string": {"staleness": {"enabled": "false"}},
            "unknown document type": {"maintenance": {"require_triggers_for": ["tasks"]}},
            "document types as a string": {"maintenance": {"require_triggers_for": "task"}},
            "field name as a list": {"metadata": {"date_field": ["updated"]}},
            "days as a switch": {"staleness": {"grace_days": True}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "d.md"
            doc.write_text(GOOD_DOC, encoding="utf-8")
            for label, payload in cases.items():
                with self.subTest(case=label):
                    cfg = Path(tmp) / "rc.json"
                    cfg.write_text(json.dumps(payload), encoding="utf-8")
                    proc = subprocess.run(
                        [sys.executable, str(SCRIPT), str(doc), "--config", str(cfg)],
                        capture_output=True, text=True)
                    self.assertEqual(3, proc.returncode,
                                     f"{label} must be rejected, not silently tolerated")
                    self.assertIn("config error", proc.stderr)

    # The kinds of JSON value that each key accepts, written down here rather than read from the
    # linter's defaults.
    ACCEPTED = {
        "metadata": {"location": "string", "required": "list", "status_field": "string",
                     "status_values": "list", "date_field": "string", "aliases": "object"},
        "staleness": {"enabled": "bool", "max_age_days": "int", "cadence_field": "string",
                      "cadence_days": "object", "grace_days": "int"},
        "title": {"budget": "int float", "require_h1_match": "bool"},
        "pangu": {"enabled": "bool", "flag_multiple_spaces": "bool"},
        "tables": {"reference_required_columns": "list"},
        "maintenance": {"require_triggers_for": "list"},
    }
    VALUES = {"string": "none", "int": 7, "float": 1.5, "bool": True, "null": None, "list": [],
              "list of numbers": [1], "list of lists": [["title"]], "object": {}}

    def test_every_key_rejects_every_other_kind(self):
        """docs-as-code.md promises exit code 3 for a value of the wrong kind. The three field
        names were never checked: a number switched their check off without a word, and a list
        ended in a traceback with exit code 1. `true` passed for a number of days."""
        self.assertEqual({s: set(keys) for s, keys in self.ACCEPTED.items()},
                         {s: set(keys) for s, keys in lint_doc.DEFAULT_CONFIG.items()})
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "rc.json"
            for section, keys in self.ACCEPTED.items():
                for key, accepted in keys.items():
                    for kind, value in self.VALUES.items():
                        cfg.write_text(json.dumps({section: {key: value}}), encoding="utf-8")
                        with self.subTest(key=f"{section}.{key}", kind=kind):
                            if kind in accepted.split():
                                lint_doc.load_config(str(cfg), cfg)
                            else:
                                with self.assertRaisesRegex(ValueError, rf"{section}\.{key}"):
                                    lint_doc.load_config(str(cfg), cfg)

    def test_print_config_documents_the_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "d.md"
            doc.write_text(GOOD_DOC, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), str(doc), "--print-config"],
                capture_output=True, text=True)
            self.assertEqual(0, proc.returncode)
            for key in ("metadata", "staleness", "location", "aliases",
                        "reference_required_columns"):
                self.assertIn(key, proc.stdout)


REFERENCE_HEAD = """---
title: Order API Parameter Reference
owner: api-team
status: active
last_updated: 2026-06-11
review_cadence: quarterly
---

# Order API Parameter Reference

## Parameters

"""


def critical_checks(doc, doc_type="reference"):
    return [f.check for f in lint(doc, doc_type) if f.severity == lint_doc.CRITICAL]


class GfmTableTests(unittest.TestCase):
    """Both Critical table checks recognised a table only by a leading `|` and a `---`
    delimiter. GFM makes the outer pipes optional and accepts a single hyphen, so two tables
    that render identically on GitHub to a checked one were invisible: a parameter table with
    `TBD`, an empty cell and three of four required columns missing produced zero findings."""

    def test_table_without_outer_pipes_is_checked(self):
        doc = REFERENCE_HEAD + "Field | Description\n----- | -----------\nitem_id | TBD\nquantity |\n"
        names = critical_checks(doc)
        self.assertIn("table-columns", names)
        self.assertGreaterEqual(names.count("table-cells"), 2, "TBD and the empty cell")

    def test_single_hyphen_delimiter_row_is_a_table(self):
        doc = REFERENCE_HEAD + "| Field | Description |\n|-|-|\n| item_id | the item |\n"
        self.assertIn("table-columns", critical_checks(doc))

    def test_escaped_pipe_is_not_a_cell_boundary(self):
        self.assertEqual(["a \\| b", "c"], lint_doc.row_cells("| a \\| b | c |"))
        doc = (REFERENCE_HEAD + "| Field | Type | Required | Default | Description |\n"
               "|---|---|---|---|---|\n| mode | string | no | `a \\| b` | either value |\n")
        self.assertEqual([], critical_checks(doc))
        # One real cell in a two-column table: a split on the escaped pipe would see two.
        short = REFERENCE_HEAD + "| Field | Default |\n|---|---|\n| a \\| b |\n"
        hits = [f.message for f in lint(short, "reference") if f.check == "table-cells"]
        self.assertTrue(any("1 of 2 cells" in m for m in hits), hits)

    def test_short_row_counts_as_empty_cells(self):
        doc = REFERENCE_HEAD + "| Field | Type | Description |\n|---|---|---|\n| port | int |\n"
        hits = [f for f in lint(doc, "reference") if f.check == "table-cells"]
        self.assertTrue(any("2 of 3 cells" in f.message for f in hits), [str(f) for f in hits])

    def test_pipe_line_without_a_delimiter_row_is_not_a_table(self):
        """GitHub renders it as a paragraph, so it has no cells to be empty."""
        doc = GOOD_DOC + "\n| this line is not a table |  |\n"
        self.assertNotIn("table-cells", checks(lint(doc, "task")))

    def test_a_table_ends_at_a_blank_line(self):
        doc = GOOD_DOC + "\n| A | B |\n|---|---|\n| 1 | 2 |\n\nplain paragraph\n"
        self.assertNotIn("table-cells", checks(lint(doc, "task")))

    def test_aligned_padding_in_a_pipe_less_table_is_not_a_spacing_error(self):
        doc = GOOD_DOC + "\n字段   | Value\n------ | -----\n端口  6379 | x\n"
        self.assertEqual([], [f for f in lint(doc, "task") if f.check == "pangu-spacing"])


class PlaceholderTests(unittest.TestCase):
    """Gate 0 forbids unfilled `<placeholders>`, and the templates fill every slot with one —
    yet `<team or person>` passed as an owner and `<type>`/`<default>` passed the Critical
    parameter-table check. A `<…>` value is exactly as non-empty as a real one."""

    def test_placeholder_cells_are_critical_in_a_reference_doc(self):
        doc = (REFERENCE_HEAD + "| Field | Type | Required | Default | Description |\n"
               "|---|---|---|---|---|\n| item_id | <type> | <yes/no> | <default> | <constraint> |\n")
        hits = [f for f in lint(doc, "reference") if f.check == "table-cells"]
        self.assertEqual(4, len(hits), [str(f) for f in hits])
        self.assertTrue(all(f.severity == lint_doc.CRITICAL for f in hits))

    def test_a_value_in_inline_code_is_not_a_placeholder(self):
        doc = (REFERENCE_HEAD + "| Field | Type | Required | Default | Description |\n"
               "|---|---|---|---|---|\n| conn | *Conn | no | `<nil>` | pool handle |\n")
        self.assertEqual([], critical_checks(doc))

    def test_placeholder_recognition(self):
        for value, want in (
            ("<default>", True), ("<yes/no>", True), ("<e.g. kubectl 1.29+>", True),
            ("<team or person>", True), ("<br>", False), ("<img src=a.png>", False),
            ("<https://example.com>", False), ("<ops@example.com>", False),
            ("`<nil>`", False), ("List<String>", False), ("default", False),
        ):
            with self.subTest(value=value):
                self.assertEqual(want, lint_doc.is_placeholder(value))

    def test_placeholder_metadata_is_critical(self):
        doc = GOOD_DOC.replace("owner: alice", "owner: <team or person>")
        hits = [f for f in lint(doc, "task") if f.check == "metadata"]
        self.assertEqual(1, len(hits))
        self.assertEqual(lint_doc.CRITICAL, hits[0].severity)
        self.assertIn("unfilled template placeholder", hits[0].message)
        self.assertEqual("owner", hits[0].message.split("`")[1])

    def test_placeholder_applicable_versions_does_not_silence_the_version_check(self):
        doc = GOOD_DOC.replace("applicable_versions: Redis 7.2+",
                               "applicable_versions: <e.g. Redis 7.2+>")
        doc = doc.replace("## Maintenance", "Requires Redis 7.2.1.\n\n## Maintenance")
        self.assertIn("applicable-versions", checks(lint(doc, "task")))


class FrontmatterRobustnessTests(unittest.TestCase):
    """False Criticals block a correct document, which is worse than a miss."""

    def test_byte_order_mark_does_not_hide_the_frontmatter(self):
        self.assertEqual([], lint("\ufeff" + GOOD_DOC, "task"))

    def test_block_list_owner_is_read(self):
        for owner in ("owner:\n  - alice\n  - bob", "owner:\n- alice\n- bob"):
            with self.subTest(owner=owner):
                doc = GOOD_DOC.replace("owner: alice", owner)
                self.assertEqual([], [f for f in lint(doc, "task") if f.check == "metadata"])
                fm, _b, _o = lint_doc.split_frontmatter(doc)
                self.assertEqual("alice, bob", fm["owner"])

    def test_folded_block_scalar_title_is_read(self):
        doc = GOOD_DOC.replace("title: Deploy Redis Cluster",
                               "title: >\n  Deploy Redis\n  Cluster")
        self.assertEqual([], lint(doc, "task"))

    def test_empty_value_with_no_items_is_still_missing(self):
        doc = GOOD_DOC.replace("owner: alice", "owner:")
        self.assertIn("metadata", checks(lint(doc, "task")))


class ListFenceTests(unittest.TestCase):
    """A fence inside a list item is indented relative to the item's content column. `1.  Step`
    puts that column at 4, so the code under it sits four spaces in — which a margin-relative
    `^ {0,3}` read as prose: the Chinese comment inside was reported as a pangu violation and
    the untagged fence was never reported."""

    LIST_DOC = GOOD_DOC + "\n1.  重启服务：\n\n    ```\n    # 重启order服务\n    systemctl restart order\n    ```\n"

    def test_fence_inside_a_list_item_is_code(self):
        findings = lint(self.LIST_DOC, "task")
        self.assertEqual([], [f for f in findings if f.check == "pangu-spacing"],
                         [str(f) for f in findings])
        self.assertIn("code-fence-lang", checks(findings))
        self.assertNotIn("fence-balance", checks(findings))

    def test_unclosed_fence_inside_a_list_item_is_critical(self):
        doc = GOOD_DOC + "\n1.  Restart:\n\n    ```bash\n    systemctl restart order\n"
        self.assertIn("fence-balance", checks(lint(doc, "task")))

    def test_four_spaces_outside_a_list_is_an_indented_block_not_a_fence(self):
        doc = GOOD_DOC + "\nParagraph.\n\n    ```\n    literal\n"
        names = checks(lint(doc, "task"))
        self.assertNotIn("fence-balance", names)
        self.assertNotIn("code-fence-lang", names)

    def test_fence_as_the_first_content_of_a_list_item(self):
        rows = list(lint_doc.scan("- ```bash\n  ls 中文\n  ```\nafter\n"))
        self.assertEqual([True, True, True, False], [r[2] for r in rows])

    def test_every_fence_consumer_agrees(self):
        """fence-balance and code-fence-lang used to keep their own fence loops."""
        events = [(e, info) for *_rest, e, info in lint_doc.walk(self.LIST_DOC)]
        opens = [info for e, info in events if e == "open"]
        self.assertEqual(["bash", ""], opens, "GOOD_DOC's ```bash, then the list item's fence")
        self.assertEqual(2, [e for e, _ in events].count("close"))
        untagged = [f for f in lint(self.LIST_DOC, "task") if f.check == "code-fence-lang"]
        self.assertEqual(opens.count(""), len(untagged))


class VersionSensitivityTests(unittest.TestCase):
    """`version-sensitive` decides both a warning and a scorecard denominator. The linter knew
    12 products and required a dotted version, while SKILL.md said "pins a concrete version":
    nginx 1.25.3, PostgreSQL 16 and JDK 21 were not version-sensitive to the tool, and a writer
    who followed the prose was graded as having the wrong denominator."""

    POSITIVE = ("nginx 1.25.3", "PostgreSQL 16", "Node.js 20", "JDK 21", "Spring Boot 3.2.1",
                "Elasticsearch 8.11", "Ubuntu 22.04", "Oracle 19c", "`Go 1.24`", "v1.29.0",
                "Redis 7.2.1", "Python 3")
    NEGATIVE = ("3 Redis nodes", "Kafka 3 brokers", "In spring 2025 we migrated",
                "node 3 is NotReady", "go 2 steps back", "Python", "Figure 1.2 shows",
                "run `python3 scripts/check.py`")   # an executable name, not a release

    def test_versions_are_recognised(self):
        for text in self.POSITIVE:
            with self.subTest(text=text):
                self.assertIsNotNone(lint_doc.version_mention(f"Requires {text} here.\n"))

    def test_counts_and_ordinary_words_are_not_versions(self):
        for text in self.NEGATIVE:
            with self.subTest(text=text):
                self.assertIsNone(lint_doc.version_mention(f"{text}.\n"))

    def test_versions_in_fenced_code_and_urls_do_not_count(self):
        body = "See https://redis.io/docs/7.2.1/ for details.\n\n```yaml\nimage: redis:7.2.1\n```\n"
        self.assertIsNone(lint_doc.version_mention(body))

    def test_the_warning_and_the_scorecard_condition_agree(self):
        """One definition: the grader's denominator and the warning cannot disagree."""
        for text in self.POSITIVE + self.NEGATIVE:
            doc = GOOD_DOC.replace("applicable_versions: Redis 7.2+\n", "").replace(
                "使用 Redis 集群部署 3 个节点。", f"{text}.")
            with self.subTest(text=text):
                warned = "applicable-versions" in checks(lint(doc, "task"))
                self.assertEqual(warned,
                                 lint_doc.document_conditions(doc)["version-sensitive"])

    def test_scorecard_resolves_conditions_from_the_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.md"
            path.write_text(GOOD_DOC, encoding="utf-8")
            out = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), "--type", "task", "--scorecard",
                 "--today", "2026-06-15"], capture_output=True, text=True).stdout
        self.assertIn("version-sensitive=no", out, "versions only in metadata, not the body")
        self.assertRegex(out, r"Hygiene\s+applicable=3 conditional=0 n/a=4")
        doc = GOOD_DOC.replace("## Maintenance", "Requires Redis 7.2.1.\n\n## Maintenance")
        counts = lint_doc.scorecard_counts("task", lint_doc.document_conditions(doc))
        self.assertEqual((4, 0, 3), counts["Hygiene"])


class ApiDocConditionTests(unittest.TestCase):
    """Any number from 400 to 599 made a document an "API doc". A parameter table with the default
    `500` therefore gained the error-code item, and its writer was told to report 4 applicable
    Standard items where 3 apply."""

    STATUS = (
        "Returns 404 on a miss.", "The call returns a 404.", "HTTP 503", "HTTP/1.1 500",
        '"status": 404,', "`404 Not Found`", "401: Unauthorized", "a 502 error from the proxy",
        "Retry on 5xx.", "- `404`: the order does not exist", "- 429 — slow down", "### 404",
        "| Code | Meaning |\n|---|---|\n| 404 | the order does not exist |",
        "| Status | When |\n|---|---|\n| `409` | the key exists |",
        "## Error Codes", "未找到时返回 404。", "| 状态码 | 含义 |\n|---|---|\n| 404 | 不存在 |",
    )
    NUMBER = (
        "| max_rows | int | no | 500 | rows per page |", "Returns 500 rows per page.",
        "| timeout_ms | int | no | 500 | Response timeout |",
        "The default is 500.", "Wait 500 ms.", "CWE-502", "4,500 tokens", "returns 500.5",
        "last hour: 400 errors, yesterday: 600 errors", "- 401–800 lines: large",
        "| Status | Jobs |\n|---|---|\n| done | 500 |", "返回 500 行。", "超过 500 行",
    )

    # Headers seen in published API references. Each stands over a bare 404, with no other hint.
    STATUS_HEADERS = (
        "Code", "Codes", "Status", "Response", "HTTP", "HTTP Code", "HTTP Status", "HTTP Error",
        "Status Code", "StatusCode", "`status_code`", "Response Code", "HTTP Response Code",
        "Response Status", "Return Code", "Result Code", "状态", "状态码", "HTTP 状态码",
        "响应", "响应码", "响应状态", "响应状态码", "返回码", "状态代码", "响应代码", "业务码",
        "代码",
    )
    # These say "error code" themselves, so their codes need not be HTTP statuses.
    ERROR_CODE_HEADERS = ("Error Code", "Error Codes", "ErrorCode", "`error_code`", "errcode",
                          "Err Code", "错误码", "业务错误码", "错误代码", "错误编码")
    # A 500 under these is a number of something, and a code here is not an error.
    OTHER_HEADERS = ("Errors", "Error", "Lines", "Status changes", "Source code", "Responses/s",
                     "Error budget", "错误数", "响应时间", "代码行数", "行数")

    def test_the_header_decides_what_a_number_in_a_column_is(self):
        def held(header, cell):
            table = f"| {header} | Note |\n|---|---|\n| {cell} | x |\n"
            return lint_doc.document_conditions(table)["api doc"]
        for header in self.STATUS_HEADERS:
            with self.subTest(header=header):
                self.assertTrue(held(header, "404"))
        for header in self.ERROR_CODE_HEADERS:
            with self.subTest(header=header):
                self.assertTrue(held(header, "404"))
                self.assertTrue(held(header, "`ORDER_NOT_FOUND`"))
        for header in self.OTHER_HEADERS:
            with self.subTest(header=header):
                self.assertFalse(held(header, "500"))
                self.assertFalse(held(header, "`ORDER_NOT_FOUND`"))

    def test_a_field_called_error_code_is_not_an_error_code_table(self):
        for text in ("Group the rows by `error_code`.",
                     "| Field | Type |\n|---|---|\n| error_code | string |"):
            with self.subTest(text=text):
                self.assertFalse(lint_doc.document_conditions(text + "\n")["api doc"])

    def test_a_status_in_context_makes_an_api_doc(self):
        for text in self.STATUS:
            with self.subTest(text=text):
                self.assertTrue(lint_doc.document_conditions(text + "\n")["api doc"])

    def test_a_bare_number_does_not(self):
        for text in self.NUMBER:
            with self.subTest(text=text):
                self.assertFalse(lint_doc.document_conditions(text + "\n")["api doc"])

    def test_two_whole_reference_documents(self):
        parameters = REFERENCE_HEAD + (
            "| Field | Type | Required | Default | Description |\n|---|---|---|---|---|\n"
            "| max_rows | int | no | 500 | rows per page |\n")
        api = parameters + (
            "\n## Responses\n\n| Status | Trigger | Action |\n|---|---|---|\n"
            "| 404 | unknown order | check the id |\n")
        for doc, applicable, na in ((parameters, 3, 3), (api, 4, 2)):
            counts = lint_doc.scorecard_counts("reference", lint_doc.document_conditions(doc))
            self.assertEqual((applicable, 0, na), counts["Standard"])


class TitleFillerTests(unittest.TestCase):
    """SKILL.md defines filler as articles and padding openers. The linter also listed
    `simple`, `basic` and `complete`, and matched a capital `A` anywhere — so `Simple Queue
    Service`, `Basic Auth` and `Plan A Rollout` were warned as padded titles."""

    def filler(self, title):
        doc = GOOD_DOC.replace("title: Deploy Redis Cluster", f"title: {title}").replace(
            "# Deploy Redis Cluster", f"# {title}")
        return [f for f in lint(doc, "task") if "filler" in f.message]

    def test_names_are_not_filler(self):
        for title in ("Simple Queue Service Setup", "Configure Basic Auth", "Plan A Rollout",
                      "Complete Payment Callback Flow"):
            with self.subTest(title=title):
                self.assertEqual([], self.filler(title))

    def test_filler_is_still_caught(self):
        for title in ("A Guide to Redis", "Deploy the Service", "The Redis Cache",
                      "An Overview of Sharding", "关于缓存", "Comprehensive Redis Guide",
                      "Deploy The Service"):
            with self.subTest(title=title):
                self.assertTrue(self.filler(title))


class ConfigKeyTests(unittest.TestCase):
    """docs-as-code.md admitted that a typo in a *field* name was silently ignored: `max_age_day`
    left the 365-day default in force while the author believed they had set 30."""

    def load(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / ".techdocrc.json"
            cfg.write_text(json.dumps(raw), encoding="utf-8")
            return lint_doc.load_config(str(cfg), Path(tmp) / "doc.md")

    def test_unknown_key_inside_a_section_is_rejected(self):
        for raw in ({"staleness": {"max_age_day": 30}}, {"pangu": {"enable": False}}):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ValueError, "unknown key"):
                    self.load(raw)

    def test_a_section_must_be_an_object(self):
        with self.assertRaisesRegex(ValueError, "must be an object"):
            self.load({"title": 5})

    def test_user_keyed_maps_are_not_second_guessed(self):
        cfg, _path = self.load({"metadata": {"aliases": {"owner": ["maintainer"]}},
                                "staleness": {"cadence_days": {"weekly": 7}}})
        self.assertEqual(7, cfg["staleness"]["cadence_days"]["weekly"])


class ReadOnlyTests(unittest.TestCase):
    def test_no_option_writes_a_file(self):
        """SKILL.md § Gate 0 says so. The options come from the script itself, so a new one runs
        here as well, or fails on its missing value until someone looks at it."""
        options = re.findall(r'add_argument\("(--[\w-]+)"', SCRIPT.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(options), 6, "extraction is broken")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "doc.md").write_text(GOOD_DOC, encoding="utf-8")
            (root / ".techdocrc.json").write_text("{}", encoding="utf-8")
            before = {p: p.read_bytes() for p in root.iterdir()}
            values = {"--type": "task", "--config": ".techdocrc.json", "--today": "2026-06-15"}
            for option in options:
                with self.subTest(option=option):
                    argv = [option] + ([values[option]] if option in values else [])
                    proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "doc.md", *argv],
                                          cwd=root, capture_output=True, text=True)
                    self.assertIn(proc.returncode, (0, 1), proc.stderr)
                    self.assertEqual(before, {p: p.read_bytes() for p in root.iterdir()})


class ContractGuardTests(unittest.TestCase):
    def test_allowed_tools_include_edit_for_improve_mode(self):
        """Improve mode promises minimal-diff edits; Claude Code's edit tool
        is `Edit` (StrReplace is the Codex name — kept for dual-harness use)."""
        skill = (Path(__file__).resolve().parents[2] / "SKILL.md").read_text(encoding="utf-8")
        frontmatter = skill.split("---")[1]
        self.assertRegex(frontmatter, r"allowed-tools:.*\bEdit\b")
        self.assertIn("lint_doc.py", skill, "SKILL.md must wire in the mechanical linter")


if __name__ == "__main__":
    unittest.main()