"""Rule-level contract tests for writing-plans.

test_skill_contract.py checks that sections exist. This file checks that the rules in them agree
with each other, with the shipped linter, and with the upstream facts the examples rely on — the
defects a 2026-12-15 review found while every shape test was green:

- the reviewer subagent prompt carried its own copy of the checklist without SB1–SB6;
- rollback for high-risk work was required in prose but blocking nowhere, and Degraded mode
  skipped the risk gate;
- migration examples contradicted the PostgreSQL docs;
- Lite/handoff, upgrade thresholds and migration mode disagreed between files;
- the save-location rule read a CLAUDE.md key nobody writes.
"""

import fnmatch
import glob
import importlib.util
import json
import os
import re
import sys

import pytest

SKILL_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
REFS = os.path.join(SKILL_DIR, "references")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
CHECKLIST = os.path.join(REFS, "reviewer-checklist.md")
PROMPT = os.path.join(SKILL_DIR, "plan-document-reviewer-prompt.md")
APPLICABILITY = os.path.join(REFS, "applicability-gate.md")
UPDATE_PROTOCOL = os.path.join(REFS, "plan-update-protocol.md")
MIGRATION = os.path.join(REFS, "plan-templates", "migration.md")
GOLDEN_MD = os.path.join(REFS, "golden-scenarios.md")
ANTI = os.path.join(REFS, "anti-examples.md")
FIXTURES = os.path.join(SKILL_DIR, "scripts", "tests", "golden")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def section(text, heading):
    """Body of the markdown section whose heading line contains `heading`, up to the next heading
    of the same or higher level."""
    m = re.search(rf"^(#+)\s[^\n]*{re.escape(heading)}[^\n]*\n", text, re.MULTILINE)
    assert m, f"heading containing {heading!r} not found"
    level = len(m.group(1))
    rest = text[m.end():]
    end = re.search(rf"^#{{1,{level}}}\s", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def load_linter():
    spec = importlib.util.spec_from_file_location("lint_plan_rules", os.path.join(SKILL_DIR, "scripts", "lint_plan.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def frontmatter():
    m = re.match(r"^---\n(.*?)\n---\n", read(SKILL_MD), re.DOTALL)
    assert m
    return m.group(1)


def description():
    fm = frontmatter()
    m = re.search(r"^description:\s*>-?\s*\n((?:[ \t]+[^\n]*\n?)+)", fm + "\n", re.MULTILINE)
    assert m, "folded description block not found"
    return " ".join(line.strip() for line in m.group(1).splitlines())


def table_ids(text, prefix):
    return re.findall(rf"^\|\s*({prefix}\d+)\s*\|", text, re.MULTILINE)


# ─── Reviewer checklist: one copy, consistent with itself ───


class TestReviewerSingleSource:
    def test_prompt_holds_no_checklist_rows(self):
        rows = re.findall(r"^\s*\|\s*(?:B|N|SB|C|S|H)\d+\s*\|", read(PROMPT), re.MULTILINE)
        assert rows == [], f"reviewer prompt must not keep its own checklist copy, found rows {rows}"

    def test_prompt_pastes_the_checklist(self):
        assert "[PASTE references/reviewer-checklist.md HERE]" in read(PROMPT)

    def test_prompt_states_no_round_limit_of_its_own(self):
        assert not re.search(r"[Mm]ax\s*\d+\s*iteration|\b\d+\s*rounds?\b", read(PROMPT)), (
            "round limits live in SKILL.md Step 2 only"
        )

    def test_skill_md_dispatches_with_the_prompt(self):
        step2 = section(read(SKILL_MD), "Step 2 — Reviewer Loop")
        assert "plan-document-reviewer-prompt.md" in step2
        assert "only copy of the checklist" in step2

    def test_checklist_ids_are_contiguous(self):
        text = read(CHECKLIST)
        for prefix in ("B", "N", "SB"):
            ids = [int(i[len(prefix):]) for i in table_ids(text, prefix)]
            assert ids == list(range(1, len(ids) + 1)), f"{prefix} ids: {ids}"
        assert len(table_ids(text, "SB")) == 6

    def test_output_scorecard_counts_match_the_tables(self):
        text = read(CHECKLIST)
        m = re.search(r"\*\*Scorecard:\*\* B: _/(\d+) \| N: _/(\d+) \| SB: _/(\d+)", text)
        assert m, "scorecard line B/N/SB not found"
        assert [int(g) for g in m.groups()] == [len(table_ids(text, p)) for p in ("B", "N", "SB")]

    def test_blocking_substance_items_agree_in_table_intro_and_status_rule(self):
        text = read(CHECKLIST)
        sub = section(text, "Substance Items")
        in_table = {m.group(1) for m in re.finditer(r"^\|\s*(SB\d)\s*\|.*\|\s*\*\*Yes\*\*", sub, re.MULTILINE)}
        intro = re.search(r"\*\*((?:SB\d[, ]*(?:and )?)+) are blocking", sub)
        assert intro, "intro sentence naming the blocking SB items not found"
        in_intro = set(re.findall(r"SB\d", intro.group(1)))
        status = section(text, "Status Rule")
        in_status = set(re.findall(r"SB\d", status))
        assert in_table == in_intro == in_status, (in_table, in_intro, in_status)
        assert "SB6" in in_table, "rollback soundness (SB6) must be blocking"

    def test_status_rule_names_every_blocking_item(self):
        text = read(CHECKLIST)
        n = len(table_ids(text, "B"))
        assert f"B1–B{n}" in section(text, "Status Rule")


# ─── Risk and rollback are enforced, not just described ───

AREA_TERMS = ["auth/authz", "payment", "schema or stored data", "public API", "concurrency", "infrastructure"]


class TestRiskEnforcement:
    def test_rollback_is_a_critical_scorecard_item(self):
        crit = section(read(SKILL_MD), "Step 1 — Plan Quality Scorecard")
        crit = crit[crit.index("**Critical"):crit.index("**Standard")]
        assert re.search(r"^\|\s*C\d\s*\|[^\n]*rollback", crit, re.MULTILINE | re.IGNORECASE)

    def test_no_threshold_tier_mentions_rollback(self):
        step1 = section(read(SKILL_MD), "Step 1 — Plan Quality Scorecard")
        relaxed = step1[step1.index("**Standard"):]
        assert not re.search(r"^\|\s*[SH]\d\s*\|[^\n]*rollback", relaxed, re.MULTILINE | re.IGNORECASE)

    def test_rollback_is_a_blocking_review_item(self):
        text = read(CHECKLIST)
        blocking = section(text, "Blocking Items")
        assert re.search(r"^\|\s*B\d\s*\|[^\n]*rollback", blocking, re.MULTILINE | re.IGNORECASE)
        assert not re.search(r"rollback", section(text, "Non-Blocking Items"), re.IGNORECASE)

    def test_degraded_mode_still_runs_gate_4(self):
        degraded = section(read(SKILL_MD), "Degraded Mode")
        assert "Skip Gate 4" not in degraded
        assert "Still run Gate 4" in degraded
        assert "never lowers the risk" in degraded

    @pytest.mark.parametrize("where", ["SKILL.md Gate 4", "checklist B7", "applicability decision tree"])
    def test_high_risk_area_list_is_the_same_everywhere(self, where):
        text = {
            "SKILL.md Gate 4": section(read(SKILL_MD), "Gate 4: Scope & Risk Gate"),
            "checklist B7": re.search(r"^\|\s*B7\s*\|[^\n]*", read(CHECKLIST), re.MULTILINE).group(0),
            "applicability decision tree": section(read(APPLICABILITY), "Decision Tree"),
        }[where]
        missing = [t for t in AREA_TERMS if t not in text]
        assert not missing, f"{where} lacks risk areas {missing}"

    def test_area_overrides_size_in_gate_2_and_the_decision_tree(self):
        gate2 = section(read(SKILL_MD), "Gate 2: Applicability Gate")
        assert "Take the highest mode that any matching row gives" in gate2
        assert re.search(r"high-risk area[^\n]*\|\s*\*\*Standard\*\*", gate2)
        assert "highest mode" in section(read(APPLICABILITY), "Decision Tree")

    def test_gate_4_takes_the_higher_reading(self):
        assert "Risk is the **higher** of two readings" in section(read(SKILL_MD), "Gate 4: Scope & Risk Gate")


# ─── The shipped linter matches the scorecard and its grant ───


class TestLinterContract:
    def test_critical_ids_equal_linter_rules(self):
        crit = section(read(SKILL_MD), "Step 1 — Plan Quality Scorecard")
        crit = crit[crit.index("**Critical"):crit.index("**Standard")]
        assert sorted(table_ids(crit, "C")) == sorted(load_linter().RULES)

    def _command(self):
        step1 = section(read(SKILL_MD), "Step 1 — Plan Quality Scorecard")
        m = re.search(r"^(python3 (?:-I )?\S*lint_plan\.py[^\n]*)$", step1, re.MULTILINE)
        assert m, "lint command line not found in Step 1"
        return m.group(1)

    def test_instructed_command_matches_its_grant_literally(self):
        cmd = self._command()
        assert '"' not in cmd and "'" not in cmd, "a quoted path never matches the grant (dontAsk denies it)"
        grants = re.findall(r"Bash\(([^)]*)\)", frontmatter())
        assert any(fnmatch.fnmatchcase(cmd, g) for g in grants), (cmd, grants)

    def test_instruction_explains_why_the_spelling_matters_and_what_to_do_if_denied(self):
        # 2026-12-15 live run: the model sent `python3 -I .claude/skills/…/lint_plan.py …; echo exit=$?`
        # (relative path) and dontAsk denied it in both skilled sessions.
        step1 = section(read(SKILL_MD), "Step 1 — Plan Quality Scorecard")
        assert "a relative script path, another interpreter flag" in step1
        assert "If the call is denied anyway" in step1

    def test_command_points_at_the_shipped_script(self):
        cmd = self._command()
        rel = re.search(r"\$\{CLAUDE_SKILL_DIR\}/(\S+)", cmd).group(1)
        assert os.path.isfile(os.path.join(SKILL_DIR, rel))

    def test_allowed_tools_cover_editing_and_reviewer_dispatch(self):
        tools = re.search(r"^allowed-tools:\s*(.*)$", frontmatter(), re.MULTILINE).group(1)
        for tool in ("Edit", "Agent", "Glob", "Read", "Write"):
            assert re.search(rf"(^|,\s*){tool}(\s*,|$)", tools), f"allowed-tools lacks {tool}"


# ─── Modes and handoff agree across files ───


class TestModeRulesAgree:
    def test_lite_is_not_saved_and_has_no_handoff(self):
        text = read(SKILL_MD)
        lite = section(text, "Lite (single-module, low risk)")
        assert "not saved to a file" in lite and "no Execution Handoff" in lite
        assert re.search(r"^### Execution Handoff \(Standard and Deep\)", text, re.MULTILINE)
        assert "### Execution Handoff (mandatory)" not in text

    def test_upgrade_thresholds_have_one_home(self):
        update = read(UPDATE_PROTOCOL)
        assert "applicability-gate.md" in section(update, "Mode Upgrade During Execution")
        assert not re.search(r"task count|beyond \d+|Lite → Standard:", update)
        assert "only copy of the upgrade rule" in section(read(APPLICABILITY), "Upgrade Protocol")

    def test_deep_migration_rule_is_worded_the_same_in_all_three_places(self):
        phrase = "backfilled, constrained or converted"
        for path in (SKILL_MD, APPLICABILITY, MIGRATION):
            assert phrase in read(path), f"{os.path.basename(path)} lacks the Deep-migration rule"
        assert "always" not in re.search(r"\*\*Default mode:\*\*[^\n]*", read(MIGRATION)).group(0)

    def test_dependency_upgrades_are_not_migrations(self):
        trigger = re.search(r"\*\*Trigger signals:\*\*[^\n]*\n[^\n]*", read(MIGRATION)).group(0)
        assert "Dependency upgrades are not migrations" in trigger

    def test_size_is_called_an_estimate(self):
        assert "**Size is an estimate**" in section(read(SKILL_MD), "Gate 2: Applicability Gate")


# ─── Save location ───


class TestSaveLocation:
    def test_no_invented_plan_dir_key_anywhere(self):
        hits = [p for p in glob.glob(os.path.join(SKILL_DIR, "**", "*.md"), recursive=True) if "plan_dir" in read(p)]
        assert hits == []

    def test_rules_in_order(self):
        save = section(read(SKILL_MD), "Plan Save Location")
        order = [save.index(k) for k in ("Project instructions", "`plansDirectory`", "`docs/plans/`", "Otherwise save to the project root")]
        assert order == sorted(order)
        assert "tasks/todo.md" in save, "the file-naming case (instructions name a file) must be covered"

    def test_project_instructions_override_the_lite_default(self):
        lite = section(read(SKILL_MD), "Lite (single-module, low risk)")
        assert "unless project instructions say where plans go" in lite
        assert "A Lite checklist is saved only under rule 1." in section(read(SKILL_MD), "Plan Save Location")

    def test_one_filename_rule(self):
        save = section(read(SKILL_MD), "Plan Save Location")
        assert len(re.findall(r"^Filename:", save, re.MULTILINE)) == 1
        assert "prefix it with `plan-`" in save


# ─── Description ───


class TestDescription:
    def test_description_fits_the_length_cap(self):
        assert len(description()) <= 1024

    def test_description_carries_chinese_trigger_terms(self):
        assert re.search(r"[一-鿿]", description()), "Chinese users ask for 实现计划/任务拆解"


# ─── PostgreSQL facts behind the migration examples ───
# Source: doc/src/sgml/ref/alter_table.sgml, REL_10/11/12/17/18 (read 2026-12-15).

VERIFIED_FACTS = [
    (MIGRATION, "`SET NOT NULL` has no `NOT VALID` option"),
    (MIGRATION, "Up to 17, `NOT VALID` exists only for CHECK\n  and foreign-key constraints; 18 adds `ADD CONSTRAINT … NOT NULL col NOT VALID`"),
    (MIGRATION, "**`ADD COLUMN` with a non-volatile `DEFAULT` does not rewrite the table** (PostgreSQL 11+"),
    (MIGRATION, "(PostgreSQL 12+: the scan is\n  skipped)"),
    (MIGRATION, "**`VALIDATE CONSTRAINT` takes SHARE UPDATE EXCLUSIVE**"),
    (MIGRATION, "including a\n  nullable `ADD COLUMN`"),
]

WRONG_CLAIMS = [
    "use NOT VALID if large table",
    "Add NOT NULL constraint with NOT VALID",
    "table rewrite on million-row table",
    "no locks on reads",
    "UPDATE X SET Y = NULL",
    "SET tenant_id = NULL WHERE",
]


def example_units():
    """Every plan-shaped text the skill ships as an example to copy."""
    units = []
    gs = read(GOLDEN_MD)
    for m in re.finditer(r"^### GOOD[^\n]*\n```markdown\n(.*?)\n```", gs, re.MULTILINE | re.DOTALL):
        units.append(("golden-scenarios GOOD", m.group(1)))
    for path in glob.glob(os.path.join(REFS, "plan-templates", "*.md")):
        units.append((os.path.basename(path), read(path)))
    anti = read(ANTI)
    units.extend(("anti-examples GOOD", m.group(0)) for m in re.finditer(r"^GOOD:.*(?:\n {6}.*)*", anti, re.MULTILINE))
    for path in glob.glob(os.path.join(FIXTURES, "*.json")):
        data = json.load(open(path, encoding="utf-8"))
        if data["expected_result"] == "PASS":
            units.append((os.path.basename(path), data["plan_text"]))
    return units


class TestPostgresFacts:
    @pytest.mark.parametrize("path,fact", VERIFIED_FACTS, ids=[f[1][:40] for f in VERIFIED_FACTS])
    def test_verified_fact_present(self, path, fact):
        squash = lambda s: re.sub(r"\s+", " ", s)
        assert squash(fact) in squash(read(path))

    @pytest.mark.parametrize("claim", WRONG_CLAIMS)
    def test_wrong_claim_absent_everywhere(self, claim):
        hits = [p for p in glob.glob(os.path.join(SKILL_DIR, "**", "*.*"), recursive=True)
                if p.endswith((".md", ".json")) and claim in read(p)]
        assert hits == [], f"{claim!r} is back in {hits}"

    def test_examples_were_found(self):
        units = example_units()
        assert len([u for u in units if u[0] == "golden-scenarios GOOD"]) == 6
        assert len(units) >= 6 + 6 + 8

    def test_every_not_valid_example_is_validated(self):
        bad = [name for name, text in example_units()
               if re.search(r"\bNOT VALID\b", text) and "VALIDATE" not in text]
        assert bad == [], f"NOT VALID without VALIDATE leaves existing rows unchecked: {bad}"

    def test_no_example_rollback_nulls_a_column_out(self):
        bad = []
        for name, text in example_units():
            for line in text.splitlines():
                if re.search(r"rollback", line, re.I) and re.search(r"SET\s+\w+\s*=\s*NULL", line):
                    bad.append((name, line.strip()))
        assert bad == [], f"a NULL-out rollback destroys rows written since: {bad}"

    def test_nullable_add_column_is_never_called_lock_free(self):
        bad = [name for name, text in example_units()
               if re.search(r"ADD COLUMN", text) and re.search(r"no locks?|lock-free|non-blocking", text, re.I)]
        assert bad == []

    def test_migration_fixture_rollback_undoes_what_task_4_added(self):
        data = json.load(open(os.path.join(FIXTURES, "migration-plan-good.json"), encoding="utf-8"))
        task4 = data["plan_text"][data["plan_text"].index("### Task 4"):]
        assert "SET NOT NULL" in task4 and "DROP NOT NULL" in task4
        assert "DROP CONSTRAINT IF EXISTS orders_tenant_id_not_null" in task4
        steps = [m.start() for m in re.finditer(r"NOT VALID;|VALIDATE CONSTRAINT|SET NOT NULL;", task4)]
        assert len(steps) == 3 and steps == sorted(steps)

    def test_template_not_null_sequence_in_order(self):
        skel = read(MIGRATION)[read(MIGRATION).index("## Skeleton"):]
        idx = [skel.index(s) for s in ("CHECK (Y IS NOT NULL) NOT VALID;", "VALIDATE CONSTRAINT X_Y_not_null;",
                                       "ALTER COLUMN Y SET NOT NULL;", "DROP CONSTRAINT X_Y_not_null;")]
        assert idx == sorted(idx)


# ─── Rule statements that carry the skill's guarantees ───
# Each was deleted or weakened by a mutant in the 2026-12-15 review while every test stayed green.

RULE_PINS = [
    (SKILL_MD, "The Reviewer Loop is **MANDATORY regardless of Step 1 result**"),
    (SKILL_MD, "**Critical (ALL must pass)**"),
    (SKILL_MD, "**Format Gate PASS**: All Critical pass"),
    (SKILL_MD, "| Under ~200 lines in one or two modules | **Lite** |"),
    (SKILL_MD, "| Three or more modules, or 200-800 lines | **Standard** |"),
    (APPLICABILITY, "Under ~200 lines in one or two modules? ──→ Lite"),
    (APPLICABILITY, "Three or more modules (even if it \"looks small\"), or 200-800 lines? ──→ Standard"),
    (SKILL_MD, "2. Mark ALL file paths as `[Speculative]`"),
    (SKILL_MD, "3. **NEVER write line numbers** for files you haven't read"),
    (SKILL_MD, "4. **NEVER write complete implementation code** for functions whose interface you haven't verified"),
    (SKILL_MD, "| C1 | Applicability Gate ran and mode declared |"),
    (SKILL_MD, "| C2 | Every file path labeled `[Existing]`/`[New]`/`[Inferred]`/`[Speculative]` |"),
    (SKILL_MD, "| C3 | No complete implementation code in Standard/Deep mode |"),
    (SKILL_MD, "| C4 | Every task has ≥1 runnable verification command |"),
    (SKILL_MD, "| C5 | Requirements clarity confirmed (or assumptions explicitly marked `[Assumption]`) |"),
    (SKILL_MD, "| C6 | Risk declared (Gate 4); every Medium/High task has a rollback step |"),
    (SKILL_MD, "| C7 | No unfilled placeholders (`TODO`, `TBD`, `FIXME`, `<...>`) |"),
    (MIGRATION, "never one statement that adds a column and constrains existing rows at once"),
    (MIGRATION, "A rollback must undo exactly what its phase added, and must not destroy data written since"),
]


class TestRulePins:
    @pytest.mark.parametrize("path,text", RULE_PINS, ids=[p[1][:48] for p in RULE_PINS])
    def test_rule_statement_present(self, path, text):
        squash = lambda s: re.sub(r"\s+", " ", s)
        assert squash(text) in squash(read(path))

    def test_gate_1_stop_table_keeps_its_triggers(self):
        gate1 = section(read(SKILL_MD), "Gate 1: Requirements Clarity Gate")
        rows = re.findall(r"^\| (?!Trigger|---)[^\n]+\|$", gate1, re.MULTILINE)
        assert len(rows) >= 5, rows

    def test_skip_threshold_is_the_same_in_gate_2_and_the_tree(self):
        gate2 = section(read(SKILL_MD), "Gate 2: Applicability Gate")
        tree = section(read(APPLICABILITY), "Decision Tree")
        g = re.search(r"One file, <(\d+) lines[^\n]*\*\*SKIP\*\*", gate2)
        t = re.search(r"Single file, <(\d+) lines[^\n]*SKIP", tree)
        assert g and t and g.group(1) == t.group(1) == "30"

    def test_standard_tier_needs_a_majority(self):
        m = re.search(r"\*\*Standard \(≥(\d+)/(\d+) must pass\)\*\*", read(SKILL_MD))
        need, total = int(m.group(1)), int(m.group(2))
        assert need * 2 > total
