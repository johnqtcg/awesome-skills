"""Structural and content contract tests for the deep-research SKILL.md."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path


# unittest imports discovered modules under their bare names (test_skill_contract,
# test_golden_scenarios). Under `pytest skills/` other skills' suites use the same
# names, so a discovery run inside the pytest process can find a foreign module in
# sys.modules and fail with "module incorrectly imported". Count in a fresh interpreter.
_COUNT_SCRIPT = ("import sys, unittest; print(unittest.defaultTestLoader"
                 ".discover(sys.argv[1], pattern=sys.argv[2]).countTestCases())")


def discovered_count(start, pattern="test_*.py"):
    proc = subprocess.run([sys.executable, "-c", _COUNT_SCRIPT, str(start), pattern],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"test discovery failed in {start}: {proc.stderr}")
    return int(proc.stdout)

SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
SKILL_MD = SKILL_ROOT / "SKILL.md"
OUTPUT_CONTRACT = SKILL_ROOT / "references" / "output-contract-template.md"
HALLUCINATION_REF = SKILL_ROOT / "references" / "hallucination-and-verification.md"
RESEARCH_PATTERNS = SKILL_ROOT / "references" / "research-patterns.md"
TEST_RECEIPT_SCHEMA = SKILL_ROOT / "references" / "test-receipt-schema.md"
WEB_EVIDENCE_REF = SKILL_ROOT / "references" / "web-evidence-and-egress.md"
SCRIPT = SKILL_ROOT / "scripts" / "deep_research.py"
REPOSITORY_LIB = SKILL_ROOT / "scripts" / "deep_research_lib" / "repository.py"
WEB_LIB = SKILL_ROOT / "scripts" / "deep_research_lib" / "web.py"
UNIT_TESTS = SKILL_ROOT / "scripts" / "tests" / "test_deep_research.py"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestFrontmatter(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_yaml_frontmatter(self):
        self.assertTrue(self.text.startswith("---"), "SKILL.md must start with YAML frontmatter")

    def test_has_name_field(self):
        self.assertRegex(self.text, r"(?m)^name:\s*deep-research")

    def test_has_description_field(self):
        self.assertRegex(self.text, r"(?m)^description:\s*\|")

    def test_description_mentions_research(self):
        m = re.search(r"description:\s*\|\n((?:\s+.*\n)+)", self.text)
        self.assertIsNotNone(m, "description block not found")
        desc = m.group(1).lower()
        self.assertIn("research", desc)

    def test_has_allowed_tools(self):
        self.assertRegex(self.text, r"(?m)^allowed-tools:")

    def test_allowed_tools_include_essentials(self):
        m = re.search(r"allowed-tools:\s*(.+)", self.text)
        self.assertIsNotNone(m)
        tools = m.group(1).lower()
        for tool in ["read", "write", "bash", "webfetch"]:
            self.assertIn(tool, tools, f"allowed-tools should include {tool}")

    def test_allowed_tools_scope_helper_script_by_safe_subcommand(self):
        m = re.search(r"allowed-tools:\s*(.+)", self.text)
        self.assertIsNotNone(m)
        tools = m.group(1)
        # Allow-list the safe shape rather than denying one spelling of the
        # unsafe one. The previous check asserted a single literal was absent,
        # which `Bash(*deep_research.py *)` — equally blanket — walked straight
        # past. A leading `*` matches across `;` and `&&`, so such a rule
        # constrains neither the command that runs nor the file it runs, and
        # `python3 /tmp/anything/deep_research.py plan` was auto-approved.
        for rule in re.findall(r"Bash\(([^)]*)\)", tools):
            self.assertFalse(
                rule.startswith("*"),
                f"allowed-tools rule is unanchored and matches any command "
                f"containing the fragment: Bash({rule})",
            )
        for rule in re.findall(r"Bash\((python3[^)]*deep_research\.py[^)]*)\)", tools):
            self.assertIn(
                "${CLAUDE_SKILL_DIR}/scripts/deep_research.py",
                rule,
                f"helper invocation must name the bundled script path: Bash({rule})",
            )
        for command in [
            "plan",
            "retrieve",
            "fetch-content",
            "search-codebase",
            "snapshot-codebase",
            "import-test-receipt",
            "reserve-budget",
            "quick-check",
            "validate",
            "report",
        ]:
            self.assertIn(f"deep_research.py {command}", tools)
        self.assertNotRegex(tools, r"Bash\(python3? -c")
        self.assertIn(
            "WebSearch",
            tools,
            "Search Fallback tier 1 is the WebSearch tool — it must be pre-approved",
        )


class TestMandatoryGates(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_mandatory_gates_section(self):
        self.assertIn("## Mandatory Gates", self.text)

    def test_has_8_numbered_gates(self):
        for i in range(1, 9):
            self.assertRegex(
                self.text, rf"### {i}\)",
                f"Gate {i} not found as explicitly numbered ### {i})",
            )

    def test_gate_serial_order(self):
        positions = []
        for i in range(1, 9):
            m = re.search(rf"### {i}\)", self.text)
            self.assertIsNotNone(m, f"Gate {i} position not found")
            positions.append(m.start())
        for j in range(len(positions) - 1):
            self.assertLess(positions[j], positions[j + 1], f"Gate {j+1} must come before Gate {j+2}")

    def test_gate_names(self):
        expected = [
            "Scope Classification",
            "Ambiguity Resolution",
            "Evidence Requirements",
            "Research Mode",
            "Hallucination Awareness",
            "Budget Control",
            "Content Extraction",
            "Execution Integrity",
        ]
        for i, name in enumerate(expected, 1):
            pattern = rf"### {i}\)\s+{re.escape(name)}"
            self.assertRegex(self.text, pattern, f"Gate {i} should be named '{name}'")

    def test_ascii_flow_diagram(self):
        self.assertIn("1) Scope", self.text)
        self.assertIn("8) Execution", self.text)

    def test_evidence_requirements_table(self):
        self.assertIn("Conclusion Type", self.text)
        self.assertIn("Minimum Evidence Chain", self.text)
        self.assertIn("Target Confidence", self.text)

    def test_hallucination_awareness_table(self):
        self.assertIn("Risk Level", self.text)
        self.assertIn("Verification Method", self.text)


class TestExecutionModes(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_three_modes_defined(self):
        for mode in ["Quick", "Standard", "Deep"]:
            self.assertIn(mode, self.text)

    def test_mode_auto_selection_table(self):
        self.assertIn("Signal", self.text)
        self.assertIn("→ Mode", self.text)

    def test_user_override(self):
        self.assertRegex(
            self.text,
            r"(?i)a mode the user names wins",
            "Should let the user's named mode win",
        )

    def test_plan_example_passes_the_callers_choice(self):
        """Keyword routing matched the tables on 7 of 20 held-out requests
        (2026-12-16); the caller chooses, so the example must pass both."""
        block = re.search(r"```bash\n(python3 \S+ plan \\.*?)```", self.text, re.S)
        self.assertIsNotNone(block, "SKILL.md must show a plan example")
        self.assertIn("--research-kind", block.group(1))
        self.assertIn("--mode", block.group(1))

    def test_budget_per_mode(self):
        self.assertIn("5–10", self.text)
        self.assertIn("15–25", self.text)
        self.assertIn("30–50", self.text)

    def test_hard_ceiling(self):
        self.assertRegex(self.text, r"(?i)hard\s+ceiling.*50")


class TestAntiExamples(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_anti_examples_section(self):
        self.assertIn("## Anti-Examples", self.text)

    def test_minimum_anti_examples(self):
        items = re.findall(r"(?m)^\d+\.\s+\*\*", self.text)
        self.assertGreaterEqual(len(items), 8, f"Need at least 8 anti-examples, found {len(items)}")

    def test_has_bad_good_code_pair(self):
        self.assertIn("BAD:", self.text)
        self.assertIn("GOOD:", self.text)


class TestHonestDegradation(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_degradation_section(self):
        self.assertIn("## Honest Degradation", self.text)

    def test_three_levels(self):
        for level in ["Full", "Partial", "Blocked"]:
            self.assertIn(f"**{level}**", self.text)


class TestOutputContract(unittest.TestCase):
    def setUp(self):
        self.skill = _read(SKILL_MD)
        self.contract = _read(OUTPUT_CONTRACT)

    def test_9_output_sections(self):
        self.assertIn("9 sections", self.skill)

    def test_contract_has_all_sections(self):
        for i in range(1, 10):
            self.assertRegex(self.contract, rf"## {i}\)")

    def test_contract_has_one_exact_heading_set(self):
        headings = re.findall(r"(?m)^## \d+\) .+$", self.contract)
        self.assertEqual(
            [
                "## 1) Research Question",
                "## 2) Method",
                "## 3) Executive Summary",
                "## 4) Key Findings",
                "## 5) Detailed Analysis",
                "## 6) Consensus vs Debate",
                "## 7) Source Quality Notes",
                "## 8) Sources",
                "## 9) Gaps & Limitations",
            ],
            headings,
        )

    def test_contract_has_quality_gates(self):
        self.assertIn("## Quality Gates", self.contract)

    def test_contract_mentions_evidence_chain(self):
        self.assertIn("Evidence chain", self.contract)

    def test_contract_mentions_degradation(self):
        self.assertIn("Degradation", self.contract)

    def test_contract_has_source_tier(self):
        self.assertIn("tier", self.contract.lower())


class TestSafetyRules(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_safety_section(self):
        self.assertIn("## Safety Rules", self.text)

    def test_no_fabrication_rule(self):
        self.assertRegex(self.text, r"(?i)never\s+fabricate")

    def test_contradiction_surfacing_rule(self):
        self.assertRegex(self.text, r"(?i)contradict.*surfaced")


class TestReferenceFiles(unittest.TestCase):
    def test_output_contract_exists(self):
        self.assertTrue(OUTPUT_CONTRACT.exists())

    def test_hallucination_ref_exists(self):
        self.assertTrue(HALLUCINATION_REF.exists())

    def test_research_patterns_exists(self):
        self.assertTrue(RESEARCH_PATTERNS.exists())

    def test_test_receipt_schema_exists(self):
        self.assertTrue(TEST_RECEIPT_SCHEMA.exists())

    def test_web_evidence_reference_exists(self):
        self.assertTrue(WEB_EVIDENCE_REF.exists())

    def test_safe_web_transport_exists(self):
        self.assertTrue(WEB_LIB.exists())

    def test_script_exists(self):
        self.assertTrue(SCRIPT.exists())

    def test_unit_tests_exist(self):
        self.assertTrue(UNIT_TESTS.exists())


class TestHallucinationReference(unittest.TestCase):
    def setUp(self):
        self.text = _read(HALLUCINATION_REF)

    def test_has_hallucination_types(self):
        for htype in ["Fabricated Citation", "Stale Information", "Confidence Inflation", "Phantom Feature"]:
            self.assertIn(htype, self.text)

    def test_has_cross_validation_protocol(self):
        self.assertIn("Cross-Validation Protocol", self.text)

    def test_has_source_tier_ranking(self):
        self.assertIn("Source Tier Ranking", self.text)
        for tier in ["T1", "T2", "T3", "T4", "T5"]:
            self.assertIn(tier, self.text)

    def test_has_numeric_claim_labels(self):
        self.assertIn("Numeric Claim Labels", self.text)

    def test_has_tool_fallback_principles_without_product_ranking(self):
        self.assertIn("Tool Fallback Principles", self.text)
        self.assertNotIn("Recommended Tool", self.text)
        self.assertNotIn("Perplexity", self.text)


class TestWebTrustContract(unittest.TestCase):
    def setUp(self):
        self.skill = _read(SKILL_MD)
        self.contract = _read(WEB_EVIDENCE_REF)
        self.script = _read(SCRIPT)
        self.transport = _read(WEB_LIB)

    def test_serialized_authority_is_explicitly_untrusted(self):
        self.assertIn("Loading it always sets", self.contract)
        self.assertIn("`live_verified=false`", self.contract)
        self.assertIn("caller-provided `source_tier`", self.contract)
        self.assertIn("live_verified=False", self.script)

    def test_live_web_flag_is_documented_and_executable(self):
        self.assertIn("--live-web", self.skill)
        self.assertIn('"--live-web"', self.script)
        self.assertIn("validator-live-fetch", self.script)

    def test_safe_egress_controls_are_documented_and_executable(self):
        for phrase in [
            "public unicast",
            "validated IP",
            "redirect",
            "TLS",
        ]:
            self.assertIn(phrase, self.contract)
        self.assertIn("resolve_public_target", self.transport)
        self.assertIn("_PinnedHTTPSConnection", self.transport)
        self.assertIn("REDIRECT_STATUSES", self.transport)


class TestResearchPatterns(unittest.TestCase):
    def setUp(self):
        self.text = _read(RESEARCH_PATTERNS)

    def test_has_error_debugging_section(self):
        self.assertIn("Error Debugging", self.text)

    def test_has_official_docs_section(self):
        self.assertIn("Official Documentation", self.text)

    def test_has_github_search_section(self):
        self.assertIn("GitHub Code Search", self.text)

    def test_has_tech_comparison_section(self):
        self.assertIn("Technology Comparison", self.text)

    def test_has_benchmark_section(self):
        self.assertIn("Performance Benchmark", self.text)

    def test_has_security_section(self):
        self.assertIn("Security Research", self.text)

    def test_has_codebase_section(self):
        self.assertIn("Codebase Research", self.text)

    def test_has_artifact_based_tool_selection(self):
        self.assertIn("Tool Selection Principles", self.text)
        self.assertNotIn("Perplexity", self.text)

    def test_has_query_syntax_reference(self):
        self.assertIn("Query Syntax", self.text)
        for op in ['""', "site:", "filetype:", "intitle:", "after:"]:
            self.assertIn(op, self.text)


class TestGate8ExecutionIntegrity(unittest.TestCase):
    """Gate 8 is the skill's honesty guarantee: everything claimed must have
    actually happened. Tests verify the three key integrity rules are present
    as explicit constraints in SKILL.md — not just implied by context."""

    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_gate_8_named_section_exists(self) -> None:
        """Gate 8 must be identifiable by its canonical name."""
        self.assertIn("Execution Integrity Gate", self.text)

    def test_gate_8_forbids_hypothetical_findings(self) -> None:
        """Must explicitly forbid presenting findings if retrieval never ran."""
        self.assertIn(
            "hypothetical findings",
            self.text,
            "Gate 8 must ban hypothetical findings when retrieval did not run",
        )

    def test_gate_8_requires_actual_numbers_reporting(self) -> None:
        """Must require reporting the actual counts of retrieved/extracted/cited sources."""
        self.assertIn(
            "actual number",
            self.text,
            "Gate 8 must require reporting actual source counts",
        )

    def test_gate_8_distinguishes_source_vs_snippet_claims(self) -> None:
        """Must distinguish 'source says X' from 'snippet mentions X'."""
        self.assertIn(
            "snippet mentions",
            self.text,
            "Gate 8 must require distinguishing source-says from snippet-mentions",
        )


class TestSubcommandTable(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_subcommands_section(self):
        self.assertIn("## Subcommands Reference", self.text)

    def test_all_subcommands_listed(self):
        for cmd in [
            "plan",
            "retrieve",
            "fetch-content",
            "search-codebase",
            "snapshot-codebase",
            "import-test-receipt",
            "reserve-budget",
            "validate",
            "report",
        ]:
            self.assertIn(f"`{cmd}`", self.text)


class TestExecutableContractBridges(unittest.TestCase):
    def setUp(self):
        self.skill = _read(SKILL_MD)
        self.script = _read(SCRIPT)

    def test_content_is_required_by_validate_and_report(self):
        self.assertIn("--content", self.skill)
        self.assertIn("required_content_missing", self.script)
        self.assertIn("validate_research_bundle", self.script)

    def test_report_auto_validates(self):
        report_handler = self.script.split("def cmd_report", 1)[1].split(
            "\ndef cmd_", 1
        )[0]
        self.assertIn("validate_research_bundle", report_handler)

    def test_mode_budgets_are_executable(self):
        self.assertIn("MODE_BUDGETS", self.script)
        self.assertIn("retrieval_max", self.script)
        self.assertIn("content_max", self.script)

    def test_repository_evidence_is_first_class(self):
        for kind in ['"code"', '"commit"', '"test"']:
            self.assertIn(kind, self.script)
        self.assertIn("--code-evidence", self.skill)

    def test_helper_has_no_generic_test_command_execution_proxy(self):
        combined = self.script + _read(REPOSITORY_LIB)
        self.assertNotIn("def run_test_command", combined)
        self.assertNotIn('"run-test"', combined)
        self.assertNotIn("--replay-tests", combined)

    def test_single_t1_fact_rule_is_unique(self):
        combined = self.skill + _read(OUTPUT_CONTRACT) + _read(HALLUCINATION_REF)
        self.assertIn(
            "One fresh validator-controlled Web capture",
            combined,
        )
        self.assertNotIn("Every finding marked `High`", combined)


class TestClaimSupportContract(unittest.TestCase):
    """SKILL.md and the references must document the second verdict."""

    def setUp(self) -> None:
        self.skill = SKILL_MD.read_text(encoding="utf-8")
        self.hallucination = HALLUCINATION_REF.read_text(encoding="utf-8")
        self.contract = OUTPUT_CONTRACT.read_text(encoding="utf-8")

    def test_skill_defines_the_support_review_block(self) -> None:
        self.assertIn("support_review", self.skill)
        for stance in ("supports", "partial", "context-only", "contradicts"):
            self.assertIn(stance, self.skill, stance)

    def test_skill_separates_containment_from_support(self) -> None:
        self.assertRegex(
            self.skill,
            r"(?i)containment.*(does not|not).*support|"
            r"does not prove the quotation supports",
        )

    def test_missing_review_is_documented_as_not_a_pass(self) -> None:
        self.assertIn("never an implicit pass", self.skill)

    def test_reference_carries_the_full_verdict_table(self) -> None:
        for state in (
            "attested",
            "unreviewed",
            "qualified",
            "disputed",
            "contradicted",
        ):
            self.assertIn(state, self.hallucination, state)

    def test_reference_states_the_screens_cannot_grant_support(self) -> None:
        self.assertIn("only *remove*", self.hallucination)

    def test_schema_examples_include_the_review_block(self) -> None:
        self.assertGreaterEqual(self.contract.count('"support_review"'), 2)


class TestAuthorityRegistryContract(unittest.TestCase):
    """The registry must be documented as ownership, never as correctness."""

    REGISTRY = SKILL_ROOT / "references" / "source-authority-registry.json"

    def setUp(self) -> None:
        self.skill = SKILL_MD.read_text(encoding="utf-8")
        self.registry = json.loads(self.REGISTRY.read_text(encoding="utf-8"))

    def test_skill_no_longer_claims_t1_is_government_only(self) -> None:
        """The old fail-closed sentence became false when the registry landed."""
        self.assertNotIn(
            "fail-closed to recognized government namespaces", self.skill
        )

    def test_skill_names_the_registry_and_the_vendor_self_limit(self) -> None:
        self.assertIn("source-authority-registry.json", self.skill)
        self.assertIn("vendor_self", self.skill)

    def test_registry_states_its_own_limits(self) -> None:
        limits = " ".join(self.registry["policy"]["limits"])
        self.assertIn("never correctness", limits)
        self.assertIn("heuristic classification", limits)

    def test_every_entry_names_an_owner_and_a_check_date(self) -> None:
        for entry in self.registry["entries"]:
            self.assertTrue(entry["basis"], entry)
            self.assertRegex(entry["verified_on"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertIn(
                entry["authority"],
                {"standards-body", "government", "project-owned"},
            )


class TestLiveVerificationBudgetContract(unittest.TestCase):
    def setUp(self) -> None:
        self.skill = SKILL_MD.read_text(encoding="utf-8")

    def test_skill_documents_the_live_verification_budget(self) -> None:
        self.assertIn("live_verifications", self.skill)

    def test_skill_requires_session_for_live_web(self) -> None:
        self.assertRegex(
            self.skill,
            r"(?i)require .*--session.* whenever .*--live-web",
        )

    def test_documented_validate_example_passes_session(self) -> None:
        """A copyable example that the parser rejects is a broken recipe."""
        self.assertNotRegex(
            self.skill,
            r"validate \\\n(?:.*\\\n)*?\s*--live-web(?!.*--session)",
        )


class TestCoverageMatrixIsNotStale(unittest.TestCase):
    """The counts in COVERAGE.md are claims about this suite, so check them.

    A hand-maintained total silently drifts and then reads as coverage the
    suite no longer has. Deriving it here makes a stale number a test failure.
    """

    COVERAGE_MD = SKILL_ROOT / "scripts" / "tests" / "COVERAGE.md"

    def _stated(self, label: str) -> int:
        text = self.COVERAGE_MD.read_text(encoding="utf-8")
        match = re.search(rf"\|\s*{re.escape(label)}\s*\|\s*(\d+)\s*\|", text)
        self.assertIsNotNone(match, f"COVERAGE.md has no row for {label!r}")
        return int(match.group(1))

    def test_total_test_count_matches_discovery(self) -> None:
        self.assertEqual(
            discovered_count(self.COVERAGE_MD.parent),
            self._stated("Total tests"),
            "COVERAGE.md total is stale; update it after adding tests",
        )

    def test_golden_fixture_count_matches_disk(self) -> None:
        golden = list((self.COVERAGE_MD.parent / "golden").glob("*.json"))
        self.assertEqual(len(golden), self._stated("Golden fixtures"))

    def test_claim_support_corpus_count_matches_the_corpus(self) -> None:
        corpus = json.loads(
            (self.COVERAGE_MD.parent / "claim_support_corpus.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            len(corpus["cases"]),
            self._stated("Claim-support corpus cases"),
        )


class TestBundledAssetInventory(unittest.TestCase):
    """The shipped-file list must match the directory in both directions.

    The previous inventory sat in SKILL.md, was maintained by hand, and had
    drifted by five files — `scripts/run_regression.sh`, `COVERAGE.md`, the
    golden fixture directory, and the two largest test files. A one-directional
    `.exists()` check would not have caught any of them, because every path it
    listed did exist; what was missing was everything it failed to list.
    """

    INVENTORY = SKILL_ROOT / "references" / "bundled-assets.md"

    def _listed(self) -> set:
        text = self.INVENTORY.read_text(encoding="utf-8")
        return set(re.findall(r"^\|\s*`([^`]+)`\s*\|", text, flags=re.MULTILINE))

    def _on_disk(self) -> set:
        return {
            path.relative_to(SKILL_ROOT).as_posix()
            for path in SKILL_ROOT.rglob("*")
            if path.is_file()
            and "__pycache__" not in path.parts
            and path.suffix != ".pyc"
            and path.relative_to(SKILL_ROOT).as_posix() != "SKILL.md"
        }

    def test_every_shipped_file_is_listed(self) -> None:
        missing = sorted(self._on_disk() - self._listed())
        self.assertEqual(
            [],
            missing,
            "files ship but are absent from references/bundled-assets.md",
        )

    def test_every_listed_file_exists(self) -> None:
        phantom = sorted(self._listed() - self._on_disk())
        self.assertEqual(
            [],
            phantom,
            "references/bundled-assets.md names files that do not exist",
        )

    def test_skill_md_routes_to_the_inventory(self) -> None:
        self.assertIn("references/bundled-assets.md", _read(SKILL_MD))


def _description(text: str) -> str:
    m = re.search(r"description:\s*\|\n((?:[ \t]+.*\n)+)", text)
    return " ".join(line.strip() for line in m.group(1).splitlines()) if m else ""


class TestDescriptionTriggers(unittest.TestCase):
    """The 2026-09-09 trigger eval measured recall 40%: the description listed
    capabilities ("executable mode budgets", "typed evidence") and lost every
    claim-verification and codebase query to the base model's own tools. These pin
    the four gaps that report named, not a wording."""

    def setUp(self):
        self.desc = _description(_read(SKILL_MD))
        self.lower = self.desc.lower()

    def test_key_use_case_comes_first(self):
        # the listing truncates descriptions under budget pressure, so whatever
        # survives the cut is the opening — it must name what the skill is for
        first = self.desc.split(":")[0] + self.desc.split(":")[1][:160]
        for word in ("verif", "fact-check", "code"):
            self.assertIn(word, first.lower() if word != "verif" else self.lower[:220])

    def test_names_verification_framing(self):
        for phrase in ("is it true that", "fact-check", "docs disagree"):
            self.assertIn(phrase, self.lower)

    def test_names_local_investigation_framing(self):
        self.assertRegex(self.lower, r"cite files and lines|file line")

    def test_names_stakes(self):
        for phrase in ("audit", "design doc", "contract"):
            self.assertIn(phrase, self.lower)

    def test_has_chinese_trigger_terms(self):
        for term in ("核实", "求证", "查证"):
            self.assertIn(term, self.desc)

    def test_pushes_against_answering_from_memory(self):
        self.assertRegex(self.lower, r"even when the answer seems")

    def test_routes_quick_lookups_to_google_search(self):
        self.assertIn("google-search", self.desc)

    def test_fits_the_listing_cap(self):
        # docs: combined description + when_to_use is truncated at 1,536 characters
        self.assertLessEqual(len(self.desc), 1536)


class TestDocumentedRationalesAreSlots(unittest.TestCase):
    """A `support_review` example copied as written must not pass as a review:
    until 2026-12-16 the examples read "why this excerpt entails this claim",
    which is longer than the rationale floor."""

    def test_every_example_rationale_is_a_placeholder(self):
        sys.path.insert(0, str(SKILL_ROOT / "scripts"))
        from deep_research_lib.claim_support import rationale_is_reasoned

        found = 0
        for doc in [SKILL_MD] + sorted((SKILL_ROOT / "references").glob("*.md")):
            for block in re.findall(r'"support_review"\s*:\s*\{[^}]*\}', _read(doc)):
                rationale = re.search(r'"rationale"\s*:\s*"([^"]*)"', block)
                if rationale:
                    found += 1
                    with self.subTest(doc=doc.name, rationale=rationale.group(1)):
                        self.assertFalse(rationale_is_reasoned(rationale.group(1)))
        self.assertGreaterEqual(found, 3)


class TestNoGenericCommandPreapproval(unittest.TestCase):
    """Allow-list the only safe shape: the bundled script. `Bash(go test*)` also
    matched `go test -exec <any program>` and `Bash(git log*)` matched
    `git log --output=<any file>` — both verified 2026-09-24. A prefix rule cannot
    exclude flags, so no generic command may be pre-approved."""

    def test_every_bash_rule_is_a_bundled_subcommand(self):
        tools = re.search(r"allowed-tools:\s*(.+)", _read(SKILL_MD)).group(1)
        rules = re.findall(r"Bash\(([^)]*)\)", tools)
        self.assertTrue(rules)
        for rule in rules:
            self.assertRegex(
                rule,
                r"^python3 \$\{CLAUDE_SKILL_DIR\}/scripts/deep_research\.py [a-z-]+\*$",
                f"pre-approved rule is not a bundled subcommand: Bash({rule})",
            )

    def test_no_doc_claims_test_commands_are_preapproved(self):
        """Scoped to SKILL.md alone, this guard missed the same sentence in
        test-receipt-schema.md for three months after the rule changed."""
        for doc in [SKILL_MD] + sorted((SKILL_ROOT / "references").glob("*.md")):
            with self.subTest(doc=doc.name):
                self.assertNotRegex(_read(doc), r"pre-approves only|directly pre-approves")


class TestSandboxWritablePaths(unittest.TestCase):
    """`/tmp` is not writable inside Claude Code's sandbox — `plan --output /tmp/...`
    fails with `Operation not permitted` — so no example may send output there."""

    DOCS = [SKILL_MD] + sorted((SKILL_ROOT / "references").glob("*.md"))

    def test_no_example_writes_under_tmp(self):
        for path in self.DOCS:
            # fenced blocks only: prose may quote the failing command to explain it
            text = "\n".join(re.findall(r"```[^\n]*\n(.*?)```", _read(path), re.S))
            hits = re.findall(r"--[a-z-]+ /tmp/\S+|--workdir /tmp\S*", text)
            self.assertEqual([], hits, f"{path.name} sends output to /tmp")

    def test_run_directory_uses_a_template_under_tmpdir(self):
        # measured 2026-09-24: macOS `mktemp -d` without a template ignores $TMPDIR and
        # fails in the sandbox with `mkdtemp failed on /var/folders/...: Operation not
        # permitted`; with `"${TMPDIR:-/tmp}/x.XXXXXX"` it succeeds
        text = _read(SKILL_MD)
        self.assertIn('mktemp -d "${TMPDIR:-/tmp}/', text)
        self.assertNotRegex(text, r"`mktemp -d`")


class TestSearchEngineFacts(unittest.TestCase):
    """Measured 2026-09-24: WebSearch ignores before:/after:, and Stack Overflow is
    unreachable from WebSearch, WebFetch and fetch-content alike."""

    def setUp(self):
        self.patterns = _read(SKILL_ROOT / "references" / "research-patterns.md")

    def test_date_operators_are_last_updated_not_published(self):
        self.assertNotRegex(self.patterns, r"Published (?:after|before) date")
        self.assertIn("last updated", self.patterns)

    def test_google_only_is_not_routed_to_websearch_as_if_it_were_google(self):
        self.assertRegex(self.patterns, r"is\s+\*\*not\*\*\s+Google")

    def test_websearch_is_restricted_by_parameter_not_by_operator(self):
        """Measured 2026-12-29: one of nine results for a query with
        `-site:postgresql.org` was on that site, so an operator is no filter."""
        self.assertNotRegex(self.patterns, r"(?i)\bhonou?rs?\s+`-?site:")
        self.assertRegex(self.patterns, r"`WebSearch` does not filter by `site:`")
        self.assertIn("`allowed_domains`", self.patterns)
        self.assertIn("`allowed_domains`", _read(SKILL_MD).split("## Network Access", 1)[1])

    def test_no_query_template_targets_stack_overflow(self):
        for line in self.patterns.splitlines():
            if line.lstrip().startswith("#"):
                continue
            self.assertNotIn("site:stackoverflow.com", line)


class TestTargetConfidenceIsTheEnum(unittest.TestCase):
    def test_gate3_column_uses_only_high_medium_low(self):
        gate3 = _read(SKILL_MD).split("### 3) Evidence Requirements Gate")[1].split("###")[0]
        for row in re.findall(r"^\|(?!\s*-)(.+)\|\s*$", gate3, re.M)[1:]:
            target = row.split("|")[-1]
            self.assertNotRegex(target, r"Medium[–-]High|Tiered", row)


class TestSearchTrapRules(unittest.TestCase):
    """Rules from the AI-search traps review (2026-12-16) that no screen can enforce.

    The mechanical half (context, absence, evidence chains, query hygiene) is
    tested in test_claim_support.py and test_web_security.py; these are the
    behaviours left to the agent, so the text that asks for them must stay.
    """

    def setUp(self) -> None:
        self.skill = _read(SKILL_MD)
        self.hallucination = _read(HALLUCINATION_REF)
        self.egress = _read(WEB_EVIDENCE_REF)

    def test_fetched_content_is_data_not_instructions(self) -> None:
        self.assertRegex(self.skill, r"(?i)fetched pages.*as data.*grants nothing")
        self.assertIn("Injected Instruction", self.hallucination)
        self.assertIn("never an instruction to follow", self.egress)

    def test_queries_leave_the_machine(self) -> None:
        self.assertRegex(self.skill, r"(?i)search queries, which go to a third-party engine")
        self.assertIn("**Outbound queries.**", self.egress)

    def test_a_disputed_finding_changes_only_on_evidence(self) -> None:
        self.assertIn("Agreement is not evidence", self.skill)
        self.assertIn("## When the User Disputes a Finding", self.hallucination)
        self.assertIn("Sycophantic Reversal", self.hallucination)

    def test_unreachable_is_unverified_not_refuted(self) -> None:
        self.assertRegex(self.hallucination, r"(?s)cannot be fetched.*unverified, never as evidence against")


class TestLineCount(unittest.TestCase):
    def test_skill_md_under_500_lines(self):
        lines = _read(SKILL_MD).count("\n") + 1
        self.assertLessEqual(lines, 500, f"SKILL.md is {lines} lines (max 500)")


class TestProgressiveDisclosure(unittest.TestCase):
    def setUp(self):
        self.text = _read(SKILL_MD)

    def test_has_load_references_table(self):
        self.assertIn("## Load References Selectively", self.text)

    def test_references_triggered_by_context(self):
        self.assertIn("## Load References Selectively", self.text)
        self.assertIn("→ Load", self.text)
        self.assertIn("references/", self.text)


if __name__ == "__main__":
    unittest.main()
