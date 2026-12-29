import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

GO = shutil.which("go")

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
TDD_REF = SKILL_DIR / "references" / "tdd-workflow.md"
API_REF = SKILL_DIR / "references" / "api-3layer-template.md"
FAKE_REF = SKILL_DIR / "references" / "fake-stub-template.md"
BOUNDARY_REF = SKILL_DIR / "references" / "boundary-checklist.md"
GOLDEN_DIR = SKILL_DIR / "scripts" / "tests" / "golden"


GOLDEN_CHAR_REF = SKILL_DIR / "references" / "golden-characterization-example.md"

# The skill whose rules this one repeats in short form.
UNIT_TEST_MD = SKILL_DIR.parent / "unit-test" / "SKILL.md"
UNIT_TEST_SCORECARD = SKILL_DIR.parent / "unit-test" / "references" / "boundary-scorecard.md"


def frontmatter(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise AssertionError("missing yaml frontmatter")
    return match.group(1)


def md_section(text: str, heading: str) -> str:
    """Body of the first heading whose text starts with `heading`, up to the next
    heading of the same or a higher level. Assertions read this, not the whole
    document, so a phrase that also appears in another section cannot satisfy them."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m and m.group(2).startswith(heading):
            level = len(m.group(1))
            body = []
            for nxt in lines[i + 1:]:
                n = re.match(r"^(#{1,6})\s", nxt)
                if n and len(n.group(1)) <= level:
                    break
                body.append(nxt)
            return "\n".join(body)
    raise AssertionError(f"section not found: {heading!r}")


def table_row(section: str, key: str) -> str:
    """The markdown table row whose first cell is `key`."""
    for line in section.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == key:
            return line
    raise AssertionError(f"table row not found: {key!r}")


def workflow_step(section: str, number: int) -> str:
    """Numbered workflow step `number` and its indented sub-bullets."""
    m = re.search(rf"^{number}\. .*?(?=^\d+\. |\Z)", section, re.M | re.S)
    if not m:
        raise AssertionError(f"workflow step {number} not found")
    return m.group(0)


def all_skill_text() -> dict[str, str]:
    """Every prose and fixture file the skill ships, keyed by path."""
    files = list(SKILL_DIR.glob("*.md")) + list((SKILL_DIR / "references").glob("*.md"))
    files += list(GOLDEN_DIR.glob("*.json"))
    return {str(p.relative_to(SKILL_DIR)): p.read_text() for p in files}


class TestFrontmatter(unittest.TestCase):
    def test_name_and_description(self) -> None:
        content = SKILL_MD.read_text()
        fm = frontmatter(content)
        self.assertIn("name: tdd-workflow", fm)
        self.assertIn("Red-Green-Refactor", fm)

    def test_trigger_keywords(self) -> None:
        content = SKILL_MD.read_text()
        fm = frontmatter(content)
        self.assertTrue(
            "TDD" in fm or "Test-Driven" in fm,
            "Frontmatter should mention TDD or Test-Driven",
        )


class TestCoreGates(unittest.TestCase):
    def test_six_gates_exist(self) -> None:
        content = SKILL_MD.read_text()
        gates = [
            "Defect Hypothesis Gate",
            "Killer Case Gate",
            "Coverage Gate",
            "Execution Integrity Gate",
            "Concurrency Determinism Gate",
            "Change-Size Test Budget Gate",
        ]
        for gate in gates:
            self.assertIn(gate, content, f"Missing gate: {gate}")

    def test_defect_hypothesis_gate_has_substance(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("hypothesis", content.lower())
        self.assertIn("test case", content.lower())

    def test_killer_case_gate_has_substance(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("killer", content.lower())
        self.assertIn("defect", content.lower())

    def test_coverage_gate_threshold(self) -> None:
        section = md_section(SKILL_MD.read_text(), "3) Coverage Gate")
        self.assertIn(">=80%", section)

    def test_concurrency_gate_race_detection(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("-race", content)


class TestAntiExamples(unittest.TestCase):
    def test_anti_examples_section_exists(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("Anti-Examples", content)

    def test_at_least_6_anti_examples(self) -> None:
        content = SKILL_MD.read_text()
        mistake_count = content.count("### Mistake")
        self.assertGreaterEqual(mistake_count, 6, f"Expected >=6 anti-examples, found {mistake_count}")

    def test_anti_examples_have_bad_good_code(self) -> None:
        content = SKILL_MD.read_text()
        anti_section_start = content.find("## Anti-Examples")
        anti_section_end = content.find("## Quality Scorecard")
        if anti_section_end == -1:
            anti_section_end = len(content)
        section = content[anti_section_start:anti_section_end]
        self.assertGreaterEqual(section.count("// BAD"), 6)
        self.assertGreaterEqual(section.count("// GOOD"), 6)

    def test_anti_example_big_bang_red(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("Big-Bang Red", content)

    def test_anti_example_speculative_code(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("speculative", content.lower())

    def test_anti_example_refactor_behavior_change(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("Refactor phase changes observable behavior", content)

    def test_anti_example_skip_red_evidence(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("Skipping Red evidence", content)

    def test_anti_example_implementation_details(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("implementation details", content.lower())

    def test_anti_example_change_size_mismatch(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("Change-size mismatch", content)


class TestScorecard(unittest.TestCase):
    def test_scorecard_section_exists(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("## Quality Scorecard", content)

    def test_three_tiers(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("### Critical", content)
        self.assertIn("### Standard", content)
        self.assertIn("### Hygiene", content)

    def test_critical_items(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("C1", content)
        self.assertIn("C2", content)
        self.assertIn("C3", content)

    def test_standard_items(self) -> None:
        content = SKILL_MD.read_text()
        for s in ["S1", "S2", "S3", "S4", "S5"]:
            self.assertIn(s, content, f"Missing standard item {s}")

    def test_hygiene_items(self) -> None:
        content = SKILL_MD.read_text()
        for h in ["H1", "H2", "H3", "H4"]:
            self.assertIn(h, content, f"Missing hygiene item {h}")

    def test_decision_rule(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("PASS", content)
        self.assertIn("FAIL", content)
        self.assertIn("All Critical", content)


class TestChangeSizeBudget(unittest.TestCase):
    def test_sml_defined(self) -> None:
        content = SKILL_MD.read_text()
        self.assertTrue("**S**" in content or "S change" in content, "S size not defined")
        self.assertTrue("**M**" in content or "M change" in content, "M size not defined")
        self.assertTrue("**L**" in content or "L change" in content, "L size not defined")

    def test_concrete_loc_thresholds(self) -> None:
        content = SKILL_MD.read_text()
        self.assertTrue(
            "50" in content and "150" in content,
            "Should have LOC thresholds (50, 150)"
        )


class TestAssertionStrategy(unittest.TestCase):
    def test_assertion_style_mentioned(self) -> None:
        content = SKILL_MD.read_text()
        lower = content.lower()
        self.assertTrue(
            "assertion style" in lower or "assertion strategy" in lower,
        )

    def test_testify_and_stdlib(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("testify", content)
        self.assertTrue(
            "stdlib" in content or "standard library" in content.lower(),
        )


class TestCrossReference(unittest.TestCase):
    def test_unit_test_skill_referenced(self) -> None:
        content = SKILL_MD.read_text()
        self.assertTrue(
            "unit-test" in content or "unit test" in content.lower(),
        )

    def test_boundary_checklist_referenced(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("boundary", content.lower())


class TestReferences(unittest.TestCase):
    def test_all_reference_files_exist(self) -> None:
        """SKILL.md § References and the directory list the same files."""
        listed = set(re.findall(r"^- `references/([\w-]+\.md)`",
                                md_section(SKILL_MD.read_text(), "References"), re.M))
        self.assertEqual({p.name for p in (SKILL_DIR / "references").glob("*.md")}, listed)
        self.assertTrue({p.name for p in (TDD_REF, API_REF, FAKE_REF, BOUNDARY_REF, GOLDEN_CHAR_REF)}
                        <= listed)


class TestTDDWorkflowReference(unittest.TestCase):
    def test_end_to_end_walkthrough(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("End-to-End TDD Walkthrough", content)

    def test_red_green_refactor_iterations(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("Iteration 1", content)
        self.assertIn("Iteration 2", content)
        self.assertIn("Red", content)
        self.assertIn("Green", content)

    def test_every_case_of_the_walkthrough_is_complete(self) -> None:
        """Iteration 3 called a `svc` that nothing defined, and had no Red output and no
        implementation. The line numbers in the quoted output are those of the test file
        that the blocks of the page add up to."""
        content = TDD_REF.read_text()
        walk = content[content.index("## End-to-End TDD"):content.index("\n## Refactor Patterns")]
        blocks = re.findall(r"^```go\n(.*?)^```", walk, re.M | re.S)
        header = next(b for b in blocks if b.startswith("package account"))
        first, *others = [b for b in blocks if "t.Run(" in b]
        self.assertEqual(2, len(others))
        for case in (first, *others):
            with self.subTest(case=re.search(r't\.Run\("([^"]+)"', case).group(1)):
                self.assertRegex(case, r"repo := &fakeAccountRepo\{[^`]*"
                                       r"svc := NewAccountService\(repo\)\s+err := svc\.")

        test_file = (header + "\n" + first.rstrip("}\n") + "\n"
                     + "".join("\n" + case for case in others) + "}\n").split("\n")
        quoted = re.findall(r"account_test\.go:(\d+)(:\d+: svc\.TransferFunds undefined)?", walk)
        self.assertEqual(4, len(quoted))
        for number, undefined in quoted:
            with self.subTest(line=number):
                self.assertRegex(test_file[int(number) - 1].strip(),
                                 r"^err := svc\.TransferFunds\(" if undefined
                                 else r"^(?:assert\.Equal|require\.Error)\(")
        for iteration in re.split(r"^### Iteration ", walk, flags=re.M)[1:4]:
            self.assertIn("FAIL: TestTransferFunds/", iteration)
            self.assertRegex(iteration, r"(?m)^\*\*Green\*\*")

    def test_refactor_patterns_table(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("Refactor Patterns", content)
        self.assertIn("Extract Method", content)
        self.assertIn("Extract Interface", content)

    def test_outside_in_vs_inside_out(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("Outside-In", content)
        self.assertIn("Inside-Out", content)

    def test_legacy_code_characterization(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("Legacy Code", content)
        self.assertIn("Characterization", content)
        self.assertIn("characterization", content.lower())

    def test_concrete_go_code_examples(self) -> None:
        content = TDD_REF.read_text()
        self.assertIn("func ", content)
        self.assertIn("assert.", content)
        self.assertIn("require.", content)


class TestAPILayerReference(unittest.TestCase):
    def test_three_layers(self) -> None:
        content = API_REF.read_text()
        self.assertIn("Handler", content)
        self.assertIn("Service", content)
        self.assertIn("Repo", content)

    def test_scenario_matrices(self) -> None:
        content = API_REF.read_text()
        self.assertIn("200", content)
        self.assertIn("400", content)
        self.assertIn("500", content)
        self.assertIn("success", content)
        self.assertIn("dependency_error", content)

    def test_complete_handler_test_example(self) -> None:
        content = API_REF.read_text()
        self.assertIn("httptest.NewRequest", content)
        self.assertIn("httptest.NewRecorder", content)
        self.assertIn("wantStatus", content)

    def test_complete_service_test_example(self) -> None:
        content = API_REF.read_text()
        self.assertIn("func TestUserService", content)
        self.assertIn("fakeUserRepo", content)

    def test_layer_ordering_strategies(self) -> None:
        content = API_REF.read_text()
        self.assertIn("Outside-In", content)
        self.assertIn("Inside-Out", content)

    def test_first_layer_is_the_same_in_every_file(self) -> None:
        """The template's opening list said service first, its last section and
        tdd-workflow.md said handler first for a new endpoint."""
        first = {}
        for approach, layer in re.findall(r"^- New .* → (Outside-In|Inside-Out) \((\w+) first\)$",
                                          TDD_REF.read_text(), re.M):
            first[approach] = layer.lower()
        self.assertEqual({"Outside-In", "Inside-Out"}, set(first))

        template = API_REF.read_text()
        ordering = md_section(template, "Layer Test Ordering")
        for approach, layer in first.items():
            step1 = re.search(rf"^{approach} \([^)]*\):\n\s+1\. (\w+) test", ordering, re.M)
            self.assertEqual(layer, step1.group(1).lower(), approach)
        self.assertNotRegex(template[:template.index("\n## ")], r"(?m)^\d+\. ",
                            "a second sequence above the section that owns the order")

        layered = {}
        for path in sorted(GOLDEN_DIR.glob("*.json")):
            scenario = json.loads(path.read_text())
            if re.search(r"\b(handler|service) tests?\b", scenario["expected_tdd_phases"]["red"], re.I):
                layered[path.name] = scenario
        self.assertGreaterEqual(len(layered), 3, "scenarios that name a layer")
        for name, scenario in layered.items():
            with self.subTest(fixture=name):
                approach, _, steps = scenario["expected_tdd_phases"]["red"].partition(": ")
                self.assertIn(approach, first, "the scenario must say which order applies")
                self.assertEqual(first[approach], re.search(r"(\w+) test", steps).group(1).lower())
                if "endpoint" in scenario["description"]:
                    self.assertEqual("Outside-In", approach)

    def test_naming_patterns(self) -> None:
        content = API_REF.read_text()
        self.assertIn("TestXxxHandler", content)
        self.assertIn("TestXxxService", content)
        self.assertIn("TestXxxRepo", content)


class TestFakeTemplate(unittest.TestCase):
    def test_skeleton_records_state_not_calls(self) -> None:
        """anti-examples.md Mistake 5 rejects asserting a fake's call counter; the
        skeleton must not hand the reader one."""
        self.assertIn("fakeRepo.saveCalls", (SKILL_DIR / "references" / "anti-examples.md").read_text())
        skeleton = re.search(r"```go\n(.*?)```", md_section(FAKE_REF.read_text(), "Minimal Skeleton"),
                             re.S).group(1)
        self.assertNotRegex(skeleton, r"(?i)calls|\w\+\+")
        self.assertRegex(skeleton, r"f\.saved = append\(f\.saved, ")


class TestBoundaryChecklist(unittest.TestCase):
    def test_12_items(self) -> None:
        content = BOUNDARY_REF.read_text()
        items = re.findall(r"^\d+\.\s", content, re.MULTILINE)
        self.assertGreaterEqual(len(items), 12, f"Expected >=12 items, found {len(items)}")

    def test_key_boundary_types(self) -> None:
        content = BOUNDARY_REF.read_text()
        for item in ["nil input", "empty value", "dependency error", "context cancellation", "concurrency", "killer case"]:
            self.assertIn(item, content, f"Missing boundary: {item}")

    def test_defect_hypothesis_patterns(self) -> None:
        content = BOUNDARY_REF.read_text()
        self.assertIn("Defect Hypothesis", content)
        self.assertIn("off-by-one", content)
        self.assertIn("error propagation", content.lower())

    def test_killer_case_design_internalized(self) -> None:
        content = BOUNDARY_REF.read_text()
        self.assertIn("Killer Case Design", content)
        self.assertIn("Defect hypothesis", content)
        self.assertIn("Fault injection", content)
        self.assertIn("Critical assertion", content)
        self.assertIn("Kill verification", content)

    def test_concrete_killer_case_code(self) -> None:
        content = BOUNDARY_REF.read_text()
        self.assertIn("```go", content)
        self.assertIn("assert.", content)


class TestGoldenFixtures(unittest.TestCase):
    def test_golden_dir_exists(self) -> None:
        self.assertTrue(GOLDEN_DIR.exists())

    def test_at_least_8_fixtures(self) -> None:
        fixtures = list(GOLDEN_DIR.glob("*.json"))
        self.assertGreaterEqual(len(fixtures), 8, f"Expected >=8, found {len(fixtures)}")

    def test_all_fixtures_valid_json(self) -> None:
        for f in GOLDEN_DIR.glob("*.json"):
            data = json.loads(f.read_text())
            self.assertIn("id", data)
            self.assertIn("change_size", data)
            self.assertIn("change_type", data)
            self.assertIn("skill_rules_that_must_fire", data)

    def test_change_sizes_covered(self) -> None:
        sizes = set()
        for f in GOLDEN_DIR.glob("*.json"):
            data = json.loads(f.read_text())
            sizes.add(data["change_size"])
        self.assertIn("S", sizes)
        self.assertIn("M", sizes)
        self.assertIn("L", sizes)

    def test_change_types_covered(self) -> None:
        types = set()
        for f in GOLDEN_DIR.glob("*.json"):
            data = json.loads(f.read_text())
            types.add(data["change_type"])
        self.assertIn("bugfix", types)
        self.assertIn("feature", types)
        self.assertIn("refactor", types)


class TestOutputContract(unittest.TestCase):
    def test_output_contract_section(self) -> None:
        content = SKILL_MD.read_text()
        self.assertIn("## Output Contract", content)


class TestEvidenceRulesAgreeWithUnitTest(unittest.TestCase):
    """tdd-workflow sends readers to the unit-test skill's killer-case references,
    so its own evidence rules must not contradict them. Each assertion reads the
    section that owns the rule: a phrase elsewhere in the document cannot satisfy it.
    """

    def setUp(self) -> None:
        self.skill = SKILL_MD.read_text()

    def test_red_for_existing_code_is_an_overlay_run(self) -> None:
        step = workflow_step(md_section(self.skill, "Workflow"), 4)
        self.assertIn("go test -overlay", step)
        self.assertIn("never edit the file under test", step)
        self.assertIn("-count=1", step)
        self.assertIn("killer-case-patterns.md", step)
        self.assertIn("Verifying the Kill", step)
        self.assertIn("$PWD", step, "the overlay-key trap must be named where the recipe is given")

    def test_unexecuted_red_is_labelled_unverified(self) -> None:
        step = workflow_step(md_section(self.skill, "Workflow"), 4)
        self.assertIn("Red: Unverified", step)
        integrity = md_section(self.skill, "4) Execution Integrity Gate")
        self.assertIn("Red: Unverified", integrity)
        self.assertIn("Kill: Unverified", integrity)
        contract = md_section(self.skill, "Output Contract")
        self.assertIn("Red: Unverified", contract)

    def test_killer_gate_reports_kill_labels(self) -> None:
        gate = md_section(self.skill, "2) Killer Case Gate")
        self.assertIn("Kill: Verified", gate)
        self.assertIn("Kill: Unverified", gate)
        self.assertIn("go test -overlay", gate)
        contract_line = next(l for l in md_section(self.skill, "Output Contract").split("\n")
                             if l.startswith("- `Killer cases`"))
        self.assertIn("Kill: Verified", contract_line)
        self.assertIn("Kill: Unverified", contract_line)

    def test_coverage_gate_is_per_test_target(self) -> None:
        gate = md_section(self.skill, "3) Coverage Gate")
        self.assertIn("per test target", gate)
        self.assertIn("go tool cover -func", gate)
        self.assertIn("package-wide", gate, "package scope must be the opt-in exception")
        self.assertIn("cover-check", gate, "the CI floor must be told apart from the task gate")
        self.assertNotIn("changed package", gate.lower())

    def test_scorecard_c1_requires_an_executed_failing_run(self) -> None:
        row = table_row(md_section(self.skill, "Critical (all must pass"), "C1")
        self.assertIn("executed failing run", row)
        self.assertIn("hypothesis alone is FAIL", row)
        self.assertIn("never PASS", row, "Red: Unverified must not score as PASS")

    def test_scorecard_s4_is_per_test_target(self) -> None:
        row = table_row(md_section(self.skill, "Standard (≥4/5"), "S4")
        self.assertIn("Each test target", row)
        self.assertNotIn("Changed package", row)

    def test_golden_characterization_example_uses_an_overlay(self) -> None:
        text = GOLDEN_CHAR_REF.read_text()
        red = md_section(text, "Red → Green evidence")
        self.assertIn("-overlay", red)
        self.assertIn("--- FAIL", red, "Red evidence is a quoted failing line")
        self.assertNotIn("Revert mutation", red)
        self.assertIn("overlay", table_row(md_section(text, "Scorecard"), "C1"))

    def test_boundary_checklist_killer_design_has_kill_verification(self) -> None:
        design = md_section(BOUNDARY_REF.read_text(), "Killer Case Design")
        element4 = next(l for l in design.split("\n") if l.startswith("4. "))
        self.assertIn("Kill verification", element4)
        self.assertIn("Kill: Verified", element4)
        self.assertIn("Kill: Unverified", element4)

    def test_retired_rules_do_not_reappear_anywhere(self) -> None:
        retired = {
            "editing the source to get Red": re.compile(r"temporarily break the production code", re.I),
            "a hypothesis counted as Red": re.compile(
                r"hypothesis[^.\n]*serves as[^.\n]*Red evidence", re.I),
            "coverage gated on changed packages": re.compile(
                r"changed package\(?s?\)?\s*(>=|≥)\s*80", re.I),
            "removal-risk element": re.compile(r"\bRemoval risk\b", re.I),
        }
        for path, text in all_skill_text().items():
            for why, pattern in retired.items():
                with self.subTest(path=path, rule=why):
                    self.assertIsNone(pattern.search(text), f"{path} reintroduces {why}")


@unittest.skipUnless(UNIT_TEST_MD.is_file(), "the unit-test skill is not next to this one")
class TestSameVerdictAsUnitTest(unittest.TestCase):
    """SKILL.md says both skills call the same target met or not met. That was untrue for
    weeks: unit-test got an exception for unreachable blocks and this skill did not. These
    tests read both skills."""

    # Every bullet of unit-test § Coverage Gate Policy, by its first words: the value it
    # states, and where this skill states the same one. None: the bullet does not decide
    # whether a target meets the gate. A bullet missing here is a rule nobody compared.
    COVERAGE_RULES = {
        "Coverage gate:": (r">= (\d+)%", r">=(\d+)% per test target"),
        "**Gate scope": (r"every \*\*(test target)\*\*", r"per (test target)"),
        "**Package scope**": (r"applies only when the task is (package-wide)",
                              r"applies only when the task is (package-wide)"),
        "To see what a target still misses": None,
        "**Unreachable blocks.**": (r"still meets it when (every block it misses is unreachable)",
                                    r"still meets it when (every block it misses is unreachable)"),
        "For integration-heavy/IO-heavy packages": (r"\*\*(\d+–\d+%)\*\*",
                                                    r"IO-heavy packages.*? (\d+–\d+%)"),
        "Never inflate coverage": None,
    }

    def setUp(self) -> None:
        self.skill = SKILL_MD.read_text()
        self.gate = md_section(self.skill, "3) Coverage Gate")
        self.theirs = UNIT_TEST_MD.read_text()
        policy = md_section(self.theirs, "Coverage Gate Policy")
        self.policy = re.findall(r"^- (.*(?:\n  .*)*)", policy[:policy.index("\n#### ")], re.M)

    def test_every_coverage_rule_of_unit_test_applies_here(self) -> None:
        self.assertGreaterEqual(len(self.policy), 5)
        for bullet in self.policy:
            with self.subTest(rule=bullet[:50]):
                start = next((s for s in self.COVERAGE_RULES if bullet.startswith(s)), None)
                self.assertIsNotNone(start, "a unit-test coverage rule this skill was never "
                                            "compared with")
                if self.COVERAGE_RULES[start] is None:
                    continue
                theirs, ours = self.COVERAGE_RULES[start]
                here = re.search(ours, self.gate)
                self.assertIsNotNone(here, "the coverage gate does not state this rule")
                self.assertEqual(re.search(theirs, bullet).group(1), here.group(1))

    def test_package_scope_has_the_same_triggers(self) -> None:
        def triggers(text: str) -> list:
            listed = re.search(r"package-wide — (.*?)\. |package-wide — (.*?)\.$", text, re.M)
            return re.split(r", (?:or )?", listed.group(1) or listed.group(2))

        theirs = triggers(next(b for b in self.policy if b.startswith("**Package scope**")))
        ours = triggers(self.gate)
        self.assertEqual(len(theirs), len(ours), f"unit-test: {theirs}; here: {ours}")
        for word in ("user asks", "recover", "config"):
            self.assertEqual(1, sum(word in t for t in theirs), f"{word!r} in unit-test")
            self.assertEqual(1, sum(word in t for t in ours), f"{word!r} here")

    def test_unverified_kill_is_graded_the_same_way(self) -> None:
        item11 = UNIT_TEST_SCORECARD.read_text()
        c2 = table_row(md_section(self.skill, "Critical (all must pass"), "C2")
        self.assertIn("An honest `Kill: Unverified` with a reason still PASSES", item11)
        self.assertIn("An honest `Kill: Unverified` passes", c2)
        self.assertIn("**unlabelled** kill claim is a FAIL", item11)
        self.assertIn("unlabelled kill claim is FAIL", c2)

    def test_a_session_that_ran_nothing_is_pending_not_pass(self) -> None:
        integrity = md_section(self.theirs, "Reporting Integrity")
        self.assertIn("`PENDING (not run)`", integrity)
        scoring = self.skill[self.skill.index("\nScoring:"):self.skill.index("\n## Output Contract")]
        self.assertNotRegex(scoring, r"PASS \([^)]*no Go toolchain")
        self.assertRegex(scoring, r"(?m)^- \*\*PENDING \(not run\)\*\*: .*do not report PASS")
        verdict = next(l for l in scoring.split("\n") if "the verdict must name it" in l)
        self.assertIn("`PASS (kill unverified:", verdict)
        self.assertIn("`PASS (C1 unverified:", verdict)

    def test_a_failure_the_code_already_shows_is_fail_without_go(self) -> None:
        """"Any Critical fails → FAIL" and "nothing ran → PENDING" both applied to a missing
        killer case on a machine without Go. Both skills settle it the same way."""
        rule = "PENDING replaces only PASS, never FAIL"
        self.assertIn(rule, md_section(self.theirs, "Reporting Integrity"))
        scoring = self.skill[self.skill.index("\nScoring:"):self.skill.index("\n## Output Contract")]
        pending = next(l for l in scoring.split("\n") if l.startswith("- **PENDING (not run)**"))
        self.assertIn(rule, pending)
        self.assertIn("C2 without a killer case", pending)
        self.assertIn("makes the verdict FAIL here too", pending)


class TestGoldenCharacterizationExample(unittest.TestCase):
    """The example quotes test runs: which cases fail when each defect is injected, and
    the coverage. These tests extract its code, repeat the runs and compare. A page that
    only looks like evidence is what the skill tells its readers not to write."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = GOLDEN_CHAR_REF.read_text()
        blocks = re.findall(r"^```go\n(.*?)^```", cls.text, re.M | re.S)
        cls.source = next(b for b in blocks if "func IsPrivateIPLiteral" in b)
        cls.test_code = next(b for b in blocks if "func TestIsPrivateIPLiteral" in b)

    def _injected_defects(self) -> list:
        """(hypotheses, old code, new code, cases that failed) per row of the table."""
        rows = []
        for line in md_section(self.text, "Red → Green evidence").split("\n"):
            m = re.match(r"\|([^|]*)\| `([^`]+)` → `([^`]+)` \|([^|]*)\|$", line)
            if m:
                rows.append((set(re.findall(r"H\d+", m.group(1))), m.group(2), m.group(3),
                             set(re.findall(r"`([^`]+)`", m.group(4)))))
        return rows

    def test_case_count_fits_the_stated_budget(self) -> None:
        stated = [int(n) for n in re.search(r"doubled to (\d+)-(\d+) cases", self.text).groups()]
        gate = md_section(SKILL_MD.read_text(), "6) Change-Size Test Budget Gate")
        s_budget = re.search(r"(\d+)-(\d+) cases/method", table_row(gate, "**S**")).groups()
        self.assertEqual([2 * int(n) for n in s_budget], stated)
        cases = re.findall(r'^\t\t\{"(\w+)",', self.test_code, re.M)
        self.assertGreaterEqual(len(cases), stated[0])
        self.assertLessEqual(len(cases), stated[1], f"{len(cases)} cases exceed the stated budget")

    def test_every_check_and_every_hypothesis_has_an_injected_defect(self) -> None:
        rows = self._injected_defects()
        self.assertEqual(set(re.findall(r"addr\.Is\w+\(\)", self.source)),
                         {old for _, old, new, _ in rows if new == "false"},
                         "checks of the function whose removal the table does not show")
        hypotheses = set(re.findall(r"^\| (H\d+) \|", md_section(
            self.text, "Defect hypotheses → test mapping"), re.M))
        self.assertEqual(hypotheses, set().union(*(row[0] for row in rows)))

    @unittest.skipIf(GO is None, "go toolchain not installed")
    def test_the_quoted_runs_are_what_go_prints(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="tdd-golden-")).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        pkg = root / "internal" / "urlutil"
        pkg.mkdir(parents=True)
        (root / "mut").mkdir()
        (root / "go.mod").write_text("module example.com/app\n\ngo 1.22\n")
        (pkg / "urlutil.go").write_text(self.source)
        (pkg / "urlutil_test.go").write_text(self.test_code)
        env = dict(os.environ, GOTOOLCHAIN="local", GOFLAGS="", GOCACHE=str(root / ".gocache"))
        env.pop("GOROOT", None)  # a GOROOT of another version breaks the build

        def go(*args: str) -> str:
            run = subprocess.run([GO, *args], cwd=root, env=env, capture_output=True, text=True)
            return run.stdout + run.stderr

        def lines(output: str) -> set:
            """Output lines without timings and indentation."""
            return {" ".join(re.sub(r"\(?\b\d+\.\d+s\)?", "", l).split())
                    for l in output.split("\n")}

        printed = go("test", "-count=1", "-coverprofile=coverage.out", "./internal/urlutil")
        self.assertRegex(printed, r"(?m)^ok\s", "the example must pass on its own code")
        printed += go("tool", "cover", "-func=coverage.out")

        overlay = root / "mut" / "overlay.json"
        overlay.write_text(json.dumps(
            {"Replace": {str(pkg / "urlutil.go"): str(root / "mut" / "urlutil.go")}}))
        evidence = md_section(self.text, "Red → Green evidence")
        with_output = set(re.findall(r"Output for (H\d+):", evidence))
        self.assertLessEqual({"H1", "H6"}, with_output)
        for hypotheses, old, new, named in self._injected_defects():
            with self.subTest(change=f"{old} -> {new}"):
                self.assertEqual(1, self.source.count(old))
                (root / "mut" / "urlutil.go").write_text(self.source.replace(old, new))
                output = go("test", "-count=1", f"-overlay={overlay}", "./internal/urlutil")
                self.assertNotIn("build failed", output)
                self.assertEqual(
                    named, set(re.findall(r"--- FAIL: TestIsPrivateIPLiteral/(\S+)", output)))
                if hypotheses & with_output:
                    printed += output

        quoted = {l for l in lines(evidence) if l.startswith(("--- FAIL", "urlutil_test.go:"))}
        coverage = md_section(self.text, "Coverage")
        quoted |= {l for l in lines(coverage[:coverage.index("Gate scope")])
                   if l and not l.startswith(("$", "```"))}
        self.assertGreaterEqual(len(quoted), 5)
        self.assertEqual(set(), quoted - lines(printed), "quoted, but go does not print it")


if __name__ == "__main__":
    unittest.main()
