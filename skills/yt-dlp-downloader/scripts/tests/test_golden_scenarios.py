"""Golden scenario tests: validate real commands, not keyword presence.

The previous version concatenated every markdown file in the skill and asserted
that each fixture's keywords appeared *somewhere* in that blob. That passes as
long as the words exist — it cannot tell a complete, correct, runnable command
from a plausible-looking fragment, and a keyword satisfied by an unrelated
reference file counted for the scenario under test.

This version binds each fixture to the actual template section for its scenario
and checks three things about the command found there:

1. it parses cleanly through the installed yt-dlp (offline: every flag, flag
   argument, argument value and `-f` expression is validated by the binary),
2. it contains the flags the scenario requires,
3. it contains none of the flags the scenario forbids, and it satisfies the
   skill's pairing invariants (`--embed-subs` needs `--sub-langs`, …).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
TEMPLATES = SKILL_ROOT / "references" / "scenario-templates.md"

sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import extract_commands as ec  # noqa: E402


def template_sections():
    """Map each `## N) Title` heading to the commands inside it."""
    text = TEMPLATES.read_text(encoding="utf-8")
    sections = {}
    parts = re.split(r"(?m)^## (.+)$", text)
    for title, body in zip(parts[1::2], parts[2::2]):
        commands = []
        for block in ec.iter_command_blocks(body):
            commands.extend(ec.split_commands(block))
        sections[title.strip()] = commands
    return sections


def load_fixtures():
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(GOLDEN_DIR.glob("*.json"))}


def contains(part, command):
    """A flag has to match as a whole word: `-x` is also the start of `--xff`."""
    if part.startswith("-"):
        return bool(re.search(rf"(?<!\S){re.escape(part)}(?!\S)", command))
    return part in command


class TestScenarioCommands(unittest.TestCase):
    """Each fixture names a template section and asserts its command's shape."""

    @classmethod
    def setUpClass(cls):
        cls.sections = template_sections()
        cls.fixtures = load_fixtures()

    def scenario_commands(self, fixture):
        title = fixture["template_section"]
        self.assertIn(
            title, self.sections,
            f"template section '{title}' not found; sections are {sorted(self.sections)}",
        )
        commands = self.sections[title]
        self.assertTrue(commands, f"section '{title}' contains no yt-dlp command")
        return commands

    def test_every_fixture_binds_to_a_real_template_section(self):
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                self.scenario_commands(fixture)

    def test_required_flags_present_in_the_scenario_command(self):
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                commands = self.scenario_commands(fixture)
                joined = "\n".join(commands)
                for flag in fixture["required_flags"]:
                    self.assertTrue(
                        contains(flag, joined),
                        f"[{name}] '{flag}' missing from its own template section",
                    )

    def test_forbidden_flags_absent_from_the_scenario_command(self):
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                joined = "\n".join(self.scenario_commands(fixture))
                for flag in fixture.get("forbidden_flags", []):
                    self.assertFalse(
                        contains(flag, joined), f"[{name}] '{flag}' must not appear in this scenario"
                    )

    def test_format_selector_matches_the_scenario(self):
        for name, fixture in self.fixtures.items():
            pattern = fixture.get("format_selector_pattern")
            if not pattern:
                continue
            with self.subTest(fixture=name):
                joined = "\n".join(self.scenario_commands(fixture))
                self.assertRegex(joined, pattern, f"[{name}] format selector mismatch")

    def test_pairing_invariants(self):
        """`--embed-subs` downloads the subtitles itself, but it needs the language.

        Without `--sub-langs`, yt-dlp embeds English or, if there is none, whichever
        language comes first. test_template_behavior.py runs the download itself.
        """
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                joined = "\n".join(self.scenario_commands(fixture))
                if "--embed-subs" in joined:
                    self.assertIn(
                        "--sub-langs", joined,
                        f"[{name}] --embed-subs without --sub-langs leaves the language to chance",
                    )
                if "--merge-output-format" in joined:
                    self.assertRegex(
                        joined, r"-f\s", f"[{name}] --merge-output-format without -f has no merge to format"
                    )


class TestArchiveIsForPlaylistsOnly(unittest.TestCase):
    """The archive stores only the video ID.

    On a single video it skipped every later request for another version (MP3,
    720p, H.264) with exit code 0. Checked on every documented command, not only
    the templates, because the recovery and example files repeat them.
    """

    def test_archive_goes_with_yes_playlist(self):
        downloads = [(s, c) for s, c in ec.extract_commands() if " -o " in c]
        self.assertGreater(len(downloads), 10)
        self.assertTrue(any("--yes-playlist" in c for _, c in downloads))
        for source, command in downloads:
            with self.subTest(source=source, command=command):
                self.assertEqual("--yes-playlist" in command, "--download-archive" in command)


class TestEveryDownloadCommandFollowsTheDefaults(unittest.TestCase):
    """SKILL.md § Defaults holds for every command that a reader can copy.

    One template lacked all four default flags, one lacked the version in its file
    name, and the short recovery commands had neither a file name nor
    `--no-playlist`. A command that is not complete has to show it with `...`.
    """

    PROBES = {"-F", "--list-subs", "--simulate", "--flat-playlist",
              "--version", "-v", "-U", "--update-to"}

    # Selectors that fetch the default best quality. Any other one, and any `-S`,
    # makes another version of the file.
    SAME_VERSION = {"bv*+ba/b", "bv[protocol^=m3u8]+ba[protocol^=m3u8]/b[protocol^=m3u8]"}
    VERSION_LABELS = (
        (r"\[height<=", "%(height)sp"),
        (r"\[width<=", "%(width)sp"),
        (r"vcodec(\^=avc1|:h264)", "h264"),
        (r" -x | --preset-alias mp3 ", "audio"),
        (r" --sponsorblock-remove ", "no-sponsors"),
        (r" --live-from-start ", "from-start"),
    )

    def downloads(self):
        found = []
        for source, command in ec.extract_commands():
            tokens = shlex.split(command)
            if "..." not in tokens and not self.PROBES & set(tokens):
                found.append((source, command, tokens))
        self.assertGreater(len(found), 15, "most download commands are no longer checked")
        return found

    def test_every_default_flag_is_present(self):
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        block = next(ec.iter_command_blocks(text.split("\n## Defaults\n", 1)[1]))
        defaults = [token for token in shlex.split(block) if token.startswith("-")]
        self.assertGreaterEqual(len(defaults), 5, "the list in § Defaults was not found")
        for source, command, tokens in self.downloads():
            with self.subTest(source=source, command=command):
                self.assertEqual([], [flag for flag in defaults if flag not in tokens])
                self.assertTrue({"--no-playlist", "--yes-playlist"} & set(tokens))

    def test_the_file_name_says_which_version_it_is(self):
        for source, command, tokens in self.downloads():
            if "-o" not in tokens:
                continue  # reported by the test above
            with self.subTest(source=source, command=command):
                wanted = " ".join(label for pattern, label in self.VERSION_LABELS
                                  if re.search(pattern, command))
                name = tokens[tokens.index("-o") + 1]
                self.assertTrue(name.endswith(f"[%(id)s] {wanted}".rstrip() + ".%(ext)s"),
                                f"expected {wanted or 'no label'!r} after the ID: {name}")
                selector = tokens[tokens.index("-f") + 1] if "-f" in tokens else "bv*+ba/b"
                if selector not in self.SAME_VERSION or "-S" in tokens:
                    self.assertTrue(wanted, "another version without a label for it in VERSION_LABELS")


class TestGeoRestrictionsAreNotWorkedAround(unittest.TestCase):
    """SKILL.md § Auth Safety Gate forbids it without exception.

    The recovery guide used to offer a proxy to users with "legal access", and every
    command left yt-dlp free to forge an `X-Forwarded-For` header, which is its default.
    test_template_behavior.py shows that default and what `--xff never` changes.
    """

    NAMES_A_URL = re.compile(r'"(?:<[^>]*url[^>]*>|https?://[^"]*)"')
    CHANGES_LOCATION = re.compile(r"--(?:(?:geo-verification-)?proxy|geo-bypass[a-z-]*|xff(?! never\b))\b")

    @staticmethod
    def copyable_commands():
        """[(where, command)] from the bash blocks, the code spans and the GOOD examples.

        The probes in the tables and the text are commands too, and they are what meets
        the restriction first. BAD examples are not for copying."""
        found = [("block", command) for _, command in ec.extract_commands()]
        for path in ec.DOC_FILES:
            text = path.read_text(encoding="utf-8")
            found += [("span", c) for c in re.findall(r"`(yt-dlp [^`\n]+)`", text)]
            found += [("GOOD", c) for c in re.findall(r"(?m)^\s*GOOD: (yt-dlp .*)$", text)]
        return found

    def forges_the_header(self, command):
        """`...` stands for the rest of the command, which has the defaults."""
        return bool(self.NAMES_A_URL.search(command) and " ... " not in command
                    and "--xff never" not in command)

    def test_no_command_changes_the_apparent_location(self):
        for where, command in self.copyable_commands():
            with self.subTest(where=where, command=command):
                self.assertNotRegex(command, self.CHANGES_LOCATION)

    def test_every_command_that_names_a_url_turns_the_forged_header_off(self):
        checked = [(w, c) for w, c in self.copyable_commands() if self.NAMES_A_URL.search(c)]
        for where, least in (("block", 30), ("span", 8), ("GOOD", 5)):
            self.assertGreaterEqual(sum(w == where for w, _ in checked), least,
                                    f"{where}: most commands are no longer found")
        for where, command in checked:
            with self.subTest(where=where, command=command):
                self.assertFalse(self.forges_the_header(command))

    def test_the_defaults_turn_the_forged_header_off(self):
        """The short recovery commands say `...` for them."""
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        block = next(ec.iter_command_blocks(text.split("\n## Defaults\n", 1)[1]))
        self.assertIn("--xff never", block.splitlines())

    def test_the_checks_notice_what_they_look_for(self):
        for command in ('yt-dlp -F "<url>"', 'yt-dlp --no-playlist "https://example.invalid/v"',
                        'yt-dlp --xff default --list-subs "<first_video_url>"'):
            self.assertTrue(self.forges_the_header(command), command)
        for flag in ("--xff default", "--xff US", "--geo-bypass-country US", "--geo-bypass",
                     "--proxy socks5://host", "--geo-verification-proxy http://host"):
            self.assertRegex(f'yt-dlp {flag} "<url>"', self.CHANGES_LOCATION)
        for command in ('yt-dlp --xff never -F "<url>"', 'yt-dlp ... --force-ipv4 "<url>"', "yt-dlp --version"):
            self.assertFalse(self.forges_the_header(command), command)
            self.assertNotRegex(command, self.CHANGES_LOCATION)

    def test_the_recovery_section_offers_no_command(self):
        text = (SKILL_ROOT / "references" / "safety-and-recovery.md").read_text(encoding="utf-8")
        [body] = re.findall(r"(?ms)^### Geo-restricted content.*?\n(.*?)(?=^##)", text)
        self.assertEqual([], list(ec.iter_command_blocks(body)))


@unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp not installed")
class TestCommandsAreWellFormed(unittest.TestCase):
    """Run every documented command through yt-dlp's own parser.

    Offline. The URL is stripped, so a well-formed command stops at the
    missing-URL error having already validated flags, arguments and the format
    expression. A malformed one reports a parser error instead.
    """

    @classmethod
    def setUpClass(cls):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("# Netscape HTTP Cookie File\n")
            cls.cookies_stub = fh.name

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.cookies_stub)

    def test_documented_commands_parse(self):
        commands = ec.extract_commands()
        self.assertGreaterEqual(len(commands), 20, "command corpus shrank unexpectedly")
        malformed = []
        for source, command in commands:
            verdict, detail = ec.validate(command, self.cookies_stub)
            if verdict == ec.DOC_BUG:
                malformed.append(f"{source}: {command}\n    {detail}")
        self.assertEqual([], malformed, "malformed commands:\n" + "\n".join(malformed))

    def test_the_validator_actually_rejects_a_broken_command(self):
        """Grade the grader: a check that cannot fail proves nothing."""
        for broken in (
            'yt-dlp --no-playlst -f "bv*+ba/b" "<url>"',       # typo'd flag
            'yt-dlp -f "bv*[height<=1080" "<url>"',            # unbalanced selector
            'yt-dlp --merge-output-format bogus "<url>"',      # invalid value
        ):
            with self.subTest(command=broken):
                verdict, _ = ec.validate(broken, self.cookies_stub)
                self.assertEqual(ec.DOC_BUG, verdict)

    def test_a_valid_command_is_accepted(self):
        verdict, detail = ec.validate(
            'yt-dlp --no-playlist -f "bv*+ba/b" --merge-output-format mp4 "<url>"',
            self.cookies_stub,
        )
        self.assertEqual(ec.CLEAN, verdict, detail)

    def test_environment_limits_are_not_reported_as_defects(self):
        """A missing optional dependency is not a documentation bug.

        Collapsing the two would either fail the suite on an unrelated local
        gap or hide a real malformed command behind an 'environment' excuse.
        """
        verdict, _ = ec.validate('yt-dlp --impersonate chrome "<url>"', self.cookies_stub)
        self.assertIn(verdict, (ec.CLEAN, ec.ENV_LIMIT))


if __name__ == "__main__":
    unittest.main()
