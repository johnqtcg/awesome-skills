"""
Structural and content contract tests for the google-search skill.
Validates that SKILL.md and reference files maintain required sections,
gates, modes, patterns, and quality criteria.
"""

import os
import re
import pytest

SKILL_ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
SKILL_MD = os.path.join(SKILL_ROOT, "SKILL.md")
REFS_DIR = os.path.join(SKILL_ROOT, "references")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


SKILL_TEXT = _read(SKILL_MD)


# ── Frontmatter ──────────────────────────────────────────────────────────

class TestFrontmatter:
    def test_has_yaml_frontmatter(self):
        assert SKILL_TEXT.startswith("---"), "SKILL.md must start with YAML frontmatter"

    def test_has_name(self):
        assert re.search(r"^name:\s*google-search", SKILL_TEXT, re.MULTILINE)

    def test_has_description(self):
        m = re.search(r"^description:\s*(.+)", SKILL_TEXT, re.MULTILINE)
        assert m and len(m.group(1)) >= 50, "description must be >= 50 chars"

    def test_has_allowed_tools(self):
        assert re.search(r"^allowed-tools:", SKILL_TEXT, re.MULTILINE)

    def test_allowed_tools_preapproves_the_search_action(self):
        """`allowed-tools` lists the tools this skill may use without a permission prompt.
        A search skill that does not pre-approve searching leaves its own core action to a
        prompt; WebFetch alone only covers reading a URL you already have."""
        m = re.search(r"^allowed-tools:\s*(.+)$", SKILL_TEXT, re.MULTILINE)
        assert m, "allowed-tools missing"
        granted = {t.strip() for t in m.group(1).replace(",", " ").split()}
        for tool in ("WebSearch", "WebFetch"):
            assert tool in granted, f"{tool} not pre-approved; granted={sorted(granted)}"


# ── Mandatory H2 Sections ────────────────────────────────────────────────

class TestMandatorySections:
    REQUIRED_HEADINGS = [
        "Overview",
        "Mandatory Gates",
        "Workflow",
        "Anti-Examples",
        "Honest Degradation",
        "Safety Rules",
        "Output Contract",
        "References",
        "Execution Environment",
    ]

    @pytest.mark.parametrize("heading", REQUIRED_HEADINGS)
    def test_h2_present(self, heading):
        pattern = rf"^## {re.escape(heading)}"
        assert re.search(pattern, SKILL_TEXT, re.MULTILINE), f"Missing H2: {heading}"


# ── Mandatory Gates ──────────────────────────────────────────────────────

class TestMandatoryGates:
    GATES = [
        ("1", "Scope Classification Gate"),
        ("2", "Ambiguity Resolution Gate"),
        ("3", "Evidence Requirements Gate"),
        ("4", "Language Detection Gate"),
        ("5", "Source Path Gate"),
        ("6", "Execution Mode Gate"),
        ("7", "Budget Control Gate"),
        ("8", "Execution Integrity Gate"),
    ]

    @pytest.mark.parametrize("number,name", GATES)
    def test_gate_numbered(self, number, name):
        pattern = rf"###\s*{number}\)\s*{re.escape(name)}"
        assert re.search(pattern, SKILL_TEXT), f"Gate {number}) {name} not found with correct numbering"

    def test_gates_serial_order(self):
        positions = []
        for num, name in self.GATES:
            m = re.search(rf"###\s*{num}\)", SKILL_TEXT)
            assert m, f"Gate {num} not found"
            positions.append(m.start())
        assert positions == sorted(positions), "Gates must appear in serial order 1-8"

    def test_stop_and_ask(self):
        assert "STOP and ASK" in SKILL_TEXT, "Ambiguity gate must include STOP and ASK directive"

    @staticmethod
    def _timing_rows():
        body = SKILL_TEXT.split("## Mandatory Gates")[1].split("\n### ")[0]
        rows = [[c.strip() for c in l.strip().strip("|").split("|")]
                for l in body.split("\n") if l.startswith("|") and not l.startswith("|---")]
        assert rows and rows[0][:2] == ["When", "Gates"], f"no gate timing table: {rows[:1]}"
        return {r[0]: [int(n) for n in re.findall(r"\b([1-8])\s+[A-Z]", r[1])] for r in rows[1:]}

    def test_every_gate_is_placed_at_exactly_one_point(self):
        """The gates used to be "executed in strict serial order; any failure blocks all
        subsequent steps", before a Workflow that began "after passing all gates". Gate 7 caps
        queries while searching and Gate 8 checks the finished answer, so neither can pass
        before the first query. The timing table is the replacement claim; it must place
        every gate once."""
        placed = [n for gates in self._timing_rows().values() for n in gates]
        assert sorted(placed) == list(range(1, 9)), placed

    def test_budget_and_integrity_are_not_pre_search_gates(self):
        rows = self._timing_rows()
        before = next(v for k, v in rows.items() if k.lower().startswith("before"))
        assert 7 not in before and 8 not in before, before

    def test_no_claim_that_every_gate_precedes_the_search(self):
        assert not re.search(r"strict serial order|blocks all subsequent|after passing all gates",
                             SKILL_TEXT, re.IGNORECASE)

    def test_every_scope_category_routes_to_an_existing_pattern_section(self):
        """Gate 1 used to classify into categories *and* four goals; nothing downstream read the
        goals. A classification is only worth asking for if something uses it, so each category
        names the section it selects, and that section must exist."""
        gate1 = SKILL_TEXT.split("### 1) Scope Classification Gate")[1].split("\n### ")[0]
        bullets = [l for l in gate1.split("\n") if l.startswith("- ")]
        assert len(bullets) >= 6, bullets
        for line in bullets:
            m = re.search(r"→\s*`([\w-]+\.md)`(?:\s*§\s*(.+))?$", line)
            assert m, f"category routes nowhere: {line!r}"
            ref = _read(os.path.join(REFS_DIR, m.group(1)))
            if m.group(2):
                heading = m.group(2).strip()
                assert re.search(rf"^#+\s+{re.escape(heading)}\s*$", ref, re.M), (
                    f"{m.group(1)} has no section {heading!r}")

    def test_evidence_chain_table(self):
        assert "Conclusion Type" in SKILL_TEXT, "Evidence Requirements gate must have conclusion type table"
        assert "Minimum Evidence Chain" in SKILL_TEXT, "Evidence Requirements gate must define evidence chains"
        assert "Target Confidence" in SKILL_TEXT, "Evidence Requirements gate must set target confidence"

    def test_evidence_chain_types(self):
        for ctype in ["Single factual claim", "Best practice", "Numeric claim",
                       "Technology comparison", "Person or entity", "Disputed"]:
            assert ctype in SKILL_TEXT, f"Evidence chain missing conclusion type: {ctype}"


# ── Execution Modes ──────────────────────────────────────────────────────

class TestExecutionModes:
    def test_three_modes_defined(self):
        for mode in ["Quick", "Standard", "Deep"]:
            assert mode in SKILL_TEXT, f"Mode '{mode}' must be defined"

    def test_mode_auto_selection_table(self):
        assert "Signal" in SKILL_TEXT and "→ Mode" in SKILL_TEXT, \
            "Must have signal-to-mode auto-selection table"

    def test_mode_budget_limits(self):
        assert "max 2 queries" in SKILL_TEXT, "Quick mode must specify max 2 queries"
        assert "max 5 queries" in SKILL_TEXT, "Standard mode must specify max 5 queries"
        assert "max 8 queries" in SKILL_TEXT, "Deep mode must specify max 8 queries"

    def test_user_override(self):
        assert re.search(r"user explicitly requests.*mode", SKILL_TEXT, re.IGNORECASE), \
            "User override for execution mode must be mentioned"

    def test_mode_table_names_only_existing_contract_fields(self):
        """The Standard row said "Full 4-section output" long after the contract grew to nine
        fields. The Output column now names field numbers, and each must exist."""
        contract = SKILL_TEXT.split("## Output Contract")[1]
        n_fields = len(re.findall(r"^\|\s*\d+\s*\|", contract, re.M))
        assert n_fields >= 8, n_fields
        rows = [l for l in SKILL_TEXT.split("\n")
                if re.match(r"^\|\s*(?:Quick|Standard|Deep)\s*\|", l) and "Cross" not in l]
        mode_rows = [l for l in rows if "Output Contract fields" in l]
        assert len(mode_rows) == 3, rows
        for row in mode_rows:
            spec = row.split("Output Contract fields")[1]
            nums = [int(x) for x in re.findall(r"\d+", spec.split("in four lines")[0].split("+")[0])]
            assert nums and max(nums) <= n_fields, (row, n_fields)

    def test_no_stale_section_count(self):
        contract = SKILL_TEXT.split("## Output Contract")[1]
        n_fields = len(re.findall(r"^\|\s*\d+\s*\|", contract, re.M))
        for m in re.finditer(r"(\d+)[- ](?:section|field)s?\b", SKILL_TEXT):
            assert int(m.group(1)) == n_fields, f"stale count: {m.group(0)!r} vs {n_fields}"


# ── Anti-Examples ────────────────────────────────────────────────────────

class TestAntiExamples:
    def test_minimum_anti_examples(self):
        count = len(re.findall(r"^\d+\.\s+\*\*", SKILL_TEXT, re.MULTILINE))
        assert count >= 6, f"Need >= 6 anti-examples, found {count}"

    def test_has_bad_good_pairs(self):
        bad_count = SKILL_TEXT.count("BAD:")
        good_count = SKILL_TEXT.count("GOOD:")
        assert bad_count >= 2, f"Need >= 2 BAD examples, found {bad_count}"
        assert good_count >= 2, f"Need >= 2 GOOD examples, found {good_count}"

    def test_anti_examples_do_not_restate_a_query_count(self):
        """Query counts live in the mode-definitions table and nowhere else.

        An anti-example demanding "at least two queries in every mode" contradicts the
        table's `Quick | 1–2`, and a Quick factual question answered by one Precision query
        against an official source should not be forced to spend a second. State the
        *condition* instead of a count so there is no second number to keep in sync.
        """
        section = SKILL_TEXT.split("## Anti-Examples")[1].split("\n## ")[0]
        assert not re.search(
            r"at least (?:two|three|2|3)\b[^.]{0,60}quer", section, re.IGNORECASE
        ), "anti-examples restate a query minimum; the mode table owns those numbers"

    def test_mode_table_is_the_single_source_of_query_counts(self):
        row = next(
            (l for l in SKILL_TEXT.split("\n") if re.match(r"^\|\s*Quick\s*\|", l)), ""
        )
        assert row, "Quick row missing from the mode-definitions table"
        assert re.search(r"\|\s*1[–-]2\s*\|", row), f"Quick query range changed: {row!r}"


# ── Honest Degradation ──────────────────────────────────────────────────

class TestDegradation:
    def test_three_levels(self):
        for level in ["Full", "Partial", "Blocked"]:
            assert f"**{level}**" in SKILL_TEXT, f"Degradation level '{level}' must be defined"

    def test_full_requires_the_whole_evidence_chain(self):
        """Gate 3 defines chains of two or three links for Standard and Deep. Judging the
        strongest source alone cannot establish that the chain is complete, which is how a
        Partial gets labeled Full: the official page found answers an adjacent question."""
        row = next((l for l in SKILL_TEXT.split("\n") if l.startswith("| **Full**")), "")
        assert row, "Full row not found in the degradation table"
        assert "evidence chain" in row.lower(), (
            "the Full condition must reference the evidence chain, not only the strongest source"
        )

    @staticmethod
    def _decision_tree():
        return SKILL_TEXT.split("**Decision tree**")[1].split("```")[1]

    def test_every_degradation_level_is_reachable(self):
        """Blocked must be decided before the chain question.

        Every Blocked case also has an unsatisfied evidence chain, so asking about the chain
        first routes "budget exhausted, nothing found" to Partial and leaves Blocked
        unreachable — while Partial promises a qualified answer that does not exist.
        """
        tree = self._decision_tree()
        for level in ("Full", "Partial", "Blocked"):
            assert level in tree, f"{level} is not an outcome in the decision tree"
        assert tree.index("Blocked") < tree.index("evidence chain"), (
            "Blocked is nested below the evidence-chain question, so it can never be reached"
        )

    def test_decision_tree_asks_about_total_failure_first(self):
        tree = self._decision_tree()
        first = next(l.strip() for l in tree.split("\n") if l.strip())
        assert re.search(r"budget|paywall|walled garden", first, re.IGNORECASE), (
            f"first decision-tree question is {first!r}, not the total-failure check"
        )

    def test_decision_tree_still_checks_the_chain_before_the_source(self):
        tree = self._decision_tree()
        assert tree.index("evidence chain") < tree.index("target confidence"), (
            "the chain must be tested before judging whether the sources answer the question"
        )


# ── Output Contract ──────────────────────────────────────────────────────

class TestOutputContract:
    REQUIRED_FIELDS = [
        "Execution mode",
        "Degradation level",
        "Conclusion summary",
        "Evidence chain status",
        "Key evidence",
        "Source assessment",
        "Key numbers",
        "Reusable queries",
    ]

    @pytest.mark.parametrize("field", REQUIRED_FIELDS)
    def test_output_field_present(self, field):
        assert field in SKILL_TEXT, f"Output contract missing field: {field}"

    def test_key_numbers_row_holds_the_only_source_tier_list(self):
        """One list, not two. SKILL.md once restated the source-tier values, and the copy drifted
        from source-evaluation.md. The row then only pointed there, which Quick never reads. Now
        the row holds the list and the reference points at the row; linter rule GD007 looks for
        further copies."""
        row = next(
            (l for l in SKILL_TEXT.split("\n") if "**Key numbers**" in l), ""
        )
        assert row, "Key numbers row not found"
        assert "`OSINT`" in row and "`Adversary claim`" in row, row
        labels = _read(os.path.join(REFS_DIR, "source-evaluation.md")).split("## Numeric Claim Labels")[1]
        assert "Output Contract field 7" in labels.split("\n## ")[0]

    def test_quick_mode_output_shape_is_constrained(self):
        """Quick mode must be compact, and compactness must not be readable as permission to
        drop MUST fields.

        The first version of this guidance said "if the metadata is longer than the answer, cut
        the metadata". In the 2026-08-13 live eval the with-skill arm then produced a correct
        answer with no labels, no cited URL and no reusable queries — every MUST field for Quick
        gone. Brevity guidance has to name what is not cuttable.
        """
        assert re.search(r"Quick mode output shape", SKILL_TEXT), \
            "no Quick-mode output shape rule"
        block = SKILL_TEXT.split("Quick mode output shape")[1][:1400]
        assert "No tables" in block or "no tables" in block
        assert re.search(r"never dropped|not to delete fields", block), (
            "the shape rule must state that MUST fields survive compression"
        )
        for field in ("1", "2", "3", "7", "8"):
            assert field in block.split("MUST in Quick")[0][-120:], (
                f"field {field} is not listed as MUST in the Quick shape rule"
            )

    def test_skill_is_not_a_source(self):
        """Found by the first live eval: the with-skill arm answered GS-E5 from the skill's own
        reference text, ran no query, cited no URL, and still declared Full."""
        gate8 = SKILL_TEXT.split("### 8) Execution Integrity Gate")[1].split("\n## ")[0]
        assert "This skill is not a source" in gate8
        assert re.search(r"at\s+least\s+one\s+query", gate8)

    def test_reusable_queries_row_requires_marking_unrun_queries(self):
        row = next((l for l in SKILL_TEXT.split("\n") if "**Reusable queries**" in l), "")
        assert "not run" in row, (
            "listing a query you never executed without marking it violates the Execution "
            "Integrity gate"
        )


# ── Worked Examples ──────────────────────────────────────────────────────

class TestWorkedExamples:
    """The examples live in references/worked-examples.md only. SKILL.md used to carry a
    skeleton of each as well, a second copy loaded on every use; these checks used to split
    SKILL.md on "## Worked Examples" and passed on the whole file once that heading was gone."""

    WORKED = _read(os.path.join(REFS_DIR, "worked-examples.md"))

    def _examples(self):
        parts = re.split(r"^## Example \d+:", self.WORKED, flags=re.M)[1:]
        assert len(parts) >= 2, f"Need >= 2 worked examples, found {len(parts)}"
        return parts

    def test_minimum_examples(self):
        self._examples()

    def test_each_example_shows_its_gates_and_evidence_chain(self):
        for body in self._examples():
            assert "**Gates**" in body and "Evidence chain" in body, body[:200]

    def test_skill_md_carries_no_second_copy(self):
        assert not re.search(r"^## Worked Examples", SKILL_TEXT, re.M)
        assert not re.search(r"^### Example \d+:", SKILL_TEXT, re.M)


# ── Reference Files ──────────────────────────────────────────────────────

class TestReferenceFiles:
    REQUIRED_REFS = [
        "query-patterns.md",
        "source-evaluation.md",
        "chinese-search-ecosystem.md",
        "high-conflict-topics.md",
        "ai-search-and-termination.md",
        "programmer-search-patterns.md",
        "google-syntax.md",
        "worked-examples.md",
    ]

    @pytest.mark.parametrize("ref", REQUIRED_REFS)
    def test_reference_exists(self, ref):
        assert os.path.isfile(os.path.join(REFS_DIR, ref)), f"Missing reference: {ref}"

    @pytest.mark.parametrize("ref", REQUIRED_REFS)
    def test_reference_not_empty(self, ref):
        path = os.path.join(REFS_DIR, ref)
        content = _read(path)
        assert len(content.strip()) > 100, f"Reference {ref} is too short"

    @pytest.mark.parametrize("ref", REQUIRED_REFS)
    def test_reference_linked_from_skill(self, ref):
        assert ref in SKILL_TEXT, f"Reference {ref} not linked from SKILL.md"


# ── Programmer Search Patterns ───────────────────────────────────────────

class TestProgrammerSearchPatterns:
    @pytest.fixture
    def content(self):
        return _read(os.path.join(REFS_DIR, "programmer-search-patterns.md"))

    REQUIRED_SECTIONS = [
        "Error Debugging",
        "Official Documentation",
        "GitHub Code Search",
        "Stack Overflow",
        "RFC and Technical Standards",
        "Performance Benchmarks",
    ]

    @pytest.mark.parametrize("section", REQUIRED_SECTIONS)
    def test_section_present(self, content, section):
        assert section in content, f"Missing section: {section}"

    def test_syntax_table(self):
        content = _read(os.path.join(REFS_DIR, "google-syntax.md"))
        for syntax in ['`"phrase"`', '`site:`', '`filetype:`', '`intitle:`', '`after:`']:
            assert syntax in content, f"Syntax table missing: {syntax}"

    REQUIRED_GITHUB_SUBSECTIONS = [
        "Code search qualifiers",
        "Qualifiers that do NOT work in code search",
        "Repository search qualifiers",
    ]

    @pytest.mark.parametrize("sub", REQUIRED_GITHUB_SUBSECTIONS)
    def test_github_engines_are_separated(self, content, sub):
        """GitHub's code search and repository search take different qualifiers. Presenting
        one merged list is what put `filename:` and `stars:>100` in the code-search
        examples, neither of which exists in that engine."""
        assert re.search(rf"^#+\s+{re.escape(sub)}\s*$", content, re.MULTILINE), \
            f"missing subsection: {sub}"


# ── Source Evaluation Scorecard ──────────────────────────────────────────

class TestSourceEvaluationScorecard:
    @pytest.fixture
    def content(self):
        return _read(os.path.join(REFS_DIR, "source-evaluation.md"))

    def test_three_tier_scorecard(self, content):
        for tier in ["Critical", "Standard", "Hygiene"]:
            assert f"### {tier}" in content, f"Scorecard missing tier: {tier}"

    def test_scorecard_has_checkboxes(self, content):
        checkbox_count = content.count("- [ ]")
        assert checkbox_count >= 10, f"Scorecard needs >= 10 items, found {checkbox_count}"


# ── AI Search and Termination ────────────────────────────────────────────

class TestAISearchTermination:
    @pytest.fixture
    def content(self):
        return _read(os.path.join(REFS_DIR, "ai-search-and-termination.md"))

    def test_degradation_protocol_defers_to_skill_md(self, content):
        """This test used to require `Full Mode` / `Partial Mode` / `Blocked Mode` here —
        it pinned the second, contradicting definition of the levels in place. The levels
        live in SKILL.md; this file only adds the Blocked hand-off."""
        assert "SKILL.md § Honest Degradation" in content
        assert not re.search(r"^#+\s*(?:Full|Partial|Blocked) Mode", content, re.M)

    def test_search_budget(self, content):
        assert "8 queries" in content, "Must specify max query budget"


# ── Line Count Guard ─────────────────────────────────────────────────────

class TestLocalLinksResolve:
    """Every skill-local path cited anywhere in the package must exist.

    A path that resolves in this repository but not in an installed copy is a broken evidence
    link for every user who installs the skill. `evaluate/` and `rationale/` live one level
    above the package, so citing them bare reads as a local file that is not there — they must
    be introduced as repository references instead.
    """

    PACKAGE_FILES = [SKILL_MD] + sorted(
        [os.path.join(REFS_DIR, f) for f in os.listdir(REFS_DIR) if f.endswith(".md")]
    ) + [
        os.path.join(SKILL_ROOT, "scripts", f)
        for f in sorted(os.listdir(os.path.join(SKILL_ROOT, "scripts")))
        if f.endswith((".py", ".sh", ".md"))
    ] + [
        os.path.join(SKILL_ROOT, "scripts", "tests", f)
        for f in sorted(os.listdir(os.path.join(SKILL_ROOT, "scripts", "tests")))
        if f.endswith((".py", ".md"))
    ]

    # paths that intentionally point outside the package
    EXTERNAL_PREFIXES = ("evaluate/", "rationale/", "outputexample/", "bestpractice/",
                         "skills/", "docs/", ".claude/")

    @pytest.mark.parametrize("path", PACKAGE_FILES)
    def test_cited_local_paths_exist(self, path):
        text = _read(path)
        # a filename cannot begin with a dot: "`.meta.json`" names a suffix pattern, not a file
        cited = set(re.findall(r"`([A-Za-z0-9][A-Za-z0-9_./-]*\.(?:md|py|sh|json))`", text))
        cited |= set(re.findall(r"\]\(([A-Za-z0-9][A-Za-z0-9_./-]*\.md)[^)]*\)", text))
        missing = []
        for ref in cited:
            if ref.startswith(self.EXTERNAL_PREFIXES) or ref.startswith("http"):
                continue
            candidates = [
                os.path.join(SKILL_ROOT, ref),
                os.path.join(os.path.dirname(path), ref),
                os.path.join(REFS_DIR, os.path.basename(ref)),
                os.path.join(SKILL_ROOT, "scripts", os.path.basename(ref)),
                os.path.join(SKILL_ROOT, "scripts", "tests", os.path.basename(ref)),
            ]
            if not any(os.path.exists(c) for c in candidates):
                missing.append(ref)
        assert not missing, f"{os.path.basename(path)} cites missing local files: {missing}"

    def test_the_resolver_is_not_vacuous(self):
        """Negative control: if the extractor found nothing, the test above would pass on any
        broken link."""
        text = _read(SKILL_MD)
        cited = set(re.findall(r"`([A-Za-z0-9][A-Za-z0-9_./-]*\.(?:md|py|sh|json))`", text))
        assert len(cited) >= 6, f"extractor found only {cited}"

    @pytest.mark.parametrize("external", ["evaluate/"])
    def test_out_of_package_references_are_introduced_as_such(self, external):
        for path in self.PACKAGE_FILES:
            text = _read(path)
            if external not in text:
                continue
            assert re.search(
                r"repositor|not (?:be )?ship|not part of|one level above|repo-level",
                text,
                re.IGNORECASE,
            ), (
                f"{os.path.basename(path)} cites {external} without saying it lives outside "
                f"the installed package"
            )


class TestLineLimits:
    def test_skill_md_under_500_lines(self):
        lines = SKILL_TEXT.count("\n") + 1
        assert lines <= 500, f"SKILL.md has {lines} lines, must be <= 500"

    def test_skill_md_over_100_lines(self):
        lines = SKILL_TEXT.count("\n") + 1
        assert lines >= 100, f"SKILL.md has {lines} lines, seems too short"


# ── 2026-12-15 review fixes ─────────────────────────────────────────────

def _skill_section(heading):
    return SKILL_TEXT.split(f"## {heading}")[1].split("\n## ")[0]


class TestReferenceRouting:
    """Which reference to load used to be stated three times: a table at the top, a
    "Read `references/...`" line inside three of the eight gates and in the Workflow, and a "Load
    References Selectively" list at the bottom — and query-patterns.md was loaded "for every
    search task", so a Quick question read 37 KB of instructions to print four lines."""

    @staticmethod
    def _rows():
        body = _skill_section("References")
        rows = [[c.strip() for c in l.strip().strip("|").split("|")]
                for l in body.split("\n") if l.startswith("|") and not l.startswith("|---")]
        assert rows and rows[0][:2] == ["When", "Load"], rows[:1]
        return rows[1:]

    def test_every_reference_file_has_one_row(self):
        loaded = [re.search(r"references/([\w-]+\.md)", r[1]).group(1) for r in self._rows()]
        on_disk = sorted(f for f in os.listdir(REFS_DIR) if f.endswith(".md"))
        assert sorted(loaded) == on_disk, (loaded, on_disk)

    def test_routing_is_not_restated_outside_the_table(self):
        outside = SKILL_TEXT.replace(_skill_section("References"), "")
        repeats = re.findall(r"^.*\b(?:Load|Read)\b[^\n|]*`references/[^\n]*$", outside, re.M)
        assert not repeats, repeats

    def test_no_reference_is_loaded_unconditionally(self):
        for when, *_ in self._rows():
            assert not re.search(r"\bevery\b|\balways\b|\bany search\b", when, re.I), when
        assert re.search(r"Quick mode needs none", _skill_section("References"))

    def test_the_worked_examples_row_names_no_mode_without_an_example(self):
        """Deep searches were sent to worked-examples.md, which has a Quick and a Standard example."""
        when = next(r[0] for r in self._rows() if "worked-examples.md" in r[1])
        worked = _read(os.path.join(REFS_DIR, "worked-examples.md"))
        shown = set(re.findall(r"^## Example .*\((\w+) mode\)$", worked, re.M))
        assert shown and set(re.findall(r"Quick|Standard|Deep", when)) <= shown, (when, shown)


class TestStatedOnce:
    def test_key_number_label_rule_lives_in_the_output_contract_only(self):
        """The two-label rule for key numbers was stated in an anti-example, a safety rule and
        the Output Contract. In SKILL.md it now lives in contract field 7 only."""
        lines = [l for l in SKILL_TEXT.split("\n")
                 if re.search(r"key (?:numeric|number)", l, re.I)
                 and re.search(r"source[- ]tier|confidence", l, re.I)]
        assert len(lines) == 1 and lines[0].startswith("| 7 |"), lines

    def test_kinds_of_source_are_ranked_in_gate_5_only(self):
        """source-evaluation.md had its own rankings, one for sources and one for conflicts. They
        put original documents second; Gate 5 puts them first."""
        ranking = re.compile(r"^1\. .*\bofficial\b", re.I | re.M)
        assert ranking.search(SKILL_TEXT.split("### 5) Source Path Gate")[1].split("\n### ")[0])
        srceval = _read(os.path.join(REFS_DIR, "source-evaluation.md"))
        assert not ranking.search(srceval) and "Gate 5" in srceval

    def test_degradation_tree_reasoning_is_short(self):
        """The reasoning behind the tree order is design rationale; SKILL.md keeps the rule."""
        after_tree = _skill_section("Honest Degradation").split("```")[-1]
        assert len(after_tree.split()) <= 80, len(after_tree.split())


class TestToolClaims:
    def test_description_does_not_promise_stack_overflow_search(self):
        """The search tool cannot reach Stack Overflow (Execution Environment). A description
        that lists it as a search target promises what the skill itself says it cannot do."""
        desc = re.search(r"^description:\s*(.+)$", SKILL_TEXT, re.M).group(1)
        if "Stack Overflow" in desc:
            clause = desc.split("Stack Overflow", 1)[1][:120]
            assert re.search(r"handed to the user|cannot reach", clause), clause

    def test_firecrawl_fallback_admits_it_is_not_pre_approved(self):
        tools = re.search(r"^allowed-tools:\s*(.+)$", SKILL_TEXT, re.M).group(1)
        step = next(l for l in _skill_section("Content Access Resilience").split("\n\n")
                    if "Firecrawl" in l)
        if "Skill" not in tools.replace(",", " ").split():
            assert re.search(r"not pre-approved", step) and re.search(r"non-interactive", step), step


class TestHandOff:
    AITERM = _read(os.path.join(REFS_DIR, "ai-search-and-termination.md"))
    PRODUCTS = re.compile(r"\b(?:Perplexity|ChatGPT|Gemini|Copilot)\b")

    def test_no_external_ai_product_is_a_hand_off_target(self):
        """The agent is already a model with a search tool; sending the user to another AI
        product hands the job to a tool with the same weaknesses. The table used to name
        Perplexity and ChatGPT."""
        refs = [os.path.join(REFS_DIR, f) for f in os.listdir(REFS_DIR) if f.endswith(".md")]
        for path in [SKILL_MD] + refs:
            assert not self.PRODUCTS.search(_read(path)), path

    def test_traceable_research_goes_to_the_deep_research_skill(self):
        assert "`deep-research` skill" in self.AITERM
        blocked = next(l for l in SKILL_TEXT.split("\n") if l.startswith("| **Blocked**"))
        assert "deep-research" in blocked, blocked


class TestDatedFacts:
    """Facts with a date attached, checked on 2026-12-15. Each was found by WebSearch on the
    named domain; the pages themselves were not opened (no WebFetch in that session)."""

    PROG = _read(os.path.join(REFS_DIR, "programmer-search-patterns.md"))

    def test_techempower_is_presented_as_archived(self):
        """TechEmpower ended the Framework Benchmarks project on 2026-03-24 (GitHub issue
        TechEmpower/FrameworkBenchmarks#10932, "Sunsetting the TechEmpower Framework
        Benchmarks") and archived the repository. The skill used to call it the most widely
        cited benchmark next to "always add after:", as if new rounds were coming."""
        bench = self.PROG.split("## Performance Benchmarks")[1].split("\n## ")[0]
        # the claim must sit in the item that carries the date, not anywhere in the section:
        # the pattern line also says "archived", which let a mutant that deleted the claim pass
        item = next((i for i in re.split(r"\n(?=\d+\. )", bench) if "2026-03-24" in i), "")
        assert "#10932" in item, item
        assert "archived" in item and re.search(r"no new round", item), item
        assert not re.search(r"TechEmpower[^.\n]*\bis the most widely cited", bench)


class TestSizeBudget:
    """A ceiling, not a target. On 2026-12-15 SKILL.md was 26 KB and query-patterns.md
    (10.7 KB) was loaded for every search, so a Quick question read ~37 KB of instructions.
    After the cleanup SKILL.md is ~21.5 KB and Quick loads no reference; this stops it from
    growing back unnoticed. On 2026-12-23 a Standard programmer search still read 47 KB, a third
    of it query patterns and operator tables it did not use."""

    def test_skill_md_byte_ceiling(self):
        size = os.path.getsize(SKILL_MD)
        assert size <= 22_000, f"SKILL.md is {size} bytes; move rationale or history out"

    @pytest.mark.parametrize("route", ["query-patterns.md", "programmer-search-patterns.md"])
    def test_a_standard_search_reads_at_most_34_kb(self, route):
        size = os.path.getsize(SKILL_MD) + os.path.getsize(os.path.join(REFS_DIR, route))
        assert size <= 34_000, f"SKILL.md + {route} is {size} bytes"

    def test_a_programmer_search_is_routed_past_the_general_patterns(self):
        rows = [l for l in _skill_section("References").split("\n") if "query-patterns.md" in l]
        assert len(rows) == 1 and "except a programmer search" in rows[0], rows


class TestOneRulePerQuestion:
    """2026-12-23: Gate 3 asked a cross-check for every number while the Quick row waived it for an
    official source, so one answer was Partial by one table and Full by the other."""

    def test_quick_does_not_waive_the_evidence_chain(self):
        row = next(l for l in SKILL_TEXT.split("\n") if re.match(r"^\|\s*Quick\s*\|", l))
        assert "single-source row of Gate 3" in row and "Not required" not in row, row

    def test_standard_leaves_the_number_of_sources_to_gate_3(self):
        """The Standard row asked for two sources for every key claim, while Gate 3 settles a
        single fact with one."""
        row = next(l for l in SKILL_TEXT.split("\n") if re.match(r"^\|\s*Standard\s*\|", l))
        assert "Gate 3 row" in row and "independent" not in row, row

    def test_a_number_its_publisher_sets_needs_one_source(self):
        rows = [l for l in SKILL_TEXT.split("\n") if l.startswith("| ") and "primary" in l]
        single = next(l for l in rows if "Single factual claim" in l)
        numeric = next(l for l in rows if "Numeric claim" in l)
        assert "documented default" in single and "| 1 official or primary source |" in single
        assert "measured or estimated" in numeric and "cross-check" in numeric

    def test_round_sizes_are_stated_in_gate_7_only(self):
        aiterm = _read(os.path.join(REFS_DIR, "ai-search-and-termination.md"))
        assert not re.search(r"Round \d[^\n]{0,4}\d+(?:-\d+)? quer", aiterm)

    def test_every_general_pattern_section_is_reachable_from_gate_1(self):
        """News was split over two sections and only one was routed; the government, health,
        finance and asset sections were routed from nowhere."""
        gate1 = SKILL_TEXT.split("### 1) Scope Classification Gate")[1].split("\n### ")[0]
        qpat = _read(os.path.join(REFS_DIR, "query-patterns.md"))
        parts = re.split(r"(?m)^## ", qpat)[1:]
        owned = [p.split("\n")[0].strip() for p in parts if "\nPatterns:\n" in p]
        assert len(owned) >= 8, owned
        missing = [h for h in owned if f"§ {h}\n" not in gate1]
        assert not missing, missing


class TestRegressionRunner:
    """`run_regression.sh` hard-coded PYTHON=python3 and fell back to `pipx run pytest`,
    which downloads an unpinned pytest at test time; on a host whose default python3 has no
    pytest, inside the sandbox it died in a pipx traceback that never said pytest was missing."""

    RUNNER = os.path.join(SKILL_ROOT, "scripts", "run_regression.sh")

    def test_missing_pytest_is_reported_plainly_and_honours_python(self, tmp_path):
        import subprocess
        import sys
        fake = tmp_path / "python-without-pytest"
        fake.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "-m" ] && [ "$2" = "pytest" ]; then\n'
            '  echo "No module named pytest" >&2; exit 1\n'
            "fi\n"
            f'exec "{sys.executable}" "$@"\n',
            encoding="utf-8",
        )
        fake.chmod(0o755)
        # `python3` and `pipx` on PATH are fakes too, so a runner that ignores $PYTHON or falls
        # back to pipx fails here at once instead of downloading pytest or re-running the suite.
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "python3").symlink_to(fake)
        pipx = bin_dir / "pipx"
        pipx.write_text('#!/bin/sh\necho "pipx was called" >&2\nexit 1\n', encoding="utf-8")
        pipx.chmod(0o755)
        env = dict(os.environ, PYTHON=str(fake), PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        proc = subprocess.run(["bash", self.RUNNER], capture_output=True, text=True,
                              env=env, timeout=120)
        out = proc.stdout + proc.stderr
        assert proc.returncode != 0, out
        assert "pytest" in out and str(fake) in out, out
        assert "pipx" not in out, out
