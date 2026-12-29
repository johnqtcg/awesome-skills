"""run_check.py against a real Go module: what each kind of check accepts as proof."""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path


def load():
    spec = importlib.util.spec_from_file_location("gvl_testlib", Path(__file__).with_name("gvl_testlib.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = load()


class RunCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = T.Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("calc/calc.go", T.clamp(upper=False))
        self.repo.commit("base")
        self.repo.write("calc/calc.go", T.clamp(upper=True))
        self.repo.write("calc/calc_test.go", T.CLAMP_TEST)
        self.repo.route()

    def check(self, cid: str, kind: str, *cmd: str):
        proc = self.repo.run_check("--id", cid, "--kind", kind, "--", *cmd)
        rec = self.repo.records()[-1] if self.repo.records() else None
        return proc, rec

    def overlay(self, mutated_src: str) -> str:
        mdir = self.repo.root.parent / (self.repo.root.name + "-mut")
        mdir.mkdir(exist_ok=True)
        (mdir / "calc.go").write_text(mutated_src)
        ov = mdir / "overlay.json"
        ov.write_text(json.dumps({"Replace": {str(self.repo.root / "calc" / "calc.go"): str(mdir / "calc.go")}}))
        self.addCleanup(lambda: __import__("shutil").rmtree(mdir, ignore_errors=True))
        return str(ov)


@unittest.skipUnless(T.GO, "requires the go toolchain")
class GoTestKindTests(RunCheckCase):
    def test_passing_verbose_run_passes_and_names_the_test(self):
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertEqual("pass", rec["status"])
        self.assertIn("TestClampUpper", rec["evidence"]["passed"])

    def test_failing_test_fails_and_quotes_the_failure(self):
        self.repo.write("calc/calc.go", T.clamp(upper=False))
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual(1, proc.returncode)
        self.assertEqual("fail", rec["status"])
        self.assertTrue(any("--- FAIL: TestClampUpper" in l for l in rec["evidence"]["first_failure"]))

    def test_every_test_skipped_is_not_a_pass(self):
        self.repo.write("calc/calc_test.go", "package calc\n\nimport \"testing\"\n\n"
                        "func TestSkipped(t *testing.T) { t.Skip(\"no env\") }\n")
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual("fail", rec["status"], rec["reason"])
        self.assertIn("verified nothing", rec["reason"])

    def test_a_parent_whose_subtests_were_all_skipped_is_not_a_pass(self):
        """Go prints `--- PASS:` for the parent, and for a skipped grandchild's parent too."""
        self.repo.write("calc/calc_test.go", "package calc\n\nimport \"testing\"\n\n"
                        "func TestGroup(t *testing.T) {\n"
                        "\tt.Run(\"a\", func(t *testing.T) { t.Skip(\"no env\") })\n"
                        "\tt.Run(\"g\", func(t *testing.T) { t.Run(\"b\", func(t *testing.T) { t.Skip(\"no env\") }) })\n"
                        "}\n")
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertIn("--- PASS: TestGroup ", proc.stdout, "precondition: go reports the parent as passed")
        self.assertEqual("fail", rec["status"], rec["reason"])
        self.assertIn("TestGroup passed, but every subtest was skipped", rec["reason"])

    def test_a_subtest_with_a_slash_in_its_name_is_not_a_child(self):
        self.repo.write("calc/calc_test.go", "package calc\n\nimport \"testing\"\n\n"
                        "func TestGroup(t *testing.T) {\n"
                        "\tt.Run(\"a\", func(t *testing.T) {})\n"
                        "\tt.Run(\"a/b\", func(t *testing.T) { t.Skip(\"no env\") })\n"
                        "}\n")
        _, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual("pass", rec["status"], rec["reason"])
        self.assertEqual(["TestGroup/a"], rec["evidence"]["passed"])

    def test_one_passing_subtest_among_skipped_ones_is_a_pass(self):
        self.repo.write("calc/calc_test.go", "package calc\n\nimport \"testing\"\n\n"
                        "func TestGroup(t *testing.T) {\n"
                        "\tt.Run(\"a\", func(t *testing.T) { t.Skip(\"no env\") })\n"
                        "\tt.Run(\"b\", func(t *testing.T) { t.Parallel() })\n"
                        "}\n")
        _, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual("pass", rec["status"], rec["reason"])
        self.assertEqual(["TestGroup/b"], rec["evidence"]["passed"])

    def test_without_v_a_pass_cannot_be_told_from_an_all_skip(self):
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "./calc")
        self.assertEqual("fail", rec["status"])
        self.assertIn("-v", rec["reason"])

    def test_no_test_selected_is_not_a_pass(self):
        proc, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "-run", "^$", "./calc")
        self.assertEqual("fail", rec["status"])

    def test_cached_result_is_not_a_run(self):
        self.check("unit-test:./calc", "go-test", "go", "test", "-v", "./calc")
        _, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-v", "./calc")
        self.assertEqual("fail", rec["status"])
        self.assertIn("cached", rec["reason"])

    def test_record_keeps_the_output_and_its_hash(self):
        _, rec = self.check("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        out = self.repo.run_dir / rec["output_file"]
        self.assertTrue(out.is_file())
        import hashlib
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(), rec["output_sha256"])
        self.assertEqual(rec["fingerprint"], rec["fingerprint_after"])

    def test_a_command_that_rewrites_go_sources_fails(self):
        script = self.repo.write("touch_go.sh", "printf '\\n// generated\\n' >> calc/calc.go\n")
        _, rec = self.check("unit-test:./calc", "cmd", "bash", str(script))
        self.assertEqual("fail", rec["status"])
        self.assertIn("changed Go sources", rec["reason"])


@unittest.skipUnless(T.GO, "requires the go toolchain")
class FuzzKindTests(RunCheckCase):
    """Exit 0 and `--- PASS:` do not show that an input was fuzzed; only an `execs:` line does."""

    def setUp(self) -> None:
        super().setUp()
        self.repo.write("calc/fuzz_test.go", "package calc\n\nimport \"testing\"\n\n"
                        "func FuzzClamp(f *testing.F) {\n\tf.Add(1)\n"
                        "\tf.Fuzz(func(t *testing.T, v int) { Clamp(v, 0, 3) })\n}\n")

    def fuzz(self, *args: str):
        proc, rec = self.check("fuzz:./calc", "fuzz", "go", "test", "-v", *args, "./calc")
        self.assertEqual(0, rec["exit_code"], proc.stdout)
        return rec

    def test_a_fuzz_run_passes_and_says_how_many_inputs_ran(self):
        rec = self.fuzz("-run=^$", "-fuzz=^FuzzClamp$", "-fuzztime=200x")
        self.assertEqual("pass", rec["status"], rec["reason"])
        self.assertRegex(rec["reason"], r"^[1-9]\d* fuzz executions beyond the [1-9]\d* corpus inputs")

    def test_a_run_that_stops_after_the_corpus_is_not_a_pass(self):
        rec = self.fuzz("-run=^$", "-fuzz=^FuzzClamp$", "-fuzztime=1x")   # one seed, one execution
        self.assertEqual("fail", rec["status"], rec["reason"])

    def test_a_pattern_that_matches_no_fuzz_test_is_not_a_pass(self):
        rec = self.fuzz("-fuzz=^FuzzOther$", "-fuzztime=200x")   # no -run: the unit tests do pass
        self.assertGreater(rec["evidence"]["pass_lines"], 0, "precondition: something passed")
        self.assertEqual("fail", rec["status"])
        self.assertIn("nothing was fuzzed", rec["reason"])

    def test_the_seed_corpus_alone_is_not_a_pass(self):
        rec = self.fuzz("-count=1", "-run=^FuzzClamp$")
        self.assertGreater(rec["evidence"]["pass_lines"], 0, "precondition: the seeds passed")
        self.assertEqual("fail", rec["status"])


class JudgeTests(unittest.TestCase):
    """run_check.judge on output captured from Go 1.26.1, for hosts without a go toolchain."""

    def judge(self, kind: str, out: str) -> list:
        return json.loads(T.pyeval(f"import json, run_check\nprint(json.dumps(run_check.judge({kind!r}, [], 0, {out!r})))"))

    def test_a_result_line_with_subtests_of_its_own_is_not_counted(self):
        skipped = ("=== RUN   TestA\n=== RUN   TestA/g\n=== RUN   TestA/g/x\n--- PASS: TestA (0.00s)\n"
                   "    --- PASS: TestA/g (0.00s)\n        --- SKIP: TestA/g/x (0.00s)\nPASS\nok  \tp\t0.1s\n")
        status, reason, _ = self.judge("go-test", skipped)
        self.assertEqual("fail", status)
        self.assertNotIn("no test passed", reason, "TestA itself did pass")
        self.assertRegex(reason, "TestA passed, but every subtest was skipped.*move .* into a subtest")
        self.assertIn("no test passed", self.judge("go-test", "=== RUN   TestB\n--- SKIP: TestB (0.00s)\nok  \tp\t0.1s\n")[1])
        # TestA2 is another test, not a subtest of TestA; so is the TestA of the next package.
        for more in ("=== RUN   TestA2\n--- PASS: TestA2 (0.00s)\nPASS\nok  \tq\t0.1s\n",
                     "=== RUN   TestA\n--- PASS: TestA (0.00s)\nPASS\nok  \tq\t0.1s\n"):
            status, reason, _ = self.judge("go-test", skipped + more)
            self.assertEqual(("pass", "1 test(s) passed, 1 skipped"), (status, reason))

    def test_siblings_named_a_and_a_slash_b_are_told_apart_by_indentation(self):
        out = ("=== RUN   TestA\n--- PASS: TestA (0.00s)\n    --- PASS: TestA/a (0.00s)\n"
               "    --- SKIP: TestA/a/b (0.00s)\nPASS\nok  \tp\t0.1s\n")
        status, _, ev = self.judge("go-test", out)
        self.assertEqual(("pass", ["TestA/a"]), (status, ev["passed"]))

    def test_fuzz_needs_more_executions_than_the_corpus_holds(self):
        run = "=== RUN   FuzzX\n{}--- PASS: FuzzX (0.01s)\nPASS\nok  \tp\t0.2s\n"
        baseline = "fuzz: elapsed: 0s, gathering baseline coverage: 2/2 completed, now fuzzing with 10 workers\n"
        execs = "fuzz: elapsed: 3s, execs: {} (113280/sec), new interesting: 0 (total: 2)\n"
        self.assertEqual("pass", self.judge("fuzz", run.format(baseline + execs.format(339902)))[0])
        self.assertEqual("fail", self.judge("fuzz", run.format(baseline))[0])
        status, reason, _ = self.judge("fuzz", run.format(baseline + execs.format(2)))
        self.assertEqual("fail", status, "the two seeds are counted in execs")
        self.assertIn("-fuzztime", reason)
        self.assertEqual("pass", self.judge("fuzz", run.format(baseline + execs.format(3)))[0])
        self.assertEqual("fail", self.judge("fuzz", run.format(execs.format(3)))[0], "how many are seeds is unknown")
        # What Go prints instead when the test binary has no coverage instrumentation.
        seeds = "fuzz: elapsed: 0s, testing seed corpus: 2/2 completed, now fuzzing with 10 workers\n"
        for count, expected in ((2, "fail"), (3, "pass")):
            out = run.format(seeds + f"fuzz: elapsed: 3s, execs: {count} (113280/sec)\n")
            self.assertEqual(expected, self.judge("fuzz", out)[0])


@unittest.skipUnless(T.GO, "requires the go toolchain")
class KillKindTests(RunCheckCase):
    def test_mutant_caught_through_overlay_passes_with_the_failure_quoted(self):
        ov = self.overlay(T.clamp(upper=False))
        proc, rec = self.check("kill:./calc:upper", "kill", "go", "test", "-count=1", f"-overlay={ov}",
                               "-run", "TestClampUpper", "-v", "./calc")
        self.assertEqual(0, proc.returncode, proc.stdout)
        self.assertEqual("pass", rec["status"])
        self.assertIn("TestClampUpper", rec["reason"])
        self.assertTrue(any("--- FAIL: TestClampUpper" in l for l in rec["evidence"]["first_failure"]))

    def test_mutant_not_caught_fails(self):
        ov = self.overlay(T.clamp(upper=True).replace("// Clamp", "// clamp"))  # a no-op mutant
        _, rec = self.check("kill:./calc:noop", "kill", "go", "test", "-count=1", f"-overlay={ov}", "-v", "./calc")
        self.assertEqual("fail", rec["status"])
        self.assertIn("PASSED on the mutant", rec["reason"])

    def test_overlay_key_that_go_ignores_reads_as_not_caught(self):
        mdir = self.repo.root.parent / (self.repo.root.name + "-wrongkey")
        mdir.mkdir()
        self.addCleanup(lambda: __import__("shutil").rmtree(mdir, ignore_errors=True))
        (mdir / "calc.go").write_text(T.clamp(upper=False))
        (mdir / "ov.json").write_text(json.dumps({"Replace": {"/no/such/dir/calc.go": str(mdir / "calc.go")}}))
        _, rec = self.check("kill:./calc:wrongkey", "kill", "go", "test", "-count=1",
                            f"-overlay={mdir / 'ov.json'}", "-v", "./calc")
        self.assertEqual("fail", rec["status"], "an ignored overlay must never be credited as a kill")

    def test_kill_without_overlay_is_refused(self):
        self.repo.write("calc/calc.go", T.clamp(upper=False))   # edited the file under test instead
        _, rec = self.check("kill:./calc:edit", "kill", "go", "test", "-count=1", "-v", "./calc")
        self.assertEqual("fail", rec["status"])
        self.assertIn("-overlay", rec["reason"])

    def test_mutant_that_does_not_compile_is_not_a_kill(self):
        ov = self.overlay("package calc\n\nfunc Clamp(v, lo, hi int) int { return \"x\" }\n")
        _, rec = self.check("kill:./calc:broken", "kill", "go", "test", "-count=1", f"-overlay={ov}", "-v", "./calc")
        self.assertEqual("fail", rec["status"])
        self.assertIn("does not compile", rec["reason"])


class CmdAndModeTests(RunCheckCase):
    def test_cmd_passes_on_exit_zero_and_says_the_evidence_is_weak(self):
        _, rec = self.check("vet", "cmd", "true")
        self.assertEqual("pass", rec["status"])
        self.assertEqual("exit-code-only", rec["evidence"]["strength"])

    def test_cmd_fails_on_non_zero(self):
        proc, rec = self.check("vet", "cmd", "false")
        self.assertEqual(1, proc.returncode)
        self.assertEqual("fail", rec["status"])

    def test_missing_command_is_recorded_as_a_failure(self):
        _, rec = self.check("vet", "cmd", "no-such-command-gvl")
        self.assertEqual("fail", rec["status"])
        self.assertEqual(127, rec["exit_code"])

    def test_timeout_is_a_failure(self):
        proc = self.repo.run_check("--id", "vet", "--kind", "cmd", "--timeout", "1", "--", "sleep", "5")
        self.assertEqual(1, proc.returncode)
        self.assertEqual(124, self.repo.records()[-1]["exit_code"])

    def test_advisory_needs_a_note(self):
        self.repo.review()
        self.assertEqual(2, self.repo.run_check("--id", "go-review", "--advisory", "  ").returncode)
        self.assertEqual(0, self.repo.run_check("--id", "go-review", "--advisory", "0 High, 1 Low").returncode)
        self.assertEqual("advisory", self.repo.records()[-1]["status"])

    def test_review_note_is_refused_until_both_reviewer_agents_were_dispatched(self):
        proc = self.repo.run_check("--id", "go-review", "--advisory", "self-review only")
        self.assertEqual(2, proc.returncode)
        self.assertIn("go-logic-reviewer, go-quality-reviewer", proc.stderr)
        self.repo.dispatch("go-quality-reviewer")
        proc = self.repo.run_check("--id", "go-review", "--advisory", "self-review only")
        self.assertEqual(2, proc.returncode)
        self.assertIn("go-logic-reviewer", proc.stderr)
        self.assertNotIn("go-quality-reviewer", proc.stderr)
        self.repo.dispatch("go-logic-reviewer")
        self.assertEqual(0, self.repo.run_check("--id", "go-review", "--advisory", "0 High").returncode)
        self.assertEqual([], [r for r in self.repo.records() if r["status"] != "advisory"])

    def test_security_review_note_needs_the_skill_to_have_run(self):
        self.repo.dispatch("security-review")  # an agent of that name is not the skill
        self.assertEqual(2, self.repo.run_check("--id", "security-review", "--advisory", "0 findings").returncode)
        self.repo.dispatch("security-review", tool="Skill")
        self.assertEqual(0, self.repo.run_check("--id", "security-review", "--advisory", "0 findings").returncode)

    def test_a_note_under_any_other_id_is_not_gated(self):
        self.assertEqual(0, self.repo.run_check("--id", "design-notes", "--advisory", "naming discussed").returncode)

    def test_waiver_needs_a_real_reason(self):
        self.assertEqual(2, self.repo.run_check("--id", "kill:./calc", "--waive", "n/a").returncode)
        ok = self.repo.run_check("--id", "kill:./calc", "--waive", "rename only; no behaviour changed")
        self.assertEqual(0, ok.returncode, ok.stderr)
        self.assertEqual("waived", self.repo.records()[-1]["status"])

    def test_required_check_cannot_be_waived(self):
        proc = self.repo.run_check("--id", "unit-test:./calc", "--waive", "tests are slow on this machine")
        self.assertEqual(2, proc.returncode)
        self.assertIn("required", proc.stderr)
        self.assertEqual([], self.repo.records(), "a refused waiver must leave no record")

    def test_exactly_one_mode(self):
        for args in (["--kind", "cmd", "--waive", "some long enough reason"],
                     ["--kind", "cmd"],                               # no command
                     ["--advisory", "note", "--", "true"],            # command without --kind
                     []):
            with self.subTest(args=args):
                self.assertEqual(2, self.repo.run_check("--id", "x", *args).returncode)

    def test_no_route_run_means_no_record(self):
        other = T.Repo()
        self.addCleanup(other.cleanup)
        other.commit("base")
        proc = other.run_check("--id", "vet", "--kind", "cmd", "--", "true")
        self.assertEqual(2, proc.returncode)
        self.assertIn("route.py", proc.stderr)


if __name__ == "__main__":
    unittest.main()
