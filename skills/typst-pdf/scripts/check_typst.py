#!/usr/bin/env python3
"""Compile a Typst document and report problems that the compiler does not mention.

Usage:
  check_typst.py report.typ [-o report.pdf] [--source notes.md] [-- extra typst arguments]
  check_typst.py letter.typ out/*.pdf [--source data.csv] (files compiled from letter.typ before)
  check_typst.py out/*.pdf                                (as above, without the check of the fonts)

Reports compiler errors and warnings, characters without a glyph, fonts the source never named,
overlapping text, text outside the page, across a border or cut off, source text and bibliography
fields that are absent from the PDF, and source forms that go wrong silently. A source can also be
an earlier PDF of the document. It then writes page images to look at.

Exit status: 0 nothing found, 1 findings, 2 compilation failed (or wrong arguments), 3 some checks
could not run.
Needs Python 3.9 and `typst` (or the environment variable TYPST_BIN); the checks on the PDF need
poppler (pdftotext, pdftohtml, pdftoppm).
"""
import argparse
import collections
import csv
import functools
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zlib
from pathlib import Path

POPPLER = ("pdftotext", "pdftohtml", "pdftoppm")
MAX_LINES = 12          # findings printed per category
SHEET_LIMIT = 24        # pages rendered for viewing
PER_SHEET = 6
# Fonts embedded in the typst binary, by the names they carry inside a PDF.
EMBEDDED = ("libertinusserif", "newcm", "dejavusansmono")
# poppler returns right-to-left text in the order seen on the page and moves its vowel signs.
RTL = "[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]"
RTL_TEXT = re.compile(rf"{RTL}(?:[\W\d_]*{RTL})*")
TEXT_SOURCES = (".md", ".markdown", ".csv", ".tsv", ".json", ".txt", ".bib", ".yaml", ".yml", ".pdf")
HTML_TAGS = r"/?(?:a|b|br|center|code|details|div|em|h[1-6]|hr|i|img|kbd|li|ol|p|pre|span|strong|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul)\b[^>]*"


def run(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, encoding="utf-8", errors="replace")


def read_text(path):
    """UTF-8, or the encoding of an older Excel: GB18030 in China, Windows-1252 in Western Europe."""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Chinese characters take two bytes above 0x7F, a Western letter stands alone between ASCII letters.
        alone = len(re.findall(rb"(?<![\x80-\xff])[\x80-\xff](?![\x80-\xff])", raw))
        western = alone > sum(b > 127 for b in raw) / 2
        return raw.decode("cp1252" if western else "gb18030", errors="replace")


# --- source text --------------------------------------------------------------
def norm(text):
    """Text without whitespace, compatibility forms or quote styles, for comparison."""
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("“”‘’", "\"\"''"))
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = re.sub(r"[\s\u00ad\u200b-\u200f\u2060\ufeff]+", "", text)
    return re.sub(r"\.{4,}", "…", text)         # the dots of a table of contents; their number depends on the version


def loosen(text):
    """Ignore what typography and Markdown emphasis may legitimately change."""
    text = re.sub(r"[-\u2010-\u2015\u2212]+", "-", re.sub(r"[*_]", "", text))
    return re.sub(r"(?<=[A-Za-z])-(?=[a-z])", "", text)     # poppler drops this one at the end of a line


def markdown_fragments(text):
    out, fence, comment = [], None, False
    text = re.sub(r"\A---\n.*?\n---\n", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)      # keeps the line numbers
    link = re.compile(r"\s{0,3}\[([^\]^][^\]]*)\]:\s+\S+(?:\s+[\"'(].*)?\s*")      # [name]: address
    names = {m[1].lower() for m in map(link.fullmatch, text.splitlines()) if m}

    def linked(m):
        """The text of a link whose address stands elsewhere; brackets that are no link stay."""
        return m[0] if (m[3] or m[2]).lower() not in names else " \0 " if m[1] else m[2]

    for no, line in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*(?:>\s*)*(`{3,}|~{3,})", line)
        if fence:
            if m and m[1].startswith(fence) and not line[m.end():].strip():
                fence = None
            else:
                out.append((f"line {no}", [re.sub(r"^\s*(?:>\s?)+", "", line) if quoted else line], None))
            continue
        if m:
            fence, quoted = m[1], ">" in m[0]
            continue
        if comment or re.match(r"\s*<!--(?!.*-->)", line):
            comment = "-->" not in line
            continue
        if link.fullmatch(line) or re.fullmatch(r"[\s|:>=-]*", line) or re.fullmatch(r"\s*(\*\s*){3,}|\s*(_\s*){3,}", line):
            continue
        line = re.sub(r"^\s*(?:>\s?|#{1,6}\s+|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+|\[\^[^\]]+\]:)+", "", line)
        line = re.sub(r"(?<!\\)\\$", "", line)                 # a line break
        table = line.lstrip().startswith("|")
        # Inside a table a pipe is escaped with a backslash, also in code.
        cells = [c.replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))] if table else [line]
        for cell in cells:
            code = []
            # Links can contain code and code can contain link syntax, so code is set aside first.
            cell = re.sub(r"(`+)(.+?)\1", lambda m: code.append(m[2]) or f"\x01{len(code) - 1}\x02", cell)
            cell = re.sub(r"!\[[^\]]*\]\([^)]*\)|\[\^[^\]]+\]", " \0 ", cell)       # pictures, footnote marks
            cell = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)
            cell = re.sub(r"(!?)\[([^\]]*)\](?:\[([^\]]*)\])?", linked, cell)
            cell = re.sub(r"<((?:https?|ftp|mailto):[^\s<>]+|[\w.+-]+@[\w.-]+)>", r"\1", cell)
            cell = re.sub(f"<(?:{HTML_TAGS})>|<!--.*?-->", " \0 ", cell)
            cell = re.sub(r"(?<!\\)`+", " \0 ", cell)           # code that began or ends on another line
            cell = re.sub(r"&#?\w+;", lambda m: html.unescape(m[0]), cell)
            cell = re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", cell)
            for piece in re.split(r"\*\*|__|~~|\0|(\x01\d+\x02)", cell):
                if piece and piece.startswith("\x01"):
                    out.append((f"line {no}", [code[int(piece[1:-1])]], None))
                elif piece:
                    out.append((f"line {no}", [piece, re.sub(r"(?<!\w)_|_(?!\w)|\*", "", piece)], None))
    return out


@functools.lru_cache(maxsize=None)
def folders_near(folder):
    """The folder, the one above it (data is often converted into a folder of its own), and the folders in both."""
    return [d for base in (folder, folder.parent) for d in (base, *base.glob("*/"))]


def is_file_name(value, path):
    """True for the name of a file near the data, such as a picture; it is not meant to be printed."""
    return bool(re.fullmatch(r".{1,200}\.(?=\w*[A-Za-z])\w{2,5}", value)) and any((d / value).is_file() for d in folders_near(path.parent))


def fragments(path):
    """[(where, accepted spellings, column)] for every piece of text the PDF should contain."""
    kind = path.suffix.lower()
    if kind == ".pdf":              # an earlier edition of the document
        pages = run(["pdftotext", "-raw", path, "-"]).stdout.split("\f")
        return [(f"page {n}", [line], None) for n, page in enumerate(pages, 1) for line in page.splitlines()]
    text = read_text(path)
    if kind in (".md", ".markdown"):
        return markdown_fragments(text)
    if kind in (".csv", ".tsv"):
        first = text.split("\n", 1)[0]
        rows = list(csv.reader(text.splitlines(), delimiter=max(",;\t", key=first.count)))     # Excel writes ; where the comma is the decimal sign
        head = rows[0] if rows else []
        return [(f"row {i}", [cell], head[k] if k < len(head) else str(k + 1))
                for i, row in enumerate(rows[1:], 2) for k, cell in enumerate(row) if not is_file_name(cell, path)]
    if kind == ".json":
        found = []

        def walk(value, key):
            if isinstance(value, dict):
                for k, v in value.items():
                    walk(v, k)
            elif isinstance(value, list):
                for v in value:
                    walk(v, key)
            elif isinstance(value, (str, int, float)) and not isinstance(value, bool) and not is_file_name(str(value), path):
                found.append(("value", [str(value)], key))

        walk(json.loads(text), None)
        return found
    return [(f"line {i}", [line], None) for i, line in enumerate(text.splitlines(), 1)]


def divide(options, pattern, taken):
    """Move what matches the pattern to the counter `taken`; the text around it is still compared."""
    taken.update(m[0] for m in pattern.finditer(options[0]))
    parts = [pattern.sub("\0", o).split("\0") for o in options]
    return zip(*(parts if len({len(p) for p in parts}) == 1 else parts[:1]))


def rtl_letters(texts):
    return collections.Counter(c for t in texts for c in unicodedata.normalize("NFKC", t) if c.isalpha() and re.match(RTL, c))


def missing_text(source, pages, ignore=None, rtl=None):
    """(compared, absent, changed, ignored): fragments of the source that occur nowhere in the PDF text.

    Right-to-left text is collected in the counter `rtl` instead."""
    plain = [norm(p) for p in pages]
    text = "".join(plain)
    loose = loosen(text)
    lost, changed, total, dropped = [], [], collections.Counter(), collections.Counter()
    found = fragments(source)
    for pattern, taken in ((ignore, dropped), (RTL_TEXT, collections.Counter() if rtl is None else rtl)):
        if pattern:
            found = [(where, part, column) for where, options, column in found for part in divide(options, pattern, taken)]

    def across_pages(f):
        return any(f[:k] in a and f[k:] in b for a, b in zip(plain, plain[1:]) for k in range(len(f) - 1, 0, -1))

    for where, options, column in found:
        options = [o for o in dict.fromkeys(norm(o) for o in options) if o]
        if not options:
            continue
        total[column] += 1
        if any(o in text for o in options):
            continue
        # Header and footer text sits between the halves of a fragment that a page break splits.
        if len(lost) < 300 and any(across_pages(o) for o in options):
            continue
        if any(loosen(o) in loose for o in options):
            changed.append((where, column, options[0]))
            continue
        f = options[-1]
        k = next((k for k in range(len(f), 0, -1) if f[:k] in text), 0)
        lost.append((where, column, f"{f[max(0, k - 10):k]}⟨{f[k:k + 20]}⟩", f))
    return total, lost, changed, dropped


def describe_lost(total, lost):
    """One line per absent fragment, or per column when most of a column is absent."""
    by_column = collections.Counter(c for _, c, _, _ in lost if c is not None)
    whole = {c for c, n in by_column.items() if n >= 5 and n > total[c] / 2}
    lines = []
    for c in sorted(whole):
        first = next(x for x in lost if x[1] == c)
        lines.append(f"column {c}: {by_column[c]} of {total[c]} values, e.g. {first[0]}: {first[3]!r} (left out, or formatted differently?)")
    return lines + [f"{w}{f', column {c}' if c is not None else ''}: {t}" for w, c, t, _ in lost if c not in whole]


# --- bibliography -------------------------------------------------------------
# Fields that identify a work of this type; a style that drops one leaves a broken entry.
SCHOOL = ("school", "institution", "publisher", "year")
ESSENTIAL = {
    "article": ("journal", "journaltitle", "year", "volume"), "book": ("publisher", "year"),
    "phdthesis": SCHOOL, "mastersthesis": SCHOOL, "thesis": SCHOOL,
    "techreport": ("institution", "publisher", "year"), "report": ("institution", "publisher", "year"),
    "inproceedings": ("booktitle", "year"), "conference": ("booktitle", "year"),
    "online": ("url", "year"), "misc": ("url", "year"),
}


def bib_entries(text):
    """[(key, type, {field: value})] of a BibTeX file."""
    out = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s{}]+)\s*,", text):
        fields, i = {}, m.end()
        while True:
            f = re.compile(r"[\s,]*([A-Za-z][\w-]*)\s*=\s*").match(text, i)
            if not f:
                break
            i = start = f.end()
            depth, quoted = 0, False
            while i < len(text):
                c = text[i]
                if c == "\\":
                    i += 2
                    continue
                if c == '"' and depth == 0:
                    quoted = not quoted
                elif c == "{":
                    depth += 1
                elif c == "}":
                    if depth == 0:
                        break
                    depth -= 1
                elif c == "," and depth == 0 and not quoted:
                    break
                i += 1
            fields[f[1].lower()] = text[start:i].strip().strip('"')
        out.append((m[2], m[1].lower(), fields))
    return [e for e in out if e[1] not in ("comment", "string", "preamble")]


def squeeze(text):
    """Letters and digits only, so that braces, case and punctuation do not matter."""
    return re.sub(r"[\W_]+", "", re.sub(r"\\[A-Za-z]+", "", norm(text))).lower()


def check_bibliography(path, text):
    """(entries, printed, lost fields, Latin author lists ended with 等)."""
    entries, body = bib_entries(read_text(path)), squeeze(text)

    def fields(kind, f, window, present):
        values = [(n, squeeze(f.get(n, ""))) for n in ESSENTIAL.get(kind, ("year",))]
        return [n for n, v in values if v and (v in window) == present]

    printed = []
    for key, kind, f in entries:
        title = squeeze(f.get("title", ""))
        # A title can also occur in the text or inside a URL: take the place that looks most like an entry.
        spots = [m.start() for m in re.finditer(re.escape(title), body)] if title else []
        if spots:
            best = max(spots, key=lambda i: (len(fields(kind, f, body[i + len(title):i + 600], True)), i))
            printed.append((best, key, kind, f))
    printed.sort(key=lambda e: e[0])
    ends = [e[0] for e in printed[1:]] + [len(body)]
    lost = [f"{key}: {n} = {f[n].strip('{}')}" for (at, key, kind, f), end in zip(printed, ends)
            for n in fields(kind, f, body[at:end], False)]
    latin = re.findall(r"[A-Z][\w'’-]*(?: [A-Z][\w.]*)*, ?等(?=[.,])", text)
    return len(entries), len(printed), lost, latin


# --- .typ files ---------------------------------------------------------------
def package_folders(extra):
    """Folders that may hold downloaded packages, most specific first."""
    given = [extra[i + 1] for i, a in enumerate(extra[:-1]) if a in ("--package-cache-path", "--package-path")]
    env = [os.environ.get(v) for v in ("TYPST_PACKAGE_CACHE_PATH", "TYPST_PACKAGE_PATH")]
    home = Path.home()
    usual = [home / "Library/Caches/typst/packages", home / "Library/Application Support/typst/packages",
             Path(os.environ.get("XDG_CACHE_HOME", home / ".cache")) / "typst/packages",
             Path(os.environ.get("XDG_DATA_HOME", home / ".local/share")) / "typst/packages"]
    usual += [Path(os.environ[v]) / "typst/packages" for v in ("LOCALAPPDATA", "APPDATA") if v in os.environ]
    return [Path(p) for p in given + env if p] + usual


def typ_files(typ, extra):
    """({file: text} reached through local imports, {file: text} of packages, packages not found)."""
    root = next((Path(extra[i + 1]) for i, a in enumerate(extra[:-1]) if a == "--root"), typ.parent)
    local, queue, wanted = {}, [typ], []
    while queue:
        f = queue.pop().resolve()
        if f in local or not f.is_file():
            continue
        local[f] = read_text(f)
        for name in re.findall(r"""\b(?:import|include)\s+"([^"\n]+)\"""", local[f]):
            m = re.fullmatch(r"@([\w-]+)/([\w-]+):([\d.]+)", name)
            if m:
                wanted.append(m.groups())
            else:
                queue.append(root / name.lstrip("/") if name.startswith("/") else f.parent / name)
    packages, absent, folders = {}, [], package_folders(extra)
    while wanted:
        spec = wanted.pop()
        folder = next((p.joinpath(*spec) for p in folders if p.joinpath(*spec).is_dir()), None)
        if folder is None:
            absent.append("@{}/{}:{}".format(*spec))
            continue
        for f in folder.rglob("*.typ"):
            if f not in packages:
                packages[f] = read_text(f)
                wanted += re.findall(r'"@([\w-]+)/([\w-]+):([\d.]+)"', packages[f])
    return local, packages, sorted(set(absent))


def silent_forms(local, packages):
    """Forms that compile without a message and are always wrong."""
    out = []
    chinese = sum(len(re.findall(r"[\u4e00-\u9fff]", re.sub(r"(?<!:)//.*", "", t))) for t in local.values())
    if chinese > 20 and not any(re.search(r"\blang:", t) for t in [*local.values(), *packages.values()]):
        out.append('Chinese text without a language: the contents title, "Figure 1" and "Table 1" print in English; '
                   'add #set text(lang: "zh", region: "cn")')
    for f, text in local.items():
        for no, line in enumerate(text.splitlines(), 1):
            code = re.sub(r"(?<!:)//.*", "", line)
            if chinese and re.search(r"first-line-indent:\s*(?!0(?:\.0*)?(?:em|pt|cm|mm))[\d.]+(?:em|pt|cm|mm)", code):
                out.append(f"{f.name}:{no}: this form skips the first paragraph after every heading, list and figure; "
                           "write first-line-indent: (amount: 2em, all: true)")
            if re.search(r"""\btype\([^()]*(?:\([^()]*\)[^()]*)*\)\s*[!=]=\s*["']""", code):
                out.append(f"{f.name}:{no}: since 0.14 type(x) never equals a string; compare with str, int, array …")
    return out


# --- layout -------------------------------------------------------------------
def words(pdf):
    """[(width, height, [(x0, y0, x1, y1, word)])] per page, including text beside the page."""
    data = pdf.read_bytes()
    # poppler leaves out text that lies completely outside a page, so it reads a copy with larger pages.
    pad = 0 if b"/ObjStm" in data else 3000

    def grow(m):
        x0, y0, x1, y1 = map(float, m[1].split())
        return b"/MediaBox[%f %f %f %f]" % (x0 - pad, y0 - pad, x1 + pad, y1 + pad)

    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "large.pdf"
        copy.write_bytes(re.sub(rb"/MediaBox\s*\[([-\d.\s]+)\]", grow, data) if pad else data)
        listing = run(["pdftotext", "-bbox", copy, "-"]).stdout
    pages, cur = [], None
    for line in listing.splitlines():
        m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', line)
        if m:
            cur = (float(m[1]) - 2 * pad, float(m[2]) - 2 * pad, [])
            pages.append(cur)
            continue
        m = re.search(r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>', line)
        if m and cur:
            cur[2].append((*(float(v) - pad for v in m.groups()[:4]), html.unescape(m[5])))
    return pages


def core(word):
    """The box without full-width punctuation at its ends: its blank half is squeezed on purpose."""
    x0, y0, x1, y1, text = word
    wide = "".join(c for c in set(text) if not c.isalnum() and unicodedata.east_asian_width(c) in "WFA")
    if wide:
        x0 += (y1 - y0) * (len(text) - len(text.lstrip(wide)))
        x1 -= (y1 - y0) * (len(text) - len(text.rstrip(wide)))
    return x0, y0, max(x0, x1), y1, text


def overlaps(ws):
    """Pairs of words whose boxes share more than a third of the smaller box."""
    hits, active = [], []
    ws = [core(w) for w in ws if any(c.isalnum() or unicodedata.category(c) == "Sc" for c in w[4])]
    for a in sorted(ws, key=lambda w: w[1]):
        active = [b for b in active if b[3] > a[1] + 1]
        for b in active:
            dx, dy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            small = min((w[2] - w[0]) * (w[3] - w[1]) for w in (a, b))
            if dx > 1 and dy > 1 and small > 0 and dx * dy > 0.35 * small:
                hits.append((b[4], a[4]))
        active.append(a)
    return hits


def outside(width, height, ws):
    return [w[4] for w in ws if w[0] < -1 or w[1] < -1 or w[2] > width + 1 or w[3] > height + 1]


def across_lines(height, ws, strings, lines):
    """Words that a vertical line passes through: they left their cell or box."""
    out = []
    for x0, y0, x1, y1, text in map(core, ws):
        low, high, middle = height - y1, height - y0, height - (y0 + y1) / 2
        # In a narrow table poppler joins the texts of several cells to one word; there a new text starts at the line.
        if any(x0 + 2 < x < x1 - 2 and a <= middle <= b
               and not any(abs(at - x) < 3 and low <= base <= high for _, _, (at, base), _ in strings) for x, a, b in lines):
            out.append(text)
    return out


def cut_off(height, ws, strings):
    """The first word of every text that starts outside its clipping box, or runs out of it on the right."""
    out = []
    for (x, y), box in dict.fromkeys((at, clip) for _, _, at, clip in strings if clip):
        word = next((w for w in ws if w[0] - 1 <= x <= w[2] and w[1] <= height - y <= w[3]), None)
        if not (box[0] - 1 <= x <= box[2] + 1 and box[1] - 1 <= y <= box[3] + 1) or word and word[2] > box[2] + 2:
            out.append(word[4] if word else "?")
    return out


# --- fonts and glyphs ---------------------------------------------------------
def font_usage(pdf):
    """{font: [number of characters, sample, pages]}"""
    family, use, page = {}, collections.OrderedDict(), 0
    for line in run(["pdftohtml", "-xml", "-i", "-nodrm", "-stdout", pdf]).stdout.splitlines():
        m = re.search(r'<page number="(\d+)"', line)
        if m:
            page = int(m[1])
        m = re.search(r'<fontspec id="(\d+)" size="[-\d.]+" family="([^"]*)"', line)
        if m:
            name = re.sub(r"^[A-Z]{6}\+", "", m[2])
            family[m[1]] = re.sub(r"-Identity-[HV]$", "", name)
        m = re.search(r'<text [^>]*font="(\d+)"[^>]*>(.*)</text>', line)
        if m:
            text = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", m[2])))
            entry = use.setdefault(family.get(m[1], "?"), [0, "", []])
            entry[0] += len(text)
            entry[1] += text[: max(0, 24 - len(entry[1]))]
            if text and page not in entry[2]:
                entry[2].append(page)
    return use


def show(chars):
    return " ".join(f"{c} U+{ord(c):04X}" if unicodedata.category(c) != "Co" else f"U+{ord(c):04X}" for c in dict.fromkeys(chars))


def squash(name):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", name.lower())


def picture_fonts(folders):
    """Fonts that SVG pictures in these folders ask for; the text of a picture is printed with them."""
    found = set()
    for f in {f for d in folders for pattern in ("*.svg", "*/*.svg") for f in d.glob(pattern)}:
        for names in re.findall(r"""font-family\s*[:=]\s*("[^"]*"|'[^']*'|[^;"'>]+)""", read_text(f)):
            found |= {squash(n) for n in names.split(",")}
    return {n for n in found if len(n) > 2 and n not in ("serif", "sansserif", "monospace")}


def named_fonts(texts):
    """Every string in the sources; collecting too much only hides a finding."""
    names = {squash(s) for t in texts for s in re.findall(r'"((?:[^"\\\n]|\\.)*)"', t)}
    return {n for n in names if len(n) > 2}


def fonts_of(families, sample, typst, extra):
    """Names inside a PDF of the fonts that these families print the sample with; "Hiragino Mincho ProN" is HiraMinProN-W3 there."""
    options = [a for i, a in enumerate(extra) if re.match("--(ignore-(system|embedded)-fonts|font-path)", a) or i and extra[i - 1] == "--font-path"]
    names = [n for n in run([typst, "fonts", *options]).stdout.splitlines() if squash(n) in families]
    with tempfile.TemporaryDirectory() as folder:
        probe = Path(folder) / "probe.typ"
        probe.write_text("#for f in json(bytes(%s)) { text(font: f, fallback: false, %s) }" % tuple(
            json.dumps(t, ensure_ascii=False) for t in (json.dumps(names, ensure_ascii=False), sample)), encoding="utf-8")
        run([typst, "compile", *options, probe, probe.with_suffix(".pdf")])
        return {f.split("-")[0] for f in font_usage(probe.with_suffix(".pdf"))}


def pdf_objects(data):
    """{number: (dictionary, stream or None)} for the uncompressed object layout that Typst writes."""
    objects, at = {}, 0
    while True:
        m = re.compile(rb"\b(\d+) 0 obj\b").search(data, at)
        end = data.find(b"endobj", m.end()) if m else -1
        if end < 0:
            return objects
        start = data.find(b"stream", m.end(), end)
        size = re.search(rb"/Length (\d+)", data[m.end():start]) if start >= 0 else None
        if size is None:
            objects[int(m[1])] = (data[m.end():end], None)
            at = end + 6
            continue
        body = start + (8 if data[start + 6:start + 8] == b"\r\n" else 7)
        objects[int(m[1])] = (data[m.end():start], data[body:body + int(size[1])])
        at = body + int(size[1])


def times(a, b):
    """The product of two PDF matrices."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def drawn(content):
    """What a page's content stream draws: [(font resource, bytes, start, clipping box)] and vertical lines [(x, y0, y1)]."""
    token = re.compile(rb"/([^\s/\[\]()<>]+)|<<|\(|<([0-9A-Fa-f\s]*)>|([-+]?(?:\d+\.?\d*|\.\d+))|([A-Za-z]+\*?)")
    strings, lines, saved, numbers, points, edges = [], [], [], [], [], []
    matrix = text = (1, 0, 0, 1, 0, 0)
    name = font = b""
    clip, i = None, 0

    def place(x, y):
        return x * matrix[0] + y * matrix[2] + matrix[4], x * matrix[1] + y * matrix[3] + matrix[5]

    while True:
        m = token.search(content, i)
        if not m:
            return strings, lines
        i = m.end()
        if m[1]:
            name = m[1]
        elif m[3]:
            numbers.append(float(m[3]))
        elif m[0] == b"<<":                 # marked content, may hold /ActualText
            i = content.find(b">>", i) + 2
            if i < 2:
                return strings, lines
        elif m[2] is not None:
            strings.append((font, bytes.fromhex(m[2].decode("ascii")), place(*text[4:]), clip))
        elif m[0] == b"(":
            depth, start = 1, i
            while depth and i < len(content):
                c = content[i:i + 1]
                depth += (c == b"(") - (c == b")")
                i += 2 if c == b"\\" else 1
            strings.append((font, re.sub(rb"\\([0-7]{1,3}|.)", unescape, content[start:i - 1], flags=re.S), place(*text[4:]), clip))
        else:
            op = m[4]
            if op == b"Tf":
                font = name
            elif op == b"q":
                saved.append((matrix, clip))
            elif op == b"Q" and saved:
                matrix, clip = saved.pop()
            elif op == b"cm":
                matrix = times(numbers[-6:], matrix)
            elif op == b"BT":
                text = (1, 0, 0, 1, 0, 0)
            elif op == b"Tm":
                text = numbers[-6:]
            elif op in (b"m", b"l", b"c", b"v", b"y"):
                points.append(place(*numbers[-2:]))
                if op == b"m":
                    first = points[-1]
                elif op == b"l":
                    edges.append(points[-2:])
            elif op == b"h" and points:
                edges.append((points[-1], first))
            elif op == b"re":
                x, y, w, h = numbers[-4:]
                corners = [place(*p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
                points += corners
                edges += zip(corners, corners[1:] + corners[:1])
            elif op in (b"W", b"W*") and points:
                (x0, y0), (x1, y1) = (map(limit, zip(*points)) for limit in (min, max))
                clip = (max(x0, clip[0]), max(y0, clip[1]), min(x1, clip[2]), min(y1, clip[3])) if clip else (x0, y0, x1, y1)
            elif op in (b"S", b"s", b"B", b"B*", b"b", b"b*", b"f", b"F", b"f*", b"n"):
                if op[:1] in b"SsBb":
                    lines += [(p[0], min(p[1], q[1]), max(p[1], q[1])) for p, q in edges if abs(p[0] - q[0]) < 0.3 and abs(p[1] - q[1]) > 4]
                points, edges = [], []
            numbers = []


def unescape(m):
    if m[1][:1] in b"01234567":
        return bytes([int(m[1], 8) & 255])
    return {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}.get(m[1], m[1])


def drawings(pdf):
    """[(characters drawn with glyph 0, strings, vertical lines)] per page; None if this is not Typst's layout."""
    data = pdf.read_bytes()
    objects = {} if b"/ObjStm" in data else pdf_objects(data)
    root = next((re.search(rb"/Pages (\d+) 0 R", h) for h, _ in objects.values() if re.search(rb"/Type\s*/Catalog", h)), None)
    if not root:
        return None
    pages, stack = [], [int(root[1])]
    while stack:
        head = objects.get(stack.pop(), (b"", None))[0]
        kids = re.search(rb"/Kids\s*\[([^\]]*)\]", head)
        if kids:
            stack += [int(n) for n in reversed(re.findall(rb"(\d+) 0 R", kids[1]))]
        else:
            pages.append(head)
    found = []
    for head in pages:
        content, res = re.search(rb"/Contents (\d+) 0 R", head), re.search(rb"/Resources (\d+) 0 R", head)
        fonts = re.search(rb"/Font\s*<<(.*?)>>", objects.get(int(res[1]), (b"", None))[0] if res else head, re.S)
        # Only composite fonts use two-byte codes, where 0000 is the box for a missing glyph.
        wide = {n for n, ref in re.findall(rb"/(\S+?)\s+(\d+) 0 R", fonts[1]) if b"/Type0" in objects.get(int(ref), (b"", None))[0]} if fonts else set()
        dictionary, body = objects.get(int(content[1]), (b"", None)) if content else (b"", None)
        if body and b"FlateDecode" in dictionary:
            body = zlib.decompress(body)
        strings, lines = drawn(body or b"")
        found.append((sum(s[k:k + 2] == b"\0\0" for f, s, *_ in strings if f in wide for k in range(0, len(s), 2)), strings, lines))
    return found


# --- images -------------------------------------------------------------------
def pick_pages(count, flagged):
    """All pages of a short document; the flagged ones and an even sample of a long one."""
    if count <= SHEET_LIMIT:
        return list(range(1, count + 1))
    pick = set(sorted(set(flagged))[:SHEET_LIMIT - 4])
    room = SHEET_LIMIT - len(pick)
    pick |= {1 + round(i * (count - 1) / (room - 1)) for i in range(room)}
    return sorted(pick)


def tile(pick, folder, typst):
    """[(image, pages)]: the PNG files p<N>.png, six to a sheet."""
    if not typst:
        return [(folder / f"p{p}.png", [p]) for p in pick]
    # Tile the PNG files. Embedding the PDF itself can draw some fonts wrongly.
    (folder / "sheet.typ").write_text(
        '#set page(width: auto, height: auto, margin: 4pt)\n#set text(size: 9pt)\n'
        '#grid(columns: 3, gutter: 6pt, ..sys.inputs.p.split(",").map(p => stack(spacing: 2pt, '
        'box(stroke: 0.4pt + gray, image("p" + p + ".png")), [page #p])))\n', encoding="utf-8")
    made = []
    for i in range(0, len(pick), PER_SHEET):
        part = pick[i:i + PER_SHEET]
        png = folder / f"sheet-{i // PER_SHEET + 1}.png"
        r = run([typst, "compile", "--ppi", "72", "--input", "p=" + ",".join(map(str, part)), folder / "sheet.typ", png])
        made += [(png, part)] if r.returncode == 0 else [(folder / f"p{p}.png", [p]) for p in part]
    return made


# --- report -------------------------------------------------------------------
class Report:
    def __init__(self):
        self.findings = 0
        self.skipped = collections.OrderedDict()    # each reason once, also for a hundred files

    def finding(self, title, items, see=None):
        """`see` names the section of references/ that holds the remedy."""
        self.findings += len(items)
        print(f"FINDING {title}" + (f"  (remedy: references/{see})" if see else ""))
        for item in items[:MAX_LINES]:
            print(f"    {item}")
        if len(items) > MAX_LINES:
            print(f"    … and {len(items) - MAX_LINES} more")

    def skip(self, reason):
        self.skipped[reason] = True

    def close(self):
        for s in self.skipped:
            print(f"NOT CHECKED: {s}")
        if self.findings:
            print(f"RESULT: {self.findings} finding(s); fix each one or say why it is intended")
            return 1
        if self.skipped:
            print("RESULT: incomplete, nothing found by the checks that ran")
            return 3
        print("RESULT: nothing found by the automatic checks; now compare the page images with the request")
        return 0


def pages_text(numbers):
    numbers = list(numbers)
    return ", ".join(map(str, numbers[:10])) + (" …" if len(numbers) > 10 else "")


def show_large(folder, zoom):
    for p in zoom:
        png = folder / f"large-p{p}.png"
        print(f"    look at {png}  (page {p}, large)" if png.is_file() else f"    note: there is no page {p}")


def compile_typ(typ, pdf, typst, extra, rep):
    """Names of fonts that are not installed, or None when compilation failed."""
    r = run([typst, "compile", *extra, typ, pdf])
    seen, unknown = collections.OrderedDict(), []
    for b in re.split(r"\n(?=(?:error|warning):)", "\n" + r.stderr.strip()):
        b = b.strip()
        if not re.match(r"error:|warning:", b):
            continue
        font = re.match(r"warning: unknown font family: (.+)", b)
        if font:
            unknown.append(font[1].strip())
            continue
        where = re.search(r"┌─ (\S.*)", b)
        hints = tuple(re.findall(r"\n\s*= (hint: .*)", b))
        seen.setdefault((b.splitlines()[0], hints), []).append(where[1] if where else "")
    items = [f"{head}  [{w[0]}{f' and {len(w) - 1} more' if len(w) > 1 else ''}]" + "".join(f"\n        {h}" for h in hints)
             for (head, hints), w in seen.items()]
    if r.returncode:
        print("compile: FAILED  (old forms: references/version-upgrade.md)\n"
              + "\n".join("    " + i for i in items or [r.stderr.strip()[:2000]]))
        return None
    if items:
        rep.finding("compiler warnings", items, "version-upgrade.md")
    else:
        print("compile: ok" + ("" if unknown else ", no warnings"))
    return list(dict.fromkeys(unknown))


def check_glyphs(drawing, fonts, rep):
    bad = [u for f, u in fonts.items() if "lastresort" in f.lower()]
    lines = [f"{show(u[1])}  on page {pages_text(u[2])}" for u in bad]
    lines += [f"{n} character(s) on page {p}: no font in use has them" for p, (n, *_) in enumerate(drawing, 1) if n]
    if lines:
        rep.finding("characters without a glyph (printed as a box)", lines, "chinese-typesetting.md#fonts")


def check_fonts(fonts, sources, unknown, typst, extra, rep):
    """A list with fonts for several systems is fine as long as one of the named fonts was used."""
    local, packages, absent = sources
    named = named_fonts([*local.values(), *packages.values()]) | picture_fonts({f.parent for f in local})
    # Typst sets text in Libertinus Serif when no named font exists.
    expected = EMBEDDED[1:] if unknown else EMBEDDED
    strange = {f: use for f, use in fonts.items()
               if use[0] and not re.search("lastresort|emoji", f.lower()) and not squash(f).startswith(expected) and not any(a in squash(f) for a in named)}
    if strange:
        known = fonts_of(named, "".join(use[1] for use in strange.values()), typst, extra)
        strange = [f"{f}: {n} characters, e.g. {sample!r}, page {pages_text(on)}" for f, (n, sample, on) in strange.items() if f.split("-")[0] not in known]
    if unknown:
        print(f"    note: not installed here: {', '.join(unknown)}")
    if strange and absent:
        rep.skip(f"whether {', '.join(absent)}, not found on this machine, chose these fonts: " + "; ".join(strange))
    elif strange:
        rep.finding("fonts the source never named (automatic fallback)", strange, "chinese-typesetting.md#fonts")


def some(items):
    return ", ".join(items[:3]) + (f" and {len(items) - 3} more" if len(items) > 3 else "")


def check_layout(pages, drawing, rep):
    off, hit, crossed, cut, blank, flagged = [], [], [], [], [], []
    for no, (w, h, ws) in enumerate(pages, 1):
        o, v = outside(w, h, ws), overlaps(ws)
        _, strings, lines = drawing[no - 1] if no <= len(drawing) else (0, [], [])
        x, c = across_lines(h, ws, strings, lines), cut_off(h, ws, strings)
        if o:
            off.append(f"page {no}: {some(o)}")
        if v:
            hit.append(f"page {no}: {len(v)} pairs, e.g. " + "; ".join(f"{a!r} / {b!r}" for a, b in v[:2]))
        if x:
            crossed.append(f"page {no}: {some(x)}")
        if c:
            cut.append(f"page {no}: {len(c)} lines, e.g. at {some(c)}")
        if o or v or x or c:
            flagged.append(no)
        if not ws:
            blank.append(no)
    if off:
        rep.finding("text outside the page", off, "tables-and-layout.md#wide-content")
    if hit:
        rep.finding("overlapping text", hit, "tables-and-layout.md#long-identifiers")
    if crossed:
        rep.finding("text across the border of its cell or box", crossed, "tables-and-layout.md#long-identifiers")
    if cut:
        rep.finding("text cut off by clip: true", cut, "tables-and-layout.md#fixed-sizes")
    if blank:
        print(f"    note: no text on page {pages_text(blank)}")
    return flagged


def check_sources(sources, pdfs, ignore, rep):
    raw = [p for pdf in pdfs for p in run(["pdftotext", "-raw", pdf, "-"]).stdout.split("\f")]
    rtl = collections.Counter()
    for s in sources:
        if s.suffix.lower() == ".bib":
            total, printed, lost, latin = check_bibliography(s, "\n".join(raw))
            print(f"    source {s.name}: {total} entries, {printed} printed")
            if lost:
                rep.finding("bibliography fields that the style did not print", lost, "academic.md#gbt-7714-bibliography")
            if latin:
                rep.finding("Latin author lists ending in 等 instead of et al.", latin, "academic.md#gbt-7714-bibliography")
            continue
        total, lost, changed, dropped = missing_text(s, raw, ignore, rtl)
        print(f"    source {s.name}: {sum(total.values())} fragments compared, {len(lost)} absent"
              + ("; each was looked for in the whole PDF, not whether the values of a record stand together" if None not in total else ""))
        if ignore:
            print(f"    ignored in {s.name}, {sum(dropped.values())} times: " + (", ".join(t[:30] for t in list(dropped)[:MAX_LINES]) or "nothing matches --ignore"))
        if lost:
            rep.finding(f"text of {s.name} absent from the PDF (⟨ ⟩ marks where it stops matching)", describe_lost(total, lost),
                        "conversion-and-data.md#text-that-markup-changes")
        if changed:
            print("    note: only dashes or * _ differ: " + "; ".join(f"{w}: {t[:40]}" for w, _, t in changed[:MAX_LINES]))
    if rtl:
        print(f"    right-to-left text, {sum(rtl.values())} pieces: only the letters were counted; look at their order and vowel signs")
        wanted, there = rtl_letters(rtl.elements()), rtl_letters(raw)
        short = [f"{c}: {there[c]} of {n}" for c, n in wanted.items() if there[c] < n]
        if short:
            rep.finding("letters of right-to-left text absent from the PDF", short, "conversion-and-data.md#text-that-markup-changes")


def check_pdf(pdf, sources, unknown, typst, extra, args, rep, quiet):
    """(number of pages, pages with layout findings)"""
    pages = words(pdf)
    sizes = collections.Counter(f"{round(w)}x{round(h)}pt" for w, h, _ in pages)
    print(f"{pdf.name}: {len(pages)} pages, " + ", ".join(f"{s} ({n})" for s, n in sizes.items()))
    if not pages:
        rep.skip(f"{pdf.name} (poppler cannot read it)")
        return 0, []
    if args.pages is not None and len(pages) != args.pages:
        rep.finding("page count", [f"expected {args.pages}, got {len(pages)}"])
    fonts = font_usage(pdf)
    if not quiet:
        print("    fonts: " + ", ".join(f"{f} ({n})" for f, (n, *_) in fonts.items()))
    drawing = drawings(pdf)
    if drawing is None:
        rep.skip("boxes for missing characters, text across a border, cut off or completely beside the page (a PDF that Typst did not write)")
    check_glyphs(drawing or [], fonts, rep)
    if sources:
        check_fonts(fonts, sources, unknown, typst, extra, rep)
    else:
        rep.skip("compiler warnings, and whether the fonts are the intended ones (name the .typ file in front of the PDF files)")
    return len(pages), check_layout(pages, drawing or [], rep)


def page_list(text):
    ends = [[int(n) for n in part.split("-")] for part in text.split(",")] if re.fullmatch(r"\d+(-\d+)?(,\d+(-\d+)?)*", text) else [[1, 0]]
    if any(e[0] > e[-1] for e in ends):
        raise argparse.ArgumentTypeError(f"{text!r} is not a list of pages such as 3,10-12")
    return sorted({p for e in ends for p in range(e[0], e[-1] + 1)})


def parse(argv):
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path, metavar="FILE", help="a .typ file, PDF files, or a .typ file and the PDF files made from it")
    ap.add_argument("-o", "--output", type=Path, help="PDF to write (default: next to the .typ file)")
    ap.add_argument("--source", action="append", type=Path, default=[], help="file whose text must appear in the PDF: " + " ".join(TEXT_SOURCES))
    ap.add_argument("--ignore", action="append", default=[], metavar="REGEX", help="text in the sources that is not meant to be printed, such as notes or citation keys")
    ap.add_argument("--pages", type=int, help="expected number of pages")
    ap.add_argument("--images", type=Path, help="folder for page images (default: a new temporary folder)")
    ap.add_argument("--zoom", type=page_list, default=[], metavar="PAGES", help="pages to render large as well, such as 3,10-12")
    ap.add_argument("--no-images", action="store_true")
    args = ap.parse_args(argv)
    typs = [f for f in args.files if f.suffix == ".typ"]
    args.pdfs = [f for f in args.files if f.suffix != ".typ"]
    if len(typs) > 1:
        ap.error("give one .typ file; PDF files made from it can follow")
    if args.output and args.pdfs:
        ap.error("-o names the PDF of a .typ file; here the PDF files exist already")
    if args.zoom and (len(args.pdfs) > 1 or args.no_images):
        ap.error("--zoom takes one document and needs images")
    for f in args.files + args.source:
        if not f.is_file():
            ap.error(f"no such file: {f}")
    if typs and not args.pdfs:
        args.output = args.output or typs[0].with_suffix(".pdf")
        for f in args.files + args.source:
            if args.output.exists() and args.output.samefile(f):
                ap.error(f"the new PDF would replace {f} before it is compared; copy that file to another name, or choose one with -o")
    for s in args.source:
        if s.suffix.lower() not in TEXT_SOURCES:
            ap.error(f"cannot compare {s.name}: --source takes {' '.join(TEXT_SOURCES)}")
    try:
        args.ignore = re.compile("|".join(f"(?:{r})" for r in args.ignore)) if args.ignore else None
    except re.error as e:
        ap.error(f"--ignore is not a regular expression: {e}")
    if args.ignore and args.ignore.search(""):
        ap.error("--ignore matches the empty string, so every character would be compared alone")
    return args, extra, typs[0] if typs else None


def main():
    args, extra, typ = parse(sys.argv[1:])
    typst = shutil.which(os.environ.get("TYPST_BIN", "typst"))
    absent = [t for t in POPPLER if not shutil.which(t)]
    rep, pdfs, sources, unknown = Report(), args.pdfs or [args.output], None, []
    if typ:
        if not typst:
            print("NOT CHECKED: anything; typst is not on PATH and TYPST_BIN does not name it")
            return 3
        with tempfile.TemporaryDirectory() as unused:
            unknown = compile_typ(typ, args.output or Path(unused) / "sample.pdf", typst, extra, rep)
        if unknown is None:
            return 2
        sources = typ_files(typ, extra)
        silent = silent_forms(*sources[:2])
        if silent:
            rep.finding("source forms that go wrong without a warning", silent)
    folder = None if args.no_images else args.images or Path(tempfile.mkdtemp(prefix="typst-check-"))
    if folder:
        folder.mkdir(parents=True, exist_ok=True)

    if absent:
        if unknown:
            rep.finding("fonts that are not installed", unknown, "chinese-typesetting.md#fonts")
        rep.skip(f"fonts, glyphs, layout and source text ({', '.join(absent)} not found; install poppler)")
        if folder and typ and not args.pdfs:
            run([typst, "compile", "--ppi", "70", "--pages", f"1-{SHEET_LIMIT}", *extra, typ, folder / "p{p}.png"])
            pick = sorted(int(p.stem[1:]) for p in folder.glob("p[0-9]*.png"))
            for png, part in tile(pick, folder, typst):
                print(f"    look at {png}  (pages {pages_text(part)})")
            if args.zoom:
                run([typst, "compile", "--ppi", "170", "--pages", ",".join(map(str, args.zoom)), *extra, typ, folder / "large-p{p}.png"])
                show_large(folder, args.zoom)
        return rep.close()

    many = len(pdfs) > 1
    for pdf in pdfs:
        before = rep.findings
        count, flagged = check_pdf(pdf, sources, unknown, typst, extra, args, rep, quiet=many)
        if not folder or not count or (many and rep.findings == before):
            continue
        into = folder / pdf.stem if many else folder
        into.mkdir(exist_ok=True)
        pick = pick_pages(count, flagged)
        for p in pick:
            run(["pdftoppm", "-r", "70", "-f", p, "-l", p, "-singlefile", "-png", pdf, into / f"p{p}"])
        for png, part in tile(pick, into, typst):
            print(f"    look at {png}  (pages {pages_text(part)})")
        for p in args.zoom:
            run(["pdftoppm", "-scale-to", "2000", "-f", p, "-l", p, "-singlefile", "-png", pdf, into / f"large-p{p}"])
        show_large(into, args.zoom)
        if len(pick) < count:
            print(f"    {count - len(pick)} of {count} pages not rendered; pages with layout findings come first")
    check_sources(args.source, pdfs, args.ignore, rep)
    return rep.close()


if __name__ == "__main__":
    sys.exit(main())
