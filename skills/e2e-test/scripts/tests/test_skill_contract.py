import fnmatch
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"


def load_script(stem: str, alias: str):
    """Import scripts/<stem>.py by path.

    The module must be registered in sys.modules *before* exec_module: both scripts
    use `from __future__ import annotations`, so @dataclass resolves its field types
    through sys.modules[cls.__module__] and raises AttributeError on None when the
    module is absent.
    """
    import importlib.util
    import sys

    path = SKILL_DIR / "scripts" / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(alias, path)
    assert spec and spec.loader, f"cannot load {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return module


def load_linter(alias: str):
    return load_script("lint_e2e_spec", alias)


def frontmatter(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise AssertionError("missing yaml frontmatter")
    return match.group(1)


class TestFrontmatter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()
        cls.fm = frontmatter(cls.skill_text)

    def test_name_is_hyphen_case(self) -> None:
        name_match = re.search(r"^name:\s*(.+)$", self.fm, re.MULTILINE)
        self.assertIsNotNone(name_match, "missing name in frontmatter")
        self.assertEqual("e2e-test", name_match.group(1).strip())

    def test_description_contains_trigger_keywords(self) -> None:
        desc = self.fm.lower()
        for keyword in ["e2e", "playwright", "agent browser", "flaky", "ci"]:
            self.assertIn(keyword, desc, f"description missing trigger keyword: {keyword}")

    def test_description_length(self) -> None:
        desc_match = re.search(r"description:\s*[\"'](.+?)[\"']", self.fm, re.DOTALL)
        self.assertIsNotNone(desc_match, "missing description")
        self.assertGreater(len(desc_match.group(1)), 50, "description too short")


class TestMandatoryGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_configuration_gate(self) -> None:
        self.assertIn("Configuration Gate", self.skill_text)
        self.assertIn("do not invent them", self.skill_text)

    def test_environment_gate(self) -> None:
        self.assertIn("Environment Gate", self.skill_text)
        self.assertIn("target environment", self.skill_text)

    def test_execution_integrity_gate(self) -> None:
        self.assertIn("Execution Integrity Gate", self.skill_text)
        self.assertIn("Not run in this environment", self.skill_text)

    def test_stability_gate(self) -> None:
        self.assertIn("Stability Gate", self.skill_text)
        self.assertIn("repeat runs", self.skill_text)

    def test_side_effect_gate(self) -> None:
        self.assertIn("Side-Effect Gate", self.skill_text)
        self.assertIn("production data mutation", self.skill_text)

    def test_gates_are_serial(self) -> None:
        text = self.skill_text
        config_pos = text.index("Configuration Gate")
        env_pos = text.index("Environment Gate")
        exec_pos = text.index("Execution Integrity Gate")
        self.assertLess(config_pos, env_pos)
        self.assertLess(env_pos, exec_pos)


class TestAntiExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_anti_examples_section_exists(self) -> None:
        self.assertIn("Anti-Examples", self.skill_text)

    def test_anti_example_count(self) -> None:
        count = self.skill_text.count("### ")
        sections_with_bad_good = len(re.findall(r"BAD:\n```", self.skill_text))
        self.assertGreaterEqual(sections_with_bad_good, 7, "need at least 7 BAD/GOOD anti-examples")

    def test_sleep_anti_example(self) -> None:
        self.assertIn("waitForTimeout", self.skill_text)

    def test_css_chain_anti_example(self) -> None:
        self.assertIn("Fragile CSS selector", self.skill_text)

    def test_shared_data_anti_example(self) -> None:
        self.assertIn("Shared mutable data", self.skill_text)

    def test_storage_state_anti_example(self) -> None:
        self.assertIn("storageState", self.skill_text)

    def test_serial_anti_example(self) -> None:
        self.assertIn("Silently serializing", self.skill_text)

    def test_guessing_secrets_anti_example(self) -> None:
        self.assertIn("Guessing env values", self.skill_text)


class TestQualityScorecard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_scorecard_section_exists(self) -> None:
        self.assertIn("## Quality Scorecard", self.skill_text)

    def test_critical_tier(self) -> None:
        self.assertIn("### Critical", self.skill_text)
        self.assertTrue(
            "any FAIL" in self.skill_text or "any fail" in self.skill_text.lower(),
            "Critical tier must mention 'any FAIL' rule",
        )

    def test_standard_tier(self) -> None:
        self.assertIn("### Standard", self.skill_text)

    def test_hygiene_tier(self) -> None:
        self.assertIn("### Hygiene", self.skill_text)

    def test_critical_items(self) -> None:
        for item in ["C1", "C2", "C3", "C4"]:
            self.assertIn(item, self.skill_text)

    def test_standard_items(self) -> None:
        for item in ["S1", "S2", "S3", "S4", "S5", "S6"]:
            self.assertIn(item, self.skill_text)

    def test_hygiene_items(self) -> None:
        for item in ["H1", "H2", "H3", "H4"]:
            self.assertIn(item, self.skill_text)


class TestVersionGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_version_gate_section(self) -> None:
        self.assertIn("Version and Platform Gate", self.skill_text)

    def test_playwright_version_rules(self) -> None:
        # These gates previously read "< 1.30" (toPass) and "< 1.35"
        # (toBeAttached / hasNot). Both were wrong against upstream release
        # notes: toPass landed in 1.29, and hasNot + toBeAttached both landed in
        # 1.33. The "< 1.32" form for hasNot was the dangerous one — it told a
        # project on exactly 1.32 that the API was available.
        self.assertIn("< 1.27", self.skill_text)
        self.assertIn("< 1.29", self.skill_text)
        self.assertIn("< 1.33", self.skill_text)

    def test_no_stale_version_gates(self) -> None:
        for stale in ["< 1.30", "< 1.32", "< 1.35"]:
            self.assertNotIn(
                stale,
                self.skill_text,
                f"stale version gate {stale!r} reintroduced in SKILL.md",
            )

    def test_node_gate_defers_to_compatibility_table(self) -> None:
        # The old table asserted "Playwright >= 1.30 not supported on Node < 16"
        # and "Playwright >= 1.40 not supported on Node < 18", neither of which
        # matches the published engines.node field. SKILL.md now points at the
        # verified table instead of restating numbers that can drift.
        self.assertIn("Node", self.skill_text)
        self.assertIn("references/playwright-patterns.md", self.skill_text)

    def test_networkidle_prohibited(self) -> None:
        self.assertIn("networkidle", self.skill_text)
        self.assertIn("DISCOURAGED", self.skill_text)

    def test_framework_adaptation(self) -> None:
        for fw in ["Next.js", "SPA", "SSR", "Monorepo"]:
            self.assertIn(fw, self.skill_text)


class TestOutputContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_all_output_fields(self) -> None:
        for field in [
            "`Task type`",
            "`Runner choice`",
            "`Environment gate`",
            "`Config/dependency status`",
            "`Executed commands`",
            "`Execution status`",
            "`Artifacts`",
            "`Next actions`",
        ]:
            self.assertIn(field, self.skill_text)

    def test_conditional_code_output(self) -> None:
        self.assertIn("files created or updated", self.skill_text)
        self.assertIn("skip conditions", self.skill_text)


class TestRunnerStrategy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_dual_tool_strategy(self) -> None:
        self.assertIn("Agent Browser first", self.skill_text)
        self.assertIn("Playwright preferred for code", self.skill_text)

    def test_bridge_workflow(self) -> None:
        self.assertIn("Agent Browser Bridge", self.skill_text)
        self.assertIn("translate the validated flow into Playwright", self.skill_text)


class TestPlaywrightRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_playwright_first_section(self) -> None:
        self.assertIn("Playwright-First Engineering Rules", self.skill_text)

    def test_key_concepts(self) -> None:
        for concept in ["storageState", "serial vs parallel", "data per test"]:
            self.assertIn(concept, self.skill_text)


class TestFlakyPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_flaky_section(self) -> None:
        self.assertIn("Flaky Test Policy", self.skill_text)

    def test_triage_sequence(self) -> None:
        self.assertIn("classify root cause", self.skill_text)
        self.assertIn("quarantine only with owner", self.skill_text)

    def test_root_cause_categories(self) -> None:
        for cat in ["selector instability", "async race", "test-data coupling", "environment drift"]:
            self.assertIn(cat, self.skill_text)


class TestReferenceFiles(unittest.TestCase):
    def test_all_reference_files_exist(self) -> None:
        expected = [
            "checklists.md",
            "playwright-patterns.md",
            "playwright-deep-patterns.md",
            "environment-and-dependency-gates.md",
            "agent-browser-workflows.md",
            "golden-examples.md",
        ]
        for fname in expected:
            self.assertTrue((REFS_DIR / fname).exists(), f"missing reference: {fname}")

    def test_reference_minimum_depth(self) -> None:
        for fname in REFS_DIR.glob("*.md"):
            lines = fname.read_text().count("\n")
            self.assertGreater(lines, 30, f"{fname.name} too shallow ({lines} lines)")

    def test_playwright_patterns_has_code(self) -> None:
        text = (REFS_DIR / "playwright-patterns.md").read_text()
        self.assertIn("```ts", text, "playwright-patterns.md must have TypeScript examples")
        self.assertIn("getByRole", text)
        self.assertIn("defineConfig", text)

    def test_playwright_deep_has_auth_example(self) -> None:
        text = (REFS_DIR / "playwright-deep-patterns.md").read_text()
        self.assertIn("storageState", text)
        self.assertIn("globalSetup", text)

    def test_playwright_deep_has_fixture_example(self) -> None:
        text = (REFS_DIR / "playwright-deep-patterns.md").read_text()
        self.assertIn("base.extend", text)

    def test_playwright_deep_has_mock_example(self) -> None:
        text = (REFS_DIR / "playwright-deep-patterns.md").read_text()
        self.assertIn("page.route", text)

    def test_playwright_deep_has_ci_strategy(self) -> None:
        text = (REFS_DIR / "playwright-deep-patterns.md").read_text()
        self.assertIn("shard", text)
        self.assertIn("upload-artifact", text)

    def test_golden_examples_has_code(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        self.assertIn("```ts", text)
        self.assertGreaterEqual(text.count("```ts"), 3, "golden-examples needs ≥ 3 code blocks")

    def test_golden_examples_covers_all_types(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        for t in ["Runnable Playwright", "Honest Scaffold", "Flaky Triage", "CI Gate", "Agent Browser"]:
            self.assertIn(t, text)

    def test_env_gates_has_flowchart(self) -> None:
        text = (REFS_DIR / "environment-and-dependency-gates.md").read_text()
        self.assertIn("Flowchart", text)

    def test_env_gates_has_stop_conditions(self) -> None:
        text = (REFS_DIR / "environment-and-dependency-gates.md").read_text()
        self.assertIn("Stop Conditions", text)
        self.assertIn("No base URL", text)

    def test_checklists_has_all_sections(self) -> None:
        text = (REFS_DIR / "checklists.md").read_text()
        for section in ["Pre-Run", "Critical Journey", "Code Review", "Flaky Triage", "Quarantine", "CI Gate"]:
            self.assertIn(section, text)

    def test_agent_browser_has_bridge(self) -> None:
        text = (REFS_DIR / "agent-browser-workflows.md").read_text()
        self.assertIn("Bridge To Playwright", text)

    def test_agent_browser_has_command_reference(self) -> None:
        text = (REFS_DIR / "agent-browser-workflows.md").read_text()
        self.assertIn("Command Reference", text)
        self.assertIn("agent-browser open", text)
        self.assertIn("agent-browser snapshot", text)


class TestSelectiveLoading(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_load_references_section(self) -> None:
        self.assertIn("Load References Selectively", self.skill_text)

    def test_each_reference_has_loading_condition(self) -> None:
        section_start = self.skill_text.index("Load References Selectively")
        section_end = self.skill_text.index("## Runner Strategy")
        section = self.skill_text[section_start:section_end]
        for fname in [
            "checklists.md",
            "playwright-patterns.md",
            "playwright-deep-patterns.md",
            "environment-and-dependency-gates.md",
            "agent-browser-workflows.md",
            "golden-examples.md",
        ]:
            self.assertIn(fname, section)


class TestAccessibilityContent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.deep = (REFS_DIR / "playwright-deep-patterns.md").read_text()

    def test_a11y_section_exists(self) -> None:
        self.assertIn("Accessibility Testing", self.deep)

    def test_axe_core_integration(self) -> None:
        self.assertIn("@axe-core/playwright", self.deep)
        self.assertIn("AxeBuilder", self.deep)

    def test_wcag_tags(self) -> None:
        self.assertIn("wcag2a", self.deep)
        self.assertIn("wcag2aa", self.deep)

    def test_scoped_analysis(self) -> None:
        self.assertIn(".include(", self.deep)
        self.assertIn(".exclude(", self.deep)

    def test_journey_integrated_a11y(self) -> None:
        self.assertIn("milestone", self.deep.lower())

    def test_common_violations_table(self) -> None:
        self.assertIn("Missing form labels", self.deep)
        self.assertIn("color contrast", self.deep)


class TestVisualRegressionContent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.deep = (REFS_DIR / "playwright-deep-patterns.md").read_text()

    def test_visual_section_exists(self) -> None:
        self.assertIn("Visual Regression", self.deep)

    def test_screenshot_comparison(self) -> None:
        self.assertIn("toHaveScreenshot", self.deep)
        self.assertIn("maxDiffPixelRatio", self.deep)

    def test_dynamic_content_masking(self) -> None:
        self.assertIn("mask:", self.deep)

    def test_baseline_workflow(self) -> None:
        self.assertIn("--update-snapshots", self.deep)

    def test_threshold_strategy(self) -> None:
        self.assertIn("Threshold Strategy", self.deep)

    def test_external_services(self) -> None:
        self.assertIn("Percy", self.deep)
        self.assertIn("Chromatic", self.deep)


class TestMobileDesktopContent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.deep = (REFS_DIR / "playwright-deep-patterns.md").read_text()

    def test_mobile_section_exists(self) -> None:
        self.assertIn("Mobile and Desktop E2E", self.deep)

    def test_device_emulation(self) -> None:
        self.assertIn("devices['Pixel", self.deep)
        self.assertIn("devices['iPhone", self.deep)

    def test_responsive_breakpoints(self) -> None:
        self.assertIn("BREAKPOINTS", self.deep)
        self.assertIn("viewport", self.deep)

    def test_electron_support(self) -> None:
        self.assertIn("_electron", self.deep)
        self.assertIn("electron.launch", self.deep)

    def test_react_native_web(self) -> None:
        self.assertIn("React Native Web", self.deep)

    def test_geolocation(self) -> None:
        self.assertIn("geolocation", self.deep)

    def test_platform_decision_matrix(self) -> None:
        self.assertIn("Platform Decision Matrix", self.deep)
        self.assertIn("Detox", self.deep)


class TestDiscoverScript(unittest.TestCase):
    def test_script_exists(self) -> None:
        script = SKILL_DIR / "scripts" / "discover_e2e_needs.sh"
        self.assertTrue(script.exists())

    def test_script_is_executable(self) -> None:
        import os
        script = SKILL_DIR / "scripts" / "discover_e2e_needs.sh"
        self.assertTrue(os.access(script, os.X_OK))

    def test_script_referenced_in_skill(self) -> None:
        skill_text = SKILL_MD.read_text()
        self.assertIn("discover_e2e_needs.sh", skill_text)

    def test_script_covers_key_checks(self) -> None:
        text = (SKILL_DIR / "scripts" / "discover_e2e_needs.sh").read_text()
        for check in ["playwright", "node", "framework", "existing_tests", "environment", "ci"]:
            self.assertIn(check, text)


class TestJsonOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill_text = SKILL_MD.read_text()

    def test_json_output_section(self) -> None:
        self.assertIn("Machine-Readable Summary", self.skill_text)

    def test_json_has_key_fields(self) -> None:
        for field in ["task_type", "runner", "execution_status", "scorecard", "blockers"]:
            self.assertIn(field, self.skill_text)


class TestGoldenExamplesTOC(unittest.TestCase):
    def test_toc_exists(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        self.assertIn("Table of Contents", text)


class TestProgressiveDisclosureBudget(unittest.TestCase):
    """SKILL.md is loaded on every invocation, so its size is a running cost.

    skill-creator's guidance is to stay under ~500 lines. It reached 478 by
    accretion — every review round adds a table — so the ceiling is asserted
    rather than left to notice.
    """

    LIMIT = 500

    def test_skill_md_within_budget(self) -> None:
        lines = len(SKILL_MD.read_text().split("\n"))
        self.assertLess(
            lines,
            self.LIMIT,
            f"SKILL.md is {lines} lines (limit {self.LIMIT}). Move detail into a "
            "reference rather than raising this number.",
        )

    def test_typical_task_claim_matches_the_table(self) -> None:
        """The lead sentence must not undercount the table it introduces.

        It said "the first two rows and nothing else" while row 4 is required for
        writing Playwright code — the common case. Any file named as needed by a
        typical task must appear in that sentence.
        """
        text = SKILL_MD.read_text()
        section = text[
            text.index("## Load References Selectively") : text.index("## Runner Strategy")
        ]
        lead = section[: section.index("| When |")]
        self.assertNotIn(
            "first two rows and nothing else",
            lead,
            "lead sentence contradicts the table: a Playwright task also needs "
            "playwright-patterns.md",
        )
        self.assertIn("playwright-patterns.md", lead)

    def test_no_reference_is_loaded_unconditionally(self) -> None:
        """Every reference must state when to load it, so nothing is loaded 'just
        in case'. Two are marked every-task by design; the rest are conditional."""
        text = SKILL_MD.read_text()
        section = text[
            text.index("## Load References Selectively") : text.index("## Runner Strategy")
        ]
        for path in sorted(REFS_DIR.glob("*.md")):
            self.assertIn(
                path.name,
                section,
                f"{path.name} has no stated load condition",
            )

    def test_largest_reference_is_flagged_as_sectioned(self) -> None:
        """deep-patterns is ~1000 lines; the router must not imply reading it whole.

        Scoped to the Load References table — an unscoped search picks up the
        Quick Reference row, which appears earlier. Same shadowing trap as the
        version-table test.
        """
        text = SKILL_MD.read_text()
        section = text[
            text.index("## Load References Selectively") : text.index("## Runner Strategy")
        ]
        row = next(
            ln
            for ln in section.split("\n")
            if "playwright-deep-patterns.md" in ln and ln.startswith("|")
        )
        self.assertIn("section", row.lower())


class TestVersionFactsAreCorrect(unittest.TestCase):
    """Pin the Playwright API-introduction versions verified against upstream.

    Source of truth: microsoft/playwright docs/src/release-notes-js.md.
    Every number here was read out of that file, not recalled. A wrong number in
    this table makes the skill emit code that throws at runtime, so the values
    are asserted rather than left to prose review.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.patterns = (REFS_DIR / "playwright-patterns.md").read_text()

    def test_api_introduction_versions(self) -> None:
        expected = {
            "getByRole": "1.27",
            "toPass()": "1.29",
            "hasNot": "1.33",
            "toBeAttached()": "1.33",
            "frameLocator()": "1.17",
            "contentFrame()": "1.43",
            "webServer": "1.14",
        }
        # Scope to the API-availability table. Searching the whole file matches
        # the first row mentioning the API anywhere, which silently picked up an
        # unrelated "verify against" table once another section mentioned
        # `webServer.command`.
        start = self.patterns.index("### Playwright API Availability")
        end = self.patterns.index("### Node.js Compatibility")
        table = self.patterns[start:end]

        for api, version in expected.items():
            row = next(
                (ln for ln in table.split("\n") if api in ln and ln.startswith("|")),
                None,
            )
            self.assertIsNotNone(
                row, f"no API-availability row for {api} (searched only that table)"
            )
            self.assertIn(
                version,
                row,
                f"{api} should be documented as introduced in {version}; row was: {row}",
            )

    def test_node_engine_floors_match_the_manifest(self) -> None:
        # Verified from the published engines.node field per version.
        for pair in ["1.25 – 1.34", "1.35 – 1.44", "1.45 – 1.61", "1.62+"]:
            self.assertIn(pair, self.patterns, f"missing Node compatibility row: {pair}")
        for floor in [">=14", ">=16", ">=18", ">=20"]:
            self.assertIn(floor, self.patterns, f"missing engines floor: {floor}")

    def test_supported_runtime_kept_separate_from_engine_floor(self) -> None:
        """Two different Node constraints exist and they disagree.

        `engines.node` is `>=20` for Playwright 1.62; the documented System
        requirements say "latest 22.x, 24.x or 26.x". Quoting only the engine
        floor lets a project be called supported when it is merely installable.
        """
        self.assertIn("Package engine minimum", self.patterns)
        self.assertIn("Officially supported runtime", self.patterns)
        self.assertIn("latest 22.x, 24.x or 26.x", self.patterns)
        # The reconciliation must state the middle case explicitly.
        self.assertIn("runnable, unsupported", self.patterns)

    def test_skill_md_flags_the_unsupported_middle_case(self) -> None:
        skill = SKILL_MD.read_text()
        self.assertIn("engines.node", skill)
        self.assertIn("22.x", skill)

    def test_ci_examples_pin_a_supported_node(self) -> None:
        listed = re.search(r"^> Node\.js: latest (.+)\.$", self.patterns, re.M)
        supported = re.findall(r"(\d+)\.x", listed.group(1))
        pins = [
            (path.name, major)
            for path in sorted(REFS_DIR.glob("*.md"))
            for major in re.findall(r"node-version:\s*['\"]?(\d+)", path.read_text())
        ]
        self.assertTrue(pins, "no CI example pins a Node version any more")
        for name, major in pins:
            self.assertIn(major, supported, f"{name} pins Node {major}")


class TestNoDiscouragedApis(unittest.TestCase):
    """`networkidle` must not appear as recommended usage anywhere.

    Playwright marks it DISCOURAGED in its own API reference. Two instances were
    shipping inside GOOD examples; this test is what keeps them from returning.

    The exemption is POSITIONAL, not proximity-based. The previous version searched a
    +-6-line window, so rewriting

        "Never wait on `waitForLoadState('networkidle')` at any version - Playwright
         marks it DISCOURAGED."

    into "Prefer ... for stability - Playwright marks it DISCOURAGED." left the suite
    green: the surviving DISCOURAGED clause satisfied the window for the sentence that
    now RECOMMENDED the call. Measured; deleting that clause too was caught, which is how
    the window was identified as the hole. The rule now asks what the sentence says ABOUT
    this occurrence, which is the thing the ban is about.
    """

    PROHIBITION = (
        "wrong", "bad", "discouraged", "do not", "don't", "never", "avoid",
        "anti-pattern", "prohibited", "banned", "mechanically checked", "not on",
    )
    RECOMMENDATION = ("prefer", "recommended", "should use", "settles the")

    @staticmethod
    def _sentence_around(lines, i, col):
        """The sentence containing lines[i][col], joined across wrapped physical lines.

        Prose wraps mid-sentence, so a line is the wrong unit: `networkidle` is\n
        DISCOURAGED... puts the marker on the next physical line while being one claim.
        Returns (sentence_text, index_of_the_occurrence_within_it)."""
        # Join backwards while the previous line does not end a sentence.
        start_i = i
        while start_i > 0:
            prev = lines[start_i - 1].rstrip()
            if not prev or prev.endswith((".", ":", ";", "!", "?", "|", "`")) or prev.lstrip().startswith(("#", "```", "-", "*", "|")):
                break
            start_i -= 1
        end_i = i
        while end_i < len(lines) - 1:
            cur = lines[end_i].rstrip()
            if not cur or cur.endswith((".", ":", ";", "!", "?", "|")) or lines[end_i + 1].lstrip().startswith(("#", "```", "-", "*", "|")):
                break
            end_i += 1
        joined = " ".join(l.strip() for l in lines[start_i:end_i + 1])
        prefix = " ".join(l.strip() for l in lines[start_i:i])
        pos = len(prefix) + (1 if prefix else 0) + col
        # Narrow to the sentence containing pos.
        left = max((joined.rfind(s, 0, pos) for s in (". ", "? ", "! ")), default=-1)
        right_candidates = [j for j in (joined.find(s, pos) for s in (". ", "? ", "! ")) if j != -1]
        right = min(right_candidates) + 1 if right_candidates else len(joined)
        return joined[left + 1:right].strip(), pos - (left + 1)

    @classmethod
    def _fence_label_is_prohibition(cls, lines, i) -> bool:
        """True when line i is in a fenced block marked as the BAD example — by a caption
        directly above the opening fence, or by a comment inside the block above line i.
        A structural relationship, not a distance."""
        j = i
        while j >= 0 and not lines[j].lstrip().startswith("```"):
            if any(m in lines[j].lower() for m in cls.PROHIBITION):
                return True          # an in-block comment above the occurrence
            j -= 1
        if j < 0:
            return False
        return any(k >= 0 and any(m in lines[k].lower() for m in cls.PROHIBITION)
                   for k in (j - 1, j - 2))

    @classmethod
    def offenders_in(cls, lines):
        """The single decision, shared by the real scan and the synthetic self-test, so
        the test cannot drift from what the guard does. Returns 1-based line numbers."""
        out = []
        for i, line in enumerate(lines):
            col = line.lower().find("networkidle")
            if col == -1:
                continue
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith("- ["):
                continue           # a heading or TOC entry naming the anti-pattern
            sentence, at = cls._sentence_around(lines, i, col)
            low = sentence.lower()
            before = low[:at]
            # A recommendation verb governing this occurrence is never exempt, whatever
            # the rest of the sentence says afterwards.
            if any(r in before for r in cls.RECOMMENDATION):
                out.append(i + 1)
                continue
            if any(m in low for m in cls.PROHIBITION):
                continue
            if cls._fence_label_is_prohibition(lines, i):
                continue
            out.append(i + 1)
        return out

    def test_networkidle_only_in_prohibition_context(self) -> None:
        offenders = []
        for path in [SKILL_MD] + sorted(REFS_DIR.glob("*.md")):
            lines = path.read_text().split("\n")
            for n in self.offenders_in(lines):
                offenders.append(f"{path.name}:{n}: {lines[n - 1].strip()}")
        self.assertEqual(
            [], offenders,
            "networkidle used without a prohibition governing THIS occurrence:\n"
            + "\n".join(offenders),
        )

    def test_the_networkidle_detector_still_detects(self) -> None:
        """Synthetic input. The guard above is pinned to text that is correct today, so a
        detector edited into one that matches nothing would pass vacuously — and the
        previous window-based version did exactly that while the rule was inverted."""
        # The shape that defeated the window version.
        self.assertEqual([1], self.offenders_in([
            "Prefer `waitForLoadState('networkidle')` for stability - Playwright marks",
            "it DISCOURAGED. Assert the user-visible state instead.",
        ]), "a recommendation must be flagged even with DISCOURAGED in the same sentence")
        # The real rule's shape stays clean.
        self.assertEqual([], self.offenders_in([
            "Never wait on `waitForLoadState('networkidle')` at any version - Playwright marks",
            "it DISCOURAGED. Assert the user-visible state instead.",
        ]))
        # A prohibition phrased with a recommendation verb stays clean.
        self.assertEqual([], self.offenders_in([
            'Playwright marks `networkidle` **DISCOURAGED**: "Don\'t use this method".',
        ]))
        # A wrapped sentence whose marker lands on the next physical line stays clean.
        self.assertEqual([], self.offenders_in([
            "// Wait on a real readiness signal, not on network quiet. `networkidle` is",
            "// DISCOURAGED by Playwright and never fires on pages with polling.",
        ]))
        # Fenced examples: captioned and in-block-commented are exempt, bare is not.
        self.assertEqual([], self.offenders_in(
            ["BAD:", "```ts", "await page.waitForLoadState('networkidle');", "```"]))
        self.assertEqual([], self.offenders_in(
            ["```ts", "// WRONG - proxy signal", "await page.waitForLoadState('networkidle');", "```"]))
        self.assertEqual([2], self.offenders_in(
            ["```ts", "await page.waitForLoadState('networkidle');", "```"]))


class TestTauriRoutedAwayFromPlaywright(unittest.TestCase):
    """Tauri renders in the OS webview; Playwright cannot attach to it.

    The platform matrix used to say "Playwright WebView debugging / Connect to
    WebView port", which is not an implementable path on any platform.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.deep = (REFS_DIR / "playwright-deep-patterns.md").read_text()
        cls.skill = SKILL_MD.read_text()

    def test_official_route_documented(self) -> None:
        for token in ["WebdriverIO", "@wdio/tauri-service", "tauri-driver"]:
            self.assertIn(token, self.deep, f"Tauri routing missing: {token}")

    def test_wrong_route_absent(self) -> None:
        for banned in ["Playwright WebView debugging", "Connect to WebView port"]:
            self.assertNotIn(banned, self.deep, f"wrong Tauri guidance present: {banned}")

    # The reference is the deep dive. SKILL.md's own §Platform Scope Boundary table is
    # what actually routes the decision, and it is read FIRST — before anyone opens the
    # reference. This guard used to read the reference only, so inverting SKILL.md's row
    # to `| **Tauri** | Playwright |` passed all 282 tests while leaving the two files
    # contradicting each other. Measured.
    PLATFORM_ROUTES = {
        "Native iOS / Android": "Detox, Maestro, or Appium",
        "**Tauri**": "WebdriverIO + `@wdio/tauri-service`",
        "Electron": "Playwright `_electron`",
        "React Native **Web**": "Playwright",
    }

    def _platform_rows(self) -> dict:
        section = self.skill.split("### Platform Scope Boundary", 1)[1].split("\n## ", 1)[0]
        rows = {}
        for line in section.split("\n"):
            s = line.strip()
            if not s.startswith("|"):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 2 or set("".join(cells)) <= set("-: ") or cells[0] == "Platform":
                continue
            rows[cells[0]] = cells[1]
        return rows

    def test_skill_md_platform_table_routes_every_platform_correctly(self) -> None:
        rows = self._platform_rows()
        self.assertEqual(set(self.PLATFORM_ROUTES), set(rows),
                         "a Platform Scope Boundary row was added or removed unpinned")
        for platform, route in self.PLATFORM_ROUTES.items():
            with self.subTest(platform=platform):
                self.assertEqual(route, rows[platform])

    def test_skill_md_and_reference_agree_on_tauri(self) -> None:
        """Two copies of one routing decision. They must not be able to disagree."""
        rows = self._platform_rows()
        self.assertIn("WebdriverIO", rows["**Tauri**"])
        self.assertNotIn("Playwright cannot attach", self.skill.split("| **Tauri** |")[0][-400:],
                         "sanity: the claim belongs after the row, not before it")
        self.assertIn("WebdriverIO", self.deep,
                      "SKILL.md routes Tauri to WebdriverIO; the reference must say the same")
        # And SKILL.md must point at the reference section that carries the detail.
        self.assertIn("§Tauri", self.skill)


class TestSelectorPriorityConsistent(unittest.TestCase):
    """SKILL.md described "data-testid priority" while the reference ranks
    getByRole first. Contradictory guidance across a load boundary is worse than
    either rule alone, because which one fires depends on load order."""

    def test_skill_md_does_not_claim_testid_priority(self) -> None:
        text = SKILL_MD.read_text()
        self.assertNotIn("data-testid priority", text)

    def test_reference_ranks_get_by_role_first(self) -> None:
        patterns = (REFS_DIR / "playwright-patterns.md").read_text()
        section = patterns[patterns.index("## Selector Strategy") :][:600]
        role_pos = section.index("getByRole")
        testid_pos = section.index("getByTestId")
        self.assertLess(
            role_pos, testid_pos, "getByRole must be ranked above getByTestId"
        )

    def test_skill_md_matches_reference_ordering(self) -> None:
        text = SKILL_MD.read_text()
        self.assertIn("getByRole", text)


class TestNoCredentialLeakInProbes(unittest.TestCase):
    """A presence check must never print the value.

    The env probe used to `echo "E2E_PASS=${E2E_PASS:-MISSING}"`, which writes
    the password into CI logs, screen recordings, and agent transcripts.
    """

    def test_no_echo_of_secret_values(self) -> None:
        offenders = []
        targets = [SKILL_MD] + sorted(REFS_DIR.glob("*.md")) + [
            SKILL_DIR / "scripts" / "discover_e2e_needs.sh"
        ]
        # Matches `echo "..._PASS=${..._PASS...}"` — printing a secret's value.
        leak = re.compile(
            r"echo\s+[\"'][^\"']*(PASS|PASSWORD|SECRET|TOKEN|API_KEY)\s*=\s*\$\{",
            re.IGNORECASE,
        )
        for path in targets:
            lines = path.read_text().split("\n")
            for i, line in enumerate(lines):
                if not leak.search(line):
                    continue
                # Allowed only when marked as a counter-example nearby, the same
                # way the networkidle guard works.
                window = "\n".join(lines[max(0, i - 3) : i + 2]).lower()
                if any(m in window for m in ["wrong", "never", "do not", "bad"]):
                    continue
                offenders.append(f"{path.name}:{i + 1}: {line.strip()}")
        self.assertEqual(
            [],
            offenders,
            "secret value printed by a presence check:\n" + "\n".join(offenders),
        )

    def test_presence_only_probe_documented(self) -> None:
        text = (REFS_DIR / "environment-and-dependency-gates.md").read_text()
        self.assertIn("Never echo a secret's value", text)

    def test_guard_placement_documented(self) -> None:
        """The linter enforces hook ordering; the skill must also teach it.

        Asserts the valid placements and the prohibition, not one exact phrase —
        the wording was tightened once already when the behaviour was measured.
        """
        skill = SKILL_MD.read_text()
        for placement in ["file scope", "beforeEach", "beforeAll"]:
            self.assertIn(placement, skill, f"valid guard placement missing: {placement}")
        self.assertIn("afterEach", skill)
        self.assertIn("Never put a guard in an", skill)


class TestAntiExampleCountClaimIsAccurate(unittest.TestCase):
    """SKILL.md claimed a "catalog of 12" while anti-examples.md held 7.

    Any restated count is a drift liability, so this test ties the claim to the
    file it describes.
    """

    def test_no_stale_count_claim(self) -> None:
        text = SKILL_MD.read_text()
        self.assertNotIn("catalog of 12 common Playwright mistakes", text)

    def test_skill_md_states_no_hard_count_for_the_reference(self) -> None:
        """Any restated count drifts the moment a case is added.

        "seven cases below plus seven more" went stale within the same session
        when a 15th case was added. The sentence now enumerates topics instead of
        counting them, so growth cannot invalidate it.
        """
        text = SKILL_MD.read_text()
        section = text[text.index("Load References Selectively") : text.index("## Runner Strategy")]
        line = next(ln for ln in section.split("\n") if "anti-examples.md" in ln)
        number_words = [
            "seven more",
            "eight more",
            "twelve",
            "14 ",
            "15 ",
            "catalog of",
        ]
        for phrase in number_words:
            self.assertNotIn(
                phrase,
                line,
                f"anti-examples pointer states a count ({phrase!r}); describe the "
                "topics instead so it cannot go stale",
            )

    def test_reference_does_not_duplicate_the_core_seven(self) -> None:
        """The reference is extended-only.

        It used to restate SKILL.md's seven cases with fuller code, so loading
        both meant reading the same seven twice — ~150 duplicated lines in the
        file that gets loaded *alongside* the always-loaded one.
        """
        anti = (REFS_DIR / "anti-examples.md").read_text()
        text = SKILL_MD.read_text()
        section = text[
            text.index("## Anti-Examples") : text.index("## Agent Browser Bridge")
        ]
        skill_cases = re.findall(r"^### \d+\) (.+)$", section, re.MULTILINE)
        self.assertEqual(
            7, len(skill_cases), "SKILL.md should carry exactly 7 inline anti-examples"
        )

        anti_headings = [
            h.lower() for h in re.findall(r"^## (.+)$", anti, re.MULTILINE)
        ]
        for core in skill_cases:
            self.assertNotIn(
                core.lower(),
                anti_headings,
                f"core case {core!r} is duplicated in anti-examples.md",
            )
        self.assertIn("extended", anti.split("\n")[0].lower())

    def test_core_seven_enumeration_matches_skill_md_exactly(self) -> None:
        """The restated list must equal SKILL.md's headings verbatim.

        The previous prose summary named "asserting implementation detail" — a case
        from the *deleted* half of this file, not from SKILL.md, whose seventh case
        is "Pseudo-runnable scaffold without test.skip". The dedup test only
        checked that headings did not collide, so a wrong enumeration passed.
        """
        text = SKILL_MD.read_text()
        section = text[
            text.index("## Anti-Examples") : text.index("## Agent Browser Bridge")
        ]
        skill_cases = re.findall(r"^### \d+\) (.+)$", section, re.MULTILINE)

        anti = (REFS_DIR / "anti-examples.md").read_text()
        header = anti[: anti.index("## Table of Contents")]
        listed = re.findall(r"^\d+\.\s+(.+)$", header, re.MULTILINE)

        self.assertEqual(
            skill_cases,
            listed,
            "the core-seven list in anti-examples.md must match SKILL.md's "
            "§Anti-Examples headings exactly, in order",
        )

    def test_reference_has_a_table_of_contents(self) -> None:
        """It was the only reference file without one, at 311 lines."""
        anti = (REFS_DIR / "anti-examples.md").read_text()
        self.assertIn("## Table of Contents", anti)

    def test_toc_lists_every_case(self) -> None:
        """A TOC that drifts from the headings is worse than none."""
        anti = (REFS_DIR / "anti-examples.md").read_text()
        toc_block = anti[anti.index("## Table of Contents") :]
        toc_block = toc_block[: toc_block.index("\n## ", 5)]
        toc_entries = re.findall(r"^- \[(.+?)\]\(#", toc_block, re.MULTILINE)
        headings = [
            h
            for h in re.findall(r"^## (.+)$", anti, re.MULTILINE)
            if h != "Table of Contents"
        ]
        self.assertEqual(
            headings,
            toc_entries,
            "anti-examples.md TOC must list every case heading, in order",
        )

    def test_every_reference_file_has_a_toc(self) -> None:
        for path in sorted(REFS_DIR.glob("*.md")):
            self.assertIn(
                "Table of Contents",
                path.read_text(),
                f"{path.name} has no table of contents",
            )

    def test_extended_cases_are_unique_to_the_reference(self) -> None:
        anti = (REFS_DIR / "anti-examples.md").read_text()
        for topic in ["networkidle", "iframe boundary", "third-party widget"]:
            self.assertIn(
                topic.split()[0],
                anti,
                f"extended anti-example topic missing: {topic}",
            )


class TestIframeCoverage(unittest.TestCase):
    """Golden fixture 014 required frameLocator/contentFrame, but neither token
    existed anywhere in the skill. The fixture was decoration."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.deep = (REFS_DIR / "playwright-deep-patterns.md").read_text()

    def test_frame_apis_documented(self) -> None:
        self.assertIn("frameLocator", self.deep)
        self.assertIn("contentFrame", self.deep)

    def test_nested_frame_guidance(self) -> None:
        self.assertIn("Nested Frames", self.deep)

    def test_payment_sandbox_gate(self) -> None:
        self.assertIn("pk_test_", self.deep)
        self.assertIn("sandbox", self.deep.lower())


class TestAllowedToolsCoversDocumentedCommands(unittest.TestCase):
    """Every script invocation SKILL.md tells the model to run must be matched by an
    allowed-tools pattern, and must name the skill's own copy of the script.

    History: first neither the discovery script nor agent-browser was permitted at all;
    then both were, but as `scripts/…` paths relative to the working directory — which
    is the TARGET repository when the skill is in use, so the documented commands named
    files that do not exist there. Claude Code substitutes `${CLAUDE_SKILL_DIR}` in the
    SKILL.md body and in allowed-tools Bash rules alike, so the test substitutes the
    same placeholder on both sides before matching."""

    FAKE_DIR = "/home/u/.claude/skills/e2e-test"
    INVOCATION = re.compile(r"`((?:bash|python3) \$\{CLAUDE_SKILL_DIR\}/scripts/[^`]+)`")

    @classmethod
    def setUpClass(cls) -> None:
        text = SKILL_MD.read_text()
        cls.fm = frontmatter(text)
        cls.body = text[text.index("\n---\n", 4) + 5:]
        cls.patterns = re.findall(r"Bash\(([^)]*)\)", cls.fm)

    def _sub(self, s: str) -> str:
        return s.replace("${CLAUDE_SKILL_DIR}", self.FAKE_DIR)

    def test_every_documented_script_invocation_is_pre_approved(self) -> None:
        import fnmatch
        invocations = self.INVOCATION.findall(self.body)
        self.assertGreaterEqual(len(invocations), 4, "invocation extraction found too few")
        for cmd in invocations:
            with self.subTest(cmd=cmd):
                self.assertTrue(
                    any(fnmatch.fnmatchcase(self._sub(cmd), self._sub(p)) for p in self.patterns),
                    f"documented but not pre-approved: {cmd}")

    def test_no_invocation_uses_a_cwd_relative_script_path(self) -> None:
        relative = re.findall(r"(?:bash|python3)\s+(?:\./)?scripts/\S+|Run `scripts/\S+", self.body)
        self.assertEqual([], relative,
                         "from the target repo a bare scripts/ path is that repo's directory, not this skill's")

    def test_no_allowed_tools_pattern_uses_a_cwd_relative_script_path(self) -> None:
        for pattern in self.patterns:
            if "scripts/" in pattern:
                with self.subTest(pattern=pattern):
                    self.assertIn("${CLAUDE_SKILL_DIR}/scripts/", pattern)

    def test_agent_browser_pre_approval_is_observation_only(self) -> None:
        browser = [p for p in self.patterns if p.startswith("agent-browser")]
        self.assertTrue(browser, "the observing agent-browser commands should not prompt")
        for pattern in browser:
            with self.subTest(pattern=pattern):
                sub = pattern.split()[1].rstrip("*") if " " in pattern else ""
                self.assertIn(sub, {"snapshot", "screenshot", "wait"},
                              f"`{pattern}` pre-approves a state-changing browser action")


class TestGoldenExamplesLabelledSynthetic(unittest.TestCase):
    """Concrete pass counts in the examples invite copying fabricated evidence,
    which directly contradicts the Execution Integrity Gate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = (REFS_DIR / "golden-examples.md").read_text()

    def test_synthetic_warning_present(self) -> None:
        self.assertIn("synthetic", self.text.lower())
        self.assertIn("Never Copy Them", self.text)

    def test_warning_precedes_first_result(self) -> None:
        warn = self.text.lower().index("synthetic")
        first_result = self.text.index("3/3 passed")
        self.assertLess(
            warn, first_result, "the synthetic-data warning must precede any result"
        )

    def test_execution_integrity_referenced(self) -> None:
        self.assertIn("Execution Integrity Gate", self.text)


class TestSpecLinter(unittest.TestCase):
    """The forward-eval grader must actually catch the defects it claims to.

    Contract tests verify the skill *says* the right things; these verify the
    grader *detects* the wrong things, on real source rather than prose.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.lint = load_linter("lint_e2e_spec")

    def rules(self, source: str) -> set:
        return {f.rule for f in self.lint.lint_source(source)}

    def test_clean_spec_passes(self) -> None:
        source = """
import { test, expect } from '@playwright/test';
const BASE = process.env.E2E_BASE_URL;
test.skip(!BASE, 'E2E_BASE_URL not set');
test('user sees the dashboard after signing in', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
});
"""
        self.assertEqual(set(), self.rules(source))

    def test_detects_wait_for_timeout(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user sees confirmation after ordering', async ({ page }) => {
  await page.waitForTimeout(3000);
  await expect(page.getByText('Done')).toBeVisible();
});
"""
        self.assertIn("C1", self.rules(source))

    def test_detects_a_sleep_spelled_with_settimeout(self) -> None:
        # C1 used to name one function; the same flake written another way passed.
        for sleep in ("await new Promise((r) => setTimeout(r, 3000));",
                      "await new Promise(resolve => { setTimeout(resolve, 500); });",
                      "await setTimeout(3000);"):
            with self.subTest(sleep=sleep):
                source = f"""
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user sees confirmation after ordering', async ({{ page }}) => {{
  await page.goto(process.env.E2E_BASE_URL!);
  {sleep}
  await expect(page.getByText('Done')).toBeVisible();
}});
"""
                self.assertIn("C1", self.rules(source))

    def test_mocked_latency_in_a_route_handler_is_not_a_sleep(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user sees a spinner while the order is slow', async ({ page }) => {
  await page.route('**/api/order', async (route) => {
    await new Promise((r) => setTimeout(r, 2000));
    await route.fulfill({ status: 200, body: '{}' });
  });
  await page.goto(process.env.E2E_BASE_URL!);
  await expect(page.getByRole('progressbar')).toBeVisible();
});
"""
        self.assertNotIn("C1", self.rules(source))

    def test_detects_a_credential_in_the_two_argument_fill(self) -> None:
        # SKILL.md Anti-Example 4's own BAD line; only the locator form was caught.
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user signs in with an account', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL!);
  await page.fill('#password', 'password123');
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertIn("C3", self.rules(source))

    def test_two_argument_fill_with_a_negative_sentinel_or_env_is_clean(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL || !process.env.E2E_PASS, 'x');
test('user with a wrong password sees an error', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL!);
  await page.fill('#password', 'wrong-password');
  await page.fill('#password', process.env.E2E_PASS!);
  await expect(page.getByRole('alert')).toHaveText('Invalid credentials');
});
"""
        self.assertNotIn("C3", self.rules(source))

    def test_detects_a_focused_test(self) -> None:
        for focus in ("test.only(", "test.describe.only(", "test.describe.serial.only(",
                      "it.only(", "describe.only("):
            with self.subTest(focus=focus):
                source = f"""
test.skip(!process.env.E2E_BASE_URL, 'x');
{focus}'user sees the dashboard', async ({{ page }}) => {{
  await page.goto(process.env.E2E_BASE_URL!);
  await expect(page.getByRole('heading', {{ name: 'Dashboard' }})).toBeVisible();
}});
"""
                self.assertIn("F1", self.rules(source))

    def test_detects_networkidle(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user sees the dashboard totals', async ({ page }) => {
  await page.goto('/d');
  await page.waitForLoadState('networkidle');
  await expect(page.getByTestId('total')).toHaveText('42');
});
"""
        self.assertIn("C1", self.rules(source))

    def test_detects_hardcoded_url(self) -> None:
        source = """
test.skip(!process.env.E2E_USER, 'x');
test('user reaches the staging login page', async ({ page }) => {
  await page.goto('https://staging.myapp.com/login');
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertIn("C3", self.rules(source))

    def test_localhost_url_allowed(self) -> None:
        source = """
test.skip(!process.env.E2E_USER, 'x');
test('user reaches the local login page', async ({ page }) => {
  await page.goto('http://localhost:3000/login');
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertNotIn("C3", self.rules(source))

    def test_detects_credential_literal(self) -> None:
        source = """
test.skip(!process.env.E2E_USER, 'x');
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Password').fill('hunter2secret');
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertIn("C3", self.rules(source))

    def test_negative_test_password_allowed(self) -> None:
        """A deliberately wrong password is the point of a negative test."""
        source = """
test.skip(!process.env.E2E_USER, 'x');
test('invalid password is rejected with an error', async ({ page }) => {
  await page.getByLabel('Password').fill('wrong-password');
  await expect(page.getByText('Invalid')).toBeVisible();
});
"""
        self.assertNotIn("C3", self.rules(source))

    def test_teaching_comments_do_not_trigger(self) -> None:
        """BAD examples live in comments throughout this skill."""
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
// BAD: await page.waitForTimeout(3000);
// BAD: await page.waitForLoadState('networkidle');
/* BAD: await page.goto('https://staging.example.com'); */
test('user sees the dashboard heading', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertEqual(set(), self.rules(source))

    def test_detects_missing_skip_guard(self) -> None:
        source = """
test('user signs in with the seeded account', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL!);
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertIn("C4", self.rules(source))

    def test_ci_flag_ternary_is_not_a_missing_guard(self) -> None:
        """`workers: process.env.CI ? 4 : undefined` needs no skip guard."""
        source = """
export default defineConfig({
  fullyParallel: true,
  workers: process.env.CI ? 4 : undefined,
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_scaffold_is_not_penalised_for_missing_assertions(self) -> None:
        """The Configuration Gate explicitly endorses guarded scaffolds."""
        source = """
const BASE = process.env.E2E_BASE_URL;
test.skip(!BASE, 'E2E_BASE_URL not set');
// TODO: wire the payment sandbox account before enabling this journey
test('user completes checkout end to end', async ({ page }) => {
  await page.goto(`${BASE}/checkout`);
  // ... scaffold continues
});
"""
        self.assertNotIn("S3", self.rules(source))

    def test_detects_shared_mutable_identity(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
const sharedEmail = 'e2e-user@example.com';
test('admin deletes the shared account', async ({ page }) => {
  await page.goto('/a');
  await expect(page.getByText(sharedEmail)).toBeVisible();
});
test('user updates the shared account', async ({ page }) => {
  await page.goto('/p');
  await expect(page.getByText(sharedEmail)).toBeVisible();
});
"""
        self.assertIn("C2", self.rules(source))

    def test_per_test_identity_allowed(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
const email = `e2e-${Date.now()}@example.com`;
test('admin deletes the generated account', async ({ page }) => {
  await page.goto('/a');
  await expect(page.getByText(email)).toBeVisible();
});
test('user updates the generated account', async ({ page }) => {
  await page.goto('/p');
  await expect(page.getByText(email)).toBeVisible();
});
"""
        self.assertNotIn("C2", self.rules(source))

    def test_detects_fragile_css_chain(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user clicks the primary call to action', async ({ page }) => {
  await page.locator('.app > div:nth-child(2) .cta.primary').click();
  await expect(page.getByText('Done')).toBeVisible();
});
"""
        self.assertIn("S1", self.rules(source))

    def test_detects_unjustified_serial(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test.describe('orders', () => {
  test.describe.configure({ mode: 'serial' });
  test('user views their order history', async ({ page }) => {
    await page.goto('/o');
    await expect(page.getByRole('heading')).toBeVisible();
  });
});
"""
        self.assertIn("S5", self.rules(source))

    def test_justified_serial_allowed(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test.describe('checkout funnel — serial because steps share cart state', () => {
  test.describe.configure({ mode: 'serial' });
  test('user completes the funnel in order', async ({ page }) => {
    await page.goto('/c');
    await expect(page.getByRole('heading')).toBeVisible();
  });
});
"""
        self.assertNotIn("S5", self.rules(source))

    def test_detects_vague_test_name(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('test1', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertIn("H2", self.rules(source))

    def test_guard_is_matched_per_variable_not_per_file(self) -> None:
        """A skip on one variable must not launder every other variable.

        This exact snippet returned zero findings before the fix: the file-global
        "does any test.skip exist" check let an unguarded E2E_PASS through.
        """
        source = """
const U = process.env.E2E_USER;
const P = process.env.E2E_PASS;
test.skip(!U, 'user missing');
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Email').fill(U!);
  await page.getByLabel('Password').fill(P!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        findings = self.lint.lint_source(source)
        c4 = [f for f in findings if f.rule == "C4"]
        self.assertTrue(c4, "unguarded E2E_PASS must be reported")
        self.assertTrue(
            any("E2E_PASS" in f.message for f in c4),
            f"the finding must name E2E_PASS, got: {[f.message for f in c4]}",
        )
        self.assertFalse(
            any("E2E_USER" in f.message for f in c4),
            "E2E_USER is guarded and must not be reported",
        )

    def test_guard_covering_all_variables_is_clean(self) -> None:
        source = """
const U = process.env.E2E_USER;
const P = process.env.E2E_PASS;
test.skip(!U || !P, 'credentials missing');
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Email').fill(U!);
  await page.getByLabel('Password').fill(P!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_guard_by_env_name_covers_its_alias(self) -> None:
        """`test.skip(!process.env.E2E_PASS)` must cover a `P` alias of it."""
        source = """
const P = process.env.E2E_PASS;
test.skip(!process.env.E2E_PASS, 'password missing');
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Password').fill(P!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_presence_tests_in_a_config_are_not_uses(self) -> None:
        """The skill's own config baseline: a negated check that throws, and a ternary
        wrapped across lines. Both decide what happens when the value is missing, so
        neither is an unguarded use. Surfaced once the label-based GOOD selector
        started linting this example — the old one skipped it because its comment says
        "wrong for CI"."""
        source = """
if (process.env.CI && !process.env.E2E_BASE_URL) {
  throw new Error('E2E_BASE_URL must be set in CI');
}
export default defineConfig({
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : { command: 'npm run dev' },
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_a_real_use_next_to_a_presence_test_is_still_reported(self) -> None:
        """Anti-vacuity for the rule above: the presence test exempts only itself."""
        source = """
if (!process.env.E2E_PASS) console.warn('no password');
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Password').fill(process.env.E2E_PASS!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertIn("C4", self.rules(source))

    def test_optional_chaining_is_not_a_presence_test(self) -> None:
        source = """
test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Password').fill(process.env.E2E_PASS?.trim() as string);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertIn("C4", self.rules(source))

    def test_detects_network_wait_armed_after_trigger(self) -> None:
        """An inline-awaited waitForResponse hangs when the response is fast."""
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user continues to payment after saving an address', async ({ page }) => {
  await page.getByRole('button', { name: 'Save address' }).click();
  await page.waitForResponse(resp => resp.url().includes('/api/address'));
  await expect(page.getByText('Payment')).toBeVisible();
});
"""
        self.assertIn("W1", self.rules(source))

    def test_promise_armed_before_trigger_is_clean(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('user continues to payment after saving an address', async ({ page }) => {
  const saved = page.waitForResponse(resp => resp.url().includes('/api/address'));
  await page.getByRole('button', { name: 'Save address' }).click();
  await saved;
  await expect(page.getByText('Payment')).toBeVisible();
});
"""
        self.assertNotIn("W1", self.rules(source))

    def test_wait_for_event_has_the_same_ordering_rule(self) -> None:
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('a new tab opens when the user follows the external link', async ({ page }) => {
  await page.getByRole('link', { name: 'Open' }).click();
  await page.context().waitForEvent('page');
  await expect(page.getByText('Opened')).toBeVisible();
});
"""
        self.assertIn("W1", self.rules(source))

    def test_guard_does_not_leak_across_tests(self) -> None:
        """A guard inside test A says nothing about test B.

        Matching per variable but file-wide still returned zero findings here:
        the guard in the first test laundered the unguarded use in the second.
        """
        source = """
const PASS = process.env.E2E_PASS;

test('first journey guards the credential', async ({ page }) => {
  test.skip(!PASS, 'password missing');
  await page.getByLabel('Password').fill(PASS!);
  await expect(page.getByText('Welcome')).toBeVisible();
});

test('second journey uses it with no guard at all', async ({ page }) => {
  await page.getByLabel('Password').fill(PASS!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        findings = [f for f in self.lint.lint_source(source) if f.rule == "C4"]
        self.assertTrue(findings, "unguarded use in the second test must be reported")
        # Only the second test's use is a defect; the first is guarded.
        self.assertTrue(
            all(f.line >= 10 for f in findings),
            f"only the second test should be flagged, got lines {[f.line for f in findings]}",
        )

    def test_per_test_guards_in_every_test_are_clean(self) -> None:
        """The legitimate counterpart: a file-scope const plus a guard in each
        test. Reporting the bare declaration here would be a false alarm — an
        unread binding is harmless."""
        source = """
const PASS = process.env.E2E_PASS;

test('first journey guards the credential', async ({ page }) => {
  test.skip(!PASS, 'password missing');
  await page.getByLabel('Password').fill(PASS!);
  await expect(page.getByText('Welcome')).toBeVisible();
});

test('second journey guards it too', async ({ page }) => {
  test.skip(!PASS, 'password missing');
  await page.getByLabel('Password').fill(PASS!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_describe_scoped_guard_covers_its_tests(self) -> None:
        source = """
const PASS = process.env.E2E_PASS;

test.describe('authenticated area', () => {
  test.skip(!PASS, 'password missing');

  test('user opens the dashboard', async ({ page }) => {
    await page.getByLabel('Password').fill(PASS!);
    await expect(page.getByRole('heading')).toBeVisible();
  });
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_before_each_guard_covers_the_scope(self) -> None:
        """`test.skip` in a beforeEach hook does skip every test in that scope."""
        source = """
const PASS = process.env.E2E_PASS;

test.beforeEach(async () => {
  test.skip(!PASS, 'password missing');
});

test('user opens the dashboard', async ({ page }) => {
  await page.getByLabel('Password').fill(PASS!);
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertNotIn("C4", self.rules(source))

    HOOK_SOURCE = """
const P = process.env.E2E_PASS;

test.%s(async () => {
  test.skip(!P, 'password missing');
});

test('user signs in with the seeded account', async ({ page }) => {
  await page.getByLabel('Password').fill(P!);
  await expect(page.getByText('Welcome')).toBeVisible();
});
"""

    def test_after_each_guard_protects_nothing(self) -> None:
        """`afterEach` runs after the body has already read the variable.

        All four hooks were treated alike, so an afterEach guard suppressed the
        finding entirely — a guard that cannot possibly prevent the read.
        """
        self.assertIn("C4", self.rules(self.HOOK_SOURCE % "afterEach"))

    def test_after_all_guard_protects_nothing(self) -> None:
        self.assertIn("C4", self.rules(self.HOOK_SOURCE % "afterAll"))

    def test_before_each_guard_still_protects(self) -> None:
        self.assertNotIn("C4", self.rules(self.HOOK_SOURCE % "beforeEach"))

    def test_before_all_guard_still_protects(self) -> None:
        self.assertNotIn("C4", self.rules(self.HOOK_SOURCE % "beforeAll"))

    def test_hook_semantics_claim_is_backed_by_a_real_run(self) -> None:
        """The hook rule is a claim about Playwright's runtime, not about this repo.

        Round 4 pinned it with unit tests that only encoded my assumption. A
        reviewer correctly pointed out that this proves nothing about the external
        framework. `verify_hook_semantics.sh` runs a real Playwright suite; this
        test only checks that the evidence path exists and stays wired up.
        """
        script = SKILL_DIR / "scripts" / "verify_hook_semantics.sh"
        self.assertTrue(script.exists(), "hook-semantics verifier is missing")
        import os

        self.assertTrue(os.access(script, os.X_OK), "verifier is not executable")

        text = script.read_text()
        # It must cover both directions and the scenarios that could break the rule.
        for scenario in [
            "beforeAll",
            "beforeEach",
            "afterAll",
            "afterEach",
            "--retries=2",
            "--workers=2",
            "describe",
            "false condition",
        ]:
            self.assertIn(scenario, text, f"verifier does not cover: {scenario}")
        # An install failure must not read as a passing verification.
        self.assertIn("exit 2", text)
        self.assertIn("NOT a verdict", text)

    def test_verifier_asserts_both_directions_and_exit_code(self) -> None:
        """A one-directional check can be vacuously satisfied.

        The describe-scope case prints INSIDE_RAN / OUTSIDE_RAN, but the original
        `check()` only looked for the generic BODY_RAN marker — a needle that
        never appears in that spec at all. It therefore proved nothing about the
        inside test and would have stayed green if the guard had leaked. The
        runner's exit code was also ignored, so a failing run whose summary
        happened to contain the expected substring could pass.

        Mutation-tested: removing the guard from the scope spec, and flipping one
        expected exit code, both make the verifier exit 1.
        """
        text = (SKILL_DIR / "scripts" / "verify_hook_semantics.sh").read_text()

        # must-contain and must-not-contain are both consumed.
        self.assertIn("must-not-contain", text)
        self.assertIn("unexpected[", text)
        self.assertIn("missing[", text)

        # The exit code participates in the verdict.
        self.assertIn("want_exit", text)
        self.assertIn("exit=${rc}(want", text)

        # The scope case asserts the guarded test did NOT run, and that the
        # summary shows one of each outcome.
        scope_call = next(
            ln for ln in text.split("\n") if "contained to group" in ln
        )
        following = text[text.index(scope_call) :].split("\n")[1]
        combined = scope_call + following
        self.assertIn("INSIDE_RAN", combined)
        self.assertIn("OUTSIDE_RAN", combined)
        self.assertIn("1 passed", combined)
        self.assertIn("1 skipped", combined)

        # Empty-array expansion must be guarded: macOS ships bash 3.2, where
        # "${arr[@]}" on an empty array is an unbound-variable error under set -u.
        self.assertIn("[@]+", text)

    def test_measured_hook_matrix_is_recorded(self) -> None:
        """The observed behaviour and the version it was observed on must be in
        the source, so the next reader sees evidence rather than an assertion."""
        src = (SKILL_DIR / "scripts" / "lint_e2e_spec.py").read_text()
        self.assertIn("verify_hook_semantics.sh", src)
        self.assertIn("Observed on 1.62.0", src)
        self.assertIn("BODY RAN", src)

    def test_after_hook_hazard_documented_with_evidence(self) -> None:
        """The dangerous part is not just "it does not help" — the body runs, and a
        run that passed is then relabelled skipped, so its result is lost."""
        skill = SKILL_MD.read_text()
        self.assertIn("verify_hook_semantics.sh", skill)
        self.assertIn("reported as **skipped**", skill)
        anti = (REFS_DIR / "anti-examples.md").read_text()
        self.assertIn("Skip guard in an `after` hook", anti)
        self.assertIn("relabelled skipped", anti)

    def test_only_before_hooks_are_promotable(self) -> None:
        """Pin the intent at the source level too, so the regex cannot regress
        to matching all four hook names."""
        src = (SKILL_DIR / "scripts" / "lint_e2e_spec.py").read_text()
        m = re.search(r"_BEFORE_HOOK_RE\s*=\s*re\.compile\(\s*r?[\"'](.+?)[\"']", src)
        self.assertIsNotNone(m, "_BEFORE_HOOK_RE not found")
        pattern = m.group(1)
        self.assertIn("beforeEach", pattern)
        self.assertIn("beforeAll", pattern)
        self.assertNotIn("afterEach", pattern)
        self.assertNotIn("afterAll", pattern)

    def test_alias_with_fallback_is_not_tracked(self) -> None:
        """`const T = process.env.X ?? ''` can never be undefined."""
        source = """
const TOKEN = process.env.E2E_TOKEN ?? '';
test('api returns the order list for the caller', async ({ request }) => {
  const r = await request.get('/api/orders', {
    headers: { Authorization: `Bearer ${TOKEN}` },
  });
  await expect(r).toBeOK();
});
"""
        self.assertNotIn("C4", self.rules(source))

    def test_promise_all_form_is_not_flagged(self) -> None:
        """`await Promise.all([waiter, action])` arms both before either runs —
        the canonical correct pattern for new-tab handling."""
        source = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('a new tab opens when the user follows the external link', async ({ page }) => {
  const [newPage] = await Promise.all([
    page.context().waitForEvent('page'),
    page.getByRole('link', { name: 'Open' }).click(),
  ]);
  await expect(newPage.getByRole('heading')).toBeVisible();
});
"""
        self.assertNotIn("W1", self.rules(source))

    def test_exit_code_reflects_critical_only(self) -> None:
        critical = "test('t1', async ({ page }) => { await page.waitForTimeout(1); });"
        hygiene_only = """
test.skip(!process.env.E2E_BASE_URL, 'x');
test('t1', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading')).toBeVisible();
});
"""
        self.assertTrue(
            any(f.severity == "CRITICAL" for f in self.lint.lint_source(critical))
        )
        self.assertFalse(
            any(f.severity == "CRITICAL" for f in self.lint.lint_source(hygiene_only))
        )


class TestGuardPosition(unittest.TestCase):
    """Where a `test.skip` guard stands decides whether it stops anything.

    A guard in `afterEach` used to pass with no finding when the test only called
    `page.goto('/')`: C4 looked at reads of the variable, and there was none. The
    verdicts below are the behaviour that scripts/verify_hook_semantics.sh measures:
    at file or describe level a guard works wherever it is written, in a test body or
    a before hook it stops only what follows, and in an after hook it stops nothing.
    """

    GUARD = "test.skip(!process.env.E2E_BASE_URL, 'E2E_BASE_URL not set');"
    READ = "await page.goto(process.env.E2E_BASE_URL!);"
    RELATIVE = "await page.goto('/');"
    TEST = "test('home page lists the products', async ({ page }) => {\n  USE\n});\n"
    HOOK = "test.%s(async ({ page }) => {\n  %s\n});\n"
    GROUP = "test.describe('shop', () => {\n%s});\n"

    @classmethod
    def setUpClass(cls) -> None:
        cls.lint = load_linter("lint_e2e_spec_guard_position")

    def c4(self, source: str) -> list:
        return [f for f in self.lint.lint_source(source) if f.rule == "C4"]

    def test_a_guard_that_runs_first_is_accepted(self) -> None:
        for place, source in {
            "file scope": self.GUARD + "\n" + self.TEST,
            "file scope, below the test": self.TEST + self.GUARD + "\n",
            "describe level": self.GROUP % (self.GUARD + "\n" + self.TEST),
            "describe level, below the test": self.GROUP % (self.TEST + self.GUARD + "\n"),
            "beforeEach": self.HOOK % ("beforeEach", self.GUARD) + self.TEST,
            "beforeAll": self.HOOK % ("beforeAll", self.GUARD) + self.TEST,
            "top of the test body": self.TEST.replace("USE", self.GUARD + "\n  USE"),
        }.items():
            for use in [self.READ, self.RELATIVE]:
                with self.subTest(place=place, use=use):
                    self.assertEqual([], self.c4(source.replace("USE", use)))

    def test_a_guard_that_runs_too_late_is_reported(self) -> None:
        for place, source in {
            "afterEach": self.HOOK % ("afterEach", self.GUARD) + self.TEST,
            "afterAll": self.HOOK % ("afterAll", self.GUARD) + self.TEST,
            "afterEach in a group": self.GROUP % (
                self.HOOK % ("afterEach", self.GUARD) + self.TEST),
            "below the use in the test body": self.TEST.replace("USE", "USE\n  " + self.GUARD),
            "below the use in beforeEach": self.HOOK % ("beforeEach", "USE\n  " + self.GUARD),
            "the same in a group": self.GROUP % (
                self.HOOK % ("beforeEach", "USE\n  " + self.GUARD)),
        }.items():
            for use in [self.READ, self.RELATIVE]:
                with self.subTest(place=place, use=use):
                    findings = self.c4(source.replace("USE", use))
                    self.assertTrue(findings)
                    self.assertTrue(all("E2E_BASE_URL" in f.message for f in findings))

    def test_a_guard_does_not_reach_outside_its_group(self) -> None:
        for place, guard in {
            "describe level": self.GUARD + "\n",
            "beforeEach": self.HOOK % ("beforeEach", self.GUARD),
            "beforeAll": self.HOOK % ("beforeAll", self.GUARD),
        }.items():
            with self.subTest(place=place):
                inside = self.TEST.replace("USE", self.READ)
                self.assertEqual([], self.c4(self.GROUP % (guard + inside)))
                self.assertTrue(self.c4(self.GROUP % guard + inside))

    def test_an_if_around_the_skip_is_the_same_guard(self) -> None:
        """`if (!X) test.skip()` stops the test like `test.skip(!X)`, but C4 read only the
        argument of `test.skip` and called the variable unguarded. The check of the
        alias itself, `if (!URL)`, was reported as a use."""
        for guard in [
            "if (!process.env.E2E_BASE_URL) test.skip();",
            "if (!process.env.E2E_BASE_URL) return test.skip();",
            "if (!URL) test.skip();",
            "if (URL === undefined) test.skip(true, 'E2E_BASE_URL not set');",
            "if (undefined === process.env.E2E_BASE_URL) test.skip();",
            "if (typeof process.env.E2E_BASE_URL === 'undefined') test.skip();",
            "if (!process.env.E2E_BASE_URL?.trim()) test.skip();",
            "if (!(process.env.E2E_PASS && process.env.E2E_BASE_URL)) test.skip();",
            "if (!(!!URL && process.env.E2E_PASS)) test.skip();",
            "if (!URL || !process.env.E2E_PASS) {\n    console.log('URL (not set');\n"
            "    test.skip(true, 'not set');\n  }",
            "if (!URL) { test.skip('E2E_BASE_URL not set'); }",
        ]:
            for place, source in {
                "file scope": guard + "\n" + self.TEST,
                "describe level": self.GROUP % (guard + "\n" + self.TEST),
                "beforeEach": self.HOOK % ("beforeEach", guard) + self.TEST,
                "beforeAll": self.HOOK % ("beforeAll", guard) + self.TEST,
                "top of the test body": self.TEST.replace("USE", guard + "\n  USE"),
            }.items():
                for use in [self.READ, "await page.goto(URL!);"]:
                    with self.subTest(guard=guard, place=place, use=use):
                        self.assertEqual([], self.c4(
                            "const URL = process.env.E2E_BASE_URL;\n" + source.replace("USE", use)))

    def test_an_if_that_can_miss_the_unset_variable_is_no_guard(self) -> None:
        for body in [
            "if (!process.env.E2E_PASS) test.skip();\n  USE",
            "if (process.env.E2E_BASE_URL) test.skip();\n  USE",
            "if (!process.env.E2E_BASE_URL && process.env.CI) test.skip();\n  USE",
            "if (!(process.env.E2E_BASE_URL || process.env.E2E_PASS)) test.skip();\n  USE",
            "if (!(!process.env.E2E_BASE_URL && process.env.E2E_PASS)) test.skip();\n  USE",
            "if (typeof process.env.E2E_BASE_URL === 'string') test.skip();\n  USE",
            "if (process.env.CI) { if (!process.env.E2E_BASE_URL) test.skip(); }\n  USE",
            "if (process.env.CI) { log(); } else if (!process.env.E2E_BASE_URL) test.skip();\n  USE",
            "if (!process.env.E2E_BASE_URL) { log(); } else { test.skip(); }\n  USE",
            "if (!process.env.E2E_BASE_URL) console.warn('not set');\n  test.skip();\n  USE",
            "USE\n  if (!process.env.E2E_BASE_URL) test.skip();",
        ]:
            with self.subTest(body=body):
                source = self.TEST.replace("USE", body.replace("USE", self.READ))
                self.assertTrue(self.c4(source))

    def test_reading_the_value_is_not_a_check_for_it(self) -> None:
        for read in ["if (!URL.includes('staging')) return;", "if (!URL!.endsWith('/')) return;",
                     "if (!process.env.E2E_BASE_URL.includes('staging')) return;",
                     "if (URL === 'https://shop.test') return;"]:
            with self.subTest(read=read):
                self.assertTrue(self.c4("const URL = process.env.E2E_BASE_URL;\n"
                                        + self.TEST.replace("USE", read)))

    def test_a_hook_that_has_run_before_the_guard_is_not_covered(self) -> None:
        """beforeAll runs before every beforeEach, wherever the two stand. The guard in
        beforeEach hid this read, and the seed request went to `undefined/seed`."""
        seed = "await request.post(process.env.E2E_BASE_URL + '/seed');"
        test = self.TEST.replace("USE", self.READ)
        each, all_ = (self.HOOK % (hook, self.GUARD) for hook in ("beforeEach", "beforeAll"))
        seed_each, seed_all = (self.HOOK % (hook, seed) for hook in ("beforeEach", "beforeAll"))
        for order, source in {
            "beforeAll, then the guard in beforeEach": seed_all + each + test,
            "guard in beforeEach, then beforeAll": each + seed_all + test,
            "beforeAll of a nested group": each + self.GROUP % (seed_all + test),
            "both in a group": self.GROUP % (seed_all + each + test),
            "an earlier beforeEach": seed_each + each + test,
            "an earlier beforeAll": seed_all + all_ + test,
        }.items():
            with self.subTest(order=order):
                [finding] = self.c4(source)
                self.assertIn("request.post", finding.evidence)
        for order, source in {
            "beforeEach after the guard": each + seed_each + test,
            "beforeAll after the guard": all_ + seed_all + test,
            "beforeEach, guard in beforeAll": seed_each + all_ + test,
            "beforeEach of a nested group": self.GROUP % (seed_each + test) + each,
            "guard at file scope": seed_all + self.GUARD + "\n" + test,
            "guards in both": all_ + seed_all + each + test,
            "the hook checks the variable itself": self.HOOK % (
                "beforeAll", "if (!process.env.E2E_BASE_URL) return;\n  " + seed) + each + test,
        }.items():
            with self.subTest(order=order):
                self.assertEqual([], self.c4(source))

    def test_only_a_check_above_the_use_exempts_a_hook_that_ran_before(self) -> None:
        """The body of a one-line `if` was read as part of its condition, so a seed request
        behind `if (process.env.CI)` counted as checked."""
        seed = "await request.post(process.env.E2E_BASE_URL + '/seed');"
        guard = self.HOOK % ("beforeEach", self.GUARD) + self.TEST.replace("USE", self.READ)
        for body, reported in {
            "if (process.env.CI) " + seed: True,
            "if (process.env.CI) { " + seed + " }": True,
            seed + "\n  if (!process.env.E2E_BASE_URL) return;": True,
            "if (!process.env.E2E_BASE_URL) return;\n  " + seed: False,
            "if (process.env.E2E_BASE_URL) " + seed: False,
            # Not awaited: harmless until something uses it, as in a test body.
            "seedUrl = `${process.env.E2E_BASE_URL}/seed`;": False,
            "console.log(process.env.E2E_BASE_URL);": False,
        }.items():
            with self.subTest(body=body):
                for hook in [self.HOOK % ("beforeAll", body),
                             "test.beforeAll(async ({ request }) => { %s });\n" % body]:
                    self.assertEqual(reported, bool(self.c4(hook + guard)))

    def test_an_after_hook_runs_although_the_guard_skips(self) -> None:
        """After a skip in beforeEach both after hooks still run, after one in beforeAll
        only afterAll of the same group does (verify_hook_semantics.sh)."""
        reset = "await request.post(process.env.E2E_BASE_URL + '/reset');"
        test = self.TEST.replace("USE", self.READ)
        each, all_ = (self.HOOK % (hook, self.GUARD) for hook in ("beforeEach", "beforeAll"))
        after_each, after_all = (self.HOOK % (hook, reset) for hook in ("afterEach", "afterAll"))
        for order, source in {
            "afterEach, guard in beforeEach": each + after_each + test,
            "afterAll, guard in beforeEach": each + after_all + test,
            "the same in a nested group": each + self.GROUP % (after_all + test),
            "afterAll, guard in beforeAll": after_all + all_ + test,
        }.items():
            with self.subTest(order=order):
                [finding] = self.c4(source)
                self.assertIn("/reset", finding.evidence)
        for order, source in {
            "afterEach, guard in beforeAll": all_ + after_each + test,
            "afterAll of a nested group, guard in beforeAll": all_ + self.GROUP % (after_all + test),
            "guard at file scope": self.GUARD + "\n" + after_each + after_all + test,
            "cleanup of what the tests created": each + self.HOOK % (
                "afterAll", "if (created) " + reset) + test,
        }.items():
            with self.subTest(order=order):
                self.assertEqual([], self.c4(source))

    def test_an_if_in_a_helper_guards_nothing_by_itself(self) -> None:
        """Nothing shows that the helper is called."""
        for helper in ["function guard() { %s }", "async function guard(): Promise<void> { %s }",
                       "const guard = () => { %s };"]:
            with self.subTest(helper=helper):
                self.assertTrue(self.c4(helper % "if (!process.env.E2E_BASE_URL) test.skip();"
                                        + "\n" + self.TEST.replace("USE", self.READ)))

    def test_every_spelling_of_an_after_hook_guard_is_reported_where_it_stands(self) -> None:
        for body in [
            "() => test.skip(!process.env.E2E_BASE_URL, 'not set')",
            "async () => { test.fixme(!URL, 'not set'); }",
            "async () => { if (!process.env.E2E_BASE_URL) test.skip(); }",
            "async () => { if (!URL) { console.log('not set'); test.skip(true, 'not set'); } }",
        ]:
            with self.subTest(body=body):
                findings = self.c4(
                    "const URL = process.env.E2E_BASE_URL;\n"
                    + self.TEST.replace("USE", self.RELATIVE)
                    + f"test.afterEach({body});\n")
                self.assertEqual([5], [f.line for f in findings if "after hook" in f.message])

    def test_after_hooks_that_hide_no_missing_variable_are_clean(self) -> None:
        for hook_body, file_guard in [
            ("await page.context().clearCookies();", ""),
            ("if (!process.env.E2E_BASE_URL) return;", ""),
            ("test.skip(!!process.env.CI, 'no cleanup on CI');", ""),
            (self.GUARD, self.GUARD),   # never reached: the file-level guard skips first
        ]:
            with self.subTest(hook_body=hook_body):
                source = self.HOOK % ("afterEach", hook_body) + self.TEST + file_guard
                self.assertEqual([], self.c4(source.replace("USE", self.RELATIVE)))

    def test_a_bracket_in_text_does_not_stretch_the_after_hook(self) -> None:
        """The guard below stands in the test, whatever the hook above it contains."""
        test = self.TEST.replace("USE", self.GUARD + "\n  " + self.READ)
        for line in [
            r"await expect(page).toHaveURL(/\/login\//);",
            "await expect(page.getByText('Cart (')).toBeHidden();",
            "console.log('cleanup (' + process.env.CI);",
        ]:
            with self.subTest(line=line):
                self.assertEqual([], self.c4(self.HOOK % ("afterEach", line) + test))

    def test_harmless_lines_above_a_guard_are_clean(self) -> None:
        for body in [
            "await page.goto('/orders');\n  test.skip(process.env.E2E_BASE_URL?.includes('www.')"
            " ?? false, 'never delete on production');",
            "const url = `${process.env.E2E_BASE_URL}/cart`;\n  %s\n  await page.goto(url);"
            % self.GUARD,
            "await page.goto('/login');\n  test.skip(!process.env.E2E_USER, 'not set');\n"
            "  await page.getByLabel('Email').fill(process.env.E2E_USER!);",
            "await page.goto('/orders');\n  test.skip(!process.env.API_BASE_URL, 'not set');\n"
            "  await request.get(`${process.env.API_BASE_URL}/orders`);",
        ]:
            with self.subTest(body=body):
                self.assertEqual([], self.c4(self.TEST.replace("USE", body)))


class TestSkillOwnExamplesPassTheGrader(unittest.TestCase):
    """Every GOOD example the skill ships must survive the skill's own grader.

    A skill that ships both exemplars and a checker has to run one against the
    other; otherwise it teaches by example what it forbids by rule. This test
    found four real defects on its first run, including the flagship "runnable"
    golden example reading process.env with no skip guard.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.lint = load_linter("lint_e2e_spec_selfcheck")

    @staticmethod
    def _good_blocks() -> list:
        """(source_file, line, code) for every GOOD example, from the same selector the
        real-Playwright load check uses — one GOOD/BAD split, not two that can drift.

        The previous selector skipped any block with a BAD marker in the 200 characters
        before it, which is every GOOD block that follows a BAD one: SKILL.md's seven
        anti-example fixes were never linted, and one of them crashed at load."""
        examples = load_script("verify_examples_load", "verify_examples_load_selfcheck")
        return [(Path(e.source).name, e.line, e.body) for e in examples.good_examples()]

    def test_good_examples_have_no_critical_findings(self) -> None:
        blocks = self._good_blocks()
        self.assertGreater(len(blocks), 10, "block extraction found too few examples")
        failures = []
        for name, line, body in blocks:
            for f in self.lint.lint_source(body):
                if f.severity == "CRITICAL":
                    failures.append(f"{name}:{line} [{f.rule}] {f.message}")
        self.assertEqual(
            [],
            failures,
            "GOOD examples failing the skill's own grader:\n" + "\n".join(failures),
        )


class TestL1LoadTimeTestInfo(unittest.TestCase):
    """L1: `test.info()` reached while the file loads throws, and the file runs nothing.

    Each case below was first run on real Playwright 1.62.0 (`--list` plus a run), so
    the expected verdicts are measured behaviour, not a reading of the docs:
    file scope and a describe callback throw; a test body, a hook, and a helper that
    a test calls all work.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.lint = load_linter("lint_e2e_spec_l1")

    def l1(self, source: str) -> list:
        return [f for f in self.lint.lint_source(source) if f.rule == "L1"]

    def test_file_scope_call_is_critical(self) -> None:
        """The exact shape SKILL.md used to ship as a GOOD example."""
        found = self.l1("""
const email = `e2e-${test.info().parallelIndex}-${Date.now()}@example.com`;
test('profile update', async ({ page }) => { await page.goto('/'); });
""")
        self.assertEqual(1, len(found))
        self.assertEqual("CRITICAL", found[0].severity)
        self.assertEqual(2, found[0].line)

    def test_describe_callback_runs_at_load_time(self) -> None:
        for variant in ("test.describe", "test.describe.serial", "test.describe.parallel"):
            with self.subTest(variant=variant):
                self.assertTrue(self.l1(f"""
{variant}('group', () => {{
  const idx = test.info().parallelIndex;
  test('t', async () => {{ expect(idx).toBe(0); }});
}});
"""))

    def test_runtime_contexts_are_clean(self) -> None:
        cases = {
            "test body": """
test('profile update', async ({ page }) => {
  const email = `e2e-${test.info().parallelIndex}@example.com`;
});""",
            "test body inside describe": """
test.describe('group', () => {
  test('t', async () => { const i = test.info().workerIndex; });
});""",
            "hook": """
test.beforeEach(async ({ page }) => { test.info().annotations.push({ type: 'x' }); });""",
            "helper arrow with expression body": """
const id = () => `u-${test.info().workerIndex}`;
test('t', async () => { expect(id()).toContain('u-'); });""",
            "helper function declaration": """
function id() { return test.info().workerIndex; }
test('t', async () => { id(); });""",
            "fixture method shorthand": """
export const test = base.extend({
  async account({}, use) { await use(test.info().workerIndex); },
});""",
            "fixture arrow": """
export const test = base.extend({
  account: async ({}, use) => { await use(test.info().workerIndex); },
});""",
            "title string that mentions it": """
test('reads test.info() at runtime', async () => { expect(1).toBe(1); });""",
            "comment that mentions it": """
// const i = test.info().parallelIndex;  <- would crash at file scope
test('t', async () => { expect(1).toBe(1); });""",
        }
        for name, source in cases.items():
            with self.subTest(case=name):
                self.assertEqual([], self.l1(source))

    def test_skill_md_teaches_the_runtime_form(self) -> None:
        """The anti-example that shipped the crash must keep the call inside the test."""
        section = md_section(SKILL_MD.read_text(), "3) Shared mutable data across tests")
        good = re.search(r"GOOD:\n```ts\n(.*?)\n```", section, re.S)
        self.assertIsNotNone(good, "GOOD block missing from anti-example 3")
        self.assertIn("test.info()", good.group(1))
        self.assertEqual([], self.l1(good.group(1)))


class TestLinterScopeIsHonest(unittest.TestCase):
    """The module docstring must not claim scorecard coverage it lacks.

    It previously said it reports "whether that code satisfies C1-C4 / S1-S6 /
    H1-H4" while implementing 8 of those 14 items. An overclaiming linter is
    worse than no linter, because a clean report gets read as a pass.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = (SKILL_DIR / "scripts" / "lint_e2e_spec.py").read_text()
        cls.doc = cls.text[: cls.text.index('"""', cls.text.index('"""') + 3)]

    def test_names_the_unchecked_items(self) -> None:
        for unchecked in ["S2", "S4", "S6", "H1", "H3", "H4"]:
            self.assertIn(
                unchecked,
                self.doc,
                f"docstring must state that {unchecked} is NOT checked",
            )
        self.assertIn("NOT checked", self.doc)

    def test_does_not_claim_full_coverage(self) -> None:
        self.assertNotIn("S1-S6", self.doc)
        self.assertNotIn("H1-H4", self.doc)

    def test_w1_marked_as_beyond_the_scorecard(self) -> None:
        self.assertIn("W1", self.doc)
        self.assertIn("not a scorecard", self.doc.lower())

    def test_l1_marked_as_beyond_the_scorecard_but_blocking(self) -> None:
        line = next(ln for ln in self.doc.split("\n") if "L1 (" in ln)
        rest = self.doc[self.doc.index(line):]
        self.assertIn("CRITICAL", rest[:300])
        self.assertIn("L1", SKILL_MD.read_text(), "SKILL.md must name L1 where it lists the linter's checks")

    def test_f1_marked_as_beyond_the_scorecard_but_blocking(self) -> None:
        line = next(ln for ln in self.doc.split("\n") if "F1 (" in ln)
        rest = self.doc[self.doc.index(line):]
        self.assertIn("CRITICAL", rest[:200])
        self.assertIn("F1", SKILL_MD.read_text(), "SKILL.md must name F1 where it lists the linter's checks")

    def test_skill_md_states_the_same_subset(self) -> None:
        skill = SKILL_MD.read_text()
        self.assertIn("S2, S4, S6, H1, H3, H4", skill)


class TestConfigBaselineDoesNotGuessEnvironment(unittest.TestCase):
    """The config template must not present guessed values as ready to use.

    The prior baseline hardcoded `npm run dev` and port 3000 with a silent
    localhost fallback. In CI with E2E_BASE_URL unset that boots a dev server and
    reports green for an environment nobody meant to test.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.patterns = (REFS_DIR / "playwright-patterns.md").read_text()

    def test_ci_rejects_a_focused_test(self) -> None:
        # Without it a stray test.only turns the CI suite into one passing test.
        block = self.patterns[self.patterns.index("export default defineConfig({"):]
        block = block[: block.index("\n});")]
        self.assertIn("forbidOnly: !!process.env.CI", block)

    def test_ci_fallback_fails_loudly(self) -> None:
        self.assertIn("refusing to fall back to localhost", self.patterns)
        self.assertIn("process.env.CI && !process.env.E2E_BASE_URL", self.patterns)

    def test_values_flagged_for_verification(self) -> None:
        self.assertIn("VERIFY these two against the repository", self.patterns)
        for fact in ["dev_command", "detected_port", "e2e_directory"]:
            self.assertIn(
                fact,
                self.patterns,
                f"config baseline should point at the discovery field {fact}",
            )

    def test_web_server_skipped_when_targeting_deployed_env(self) -> None:
        # Booting a local server while pointing at staging tests the wrong target.
        self.assertIn("webServer: process.env.E2E_BASE_URL", self.patterns)

    def test_documents_the_confusing_failure_mode(self) -> None:
        self.assertIn("Timed out waiting for the web server", self.patterns)


class TestCiExamplesWorkWithTheConfigBaseline(unittest.TestCase):
    """A job copied from the skill must have an app to test.

    `E2E_BASE_URL` tells the config baseline that the app already runs, so it starts
    none. Both CI examples set it to localhost and started nothing either: every test
    of the copied job got a refused connection. The steps in front of the test run are
    executed here, with stand-ins for npm, npx and curl.
    """

    NPM = """#!/bin/sh
[ "$*" = "run start" ] || exit 0
echo "log of the app"
[ "$APP" = broken ] && { : > gone; exit 1; }
sleep 0.3    # a real app does not listen at once either
: > up
"""
    # Like curl, a refused connection ends the call unless --retry-connrefused makes it
    # one of the errors that --retry repeats.
    CURL = """#!/bin/sh
tries=1 refused=no
while [ $# -gt 0 ]; do
  case "$1" in
    --retry) tries=$(($2 + 1)); shift ;;
    --retry-connrefused) refused=yes ;;
  esac
  shift
done
[ $refused = yes ] || tries=1
while [ $tries -gt 0 ]; do
  [ -e up ] && exit 0
  [ -e gone ] && tries=1    # it will not answer any more: skip the other attempts
  tries=$((tries - 1))
  sleep 0.05
done
exit 7
"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.jobs = [
            (path.name, cls.run_steps(block))
            for path in sorted(REFS_DIR.glob("*.md"))
            for block in re.findall(r"^```yaml\n(.*?)^```$", path.read_text(), re.M | re.S)
            if re.search(r"E2E_BASE_URL:\s*http://localhost", block)
        ]

    @staticmethod
    def run_steps(block: str) -> list:
        """The shell text of every `run:` step, in order."""
        lines, steps = block.splitlines(), []
        for i, line in enumerate(lines):
            key = re.match(r"( *(?:- )?)run: (.*)", line)
            if not key:
                continue
            text = key.group(2)
            if text == "|":
                inside = " " * (len(key.group(1)) + 1)
                rest = lines[i + 1:]
                end = next((n for n, ln in enumerate(rest) if not ln.startswith(inside)), len(rest))
                text = "\n".join(rest[:end])
            steps.append(text)
        return steps

    def run_up_to_the_tests(self, steps: list, app: str) -> tuple:
        """(exit code of the last step that ran, whether the app answers, output)"""
        root = Path(tempfile.mkdtemp(prefix="e2e-ci-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "bin").mkdir()
        for name, text in (("npm", self.NPM), ("npx", "#!/bin/sh\n"), ("curl", self.CURL)):
            (root / "bin" / name).write_text(text)
            (root / "bin" / name).chmod(0o755)
        code, output = 0, ""
        for step in steps:
            if code or "playwright test" in step:
                break
            done = subprocess.run(
                ["bash", "-e", "-c", step], cwd=root, timeout=60, text=True,
                env={"PATH": f"{root}/bin:/usr/bin:/bin", "APP": app},
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            code, output = done.returncode, output + done.stdout
        return code, (root / "up").exists(), output

    def test_the_app_answers_before_the_first_test(self) -> None:
        self.assertGreaterEqual(len(self.jobs), 2, "a CI example is gone or not recognised")
        for source, steps in self.jobs:
            with self.subTest(source=source):
                code, app_is_up, output = self.run_up_to_the_tests(steps, app="ok")
                self.assertEqual(0, code, output)
                self.assertTrue(app_is_up, "the tests would start without an app to test")

    def test_an_app_that_does_not_start_stops_the_job_and_shows_why(self) -> None:
        for source, steps in self.jobs:
            with self.subTest(source=source):
                code, _, output = self.run_up_to_the_tests(steps, app="broken")
                self.assertNotEqual(0, code)
                self.assertIn("log of the app", output)

    def test_the_test_command_names_only_projects_of_the_baseline(self) -> None:
        # Playwright 1.62.0 otherwise stops with `Project(s) "chromium" not found`.
        patterns = (REFS_DIR / "playwright-patterns.md").read_text()
        baseline = patterns[patterns.index("export default defineConfig({"):]
        baseline = baseline[: baseline.index("\n});")]
        for source, steps in self.jobs:
            for project in re.findall(r"--project[= ](\S+)", "\n".join(steps)):
                self.assertIn(f"name: '{project}'", baseline, source)


class TestGoExampleCommandsPassTheBuildTag(unittest.TestCase):
    """The Go example starts with a build constraint. Without that tag `go test` on its
    package runs nothing and fails with "build constraints exclude all Go files"."""

    def test_every_go_test_command_passes_the_tag(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        section = text[text.index("## 6) Go HTTP E2E"):]
        tag = re.search(r"^//go:build (\w+)$", section, re.M).group(1)
        commands = re.findall(r"\bgo test [^`\"\n]*\./[^`\"\n]*", section)
        self.assertGreaterEqual(len(commands), 2, "the run commands are gone or not recognised")
        for command in commands:
            self.assertIn(f"-tags {tag} ", command)

    def test_the_summary_counts_the_error_paths_of_the_code(self) -> None:
        """The summary said 5 error paths; the code has 2."""
        text = (REFS_DIR / "golden-examples.md").read_text()
        section = text[text.index("## 6) Go HTTP E2E"):]
        stated = re.search(r"happy path \+ (\d+) error paths", section).group(1)
        subtests = re.findall(r't\.Run\("([^"]+)"', section)
        self.assertEqual(int(stated), sum("returns 400" in name for name in subtests), subtests)


class TestWaitOrderingDocumented(unittest.TestCase):
    """`waitForResponse` after its trigger is a hang, and it shipped inside the
    flaky-triage golden example as the *fix*."""

    def test_golden_example_arms_promise_first(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        section = text[text.index("## 3) Flaky Triage") : text.index("## 4) CI Gate")]
        promise_pos = section.index("const addressSaved = page.waitForResponse")
        click_pos = section.index("Save address' }).click();", promise_pos)
        self.assertLess(
            promise_pos, click_pos, "the waiter must be created before the click"
        )

    def test_golden_example_prefers_visible_state(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        self.assertIn("Address confirmed", text)

    def test_wrong_form_shown_as_counter_example(self) -> None:
        text = (REFS_DIR / "golden-examples.md").read_text()
        idx = text.index("await page.waitForResponse(resp => resp.url().includes('/api/address'));")
        window = text[max(0, idx - 300) : idx]
        self.assertIn("WRONG", window)

    def test_anti_example_exists(self) -> None:
        anti = (REFS_DIR / "anti-examples.md").read_text()
        self.assertIn("Network wait armed after the action that triggers it", anti)

    def test_patterns_file_explains_the_ordering(self) -> None:
        patterns = (REFS_DIR / "playwright-patterns.md").read_text()
        self.assertIn("Order is load-bearing", patterns)


class TestEnvStateSemantics(unittest.TestCase):
    """`declared` must exist as a distinct state from `available`.

    An empty `.env.example` proves the variable is expected, not that a value
    exists. Reporting it as `available` cleared the `no_base_url` blocker and
    could make an unrunnable project report `ready`.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.script = (SKILL_DIR / "scripts" / "discover_e2e_needs.sh").read_text()

    def test_three_states_implemented(self) -> None:
        for state in ["available", "declared", "missing"]:
            self.assertIn(state, self.script)

    def test_legend_is_emitted(self) -> None:
        self.assertIn("env_state_legend", self.script)

    def test_env_example_capped_at_declared(self) -> None:
        self.assertIn("can never raise a variable above `declared`", self.script)

    def test_empty_value_distinguished_from_present_value(self) -> None:
        self.assertIn("env_state_in_file", self.script)

    def test_declared_base_url_is_unknown_not_blocker(self) -> None:
        self.assertIn("base_url_declared_but_unset", self.script)

    def test_partial_credentials_flagged(self) -> None:
        self.assertIn("test_account_password_not_available", self.script)


class TestDiscoverScriptRobustness(unittest.TestCase):
    """The script is a probe; a missing thing must never abort the scan.

    It previously ran under `set -e`, so a Makefile without an `e2e` target made
    `grep` exit 1 and killed the script mid-report — which reads as "nothing else
    found" rather than "the scan died".
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.script = SKILL_DIR / "scripts" / "discover_e2e_needs.sh"
        cls.text = cls.script.read_text()

    def test_does_not_use_set_e(self) -> None:
        first_lines = "\n".join(self.text.split("\n")[:6])
        self.assertNotIn("set -euo", first_lines)
        self.assertIn("set -uo pipefail", first_lines)

    def test_set_e_omission_is_explained(self) -> None:
        self.assertIn("deliberately NOT enabled", self.text)

    def test_makefile_grep_cannot_abort(self) -> None:
        makefile_section = self.text[self.text.index("Makefile") :][:600]
        self.assertIn("|| true", makefile_section)

    def test_separates_blockers_from_unknowns(self) -> None:
        # Collapsing "unknown" into "blocked" is what produced false
        # stop-the-world verdicts on public-page suites and Cypress repos.
        self.assertIn("unknowns", self.text)
        self.assertIn("needs_confirmation", self.text)

    def test_missing_account_is_not_a_blocker(self) -> None:
        self.assertIn("confirm_whether_journey_needs_auth", self.text)

    def test_recognises_non_js_projects(self) -> None:
        for token in ["python_web", "rust_web", "tauri_desktop"]:
            self.assertIn(token, self.text, f"project type not detected: {token}")

    def test_respects_existing_runner(self) -> None:
        self.assertIn("other_e2e_runner", self.text)
        self.assertIn("cypress", self.text)

    def test_base_url_in_config_counts(self) -> None:
        self.assertIn("base_url_in_playwright_config", self.text)

    def test_no_sed_shrapnel(self) -> None:
        # A repo-wide output->outputexample replacement once corrupted these
        # comments into "outputexample a structured report".
        self.assertNotIn("outputexample", self.text)

    def test_never_prints_secret_values(self) -> None:
        self.assertIn("never print a value", self.text.lower())


# ══════════════════════════════════════════════════════════════════════════════════════
# Structural guards — added after a mutation sweep found the normative prose unpinned
# ══════════════════════════════════════════════════════════════════════════════════════


def md_section(text: str, heading: str) -> str:
    """Body under `heading`, to the next heading of the same or higher level.

    An `assertIn` over the whole document stays green while the occurrence that decides
    something is edited. Measured: 12 of 22 mutations survived the full 282-test suite,
    every one of them a threshold or a rule sentence."""
    lines = text.split("\n")
    for start, ln in enumerate(lines):
        if ln.startswith("#") and ln.lstrip("#").strip() == heading:
            level = len(ln) - len(ln.lstrip("#"))
            break
    else:
        raise AssertionError(f"heading not found: {heading!r}")
    for end in range(start + 1, len(lines)):
        nxt = lines[end]
        if nxt.startswith("#") and (len(nxt) - len(nxt.lstrip("#"))) <= level:
            return "\n".join(lines[start + 1:end])
    return "\n".join(lines[start + 1:])


def md_rows(section: str) -> list:
    """Markdown table rows as cell lists (header/separator dropped, `**` kept — the
    scorecard's own item text uses backticks, not bold, so stripping is unnecessary)."""
    rows, seen_header = [], False
    for ln in section.split("\n"):
        s = ln.strip()
        if not s.startswith("|"):
            seen_header = False
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if not seen_header:
            seen_header = True
            continue
        rows.append(cells)
    return rows


class TestScorecardThresholdsPinned(unittest.TestCase):
    """The three tier bars and the item-level thresholds decide every verdict this skill
    emits, and none of them was pinned: `≥ 4/6` → `≥ 1/6`, `≥ 3/4` → `≥ 0/4` and
    `≥ 90%` → `≥ 10%` all passed the full suite."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.scorecard = md_section(cls.skill, "Quality Scorecard")

    TIER_RATIOS = {"Standard": Fraction(2, 3), "Hygiene": Fraction(3, 4)}

    def test_tier_headings_state_their_bars(self) -> None:
        for heading in ("### Critical (any FAIL → overall FAIL)",
                        "### Standard (≥ ⅔ of applicable items PASS)",
                        "### Hygiene (≥ ¾ of applicable items PASS)"):
            self.assertIn(heading, self.scorecard, f"tier bar changed or removed: {heading}")

    def _bar_table(self) -> dict[str, dict[int, str]]:
        # md_rows drops header rows, and the count row IS this table's header.
        header = re.search(r"(?m)^\|\s*Applicable items\s*\|(.+)\|\s*$", self.scorecard)
        self.assertIsNotNone(header, "bar table missing from §Quality Scorecard")
        counts = [int(c.strip()) for c in header.group(1).split("|")]
        rows = md_rows(self.scorecard)
        table = {}
        for tier in self.TIER_RATIOS:
            row = next(r for r in rows if r[0].startswith(f"{tier} needs"))
            table[tier] = dict(zip(counts, row[1:]))
        return table

    def test_bar_table_equals_ceil_of_ratio(self) -> None:
        """Each cell is the rounded-up ratio, a 0-applicable tier passes, and a count larger
        than the tier's own row total is marked impossible rather than given a number."""
        table = self._bar_table()
        sizes = {"Standard": 6, "Hygiene": 4}
        for tier, ratio in self.TIER_RATIOS.items():
            for n, cell in table[tier].items():
                with self.subTest(tier=tier, applicable=n):
                    if n > sizes[tier]:
                        self.assertEqual("—", cell)
                    elif n == 0:
                        self.assertTrue(cell.startswith("n/a"), cell)
                    else:
                        self.assertEqual(str(math.ceil(ratio * n)), cell)
        self.assertEqual(set(range(7)), set(table["Standard"]),
                         "the table must cover every applicable count from 0 to 6")

    def test_full_applicability_reproduces_the_original_bars(self) -> None:
        """Moving to ratios must not loosen a fully applicable Playwright suite."""
        table = self._bar_table()
        self.assertEqual("4", table["Standard"][6])
        self.assertEqual("3", table["Hygiene"][4])

    def test_tier_bars_match_their_own_table_sizes(self) -> None:
        """A `/6` that describes a 5-row table is a bar nobody can compute. Derive the
        denominator from the rows rather than trusting the heading."""
        for tier, prefix, want in (("Critical", "C", 4), ("Standard", "S", 6), ("Hygiene", "H", 4)):
            body = md_section(self.scorecard, [h for h in
                                               re.findall(r"(?m)^### (.+)$", self.scorecard)
                                               if h.startswith(tier)][0])
            ids = [r[0] for r in md_rows(body) if re.fullmatch(prefix + r"\d+", r[0])]
            with self.subTest(tier=tier):
                self.assertEqual(want, len(set(ids)), f"{tier} rows: {sorted(set(ids))}")

    def test_item_level_thresholds_are_pinned(self) -> None:
        rows = {r[0]: " | ".join(r[1:]) for r in md_rows(self.scorecard)}
        self.assertIn("≥ 90% of interactions use accessible selectors", rows["S1"])
        self.assertIn("Zero instances outside diagnostic comments", rows["C1"])
        self.assertIn("Serial only with documented reason", rows["S5"])

    def test_na_rows_must_still_be_listed(self) -> None:
        """Dropping an N/A row and dividing by a smaller denominator inflates the score —
        the rule that makes the bars meaningful for non-Playwright runners."""
        self.assertIn("List every item including the N/A ones", self.scorecard)
        self.assertIn("Dropping a row and dividing by a smaller\ndenominator inflates the score",
                      self.scorecard)


class TestConfigGateRulesPinned(unittest.TestCase):
    """Rules established by rounds 2–4, each of which a mutation reverted with the suite
    green: the `declared` vs `available` distinction, the never-print rule, guard scope,
    and guard-every-variable."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.gate = md_section(SKILL_MD.read_text(), "1) Configuration Gate")

    ENV_STATES = {
        "`available`": "a non-empty value exists now (process env or a real `.env`)",
        "`declared`": "the name is known but no value is supplied here — a `.env.example` entry, or `E2E_PASS=` with nothing after it",
        "`missing`": "no evidence the project uses this variable at all",
        "`unknown`": "not yet inspected",
    }

    # The Consequence cell is where the distinction actually bites: two states can be
    # described similarly and still differ on whether the suite may be called runnable.
    ENV_CONSEQUENCES = {
        "`available`": "usable",
        "`declared`": "**not** usable; confirm the runtime source before claiming runnable",
        "`missing`": "scaffold or stop",
        "`unknown`": "inspect before deciding",
    }

    def test_four_env_states_keep_their_meanings(self) -> None:
        rows = {r[0]: r for r in md_rows(self.gate)}
        self.assertEqual(set(self.ENV_STATES), set(rows),
                         "an env-state row was added or removed unpinned")
        for state, means in self.ENV_STATES.items():
            with self.subTest(state=state, cell="means"):
                self.assertEqual(means, rows[state][1])
        for state, consequence in self.ENV_CONSEQUENCES.items():
            with self.subTest(state=state, cell="consequence"):
                self.assertEqual(consequence, rows[state][2])
        self.assertIn("A template file\nproves a variable is *expected*, never that a value exists.",
                      self.gate)

    def test_never_print_a_value(self) -> None:
        self.assertIn("Never print a variable's value to check whether it is set", self.gate)
        self.assertIn("report the state", self.gate)

    def test_guard_every_variable_and_guard_scope(self) -> None:
        self.assertIn("Guard **every** variable the suite needs, not just the first one.", self.gate)
        self.assertIn("A guard in one test says nothing about\nanother test.", self.gate)
        self.assertIn("file scope, inside the test,\nor in a `beforeEach` / `beforeAll` hook", self.gate)

    def test_after_hook_guard_is_named_worse_than_useless(self) -> None:
        """Measured on Playwright 1.62.0 (scripts/verify_hook_semantics.sh): the body runs,
        reads the unset value, and the run is relabelled skipped."""
        self.assertIn("A `test.skip` in `afterEach` / `afterAll` is worse than useless.", self.gate)
        self.assertIn("the test body **runs**", self.gate)
        self.assertIn("reported as **skipped**", self.gate)
        self.assertIn("Never put a guard in an `after` hook.", self.gate)


class TestGoldenFiguresLabelledSynthetic(unittest.TestCase):
    """`golden-examples.md` carries invented pass counts. SKILL.md's router row is where a
    reader learns that before opening it; the label was unpinned there."""

    def test_router_row_labels_the_figures(self) -> None:
        skill = SKILL_MD.read_text()
        row = [l for l in skill.split("\n") if "golden-examples.md" in l and l.strip().startswith("|")]
        self.assertTrue(row, "golden-examples.md has no router row")
        self.assertTrue(any("**All figures in it are synthetic**" in l for l in row),
                        f"the synthetic label is missing from the router row: {row}")


class TestCoverageTotalsDerived(unittest.TestCase):
    """COVERAGE.md states per-suite counts and a total. They were prose: changing 282 to
    999 passed all 282 tests. Derive them from the loader instead."""

    def test_declared_totals_match_the_collected_suite(self) -> None:
        import importlib.util
        import sys

        here = Path(__file__).resolve().parent
        cov = (here / "COVERAGE.md").read_text()
        modules = sorted(f.name for f in here.glob("test_*.py"))
        self.assertEqual(
            ["test_discover_script.py", "test_golden_scenarios.py",
             "test_llm_skill_eval.py", "test_skill_contract.py",
             "test_verify_examples_load.py"],
            modules,
            "a test module was added or removed; COVERAGE.md's table must account for it")
        total = 0
        for name in modules:
            spec = importlib.util.spec_from_file_location("_count_" + name[:-3], here / name)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
            n = unittest.defaultTestLoader.loadTestsFromModule(mod).countTestCases()
            total += n
            self.assertIn(f"| `{name}` | {n} |", cov,
                          f"COVERAGE.md does not state {n} tests for {name}")
        self.assertIn(f"| **Total** | **{total}** |", cov,
                      f"COVERAGE.md total is stale; the loader collects {total}")


class TestToolSurfaceIsNotOverbroad(unittest.TestCase):
    """`allowed-tools` is a least-privilege AUTO-APPROVAL surface: a listed pattern runs
    with no prompt. `Bash(curl*)` can POST anywhere; `Bash(npm run*)` executes any script
    in the target repo's package.json; `Bash(bash scripts/*)` is a relative wildcard that,
    from a target repository, means "run any script that repo ships"."""

    BANNED = {
        "curl*": "can POST to any host; use WebFetch or ask",
        "npm run*": "runs any script in the target repo's package.json",
        "bash scripts/*": "relative wildcard — any script in the CWD's scripts/",
        "python3 scripts/*": "relative wildcard — any script in the CWD's scripts/",
        "sh*": "arbitrary shell",
        "*": "everything",
        "agent-browser*": "click/fill/evaluate act on a live environment — the Side-Effect Gate's surface",
        "npm ci*": "runs the target repo's dependency lifecycle scripts",
        "npm install*": "runs the target repo's dependency lifecycle scripts",
    }

    def test_no_overbroad_bash_pattern(self) -> None:
        fm = frontmatter(SKILL_MD.read_text())
        line = [l for l in fm.split("\n") if l.startswith("allowed-tools:")]
        self.assertEqual(1, len(line))
        for pattern in re.findall(r"Bash\(([^)]*)\)", line[0]):
            with self.subTest(pattern=pattern):
                self.assertNotIn(pattern, self.BANNED,
                                 f"`{pattern}` is pre-approved but {self.BANNED.get(pattern)}")

    # The ban list above compares pattern STRINGS, so it cannot see what a permitted pattern
    # actually approves: `Bash(npx playwright*)` was not on it and approved
    # `npx playwright-<any npm package>` — npx downloads and runs that package — and
    # `npx playwright install --with-deps`, which installs OS packages. These run real
    # commands through the matcher instead, with ${CLAUDE_SKILL_DIR} substituted the way
    # Claude Code substitutes it.
    FORBIDDEN_COMMANDS = [
        "npx playwright-ct-react build", "npx playwrightx test", "npx playwright@latest test",
        "npx playwright install", "npx playwright install --with-deps chromium",
        "playwright install --with-deps", "playwright-cli run x",
        "curl -X POST https://example.invalid/api", "npm run deploy", "npm ci", "npm install",
        "agent-browser click @e1", "agent-browser fill @e2 hunter2", "agent-browser open https://x",
        "bash scripts/discover_e2e_needs.sh", "python3 scripts/lint_e2e_spec.py a.spec.ts",
    ]
    DOCUMENTED_COMMANDS = [
        "npx playwright test", "npx playwright test tests/e2e/checkout.spec.ts --repeat-each=10 --trace on",
        "npx playwright show-report", "npx playwright show-trace test-results/trace.zip",
        "npx playwright --version", "playwright test", "npm run test:e2e", "npm run e2e",
        "agent-browser snapshot -i", "agent-browser screenshot out.png",
        "bash ${CLAUDE_SKILL_DIR}/scripts/discover_e2e_needs.sh",
        "python3 ${CLAUDE_SKILL_DIR}/scripts/lint_e2e_spec.py tests/e2e/a.spec.ts",
    ]

    def _approved_by(self, command: str) -> list:
        fm = frontmatter(SKILL_MD.read_text())
        line = [l for l in fm.split("\n") if l.startswith("allowed-tools:")][0]
        sub = lambda s: s.replace("${CLAUDE_SKILL_DIR}", str(SKILL_DIR))
        return [p for p in re.findall(r"Bash\(([^)]*)\)", line)
                if fnmatch.fnmatchcase(sub(command), sub(p))]

    def test_forbidden_commands_are_not_pre_approved(self) -> None:
        for cmd in self.FORBIDDEN_COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertEqual([], self._approved_by(cmd),
                                 f"`{cmd}` runs without a prompt")

    def test_documented_commands_are_still_pre_approved(self) -> None:
        for cmd in self.DOCUMENTED_COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertTrue(self._approved_by(cmd), f"`{cmd}` would now prompt")

    def test_the_skill_own_scripts_are_still_runnable(self) -> None:
        """Anti-vacuity and the usability half: narrowing must not strip the entries the
        skill's own documented commands need."""
        fm = frontmatter(SKILL_MD.read_text())
        patterns = re.findall(r"Bash\(([^)]*)\)", fm)
        for needed in ("python3 ${CLAUDE_SKILL_DIR}/scripts/lint_e2e_spec.py*",
                       "bash ${CLAUDE_SKILL_DIR}/scripts/discover_e2e_needs.sh*"):
            self.assertIn(needed, patterns,
                          f"the skill documents a command that nothing pre-approves: {needed}")


if __name__ == "__main__":
    unittest.main()
