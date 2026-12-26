"""Every Typst example in the skill does what the comment above it says.

A fence is preceded by `<!-- check: … -->`. Conditions, separated by `;`:
  ok              compiles without a message and the checker finds nothing
  error "…"       does not compile, and the message contains …
  finding "…"     compiles, and the checker reports …
  text "…"        compiles, and the PDF text contains …
  no text "…"     compiles, and the PDF text does not contain …
  pages N         has N pages
  left of N "…"   the word … starts less than N points from the left edge of its page
  right of N "…"  … or more than N points
  bare            compiled without the preamble of SKILL.md
  package         skipped when the package is neither cached nor downloadable
Data files that the code reads are given to the checker as --source.
A table preceded by `<!-- check: rows -->` holds: code that fails | message | code that works.
One preceded by `<!-- check: prints -->` holds: markup | what it prints | markup that prints the first cell as it is.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
CHECKER = SKILL / "scripts" / "check_typst.py"
DATA = Path(__file__).resolve().parent / "golden" / "data"
FILES = sorted(f for f in DATA.iterdir() if f.is_file())
DOCS = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
TYPST = shutil.which(os.environ.get("TYPST_BIN", "typst"))
POPPLER = all(shutil.which(t) for t in ("pdftotext", "pdftohtml", "pdftoppm"))
CONDITION = re.compile(r'\s*(bare|package|ok|error|finding|no text|text|pages|left of|right of)(?:\s+(\d+))?(?:\s+"([^"]*)")?\s*(?:;|$)')
FENCE = "```"


def conditions(note):
    out, at = [], 0
    while at < len(note):
        m = CONDITION.match(note, at)
        if not m:
            raise ValueError(f"cannot read the condition {note[at:]!r}")
        out.append((m[1], (int(m[2]), m[3]) if m[2] and m[3] else m[2] or m[3]))
        at = m.end()
    return out


def fences(doc):
    """[(line, language, code, note)]"""
    out, note, lines, i = [], None, doc.read_text(encoding="utf-8").splitlines(), 0
    while i < len(lines):
        m = re.match(r"\s*<!-- check: (.*?) -->\s*$", lines[i])
        opened = re.match(r"\s*(`{3,})(\w+)?\s*$", lines[i])
        if m:
            note = m[1]
        elif opened:
            start = i + 1
            i += 1
            while not re.match(rf"\s*{opened[1]}\s*$", lines[i]):
                i += 1
            out.append((start, opened[2] or "", "\n".join(lines[start:i]) + "\n", note))
            note = None
        elif lines[i].strip():
            note = None
        i += 1
    return out


def rows(doc, mark):
    """[(line, cell, cell, cell)] of the tables with this mark."""
    out, active = [], False
    for no, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
        if re.match(rf"\s*<!-- check: {mark} -->\s*$", line):
            active = True
        elif active and line.startswith("|"):
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            code = [re.fullmatch(r"(`+) ?(.*?) ?\1", c) for c in cells[:3]]
            if all(code):
                out.append((no, *(c[2] for c in code)))
        elif active and out and out[-1][0] == no - 1:
            active = False
    return out


def preamble():
    return next(code for _, lang, code, note in fences(SKILL / "SKILL.md") if lang == "typ" and note and "bare" in note)


def flat(text):
    return re.sub(r"\s+", " ", text)


def run(cmd, cwd):
    env = dict(os.environ, TYPST_BIN=TYPST)
    return subprocess.run([str(c) for c in cmd], cwd=str(cwd), env=env, capture_output=True, encoding="utf-8", errors="replace")


def try_example(code, checks):
    """List of violated conditions; None when the example cannot be judged on this machine."""
    kinds = [k for k, _ in checks]
    if "bare" not in kinds:
        code = preamble() + code
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for f in FILES:
            shutil.copy(f, work)
        (work / "x.typ").write_text(code, encoding="utf-8")
        r = run([TYPST, "compile", "x.typ", "x.pdf"], work)
        if "package" in kinds and re.search("failed to download|package not found", r.stderr):
            return None
        missing = re.search(r"unknown font family: (.*)", r.stderr)
        if missing and "error" not in kinds:
            return None
        bad = []
        for kind, value in checks:
            if kind == "error":
                if r.returncode == 0 or value not in r.stderr:
                    bad.append(f"expected the error {value!r}, got {r.stderr.strip()[:300] or 'a successful compilation'}")
        if "error" in kinds:
            return bad
        if r.returncode:
            return [f"does not compile: {r.stderr.strip()[:500]}"]
        sources = [a for f in FILES if f'"{f.name}"' in code and f.suffix != ".svg" for a in ("--source", f.name)]
        report = run([sys.executable, "-B", CHECKER, "x.typ", "--no-images", *sources], work)
        text = flat(run(["pdftotext", "-raw", "x.pdf", "-"], work).stdout)
        for kind, value in checks:
            if kind == "ok" and report.returncode:
                bad.append(f"the checker reports:\n{report.stdout}")
            elif kind == "finding" and (report.returncode != 1 or value not in report.stdout):
                bad.append(f"expected the finding {value!r}:\n{report.stdout}")
            elif kind == "text" and value not in text:
                bad.append(f"expected the text {value!r}, got {text[:300]!r}")
            elif kind == "no text" and value in text:
                bad.append(f"unexpected text {value!r}")
            elif kind == "pages" and f"x.pdf: {value} pages" not in report.stdout:
                bad.append(f"expected {value} pages:\n{report.stdout}")
            elif kind in ("left of", "right of"):
                boxes = run(["pdftotext", "-bbox", "x.pdf", "-"], work).stdout
                at = [float(x) for x in re.findall(rf'xMin="([\d.]+)"[^>]*>{re.escape(value[1])}<', boxes)]
                if not at or any((x < value[0]) != (kind == "left of") for x in at):
                    bad.append(f"expected {value[1]!r} {kind} {value[0]}, found it at {at}")
        return bad


def in_parallel(function, jobs):
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(function, jobs))


class Annotations(unittest.TestCase):
    def test_every_typst_fence_says_what_happens(self):
        for doc in DOCS:
            for line, lang, _, note in fences(doc):
                with self.subTest(at=f"{doc.name}:{line}"):
                    self.assertIn(lang, ("typ", "bash", "text"))
                    if lang == "typ":
                        self.assertTrue(note, "a Typst fence needs a check comment")
                        self.assertTrue({k for k, _ in conditions(note)} - {"bare", "package"}, "the comment states no result")

    def test_the_documents_hold_examples(self):
        self.assertGreaterEqual(sum(lang == "typ" for d in DOCS for _, lang, _, _ in fences(d)), 30)
        self.assertGreaterEqual(sum(len(rows(d, "rows")) for d in DOCS), 15)
        self.assertGreaterEqual(sum(len(rows(d, "prints")) for d in DOCS), 8)


@unittest.skipUnless(TYPST and POPPLER, "typst and poppler are needed to run the examples")
class Examples(unittest.TestCase):
    def test_examples(self):
        jobs = [(f"{d.name}:{line}", code, conditions(note)) for d in DOCS for line, lang, code, note in fences(d) if lang == "typ"]
        unjudged = []
        for (where, _, _), bad in zip(jobs, in_parallel(lambda j: try_example(j[1], j[2]), jobs)):
            if bad is None:
                unjudged.append(where)
                continue
            with self.subTest(at=where):
                self.assertEqual(bad, [], "\n".join(bad))
        if unjudged:
            print(f"\nNOT VERIFIED (font or package not available here): {', '.join(unjudged)}", file=sys.stderr)
        self.assertLess(len(unjudged), len(jobs), "no example could be verified")

    def test_replacement_tables(self):
        """The messages are those of 0.15; some replacements exist since 0.14."""
        jobs = [(f"{d.name}:{line}", old, message, new) for d in DOCS for line, old, message, new in rows(d, "rows")]
        version = tuple(map(int, re.search(r"(\d+)\.(\d+)", run([TYPST, "--version"], SKILL).stdout).groups()))
        if version < (0, 15):
            print(f"\nNOT VERIFIED (needs Typst 0.15): the messages {'' if version >= (0, 14) else 'and replacements '}in version-upgrade.md", file=sys.stderr)

        def both(job):
            _, old, message, new = job
            return ((try_example(old, [("bare", None), ("error", message)]) if version >= (0, 15) else [])
                    + (try_example(new, [("bare", None)]) if version >= (0, 14) else []))

        for (where, *_), bad in zip(jobs, in_parallel(both, jobs)):
            with self.subTest(at=where):
                self.assertEqual(bad, [], "\n".join(bad))

    def test_replacements_print_what_the_old_form_printed(self):
        """The texts were read from PDFs made by the last version that knew the old form (0.12.0 to 0.14.2)."""
        old_text = {
            "#locate(loc => [#loc.page()])": "1", "#style(s => [#measure([x], s).width])": "5.81pt", "#counter(page).display()": "1", '#state("n", 0).display()': "0",
            '#json.decode("[1]")': "(1,)", "#outline(indent: true)": "Contents1B..11.1C..1", "#outline(fill: repeat[.])": "Contents1B..11.1C..1",
            "#{ show outline.entry: it => it.body; outline(); [= A] }": "Contents1A2B2.1C1A", '#link("")[x]': "x", "$A sect B$": "𝐴∩𝐵", "$diff x$": "𝜕𝑥",
            "$20 degree.c$": "20°C", "$planck.reduce$": "ℏ", "$angle.l x angle.r$": "⟨𝑥⟩", "$plus.circle$": "⊕",
        }
        if tuple(map(int, re.search(r"(\d+)\.(\d+)", run([TYPST, "--version"], SKILL).stdout).groups())) < (0, 14):
            self.skipTest("some replacements exist since 0.14")
        new_form = {old: new for d in DOCS for _, old, _, new in rows(d, "rows")}
        self.assertEqual(set(old_text) - set(new_form), set())

        def printed(code):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "x.typ").write_text(f'#set text(font: "New Computer Modern")\n#set heading(numbering: "1.1")\n{code}\n\n= B\n== C\n', encoding="utf-8")
                r = run([TYPST, "compile", "x.typ", "x.pdf"], tmp)
                return re.sub(r"\.{2,}", "..", re.sub(r"[\s\u2060]", "", run(["pdftotext", "-raw", "x.pdf", "-"], tmp).stdout)) if r.returncode == 0 else r.stderr

        for (old, text), new in zip(old_text.items(), in_parallel(lambda old: printed(new_form[old]), list(old_text))):
            with self.subTest(old=old):
                self.assertEqual(new, text + ("2B2.1C" if "[= A]" in old else "1B1.1C"))

    def test_old_path_calls_draw_the_same_curve(self):
        """The numbers were read from a PDF made by Typst 0.14.2 with its own path function."""
        code = next(c for _, _, c, _ in fences(SKILL / "references" / "version-upgrade.md") if "#let path(" in c)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x.typ").write_text(code.split("#path(")[0] + """
#path(closed: true, ((5pt, 30pt), (0pt, 18pt)), ((45pt, 5pt), (-22pt, 0pt)), ((90pt, 34pt), (0pt, -16pt)), ((40pt, 55pt), (20pt, 0pt)))
#path((0pt, 0pt), ((40pt, 40pt), (-20pt, 0pt), (0pt, -30pt)), (90pt, 0pt))""", encoding="utf-8")
            r = run([TYPST, "compile", "x.typ", "x.pdf"], tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            raw = (Path(tmp) / "x.pdf").read_bytes()
        drawn = b""
        for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
            try:
                drawn += zlib.decompress(m[1])
            except zlib.error:
                pass
        outlines = []       # the versions place the drawing differently, so every point is taken from the start of its outline
        for numbers, operator in re.findall(r"((?:-?[\d.]+\s+){2,6})([mc])\b", drawn.decode("latin-1")):
            points = [float(n) for n in numbers.split()]
            if operator == "m":
                start = points
                outlines.append([])
            else:
                outlines[-1].append([round(n - start[i % 2]) for i, n in enumerate(points)])
        self.assertEqual(outlines, [
            [[0, -18, 18, -25, 40, -25], [62, -25, 85, -12, 85, 4], [85, 20, 55, 25, 35, 25], [15, 25, 0, 18, 0, 0]],
            [[0, 0, 20, 40, 40, 40], [40, 10, 90, 0, 90, 0]]])

    def test_tables_of_changed_text(self):
        jobs = [(f"{d.name}:{line}", *cells) for d in DOCS for line, *cells in rows(d, "prints")]

        def printed(code):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "x.typ").write_text('#set text(font: "Songti SC", lang: "zh")\n' + code, encoding="utf-8")
                r = run([TYPST, "compile", "x.typ", "x.pdf"], tmp)
                return re.sub(r"\s", "", run(["pdftotext", "-raw", "x.pdf", "-"], tmp).stdout) if r.returncode == 0 else r.stderr

        def both(job):
            return printed(job[1]), printed(job[3])

        for (where, markup, shown, _), (before, after) in zip(jobs, in_parallel(both, jobs)):
            with self.subTest(at=where):
                self.assertEqual(before, re.sub(r"\s", "", shown))
                self.assertNotEqual(before, re.sub(r"\s", "", markup), "nothing is lost here")
                self.assertEqual(after, re.sub(r"\s", "", markup))


if __name__ == "__main__":
    unittest.main()
