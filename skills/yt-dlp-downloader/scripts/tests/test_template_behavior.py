"""Run the documented commands on local media and check the files they leave.

The other suites prove that a command parses and carries the right flags. They
stayed green while a second request for the same video was skipped with exit
code 0, so these tests take each command out of the docs, swap only the URL for
a local info-JSON, and look at the outcome. Offline: every stream is a file://
URL to media generated here.

NOT covered: real sites, SponsorBlock lookups, cookies, live streams.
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

    def info(self, *formats, title="T", vid="abc", subtitles=False) -> Path:
        data = {"id": vid, "title": title, "_type": "video", "extractor": "demo",
                "extractor_key": "Demo", "webpage_url": f"http://example.invalid/{vid}",
                "formats": []}
        for fmt in formats:
            fmt = dict(fmt)
            fmt["url"] = (self.media / fmt.pop("file")).as_uri()
            data["formats"].append(fmt)
        if subtitles:
            data["subtitles"] = {"en": [{"url": (self.media / "en.vtt").as_uri(), "ext": "vtt"}]}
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


class RepeatRequestTests(BehaviorCase):
    """A second request for the same video must produce what was asked for."""

    def setUp(self):
        super().setUp()
        self.video = self.info(VP9_1080, AVC_720, OPUS, AAC)
        self.download(template("1) "), self.video)
        self.assertEqual({"T [abc].mp4"}, self.files())

    def test_mp3_after_the_video(self):
        self.download(template("4) ", "-x"), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] audio.mp3"}, self.files())

    def test_mp3_with_the_preset_alias_after_the_video(self):
        self.download(template("4) ", "--preset-alias"), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] audio.mp3"}, self.files())

    def test_h264_after_a_vp9_download(self):
        self.download(template("1b) "), self.video)
        self.assertEqual({"T [abc].mp4", "T [abc] h264.mp4"}, self.files())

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
        probe = subprocess.run(["ffmpeg", "-i", str(self.out / "T [abc].mp4")],
                               capture_output=True, text=True, timeout=30)
        self.assertIn("Subtitle:", probe.stderr)


class MuxedOnlySiteTests(BehaviorCase):
    def test_extracting_audio_does_not_delete_the_video(self):
        """yt-dlp converts, then deletes, a video with the same name."""
        info = self.info(muxed("only", 1280, 720))
        self.download(template("1) "), info)
        before = hashlib.sha256((self.out / "T [abc].mp4").read_bytes()).hexdigest()
        self.download(template("4) ", "-x"), info)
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
