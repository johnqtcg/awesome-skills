"""check_typst.py finds what it claims to find, and stays quiet otherwise.

Commands: the real command line on small documents (needs typst and poppler).
Prepared:  the real command line on the PDF files in golden/pdf (needs poppler only).
Functions: parsing and geometry (needs nothing).
"""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check_typst.py"
GOLDEN = Path(__file__).resolve().parent / "golden"
TYPST = shutil.which(os.environ.get("TYPST_BIN", "typst"))
POPPLER = all(shutil.which(t) for t in ("pdftotext", "pdftohtml", "pdftoppm"))

spec = importlib.util.spec_from_file_location("check_typst", SCRIPT)
check_typst = importlib.util.module_from_spec(spec)
sys.modules["check_typst"] = check_typst
spec.loader.exec_module(check_typst)

PLAIN = ["--", "--ignore-system-fonts"]     # only the fonts inside typst: the same on every machine
SONG = '#set text(font: "Songti SC", lang: "zh")\n'
# The patterns shown in the reference, so that the example there is known to work.
DOCUMENTED = [a for p in re.findall(r"--ignore '([^']+)'", (SCRIPT.parents[1] / "references/conversion-and-data.md").read_text(encoding="utf-8")) for a in ("--ignore", p)]
CHINESE = "这里是一段足够长的中文说明文字，用来凑足二十个以上的汉字，好让检查生效。\n"
TABLE = "#figure(table(columns: 2, ..range(160).map(str)))\n"

RTL = 'Song 3: שלום עולם, זה \\ הִנֵּה מַה־טּוֹב \\ #text(font: "DejaVu Sans Mono")[لما بدا يتثنى، حبي]'

# Lines that belong beside text: frames, column lines, quotation bars, augmented matrices, struck and underlined text.
LINES = """#rect[#lorem(20)] #strike[strike this] #underline[line] $ mat(1, 2, 3; 4, 5, 6; augment: #2) cancel(x + y) $
#table(columns: (auto, 1fr), stroke: none, table.vline(x: 1), [alpha beta], lorem(12))
#table(columns: 3, table.cell(colspan: 2)[spanning both of the columns here], [a], [b], [c], [d])
#block(stroke: (left: 3pt), inset: (left: 6pt), lorem(12))"""

# (Markdown, Typst that prints it): every form that is written with characters which are not printed.
MARKDOWN = ("""Title
=====

Some ~~old~~ text with a note[^1], a [named link][site], [site] and a[0][1] &amp; more &copy; 2026 a?x=1&copy=2

Mail <me@example.org> or see <https://example.org/x> and \\
go on with `code that
ends here` now

<!-- a comment
over two lines -->

> ```bash
> echo quoted
> ```

- step
  ```go
  x := 1
  ```

[^1]: The note.

[site]: https://example.org/site "Site"
""", r'''Title \ Some #strike[old] text with a note#footnote[The note.], a named link, site and a\[0\]\[1\] & more © 2026 #"a?x=1&copy=2" \
#"Mail me@example.org or see https://example.org/x and" \ go on with #raw("code that ends here") now \
#raw("echo quoted") \ step \ #raw("x := 1")''')

PICTURE = """<svg xmlns="http://www.w3.org/2000/svg" width="60" height="30"><text x="5" y="20" font-family="'Songti SC', serif">图</text></svg>"""


class Case:
    def __init__(self, name, source, args=(), status=0, has=(), lacks=(), files=None, font=None):
        self.name, self.source, self.args, self.status = name, source, list(args), status
        self.has, self.lacks, self.files, self.font = has, lacks, files or {}, font


CASES = [
    # characters without a glyph
    Case("no font has the character", SONG + "陈𬱖", [], 1, ["characters without a glyph", "𬱖 U+2CC56"], font="Songti SC"),
    Case("a later font has the character", '#set text(font: ("Songti SC", "PingFang SC"), lang: "zh")\n陈𬱖', font="PingFang SC"),
    Case("no Chinese font on the machine", "Title 标题", PLAIN, 1, ["2 character(s) on page 1"]),
    Case("the page of the missing character", "a #pagebreak() b #pagebreak() 中", PLAIN, 1, ["1 character(s) on page 3"], ["on page 1:", "on page 2:"]),
    # fonts
    Case("Chinese in code without a font", SONG + "`启动 start`", [], 1, ["fonts the source never named", "page 1"], font="Songti SC"),
    Case("Chinese in code with a font", SONG + '#show raw: set text(font: "Songti SC")\n`启动 start`', font="Songti SC"),
    Case("no named font is installed", '#set text(font: "No Such Font")\nHello', PLAIN, 1, ["not installed here: no such font", "LibertinusSerif: 5 characters"]),
    Case("one named font is installed", '#set text(font: ("No Such Font", "New Computer Modern"))\nHello', PLAIN, 0, ["not installed here"]),
    Case("font named after a short string", '#set text(lang: "zh", font: "Songti SC")\n' + CHINESE, font="Songti SC"),
    Case("font with another name inside the PDF", '#set text(font: "Hiragino Mincho ProN", lang: "ja")\nさくら *さくら*', font="Hiragino Mincho ProN"),
    Case("fallback next to such a font", '#set text(font: "Hiragino Mincho ProN", lang: "ja")\nさくら 한국어', [], 1, ["fonts the source never named", "한국어"], ["HiraMinProN-W3: "], font="Hiragino Mincho ProN"),
    Case("font named in an imported file", '#import "lib.typ": look\n#show: look\n' + CHINESE, files={"lib.typ": '#let look(b) = { set text(font: "Songti SC", lang: "zh"); b }\n'}, font="Songti SC"),
    Case("font named in a package", '#import "@preview/demo:0.1.0": look\n#show: look\nHello', ["--", "--package-cache-path", "cache"], 0,
         files={"cache/preview/demo/0.1.0/typst.toml": '[package]\nname = "demo"\nversion = "0.1.0"\nentrypoint = "lib.typ"\n',
                "cache/preview/demo/0.1.0/lib.typ": '#let look(b) = { set text(font: "Songti SC"); b }\n'}, font="Songti SC"),
    Case("font named in a picture", 'Figure #image("pic/a.svg")', files={"pic/a.svg": PICTURE}, font="Songti SC"),
    Case("font of a picture named nowhere", 'Figure #image("pic/a.svg")', [], 1, ["fonts the source never named"], files={"pic/a.svg": PICTURE.replace("'Songti SC', ", "")}, font="Songti SC"),
    Case("emoji", "done ✅", font="Apple Color Emoji"),
    # layout
    Case("table that cannot break", TABLE, PLAIN, 1, ["overlapping text", "page 1"]),
    Case("table that can break", "#show figure: set block(breakable: true)\n" + TABLE, PLAIN),
    Case("a covered price sign", "#table(columns: (3cm, 2cm), [6ES7214-1AG40-0XB0+6ES7223-1BL32-0XB0], [\\$])", PLAIN, 1, ["overlapping text"]),
    Case("small type close together", "H#sub[2]O, x#super[2]#sub[i], $hat(x)_i^2 / sqrt(y)$, #underline[under], #strike[strike]", PLAIN),
    Case("squeezed Chinese punctuation", SONG + "“（甲）”、《乙》；（丙）。", font="Songti SC"),
    Case("line across the right edge", "`" + "a_very_long_name_" * 8 + "`", PLAIN, 1, ["text outside the page"]),
    Case("text completely below the page", "#set page(height: 6cm, margin: 5mm)\n#block(breakable: false, lorem(400))", PLAIN, 1, ["text outside the page"]),
    Case("text on two pages", "#set page(height: 6cm, margin: 5mm)\n#lorem(400)", PLAIN),
    Case("text over an empty cell", "#table(columns: (3cm, 3cm), [6ES72141AG400XB06ES72231BL], [])", PLAIN, 1, ["text across the border", "page 1: 6ES72141AG400XB06ES72231BL"], ["overlapping"]),
    Case("text past the last column", "#table(columns: (1fr, 3cm), [pump], [6ES72141AG400XB06ES72231BL])", PLAIN, 1, ["text across the border"], ["outside the page"]),
    Case("text beside lines", LINES, PLAIN),
    Case("cells that poppler joins to one word", "#table(columns: 4, inset: (x: 0.3pt, y: 4pt), ..range(100, 116).map(str))", PLAIN),
    Case("lines cut off below", "#block(height: 1cm, clip: true, lorem(60))", PLAIN, 1, ["text cut off by clip", "lines, e.g. at"]),
    Case("a word cut off on the right", "#box(width: 3cm, clip: true)[6ES72141AG400XB06ES72231BL]", PLAIN, 1, ["page 1: 1 lines, e.g. at 6ES72141AG400XB06ES72231BL"]),
    Case("text that fits its box", "#block(clip: true, radius: 4pt, stroke: 1pt, inset: 4pt, lorem(60)) after", PLAIN),
    Case("too many pages", "a #pagebreak() b", ["--pages", "1", *PLAIN], 1, ["expected 1, got 2"]),
    Case("expected number of pages", "a #pagebreak() b", ["--pages", "2", *PLAIN]),
    Case("empty page", "a #pagebreak() #page[] b", PLAIN, 0, ["no text on page 2"]),
    # source text
    Case("Markdown text is missing", "Use `run` now", ["--source", "a.md", *PLAIN], 1, ["text of a.md absent", "line 1", "⟨<name>now⟩"], files={"a.md": "Use `run` <name> now\n"}),
    Case("Markdown text is complete", '#"See a[0](x) and docs, 50 % * 2" `a|b`', ["--source", "a.md", *PLAIN], 0, ["0 absent"],
         files={"a.md": "---\ntitle: not printed\n---\nSee `a[0](x)` and **[docs](https://x.org)**, 50 % * 2\n\n| `a\\|b` |\n|---|\n\n```\n```\n"}),
    Case("Markdown forms that print differently", MARKDOWN[1], ["--source", "a.md", *PLAIN], 0, ["0 absent"], files={"a.md": MARKDOWN[0]}),
    Case("line numbers count the front matter", "a", ["--source", "a.md", *PLAIN], 1, ["line 5: ⟨lost⟩"], files={"a.md": "---\ntitle: x\n---\na\nlost\n"}),
    Case("notes, citation keys and LaTeX are not printed", "A cache helps[1, 2]. After that $1/x$ falls", ["--source", "a.md", *DOCUMENTED, *PLAIN], 0,
         ["3 fragments compared, 0 absent", "ignored in a.md, 3 times: "], files={"a.md": "A cache helps[tang2014, wang2020os]. After that $\\dfrac{1}{x}$ falls\n\n【图 1：结构】\n"}),
    Case("text beside an ignored note is missing", "alpha", ["--source", "a.txt", "--ignore", r"\(note\)", *PLAIN], 1, ["2 fragments compared, 1 absent", "⟨beta⟩"], files={"a.txt": "alpha (note) beta\n"}),
    Case("nothing to ignore", "alpha", ["--source", "a.txt", "--ignore", "zz+", *PLAIN], 0, ["nothing matches --ignore"], files={"a.txt": "alpha\n"}),
    Case("text divided by a page break", '#set page(height: 3cm, margin: 1cm, footer: [Footer])\nalpha beta \\ gamma \\ delta', ["--source", "a.txt", *PLAIN], 0, ["0 absent"], files={"a.txt": "alpha beta gamma delta\n"}),
    Case("word divided at the end of a line", '#set page(width: 3cm, margin: 2mm)\n#set text(lang: "en", hyphenate: true)\ninternationalization of configuration', ["--source", "a.txt", *PLAIN], 0, ["0 absent"],
         files={"a.txt": "internationalization of configuration\n"}),
    Case("only dashes differ", "a -- b", ["--source", "a.txt", *PLAIN], 0, ["only dashes"], files={"a.txt": "a - b\n"}),
    Case("CSV value is missing", "A1 12.50", ["--source", "a.csv", *PLAIN], 1, ["row 3, column no"], files={"a.csv": "no,price\nA1,12.50\nB2,12.50\n"}),
    Case("CSV values in the wrong row", "Ann B2, Bob A1", ["--source", "a.csv", *PLAIN], 0, ["0 absent; each was looked for in the whole PDF, not whether the values of a record stand together"], files={"a.csv": "name,seat\nAnn,A1\nBob,B2\n"}),
    Case("CSV amounts with separators", "A1 1,234.50", ["--source", "a.csv", *PLAIN], 0, ["0 absent"], files={"a.csv": "no,price\nA1,1234.50\n"}),
    Case("CSV column printed in another form", " ".join(f"A{i} 10/{i}" for i in range(1, 7)), ["--source", "a.csv", *PLAIN], 1, ["column day: 6 of 6 values, e.g. row 2: '2026-10-1'"],
         ["row 3"], files={"a.csv": "no,day\n" + "".join(f"A{i},2026-10-{i}\n" for i in range(1, 7))}),
    Case("CSV saved by a Chinese Excel", SONG + "张三", ["--source", "a.csv"], 0, ["1 fragments compared, 0 absent"], files={"a.csv": "姓名\n张三\n".encode("gb18030")}, font="Songti SC"),
    Case("CSV saved by a Western European Excel", "Dübel 5×40 0,18 Öse 1.284,40", ["--source", "a.csv", *PLAIN], 1, ["8 fragments compared, 1 absent", "row 3, column Name: Ö⟨hr⟩"],
         files={"a.csv": "Name;Größe;Preis\nDübel;5×40;0,18\nÖhr;;1.284,40\nÖse;5×40;0,18\n".encode("cp1252")}),
    Case("JSON value is missing", "Ann 3", ["--source", "a.json", *PLAIN], 1, ["column qty"], files={"a.json": '[{"name": "Ann", "qty": 4, "paid": true}]'}),
    Case("file names in the data are not text", "Ann", ["--source", "a.json", "--source", "a.csv", *PLAIN], 0, ["a.json: 1 fragments compared, 0 absent", "a.csv: 1 fragments compared, 0 absent"],
         files={"a.json": '[{"name": "Ann", "picture": "pic/a.svg"}]', "a.csv": "name,picture\nAnn,pic/a.svg\n", "pic/a.svg": PICTURE}),
    Case("file names without their folder", "Ann", ["--source", "a.tsv", *PLAIN], 0, ["1 fragments compared, 0 absent"], files={"a.tsv": "name\tpicture\nAnn\t01 a.svg\n", "pic/01 a.svg": PICTURE}),
    Case("file names in converted data", "Ann", ["--source", "build/a.tsv", *PLAIN], 0, ["1 fragments compared, 0 absent"], files={"build/a.tsv": "name\tpicture\nAnn\ta.svg\n", "pic/a.svg": PICTURE}),
    Case("a file name that names no file", "Ann", ["--source", "a.json", *PLAIN], 1, ["column picture"], files={"a.json": '[{"name": "Ann", "picture": "pic/a.svg"}]'}),
    Case("bibliography field is missing", "Lin Jing. Scheduling in edge computing[D]. Shanghai, 2020.", ["--source", "a.bib", *PLAIN], 1, ["lin: school = East China University"],
         files={"a.bib": "@mastersthesis{lin, author={Lin Jing}, title={Scheduling in {Edge} Computing}, school={East China University}, year={2020}}"}),
    Case("bibliography is complete", "Lin Jing. Scheduling in edge computing[D]. East China University, 2020.", ["--source", "a.bib", *PLAIN], 0, ["1 entries, 1 printed"],
         files={"a.bib": "@mastersthesis{lin, author={Lin Jing}, title={Scheduling in {Edge} Computing}, school={East China University}, year={2020}}"}),
    Case("right-to-left text is complete", RTL, ["--source", "a.txt", *PLAIN], 0, ["1 fragments compared, 0 absent", "right-to-left text, 3 pieces"], files={"a.txt": "Song 3: שלום עולם, זה\nהִנֵּה מַה־טּוֹב\nلما بدا يتثنى، حبي\n"}),
    Case("a right-to-left line is missing", RTL, ["--source", "a.txt", *PLAIN], 1, ["letters of right-to-left text absent", "ش: 0 of 2"], ["ل:"], files={"a.txt": "لما بدا\nشش\n"}),
    # source forms
    Case("Chinese without a language", '#set text(font: "Songti SC")\n' + CHINESE, [], 1, ["without a language"], font="Songti SC"),
    Case("indent that skips paragraphs", SONG + "#set par(first-line-indent: 2em)\n" + CHINESE, [], 1, ["x.typ:2: this form skips"], font="Songti SC"),
    Case("indent of zero", SONG + "#set par(first-line-indent: 0pt)\n" + CHINESE, font="Songti SC"),
    Case("type compared with a string", '#if type(1) == "integer" [x] else [y]', PLAIN, 1, ["x.typ:1: since 0.14"]),
    Case("type compared with a type", "#if type(1) == int [x] else [y]", PLAIN),
    # compiler
    Case("compile error", "a\n#nope", PLAIN, 2, ["compile: FAILED", "unknown variable: nope", "x.typ:2:1"], ["RESULT"]),
    Case("compiler warning", "#show par: set block(spacing: 2em)\na", PLAIN, 1, ["compiler warnings", "has no effect"]),
]


def run(args, cwd, **env):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], cwd=str(cwd), capture_output=True,
                          encoding="utf-8", env={**os.environ, "TYPST_BIN": TYPST or "typst", **env})


def installed_fonts():
    return set(subprocess.run([TYPST, "fonts"], capture_output=True, encoding="utf-8").stdout.split("\n")) if TYPST else set()


@unittest.skipUnless(TYPST and POPPLER, "typst and poppler are needed")
class Commands(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def test_cases(self):
        fonts, absent = installed_fonts(), []

        def one(case):
            work = self.dir / re.sub(r"\W+", "-", case.name)
            work.mkdir()
            for name, content in {"x.typ": case.source, **case.files}.items():
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                (work / name).write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
            return run(["x.typ", "--no-images", *case.args], work)

        chosen = [c for c in CASES if c.font is None or c.font in fonts or absent.append(c.name)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(one, chosen))
        for case, r in zip(chosen, results):
            with self.subTest(case.name):
                self.assertEqual(r.returncode, case.status, r.stdout + r.stderr)
                for text in case.has:
                    self.assertIn(text, r.stdout)
                for text in case.lacks:
                    self.assertNotIn(text, r.stdout)
        if absent:
            print(f"\nNOT VERIFIED (font not installed here): {', '.join(absent)}", file=sys.stderr)

    def test_images_of_all_pages(self):
        (self.dir / "x.typ").write_text("\n#pagebreak()\n".join(f"page {i}" for i in range(8)), encoding="utf-8")
        r = run(["x.typ", "-o", "out.pdf", "--images", "img", "--zoom", "2,7-9", *PLAIN], self.dir)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("(pages 1, 2, 3, 4, 5, 6)", r.stdout)
        self.assertIn("(pages 7, 8)", r.stdout)
        self.assertEqual(re.findall(r"\(page (\d+), large\)|no page (\d+)", r.stdout), [("2", ""), ("7", ""), ("8", ""), ("", "9")])
        self.assertEqual(int.from_bytes((self.dir / "img/large-p7.png").read_bytes()[20:24], "big"), 2000, "height in pixels")
        self.assertTrue((self.dir / "out.pdf").is_file())
        for name in re.findall(r"look at (\S+)", r.stdout):
            self.assertEqual((self.dir / name).read_bytes()[:4], b"\x89PNG")

    def test_long_document_shows_the_faulty_page(self):
        pages = [f"page {i}" for i in range(60)]
        pages[41] = "`" + "a_very_long_name_" * 8 + "`"
        pages[19] = "#block(height: 1cm, clip: true, lorem(60))"
        pages[25] = "#table(columns: (3cm, 3cm), [6ES72141AG400XB06ES72231BL], [])"
        (self.dir / "x.typ").write_text("\n#pagebreak()\n".join(pages), encoding="utf-8")
        r = run(["x.typ", "--images", "img", *PLAIN], self.dir)
        shown = {int(n) for part in re.findall(r"\(pages ([\d, ]+)\)", r.stdout) for n in part.split(",")}
        self.assertTrue({1, 20, 26, 42, 60} <= shown, r.stdout)
        self.assertLessEqual(len(shown), check_typst.SHEET_LIMIT)
        self.assertIn(f"{60 - len(shown)} of 60 pages not rendered", r.stdout)

    def test_old_pdf_is_not_replaced_before_the_comparison(self):
        (self.dir / "x.typ").write_text("alpha", encoding="utf-8")
        for args, kept in ((["x.typ", "--source", "x.pdf"], "x.pdf"), (["x.typ", "-o", "old.pdf", "--source", "old.pdf"], "old.pdf"), (["x.typ", "-o", "x.typ"], "x.typ")):
            with self.subTest(args):
                if kept != "x.typ":
                    shutil.copy(GOLDEN / "pdf/good.pdf", self.dir / kept)
                before = (self.dir / kept).read_bytes()
                r = run([*args, "--no-images", *PLAIN], self.dir)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("copy that file to another name", r.stderr)
                self.assertEqual((self.dir / kept).read_bytes(), before)
        shutil.copy(GOLDEN / "pdf/good.pdf", self.dir / "x.pdf")
        self.assertEqual(run(["x.typ", "--no-images", *PLAIN], self.dir).returncode, 0, "without a comparison the PDF is written as before")

    def test_finished_files_with_their_source(self):
        for name, font in (("good", "New Computer Modern"), ("bad", "No Such Font")):
            (self.dir / f"{name}.typ").write_text(f'#set text(font: "{font}")\nLetter #sys.inputs.no', encoding="utf-8")
            for no in "12":
                subprocess.run([TYPST, "compile", "--ignore-system-fonts", "--input", f"no={no}", f"{name}.typ", f"{name}{no}.pdf"], cwd=self.dir, check=True, capture_output=True)
        for args, status, text in ((["good.typ", "good1.pdf", "good2.pdf", *PLAIN, "--input", "no=1"], 0, "good2.pdf: 1 pages"),
                                   (["bad.typ", "bad1.pdf", *PLAIN, "--input", "no=1"], 1, "fonts the source never named"),
                                   (["bad1.pdf"], 3, "NOT CHECKED: compiler warnings, and whether the fonts"),
                                   (["good.typ", "good1.pdf", *PLAIN], 2, "compile: FAILED")):
            with self.subTest(args):
                r = run(["--no-images", *args], self.dir)
                self.assertEqual(r.returncode, status, r.stdout + r.stderr)
                self.assertIn(text, r.stdout)
        self.assertFalse((self.dir / "good.pdf").exists(), "the sample is not kept")

    def test_many_files_against_one_source(self):
        for name in ("ann", "bob"):
            (self.dir / f"{name}.typ").write_text(name if name == "ann" else f"{name} {'`' + 'a_very_long_name_' * 8 + '`'}", encoding="utf-8")
            subprocess.run([TYPST, "compile", "--ignore-system-fonts", f"{name}.typ"], cwd=self.dir, check=True)
        (self.dir / "names.csv").write_text("name\nann\nbob\neve\n", encoding="utf-8")
        r = run(["ann.pdf", "bob.pdf", "--source", "names.csv", "--images", "img"], self.dir)
        self.assertEqual(r.returncode, 1)
        self.assertIn("row 4", r.stdout)
        self.assertNotIn("row 2", r.stdout)
        self.assertEqual({p.name for p in (self.dir / "img").iterdir()}, {"bob"}, "only files with findings are rendered")

    def test_earlier_pdf_as_source(self):
        for name, text in (("old", "alpha beta \\ gamma"), ("new", "alpha \\ beta")):
            (self.dir / f"{name}.typ").write_text(text, encoding="utf-8")
        run(["old.typ", "--no-images", *PLAIN], self.dir)
        r = run(["new.typ", "--no-images", "--source", "old.pdf", *PLAIN], self.dir)
        self.assertIn("2 fragments compared, 1 absent", r.stdout)
        self.assertIn("⟨gamma⟩", r.stdout)

    def test_contents_list_against_an_earlier_pdf(self):
        head = '#set page(width: %s)\n#set heading(numbering: "1.1")\n%s#outline()\n= One\n= Two\n'
        for name, width, rule in (("old", "20cm", ""), ("same", "14cm", ""), ("bad", "20cm", "#show outline.entry: it => it.indented(none, it.inner())\n")):
            (self.dir / f"{name}.typ").write_text(head % (width, rule), encoding="utf-8")
        run(["old.typ", "--no-images", *PLAIN], self.dir)
        r = run(["same.typ", "--no-images", "--source", "old.pdf", *PLAIN], self.dir)
        self.assertIn(" 0 absent", r.stdout, "another number of leader dots is no difference")
        r = run(["bad.typ", "--no-images", "--source", "old.pdf", *PLAIN], self.dir)
        self.assertIn(" 2 absent", r.stdout)
        self.assertIn("1One⟨…1⟩", r.stdout, "the heading itself still prints 1 One")

    @unittest.skipIf(shutil.which("pdftotext", path="/usr/bin:/bin"), "poppler cannot be hidden here")
    def test_without_poppler(self):
        (self.dir / "x.typ").write_text("a #pagebreak() b", encoding="utf-8")
        r = run(["x.typ", "--images", "img", "--zoom", "2-3", *PLAIN], self.dir, PATH="/usr/bin:/bin")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        for text in ("install poppler", "(pages 1, 2)", "(page 2, large)", "no page 3"):
            self.assertIn(text, r.stdout)
        self.assertNotIn("nothing found by the automatic checks", r.stdout)


@unittest.skipUnless(POPPLER, "poppler is needed")
class Prepared(unittest.TestCase):
    """PDF files made with Typst 0.15.1 from the .typ files next to them."""

    def check(self, name, *args):
        r = run([GOLDEN / "pdf" / f"{name}.pdf", "--no-images", *args], GOLDEN)
        return r.returncode, r.stdout

    def test_faulty_files(self):
        for name, expected in (("overlap", ["overlapping text", "text across the border"]), ("outside", ["text outside the page"]), ("box", ["characters without a glyph"])):
            with self.subTest(name):
                status, out = self.check(name)
                self.assertEqual(status, 1, out)
                found = re.findall("^FINDING (.+)", out, re.M)
                self.assertEqual([f[:len(e)] for f, e in zip(found, expected)], expected, out)
                self.assertEqual(len(found), len(expected), out)

    def test_correct_file(self):
        status, out = self.check("good", "--pages", "2", "--source", GOLDEN / "data" / "orders.csv")
        self.assertEqual(status, 3, out)
        self.assertIn("0 absent", out)
        self.assertEqual(re.findall("NOT CHECKED: (.{17})|FINDING", out), ["compiler warnings"], out)

    def test_pdf_of_another_program(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "other.pdf"
            other.write_bytes((GOLDEN / "pdf/box.pdf").read_bytes() + b"\n%/ObjStm\n")
            r = run([other, other, "--no-images"], tmp)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertEqual(r.stdout.count("NOT CHECKED: boxes for missing characters"), 1, r.stdout)

    def test_file_that_is_not_a_pdf(self):
        r = run([GOLDEN / "pdf" / "good.typ", "--no-images"], GOLDEN, TYPST_BIN="/nonexistent")
        self.assertEqual(r.returncode, 3)
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.pdf"
            broken.write_text("hello")
            r = run([broken], tmp)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("poppler cannot read it", r.stdout)


class Functions(unittest.TestCase):
    def test_wrong_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.typ", "b.pdf", "c.docx"):
                (Path(tmp) / name).write_text("x")
            for args, text in ((["a.typ", "a.typ"], "one .typ file"), (["a.typ", "b.pdf", "-o", "c.pdf"], "-o names the PDF"), (["b.pdf", "--source", "c.docx"], "cannot compare c.docx"), (["none.pdf"], "no such file"),
                               (["b.pdf", "--ignore", "("], "not a regular expression"), (["b.pdf", "--ignore", "a*"], "matches the empty string"),
                               (["b.pdf", "--zoom", "3-"], "not a list of pages"), (["b.pdf", "--zoom", "5-3"], "not a list of pages"),
                               (["b.pdf", "--zoom", "2", "--no-images"], "needs images"), (["b.pdf", "b.pdf", "--zoom", "2"], "takes one document")):
                with self.subTest(args):
                    r = run(args, tmp)
                    self.assertEqual(r.returncode, 2)
                    self.assertIn(text, r.stderr)

    def test_without_typst(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "x.typ").write_text("a")
            r = run(["x.typ"], tmp, TYPST_BIN="/nonexistent/typst")
        self.assertEqual(r.returncode, 3)
        self.assertIn("NOT CHECKED: anything", r.stdout)

    def test_result_of_a_partial_run(self):
        report = check_typst.Report()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report.close(), 0)
            report.skip("x")
            self.assertEqual(report.close(), 3)
            report.finding("t", ["a"])
            self.assertEqual(report.close(), 1)

    def test_markdown(self):
        def options(text):
            return [o for _, o, _ in check_typst.markdown_fragments(text)]
        def words_only(text):
            return [o[-1].strip() for o in options(text) if o[0].strip()]
        self.assertEqual(words_only("# `a` [b `c`](u) ![pic](p.png)"), ["a", "b", "c"])
        self.assertEqual(options("```\n<x> **y**\n```\n"), [["<x> **y**"]])
        self.assertEqual(words_only("<name> x<br>"), ["<name> x"])
        self.assertEqual(options("```\n```go\n**y**\n```\n"), [["```go"], ["**y**"]], "only a bare fence ends the code")
        self.assertEqual(options("|---|:--:|\n***\n"), [])
        self.assertEqual(words_only("| `a\\|b` | c |"), ["a|b", "c"])

    def test_hyphen_at_the_end_of_a_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "a.txt"
            source.write_text("a well-known case\n-5\n")
            total, lost, changed, _ = check_typst.missing_text(source, ["a well\nknown case 5"])
        self.assertEqual(([w for w, *_ in lost], [w for w, *_ in changed]), (["line 2"], ["line 1"]))

    def test_bibtex(self):
        entries = check_typst.bib_entries('@Book{k, title = {A {B}, c}, year = 1998, note = "x, {y}"}\n@comment{z, a = {b}}')
        self.assertEqual(entries, [("k", "book", {"title": "{A {B}, c}", "year": "1998", "note": "x, {y}"})])

    def test_author_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            bib = Path(tmp) / "a.bib"
            bib.write_text("@book{k, title={T}}")
            text = "LI K, CHEN Y, 等. Title. 张伟, 李娜, 等. 题名. LI K, et al. Title."
            self.assertEqual(check_typst.check_bibliography(bib, text)[3], ["CHEN Y, 等"])

    def test_boxes(self):
        word = check_typst.overlaps
        self.assertEqual(word([(0, 0, 50, 10, "left"), (40, 0, 60, 10, "right")]), [("left", "right")])
        self.assertEqual(word([(0, 0, 50, 10, "left"), (50, 0, 60, 10, "right")]), [])
        self.assertEqual(word([(0, 0, 50, 10, "left"), (0, 0, 50, 10, "---")]), [])
        self.assertEqual(word([(0, 0, 30, 10, "甲）"), (21, 0, 41, 10, "（乙")]), [])

    def test_glyph_zero(self):
        import zlib

        def pdf(content, font=b"/Type0"):
            stream = zlib.compress(content)
            return (b"%PDF-1.7\n1 0 obj <</Type/Catalog/Pages 2 0 R>> endobj 2 0 obj <</Type/Pages/Kids[3 0 R 6 0 R]/Count 2>> endobj "
                    b"3 0 obj <</Type/Page/Resources 4 0 R/Contents 5 0 R>> endobj 6 0 obj <</Type/Page>> endobj "
                    b"4 0 obj <</Font<</f0 7 0 R>>>> endobj 7 0 obj <</Type/Font/Subtype" + font + b">> endobj "
                    b"5 0 obj <</Length " + str(len(stream)).encode() + b"/Filter/FlateDecode>> stream\n" + stream + b"\nendstream endobj")

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.pdf"
            for content, font, expected in (
                (b"BT /f0 11 Tf [(\\000\\001\\000\\000)-3(\\000\\000)]TJ ET", b"/Type0", {1: 2}),
                (b"BT /f0 11 Tf <00010000> Tj ET", b"/Type0", {1: 1}),
                (b"/f0 11 Tf /Span<</ActualText(\\000\\000)>>BDC (\\001\\000\\000\\001)Tj EMC", b"/Type0", {}),
                (b"BT /f0 11 Tf (\\000\\000) Tj ET", b"/TrueType", {}),
            ):
                with self.subTest(content):
                    f.write_bytes(pdf(content, font))
                    self.assertEqual({no: n for no, (n, *_) in enumerate(check_typst.drawings(f), 1) if n}, expected)
            f.write_bytes(b"%PDF-1.7 5 0 obj <</Type/ObjStm>> endobj")
            self.assertIsNone(check_typst.drawings(f))

    def test_drawing(self):
        strings, lines = check_typst.drawn(
            b"q 2 0 0 2 10 20 cm 0 0 m 0 30 l S 5 0 m 5 30 l 9 30 l h f Q 0 0 m 40 0 l S 0 0 m 40 40 l S 7 8 20 30 re S 60 1 m 70 1 l 60 9 l h S "
            b"q 0 0 50 50 re W n 10 10 90 90 re W* n BT 1 0 0 1 12 14 Tm /f0 9 Tf (a\\)b) Tj ET Q BT (c) Tj ET")
        self.assertEqual(lines, [(10, 20, 80), (27, 8, 38), (7, 8, 38), (60, 1, 9)], "position and length on the page; filled shapes, level and slanted lines do not count")
        self.assertEqual(strings, [(b"f0", b"a)b", (12, 14), (10, 10, 50, 50)), (b"f0", b"c", (0, 0), None)])

    def test_fonts_of_a_package_that_is_not_found(self):
        report, before = check_typst.Report(), check_typst.fonts_of
        check_typst.fonts_of = lambda *_: set()
        self.addCleanup(setattr, check_typst, "fonts_of", before)
        with contextlib.redirect_stdout(io.StringIO()):
            check_typst.check_fonts({"Odd": [3, "abc", [1]]}, ({}, {}, ["@preview/none:9.9.9"]), [], "typst", [], report)
            self.assertEqual(report.close(), 3)

    def test_choice_of_pages(self):
        self.assertEqual(check_typst.pick_pages(3, [2]), [1, 2, 3])
        pick = check_typst.pick_pages(500, [77, 300])
        self.assertTrue({1, 77, 300, 500} <= set(pick))
        self.assertLessEqual(len(pick), check_typst.SHEET_LIMIT)

    def test_unknown_package_is_not_a_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.typ"
            f.write_text('#import "@preview/none:9.9.9": x\n#include "b.typ"\n')
            (Path(tmp) / "b.typ").write_text("#include \"a.typ\"\n")
            local, packages, absent = check_typst.typ_files(f, ["--package-cache-path", tmp])
        self.assertEqual({p.name for p in local}, {"a.typ", "b.typ"})
        self.assertEqual((packages, absent), ({}, ["@preview/none:9.9.9"]))


if __name__ == "__main__":
    unittest.main()
