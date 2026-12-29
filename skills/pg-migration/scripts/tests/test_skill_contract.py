"""Contract tests for pg-migration skill.

Validates structural integrity of SKILL.md and reference files without
requiring an LLM.
"""

import pathlib
import re

import pytest

SKILL_DIR = pathlib.Path(__file__).resolve().parents[2]
SKILL_MD = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
REFS_DIR = SKILL_DIR / "references"


def _ref(name: str) -> str:
    return (REFS_DIR / name).read_text(encoding="utf-8")


def _section(heading: str) -> str:
    """Text of one SKILL.md section, from `heading` to the next heading of the same level."""
    start = SKILL_MD.index(heading)
    level = heading.split(" ", 1)[0]
    nxt = SKILL_MD.find(f"\n{level} ", start + len(heading))
    return SKILL_MD[start:nxt if nxt != -1 else len(SKILL_MD)]


def _gate3_row(band: str) -> str:
    rows = [ln for ln in _section("### Gate 3").splitlines()
            if ln.startswith(f"| **{band}** |")]
    assert len(rows) == 1, f"Gate 3 should have exactly one {band} row, found {len(rows)}"
    return rows[0]


def _all_docs() -> str:
    parts = [SKILL_MD]
    for f in sorted(REFS_DIR.glob("*.md")):
        parts.append(f.read_text(encoding="utf-8"))
    return "\n".join(parts)


# ===========================================================================
# 1. Frontmatter
# ===========================================================================

class TestFrontmatter:
    def test_name(self):
        assert "name: pg-migration" in SKILL_MD

    def test_description_keywords(self):
        desc_area = SKILL_MD[:800].lower()
        for kw in ["alter table", "ddl", "concurrently", "not valid", "pg_repack",
                    "accessexclusivelock"]:
            assert kw in desc_area, f"description missing trigger keyword: {kw}"


# ===========================================================================
# 2. Mandatory Gates
# ===========================================================================

class TestMandatoryGates:
    def test_gate_1_context(self):
        assert "Gate 1" in SKILL_MD
        lower = SKILL_MD.lower()
        assert "pg version" in lower or "postgresql" in lower
        assert "table row" in lower
        assert "replication" in lower

    def test_gate_1_stop_proceed(self):
        assert "**STOP**" in SKILL_MD
        assert "**PROCEED**" in SKILL_MD

    def test_gate_2_scope(self):
        assert "Gate 2" in SKILL_MD
        for mode in ["review", "generate", "plan"]:
            assert mode in SKILL_MD.lower()

    def test_gate_3_risk(self):
        assert "Gate 3" in SKILL_MD
        for risk in ["SAFE", "WARN", "UNSAFE"]:
            assert risk in SKILL_MD

    def test_gate_4_completeness(self):
        assert "Gate 4" in SKILL_MD

    def test_all_gates_have_stop(self):
        stop_count = SKILL_MD.count("**STOP**")
        assert stop_count >= 3, f"Expected ≥3 STOP conditions, found {stop_count}"


# ===========================================================================
# 3. Depth Selection
# ===========================================================================

class TestDepthSelection:
    def test_three_depths(self):
        for depth in ["Lite", "Standard", "Deep"]:
            assert depth in SKILL_MD

    def test_force_standard_signals(self):
        lower = SKILL_MD.lower()
        for signal in ["column type change", "not null", "foreign key", "rls"]:
            assert signal in lower, f"missing force-Standard signal: {signal}"

    def test_reference_loading_by_depth(self):
        assert "pg-ddl-lock-matrix.md" in SKILL_MD
        assert "large-table-migration.md" in SKILL_MD


# ===========================================================================
# 4. Degradation Modes
# ===========================================================================

class TestDegradationModes:
    def test_four_modes_defined(self):
        for mode in ["Full", "Degraded", "Minimal", "Planning"]:
            assert mode in SKILL_MD

    def test_never_fabricate(self):
        lower = SKILL_MD.lower()
        assert "never" in lower and ("fabricate" in lower or "claim" in lower)

    def test_assumptions_documented(self):
        hard_rule = next(ln for ln in SKILL_MD.split("\n") if ln.startswith("**Hard rule**"))
        assert "Uncovered Risks" in hard_rule, hard_rule
        # An assumption is no evidence, so it cannot make anything SAFE (Gate 3 already
        # rates an unknown row count as UNSAFE).
        band = re.search(r"only under an assumption.*?\b(SAFE|WARN|UNSAFE)\b", hard_rule)
        assert band and band.group(1) == "WARN", hard_rule
        assert re.search(r"unknown size stays UNSAFE", hard_rule), hard_rule


# ===========================================================================
# 5. DDL Safety Checklist
# ===========================================================================

class TestDDLSafetyChecklist:
    def test_subsection_count(self):
        for sub in ["5.1", "5.2", "5.3", "5.4"]:
            assert sub in SKILL_MD

    def test_lock_level_keywords(self):
        assert "AccessExclusiveLock" in SKILL_MD
        assert "ShareLock" in SKILL_MD
        assert "ShareUpdateExclusiveLock" in SKILL_MD

    def test_concurrently_keyword(self):
        assert "CONCURRENTLY" in SKILL_MD

    def test_not_valid_keyword(self):
        assert "NOT VALID" in SKILL_MD
        assert "VALIDATE CONSTRAINT" in SKILL_MD

    def test_lock_timeout(self):
        assert "lock_timeout" in SKILL_MD
        assert "statement_timeout" in SKILL_MD

    def test_backward_compatibility(self):
        lower = SKILL_MD.lower()
        assert "deployment order" in lower or "backward compat" in lower

    def test_rollback_feasibility(self):
        lower = SKILL_MD.lower()
        assert "transactional" in lower and "rollback" in lower
        assert "irreversible" in lower


# ===========================================================================
# 6. Execution Plan
# ===========================================================================

class TestExecutionPlan:
    def test_five_phases(self):
        lower = SKILL_MD.lower()
        for kw in ["additive", "backfill", "app deploy", "validation", "cleanup"]:
            assert kw in lower, f"missing phase keyword: {kw}"

    def test_references_large_table(self):
        assert "large-table-migration.md" in SKILL_MD

    @staticmethod
    def _phases() -> dict[int, str]:
        sec = _section("## §6")
        found = re.findall(r"^\d+\. \*\*Phase (\d) — ([^*]+)\*\*[^:\n]*:(.*)$", sec, re.M)
        assert len(found) == 5, f"§6 should list five numbered phases, found {len(found)}"
        return {int(n): (name + ":" + body).lower() for n, name, body in found}

    def _phase_of(self, needle: str) -> int:
        hits = [n for n, text in self._phases().items() if needle in text]
        assert hits, f"no §6 phase mentions {needle!r}"
        return min(hits)

    def test_dual_write_is_deployed_before_the_backfill(self):
        # Backfilling first leaves every row the old app updates afterwards stale, and
        # the backfill's IS NULL predicate never revisits it.
        assert self._phase_of("dual-write") < self._phase_of("backfill")

    def test_constraints_wait_for_dual_write(self):
        # NOT VALID still checks every new write, so a constraint on the new column
        # added before the app writes it rejects the old app's inserts.
        assert self._phase_of("dual-write") < self._phase_of("validate constraint")
        assert "constraints with not valid" not in self._phases()[1]

    def test_parity_check_gates_the_read_switch(self):
        sec = _section("## §6")
        block = re.findall(r"```sql\n(.*?)```", sec, re.S)[0]
        code = "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("--"))
        assert re.search(r"SELECT\s+count\(\*\)[^;]*IS\s+DISTINCT\s+FROM", code, re.I), code
        assert self._phase_of("parity") < self._phase_of("switch reads")


class TestNotValidStillChecksNewWrites:
    def test_item_4_says_so(self):
        sec = _section("## §5")
        item4 = sec[sec.index("4. **NOT VALID for constraints**"):sec.index("### 5.2")]
        assert "skips only the existing rows" in item4
        assert "Every INSERT/UPDATE after the `ADD` is checked" in item4


class TestGate3Bands:
    """Gate 3 was keyed on lock class alone: a brief catalog-only AccessExclusive lock
    on a big table came out UNSAFE (with expand-contract as the remedy), and the same
    lock on a table of 1M rows or fewer fell into no band at all."""

    def test_brief_catalog_only_access_exclusive_is_warn(self):
        warn = _gate3_row("WARN")
        assert "catalog change" in warn
        for op in ("`ADD CHECK … NOT VALID`", "nullable or non-volatile-DEFAULT `ADD COLUMN`",
                   "`DROP CONSTRAINT`"):
            assert op in warn, op

    def test_small_table_scan_or_rewrite_has_a_band(self):
        assert "≤1M rows" in _gate3_row("WARN")

    def test_unsafe_requires_a_long_hold(self):
        unsafe = _gate3_row("UNSAFE")
        assert "held for a scan, index build or rewrite" in unsafe
        assert "`ADD CHECK` without `NOT VALID`" in unsafe
        assert "most `ALTER TABLE` subcommands" not in unsafe
        assert "or of unknown size" in unsafe

    def test_unknown_row_count_has_a_default(self):
        row = next(ln for ln in _section("### Gate 1").splitlines()
                   if ln.startswith("| **Table row count**"))
        assert "assume >1M rows" in row


class TestScorecardDenominators:
    """Hygiene was a fixed 3-of-4 bar and Critical a fixed 3/3 while N/A left both
    denominators, so a migration with no index, rewrite or backfill could never pass."""

    def test_every_tier_counts_only_applicable_items(self):
        sec = _section("## §8")
        assert "excluded from every denominator" in sec
        assert "Critical `Y = C`" in sec
        assert "Hygiene `W ≥ H − 1`" in sec

    def test_no_fixed_denominator_survives(self):
        for stale in ("Y/3", "W/4", "Critical 3/3", "Hygiene ≥3/4"):
            assert stale not in SKILL_MD, stale

    def test_summary_line_uses_applicable_counts(self):
        assert "Scorecard: X/N — Critical Y/C, Standard Z/A, Hygiene W/H — PASS/FAIL" in SKILL_MD

    def test_worked_example_of_a_small_migration(self):
        assert "`C = 2` and `H = 2`, so Critical 2/2 with Hygiene 1/2 can PASS" in SKILL_MD


class TestConcurrentBuildIsVerified:
    def test_case_b_template_checks_indisvalid(self):
        sec = _section("## §5")
        case_b = sec[sec.index("**Case B"):sec.index("Equivalent out-of-band forms")]
        sql = "\n".join(ln for ln in case_b.splitlines() if not ln.strip().startswith("--"))
        assert "FROM pg_index WHERE NOT indisvalid" in sql, case_b

    def test_lock_timeout_cost_is_stated(self):
        assert "`lock_timeout` also covers the build's internal waits" in _section("## §5")


# ===========================================================================
# 7. Anti-Examples
# ===========================================================================

class TestAntiExamples:
    def test_min_count(self):
        ae_count = sum(1 for line in SKILL_MD.split("\n") if line.strip().startswith("### AE-"))
        assert ae_count >= 6, f"Expected ≥6 anti-examples, found {ae_count}"

    def test_wrong_right_pairs(self):
        assert SKILL_MD.count("-- WRONG") >= 5
        assert SKILL_MD.count("-- RIGHT") >= 5

    def test_concurrently_anti_example(self):
        lower = SKILL_MD.lower()
        assert "without concurrently" in lower or "without `concurrently`" in lower

    def test_extended_ref(self):
        assert "migration-anti-examples.md" in SKILL_MD


# ===========================================================================
# 8. Scorecard
# ===========================================================================

class TestScorecard:
    def test_critical_tier(self):
        lower = SKILL_MD.lower()
        assert "critical" in lower
        assert "any fail" in lower or "any failure" in lower

    def test_standard_tier(self):
        assert "80%" in SKILL_MD
        assert "4 of 5" in SKILL_MD or "4/5" in SKILL_MD

    def test_hygiene_tier(self):
        assert "3 of 4" in SKILL_MD or "3/4" in SKILL_MD

    def test_critical_items(self):
        lower = SKILL_MD.lower()
        assert "lock_timeout" in lower
        assert "concurrently" in lower
        assert "rollback" in lower

    def test_verdict_format(self):
        assert "X/N" in SKILL_MD
        assert "Standard Z/A" in SKILL_MD

    def test_na_changes_both_denominators(self):
        assert "X/11" in SKILL_MD
        assert "Standard 3/4" in SKILL_MD
        assert "75%" in SKILL_MD and "FAILS" in SKILL_MD
        assert "X/12" not in SKILL_MD


# ===========================================================================
# 9. Output Contract
# ===========================================================================

class TestOutputContract:
    def test_nine_sections(self):
        for section in ["9.1", "9.2", "9.3", "9.4", "9.5", "9.6", "9.7", "9.8", "9.9"]:
            assert section in SKILL_MD, f"missing output section {section}"

    def test_uncovered_risks_mandatory(self):
        lower = SKILL_MD.lower()
        assert "never empty" in lower or "mandatory" in lower

    def test_volume_rules(self):
        lower = SKILL_MD.lower()
        assert "volume" in lower

    def test_scorecard_in_output(self):
        lower = SKILL_MD.lower()
        assert "scorecard" in lower and "data basis" in lower


# ===========================================================================
# 10. Reference Files
# ===========================================================================

class TestReferenceFiles:
    def test_ddl_matrix_exists(self):
        content = _ref("pg-ddl-lock-matrix.md")
        assert len(content.splitlines()) >= 80

    def test_ddl_matrix_keywords(self):
        content = _ref("pg-ddl-lock-matrix.md")
        for kw in ["AccessExclusiveLock", "ShareLock", "CONCURRENTLY", "NOT VALID"]:
            assert kw in content

    def test_ddl_matrix_operations(self):
        content = _ref("pg-ddl-lock-matrix.md").lower()
        for op in ["add column", "drop column", "create index", "alter column type"]:
            assert op in content, f"DDL matrix missing operation: {op}"

    def test_large_table_exists(self):
        content = _ref("large-table-migration.md")
        assert len(content.splitlines()) >= 100

    def test_large_table_keywords(self):
        content = _ref("large-table-migration.md")
        for kw in ["pg_repack", "cursor", "batch", "swap"]:
            assert kw in content

    def test_anti_examples_exists(self):
        content = _ref("migration-anti-examples.md")
        assert len(content.splitlines()) >= 80

    def test_anti_examples_numbering(self):
        content = _ref("migration-anti-examples.md")
        assert "AE-7" in content
        ae_count = sum(1 for line in content.split("\n") if "## AE-" in line)
        assert ae_count >= 5, f"Expected ≥5 extended anti-examples, found {ae_count}"

    def test_all_refs_mentioned_in_skill(self):
        for f in REFS_DIR.glob("*.md"):
            assert f.name in SKILL_MD, f"reference {f.name} not mentioned in SKILL.md"


# ===========================================================================
# 11. Line Count Budget
# ===========================================================================

class TestLineCount:
    # Raised 420 -> 440 on 2026-08-07 when §5.5 (replication / RLS / extensions) was
    # added to close the gap between what the frontmatter claimed and what the body
    # actually checked. The detailed content for that section lives in
    # references/replication-rls-extensions.md -- the budget is meant to force that
    # externalisation, and it did. Do not raise this again without first moving
    # detail out to a reference file.
    # Raised 440 -> 450 on 2026-08-07 after a third review round added verified
    # corrections (pg_repack's two locks and kill-backend default, the partitioned-FK
    # version gate, the scorecard's N/A rule). Four rounds of trimming to hold 440 had
    # started compressing substance rather than removing slack. `test_budget_is_not_slack`
    # below keeps the ceiling honest: it fails if the file drops well under the budget.
    MAX_LINES = 450

    def test_max_lines(self):
        lines = len(SKILL_MD.splitlines())
        assert lines <= self.MAX_LINES, \
            f"SKILL.md is {lines} lines (budget: {self.MAX_LINES})"

    def test_budget_is_not_slack(self):
        """A budget far above the actual size stops constraining anything. If this
        fails, the file shrank and the budget should come back down with it."""
        lines = len(SKILL_MD.splitlines())
        assert lines >= self.MAX_LINES - 60, (
            f"SKILL.md is {lines} lines against a {self.MAX_LINES} budget -- "
            "lower the budget to keep it meaningful"
        )


# ===========================================================================
# 12. Cross-File Consistency
# ===========================================================================

class TestCrossFileConsistency:
    def test_access_exclusive_in_matrix(self):
        content = _ref("pg-ddl-lock-matrix.md")
        assert "AccessExclusiveLock" in content

    def test_concurrently_in_matrix(self):
        content = _ref("pg-ddl-lock-matrix.md")
        assert "CONCURRENTLY" in content

    def test_pg_repack_in_large_table(self):
        content = _ref("large-table-migration.md")
        assert "pg_repack" in content

    def test_lock_timeout_in_skill(self):
        assert "lock_timeout" in SKILL_MD

    def test_not_valid_in_matrix(self):
        content = _ref("pg-ddl-lock-matrix.md")
        assert "NOT VALID" in content

    def test_do_block_in_anti_examples(self):
        content = _ref("migration-anti-examples.md")
        assert "DO" in content and "pg_constraint" in content


class TestAntiExampleRangePointer:
    """SKILL.md tells the reader which extended anti-examples live in the reference
    file. That range is a hand-written claim about another file's contents, so it
    drifts the moment an AE is added -- it already said "AE-7 through AE-17" after
    AE-18 and AE-19 existed."""

    def test_stated_range_matches_the_reference_file(self):
        import re
        skill = SKILL_MD
        anti = (SKILL_DIR / "references" / "migration-anti-examples.md").read_text(
            encoding="utf-8")

        defined = sorted(int(m.group(1))
                         for m in re.finditer(r"^## AE-(\d+):", anti, re.M))
        assert defined, "no AE headings found -- the extraction is broken"

        m = re.search(r"AE-(\d+) through AE-(\d+)", skill)
        assert m, "SKILL.md no longer states an extended anti-example range"
        lo, hi = int(m.group(1)), int(m.group(2))

        assert lo == defined[0], (
            f"SKILL.md says the range starts at AE-{lo}; the file starts at "
            f"AE-{defined[0]}"
        )
        assert hi == defined[-1], (
            f"SKILL.md says the range ends at AE-{hi}; the file defines up to "
            f"AE-{defined[-1]}"
        )

    def test_every_anti_example_named_in_skill_md_exists(self):
        import re
        skill = SKILL_MD
        anti = (SKILL_DIR / "references" / "migration-anti-examples.md").read_text(
            encoding="utf-8")
        defined = {m.group(1) for m in re.finditer(r"^## (AE-\d+):", anti, re.M)}
        # AE-1..AE-6 live in SKILL.md itself.
        inline = {m.group(1) for m in re.finditer(r"^### (AE-\d+):", skill, re.M)}
        for ref in re.findall(r"\bAE-\d+\b", skill):
            assert ref in defined or ref in inline, (
                f"SKILL.md points at {ref}, which is defined nowhere"
            )
