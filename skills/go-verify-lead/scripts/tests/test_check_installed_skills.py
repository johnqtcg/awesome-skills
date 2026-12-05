"""check_installed_skills.py against throwaway skill trees."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def load():
    spec = importlib.util.spec_from_file_location("gvl_testlib", Path(__file__).with_name("gvl_testlib.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = load()
SCRIPT = T.SCRIPTS / "check_installed_skills.py"


class CheckInstalledSkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.inst = Path(tmp.name) / "repo", Path(tmp.name) / "inst"
        for name in ("alpha", "beta"):
            d = self.repo / name / "references"
            d.mkdir(parents=True)
            (self.repo / name / "SKILL.md").write_text(f"---\nname: {name}\n---\nbody\n")
            (d / "guide.md").write_text("rules\n")
        shutil.copytree(self.repo, self.inst)

    def run_check(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "--repo-skills", str(self.repo),
                               "--installed", str(self.inst), *args], capture_output=True, text=True, timeout=30)

    def test_identical_copies_pass(self):
        out = self.run_check("alpha", "beta")
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn("all 2 skills installed and identical", out.stdout)

    def test_changed_reference_fails_and_names_the_file(self):
        (self.inst / "beta" / "references" / "guide.md").write_text("old rules\n")
        out = self.run_check("alpha", "beta")
        self.assertEqual(1, out.returncode)
        self.assertIn("DIFFERS  beta", out.stdout)
        self.assertIn("references/guide.md", out.stdout)

    def test_same_size_and_mtime_is_still_compared_by_content(self):
        """rsync and copytree keep mtimes, so size+mtime alone would call an edited file equal."""
        src, dst = self.repo / "alpha" / "references" / "guide.md", self.inst / "alpha" / "references" / "guide.md"
        dst.write_text("RULES\n")
        st = src.stat()
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(1, self.run_check("alpha").returncode)

    def test_a_difference_in_the_first_skill_is_not_masked_by_a_later_match(self):
        (self.inst / "alpha" / "SKILL.md").write_text("stale\n")
        self.assertEqual(1, self.run_check("alpha", "beta").returncode)

    def test_file_only_in_the_installed_copy_is_a_difference(self):
        (self.inst / "alpha" / "references" / "retired.md").write_text("a rule the repo deleted\n")
        out = self.run_check("alpha")
        self.assertEqual(1, out.returncode)
        self.assertIn("retired.md (only installed)", out.stdout)

    def test_missing_installed_skill_fails(self):
        shutil.rmtree(self.inst / "beta")
        out = self.run_check("alpha", "beta")
        self.assertEqual(1, out.returncode)
        self.assertIn("MISSING  beta", out.stdout)

    def test_caches_are_ignored(self):
        (self.inst / "alpha" / "__pycache__").mkdir()
        (self.inst / "alpha" / "__pycache__" / "x.pyc").write_bytes(b"\0")
        self.assertEqual(0, self.run_check("alpha").returncode)

    def test_all_compares_every_skill_present_in_both(self):
        out = self.run_check("--all")
        self.assertEqual(0, out.returncode)
        self.assertIn("all 2 skills", out.stdout)

    def test_comparing_a_directory_with_itself_is_refused(self):
        out = subprocess.run([sys.executable, str(SCRIPT), "--repo-skills", str(self.repo),
                              "--installed", str(self.repo), "alpha"], capture_output=True, text=True)
        self.assertEqual(2, out.returncode, "an installed copy compared with itself proves nothing")

    def test_unknown_skill_name_fails(self):
        self.assertEqual(1, self.run_check("gamma").returncode)

    def test_default_list_is_every_routed_skill(self):
        """The default must follow route.RULES, not a hand-kept list."""
        routed = set(T.pyeval("import json, route\nprint(json.dumps(sorted({r.skill for r in route.RULES})))")
                     .strip().strip("[]").replace('"', "").split(", "))
        for name in routed | {"go-verify-lead"}:
            (self.repo / name).mkdir(exist_ok=True)
            (self.repo / name / "SKILL.md").write_text("x\n")
            (self.inst / name).mkdir(exist_ok=True)
            (self.inst / name / "SKILL.md").write_text("x\n")
        out = self.run_check()
        self.assertEqual(0, out.returncode, out.stdout)
        self.assertIn(f"all {len(routed | {'go-verify-lead'})} skills", out.stdout)


if __name__ == "__main__":
    unittest.main()
