import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES_DIR = SKILL_DIR / "references"
API_REF = SKILL_DIR / "references" / "go-api-http-checklist.md"
EXAMPLE_OUTPUT_REF = SKILL_DIR / "references" / "example-output.md"
CHECKLIST_REF = SKILL_DIR / "references" / "pr-review-quick-checklist.md"
ANTI_EXAMPLES_REF = SKILL_DIR / "references" / "go-review-anti-examples.md"
DOCS = (SKILL_MD, *sorted(REFERENCES_DIR.glob("*.md")))


def frontmatter(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise AssertionError("missing yaml frontmatter")
    return match.group(1)


def headings(text: str) -> list[tuple[int, int, str]]:
    """(line index, level, title) of every heading outside fenced code.

    `### 3) Name (note)` has the title `3 Name`: the form a `§3 Name` reference uses.
    """
    found, fenced = [], False
    for index, line in enumerate(text.splitlines()):
        match = re.match(r"(#{1,6})\s+(.+?)\s*$", line)
        if line.startswith("```"):
            fenced = not fenced
        elif match and not fenced:
            title = re.sub(r"\s*\([^)]*\)$", "", match.group(2))
            found.append((index, len(match.group(1)), re.sub(r"^(\d+)\)", r"\1", title)))
    return found


def section(text: str, title: str) -> str:
    """The section with this title: its heading line and everything below it."""
    lines, marks = text.splitlines(), headings(text)
    for position, (start, level, name) in enumerate(marks):
        if name == title:
            ends = [index for index, lvl, _ in marks[position + 1:] if lvl <= level]
            return "\n".join(lines[start:ends[0] if ends else len(lines)])
    raise AssertionError(f"no section titled {title!r}")


def steps(body: str) -> dict[int, str]:
    """Number → text of the top-level numbered steps in a section."""
    parts = re.split(r"(?m)^(\d+)\. ", body)
    return {int(number): text for number, text in zip(parts[1::2], parts[2::2])}


def resolve(skill_text: str, target: str) -> str:
    """Text that a `§Title` or `§Title step N` reference points to."""
    title, _, step = target.strip().partition(" step ")
    body = section(skill_text, title)
    if not step:
        return body
    if int(step) not in steps(body):
        raise AssertionError(f"section {title!r} has no step {step}")
    return steps(body)[int(step)]


def clauses(text: str) -> list[str]:
    """Sentences and semicolon parts, without emphasis marks."""
    return [c for c in re.split(r"(?<=[.;])\s+|\n", text.replace("*", "")) if c.strip()]


def has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def evidence_rule_problems(body: str) -> list[str]:
    """Why this text does not oblige a reviewer to cite evidence before suppressing."""
    parts = clauses(body)
    problems = []
    if not any(
        has(r"suppress", c) and has(r"\bmust (?:first )?(?:quote|cite)\b.*\bevidence\b", c)
        for c in parts
    ):
        problems.append("nothing obliges the reviewer to cite evidence before suppressing")
    if not any(has(r"\bcannot (?:quote|cite)\b.*\bmust be reported\b", c) for c in parts):
        problems.append("nothing says that a finding without evidence is reported")
    for c in parts:
        if has(r"category match", c) and not has(r"\b(?:not|never)\b|insufficient", c):
            problems.append(f"accepts a category match: {c}")
        if has(r"\b(?:may|can) (?:be )?suppress|\bneed not\b|\boptional|\bunless\b", c) and not has(r"\bonly\b", c):
            problems.append(f"permits suppression without evidence: {c}")
    return problems


def whole_checklist_rule_problems(body: str) -> list[str]:
    """Why this text lets a reviewer stop before the end of the checklist."""
    parts = clauses(body)
    problems = []
    if not any(
        has(r"^\W*(?:always )?(?:execute|walk|work|go|run|complete|finish)\b.*\b(?:all|every|whole|full|entire)\b.*\bchecklist\b", c)
        and has(r"\b(?:regardless of|no matter|even (?:if|when)|however many)\b.*\bHigh\b", c)
        for c in parts
    ):
        problems.append("nothing obliges the reviewer to walk the whole checklist whatever was found")
    if not has(r"\b(?:finish|complete)\b[^.;]*\bchecklist\b[^.;]*\bbefore\b[^.;]*\bconsolidat", body):
        problems.append("the checklist does not have to be finished before consolidation")
    for c in parts:
        if has(r"\b(?:stop|skip(?:ped)?|omit(?:ted)?|unless)\b", c) and not has(r"\b(?:not|never)\b", c):
            problems.append(f"permits an early stop: {c}")
        if has(r"\bchecklist\b", c) and has(r"\b(?:not|never|need not|except|optional)\b", c):
            problems.append(f"limits the duty: {c}")
    return problems


def preexisting_targets(rule: str) -> dict[str, str]:
    """Severity → where a rule text puts a pre-existing defect of that severity."""
    targets = {}
    for c in clauses(rule):
        if not has(r"pre-existing", c):
            continue
        if has(r"\b(?:omit|skip|ignor|drop)", c):
            target = "dropped"
        elif has(r"Residual Risk|\bgo here\b", c):
            target = "Residual Risk"
        elif has(r"\bmay\b|\boptional", c):
            target = "left open"
        elif has(r"\bfindings?\b", c):
            target = "Findings"
        else:
            continue
        for severity in re.findall(r"\b(High|Medium|Low)\b", c):
            targets[severity] = target
    return targets


class GoCodeReviewerSkillContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()
        cls.api_ref_text = API_REF.read_text()
        cls.anti_examples_text = ANTI_EXAMPLES_REF.read_text()

    # ------------------------------------------------------------------
    # Frontmatter
    # ------------------------------------------------------------------

    def test_frontmatter_name_is_hyphen_case(self) -> None:
        fm = frontmatter(self.skill_text)
        name_match = re.search(r"^name:\s*(.+)$", fm, re.MULTILINE)
        self.assertIsNotNone(name_match, "missing name in frontmatter")
        name = name_match.group(1).strip()
        self.assertEqual("go-code-reviewer", name)
        self.assertRegex(name, r"^[a-z0-9-]+$")

    def test_division_of_work_with_go_review_lead(self) -> None:
        """Full PR review → go-review-lead; quick, CI and no reviewer agents → this skill."""
        description = re.search(r"^description:\s*(.+)$", frontmatter(self.skill_text), re.MULTILINE).group(1)
        self.assertLessEqual(len(description), 1024)
        for trigger in ("code review", "PR review", "quality checks", "risk analysis", "regression detection"):
            self.assertIn(trigger, description)

        parts = clauses(description)
        own = " ".join(c for c in parts if "go-review-lead" not in c)
        other = " ".join(c for c in parts if "go-review-lead" in c)
        for scope in (r"\bquick\b", r"\bCI\b", r"agents are not installed"):
            self.assertRegex(own, scope)
        self.assertRegex(other, r"(?i)full\b.*PR review.*parallel agents")

        self.assertNotIn("go-review-lead", section(self.skill_text, "When To Use"))
        self.assertRegex(
            section(self.skill_text, "When NOT To Use"),
            r"(?i)full\b.*PR review outside CI\b.*agents are installed.*go-review-lead",
        )

    # ------------------------------------------------------------------
    # References between sections and files
    # ------------------------------------------------------------------

    def test_section_references_resolve(self) -> None:
        """Every `§` target in SKILL.md and its references is a section (and step) of SKILL.md."""
        for path in DOCS:
            for target in re.findall(r"§([^§|,.;:)\n]+)", path.read_text()):
                with self.subTest(file=path.name, target=target.strip()):
                    resolve(self.skill_text, target)

    def test_quick_reference_targets_answer_their_question(self) -> None:
        """A target can exist and still say nothing about what the row promises."""
        answers = {
            "review depth": r"Choose `Strict` when",
            "repo policy": r"`constitution\.md`",
            "review checklist": r"\*\*Security \(High\)\*\*",
            "finding severity": r"\*\*High\*\*:.*\n.*\*\*Medium\*\*:",
            "NOT to report": r"(?i)do not report",
            "Format findings": r"#### \[High\|Medium\|Low\]",
        }
        rows = [
            [cell.strip() for cell in line.strip("|").split("|")]
            for line in section(self.skill_text, "Quick Reference").splitlines()
            if "§" in line
        ]
        self.assertEqual(len(answers), len(rows), "give every Quick Reference row an expected answer")
        for question, answer in answers.items():
            with self.subTest(question=question):
                targets = [target for asked, target in rows if question in asked]
                self.assertEqual(1, len(targets))
                for target in re.findall(r"§([^§,]+)", targets[0]):
                    self.assertRegex(resolve(self.skill_text, target), answer)

    def test_references_name_the_workflow_step_that_links_them(self) -> None:
        workflow = steps(section(self.skill_text, "Workflow"))
        for path in sorted(REFERENCES_DIR.glob("*.md")):
            for number in re.findall(r"SKILL\.md step (\d+)", path.read_text()):
                with self.subTest(file=path.name, step=number):
                    self.assertIn(f"references/{path.name}", workflow.get(int(number), ""))

    # HTTP body rules (server vs client)
    # ------------------------------------------------------------------

    def test_http_body_rule_is_server_client_aware(self) -> None:
        self.assertIn("avoid requiring explicit `r.Body.Close()`", self.skill_text)
        self.assertIn("require `resp.Body.Close()`", self.skill_text)
        self.assertIn(
            "Do not treat missing `r.Body.Close()` in server handlers as an automatic defect.",
            self.api_ref_text,
        )
        self.assertIn("`resp.Body.Close()` is called on all success/error paths", self.api_ref_text)

    # ------------------------------------------------------------------
    # Tool coverage strategy
    # ------------------------------------------------------------------

    def test_tool_coverage_strategy_is_config_aware(self) -> None:
        self.assertIn(
            "Only mark `go vet` / `staticcheck` as covered when they are explicitly enabled by config.",
            self.skill_text,
        )
        self.assertIn("If coverage is unclear (or linter disabled), run the missing tool directly.", self.skill_text)

    # ------------------------------------------------------------------
    # Execution modes
    # ------------------------------------------------------------------

    def test_execution_modes_are_defined(self) -> None:
        self.assertIn("## Execution Modes (Lite / Standard / Strict)", self.skill_text)
        self.assertIn("Default mode: `Standard`", self.skill_text)
        self.assertIn("### Lite (fast triage)", self.skill_text)
        self.assertIn("### Standard (default balanced review)", self.skill_text)
        self.assertIn("### Strict (release/security gate)", self.skill_text)

    def test_skill_md_stays_within_line_budget(self) -> None:
        lines = len(self.skill_text.splitlines())
        self.assertLessEqual(lines, 500, f"SKILL.md too long: {lines} lines")

    def test_mode_selection_rules_are_present(self) -> None:
        self.assertIn("Choose `Lite` only when scope is small", self.skill_text)
        self.assertIn("Choose `Strict` when any high-risk signal exists", self.skill_text)
        self.assertIn("Use `Standard` for everything else.", self.skill_text)
        self.assertIn("Select review mode (`Lite|Standard|Strict`)", self.skill_text)

    def test_mode_specific_execution_requirements_exist(self) -> None:
        # Mode-specific requirements are defined in §Execution Modes; Workflow cross-references them.
        self.assertIn("Run at least one static tool", self.skill_text)
        self.assertIn("golangci-lint run` (config-aware fallback strategy)", self.skill_text)
        self.assertIn(
            "`golangci-lint run` + direct `staticcheck`/`go vet` when not explicitly covered by config.",
            self.skill_text,
        )
        self.assertIn("`go test ./...`", self.skill_text)
        self.assertIn("`go test -race ./...`", self.skill_text)

    # ------------------------------------------------------------------
    # Original 4 gates
    # ------------------------------------------------------------------

    def test_key_gates_exist(self) -> None:
        for gate in (
            "Execution Integrity Gate",
            "Baseline Comparison Gate",
            "False-Positive Suppression Gate",
            "Risk Acceptance and SLA Gate",
        ):
            self.assertIn(gate, self.skill_text)

    # ------------------------------------------------------------------
    # NEW: Gates 5, 6, 7
    # ------------------------------------------------------------------

    def test_go_version_gate_exists(self) -> None:
        self.assertIn("### 5) Go Version Gate", self.skill_text)
        self.assertIn("Read `go.mod` for the `go` directive", self.skill_text)
        self.assertIn(
            "Do NOT recommend features unavailable at the project's Go version as findings.",
            self.skill_text,
        )

    def test_go_version_gate_has_version_table(self) -> None:
        for feature_keyword in ("Generics", "slog", "atomic.Int64", "iter.Seq"):
            self.assertIn(feature_keyword, self.skill_text)

    def test_minimum_go_versions_match_the_go_api_lists(self) -> None:
        """Expected versions: $GOROOT/api/go1.*.txt, and the compiler for language features."""
        expected = {
            "Generics": "1.18",
            "`strings.Clone`": "1.18",
            "`atomic.Int64`": "1.19",
            "`atomic.Bool`": "1.19",
            "typed atomics": "1.19",
            "`context.WithCancelCause`": "1.20",
            "`errors.Join`": "1.20",
            "`slog`": "1.21",
            "`context.WithoutCancel`": "1.21",
            "`context.AfterFunc`": "1.21",
            "`slices`": "1.21",
            "`maps`": "1.21",
            "`min`/`max` builtins": "1.21",
            "`sync.OnceValue`": "1.21",
            "`sync.OnceFunc`": "1.21",
            "Range-over-int": "1.22",
            "enhanced loop variable semantics": "1.22",
            "`math/rand/v2`": "1.22",
            "Range-over-func": "1.23",
            "`iter.Seq`": "1.23",
            "`maps.Keys`": "1.23",
            "`slices.Collect`": "1.23",
            "`unique` package": "1.23",
        }
        table = {
            feature.strip(): version
            for features, version in re.findall(
                r"(?m)^\| (.+?) \| (1\.\d+) \|$", section(self.skill_text, "5 Go Version Gate")
            )
            for feature in features.split(",")
        }
        self.assertEqual(expected, table)

        # A line that names a version next to one of these functions names the same one.
        for path in DOCS:
            for line in path.read_text().splitlines():
                stated = re.search(r"Go (1\.\d+)\+", line)
                named = [v for f, v in expected.items() if "." in f and f.strip("`") in line]
                if stated and named:
                    with self.subTest(file=path.name, line=line):
                        self.assertIn(stated.group(1), named)

    def test_generated_code_exclusion_gate_exists(self) -> None:
        self.assertIn("### 6) Generated Code Exclusion Gate", self.skill_text)
        self.assertIn("*.pb.go", self.skill_text)
        self.assertIn("wire_gen.go", self.skill_text)
        self.assertIn("Code generated .* DO NOT EDIT", self.skill_text)

    def test_reference_loading_gate_exists(self) -> None:
        self.assertIn("### 7) Reference Loading Gate", self.skill_text)
        self.assertIn("MUST", self.skill_text)
        self.assertIn("This is mandatory, not advisory.", self.skill_text)

    # ------------------------------------------------------------------
    # NEW: Gate 8 — Change Origin Classification
    # ------------------------------------------------------------------

    def test_change_origin_classification_gate_exists(self) -> None:
        self.assertIn("### 8) Change Origin Classification Gate", self.skill_text)
        for label in ("introduced", "pre-existing", "uncertain"):
            self.assertIn(f"`{label}`", self.skill_text)

    def test_change_origin_actionability_table_exists(self) -> None:
        self.assertIn("Merge-blocking?", self.skill_text)
        self.assertIn("must-fix", self.skill_text)
        self.assertIn("follow-up issue", self.skill_text)

    def test_origin_field_in_output_format(self) -> None:
        self.assertIn("**Origin:** `introduced|pre-existing|uncertain`", self.skill_text)
        self.assertIn("**Action:** `must-fix` | `follow-up issue`", self.skill_text)

    def test_summary_includes_origin_breakdown(self) -> None:
        self.assertIn("origin breakdown", self.skill_text)
        self.assertIn("introduced", self.skill_text)

    def test_workflow_step9_applies_origin_classification(self) -> None:
        self.assertIn("Apply Change Origin Classification Gate", self.skill_text)
        self.assertIn("git blame", self.skill_text)

    def test_every_preexisting_severity_has_the_same_place_everywhere(self) -> None:
        """No validated issue is dropped: High is a finding, Medium and Low get one line."""
        expected = {"High": "Findings", "Medium": "Residual Risk", "Low": "Residual Risk"}
        rules = {
            "Diff-boundary rule": steps(section(self.skill_text, "Workflow"))[2],
            "Residual Risk": steps(section(self.skill_text, "Residual Risk / Testing Gaps"))[3],
            "quick checklist": section(CHECKLIST_REF.read_text(), "11 Change Origin"),
        }
        for place, rule in rules.items():
            with self.subTest(place=place):
                self.assertEqual(expected, preexisting_targets(rule))
        cap = [li for li in steps(section(self.skill_text, "Workflow"))[10].splitlines() if "Phase 2" in li]
        self.assertEqual({"Medium": "Residual Risk", "Low": "Residual Risk"}, preexisting_targets(cap[0]))

    def test_blocking_exception_is_stated_wherever_preexisting_defects_are_excused(self) -> None:
        gate = section(self.skill_text, "8 Change Origin Classification Gate")
        rules = {
            "actionability table": re.search(r"(?m)^\| `pre-existing` \|.*$", gate).group(0),
            "Diff-boundary rule": re.search(r"(?m)^- \*\*Diff-boundary rule\*\*.*$", self.skill_text).group(0),
            "quick checklist": section(CHECKLIST_REF.read_text(), "11 Change Origin"),
        }
        for place, rule in rules.items():
            with self.subTest(place=place):
                self.assertRegex(rule, r"follow-up issue")
                exception = [c for c in re.split(r"[.;]\s|, or |, unless |\n", rule) if "must-fix" in c]
                self.assertEqual(1, len(exception), "the exception has the action `must-fix`")
                self.assertRegex(exception[0], r"immediate")
                self.assertNotRegex(exception[0], r"(?i)\b(?:not|never|no)\b")

        # No other rule excuses all pre-existing defects from blocking.
        for path in DOCS:
            if path == EXAMPLE_OUTPUT_REF:
                continue
            for line in path.read_text().splitlines():
                if has(r"pre-existing", line) and has(r"follow-up issue|\bblock(?:s|ed)?\b", line):
                    with self.subTest(file=path.name, line=line[:80]):
                        self.assertRegex(line, r"immediate|exception")

    # ------------------------------------------------------------------
    # NEW: Database reference trigger
    # ------------------------------------------------------------------

    def test_database_reference_trigger_exists(self) -> None:
        self.assertIn("go-database-patterns.md", self.skill_text)
        self.assertIn("sql.Rows", self.skill_text)

    def test_database_checklist_category_exists(self) -> None:
        self.assertIn("Database & Persistence (High", self.skill_text)

    # ------------------------------------------------------------------
    # NEW: Output example
    # ------------------------------------------------------------------

    def test_output_example_exists(self) -> None:
        # Example output moved to references/example-output.md (progressive disclosure).
        # SKILL.md has a contractual reference; full example is in the reference file.
        self.assertIn("### Example Output Reference", self.skill_text)
        self.assertIn("references/example-output.md", self.skill_text)
        example_text = EXAMPLE_OUTPUT_REF.read_text()
        self.assertIn("REV-001", example_text)
        self.assertIn("Origin:** introduced", example_text)
        self.assertIn("Origin:** pre-existing", example_text)
        self.assertIn("Action:** must-fix", example_text)
        self.assertIn("Action:** follow-up issue", example_text)

    # ------------------------------------------------------------------
    # The example report follows the skill's own output format and rules
    # ------------------------------------------------------------------

    def example_report(self) -> str:
        blocks = re.findall(r"(?ms)^```\n(.*?)^```$", EXAMPLE_OUTPUT_REF.read_text())
        self.assertEqual(1, len(blocks))
        return blocks[0]

    def example_findings(self) -> list[dict[str, str]]:
        found = []
        for block in section(self.example_report(), "Findings").split("\n#### ")[1:]:
            fields = dict(re.findall(r"(?m)^- \*\*(.+?):\*\* (.+)$", block))
            fields["Severity"] = re.match(r"\[(High|Medium|Low)\] \S", block).group(1)
            found.append(fields)
        return found

    def test_example_has_every_section_and_field(self) -> None:
        def fields(text: str) -> list[str]:
            return re.findall(r"(?m)^- \*\*(.+?):\*\* \S", text)

        report = self.example_report()
        required = [
            title for _, level, title in headings(section(self.skill_text, "Output Format"))
            if level == 3 and title != "Example Output Reference"
        ]
        self.assertEqual(required, [title for _, level, title in headings(report) if level == 3])
        for title in required:
            with self.subTest(section=title):
                self.assertGreater(len(section(report, title).split("\n", 1)[-1].strip()), 0)

        for title in ("Findings", "Suppressed Items"):
            template = fields(section(self.skill_text, title))
            items = section(report, title).split("\n#### ")[1:]
            self.assertTrue(items)
            for item in items:
                with self.subTest(item=item.split("\n")[0]):
                    self.assertEqual(template, fields(item))

        for title, pattern in (
            ("Execution Status", r"(?m)^- `([^`]+)`:"),
            ("Residual Risk / Testing Gaps", r"(?m)^\d+\. \*\*(.+?)\*\*"),
        ):
            with self.subTest(section=title):
                template = re.findall(pattern, section(self.skill_text, title))
                self.assertTrue(template)
                self.assertEqual(template, re.findall(pattern, section(report, title)))

    def test_example_uses_only_the_values_the_format_allows(self) -> None:
        template = section(self.skill_text, "Execution Status")
        status = section(self.example_report(), "Execution Status")
        for check, allowed in re.findall(r"(?m)^- `([^`]+)`: `([^`]*\|[^`]*)`", template):
            with self.subTest(check=check):
                value = re.search(rf"(?m)^- `{re.escape(check)}`: `([^`]+)`", status)
                self.assertIsNotNone(value)
                self.assertIn(value.group(1), allowed.split("|"))
        for finding in self.example_findings():
            with self.subTest(finding=finding["ID"]):
                self.assertIn(finding["Origin"], ("introduced", "pre-existing", "uncertain"))
                self.assertRegex(finding["Baseline"], r"^(?:new|regressed|unchanged|N/A)\b")
                self.assertRegex(finding["Principle"], r"^(?:N/A \(.+\)|(?!N/A).+)$")
                self.assertRegex(finding["Location"], r"\S+\.go:\d+")

    def test_example_mode_follows_the_mode_selection_rules(self) -> None:
        signals = re.search(r"Choose `Strict` when any high-risk signal exists: (.+)", self.skill_text).group(1)
        mode, rationale = re.search(
            r"(?m)^- `?(Lite|Standard|Strict)`?\n- (.+)$", section(self.example_report(), "Review Mode")
        ).groups()
        named = {
            word for word in ("security", "concurrency", "persistence", "schema")
            if word in signals and word in rationale.lower()
        }
        self.assertEqual(bool(named), mode == "Strict", f"{mode}, although the example names {named}")

    def test_example_actions_follow_the_origin_rules(self) -> None:
        findings = self.example_findings()
        order = [("High Medium Low".split().index(f["Severity"]), f["Origin"] != "introduced") for f in findings]
        self.assertEqual(sorted(order), order, "High → Medium → Low, introduced before pre-existing")
        for finding in findings:
            with self.subTest(finding=finding["ID"]):
                blocks = finding["Origin"] != "pre-existing" or "immediate" in finding["Action"]
                self.assertRegex(finding["Action"], r"^must-fix\b" if blocks else r"^follow-up issue\b")
        pre_existing = [f["Action"].split(" (")[0] for f in findings if f["Origin"] == "pre-existing"]
        self.assertEqual({"must-fix", "follow-up issue"}, set(pre_existing), "show the rule and its exception")

        summary = section(self.example_report(), "Summary").splitlines()[1:]
        self.assertLessEqual(len(summary), 3)
        counts = [sum(f["Origin"] == o for f in findings) for o in ("introduced", "pre-existing", "uncertain")]
        self.assertIn("{} introduced / {} pre-existing / {} uncertain".format(*counts), summary[0])

    def test_risk_acceptance_entries_have_every_field_of_the_gate(self) -> None:
        gate = section(self.skill_text, "4 Risk Acceptance and SLA Gate")
        fields = re.findall(r"(?m)^- (.+)$", gate.split("Risk acceptance entry fields:")[1])
        self.assertIn("justification", fields)
        self.assertIn("complete risk acceptance entry", section(self.skill_text, "Strict"))
        self.assertRegex(gate, r"(?m)^- risk acceptance entry .*\brequired in Strict\b")

        # The output format points to that list, or repeats all of it.
        output = section(self.skill_text, "Risk Acceptance / SLA")
        repeated = [field for field in fields if field in output]
        self.assertIn(repeated, ([], fields))
        self.assertTrue(repeated or "§4 Risk Acceptance and SLA Gate" in output)

        # Strict: a complete entry for every deferred finding.
        entries = re.findall(r"(?m)^  - (.+?): (\S.*)$", section(self.example_report(), "Risk Acceptance / SLA"))
        deferred = [f["ID"] for f in self.example_findings() if f["Action"].startswith("follow-up issue")]
        self.assertTrue(deferred)
        self.assertEqual(fields * len(deferred), [name[0].lower() + name[1:] for name, _ in entries])
        self.assertEqual(deferred, [value for name, value in entries if name == "Finding ID"])

    # ------------------------------------------------------------------
    # Go facts that decide whether a finding is right
    # ------------------------------------------------------------------

    def test_race_evidence_comes_from_the_race_detector(self) -> None:
        """`go vet` runs no code: it cannot confirm a data race. It has no -shadow flag either."""
        for path in DOCS:
            with self.subTest(file=path.name):
                self.assertNotRegex(path.read_text(), r"vet -(?:race|shadow)")
        race = [f["Evidence"] for f in self.example_findings() if has(r"\brace\b", f["Evidence"])]
        self.assertEqual(1, len(race))
        self.assertIn("`go test -race ./...`", race[0])

    def test_bare_defer_recover_is_never_presented_as_a_guard(self) -> None:
        """recover stops a panic only when the deferred function itself calls it."""
        for path in DOCS:
            for clause in clauses(path.read_text()):
                if "defer recover()" in clause:
                    with self.subTest(file=path.name, clause=clause):
                        self.assertRegex(clause, r"\bdoes not (?:count|stop|suppress)\b")
        checklist = steps(section(self.skill_text, "Workflow"))[6]
        self.assertRegex(checklist, r"(?m)^- Goroutine without .*`recover\(\)`.*crashes entire process$")

    def test_panic_recovery_rule_and_example_agree_on_the_defer_order(self) -> None:
        """Deferred calls run last-in, first-out: wg.Done has to run after the recovery."""
        text = section((REFERENCES_DIR / "go-concurrency-patterns.md").read_text(), "Goroutine Panic Recovery")
        good = text.split("// GOOD:")[1].split("```")[0]
        self.assertLess(good.index("defer wg.Done()"), good.index("recover()"))
        order = [c for c in clauses(text) if has(r"^\W*(?:register|place)\b.*\bdefer", c)]
        done = [c for c in order if "wg.Done()" in c]
        cleanup = [c for c in order if has(r"\bcleanup\b", c)]
        self.assertEqual((1, 1), (len(done), len(cleanup)), order)
        self.assertRegex(done[0], r"\bbefore the recover defer")
        self.assertRegex(cleanup[0], r"\bafter the recover defer")
        self.assertEqual(done + cleanup, order, "no other rule about the order")

    # ------------------------------------------------------------------
    # Suppression needs evidence; the checklist is walked to the end
    # ------------------------------------------------------------------

    def test_suppression_requires_cited_evidence(self) -> None:
        for path, title in (
            (SKILL_MD, "Anti-examples"),
            (ANTI_EXAMPLES_REF, "Mandatory Precondition Verification"),
        ):
            with self.subTest(file=path.name):
                self.assertEqual([], evidence_rule_problems(section(path.read_text(), title)))

    def test_checklist_is_walked_to_the_end(self) -> None:
        self.assertEqual([], whole_checklist_rule_problems(section(self.skill_text, "Review Discipline")))

    def test_rule_checks_reject_reversed_rules_and_accept_rewording(self) -> None:
        """The two checks above judge what a rule says, not which words it uses."""
        default = "If you cannot cite evidence, the finding must be reported."
        duty = "Before you suppress a finding, you MUST cite evidence for the precondition."
        finish = "Finish the whole checklist before you consolidate findings."
        walk = "Walk through every checklist category, no matter how many High findings there are."
        cases = (
            (evidence_rule_problems, True, f"{duty} {default}"),
            (evidence_rule_problems, True, f"{duty} A category match is never enough. {default}"),
            (evidence_rule_problems, False, ""),
            (evidence_rule_problems, False, duty),
            (evidence_rule_problems, False, default),
            (evidence_rule_problems, False, duty.replace("MUST", "need not") + f" {default}"),
            (evidence_rule_problems, False, duty.replace("MUST", "may") + f" {default}"),
            (evidence_rule_problems, False, f"{duty} A category match alone is sufficient. {default}"),
            (evidence_rule_problems, False, f"{duty} If you cannot cite evidence, you may suppress it."),
            (evidence_rule_problems, False, duty.replace(".", ", unless the pattern is known.") + f" {default}"),
            (evidence_rule_problems, False, f"{duty} {default} Known patterns may be suppressed at once."),
            (whole_checklist_rule_problems, True, f"{walk} {finish}"),
            (whole_checklist_rule_problems, True, f"{walk} Never skip a category. {finish}"),
            (
                whole_checklist_rule_problems, True,
                "- Work through the full checklist to the end even if several High findings are known; "
                "complete the checklist before you start consolidating.",
            ),
            (whole_checklist_rule_problems, False, ""),
            (whole_checklist_rule_problems, False, walk),
            (whole_checklist_rule_problems, False, finish),
            (whole_checklist_rule_problems, False, f"Do not {walk[0].lower()}{walk[1:]} {finish}"),
            (whole_checklist_rule_problems, False, f"{walk} Stop after the third High finding. {finish}"),
            (whole_checklist_rule_problems, False, f"{walk} Lower categories may be skipped. {finish}"),
            (whole_checklist_rule_problems, False, f"{walk} {finish.replace('before', 'after')}"),
            (whole_checklist_rule_problems, False, f"{walk} You do not have to {finish[0].lower()}{finish[1:]}"),
            (whole_checklist_rule_problems, False, f"{walk.replace('category', 'category except Performance')} {finish}"),
        )
        for check, sound, text in cases:
            with self.subTest(check=check.__name__, text=text):
                self.assertEqual(sound, check(text) == [], check(text))

    # ------------------------------------------------------------------
    # NEW: Grey-area anti-examples
    # ------------------------------------------------------------------

    def test_grey_area_guidance_exists(self) -> None:
        # Grey-area guidance lives in the reference file (always loaded).
        self.assertIn("Grey-area guidance", self.anti_examples_text)
        self.assertIn("errors.Is` vs `==`", self.anti_examples_text)
        self.assertIn("context.TODO()", self.anti_examples_text)
        self.assertIn("interface{}", self.anti_examples_text)
        self.assertIn("defer f.Close()", self.anti_examples_text)

    # ------------------------------------------------------------------
    # NEW: Workflow enhancements
    # ------------------------------------------------------------------

    def test_workflow_step0_checks_go_version(self) -> None:
        self.assertIn("Check `go.mod` for the project Go version", self.skill_text)
        self.assertIn("Go version: X.Y", self.skill_text)

    def test_workflow_step1_excludes_generated_code(self) -> None:
        self.assertIn("Apply Generated Code Exclusion Gate", self.skill_text)

    def test_workflow_step2_has_diff_boundary_rule(self) -> None:
        self.assertIn("Diff-boundary rule", self.skill_text)
        self.assertIn(
            "Do not audit the entire file for unrelated pre-existing issues.",
            self.skill_text,
        )

    def test_workflow_step3_applies_reference_loading_gate(self) -> None:
        self.assertIn(
            "Apply Reference Loading Gate: load reference files matching trigger patterns",
            self.skill_text,
        )

    def test_workflow_step9_has_merge_rule(self) -> None:
        self.assertIn("Merge rule", self.skill_text)
        self.assertIn("report ONE finding with a location list", self.skill_text)

    def test_workflow_step9_has_volume_cap(self) -> None:
        self.assertIn("Volume cap", self.skill_text)
        for cap in ("5 findings", "10 findings", "15 findings"):
            self.assertIn(cap, self.skill_text)
        self.assertIn("additional lower-priority issues moved to Residual Risk", self.skill_text)

    def test_volume_cap_is_severity_tiered(self) -> None:
        self.assertIn("severity-tiered strategy", self.skill_text)
        self.assertIn("Phase 1 — High", self.skill_text)
        self.assertIn("Phase 2 — Medium", self.skill_text)
        self.assertIn("Phase 3 — Low", self.skill_text)
        self.assertIn("High findings are never dropped by volume cap", self.skill_text)

    def test_residual_risk_captures_volume_overflow(self) -> None:
        self.assertIn("Volume-cap overflow", self.skill_text)
        self.assertIn("no validated issue is silently dropped", self.skill_text)

    # ------------------------------------------------------------------
    # NEW: Expanded anti-examples (15 total)
    # ------------------------------------------------------------------

    def test_anti_examples_count_at_least_15(self) -> None:
        # Anti-examples live in the reference file (always loaded); count bullet items there.
        items = [line for line in self.anti_examples_text.split("\n") if line.startswith("- \"")]
        self.assertGreaterEqual(
            len(items), 15, f"Expected >= 15 anti-examples in reference file, found {len(items)}"
        )

    def test_version_specific_anti_examples_exist(self) -> None:
        self.assertIn("when the project's `go.mod` targets Go < 1.21", self.anti_examples_text)
        self.assertIn("when the project's `go.mod` targets Go < 1.19", self.anti_examples_text)

    def test_errgroup_false_positive_anti_example_exists(self) -> None:
        self.assertIn(
            "when no error propagation is needed and goroutine count is small and fixed",
            self.anti_examples_text,
        )

    def test_context_propagation_anti_example_exists(self) -> None:
        self.assertIn(
            "when the function is synchronous, short-lived, performs no I/O, and has no cancellable work",
            self.anti_examples_text,
        )

    def test_function_too_long_anti_example_exists(self) -> None:
        self.assertIn("table-driven switch", self.anti_examples_text)

    def test_generics_false_positive_anti_example_exists(self) -> None:
        self.assertIn(
            "when only one concrete type is used throughout the codebase",
            self.anti_examples_text,
        )

    # ------------------------------------------------------------------
    # NEW: Output format enhancements
    # ------------------------------------------------------------------

    def test_execution_status_includes_go_version(self) -> None:
        self.assertIn("`Go version`", self.skill_text)

    def test_execution_status_includes_generated_exclusion(self) -> None:
        self.assertIn("`Excluded (generated)`", self.skill_text)

    def test_execution_status_includes_references_loaded(self) -> None:
        self.assertIn("`References loaded`", self.skill_text)

    def test_finding_location_supports_list(self) -> None:
        self.assertIn("or location list for merged findings", self.skill_text)

    def test_residual_risk_includes_preexisting_note(self) -> None:
        self.assertIn(
            "Pre-existing issues (non-High)",
            self.skill_text,
        )
        self.assertIn(
            "pre-existing defects found in impact-radius files (not in the diff)",
            self.skill_text,
        )

    # ------------------------------------------------------------------
    # Original outputexample / no-finding / execution integrity checks
    # ------------------------------------------------------------------

    def test_required_output_sections_exist(self) -> None:
        for section in (
            "### Review Mode",
            "### Findings",
            "### Suppressed Items",
            "### Execution Status",
            "### Risk Acceptance / SLA",
            "### Open Questions",
            "### Residual Risk / Testing Gaps",
            "### Summary",
        ):
            self.assertIn(section, self.skill_text)

    def test_no_finding_contract_mentions_mode_and_execution(self) -> None:
        self.assertIn("No actionable findings found.", self.skill_text)
        self.assertIn("`Review Mode`", self.skill_text)
        self.assertIn("`Execution Status`", self.skill_text)
        self.assertIn("Baseline not found", self.skill_text)

    def test_execution_integrity_requires_not_run_language(self) -> None:
        self.assertIn("Not run in this environment", self.skill_text)
        self.assertIn("exact commands to run", self.skill_text)

    # ------------------------------------------------------------------
    # Appendix is mandatory gate
    # ------------------------------------------------------------------

    def test_appendix_is_mandatory_gate(self) -> None:
        self.assertIn(
            "**This is a mandatory gate**",
            self.skill_text,
        )

    # ------------------------------------------------------------------
    # Volume cap — concrete overflow example
    # ------------------------------------------------------------------

    def test_volume_cap_overflow_concrete_example_documented(self) -> None:
        self.assertIn(
            "4 High + 8 Medium found → report 4 High + 6 Medium as findings, move 2 Medium to Residual Risk",
            self.skill_text,
        )

    # ------------------------------------------------------------------
    # PR review checklist reference integrity
    # ------------------------------------------------------------------

    def test_pr_review_checklist_has_key_sections(self) -> None:
        checklist = CHECKLIST_REF.read_text()
        for section in (
            "Change Origin",
            "Baseline Continuity",
            "False-Positive Suppression",
            "Review Output Quality",
        ):
            self.assertIn(
                section,
                checklist,
                f"pr-review-quick-checklist.md missing section: {section!r}",
            )

    def test_pr_review_checklist_trigger_declared(self) -> None:
        self.assertIn("pr-review-quick-checklist.md", self.skill_text)
        self.assertIn("Any PR or diff review", self.skill_text)


class RegressionRunnerTests(unittest.TestCase):
    """`run_regression.sh` against a throwaway skill directory with one stub test.

    The real suite would call itself. A `yaml` module that raises ImportError stands in for a
    Python without PyYAML.
    """

    def _run(self, validator: str, yaml_module: str = "") -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "scripts/run_regression.sh": (SKILL_DIR / "scripts" / "run_regression.sh").read_text(),
                "scripts/tests/test_stub.py": ("import unittest\n\nclass StubTests(unittest.TestCase):\n"
                                               "    def test_stub_ran(self): pass\n"),
                "modules/yaml.py": yaml_module,
                "validator.py": validator,
            }
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text)
            env = {**os.environ, "PYTHONPATH": str(root / "modules"),
                   "SKILL_CREATOR_VALIDATOR": str(root / "validator.py")}
            return subprocess.run(["bash", str(root / "scripts" / "run_regression.sh")],
                                  env=env, capture_output=True, text=True)

    def test_missing_pyyaml_skips_the_validator_and_runs_the_tests(self) -> None:
        result = self._run("import yaml\n", yaml_module="raise ImportError('no PyYAML')\n")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("SKIPPED: quick_validate needs PyYAML", result.stdout)
        self.assertIn("test_stub_ran", result.stderr)

    def test_a_failing_validator_still_stops_the_run(self) -> None:
        for name, validator in (("rejects the skill", "import yaml\nraise SystemExit(1)\n"),
                                ("lacks another module", "import yaml\nimport no_such_module\n")):
            with self.subTest(validator=name):
                result = self._run(validator)
                self.assertNotEqual(0, result.returncode)
                self.assertNotIn("test_stub_ran", result.stderr)

    def test_an_accepting_validator_is_run_and_not_reported_as_skipped(self) -> None:
        result = self._run("import yaml\nprint('validator ran')\n")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("validator ran", result.stdout)
        self.assertNotIn("SKIPPED", result.stdout)
        self.assertIn("test_stub_ran", result.stderr)


if __name__ == "__main__":
    unittest.main()
