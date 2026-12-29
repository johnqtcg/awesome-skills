"""Run the documented commands on local media and check the files they leave.

The other suites prove that a command parses and carries the right flags. They
stayed green while a second request for the same video was skipped with exit
code 0, so these tests take each command out of the docs, swap only the URL for
a local info-JSON, and look at the outcome. Offline: every stream is a file://
URL to media generated here.

NOT covered: real sites, SponsorBlock lookups, cookies, recording a live stream (only
the names of its files).
"""

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[2]
REFERENCES = SKILL_ROOT / "references"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import extract_commands as ec  # noqa: E402

HAVE_TOOLS = bool(shutil.which("yt-dlp") and shutil.which("ffmpeg"))
FILE_NAME_LIMIT = 255  # bytes; ext4, and most other Linux file systems
# Longest ending yt-dlp adds to a name while it downloads a fragmented stream.
TEMPORARY_SUFFIX = ".f616.mp4.part-Frag1234.part"


def section_commands(doc: str, heading: str) -> list:
    """yt-dlp commands under the one heading that starts with `heading`."""
    text = (REFERENCES / doc).read_text(encoding="utf-8")
    parts = re.split(r"(?m)^#{2,3} (.+)$", text)
    bodies = [b for t, b in zip(parts[1::2], parts[2::2]) if t.startswith(heading)]
    if len(bodies) != 1:
        raise AssertionError(f"{doc}: {len(bodies)} headings start with {heading!r}")
    # Commands inside a numbered list are indented; the extractor strips lines.
    return [c for block in ec.iter_command_blocks(bodies[0]) for c in ec.split_commands(block)]


def template(heading: str, containing: str = "") -> str:
    found = [c for c in section_commands("scenario-templates.md", heading) if containing in c]
    if not found:
        raise AssertionError(f"no command in {heading!r} contains {containing!r}")
    return found[0]


def stream(fid, w, h, vcodec, acodec, name, ext, protocol="file"):
    return {"format_id": fid, "width": w, "height": h, "vcodec": vcodec, "acodec": acodec,
            "file": name, "ext": ext, "protocol": protocol, "tbr": float(h or 1)}


VP9_1080 = stream("vp9", 1920, 1080, "vp9", "none", "vp9.webm", "webm")
AVC_1080 = stream("avc1080", 1920, 1080, "avc1.640028", "none", "avc.mp4", "mp4")
AVC_720 = stream("avc", 1280, 720, "avc1.4d401f", "none", "avc.mp4", "mp4")
OPUS = stream("opus", None, None, "none", "opus", "opus.webm", "webm")
AAC = stream("aac", None, None, "none", "mp4a.40.2", "aac.m4a", "m4a")
VP8 = stream("vp8", 320, 240, "vp8", "none", "vp8.webm", "webm")


def muxed(fid, w, h):
    return stream(fid, w, h, "avc1.4d401f", "mp4a.40.2", "muxed.mp4", "mp4")


@unittest.skipUnless(HAVE_TOOLS, "yt-dlp and ffmpeg are both required")
class BehaviorCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._media.cleanup)
        cls.media = Path(cls._media.name)
        video = ["-f", "lavfi", "-i", "testsrc=s=160x120:d=1:r=5", "-pix_fmt", "yuv420p"]
        audio = ["-f", "lavfi", "-i", "sine=d=1"]
        for name, args in {
            "vp9.webm": [*video, "-c:v", "libvpx-vp9"],
            "vp8.webm": [*video, "-c:v", "libvpx"],
            "avc.mp4": [*video, "-c:v", "libx264"],
            "opus.webm": [*audio, "-c:a", "libopus"],
            "aac.m4a": [*audio, "-c:a", "aac"],
            "muxed.mp4": [*video[:4], *audio, "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac"],
        }.items():
            subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(cls.media / name)],
                           check=True, timeout=60)
        (cls.media / "en.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nhi\n", encoding="utf-8")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out"
        self.info_dir = Path(tmp.name)

    def info(self, *formats, title="T", vid="abc", subtitles=False, captions=False) -> Path:
        data = {"id": vid, "title": title, "_type": "video", "extractor": "demo",
                "extractor_key": "Demo", "webpage_url": f"http://example.invalid/{vid}",
                "formats": []}
        for fmt in formats:
            fmt = dict(fmt)
            fmt["url"] = (self.media / fmt.pop("file")).as_uri()
            data["formats"].append(fmt)
        english = {"en": [{"url": (self.media / "en.vtt").as_uri(), "ext": "vtt"}]}
        if subtitles:
            data["subtitles"] = english
        if captions:
            data["automatic_captions"] = english
        path = self.info_dir / f"{vid}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def run_doc(self, command: str, info: Path, *extra: str):
        """Run a documented command unchanged except for its URL and `<dir>`."""
        argv = [a.replace("<dir>", str(self.out)) for a in shlex.split(command)[1:]]
        urls = [a for a in argv if ec.URL_TOKEN_RE.match(a)]
        self.assertEqual(1, len(urls), f"expected one URL placeholder in: {command}")
        argv.remove(urls[0])
        proc = subprocess.run(
            ["yt-dlp", "--ignore-config", "--enable-file-urls", *argv, *extra,
             "--load-info-json", str(info)],
            capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout + proc.stderr

    def download(self, command: str, info: Path) -> str:
        code, text = self.run_doc(command, info)
        self.assertEqual(0, code, text)
        return text

    def selected(self, command: str, info: Path) -> str:
        code, text = self.run_doc(command, info, "--simulate", "--print", "format_id")
        self.assertEqual(0, code, text)
        return text.strip().splitlines()[-1]

    def files(self) -> set:
        return {p.name for p in self.out.rglob("*") if p.is_file()}

    def streams(self, name: str) -> str:
        """What ffmpeg says about a finished file."""
        return subprocess.run(["ffmpeg", "-i", str(self.out / name)],
                              capture_output=True, text=True, timeout=30).stderr


class RepeatRequestTests(BehaviorCase):
    """A second request for the same video must produce what was asked for."""

    def setUp(self):
        super().setUp()
        self.video = self.info(VP9_1080, AVC_720, OPUS, AAC)
        self.download(template("1) "), self.video)
        self.assertEqual({"T [abc].mp4"}, self.files())

    def test_mp3_after_the_video(self):
        self.download(template("4) ", " -x "), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] audio.mp3"}, self.files())

    def test_mp3_with_the_preset_alias_after_the_video(self):
        self.download(template("4) ", "--preset-alias"), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] audio.mp3"}, self.files())

    def test_h264_after_a_vp9_download(self):
        self.download(template("1b) "), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] h264.mp4"}, self.files())

    def test_h264_within_the_cap_after_the_plain_capped_request(self):
        video = self.info(VP9_1080, AVC_1080, OPUS, AAC)
        self.download(template("2) ", "height<=1080"), video)
        self.download(template("2) ", "vcodec:h264"), video)
        self.assertEqual({"T [abc].mp4", "T [abc] 1080p.mp4", "T [abc] 1080p h264.mp4"}, self.files())
        self.assertIn("Video: h264", self.streams("T [abc] 1080p h264.mp4"))

    def test_lower_resolution_after_the_best_one(self):
        self.download(template("2) ", "height<=1080").replace("1080", "720"), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] 720p.mp4"}, self.files())

    def test_same_request_after_the_user_deleted_the_file(self):
        (self.out / "T [abc].mp4").unlink()
        self.download(template("1) "), self.video)
        self.assertEqual({"T [abc].mp4"}, self.files())

    def test_same_request_with_the_file_still_there_keeps_it(self):
        text = self.download(template("1) "), self.video)
        self.assertIn("has already been downloaded", text)

    def test_subtitles_are_added_to_the_existing_video(self):
        self.download(template("5) ", "--embed-subs"),
                      self.info(VP9_1080, OPUS, subtitles=True))
        self.assertIn("Subtitle:", self.streams("T [abc].mp4"))


class EmbeddedSubtitleTests(BehaviorCase):
    """SKILL.md safety rule 8 used to say that `--embed-subs` alone downloads nothing."""

    def test_the_template_leaves_one_file_with_the_subtitles_inside(self):
        self.download(template("5) ", "--embed-subs"),
                      self.info(VP9_1080, OPUS, subtitles=True))
        self.assertEqual({"T [abc].mp4"}, self.files())
        self.assertIn("Subtitle:", self.streams("T [abc].mp4"))

    def test_automatic_captions_need_their_own_flag(self):
        info = self.info(VP9_1080, OPUS, captions=True)
        command = template("5) ", "--embed-subs")
        self.assertIn("There are no subtitles for the requested languages",
                      self.download(command, info))
        self.assertNotIn("Subtitle:", self.streams("T [abc].mp4"))
        code, text = self.run_doc(command, info, "--write-auto-subs")
        self.assertEqual(0, code, text)
        self.assertIn("Subtitle:", self.streams("T [abc].mp4"))

    def embedded(self, languages: str, *extra: str) -> list:
        """The text of each subtitle track after a request on a video that has human-made
        subtitles in en and zh-Hans and automatic captions in en and fr."""
        info = self.info(VP9_1080, OPUS)
        data = json.loads(info.read_text(encoding="utf-8"))
        for kind, langs in (("subtitles", ("en", "zh-Hans")), ("automatic_captions", ("en", "fr"))):
            data[kind] = {}
            for lang in langs:
                vtt = self.media / f"{kind}.{lang}.vtt"
                vtt.write_text(f"WEBVTT\n\n00:00.000 --> 00:01.000\n{kind} {lang}\n", encoding="utf-8")
                data[kind][lang] = [{"url": vtt.as_uri(), "ext": "vtt"}]
        info.write_text(json.dumps(data), encoding="utf-8")
        command = template("5) ", "--embed-subs").replace("en,zh-Hans", languages)
        code, text = self.run_doc(command, info, *extra)
        self.assertEqual(0, code, text)
        found = []
        for index in range(self.streams("T [abc].mp4").count("Subtitle:")):
            srt = subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.out / "T [abc].mp4"),
                                  "-map", f"0:s:{index}", "-f", "srt", "-"],
                                 capture_output=True, text=True, timeout=30).stdout
            found.append(srt.split("\n")[2])
        return sorted(found)

    def test_human_made_subtitles_need_both_flags_beside_automatic_ones(self):
        self.assertEqual(["automatic_captions en", "automatic_captions fr"],
                         self.embedded("en,fr", "--write-auto-subs"))
        self.assertEqual(["automatic_captions fr", "subtitles en"],
                         self.embedded("en,fr", "--write-auto-subs", "--write-subs"))
        for text in ((SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8"),
                     (REFERENCES / "scenario-templates.md").read_text(encoding="utf-8")):
            self.assertRegex(text, r"yt-dlp takes automatic captions for (?:every|all)")

    def test_a_later_request_replaces_the_embedded_languages(self):
        self.assertEqual(["subtitles en"], self.embedded("en"))
        self.assertEqual(["subtitles zh-Hans"], self.embedded("zh-Hans"))
        self.assertEqual(["subtitles en", "subtitles zh-Hans"], self.embedded("en,zh-Hans"))


class MissingFfmpegTests(BehaviorCase):
    """Why SKILL.md § Execution Mode Gate says Blocked: the exit code shows nothing."""

    def without_ffmpeg(self, command: str, info: Path) -> None:
        code, text = self.run_doc(command, info, "--ffmpeg-location", str(self.out / "missing"))
        self.assertIn("Continuing without ffmpeg", text)
        self.assertEqual(0, code, text)

    def test_the_default_command_exits_0_with_two_separate_files(self):
        self.without_ffmpeg(template("1) "), self.info(VP9_1080, OPUS))
        self.assertEqual(2, len(self.files()), self.files())
        self.assertNotIn("T [abc].mp4", self.files())

    def test_a_format_with_video_and_audio_needs_no_ffmpeg(self):
        command = template("1) ").replace("bv*+ba/b", "b")
        self.without_ffmpeg(command, self.info(VP9_1080, OPUS, muxed("only", 640, 360)))
        self.assertEqual({"T [abc].mp4"}, self.files())


class LoggingTests(BehaviorCase):
    """The logging commands in SKILL.md § Defaults, run while `<dir>` does not exist yet."""

    def setUp(self):
        super().setUp()
        text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.defaults = text.split("\n## Defaults\n", 1)[1].split("\n## ", 1)[0]

    def run_recipe(self, recipe: str, info: Path):
        """Run a whole code block; the default template stands in for `yt-dlp ...`."""
        command = template("1) ").replace(
            '"<url>"', f'--ignore-config --enable-file-urls --load-info-json "{info}"')
        script = recipe.replace("yt-dlp ...", command).replace("<dir>", str(self.out))
        shell = "bash" if "pipefail" in recipe else "sh"
        return subprocess.run([shell, "-c", script], capture_output=True, text=True, timeout=60)

    def test_every_recipe_writes_the_log_and_keeps_the_exit_code(self):
        recipes = [b for b in ec.iter_command_blocks(self.defaults) if "yt-dlp.log" in b]
        self.assertTrue(recipes, "no logging recipe in § Defaults")
        for recipe in recipes:
            with self.subTest(recipe=recipe):
                shutil.rmtree(self.out, ignore_errors=True)
                proc = self.run_recipe(recipe, self.info(VP9_1080, OPUS))
                self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                self.assertEqual({"T [abc].mp4", "yt-dlp.log"}, self.files())
                log = self.out / "yt-dlp.log"
                self.assertIn("[Merger]", log.read_text(encoding="utf-8"))
                failing = self.info(VP8, OPUS, vid="other")  # MP4 cannot hold VP8
                self.assertNotEqual(0, self.run_recipe(recipe, failing).returncode)
                self.assertIn("ERROR:", log.read_text(encoding="utf-8"))

    def test_the_recorded_path_is_the_finished_file(self):
        [sink] = re.findall(r'--print-to-file "[^"]+" "<dir>/[^"]+"', self.defaults)
        self.download(template("1) ").replace('"<url>"', f'{sink} "<url>"'),
                      self.info(VP9_1080, OPUS))
        recorded = (self.out / "yt-dlp.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual([str(self.out / "T [abc].mp4")], recorded)


class MuxedOnlySiteTests(BehaviorCase):
    def test_extracting_audio_does_not_delete_the_video(self):
        """yt-dlp converts, then deletes, a video with the same name."""
        info = self.info(muxed("only", 1280, 720))
        self.download(template("1) "), info)
        before = hashlib.sha256((self.out / "T [abc].mp4").read_bytes()).hexdigest()
        self.download(template("4) ", " -x "), info)
        self.assertEqual({"T [abc].mp4", "T [abc] audio.mp3"}, self.files())
        after = hashlib.sha256((self.out / "T [abc].mp4").read_bytes()).hexdigest()
        self.assertEqual(before, after)


class PlaylistArchiveTests(BehaviorCase):
    def test_archive_blocks_a_rerun_and_the_documented_override_lifts_it(self):
        info = self.info(VP9_1080, OPUS)
        command = template("3) ")
        self.download(command, info)
        shutil.rmtree(next(p for p in self.out.iterdir() if p.is_dir()))
        self.assertIn("has already been recorded in the archive", self.download(command, info))
        self.assertEqual({".yt-dlp-archive.txt"}, self.files())
        code, text = self.run_doc(command, info, "--no-download-archive")
        self.assertEqual(0, code, text)
        self.assertEqual(2, len(self.files()), self.files())


class LiveStreamFileNameTests(BehaviorCase):
    """One name for both kinds of recording: the second one was skipped with exit code 0."""

    def stream_info(self, live: bool, title: str = "T") -> Path:
        formats = [stream("start", 1280, 720, "avc1", "mp4a.40.2", "muxed.mp4", "mp4"),
                   stream("now", 1280, 720, "avc1", "mp4a.40.2", "muxed.mp4", "mp4")]
        formats[0]["is_from_start"] = live
        info = self.info(*formats, title=title)
        data = json.loads(info.read_text(encoding="utf-8"))
        info.write_text(json.dumps({**data, "is_live": live}), encoding="utf-8")
        return info

    def from_now(self) -> str:
        """The change that the template's text describes."""
        return template("7) ").replace("--live-from-start ", "").replace(" from-start", "")

    def test_the_two_recordings_and_the_finished_video_have_three_names(self):
        self.download(template("7) "), self.stream_info(live=True))
        self.download(self.from_now(), self.stream_info(live=True))
        self.download(template("1) "), self.stream_info(live=False))
        names = self.files()
        self.assertEqual(3, len(names), names)
        self.assertLessEqual({"T [abc] from-start.mp4", "T [abc].mp4"}, names)

    def test_a_long_title_hides_the_date_and_the_documented_addition_helps(self):
        info = self.stream_info(live=True, title="直播" * 40)
        def name(command):
            code, text = self.run_doc(command, info, "--simulate", "--print", "filename")
            self.assertEqual(0, code, text)
            return Path(text.strip().splitlines()[-1]).name
        self.assertEqual("直播" * 30 + " [abc].mp4", name(self.from_now()))
        text = (REFERENCES / "scenario-templates.md").read_text(encoding="utf-8")
        [addition] = re.findall(r"add\n` (%\([^`]+)` after the ID", text)
        self.assertRegex(name(self.from_now().replace("[%(id)s]", f"[%(id)s] {addition}")),
                         r"\[abc\] \d{10,}\.mp4$")


@unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp not installed")
class ForgedHeaderTests(unittest.TestCase):
    """yt-dlp's default gets around a geographic restriction with a forged header."""

    EXTRACTORS = """
from yt_dlp.extractor.common import InfoExtractor

class GeoDemoIE(InfoExtractor):
    _VALID_URL = r'refuses:(?P<id>abc)'

    def _real_extract(self, url):
        if not self._x_forwarded_for_ip:
            self.raise_geo_restricted(countries=['GB'])
        return {'id': 'abc', 'title': 'T', 'url': 'http://example.invalid/a.mp4'}

class GeoDemoFromTheStartIE(GeoDemoIE):
    _VALID_URL = r'known:(?P<id>abc)'
    _GEO_COUNTRIES = ['GB']
"""

    def test_only_the_documented_flag_stops_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "demo" / "yt_dlp_plugins" / "extractor" / "demo.py"
            plugin.parent.mkdir(parents=True)
            plugin.write_text(self.EXTRACTORS, encoding="utf-8")
            for command in (template("1) "), template("9) ", "-F")):
                self.assertIn(" --xff never ", command)
                for url in ("refuses:abc", "known:abc"):
                    for documented in (True, False):
                        with self.subTest(command=command, url=url, documented=documented):
                            shown = command if documented else command.replace(" --xff never ", " ")
                            argv = [a.replace("<dir>", tmp).replace("<url>", url)
                                    for a in shlex.split(shown)[1:]]
                            proc = subprocess.run(
                                ["yt-dlp", "--ignore-config", "--plugin-dirs", tmp, "-v", "--simulate", *argv],
                                capture_output=True, text=True, timeout=60)
                            text = proc.stdout + proc.stderr
                            self.assertEqual(not documented, "as X-Forwarded-For" in text, text)
                            self.assertEqual(documented, "due to geo restriction" in text, text)


class ResolutionCapTests(BehaviorCase):
    """Each check runs on combined files and on separate streams: a selector
    such as `bv*[..]+ba/b[..]` has one branch for each, and testing only
    combined files left the first branch unchecked."""

    def videos(self, *sizes):
        """Yield (kind, info, suffix of the selected format ID) per layout."""
        yield "combined", self.info(*[muxed(f"{w}x{h}", w, h) for w, h in sizes]), ""
        separate = [stream(f"{w}x{h}", w, h, "avc1.4d401f", "none", "avc.mp4", "mp4") for w, h in sizes]
        yield "separate", self.info(*separate, AAC), "+aac"

    def test_every_cap_template_refuses_a_larger_video(self):
        for size in ((2560, 1440), (1440, 2560)):
            for kind, info, _ in self.videos(size):
                for command in section_commands("scenario-templates.md", "2) "):
                    if "-F" in command:
                        continue
                    with self.subTest(size=size, kind=kind, command=command):
                        code, text = self.run_doc(command, info, "--simulate")
                        self.assertNotEqual(0, code, text)
                        self.assertIn("Requested format is not available", text)

    def test_portrait_template_keeps_full_1080p(self):
        for kind, info, suffix in self.videos((608, 1080), (1080, 1920)):
            with self.subTest(kind=kind):
                self.assertEqual("1080x1920" + suffix,
                                 self.selected(template("2) ", "width<=1080"), info))

    def test_mixed_orientation_selector(self):
        guide = (REFERENCES / "format-selection-guide.md").read_text(encoding="utf-8")
        selector = re.search(r'-f "([^"]*aspect_ratio[^"]*)"', guide).group(1)
        command = f'yt-dlp -f "{selector}" "<url>"'
        for expected, sizes in {
            "1080x1920": [(608, 1080), (1080, 1920), (1440, 2560)],
            "1920x1080": [(1280, 720), (1920, 1080), (2560, 1440)],
        }.items():
            for kind, info, suffix in self.videos(*sizes):
                with self.subTest(expected=expected, kind=kind):
                    self.assertEqual(expected + suffix, self.selected(command, info))


class RecoveryTests(BehaviorCase):
    def test_failed_mp4_merge_is_an_error_and_the_retry_fixes_it(self):
        info = self.info(VP8, OPUS)
        code, text = self.run_doc(template("1) "), info)
        self.assertNotEqual(0, code)
        self.assertIn("Conversion failed!", text)
        [retry] = section_commands("safety-and-recovery.md", "`Postprocessing: Conversion failed!`")
        text = self.download(retry, info)
        self.assertIn("has already been downloaded", text, "the streams should be reused")
        self.assertIn("T [abc].mkv", self.files())

    def test_hls_fallback_avoids_direct_streams(self):
        info = self.info(
            stream("137", 1920, 1080, "avc1", "none", "avc.mp4", "mp4", "https"),
            stream("616", 1920, 1080, "vp09", "none", "vp9.webm", "mp4", "m3u8_native"),
            stream("251", None, None, "none", "opus", "opus.webm", "webm", "https"),
            stream("234", None, None, "none", None, "aac.m4a", "mp4", "m3u8_native"))
        [command] = [c for c in section_commands("safety-and-recovery.md", "YouTube JavaScript challenge")
                     if "m3u8" in c]
        self.assertEqual("616+234", self.selected(command, info))


class FileNameLengthTests(BehaviorCase):
    def test_long_chinese_titles_fit_in_every_template(self):
        # 11-byte IDs are YouTube's; 19 digits is X/Twitter, the longest common one.
        info = self.info(muxed("m", 1920, 1080), title="罄竹難書的食安問題" * 30, vid="1" * 19)
        commands = [c for _, c in ec.extract_commands() if "%(title)" in c and "-o" in c and "<dir>" in c]
        self.assertGreater(len(commands), 10)
        for command in commands:
            command = re.sub(r"--cookies(-from-browser)? \S+", "", command)
            command = re.sub(r'-f "[^"]*"', "", command)
            with self.subTest(command=command):
                code, text = self.run_doc(command, info, "--simulate", "--print", "filename")
                self.assertEqual(0, code, text)
                name = Path(text.strip().splitlines()[-1]).name
                self.assertIn("罄竹難書", name)
                self.assertLessEqual(len((name + TEMPORARY_SUFFIX).encode()), FILE_NAME_LIMIT, name)


if __name__ == "__main__":
    unittest.main()
