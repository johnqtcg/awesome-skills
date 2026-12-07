"""The forward eval's two arms differ only in the treatment.

Added 2026-12-07. Before that, `eval_forward.py` gave the with-skill arm file tools and a
pointer to the skill directory and gave the without-skill arm no tools at all: two variables
changed at once, nothing recorded whether the skill was actually read inside the turn budget,
and neither arm passed `--setting-sources local`, so the user's own CLAUDE.md and hooks reached
both. These tests run the harness with `subprocess.run` replaced, so no model is called.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[2]
HARNESS = SKILL_DIR / "scripts" / "eval_forward.py"


def load_harness():
    spec = importlib.util.spec_from_file_location("_mon_eval_forward_under_test", HARNESS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class ArmsDifferOnlyInTheTreatment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ev = load_harness()
        cls.fx = json.loads((SKILL_DIR / "scripts" / "tests" / "golden" /
                             "016_latency_slo_request.json").read_text(encoding="utf-8"))

    def capture(self, with_skill):
        calls = []

        def fake_run(cmd, **kw):
            calls.append((cmd, kw))
            return mock.Mock(returncode=0, stdout="answer", stderr="")

        with mock.patch.object(self.ev.subprocess, "run", side_effect=fake_run):
            ok, _ = self.ev.run_arm(self.fx, with_skill, "haiku", "/nowhere", max_turns=3)
        self.assertTrue(ok)
        self.assertEqual(1, len(calls))
        return calls[0]

    def test_both_arms_run_the_same_command(self):
        with_cmd, _ = self.capture(True)
        without_cmd, _ = self.capture(False)
        self.assertEqual(with_cmd, without_cmd,
                         "the arms must differ only in the prompt, not in tools or flags")

    def test_every_isolation_flag_is_on_the_command(self):
        cmd, _ = self.capture(True)
        joined = " ".join(cmd)
        for flag in ("--setting-sources local", "--disable-slash-commands",
                     "--strict-mcp-config", "--permission-mode dontAsk"):
            with self.subTest(flag=flag):
                self.assertIn(flag, joined)
        i = cmd.index("--tools")
        self.assertEqual("", cmd[i + 1], "both arms run with no tools")

    def test_with_arm_prompt_carries_every_treatment_file(self):
        _, kw = self.capture(True)
        prompt = kw["input"]
        for path in self.ev.TREATMENT:
            with self.subTest(file=path.name):
                body = path.read_text(encoding="utf-8")
                self.assertIn(body, prompt, f"{path.name} is not inlined in full")
        self.assertGreaterEqual(len(self.ev.TREATMENT), 4, "SKILL.md + three references")

    def test_without_arm_prompt_carries_none_of_it(self):
        _, kw = self.capture(False)
        prompt = kw["input"]
        self.assertNotIn("<skill>", prompt)
        for path in self.ev.TREATMENT:
            first_heading = next(line for line in path.read_text(encoding="utf-8").splitlines()
                                 if line.startswith("# "))
            self.assertNotIn(first_heading, prompt)

    def test_missing_treatment_refuses_to_run(self):
        with mock.patch.object(self.ev, "TREATMENT", [SKILL_DIR / "no-such-file.md"]):
            with self.assertRaises(SystemExit):
                self.ev.skill_bundle()

    def test_working_directory_inherits_no_project_claude_md(self):
        self.assertEqual([], self.ev.claude_md_ancestors(self.ev.neutral_cwd()))
        # ...and the repository this skill lives in is exactly what it must refuse
        self.assertTrue(self.ev.claude_md_ancestors(SKILL_DIR.resolve()) or
                        not (SKILL_DIR.parents[1] / "CLAUDE.md").exists())

    def test_refuses_a_directory_under_a_claude_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "CLAUDE.md").write_text("project rules", encoding="utf-8")
            inner = Path(tmp) / "run"
            inner.mkdir()
            with mock.patch.object(self.ev.tempfile, "mkdtemp", return_value=str(inner)):
                with self.assertRaises(SystemExit):
                    self.ev.neutral_cwd()

    def test_manifest_records_the_treatment_hash(self):
        bundle = self.ev.skill_bundle()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(self.ev.subprocess, "run",
                                  return_value=mock.Mock(stdout="2.1.331 (Claude Code)")):
            m = self.ev.write_manifest(tmp, bundle, "haiku", 3, ["MON-016"])
            on_disk = json.loads((Path(tmp) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m, on_disk)
        self.assertEqual(hashlib.sha256(bundle.encode("utf-8")).hexdigest(), m["skill_sha256"])
        self.assertEqual(self.ev.arm_command("haiku", 3), m["command"])


if __name__ == "__main__":
    unittest.main()
