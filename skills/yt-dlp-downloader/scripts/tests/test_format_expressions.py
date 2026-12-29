"""Parse every format selector (`-f`) and sort value (`-S`) that the docs show.

extract_commands.py reads complete commands only. Most selectors in
format-selection-guide.md stand alone, so a broken one there kept the suite green.

There are two checks, because each sees something the other cannot:

- The grammar below needs no yt-dlp, so it also runs in CI. It knows the field names:
  yt-dlp accepts a misspelled text field such as `[vcodek^=avc1]` and then finds nothing.
- Where yt-dlp is installed, it selects from a list of formats with every expression.
  That also shows whether the grammar below still agrees with the real one.

NOT covered: whether an expression selects what the text around it says.
"""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import extract_commands as ec  # noqa: E402

if shutil.which("yt-dlp"):
    YT_DLP = ["yt-dlp"]
elif importlib.util.find_spec("yt_dlp"):
    YT_DLP = [sys.executable, "-m", "yt_dlp"]
else:
    YT_DLP = []

# Names and operators from "Format Selection", "Filtering Formats" and "Sorting
# Formats" in the README of yt-dlp 2026.12.12.
NAME = (r"(?:(?:[bw][va]?|(?:best|worst)(?:video|audio)?)\*?(?:\.\d+)?|all|mergeall"
        r"|3gp|aac|flv|m4a|mp3|mp4|ogg|wav|webm"
        r"|\d[\w-]*)")  # a format ID, such as 137
NUMBER_FIELD = ("filesize|filesize_approx|width|height|aspect_ratio|tbr|abr|vbr|asr|fps"
                "|audio_channels|stretched_ratio")
TEXT_FIELD = ("url|ext|acodec|vcodec|container|protocol|language|dynamic_range"
              "|format_id|format|format_note|resolution")
FILTER = re.compile(
    rf"\[(?:(?:{NUMBER_FIELD})(?:[<>]=?|!?=)\??[\d.]+(?:[kKmMgGtT]i?[bB]?)?"
    rf"|(?:{TEXT_FIELD})!?[\^$*~]?=\??(?:[\w.-]+|'[^']+'|\"[^\"]+\"))\]")
ITEM = rf"(?:{NAME}\0*|\0+)"  # \0 stands for a valid filter
SELECTOR = rf"{ITEM}(?:[+/,]{ITEM})*"
SORT_ITEM = re.compile(r"""\+?(?:
    (?:res|height|width|size|filesize|fs_approx|fps|channels|br|tbr|vbr|abr|asr
       |quality|source|lang|ie_pref|hasvid|hasaud)(?:[:~][\d.]+[kKmMgG]?)?
  | (?:vcodec|codec)(?:[:~](?:av01|vp9\.2|vp9|h265|h264|vp8|h263|theora))?
  | acodec(?:[:~](?:flac|alac|wav|aiff|opus|vorbis|aac|mp4a|mp3|ac4|eac3|ac3|dts))?
  | (?:proto|ext|vext|aext|hdr)(?:[:~][\w.+:-]+)?
)""", re.VERBOSE)


def is_selector(text: str) -> bool:
    rest = FILTER.sub("\0", re.sub(r"\s", "", text))
    groups = 1
    while groups:
        rest, groups = re.subn(rf"\({SELECTOR}\)", "b", rest)
    return bool(re.fullmatch(SELECTOR, rest))


def is_sort_value(text: str) -> bool:
    return all(SORT_ITEM.fullmatch(item) for item in text.split(","))


WELL_FORMED = {"f": is_selector, "S": is_sort_value}

OPTION = re.compile(r"""(?<![\w-])-([fS])\s+("[^"\n]*"|'[^'\n]*'|[^\s`)]+)""")
CODE_SPAN = re.compile(r"`([^`\n]+)`")
# Expressions that the text shows without an option: `bv*+ba`, `[ext=mp4]`, `res:1080`.
BARE_SELECTOR = re.compile(r"(?<![\w%(<\[/-])[bw][va]?\*?(?=[\[+/,]|$)|\[\w+\s*[<>=!~^$*]")
BARE_SORT_VALUE = re.compile(r"\+?[a-z_]+[:~][\w.]+")


def documented_expressions() -> dict:
    """{(option, expression): names of the files that show it}."""
    found = {}
    for path in ec.DOC_FILES:
        text = path.read_text(encoding="utf-8")
        hits = [(option, value[1:-1] if re.fullmatch(r"\".*\"|'.*'", value) else value)
                for option, value in OPTION.findall(text)]
        for span in CODE_SPAN.findall(text):
            if OPTION.search(span):
                continue
            if BARE_SELECTOR.search(span):
                hits.append(("f", span))
            elif BARE_SORT_VALUE.fullmatch(span):
                hits.append(("S", span))
        for hit in hits:
            found.setdefault(hit, set()).add(path.name)
    return found


# yt-dlp reports the first four as well.
BROKEN = (
    ("f", "bv*[height<=1080+ba/b[height<=1080]"),
    ("f", "bv*[heigth<=1080]+ba"),
    ("S", "rse:1080"),
    ("f", "bv*[vcodek^=avc1]"),
    ("f", "bv*[height=<1080]"),
    ("f", "(bv*+ba/b"),
    ("f", "bv*+ba//b"),
    ("f", "vb+ba"),
    ("S", "vcodec:h246"),
    ("S", "res=1080"),
)


class GrammarTests(unittest.TestCase):
    def test_every_documented_expression_is_well_formed(self):
        found = documented_expressions()
        self.assertGreater(len(found), 25, "most expressions are no longer found")
        for (option, value), files in found.items():
            with self.subTest(option=option, value=value, files=sorted(files)):
                self.assertTrue(WELL_FORMED[option](value))

    def test_the_sort_field_table_lists_real_fields(self):
        guide = (SKILL_ROOT / "references" / "format-selection-guide.md").read_text(encoding="utf-8")
        table = guide.split("### Format sorting fields\n", 1)[1].split("\n**", 1)[0]
        fields = re.findall(r"(?m)^\| `([^`]+)` \|", table)
        self.assertGreater(len(fields), 5, "the table was not found")
        for field in fields:
            with self.subTest(field=field):
                self.assertTrue(is_sort_value(field))

    def test_the_grammar_rejects_broken_expressions(self):
        for option, value in BROKEN:
            with self.subTest(option=option, value=value):
                self.assertFalse(WELL_FORMED[option](value))

    def test_the_grammar_accepts_the_examples_in_the_yt_dlp_readme(self):
        """A correct edit of the docs must not fail here."""
        for option, value in (
            ("f", "bv,ba"),
            ("f", "bv*+ba+ba.2"),
            ("f", "bv*+mergeall[vcodec=none]"),
            ("f", "b[filesize<50M] / w"),
            ("f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4] / bv*+ba/b"),
            ("f", "(bv*+ba/b)[protocol^=http][protocol!*=dash] / (bv*+ba/b)"),
            ("f", "(bv*[vcodec~='^((he|a)vc|h26[45])']+ba) / (bv*+ba/b)"),
            ("f", "((bv*[fps>30]/bv*)[height<=720]/(wv*[fps>30]/wv*)) + ba"
                  " / (b[fps>30]/b)[height<=720]/(w[fps>30]/w)"),
            ("S", "+size,+br"),
            ("S", "filesize~50M"),
            ("S", "+codec:h264"),
            ("S", "+res:480,codec,br"),
        ):
            with self.subTest(option=option, value=value):
                self.assertTrue(WELL_FORMED[option](value))


def video(fid, height, vcodec, protocol="https"):
    return {"format_id": fid, "ext": "mp4", "width": height * 16 // 9, "height": height,
            "vcodec": vcodec, "acodec": "none", "protocol": protocol}


def audio(fid, ext, acodec, protocol="https"):
    return {"format_id": fid, "ext": ext, "vcodec": "none", "acodec": acodec, "protocol": protocol}


@unittest.skipUnless(YT_DLP, "yt-dlp not installed")
class YtDlpTests(unittest.TestCase):
    FORMATS = (
        video("137", 1080, "avc1.640028"), video("248", 1080, "vp9"), video("399", 1080, "av01.0.08M.08"),
        video("135", 480, "avc1.4d401f"), video("270", 1080, "avc1.640028", "m3u8_native"),
        audio("140", "m4a", "mp4a.40.2"), audio("251", "webm", "opus"),
        audio("234", "mp4", "mp4a.40.2", "m3u8_native"),
        {**video("18", 360, "avc1.42001E"), "acodec": "mp4a.40.2"},
    )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.info = Path(tmp.name) / "info.json"
        self.info.write_text(json.dumps({
            "id": "abc", "title": "T", "_type": "video", "extractor": "demo", "extractor_key": "Demo",
            "webpage_url": "http://example.invalid/abc",
            "formats": [{**f, "url": f"http://example.invalid/{f['format_id']}"} for f in self.FORMATS],
        }), encoding="utf-8")

    def errors(self, expressions) -> list:
        """yt-dlp's complaint about each expression; empty if it selects a format."""
        def run(expression):
            option, value = expression
            proc = subprocess.run(
                [*YT_DLP, "--ignore-config", "--load-info-json", str(self.info),
                 "--simulate", "--print", "format_id", f"-{option}", value],
                capture_output=True, text=True, timeout=60)
            text = proc.stderr.strip()
            # An unknown sort field is only a warning.
            failed = proc.returncode or not proc.stdout.strip() or "for format sorting" in text
            return (text[-300:] or "nothing selected") if failed else ""

        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(run, expressions))

    def test_every_documented_expression_selects_a_format(self):
        expressions = list(documented_expressions())
        for (option, value), error in zip(expressions, self.errors(expressions)):
            with self.subTest(option=option, value=value):
                self.assertEqual("", error)

    def test_broken_expressions_are_noticed(self):
        broken = BROKEN[:4]
        for (option, value), error in zip(broken, self.errors(broken)):
            with self.subTest(option=option, value=value):
                self.assertNotEqual("", error)


if __name__ == "__main__":
    unittest.main()
