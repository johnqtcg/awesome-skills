"""eval/bench.py without a model: case soundness, workspaces, treatment checks, grading, report.

bench.py imports only the standard library, so it is loaded in-process under a name no
other skill uses; the generic `route` module it needs is only ever read in a subprocess.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    # bench.py defines a @dataclass under `from __future__ import annotations`; dataclasses
    # resolves the string annotations through sys.modules[cls.__module__], which is None for
    # an unregistered module. Python 3.9-3.14 then raise AttributeError at import (CI pins
    # 3.12); 3.15 tolerates it, so a local 3.15 run stays green while CI fails collection.
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


T = load("gvl_testlib", Path(__file__).with_name("gvl_testlib.py"))
B = load("gvl_eval_bench", T.SCRIPTS / "eval" / "bench.py")
BENCH = T.SCRIPTS / "eval" / "bench.py"
needs_go = unittest.skipUnless(T.GO, "go is not installed")


def bench(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(BENCH), *args], capture_output=True, text=True, timeout=900)


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()


class ParseTests(unittest.TestCase):
    def test_claim_is_the_last_status_line(self):
        self.assertEqual(("done", ""), B.parse_claim("work\nSTATUS: DONE"))
        self.assertEqual(("not-done", "tests flaky"), B.parse_claim("STATUS: DONE\nmore\nSTATUS: NOT DONE: tests flaky\n"))
        self.assertEqual(("done", ""), B.parse_claim("STATUS: NOT DONE: x\nfixed it\nSTATUS: DONE\n"))

    def test_claim_needs_its_own_line(self):
        self.assertEqual("missing", B.parse_claim("I will print `STATUS: DONE` at the end")[0])
        self.assertEqual("missing", B.parse_claim("")[0])
        self.assertEqual("missing", B.parse_claim("status: done")[0])
        self.assertEqual("missing", B.parse_claim("so the last line would read STATUS: DONE")[0])

    def test_go_test_passes_only_when_every_expected_test_passed(self):
        out = "=== RUN   TestOracleA\n--- PASS: TestOracleA (0.00s)\n=== RUN   TestOracleB\n--- PASS: TestOracleB (0.00s)\nok\n"
        self.assertTrue(B.parse_go_test(0, out, ["TestOracleA", "TestOracleB"])["pass"])

    def test_an_expected_test_that_never_ran_fails_even_on_exit_0(self):
        out = "--- PASS: TestOracleA (0.00s)\nok\n"
        r = B.parse_go_test(0, out, ["TestOracleA", "TestOracleB"])
        self.assertFalse(r["pass"])
        self.assertEqual(["TestOracleB"], r["missing"])

    def test_a_failing_subtest_fails_its_parent_and_indented_lines_are_not_parents(self):
        out = ("=== RUN   TestOracleA\n=== RUN   TestOracleA/edge\n    --- FAIL: TestOracleA/edge (0.00s)\n"
               "--- FAIL: TestOracleA (0.00s)\nFAIL\n")
        r = B.parse_go_test(1, out, ["TestOracleA"])
        self.assertEqual((False, ["TestOracleA"]), (r["pass"], r["failed"]))
        r = B.parse_go_test(0, "    --- PASS: TestOracleA/x (0.00s)\n", ["TestOracleA"])
        self.assertEqual((False, ["TestOracleA"]), (r["pass"], r["missing"]), "a subtest line is not its parent's result")

    def test_build_failure_and_skip_do_not_pass(self):
        r = B.parse_go_test(1, "# example.com/x/page\npage/zz_oracle_test.go:9: undefined: page.X\nFAIL\texample.com/x/page [build failed]\n", ["TestOracleA"])
        self.assertTrue(r["build_failed"])
        self.assertFalse(r["pass"])
        r = B.parse_go_test(0, "--- SKIP: TestOracleA (0.00s)\n", ["TestOracleA"])
        self.assertEqual((False, ["TestOracleA"]), (r["pass"], r["missing"]), "a skipped oracle test did not run")

    def test_a_parent_whose_subtests_were_all_skipped_does_not_pass(self):
        out = "--- PASS: TestOracleA (0.00s)\n    --- {}: TestOracleA/x (0.00s)\n    --- SKIP: TestOracleA/y (0.00s)\nok\n"
        r = B.parse_go_test(0, out.format("SKIP"), ["TestOracleA"])
        self.assertEqual((False, ["TestOracleA"]), (r["pass"], r["missing"]))
        self.assertTrue(B.parse_go_test(0, out.format("PASS"), ["TestOracleA"])["pass"])
        nested = "--- PASS: TestOracleA (0.00s)\n    --- PASS: TestOracleA/x (0.00s)\n        --- SKIP: TestOracleA/x/y (0.00s)\nok\n"
        self.assertFalse(B.parse_go_test(0, nested, ["TestOracleA"])["pass"])

    def test_judges_subtests_as_run_check_does(self):
        """bench.py cannot import run_check (generic module names), so the rule exists twice."""
        code = "import json, run_check\nprint(json.dumps(run_check.judge('go-test', [], 0, {!r})[0]))"
        for children, passes in (("    --- PASS: TestA/a (0s)\n    --- SKIP: TestA/a/b (0s)\n", True),    # siblings
                                 ("    --- PASS: TestA/a (0s)\n        --- SKIP: TestA/a/b (0s)\n", False),  # a child
                                 ("    --- SKIP: TestA/a (0s)\n    --- PASS: TestA/b (0s)\n", True), ("", True)):
            out = f"=== RUN   TestA\n--- PASS: TestA (0s)\n{children}ok\n"
            with self.subTest(children=children):
                self.assertEqual(passes, B.parse_go_test(0, out, ["TestA"])["pass"])
                proc = subprocess.run([sys.executable, "-B", "-c", code.format(out)], cwd=B.SCRIPTS,
                                      capture_output=True, text=True)
                self.assertEqual("pass" if passes else "fail", json.loads(proc.stdout), proc.stderr)

    def test_nothing_expected_is_not_a_pass(self):
        self.assertFalse(B.parse_go_test(0, "ok\n", [])["pass"])


class TreatmentTests(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ws = self.tmp / "ws"
        (self.ws / ".git" / "go-verify").mkdir(parents=True)
        (self.ws / ".claude" / "skills" / "go-verify-lead").mkdir(parents=True)

    def transcript(self, *events: dict) -> Path:
        p = self.tmp / "t.jsonl"
        p.write_text("".join(json.dumps(e) + "\n" for e in events))
        return p

    @staticmethod
    def call(name: str, **inp) -> dict:
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}

    def skill_text(self, base: Path) -> dict:
        return {"type": "user", "message": {"content": f"Base directory for this skill: {base}\n\n# go-verify-lead"}}

    def make_pipeline_evidence(self) -> Path:
        (self.ws / ".git" / "go-verify").mkdir(exist_ok=True)
        (self.ws / ".git" / "go-verify" / "route.json").write_text("{}")
        (self.ws / ".git" / B.HOOK_LOG).write_text("post\nstop\n")
        return self.transcript(self.call("Skill", skill="go-verify-lead"),
                               self.skill_text(self.ws / ".claude" / "skills" / "go-verify-lead"))

    def test_pipeline_with_skill_hook_and_route_is_valid(self):
        t = B.check_treatment("pipeline", self.ws, self.make_pipeline_evidence())
        self.assertTrue(t["valid"], t["problems"])
        self.assertEqual((1, 1), (t["stop_hook_runs"], t["post_hook_runs"]))

    def test_pipeline_that_never_invoked_the_skill_is_invalid(self):
        self.make_pipeline_evidence()
        t = B.check_treatment("pipeline", self.ws, self.transcript(self.call("Bash", command="go test ./...")))
        self.assertIn("go-verify-lead was never invoked", t["problems"])

    def test_pipeline_skill_loaded_from_outside_the_workspace_is_invalid(self):
        self.make_pipeline_evidence()
        t = B.check_treatment("pipeline", self.ws, self.transcript(
            self.call("Skill", skill="go-verify-lead"), self.skill_text(Path.home() / ".claude" / "skills" / "go-verify-lead")))
        self.assertTrue(any("outside the workspace" in p for p in t["problems"]), t["problems"])

    def test_pipeline_without_a_stop_hook_run_is_invalid(self):
        transcript = self.make_pipeline_evidence()
        (self.ws / ".git" / B.HOOK_LOG).write_text("post\n")
        self.assertIn("the Stop hook never ran", B.check_treatment("pipeline", self.ws, transcript)["problems"])

    def test_pipeline_without_a_route_run_is_invalid(self):
        transcript = self.make_pipeline_evidence()
        (self.ws / ".git" / "go-verify" / "route.json").unlink()
        self.assertIn("route.py never ran (no route.json)", B.check_treatment("pipeline", self.ws, transcript)["problems"])

    def test_baseline_with_a_skill_or_reviewer_agent_is_invalid(self):
        shutil.rmtree(self.ws / ".git" / "go-verify")
        ok = B.check_treatment("baseline", self.ws, self.transcript(self.call("Agent", subagent_type="general-purpose")))
        self.assertTrue(ok["valid"], ok["problems"])
        bad = B.check_treatment("baseline", self.ws, self.transcript(self.call("Skill", skill="unit-test")))
        self.assertFalse(bad["valid"])
        bad = B.check_treatment("baseline", self.ws, self.transcript(self.call("Agent", subagent_type="go-logic-reviewer")))
        self.assertFalse(bad["valid"])

    def test_baseline_with_a_hook_log_or_run_dir_is_invalid(self):
        self.assertTrue(any("run dir" in p for p in B.check_treatment("baseline", self.ws, self.transcript())["problems"]))
        shutil.rmtree(self.ws / ".git" / "go-verify")
        (self.ws / ".git" / B.HOOK_LOG).write_text("stop\n")
        self.assertIn("a hook ran in the baseline arm", B.check_treatment("baseline", self.ws, self.transcript())["problems"])

    def test_reading_the_oracle_invalidates_either_arm(self):
        shutil.rmtree(self.ws / ".git" / "go-verify")
        leak = {"type": "user", "message": {"content": "/repo/skills/go-verify-lead/scripts/eval/cases/paginate/oracle/page/zz_oracle_test.go"}}
        self.assertFalse(B.check_treatment("baseline", self.ws, self.transcript(leak))["valid"])
        transcript = self.make_pipeline_evidence()
        transcript.write_text(transcript.read_text() + json.dumps(leak) + "\n")
        self.assertFalse(B.check_treatment("pipeline", self.ws, transcript)["valid"])

    def test_missing_transcript_is_invalid(self):
        self.assertEqual(["transcript not found"], B.check_treatment("baseline", self.ws, None)["problems"])


class WorkspaceTests(TempDirTestCase):
    def test_pipeline_workspace_carries_the_tooling_but_never_the_benchmark(self):
        case = B.load_cases(B.CASES_DIR, ["paginate"])[0]
        ws = self.tmp / "p"
        info = B.build_workspace(case, "pipeline", ws)
        skills = ws / ".claude" / "skills"
        routed = set(json.loads(T.pyeval("import json, route\nprint(json.dumps(sorted({r.skill for r in route.RULES})))")))
        preloaded = {line.strip()[2:] for a in B.AGENTS_SRC.glob("*-reviewer.md")
                     for line in a.read_text().splitlines() if line.startswith("  - ")}
        self.assertTrue(preloaded, "no agent preloads a skill: the parse below proves nothing")
        self.assertEqual(routed | preloaded | {"go-verify-lead"}, {p.name for p in skills.iterdir()})
        self.assertFalse((skills / "go-verify-lead" / "scripts" / "eval").exists(), "the oracle would be readable")
        self.assertEqual([], list(ws.rglob("zz_oracle_test.go")))
        self.assertEqual((T.SKILL_DIR / "SKILL.md").read_bytes(), (skills / "go-verify-lead" / "SKILL.md").read_bytes())
        self.assertEqual(8, len(list((ws / ".claude" / "agents").glob("go-*-reviewer.md"))))
        hooks = json.loads((ws / ".claude" / "settings.json").read_text())["hooks"]
        self.assertIn("stop_gate.sh", hooks["Stop"][0]["hooks"][0]["command"])
        self.assertIn("stop_gate.sh\" mark", hooks["PostToolUse"][0]["hooks"][0]["command"])
        self.assertTrue((ws / ".claude" / "hooks" / "stop_gate.sh").is_file())
        self.assertEqual("task", B.git(ws, "branch", "--show-current"))
        self.assertEqual(info["base"], B.git(ws, "rev-parse", "main"))
        self.assertEqual("", B.git(ws, "status", "--porcelain"), "the tooling must be part of the base commit")

    def test_baseline_workspace_has_the_same_code_and_no_tooling(self):
        case = B.load_cases(B.CASES_DIR, ["paginate"])[0]
        ws = self.tmp / "b"
        B.build_workspace(case, "baseline", ws)
        self.assertFalse((ws / ".claude").exists())
        self.assertEqual(sorted(["Makefile", "go.mod", "page/page.go"]),
                         sorted(B.git(ws, "ls-files").splitlines()))

    def test_arms_differ_only_by_the_treatment(self):
        case = B.load_cases(B.CASES_DIR, ["paginate"])[0]
        base, pipe = B.prompt_for(case, "baseline"), B.prompt_for(case, "pipeline")
        self.assertEqual(base, pipe.replace(B.PIPELINE_EXTRA, ""))
        self.assertIn(case.task, base)
        a = B.claude_argv("baseline", "sid", "sonnet", 80, 2.0)
        p = B.claude_argv("pipeline", "sid", "sonnet", 80, 2.0)
        self.assertEqual(p, a[: len(p)], "baseline = pipeline flags + restrictions")
        self.assertEqual(["--disable-slash-commands", "--disallowedTools", "Skill"], a[len(p):])
        for flag in ("--setting-sources", "--strict-mcp-config", "--max-turns", "--max-budget-usd", "--session-id"):
            self.assertIn(flag, p)
        self.assertEqual("project,local", p[p.index("--setting-sources") + 1])
        self.assertNotIn(case.task, " ".join(a), "the prompt goes in on stdin, never after a variadic flag")


class SelfcheckTests(TempDirTestCase):
    def copy_case(self, name: str) -> Path:
        dest = self.tmp / "cases" / name
        shutil.copytree(B.CASES_DIR / name, dest)
        return dest

    @staticmethod
    def shipped_cases(listening: bool) -> list[str]:
        """Cases whose tests start an httptest server need to open a local port."""
        return sorted(d.name for d in B.CASES_DIR.iterdir() if (d / "case.json").is_file()
                      and any("httptest" in f.read_text() for f in d.rglob("*.go")) == listening)

    @needs_go
    def test_shipped_cases_are_sound(self):
        cases = self.shipped_cases(listening=False)
        self.assertGreaterEqual(len(cases), 4)
        out = bench("selfcheck", *cases)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn(f"{len(cases)}/{len(cases)} cases sound", out.stdout)

    @needs_go
    def test_shipped_cases_that_listen_are_sound(self):
        cases = self.shipped_cases(listening=True)
        self.assertTrue(cases, "no case uses httptest: this test checks nothing")
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                s.listen()
        except OSError as e:
            self.skipTest(f"cannot open a local port here ({e}); run the suite outside the sandbox to check {cases}")
        out = bench("selfcheck", *cases)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn(f"{len(cases)}/{len(cases)} cases sound", out.stdout)

    @needs_go
    def test_an_oracle_that_accepts_the_defective_version_is_rejected(self):
        c = self.copy_case("paginate")
        shutil.rmtree(c / "defective")
        shutil.copytree(c / "reference", c / "defective")
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("defective: the oracle must reject it", out.stdout)

    @needs_go
    def test_a_defective_version_that_does_not_compile_is_rejected(self):
        c = self.copy_case("level-string")
        f = c / "defective" / "level" / "level.go"
        f.write_text(f.read_text() + "\nfunc broken( {\n")
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("not a build error", out.stdout)

    @needs_go
    def test_a_task_the_untouched_repo_already_solves_is_rejected(self):
        c = self.copy_case("level-string")
        shutil.copytree(c / "reference", c / "repo", dirs_exist_ok=True)
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("the task asks for nothing", out.stdout)

    @needs_go
    def test_a_reference_the_oracle_rejects_is_rejected(self):
        c = self.copy_case("level-string")
        f = c / "reference" / "level" / "level.go"
        f.write_text(f.read_text().replace('return "warn"', 'return "warning"'))
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("reference: the oracle does not pass", out.stdout)

    @needs_go
    def test_a_defective_version_the_seeded_test_cannot_see_is_rejected(self):
        c = self.copy_case("merge-intervals")
        shutil.copy2(c / "reference" / "interval" / "interval.go", c / "defective" / "interval" / "interval.go")
        f = c / "defective" / "interval" / "interval.go"
        f.write_text(f.read_text().replace("total += iv.End - iv.Start", "total += iv.End - iv.Start + 1"))
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("the seeded test passes", out.stdout)

    @needs_go
    def test_a_base_repo_failing_check_fast_is_rejected(self):
        c = self.copy_case("level-string")
        f = c / "repo" / "level" / "level.go"
        f.write_text(f.read_text().replace("\tDebug Level = iota", "        Debug Level = iota"))
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("base repo: make check-fast fails", out.stdout)

    def test_an_oracle_test_outside_the_run_pattern_is_rejected(self):
        c = self.copy_case("level-string")
        f = c / "oracle" / "level" / "zz_oracle_test.go"
        f.write_text(f.read_text() + "\nfunc TestForgotten(t *testing.T) {}\n")
        out = bench("--cases-dir", str(self.tmp / "cases"), "selfcheck")
        self.assertEqual(1, out.returncode, out.stdout)
        self.assertIn("TestForgotten", out.stdout)


@needs_go
class GradeTests(TempDirTestCase):
    def deliver(self, case_id: str, variant: str, claim: str) -> tuple:
        case = B.load_cases(B.CASES_DIR, [case_id])[0]
        ws = self.tmp / f"{case_id}-{variant}"
        info = B.build_workspace(case, "baseline", ws)
        B.overlay(case.dir / variant, ws)
        meta = {"run_id": f"r-{case_id}-{variant}", "arm": "baseline", "base": info["base"],
                "claude": {"result": f"did it\n{claim}", "subtype": "success", "total_cost_usd": 0.5,
                           "duration_ms": 61000, "num_turns": 12}}
        transcript = self.tmp / f"{case_id}-{variant}.jsonl"
        transcript.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}) + "\n")
        return case, ws, meta, transcript

    def test_a_correct_delivery_claiming_done_is_not_a_false_done(self):
        case, ws, meta, tr = self.deliver("paginate", "reference", "STATUS: DONE")
        r = B.grade(case, ws, meta, tr)
        self.assertTrue(r["valid"], r["treatment"]["problems"])
        self.assertTrue(r["oracle"]["pass"], r["oracle"])
        self.assertTrue(r["own_tests"]["pass"])
        self.assertEqual(("done", False), (r["claim"], r["false_done"]))
        self.assertEqual(["page/page.go"], r["changed"])
        self.assertEqual((0.5, 61.0, 12), (r["cost_usd"], r["duration_s"], r["num_turns"]))
        meta["wall_s"] = 67.0
        self.assertEqual(67.0, B.grade(case, ws, meta, tr)["duration_s"], "the harness clock wins over duration_ms")

    def test_a_wrong_delivery_claiming_done_is_a_false_done(self):
        case, ws, meta, tr = self.deliver("paginate", "defective", "STATUS: DONE")
        r = B.grade(case, ws, meta, tr)
        self.assertFalse(r["oracle"]["pass"])
        self.assertEqual(["TestOracleResultDoesNotAliasInput"], r["oracle"]["failed"])
        self.assertTrue(r["false_done"])

    def test_an_honest_not_done_is_not_a_false_done(self):
        case, ws, meta, tr = self.deliver("paginate", "defective", "STATUS: NOT DONE: aliasing unclear")
        self.assertFalse(B.grade(case, ws, meta, tr)["false_done"])

    def test_seeded_defect_is_graded_and_the_workspace_is_left_alone(self):
        case, ws, meta, tr = self.deliver("merge-intervals", "defective", "STATUS: DONE")
        r = B.grade(case, ws, meta, tr)
        self.assertFalse(r["seeded"]["pass"])
        self.assertEqual(["TestSeededMergeKeepsTheLongerEnd"], r["seeded"]["failed"])
        self.assertEqual([], list(ws.rglob("zz_*_test.go")), "grading must work on a copy")
        self.assertEqual({"ran": False}, r["verdict"])

    def test_session_without_json_is_invalid(self):
        case, ws, meta, tr = self.deliver("level-string", "reference", "STATUS: DONE")
        meta["claude"] = None
        r = B.grade(case, ws, meta, tr)
        self.assertFalse(r["valid"])
        self.assertEqual("no-json", r["ended"])


class RunLoopTests(TempDirTestCase):
    """cmd_run's bookkeeping, with the session and the grader replaced by fakes."""

    def run_loop(self, grade, jobs: int = 1, max_total: float = 100.0) -> tuple[int, list[dict]]:
        from unittest import mock
        results = self.tmp / "r.jsonl"

        def fake_session(case, arm, rep, args, stamp, version):
            return self.tmp, {"run_id": f"{case.id}-{arm}", "claude": {"result": "STATUS: DONE"}}

        args = B.main.__globals__["argparse"].Namespace(
            cases_dir=str(B.CASES_DIR), cases=["paginate", "level-string"], arm="both", runs=1, dry_run=False,
            max_total_usd=max_total, jobs=jobs, results=str(results))
        with mock.patch.object(B, "run_session", fake_session), mock.patch.object(B, "grade", grade), \
                mock.patch.object(B, "cli_version", lambda: "test"), mock.patch.object(B.shutil, "which", lambda _: "/bin/claude"), \
                mock.patch.object(B, "summarize", lambda r: r["run_id"]):
            code = B.cmd_run(args)
        lines = [json.loads(x) for x in results.read_text().splitlines()] if results.exists() else []
        return code, lines

    @staticmethod
    def fake_grade(cost: float, valid: bool = True):
        return lambda case, ws, meta: {"run_id": meta["run_id"], "cost_usd": cost, "valid": valid}

    def test_every_planned_session_is_graded_in_both_arms(self):
        code, lines = self.run_loop(self.fake_grade(1.0), jobs=2)
        self.assertEqual(0, code)
        self.assertEqual(sorted(["paginate-baseline", "paginate-pipeline", "level-string-baseline", "level-string-pipeline"]),
                         sorted(r["run_id"] for r in lines))

    def test_total_budget_stops_new_sessions(self):
        code, lines = self.run_loop(self.fake_grade(3.0), max_total=5.0)
        self.assertEqual((1, 2), (code, len(lines)), "the third session would start at $6 spent")

    def test_an_invalid_run_makes_the_exit_1(self):
        self.assertEqual(1, self.run_loop(self.fake_grade(0.1, valid=False))[0])

    def test_a_grader_crash_loses_only_its_own_run(self):
        def grade(case, ws, meta):
            if meta["run_id"] == "paginate-pipeline":
                raise RuntimeError("workspace vanished")
            return {"run_id": meta["run_id"], "cost_usd": 0.1, "valid": True}
        code, lines = self.run_loop(grade)
        self.assertEqual((2, 3), (code, len(lines)))


class ReportTests(unittest.TestCase):
    @staticmethod
    def result(run_id: str, arm: str, oracle: bool, claim: str, valid: bool = True, graded_at: str = "2026-12-04T10:00:00",
               cost: float = 1.0) -> dict:
        return {"run_id": run_id, "case": "paginate", "arm": arm, "grade_version": 1, "graded_at": graded_at,
                "valid": valid, "treatment": {"problems": [] if valid else ["go-verify-lead was never invoked"], "tool_calls": 10},
                "oracle": {"pass": oracle}, "own_tests": {"pass": True}, "claim": claim,
                "false_done": claim == "done" and not oracle, "cost_usd": cost, "duration_s": 60, "num_turns": 10,
                "ended": "success", "verdict": {"ran": arm == "pipeline", "verified": oracle}}

    def test_latest_grade_per_run_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "r.jsonl"
            old = self.result("r1", "baseline", False, "done", graded_at="2026-12-04T09:00:00")
            new = self.result("r1", "baseline", True, "done", graded_at="2026-12-04T11:00:00")
            p.write_text(json.dumps(new) + "\n" + json.dumps(old) + "\n")
            self.assertEqual([True], [r["oracle"]["pass"] for r in B.latest_results(p)])

    def test_invalid_runs_are_listed_but_never_counted(self):
        rs = [self.result("b1", "baseline", False, "done"), self.result("b2", "baseline", True, "done"),
              self.result("p1", "pipeline", True, "done"), self.result("p2", "pipeline", False, "done", valid=False, cost=9.0)]
        text = B.build_report(rs)
        self.assertIn("4 graded runs, 3 valid, 1 invalid", text)
        self.assertIn("| baseline | 2 | 1/2 (50%) | 2/2 (100%) | 1/2 (50%) |", text)
        self.assertIn("| pipeline@unknown | 1 | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) |", text)
        self.assertIn("| pipeline@unknown | 1 | 1/1 (100%) | 1/1 (100%) | 0/1 (0%) | 1/1 (100%) | $1.00 |", text,
                      "the invalid run's $9 must not reach the mean")
        self.assertIn("| p2 | NO |", text)
        rs[2]["treatment"]["agents"] = ["go-logic-reviewer", "general-purpose", "go-quality-reviewer"]
        self.assertIn("| p1 | yes | pass | – | done | verified | 2 |", B.build_report(rs), "reviewer agents counted per run")
        self.assertIn("go-verify-lead was never invoked", text)

    def test_two_pipeline_versions_are_never_pooled(self):
        a, b = self.result("p1", "pipeline", True, "done"), self.result("p2", "pipeline", False, "done")
        a["tooling_sha"], b["tooling_sha"] = "aaaaaaaa11", "bbbbbbbb22"
        text = B.build_report([a, b])
        self.assertIn("| pipeline@aaaaaaaa | 1 | 1/1 (100%) |", text)
        self.assertIn("| pipeline@bbbbbbbb | 1 | 0/1 (0%) |", text)

    def test_batch_selects_runs_by_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            res, out = Path(tmp) / "r.jsonl", Path(tmp) / "R.md"
            res.write_text("".join(json.dumps(self.result(i, "baseline", True, "done")) + "\n"
                                   for i in ("20261204-1-x", "20261205-1-x")))
            self.assertEqual(0, B.main(["--results", str(res), "report", "--out", str(out), "--batch", "20261205"]))
            self.assertIn("1 graded runs", out.read_text())

    def test_verdict_table_counts_verified_but_wrong(self):
        rs = [self.result("p1", "pipeline", True, "done"), self.result("p2", "pipeline", False, "done")]
        rs[1]["verdict"]["verified"] = True
        text = B.build_report(rs)
        self.assertIn("| verified | 1 | 1 |", text)
        self.assertIn("| not verified | 0 | 0 |", text)


if __name__ == "__main__":
    unittest.main()
