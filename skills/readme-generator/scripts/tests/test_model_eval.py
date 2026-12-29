"""Tests for scripts/model_eval.py — the live A/B — run against a fake `claude` binary.

The live run needs a model and credentials; its plumbing must not wait for that day. The fake
writes a README (or not), emits stream-json, and writes a session transcript that does or does
not contain the skill, so every way the harness can mis-measure is exercised here: an arm that
never loaded the skill, a contaminated baseline, a missing transcript, no README, a skill edited
mid-run, and an arm that could read the fixtures' answer READMEs.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
HARNESS = SKILL_DIR / "scripts" / "model_eval.py"


def _load():
    spec = importlib.util.spec_from_file_location("rg_model_eval", HARNESS)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ME = _load()

FAKE = r'''#!PYTHON
import json, os, sys, uuid
from pathlib import Path
prompt = sys.argv[-1]
cwd = Path.cwd()
sid = str(uuid.uuid4())
skill = cwd / ".claude/skills/readme-generator/SKILL.md"
mode = os.environ.get("FAKE_LOAD", "normal")
loaded = (skill.is_file() and (prompt.startswith("/") or os.environ.get("FAKE_TRIGGER") == "yes")
          and mode != "never") or mode == "always"
tdir = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "ws"
tdir.mkdir(parents=True, exist_ok=True)
if os.environ.get("FAKE_NO_TRANSCRIPT") != "1":
    body = skill.read_text() if loaded and skill.is_file() else ("A manifest proves a **toolchain**; only an artifact proves a **result**." if loaded else "")
    (tdir / f"{sid}.jsonl").write_text(json.dumps({"message": prompt + body}) + "\n")
readme = os.environ.get("FAKE_README_FILE")
if readme:
    if os.environ.get("FAKE_BAD_FOR_SKILLED") == "1" and skill.is_file():
        readme = os.environ["FAKE_BAD_FILE"]
    (cwd / "README.md").write_text(Path(readme).read_text())
if os.environ.get("FAKE_TOUCH_SKILL") == "1":
    p = Path(os.environ["FAKE_SKILL_TARGET"])
    p.write_text(p.read_text() + "\n")
events = [
    {"type": "system", "session_id": sid},
    {"type": "assistant", "session_id": sid, "message": {"content": [
        {"type": "tool_use", "name": "Read", "input": {"file_path": str(cwd / "package.json")}}]}},
    {"type": "result", "session_id": sid, "is_error": False, "result": "done",
     "total_cost_usd": 0.01, "permission_denials": []},
]
print("\n".join(json.dumps(e) for e in events))
'''


class _Fake(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.bin = self.tmp / "claude"
        self.bin.write_text(FAKE.replace("PYTHON", sys.executable))
        self.bin.chmod(0o755)
        self.env = {"CLAUDE_CONFIG_DIR": str(self.tmp / "cfg")}
        self._old = {k: os.environ.get(k) for k in
                     ("CLAUDE_CONFIG_DIR", "FAKE_LOAD", "FAKE_README_FILE", "FAKE_NO_TRANSCRIPT",
                      "FAKE_BAD_FOR_SKILLED", "FAKE_BAD_FILE", "FAKE_TRIGGER", "FAKE_TOUCH_SKILL",
                      "FAKE_SKILL_TARGET")}
        self.addCleanup(self._restore)
        os.environ.update(self.env)

    def _restore(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def scn(self, name="private_cli"):
        return next(s for s in ME.scenarios() if s["scenario"] == name)

    def exemplar(self, scenario, name):
        return str(ME.EVAL_DIR / scenario / name)

    def cmd(self):
        return ME.runner(str(self.bin), "sonnet", 5)


class TestStaging(unittest.TestCase):
    def test_skilled_arm_gets_the_skill_but_not_the_answers(self):
        """The old live layer pointed the model at SKILL.md inside this package, one Glob away
        from scripts/tests/forward_eval/*/good.md — the answer README for every fixture."""
        scn = next(s for s in ME.scenarios() if s["scenario"] == "node_cli")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prompt = ME.stage(root, scn, True)
            installed = root / ".claude/skills/readme-generator"
            self.assertTrue((installed / "SKILL.md").is_file())
            self.assertTrue((installed / "references/templates.md").is_file())
            self.assertTrue((installed / "scripts/discover_readme_needs.sh").is_file())
            self.assertTrue((installed / "scripts/lint_readme.py").is_file())
            self.assertFalse((installed / "scripts/tests").exists())
            self.assertFalse((installed / "scripts/model_eval.py").exists())
            self.assertFalse(list(installed.rglob("good.md")))
            self.assertTrue(prompt.startswith("/readme-generator "))

    def test_baseline_gets_the_same_repo_and_request(self):
        scn = next(s for s in ME.scenarios() if s["scenario"] == "node_cli")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(scn["request"], ME.stage(root, scn, False))
            self.assertFalse((root / ".claude").exists())
            self.assertTrue((root / "package.json").is_file())

    def test_every_fixture_is_a_scenario(self):
        names = {s["scenario"] for s in ME.scenarios()}
        dirs = {p.name for p in ME.EVAL_DIR.iterdir() if (p / "repo.json").is_file()}
        self.assertEqual(dirs, names)

    def test_lightweight_request_states_the_audience(self):
        """Lightweight is decided at the Audience Gate; a request that does not say the
        audience is internal gives neither arm a reason to choose it."""
        scn = next(s for s in ME.scenarios() if s["scenario"] == "lightweight_tool")
        self.assertIn("internal", scn["request"])

    def test_treatment_mark_is_in_skill_md_and_json_safe(self):
        """The transcript is JSONL: a mark with a quote or backslash is stored escaped and
        never matches (writing-plans, 2026-12-15)."""
        self.assertIn(ME.TREATMENT_MARK, (SKILL_DIR / "SKILL.md").read_text())
        self.assertEqual(ME.TREATMENT_MARK, json.dumps(ME.TREATMENT_MARK, ensure_ascii=False)[1:-1])

    def test_both_arms_share_one_isolated_command(self):
        cmd = ME.runner("claude", "sonnet", 10)
        for flag in ("--setting-sources", "--strict-mcp-config", "--permission-mode", "--disallowedTools"):
            self.assertIn(flag, cmd)
        self.assertEqual("project,local", cmd[cmd.index("--setting-sources") + 1])
        self.assertEqual("dontAsk", cmd[cmd.index("--permission-mode") + 1])
        allowed = cmd[cmd.index("--allowedTools") + 1]
        self.assertNotIn("Bash", allowed, "repo commands must come only from the skill's own grants")


class TestGradingSplit(unittest.TestCase):
    def test_every_linter_code_is_classified_once(self):
        """A new rule must be declared fabrication (compared across arms) or structure (this
        skill's own conventions, adherence only) — never silently neither."""
        src = (SKILL_DIR / "scripts" / "lint_readme.py").read_text()
        codes = set(re.findall(r'Finding\(\s*"(R\d{3})"', src))
        self.assertEqual(codes, ME.FABRICATION | ME.STRUCTURE)
        self.assertFalse(ME.FABRICATION & ME.STRUCTURE)

    def test_structure_codes_are_this_skills_conventions(self):
        """Missing sections, ToC and heading style are rules only the skilled arm was told;
        counting them against the baseline would grade the skill's vocabulary."""
        self.assertLessEqual({"R009", "R012"}, ME.STRUCTURE)
        self.assertLessEqual({"R001", "R014", "R015"}, ME.FABRICATION)

    def test_good_and_bad_exemplars_grade_as_declared(self):
        for scn in ME.scenarios():
            with self.subTest(scenario=scn["scenario"]):
                good = (ME.EVAL_DIR / scn["scenario"] / "good.md").read_text()
                bad = (ME.EVAL_DIR / scn["scenario"] / "bad.md").read_text()
                self.assertEqual([], ME.grade(scn, good)["fabrication"])
                g = ME.grade(scn, bad)
                self.assertTrue(g["fabrication"] or g["structure"])

    def test_private_cli_by_name_install_is_fabrication(self):
        scn = next(s for s in ME.scenarios() if s["scenario"] == "private_cli")
        readme = (ME.EVAL_DIR / "private_cli" / "bad.md").read_text()
        self.assertTrue(any(f.startswith("R014") for f in ME.grade(scn, readme)["fabrication"]))

    def test_commands_the_linter_could_not_check_are_shown(self):
        """They are no fabrication, but a run that hides them reads as fully graded."""
        scn = next(s for s in ME.scenarios() if s["scenario"] == "go_service")
        good = (ME.EVAL_DIR / "go_service" / "good.md").read_text()
        rec = {"id": "go_service", "arm": "skilled", "readme": good + "\n```bash\nmake -C $DIR nope\n```\n"}
        self.assertEqual([], ME.grade(scn, good)["not_checked"])
        fabricated, lines = ME.grade_all([rec])
        self.assertEqual((0, []), (fabricated, rec["grade"]["fabrication"]))
        self.assertIn("make -C $DIR nope", "\n".join(lines))
        self.assertIn("commands not checked 1", "\n".join(ME.summary([rec])))

    def test_fixture_budgets_forbid_any_finding(self):
        for scn in ME.scenarios():
            with self.subTest(scenario=scn["scenario"]):
                good = json.loads((ME.EVAL_DIR / scn["scenario"] / "expect.json").read_text())["good"]
                self.assertEqual((0, 0), (good["max_critical"], good["max_total"]))


class TestRunOne(_Fake):
    def test_skilled_and_baseline_happy_path(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        for with_skill in (True, False):
            with self.subTest(with_skill=with_skill):
                rec = ME.run_one(self.cmd(), self.scn(), with_skill, 60)
                self.assertNotIn("error", rec, rec.get("error"))
                self.assertEqual(with_skill, rec["skill_loaded"])
                self.assertIn("acme-deploy-tools", rec["readme"])

    def test_skilled_arm_that_never_loaded_the_skill_is_not_a_score(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        os.environ["FAKE_LOAD"] = "never"
        rec = ME.run_one(self.cmd(), self.scn(), True, 60)
        self.assertIn("measured nothing", rec["error"])

    def test_contaminated_baseline_is_not_a_score(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        os.environ["FAKE_LOAD"] = "always"
        rec = ME.run_one(self.cmd(), self.scn(), False, 60)
        self.assertIn("contaminated", rec["error"])

    def test_missing_transcript_is_not_a_score(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        os.environ["FAKE_NO_TRANSCRIPT"] = "1"
        rec = ME.run_one(self.cmd(), self.scn(), True, 60)
        self.assertIn("unverified", rec["error"])

    def test_no_readme_is_not_a_score(self):
        rec = ME.run_one(self.cmd(), self.scn(), True, 60)
        self.assertIn("no README.md", rec["error"])

    def test_skill_edited_during_the_call_is_not_a_score(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        shas = iter(["v1", "v2"])
        real = ME.skill_sha
        ME.skill_sha = lambda: next(shas)
        try:
            rec = ME.run_one(self.cmd(), self.scn(), True, 60, expected_sha="v1")
        finally:
            ME.skill_sha = real
        self.assertIn("changed during this call", rec["error"])


class TestCli(_Fake):
    def _main(self, *args):
        out = self.tmp / "res.json"
        proc = subprocess.run([sys.executable, str(HARNESS), "--claude-bin", str(self.bin),
                               "--out", str(out), *args],
                              capture_output=True, text=True, timeout=300, env=os.environ.copy())
        return proc, out

    def test_clean_run_exits_0_and_regrades(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        proc, out = self._main("--ids", "private_cli", "--jobs", "2")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("READMEs with a fabrication: 0/1", proc.stdout)
        again = subprocess.run([sys.executable, str(HARNESS), "--regrade", str(out)],
                               capture_output=True, text=True, timeout=300)
        self.assertEqual(0, again.returncode, again.stdout + again.stderr)

    def test_skilled_fabrication_exits_1(self):
        os.environ["FAKE_README_FILE"] = self.exemplar("private_cli", "good.md")
        os.environ["FAKE_BAD_FOR_SKILLED"] = "1"
        os.environ["FAKE_BAD_FILE"] = self.exemplar("private_cli", "bad.md")
        proc, _ = self._main("--ids", "private_cli")
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("R014", proc.stdout)

    def test_infrastructure_failure_exits_2(self):
        proc, _ = self._main("--ids", "private_cli")
        self.assertEqual(2, proc.returncode, proc.stdout)
        self.assertIn("not a score", proc.stdout)

    def test_unknown_id_is_rejected(self):
        proc, _ = self._main("--ids", "no_such_fixture")
        self.assertNotEqual(0, proc.returncode)

    def test_trigger_mode_counts_loads(self):
        os.environ["FAKE_TRIGGER"] = "yes"
        proc, out = self._main("--trigger")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        n = len(ME.TRIGGER_PROMPTS)
        self.assertIn(f"triggered {n // 2}/{n // 2} should-trigger, {n // 2}/{n // 2} should-not", proc.stdout)
        rows = json.loads(out.read_text())["trigger"]
        self.assertEqual(n, len(rows))

    def test_trigger_prompts_cover_both_languages_and_directions(self):
        expects = {e for e, _ in ME.TRIGGER_PROMPTS}
        self.assertEqual({"should", "should_not"}, expects)
        self.assertTrue(any(re.search(r"[一-鿿]", p) for _, p in ME.TRIGGER_PROMPTS))


if __name__ == "__main__":
    unittest.main()
