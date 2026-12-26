"""SKILL.md, the references and the check script agree with each other. Needs neither typst nor poppler."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
TEXT = (SKILL / "SKILL.md").read_text(encoding="utf-8")
FRONT, BODY = re.match(r"---\n(.*?)\n---\n(.*)", TEXT, re.S).groups()
META = dict(re.findall(r"^([\w-]+): (.*)$", FRONT, re.M))
REFERENCES = {f.name: f.read_text(encoding="utf-8") for f in sorted((SKILL / "references").glob("*.md"))}
SCRIPT = (SKILL / "scripts" / "check_typst.py").read_text(encoding="utf-8")


def section(title, text=BODY):
    m = re.search(rf"^(#+) {re.escape(title)}\n(.*?)(?=^#{{1,2}} |\Z)", text, re.S | re.M)
    if m is None:
        raise AssertionError(f"no section {title!r}")
    return m[2]


def without_code(text):
    return re.sub(r"^```.*?^```$", "", text, flags=re.S | re.M)


def anchors(text):
    """The fragment identifiers that GitHub gives to the headings."""
    heads = re.findall(r"^#+ (.+)$", without_code(text), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


def table_rows(text):
    return [[c.strip() for c in line.strip("|").split("|")] for line in text.splitlines()
            if line.startswith("|") and not re.fullmatch(r"[|\s:-]+", line)][1:]


class Frontmatter(unittest.TestCase):
    def test_name(self):
        self.assertEqual(META["name"], SKILL.name)
        self.assertRegex(META["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")

    def test_description(self):
        text = META["description"].strip('"')
        self.assertLessEqual(len(text), 1024)
        self.assertNotRegex(text, "[<>]")
        for word in (".typ", "@preview", "GB/T 7714", "排版", "编译报错", "NOT for"):
            self.assertIn(word, text)
        # Measured with 12 requests, twice each: Haiku loaded the skill in 24 of 24 runs with this opening, in 12 of 24
        # with an earlier text that opened with what the skill does and named small edits nowhere.
        self.assertRegex(text, r"^ALWAYS load this skill first when a task mentions Typst\b.*\beven for a small edit")

    def test_requirements_are_named(self):
        for word in ("Typst 0.13", "Python 3.9", "poppler"):
            self.assertIn(word, META["compatibility"])


class Permissions(unittest.TestCase):
    GRANTS = re.findall(r"\w+(?:\([^)]*\))?", META["allowed-tools"])

    def test_only_what_the_steps_need(self):
        self.assertEqual({g for g in self.GRANTS if not g.startswith("Bash")}, {"Read", "Write", "Edit"})
        self.assertNotIn("Bash", self.GRANTS, "an unrestricted shell")
        for grant in self.GRANTS:
            self.assertNotRegex(grant, r"typst (\*|update|watch|info|init)|python3 \*|\(\*", grant)

    def test_documented_commands_are_granted(self):
        allowed = [re.escape(g[5:-1]).replace(r"\*", ".*") for g in self.GRANTS if g.startswith("Bash(")]
        commands = [c for block in re.findall(r"^```bash\n(.*?)^```", BODY, re.S | re.M) for c in block.splitlines() if c]
        self.assertGreaterEqual(len(commands), 2)
        for command in commands:
            with self.subTest(command):
                self.assertTrue(any(re.fullmatch(a, command) for a in allowed))


class Structure(unittest.TestCase):
    def test_size(self):
        self.assertLessEqual(TEXT.count("\n"), 250)
        self.assertLess(len(TEXT.split()), 5000)

    def test_routing_comes_first(self):
        heads = re.findall(r"^## (.+)$", without_code(BODY), re.M)
        self.assertEqual(heads[:2], ["Quick Reference", "Mandatory Gates"])
        for target in re.findall(r"§([A-Z][^,|§]*?)(?= and |,| \||$)", section("Quick Reference"), re.M):
            target = target.strip()
            with self.subTest(target):
                self.assertTrue(target in heads or re.match(r"Gates? \d", target))

    def test_gates(self):
        gates = section("Mandatory Gates")
        self.assertEqual(re.findall(r"^### (\d)\) ", gates, re.M), ["1", "2", "3", "4"])
        self.assertGreaterEqual(len(re.findall(r"\*\*[^*]*STOP", gates)), 2, "a gate without a stop condition")
        self.assertIn("A failed gate blocks the next one", gates)

    def test_faults_are_shown_in_pairs(self):
        faults = section("Faults seen in real runs")
        self.assertGreaterEqual(len(re.findall(r"^(?:// )?BAD\b", faults, re.M)), 4)
        self.assertEqual(len(re.findall(r"^(?:// )?BAD\b", faults, re.M)), len(re.findall(r"^(?:// )?GOOD\b", faults, re.M)))

    def test_output_contract(self):
        contract = section("Output Contract")
        self.assertEqual(re.findall(r"^(\d)\. \*\*(.+?)\*\*", contract, re.M),
                         [(str(i), n) for i, n in enumerate(("Result", "Files", "Requirements", "Check", "Pages viewed", "Not run", "Assumptions", "Open points"), 1)])
        for word in ("conclusion first", "`Reason: …`", "`Reproduce: <command>`", "partially checked"):
            self.assertIn(word, contract)

    def test_missing_tools(self):
        rows = table_rows(section("When a tool is missing"))
        self.assertEqual([r[0] for r in rows], ["typst", "poppler", "a font", "network"])

    def test_no_extra_files(self):
        self.assertEqual({p.name for p in SKILL.iterdir() if not p.name.startswith(".")}, {"SKILL.md", "references", "scripts"})


class References(unittest.TestCase):
    def test_each_file_is_listed_with_condition_and_content(self):
        rows = table_rows(section("References (load selectively)"))
        self.assertEqual({re.search(r"references/([\w-]+\.md)", r[0])[1] for r in rows}, set(REFERENCES))
        for name, condition, content in rows:
            with self.subTest(name):
                self.assertGreater(len(condition), 20)
                self.assertGreater(len(content), 20)

    def test_links_between_files(self):
        for name, text in {"SKILL.md": TEXT, **REFERENCES, "check_typst.py": SCRIPT}.items():
            for file, anchor in re.findall(r"([a-z]+(?:-[a-z]+)+\.md)(?:#([^\s\")`]+))?", text):
                with self.subTest(f"{name} → {file}#{anchor}"):
                    self.assertIn(file, REFERENCES)
                    if anchor:
                        self.assertIn(anchor, anchors(REFERENCES[file]))

    def test_every_finding_names_a_remedy(self):
        calls = re.findall(r"rep\.finding\((.+?)\)\n", SCRIPT, re.S)
        self.assertGreaterEqual(len(calls), 10)
        self.assertEqual([c for c in calls if ".md" not in c and not re.search("page count|without a warning", c)], [])

    def test_contents_and_basis(self):
        for name, text in REFERENCES.items():
            with self.subTest(name):
                self.assertRegex(text, r"(?i)measured with typst 0\.\d+\.\d+")
                if text.count("\n") > 100:
                    linked = set(re.findall(r"\]\(#([^)]+)\)", text.split("\n## ")[0]))
                    sections = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^## (.+)$", without_code(text), re.M)}
                    self.assertEqual(linked, sections)

    def test_untested_fonts_are_marked(self):
        header = next(line for line in REFERENCES["chinese-typesetting.md"].splitlines() if line.startswith("| Role"))
        for column in header.strip("|").split("|")[1:]:
            self.assertRegex(column, "measured|not tested")


class Script(unittest.TestCase):
    def test_options_and_status(self):
        gate = section("Mandatory Gates")
        shown = subprocess.run([sys.executable, "-B", str(SKILL / "scripts" / "check_typst.py"), "--help"], capture_output=True, encoding="utf-8").stdout
        for option in set(re.findall(r"`(--[a-z-]+)", gate)) - {"--root"}:
            self.assertIn(option, shown)
        kinds = re.search(r"^TEXT_SOURCES = (.+)$", SCRIPT, re.M)[1]
        for kind in re.findall(r"\.(?:md|csv|json|txt|bib|pdf)\b", next(line for line in gate.splitlines() if line.startswith("| `--source"))):
            self.assertIn(f'"{kind}"', kinds)
        for status in range(4):
            self.assertRegex(gate, rf"\*\*(?:Exit )?{status}:\*\*")
            self.assertRegex(SCRIPT.split('"""')[1], rf"\b{status} \w+")

    def test_no_traces_of_the_author(self):
        for f in SKILL.rglob("*"):
            if f.suffix in (".md", ".py", ".sh", ".typ") and ".claude" not in f.parts and f != Path(__file__).resolve():
                with self.subTest(f.name):
                    self.assertNotRegex(f.read_text(encoding="utf-8"), r"/Users/(?!<)\w|/private/tmp|scratchpad")


if __name__ == "__main__":
    unittest.main()
