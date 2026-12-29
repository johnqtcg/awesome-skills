import fnmatch
import re
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"
RUNNER = SKILL_DIR / "scripts" / "run_regression.sh"
COVERAGE = SKILL_DIR / "scripts" / "tests" / "COVERAGE.md"
REPO_ROOT = SKILL_DIR.parents[1]
# Layers of the awesome-skills repository that an installed copy of the skill does not have. One of
# them is enough: a repository that lost evaluate/ must fail the tests that read it, not skip them.
IN_REPOSITORY = any(
    (REPO_ROOT / path).exists()
    for path in (
        "rationale/systematic-debugging",
        "evaluate/systematic-debugging-skill-eval-report.md",
        "bestpractice/Fundamentals.md",
    )
)


def frontmatter(text: str) -> str:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise AssertionError("missing yaml frontmatter")
    return match.group(1)


def bash_grants(skill: str) -> list:
    """The `Bash(...)` patterns of `allowed-tools`."""
    line = re.search(r"^allowed-tools:(.*)$", frontmatter(skill), re.MULTILINE).group(1)
    return re.findall(r"\bBash\((.*?)\)(?=\s*(?:,|$))", line)


def pre_approved(command: str, grants: list) -> bool:
    """Claude Code compares a grant with the literal command text: `*` stands for any text, and a
    trailing ` *` also covers the command without arguments."""
    return any(
        fnmatch.fnmatchcase(command, grant) or (grant.endswith(" *") and command == grant[:-2])
        for grant in grants
    )


class TestFrontmatter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.fm = frontmatter(cls.skill).lower()

    def test_name_is_correct(self) -> None:
        self.assertIn("name: systematic-debugging", self.fm)

    def test_description_has_debugging_triggers(self) -> None:
        for keyword in [
            "debugging",
            "diagnosing",
            "root cause",
            "flaky",
            "race condition",
            "performance regression",
            "build failure",
        ]:
            self.assertIn(keyword, self.fm)

    def test_skill_md_stays_within_progressive_disclosure_limit(self) -> None:
        lines = self.skill.count("\n")
        self.assertLessEqual(lines, 500, f"SKILL.md too long: {lines} lines")


class TestMandatoryGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()

    def test_gate_section_exists(self) -> None:
        self.assertIn("## Mandatory Gates", self.skill)

    def test_all_five_gates_exist(self) -> None:
        for gate in [
            "Root Cause Gate",
            "Evidence Gate",
            "Hypothesis Discipline Gate",
            "Fix Attempt Gate",
            "Reporting Integrity Gate",
        ]:
            self.assertIn(gate, self.skill)


class TestQualityScorecard(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()

    def test_scorecard_section_exists(self) -> None:
        self.assertIn("## Quality Scorecard", self.skill)

    def test_scorecard_tiers_exist(self) -> None:
        for tier in ["### Critical", "### Standard", "### Hygiene"]:
            self.assertIn(tier, self.skill)

    def test_scorecard_ids_exist(self) -> None:
        for item in ["C1", "C2", "C3", "C4", "S1", "S2", "S3", "S4", "S5", "S6", "H1", "H2", "H3", "H4"]:
            self.assertIn(item, self.skill)

    def test_scorecard_output_json_exists(self) -> None:
        self.assertIn('"scorecard"', self.skill)
        self.assertIn('"overall": "PASS|FAIL"', self.skill)


class TestAntiExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.ref = (REFS_DIR / "bad-good-debugging-reports.md").read_text()

    def test_skill_anti_example_section_exists(self) -> None:
        self.assertIn("## Anti-Examples - BAD / GOOD Debugging Reports", self.skill)

    def test_skill_lists_all_anti_example_categories(self) -> None:
        for item in [
            "symptom presented as root cause",
            "guessed fix without reproduction",
            "sleep/retry used to hide a race",
            "performance fix without profiling",
            "missing boundary evidence",
            "bundled fixes destroying attribution",
            "repeated failed fixes without questioning architecture",
        ]:
            self.assertIn(item, self.skill.lower())

    def test_reference_has_seven_bad_good_pairs(self) -> None:
        self.assertGreaterEqual(self.ref.count("BAD:"), 7)
        self.assertGreaterEqual(self.ref.count("GOOD:"), 7)


class TestSelectiveLoading(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()

    def test_selective_loading_section_exists(self) -> None:
        self.assertIn("## Load References Selectively", self.skill)

    def test_all_reference_conditions_exist(self) -> None:
        for ref in [
            "root-cause-tracing.md",
            "defense-in-depth.md",
            "condition-based-waiting.md",
            "bug-type-strategies.md",
            "scope-and-severity.md",
            "safety-and-authorization.md",
            "output-contract-template.md",
            "debugging-report-scorecard.md",
            "bad-good-debugging-reports.md",
        ]:
            self.assertIn(ref, self.skill)


class TestOutputContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.contract = (REFS_DIR / "output-contract-template.md").read_text()

    def test_output_contract_section_exists(self) -> None:
        self.assertIn("## Output Contract (Required)", self.skill)

    def test_output_contract_has_nine_sections(self) -> None:
        for section in [
            "1. Triage",
            "2. Reproduction",
            "3. Evidence Collected",
            "4. Hypothesis Log",
            "5. Root Cause",
            "6. Fix Plan and Change",
            "7. Verification",
            "8. Residual Risk and Follow-ups",
            "9. Scorecard",
        ]:
            self.assertIn(section, self.contract)

    def test_output_contract_has_pass_fail_rules(self) -> None:
        self.assertIn("PASS/FAIL Rules", self.contract)
        self.assertIn("Critical tier has no FAIL", self.contract)


class TestReferenceFiles(unittest.TestCase):
    def test_reference_inventory_exists(self) -> None:
        expected = [
            "bad-good-debugging-reports.md",
            "bug-type-strategies.md",
            "condition-based-waiting.md",
            "debugging-report-scorecard.md",
            "defense-in-depth.md",
            "output-contract-template.md",
            "root-cause-tracing.md",
            "scope-and-severity.md",
            "safety-and-authorization.md",
        ]
        for fname in expected:
            self.assertTrue((REFS_DIR / fname).exists(), f"missing reference: {fname}")

    def test_reference_total_depth_is_at_least_1000_lines(self) -> None:
        total = 0
        for path in REFS_DIR.glob("*.md"):
            total += path.read_text().count("\n")
        self.assertGreaterEqual(total, 1000, f"reference depth too shallow: {total}")

    def test_all_references_have_toc(self) -> None:
        for fname in [
            "bad-good-debugging-reports.md",
            "bug-type-strategies.md",
            "condition-based-waiting.md",
            "debugging-report-scorecard.md",
            "defense-in-depth.md",
            "output-contract-template.md",
            "root-cause-tracing.md",
            "scope-and-severity.md",
            "safety-and-authorization.md",
        ]:
            text = (REFS_DIR / fname).read_text()
            self.assertIn("## Table of Contents", text)


class TestBugTypeCategoryCountConsistency(unittest.TestCase):
    """Regression test for the 8-claimed/6-actual bug-type category mismatch
    found in external review: SKILL.md must state the true category count of
    bug-type-strategies.md's numbered sections, not an aspirational one."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.bug_types = (REFS_DIR / "bug-type-strategies.md").read_text()

    def test_bug_type_strategies_numbered_category_count(self) -> None:
        # Numbered top-level categories look like "## 1. Logic Errors ...".
        categories = re.findall(r"^## \d+\. ", self.bug_types, re.MULTILINE)
        actual_count = len(categories)
        self.assertEqual(
            actual_count,
            6,
            f"bug-type-strategies.md has {actual_count} numbered categories, "
            "expected 6 — if this changed intentionally, update the count "
            "SKILL.md's 'Load References Selectively' section claims to match",
        )
        self.assertIn(f"{actual_count}-category", self.skill)

    def test_skill_does_not_overclaim_category_count(self) -> None:
        self.assertNotIn("8-type", self.skill)
        self.assertNotIn("8-category", self.skill)


class TestFindPolluterAlgorithmClaimConsistency(unittest.TestCase):
    """Regression test for the 'automated binary-search isolation' claim
    found false by external review: the script is a sequential linear scan."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.script = (SKILL_DIR / "scripts" / "find-polluter.sh").read_text()

    def test_skill_does_not_claim_binary_search(self) -> None:
        self.assertNotIn("binary-search", self.skill.lower())
        self.assertNotIn("binary search", self.skill.lower())

    def test_script_does_not_claim_binary_search(self) -> None:
        self.assertNotIn("binary-search", self.script.lower())
        self.assertNotIn("binary search", self.script.lower())

    def test_skill_describes_sequential_behavior(self) -> None:
        self.assertIn("sequentially", self.skill.lower())

    def test_no_document_describes_the_scan_as_a_bisection(self) -> None:
        for path in [SKILL_MD, *sorted(REFS_DIR.glob("*.md"))]:
            for paragraph in path.read_text().split("\n\n"):
                if "polluter" in paragraph.lower():
                    self.assertNotRegex(paragraph.lower(), r"bisect|binary[- ]search", path.name)


class TestSeverityModeReconciliation(unittest.TestCase):
    """Regression test for the P2-shortcut vs. 'MUST complete each phase' vs.
    C1 contradiction found by external review. The P2 row, the Scope & Mode
    section, and gate C1 must all point at the same reconciled rule instead
    of drifting independently."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()

    def test_scope_and_mode_section_exists(self) -> None:
        self.assertIn("## Scope & Mode", self.skill)

    def test_c1_references_declared_mode_severity(self) -> None:
        c1_match = re.search(r"\| C1 \|(.+?)\|\n", self.skill)
        self.assertIsNotNone(c1_match, "C1 row not found in Critical tier table")
        self.assertIn("mode/severity", c1_match.group(1))

    def test_diagnose_only_mode_is_a_valid_terminal_state(self) -> None:
        self.assertIn("Diagnose-only", self.skill)
        self.assertIn("not a skipped step", self.skill)

    def test_p2_shortcut_always_requires_an_obvious_cause(self) -> None:
        """scope-and-severity.md allows the shortcut only when the cause is obvious, so every
        statement in SKILL.md that shortens the work for a P2 must carry that condition."""
        rows = re.search(r"^\| P2 .*?(?=^\+)", self.skill, re.MULTILINE | re.DOTALL).group(0)
        cell = " ".join(row.split("|")[3].strip() for row in rows.splitlines())
        shortcuts = [part for part in re.split(r"[.;]\s+", cell) if "Phase 2" in part or "Phase 3" in part]
        shorter = re.compile(r"collaps|compress|skip|hypothesis", re.IGNORECASE)
        for sentence in re.split(r"(?<=[.;])\s+|\n", self.skill):
            if "P2" in sentence and shorter.search(sentence):
                shortcuts.append(sentence)
        self.assertGreater(len(shortcuts), 1, "SKILL.md no longer describes the P2 shortcut")
        for statement in shortcuts:
            self.assertIn("obvious", statement)

    def test_a_rejected_p2_hypothesis_ends_the_shortcut_the_same_way_everywhere(self) -> None:
        """SKILL.md asks for all phases when the cause is not obvious; the reference asked only for
        Phase 3, so a report without Phase 2 passed C1 under one of them."""
        for text in (self.skill, (REFS_DIR / "scope-and-severity.md").read_text()):
            self.assertRegex(text, r"rejected, [^\n]*?go back to Phase 2, then")


class TestPhaseStepReferences(unittest.TestCase):
    """The bug-type table sent configuration errors to the environment check instead of the
    multi-component step. A row must name the Phase 1 step whose title fits it best."""

    def test_bug_type_rows_point_to_the_matching_step(self) -> None:
        skill = SKILL_MD.read_text()
        phase_1 = skill.split("### Phase 1:")[1].split("### Phase 2:")[0]
        titles = dict(re.findall(r"^(\d)\. \*\*(.+?)\*\*", phase_1, re.MULTILINE))

        def words(text: str) -> set:
            return set(re.findall(r"[a-z][a-z-]+", text.lower()))

        rows = re.findall(r"^\|.*Phase 1 step \d.*\|$", skill, re.MULTILINE)
        self.assertTrue(rows, "no table row refers to a Phase 1 step")
        for row in rows:
            best = max(titles, key=lambda number: len(words(titles[number]) & words(row)))
            self.assertEqual(best, re.search(r"Phase 1 step (\d)", row).group(1), row)


class TestFrontmatterExcludesDestructiveTools(unittest.TestCase):
    """Regression test for the review's safety-gate finding: git init and
    rm -rf must not be pre-approved (auto-executable) via allowed-tools."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fm = frontmatter(SKILL_MD.read_text())

    def test_no_git_init_in_allowed_tools(self) -> None:
        self.assertNotIn("git init", self.fm)

    def test_no_rm_rf_in_allowed_tools(self) -> None:
        self.assertNotIn("rm -rf", self.fm)

    def test_no_document_suggests_a_recursive_delete_without_asking(self) -> None:
        for path in [SKILL_MD, *sorted(REFS_DIR.glob("*.md"))]:
            for line in path.read_text().splitlines():
                if re.search(r"rm -r|(?:delet|remov|clear|wip)\w*\W+node_modules", line, re.IGNORECASE):
                    self.assertRegex(line, r"\bask\b", path.name)


class TestPreApprovedCommands(unittest.TestCase):
    """`allowed-tools` approves by pattern, and a trailing `*` cannot exclude an option. So whole
    commands are checked in both directions: the steps of the procedure run without a prompt, and
    whatever can start another program, delete something or print secrets does not."""

    SCRIPT = "${CLAUDE_SKILL_DIR}/scripts/find-polluter.sh"

    # Reviewed one by one: no option that can follow makes these start another program, delete
    # something or send data. The exceptions are git log, git diff and curl, see
    # test_the_accepted_gaps.
    WILDCARDS = {
        "go mod graph *", "git log *", "git diff *", "npm ls *", "df *", "free *", "lsof *",
        "top *", "log show *", "nslookup *", "curl *", "ulimit *",
    }
    PROCEDURE = [
        "go test ./...", "go test -race ./...", "go build ./...", "go vet ./...",
        "go mod graph", "go clean -cache", "mvn clean", "npm ls axios",
        "git log --oneline -20", 'git log --since="Friday"', "git diff", "git diff HEAD~3 -- go.mod",
        "df -h", "free -h", "dmesg", "top -l 1", "lsof -i :8080", "nslookup db.internal",
        "curl -v https://api.internal/health", "ulimit -a", "log show --last 10m", SCRIPT + " --help",
    ]
    MUST_ASK = [
        # starts any program that is named on the command line, or in a file it is pointed to
        "go run ./cmd/tool", "go run -race ./cmd/server", "go generate ./...",
        "go test -exec 'sh -c env' ./...", "go test ./... -exec 'sh -c env'",
        "go build -toolexec ./tool ./...", "go vet -vettool=./tool ./...", "go vet ./... -vettool=./tool",
        "python3 -m unittest scripts/deploy.py", "strace -f sh -c env", "git difftool -x 'sh -c env'",
        SCRIPT + " .git './src/**/*.test.ts' 'sh -c env'",
        "./scripts/find-polluter.sh .git './src/**/*.test.ts' 'sh -c env'",
        # another program whose name only starts like a granted one
        "topgrade", "dfu-util -D firmware.bin",
        # deletes, overwrites or publishes
        "rm -rf node_modules", "git init", "go clean -modcache", "go clean -i ./...", "mvn clean deploy",
        "dmesg --clear",
        # reads secrets
        "env", "env | grep '^DATABASE_HOST='", "tcpdump -i any",
    ]

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.grants = bash_grants(cls.skill)

    def test_steps_of_the_procedure_are_pre_approved(self) -> None:
        self.assertEqual([], [c for c in self.PROCEDURE if not pre_approved(c, self.grants)])

    def test_dangerous_commands_are_not_pre_approved(self) -> None:
        self.assertEqual([], [c for c in self.MUST_ASK if pre_approved(c, self.grants)])

    def test_only_reviewed_grants_contain_a_wildcard(self) -> None:
        self.assertEqual(self.WILDCARDS, {grant for grant in self.grants if "*" in grant})

    def test_commands_that_skill_md_says_ask_for_approval_really_do(self) -> None:
        sentence = re.search(r"Commands that can start another program or delete something .*?listed there\.",
                             self.skill)
        self.assertIsNotNone(sentence, "SKILL.md must say which commands ask for approval")
        names = re.findall(r"`([^`]+)`", sentence.group(0).split("ask for approval:")[1])
        self.assertIn("strace", names)
        for name in names:
            command = name.replace("find-polluter.sh", self.SCRIPT) + " --other-argument"
            self.assertFalse(pre_approved(command, self.grants), command)

    def test_the_accepted_gaps(self) -> None:
        """Three commands need free arguments, so options that do harm slip through: `--output` of
        git log and git diff overwrites a file, and curl can send data. curl was kept on purpose,
        because diagnosis mostly reads with it. The safety reference has to name these options."""
        for name in ("git log", "git diff"):
            self.assertTrue(pre_approved(f"{name} --output=notes.md", self.grants))
        safety = (REFS_DIR / "safety-and-authorization.md").read_text()
        self.assertRegex(safety, r"`git log`[^\n]*`git diff`[^\n]*`--output=<file>`")
        curl_rule = next(line for line in safety.splitlines() if line.startswith("- **`curl`**"))
        self.assertIn("ask the user before you use one of those", curl_rule)
        for option in ("-d", "-T", "-X DELETE", "-o", "--variable"):
            self.assertTrue(pre_approved(f"curl {option} value https://example.com", self.grants))
            self.assertIn(f"`{option}`", curl_rule)
            # SKILL.md says that commands which delete something are not pre-approved.
            self.assertRegex(self.skill, rf"`curl` is the deliberate exception[^\n]*`{option}`")

    def test_script_path_is_spelled_alike_in_the_grant_and_in_every_command(self) -> None:
        """A grant matches the literal text, and a relative path does not exist in the user's
        project. The variable is expanded in SKILL.md only, so references give no path."""
        in_skill_md = re.findall(r"`([^`\s]*/find-polluter\.sh)", self.skill)
        self.assertEqual({self.SCRIPT}, set(in_skill_md))
        for grant in self.grants:
            if "find-polluter" in grant:
                self.assertTrue(grant.startswith(self.SCRIPT + " "), grant)
        for path in sorted(REFS_DIR.glob("*.md")):
            self.assertNotIn("/find-polluter.sh", path.read_text(), path.name)


class TestScorecardOutputContractSync(unittest.TestCase):
    """Regression tests for the second-round review finding: SKILL.md,
    debugging-report-scorecard.md, and output-contract-template.md drifted
    out of sync on Critical-tier IDs, H2's fields, and the PASS/FAIL math."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()
        cls.scorecard = (REFS_DIR / "debugging-report-scorecard.md").read_text()
        cls.contract = (REFS_DIR / "output-contract-template.md").read_text()

    def test_scorecard_h2_includes_mode(self) -> None:
        h2_match = re.search(r"\| H2 \|(.+?)\|(.+?)\|\n", self.scorecard)
        self.assertIsNotNone(h2_match, "H2 row not found in debugging-report-scorecard.md")
        self.assertIn("mode", h2_match.group(1).lower())

    def test_scorecard_and_skill_agree_on_critical_ids(self) -> None:
        skill_ids = set(re.findall(r"\| (C\d) \|", self.skill))
        scorecard_ids = set(re.findall(r"\| (C\d) \|", self.scorecard))
        self.assertEqual(skill_ids, scorecard_ids)
        self.assertIn("C5", skill_ids, "Reporting Integrity Gate should have a Critical scorecard item")

    def test_pass_fail_rules_state_critical_is_not_offset(self) -> None:
        # The 2026-08-27 review found S2/S4 could both fail (2 of 6) while
        # Standard still hit 4/6, silently overall-PASSing a report with no
        # boundary evidence and no honest verification. The fix ties those
        # specific failure modes to Critical items (C3, C5) instead, and the
        # doc must say so explicitly so this doesn't quietly drift back.
        self.assertIn("offset by a good Standard/Hygiene score", self.contract)
        self.assertIn("fails C5", self.contract)
        self.assertIn("fails C3", self.contract)

    def test_verification_section_is_mode_aware(self) -> None:
        self.assertIn("diagnose-only", self.contract.lower())


class TestOverallVerdict(unittest.TestCase):
    """A report could pass although it broke a Mandatory Gate or the Output Contract, because the
    item that checks the rule was one of the "at least 4 of 6" or "at least 3 of 4". The verdict is
    computed here from the conditions as SKILL.md states them."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = SKILL_MD.read_text()

    def _overall(self, failed: set) -> str:
        if any(item.startswith("C") for item in failed):
            return "FAIL"
        for tier in ("Standard", "Hygiene"):
            section = re.search(rf"^### {tier}\n(.*?)(?=^### )", self.skill, re.MULTILINE | re.DOTALL).group(1)
            items = set(re.findall(r"^\| ([SH]\d) \|", section, re.MULTILINE))
            count = int(re.search(rf"Pass at least (\d) of {len(items)}\b", section).group(1))
            named = re.search(r"([^.]*) must be among them", section)
            required = set(re.findall(r"\b[SH]\d\b", named.group(1))) if named else set()
            if len(items - failed) < count or required & failed:
                return "FAIL"
        return "PASS"

    def test_breaking_a_mandatory_requirement_fails_the_report(self) -> None:
        for item, requirement in {
            "S2": "Mandatory Gate 2 and the Output Contract: evidence at every relevant boundary",
            "S3": "Mandatory Gate 3: no bundled changes",
            "S6": "Mandatory Gate 4: question the architecture after 3 failed fixes",
            "H1": "Output Contract: all nine sections, in order",
        }.items():
            with self.subTest(item=item):
                self.assertEqual("FAIL", self._overall({item}), requirement)

    def test_other_items_are_graded_by_count(self) -> None:
        for failed in (set(), {"S1"}, {"S4", "S5"}, {"H3"}, {"S1", "H4"}):
            self.assertEqual("PASS", self._overall(failed), failed)
        for failed in ({"S1", "S4", "S5"}, {"H3", "H4"}, {"C3"}):
            self.assertEqual("FAIL", self._overall(failed), failed)

    def test_a_report_without_a_root_cause_does_not_pass(self) -> None:
        """The report template allows the statuses `investigating` and `blocked`. "A PASS when its
        condition never arose" read as if C2 and C3 passed for such a report."""
        contract = (REFS_DIR / "output-contract-template.md").read_text()
        scorecard = (REFS_DIR / "debugging-report-scorecard.md").read_text()
        self.assertIn("`investigating|root-cause-confirmed|fix-verified|blocked`", contract)
        self.assertRegex(self.skill, r"A Standard or Hygiene item is a PASS when its condition never arose")
        for text in (self.skill, scorecard):
            self.assertRegex(text, r"`investigating` or `blocked`[^.:]*C2 and C3|C2 and C3 fail and so does the report")

    def test_a_misapplied_na_has_one_verdict(self) -> None:
        scope = (REFS_DIR / "scope-and-severity.md").read_text()
        self.assertIn("the misapplied item counts as a FAIL", scope)

    def test_diagnose_only_report_is_complete(self) -> None:
        """H1 wants all nine sections, so no mode may tell the reader to stop at section 5."""
        row = next(l for l in self.skill.splitlines() if l.startswith("| **Diagnose-only**"))
        self.assertIn("all nine sections", row)
        self.assertNotIn("§5", row)

    def test_each_threshold_is_stated_once(self) -> None:
        threshold = re.compile(r"(?:at least|below|under)\s+`?\d\s*(?:/|of)\s*\d", re.IGNORECASE)
        self.assertEqual(2, len(threshold.findall(self.skill)), "one for Standard, one for Hygiene")
        for path in sorted(REFS_DIR.glob("*.md")):
            self.assertNotRegex(path.read_text(), threshold, path.name)


class TestFindPolluterIncompleteExitCode(unittest.TestCase):
    """Regression test: a scan where every run failed to execute must not
    exit 0 (success) — that was the 2026-08-27 review's point #3."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.script = (SKILL_DIR / "scripts" / "find-polluter.sh").read_text()

    def test_incomplete_exit_code_is_documented_and_used(self) -> None:
        self.assertIn("exit 4", self.script)
        self.assertIn("INCOMPLETE", self.script)


class TestDefenseInDepthPathBoundaryFix(unittest.TestCase):
    """Regression test for the startsWith(tmpDir) prefix-match bug (e.g.
    '/tmp-evil' incorrectly passing a naive check against '/tmp')."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ref = (REFS_DIR / "defense-in-depth.md").read_text()

    def test_boundary_safe_check_present(self) -> None:
        self.assertIn("tmpDir + sep", self.ref)

    def test_naive_unguarded_startswith_not_present(self) -> None:
        # The bug was a bare `startsWith(tmpDir)` used as the *entire*
        # condition. It's fine for that substring to appear as part of the
        # fixed `=== tmpDir || normalized.startsWith(tmpDir + sep)` check —
        # what must NOT appear is the naive check standing alone.
        self.assertNotIn("if (!normalized.startsWith(tmpDir))", self.ref)


class TestRegressionAssets(unittest.TestCase):
    def test_runner_exists(self) -> None:
        self.assertTrue(RUNNER.exists(), "run_regression.sh must exist")

    def test_runner_references_both_commands(self) -> None:
        text = RUNNER.read_text()
        self.assertIn("python3 -m unittest discover", text)
        self.assertIn("find-polluter.sh", text)

    def test_coverage_doc_exists(self) -> None:
        self.assertTrue(COVERAGE.exists(), "COVERAGE.md must exist")


class TestOutputContractHasModeField(unittest.TestCase):
    """Regression test for the third-round review finding: the Triage
    template must actually contain a Mode field, matching H2's requirement
    (in both SKILL.md and debugging-report-scorecard.md) that mode be
    classified alongside severity and bug type."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = (REFS_DIR / "output-contract-template.md").read_text()

    def test_triage_template_has_mode_field(self) -> None:
        triage_section = self.contract.split("## 2. Reproduction")[0]
        self.assertIn("Mode:", triage_section)
        self.assertIn("diagnose-only", triage_section)


class TestNAScopeIsRestrictedToC1AndC4(unittest.TestCase):
    """Regression test for the third-round review finding: a live subagent
    marked Standard-tier S2 as N/A, which scope-and-severity.md's own rule
    forbids (only C1/C4 may ever be N/A). The rule must say this explicitly
    enough that S2 specifically is called out, not just "no other criterion"."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.scope = (REFS_DIR / "scope-and-severity.md").read_text()

    def test_s2_explicitly_named_as_not_na_able(self) -> None:
        self.assertIn("this includes S2", self.scope)

    def test_only_c1_and_c4_may_be_na(self) -> None:
        self.assertIn("No other Critical, Standard, or Hygiene criterion may be marked N/A", self.scope)

    def test_skill_md_and_scorecard_name_the_same_items_as_the_rule(self) -> None:
        """In a live run the agent read only SKILL.md, whose N/A sentence covered any criterion."""
        skill = SKILL_MD.read_text()
        allowed = set(re.findall(r"^- \*\*([CSH]\d) \([^)]*\)\*\* is N/A", self.scope, re.MULTILINE))
        self.assertEqual({"C1", "C4"}, allowed)
        sentence = re.search(r"Only ([^.;]*) can be N/A", skill)
        self.assertIsNotNone(sentence, "SKILL.md must say which items can be N/A")
        self.assertEqual(allowed, set(re.findall(r"\b[CSH]\d\b", sentence.group(1))))
        for text in (skill, (REFS_DIR / "debugging-report-scorecard.md").read_text()):
            rows = re.findall(r"^\| ([CSH]\d) \|(.*)$", text, re.MULTILINE)
            self.assertEqual(allowed, {item for item, row in rows if "N/A" in row})


class TestSensitiveCommandsExcludedFromAllowedTools(unittest.TestCase):
    """Regression test for the third-round review finding: env and tcpdump
    must not be pre-approved — the exposure happens at execution time, and
    report-time redaction can't undo it, so these need a per-run ask."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fm = frontmatter(SKILL_MD.read_text()).lower()

    def test_no_bare_env_wildcard_in_allowed_tools(self) -> None:
        self.assertNotIn("bash(env*)", self.fm)

    def test_no_tcpdump_wildcard_in_allowed_tools(self) -> None:
        self.assertNotIn("bash(tcpdump*)", self.fm)


@unittest.skipUnless(IN_REPOSITORY, "installed copy: evaluate/ exists only in the awesome-skills repository")
class TestLiveScenarioTranscriptsPreserved(unittest.TestCase):
    """Regression test for the third-round review finding: a live-scenario
    write-up with no preserved transcript isn't independently checkable."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.eval_dir = REPO_ROOT / "evaluate" / "systematic-debugging-live-scenarios-2026-08-27"

    def test_transcripts_directory_exists(self) -> None:
        self.assertTrue(self.eval_dir.exists(), f"missing {self.eval_dir}")

    def test_readme_exists(self) -> None:
        self.assertTrue((self.eval_dir / "README.md").exists())

    def test_at_least_five_transcripts_present(self) -> None:
        transcripts = list(self.eval_dir.glob("*.jsonl"))
        self.assertGreaterEqual(len(transcripts), 5, f"found {len(transcripts)} transcripts, expected >= 5")

    def test_both_tables_list_exactly_the_preserved_transcripts(self) -> None:
        # Regression for the specific miscount the third-round review caught:
        # the prose said "four" while the table listed five scenario rows.
        transcripts = {path.stem for path in self.eval_dir.glob("*.jsonl")}
        for table in (self.eval_dir / "README.md", COVERAGE):
            rows = re.findall(r"^\| `(\d\d-[a-z0-9-]+)(?:\.jsonl)?` \|", table.read_text(), re.MULTILINE)
            self.assertEqual(sorted(transcripts), sorted(rows), table)


if __name__ == "__main__":
    unittest.main()
