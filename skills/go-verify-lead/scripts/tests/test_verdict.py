"""verdict.py end to end: every way a change can fail to be verified, and every way
a record can be wrong."""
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
GO_TEST = ("go", "test", "-race", "-count=1", "-v")


@unittest.skipUnless(T.GO, "requires the go toolchain")
class VerdictCase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = T.Repo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("calc/calc.go", T.clamp(upper=False))
        self.repo.commit("base")
        self.repo.write("calc/calc.go", T.clamp(upper=True))
        self.repo.write("calc/calc_test.go", T.CLAMP_TEST)
        self.repo.route()

    def run_ok(self, cid: str, kind: str, *cmd: str) -> None:
        proc = self.repo.run_check("--id", cid, "--kind", kind, "--", *cmd)
        self.assertEqual(0, proc.returncode, f"{cid}: {proc.stdout[-500:]} {proc.stderr}")

    def kill(self, cid: str = "kill:./calc:upper") -> None:
        mdir = self.repo.root.parent / (self.repo.root.name + "-mut")
        mdir.mkdir(exist_ok=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(mdir, ignore_errors=True))
        (mdir / "calc.go").write_text(T.clamp(upper=False))
        (mdir / "ov.json").write_text(json.dumps({"Replace": {str(self.repo.root / "calc/calc.go"): str(mdir / "calc.go")}}))
        self.run_ok(cid, "kill", "go", "test", "-count=1", f"-overlay={mdir / 'ov.json'}", "-run", "TestClampUpper", "-v", "./calc")

    def verify_everything(self) -> None:
        self.run_ok("baseline", "go-test", *GO_TEST, "./...")
        self.run_ok("vet", "cmd", "go", "vet", "./...")
        self.run_ok("unit-test:./calc", "go-test", *GO_TEST, "./calc")
        self.kill()
        self.repo.review()
        self.assertEqual(0, self.repo.run_check("--id", "go-review", "--advisory", "0 High; 1 Low (naming)").returncode)

    def status(self, verdict: dict, cid: str) -> str:
        return {c["id"]: c["status"] for c in verdict["checks"]}[cid]


class OutcomeTests(VerdictCase):
    def test_everything_verified_passes(self):
        self.verify_everything()
        rc, v = self.repo.verdict()
        self.assertEqual(0, rc, v.get("blocking"))
        self.assertTrue(v["verified"])
        self.assertEqual([], v["blocking"])
        self.assertTrue((self.repo.run_dir / "verdict.json").is_file())

    def test_nothing_run_is_not_verified_and_names_every_missing_check(self):
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual({"baseline", "vet", "unit-test:./calc", "kill:./calc", "go-review"},
                         {c["id"] for c in v["checks"] if c["status"] == "missing"})

    def test_missing_required_check_blocks(self):
        self.verify_everything()
        lines = [l for l in (self.repo.run_dir / "records.jsonl").read_text().splitlines() if '"vet"' not in l]
        (self.repo.run_dir / "records.jsonl").write_text("\n".join(lines) + "\n")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("missing", self.status(v, "vet"))

    def test_expected_check_may_be_waived_with_a_reason(self):
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"].startswith("kill:") else r)
        self.assertEqual(0, self.repo.run_check("--id", "kill:./calc", "--waive",
                                                "pure refactor; behaviour unchanged, existing tests cover it").returncode)
        rc, v = self.repo.verdict()
        self.assertEqual(0, rc, v.get("blocking"))
        self.assertEqual("waived", self.status(v, "kill:./calc"))

    def test_forged_waiver_of_a_required_check_blocks(self):
        """run_check.py refuses this waiver; a hand-written record must not get through either."""
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"] == "vet" else r)
        fp = self.repo.records()[-1]["fingerprint"]
        with open(self.repo.run_dir / "records.jsonl", "a") as f:
            f.write(json.dumps({"id": "vet", "kind": "waiver", "status": "waived", "reason": "x" * 20,
                                "fingerprint": fp}) + "\n")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("waiver-not-allowed", self.status(v, "vet"))

    def test_edit_after_verifying_makes_records_stale(self):
        self.verify_everything()
        self.repo.write("calc/calc.go", T.clamp(upper=True) + "\n// tweak\n")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("stale", self.status(v, "unit-test:./calc"))
        self.assertEqual("advisory-stale", self.status(v, "go-review"),
                         "a stale review is reported, not blocking")

    def test_a_new_package_after_verifying_brings_its_own_checks(self):
        self.verify_everything()
        self.repo.write("geo/geo.go", "package geo\n\nfunc Area(w, h int) int { return w * h }\n")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("missing", self.status(v, "unit-test:./geo"))

    def test_a_failing_extra_check_blocks(self):
        self.verify_everything()
        proc = self.repo.run_check("--id", "lint", "--kind", "cmd", "--", "false")
        self.assertEqual(1, proc.returncode)
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertTrue(any(b.startswith("lint:") for b in v["blocking"]), v["blocking"])

    def test_race_required_by_concurrency_signal(self):
        self.repo.write("calc/calc.go", T.clamp(upper=True) +
                        "\nfunc Async(n int) chan int {\n\tc := make(chan int, 1)\n\tgo func() { c <- n }()\n\treturn c\n}\n")
        self.repo.route()
        self.verify_everything_without_race()
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        c = {c["id"]: c for c in v["checks"]}["unit-test:./calc"]
        self.assertEqual("fail", c["status"])
        self.assertIn("-race", c["reason"])

    def verify_everything_without_race(self) -> None:
        self.run_ok("baseline", "go-test", "go", "test", "-count=1", "-v", "./...")
        self.run_ok("vet", "cmd", "go", "vet", "./...")
        self.run_ok("unit-test:./calc", "go-test", "go", "test", "-count=1", "-v", "./calc")
        self.kill()
        self.repo.review()
        self.repo.run_check("--id", "go-review", "--advisory", "reviewed")

    def test_advisory_note_cannot_stand_in_for_a_test(self):
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"] == "unit-test:./calc" else r)
        self.repo.run_check("--id", "unit-test:./calc", "--advisory", "I ran it by hand, it passed")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("kind-mismatch", self.status(v, "unit-test:./calc"))

    def test_a_unit_test_run_cannot_stand_in_for_a_fuzz_run(self):
        self.repo.write("calc/parse.go", "package calc\n\nfunc ParseLimit(s string) int { return len(s) }\n")
        self.repo.route()
        self.run_ok("fuzz:./calc", "go-test", *GO_TEST, "./calc")
        _, v = self.repo.verdict()
        self.assertEqual("kind-mismatch", self.status(v, "fuzz:./calc"))
        self.repo.write("calc/parse_test.go", "package calc\n\nimport \"testing\"\n\nfunc FuzzParseLimit(f *testing.F) {\n"
                        "\tf.Fuzz(func(t *testing.T, s string) { ParseLimit(s) })\n}\n")
        self.run_ok("fuzz:./calc", "fuzz", "go", "test", "-v", "-run=^$", "-fuzz=^FuzzParseLimit$", "-fuzztime=200x", "./calc")
        _, v = self.repo.verdict()
        self.assertEqual("pass", self.status(v, "fuzz:./calc"))

    def test_a_tagged_test_the_change_breaks_is_not_verified(self):
        self.repo.write("tests/integration/store_test.go", "//go:build integration\n\npackage it\n\nimport (\n\t\"testing\"\n\n"
                        "\t\"fixture/calc\"\n)\n\nfunc TestStore(t *testing.T) { calc.Clamp(1) }\n")
        self.repo.route()
        self.verify_everything()   # vet and every test pass: none of them compiles the file
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual(["unit-test:./tests/integration: missing — no record", "vet:tags=integration: missing — no record"],
                         sorted(v["blocking"]))
        proc = self.repo.run_check("--id", "vet:tags=integration", "--kind", "cmd", "--",
                                   "go", "vet", "-tags=integration", "./...")
        self.assertEqual(1, proc.returncode, proc.stdout)
        self.assertIn("not enough arguments in call to calc.Clamp", proc.stdout)
        for args in (("./...",), ("-tags=integration", "./calc")):   # both pass, and neither reads the file
            self.run_ok("vet:tags=integration", "cmd", "go", "vet", *args)
            _, v = self.repo.verdict()
            self.assertEqual("fail", self.status(v, "vet:tags=integration"), args)

    def test_alternative_tags_do_not_fail_correct_code(self):
        """Both drivers define Open, so the two tags on at once redeclare it."""
        for name, tag, body in (("my", "mysql", "func Open() string { return \"my\" }"),
                                ("pg", "postgres", "func Open() string { return \"pg\" }"),
                                ("q", "mysql || postgres", "func Query() string { return Open() }"),
                                ("none", "!(mysql || postgres)", "func Query() string { return \"\" }")):
            self.repo.write(f"db/{name}.go", f"//go:build {tag}\n\npackage db\n\n{body}\n")
        checks = {k: c for k, c in self.repo.checks().items() if c["rule"] == "vet-tags"}
        self.assertEqual({"vet:tags=mysql", "vet:tags=postgres"}, set(checks))
        for cid, c in checks.items():
            self.run_ok(cid, "cmd", *c["suggested_command"].split())

    def append_record(self, **rec) -> None:
        with open(self.repo.run_dir / "records.jsonl", "a") as f:
            f.write(json.dumps({"schema_version": 1, **rec}) + "\n")

    def test_a_review_note_without_dispatched_agents_blocks(self):
        """run_check.py refuses this note; a hand-written one must not get through either."""
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"] == "go-review" else r)
        (self.repo.run_dir / "dispatches.jsonl").unlink()
        fp = self.repo.records()[-1]["fingerprint"]
        self.append_record(id="go-review", kind="advisory", status="advisory", reason="self-review only", fingerprint=fp)
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("review-not-dispatched", self.status(v, "go-review"))
        self.assertIn("go-logic-reviewer, go-quality-reviewer", {c["id"]: c for c in v["checks"]}["go-review"]["reason"])

    def test_one_of_the_two_reviewers_is_not_enough(self):
        self.verify_everything()
        lines = [l for l in (self.repo.run_dir / "dispatches.jsonl").read_text().splitlines() if "go-logic" not in l]
        (self.repo.run_dir / "dispatches.jsonl").write_text("\n".join(lines) + "\n")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("review-not-dispatched", self.status(v, "go-review"))

    def test_agents_dispatched_on_an_older_tree_do_not_back_a_note_on_this_one(self):
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"] == "go-review" else r)
        old = [dict(d, fingerprint="0" * 64) for d in self.repo.dispatches()]
        (self.repo.run_dir / "dispatches.jsonl").write_text("".join(json.dumps(d) + "\n" for d in old))
        fp = self.repo.records()[-1]["fingerprint"]
        self.append_record(id="go-review", kind="advisory", status="advisory", reason="0 High", fingerprint=fp)
        rc, v = self.repo.verdict()
        self.assertEqual("review-not-dispatched", self.status(v, "go-review"))

    def test_an_undispatched_note_stays_blocking_after_a_later_edit(self):
        """Not advisory-stale: otherwise any edit after a self-written note would launder it."""
        self.verify_everything()
        (self.repo.run_dir / "dispatches.jsonl").unlink()
        self.repo.write("calc/calc.go", T.clamp(upper=True) + "\n// tweak\n")
        rc, v = self.repo.verdict()
        self.assertEqual("review-not-dispatched", self.status(v, "go-review"))

    def test_go_review_cannot_be_waived(self):
        self.verify_everything()
        self.repo.rewrite_records(lambda r: None if r["id"] == "go-review" else r)
        proc = self.repo.run_check("--id", "go-review", "--waive", "small change, reviewed it myself")
        self.assertEqual(2, proc.returncode)
        self.assertIn("required", proc.stderr)

    def test_one_uncaught_mutant_fails_the_package_even_if_another_was_caught(self):
        self.verify_everything()
        mdir = self.repo.root.parent / (self.repo.root.name + "-noop")
        mdir.mkdir()
        self.addCleanup(lambda: __import__("shutil").rmtree(mdir, ignore_errors=True))
        (mdir / "calc.go").write_text(T.clamp(upper=True).replace("// Clamp", "// clamp"))
        (mdir / "ov.json").write_text(json.dumps({"Replace": {str(self.repo.root / "calc/calc.go"): str(mdir / "calc.go")}}))
        self.repo.run_check("--id", "kill:./calc:noop", "--kind", "kill", "--", "go", "test", "-count=1",
                            f"-overlay={mdir / 'ov.json'}", "-v", "./calc")
        rc, v = self.repo.verdict()
        self.assertEqual(1, rc)
        self.assertEqual("fail", self.status(v, "kill:./calc"))

    def test_no_go_change_is_verified_trivially(self):
        other = T.Repo()
        self.addCleanup(other.cleanup)
        other.write("README.md", "a\n")
        other.commit("base")
        other.write("README.md", "b\n")
        other.route()
        rc, v = other.verdict()
        self.assertEqual(0, rc)
        self.assertTrue(v["no_go_changes"])


class IntegrityTests(VerdictCase):
    def test_edited_output_file_cannot_be_judged(self):
        self.verify_everything()
        rec = next(r for r in self.repo.records() if r["id"] == "unit-test:./calc")
        (self.repo.run_dir / rec["output_file"]).write_text("--- PASS: TestEverything\n")
        rc, v = self.repo.verdict()
        self.assertEqual(2, rc)
        self.assertFalse(v["integrity"]["ok"])
        self.assertFalse(v["verified"])

    def test_output_edit_that_judges_the_same_is_still_caught_by_the_hash(self):
        """Re-judging catches an edit that changes the outcome; only the sha256 catches
        one that does not (a note appended to a passing log)."""
        self.verify_everything()
        rec = next(r for r in self.repo.records() if r["id"] == "unit-test:./calc")
        with open(self.repo.run_dir / rec["output_file"], "a") as f:
            f.write("\n# reviewed by hand\n")
        rc, v = self.repo.verdict()
        self.assertEqual(2, rc)
        self.assertTrue(any("sha256" in p for p in v["integrity"]["problems"]), v["integrity"])

    def test_status_edited_to_pass_is_caught_by_re_judging_the_output(self):
        self.repo.write("calc/calc.go", T.clamp(upper=False))          # the test now fails
        self.repo.run_check("--id", "unit-test:./calc", "--kind", "go-test", "--", *GO_TEST, "./calc")
        self.repo.rewrite_records(lambda r: {**r, "status": "pass", "reason": "ok"})
        rc, v = self.repo.verdict()
        self.assertEqual(2, rc)
        self.assertTrue(any("judges 'fail'" in p for p in v["integrity"]["problems"]), v["integrity"])

    def test_malformed_record_line_cannot_be_judged(self):
        self.verify_everything()
        with open(self.repo.run_dir / "records.jsonl", "a") as f:
            f.write("{not json\n")
        rc, v = self.repo.verdict()
        self.assertEqual(2, rc)

    def test_no_route_run_cannot_be_judged(self):
        other = T.Repo()
        self.addCleanup(other.cleanup)
        other.commit("base")
        rc, _ = other.verdict()
        self.assertEqual(2, rc)


if __name__ == "__main__":
    unittest.main()
