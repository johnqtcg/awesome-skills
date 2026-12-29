"""Behavioral tests for the SKILL.md harness templates and the commands the skill documents.

The four fuzz templates are this skill's most-copied artifacts, yet nothing
verified they were valid Go — a broken brace or parameter type would ship
green. These tests extract every ``func Fuzz`` block from SKILL.md, pair it
with a minimal stub package, and run ``go vet`` on the result.

They also mechanize the scorecard's regex-decidable Critical items against
the templates themselves (eating our own dogfood):
  C2 — every f.Fuzz body asserts a property (t.Fatal*/t.Error*)
  C3 — every []byte/string harness bounds input size
Mechanizing C3 immediately caught Templates B and C shipping without size
guards — the fix that introduced these tests also fixed the templates.

``DocumentedFuzzRunTests`` runs what the references say about ``go test -fuzz``: the cases that
pass without fuzzing, and the CI and Make recipes that must not.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
TUNING_REF = SKILL_DIR / "references" / "advanced-tuning.md"
CI_REF = SKILL_DIR / "references" / "ci-strategy.md"

_spec = importlib.util.spec_from_file_location(
    "fuzzing_test_skiprate", Path(__file__).with_name("fuzz_skiprate.py"))
skiprate = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = skiprate
_spec.loader.exec_module(skiprate)

STUBS = '''package tpl

import (
	"encoding/json"
	"errors"
)

func ParseXxx(d []byte) (int, error) { return len(d), nil }
func isValid(int) bool               { return true }

type Obj struct {
	A string
	B int32
}

func Encode(o Obj) ([]byte, error)   { return json.Marshal(o) }
func Decode(b []byte) (Obj, error)   { var o Obj; err := json.Unmarshal(b, &o); return o, err }
func ImplNew(s, sep string) []string { return []string{s, sep} }
func ImplRef(s, sep string) []string { return []string{s, sep} }
func equal(a, b []string) bool       { return len(a) == len(b) }

type Request struct{ Method, Path, Body string }
type Response struct{ StatusCode int }

func ProcessRequest(Request) (Response, error) { return Response{StatusCode: 200}, nil }

type Limit struct {
	Max   int64
	Burst *int64
}

type Order struct {
	ID    string
	Tags  []string
	Lines map[string]int64
	Limit Limit
}

func ValidateOrder(o Order) error {
	if o.Limit.Burst != nil && *o.Limit.Burst > o.Limit.Max {
		return errors.New("burst above max")
	}
	return nil
}
'''

# The old Template D, verbatim: decode the fuzz bytes, skip on error. Kept as the
# counter-example the skip-rate measurement must flag (it skipped ~99% of its inputs).
DECODE_AND_SKIP = '''func FuzzDecodeAndSkip(f *testing.F) {
	seed1, _ := json.Marshal(Request{Method: "GET", Path: "/api/v1/users", Body: ""})
	seed2, _ := json.Marshal(Request{Method: "POST", Path: "/api/v1/users", Body: `{"name":"x"}`})
	seed3, _ := json.Marshal(Request{Method: "", Path: "", Body: ""})
	f.Add(seed1)
	f.Add(seed2)
	f.Add(seed3)

	f.Fuzz(func(t *testing.T, data []byte) {
		if len(data) > 4096 {
			t.Skip()
		}
		var req Request
		if err := json.Unmarshal(data, &req); err != nil {
			t.Skip()
		}
		resp, err := ProcessRequest(req)
		if err != nil {
			return
		}
		if resp.StatusCode < 100 || resp.StatusCode > 599 {
			t.Fatalf("invalid status code: %d", resp.StatusCode)
		}
	})
}
'''


# go writes `$GOCACHE/fuzz` only when a generated input reaches new code. The template stubs have
# no branches, so with them that is luck. Here the only seed misses a branch that practically
# every generated input takes.
GROWS_COVERAGE = '''var grown int

func FuzzGrowsCoverage(f *testing.F) {
	f.Add([]byte{})
	f.Fuzz(func(t *testing.T, data []byte) {
		if len(data) > 0 {
			grown++
		}
	})
}
'''


def fuzz_templates() -> list[str]:
    """Every harness the skill ships for copying: the SKILL.md templates, plus the
    composed-struct example in advanced-tuning.md §Structured Input."""
    text = SKILL_MD.read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"```go\n(.*?)```", text, re.DOTALL) if "func Fuzz" in b]
    tuning = TUNING_REF.read_text(encoding="utf-8")
    structured = tuning.split("## Structured Input", 1)[1].split("\n## ", 1)[0]
    blocks += [b for b in re.findall(r"```go\n(.*?)```", structured, re.DOTALL)
               if "func Fuzz" in b]
    return blocks


def harness_file_source(harnesses: str) -> str:
    """Wrap harness code in a test file importing exactly the packages it uses (an unused
    import is a compile error, so a fixed list breaks whenever a template changes)."""
    pkgs = ["testing"] + [pkg for token, pkg in (("json.", "encoding/json"),
                                                  ("strings.", "strings"),
                                                  ("utf8.", "unicode/utf8"))
                          if token in harnesses]
    return ("package tpl\n\nimport (\n" + "".join(f'\t"{p}"\n' for p in pkgs) + ")\n\n"
            + harnesses)


class TemplateMechanicalScorecardTests(unittest.TestCase):
    def test_at_least_four_templates(self) -> None:
        self.assertGreaterEqual(len(fuzz_templates()), 4)

    def test_c2_every_template_asserts_a_property(self) -> None:
        for tpl in fuzz_templates():
            name = re.search(r"func (Fuzz\w+)", tpl).group(1)
            self.assertRegex(tpl, r"t\.(Fatal|Error)",
                             f"{name}: scorecard C2 — f.Fuzz body must assert a property")

    def test_c3_every_byte_or_string_harness_bounds_size(self) -> None:
        for tpl in fuzz_templates():
            name = re.search(r"func (Fuzz\w+)", tpl).group(1)
            sig = re.search(r"f\.Fuzz\(func\(t \*testing\.T,([^)]*)\)", tpl)
            self.assertIsNotNone(sig, f"{name}: no f.Fuzz callback found")
            if "[]byte" in sig.group(1) or "string" in sig.group(1):
                self.assertIn("len(", tpl,
                              f"{name}: scorecard C3 — []byte/string harness must bound input size")

    def test_corruption_word_absent(self) -> None:
        docs = [SKILL_MD, *sorted((SKILL_DIR / "references").glob("*.md"))]
        for path in docs:
            self.assertNotIn("outputexample", path.read_text(encoding="utf-8"),
                             f"{path.name}: global-replace artifact present")


def _go_env(root: str) -> dict:
    """Hermetic go env: an inherited GOROOT from another toolchain breaks every compile,
    and the default GOCACHE is not writable under sandboxed runs."""
    import os
    env = dict(os.environ)
    env.pop("GOROOT", None)
    env["GOTOOLCHAIN"] = "local"
    env["GOFLAGS"] = "-count=1"
    env["GOCACHE"] = str(Path(root) / ".gocache")
    env["GOMODCACHE"] = str(Path(root) / ".gomod")
    env["GOPATH"] = str(Path(root) / ".gopath")
    return env


class _GoModuleCase(unittest.TestCase):
    """Runs a command in a throwaway module. A machine that cannot run it is a skip."""

    def _exec(self, mod: Path, *argv: str, timeout: int = 180,
              extra_env: dict | None = None) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                argv, cwd=mod, env={**_go_env(str(mod)), **(extra_env or {})},
                capture_output=True, text=True, timeout=timeout,
                # go echoes the failing input verbatim, so output is not always valid
                # UTF-8 (a raw 0xff seed crashes strict decoding).
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            self.skipTest(f"{' '.join(argv)} exceeded {timeout}s here")
        except OSError as exc:
            self.skipTest(f"cannot exec {argv[0]}: {exc}")

    def _run(self, mod: Path, *args: str, **kwargs) -> subprocess.CompletedProcess:
        return self._exec(mod, "go", *args, **kwargs)


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class TemplateCompileTests(_GoModuleCase):
    """`go vet` proves the templates parse and type-check. It does NOT run them, and that
    gap shipped a Template B seed containing invalid UTF-8: encoding/json rewrites it to
    U+FFFD, so the round-trip assertion failed on the CORRECT stub implementation. A
    template that fails out of the box is worse than no template, so seed replay is now
    part of the contract."""

    def _module(self, tmp: str, harnesses: str = "", instrumented: bool = False) -> Path:
        mod = Path(tmp)
        (mod / "go.mod").write_text("module tpl\n\ngo 1.18\n", encoding="utf-8")
        (mod / "stubs.go").write_text(STUBS, encoding="utf-8")
        src = harnesses or "\n".join(fuzz_templates())
        if instrumented:
            src = skiprate.instrument(src)
            (mod / "skiprate_test.go").write_text(skiprate.helper_source("tpl"),
                                                  encoding="utf-8")
        (mod / "templates_test.go").write_text(harness_file_source(src), encoding="utf-8")
        return mod

    def _finding(self, mod: Path, target: str, fuzztime: str) -> str:
        """What a fuzz run of `target` reported, or "" if it fuzzed and stayed clean.

        The exit status does not say which. go exits 0 when it fuzzed nothing, and it prints
        `--- FAIL` for a saturated machine too ("context deadline exceeded"), with no failing
        input."""
        proc = self._run(mod, "test", "-run=^$", f"-fuzz=^{target}$", f"-fuzztime={fuzztime}", ".")
        out = f"{proc.stdout}\n{proc.stderr}"
        if proc.returncode == 0:
            if skiprate.fuzzed_inputs(out) > 0:
                return ""
            if "fuzz: elapsed:" in out:
                self.skipTest(f"{target} generated no input within {fuzztime} here")
            self.fail(f"{target} was never fuzzed, although go exited 0:\n{out[-800:]}")
        if "Failing input written to" in out or re.search(r"^\s*\S+_test\.go:\d+: ", out, re.M):
            return out[-800:]
        self.skipTest(f"environment failure while fuzzing {target}: {out.strip()[-300:]}")

    def test_all_templates_compile_with_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            proc = self._run(mod, "vet", "./...")
            self.assertEqual(0, proc.returncode,
                             f"templates do not compile:\n{proc.stderr}")

    def test_all_template_seeds_pass_on_correct_implementation(self) -> None:
        """Every f.Add seed must pass against a correct implementation. A seed that fails
        here is a false positive that would greet any user who copied the template."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            proc = self._run(mod, "test", "-run=^Fuzz", "./...")
            self.assertEqual(
                0, proc.returncode,
                "template seeds FAIL on the correct stub implementation — a copied "
                f"template would fail immediately:\n{proc.stdout}\n{proc.stderr}",
            )

    def test_templates_stay_clean_under_short_fuzz(self) -> None:
        """Seeds passing is only half the contract: the FUZZER invents inputs too.

        Template B shipped an oracle that asserted raw equality across the whole mutated
        domain. Its seeds replayed fine, and a 1s fuzz run against the correct stub codec
        (encoding/json) failed immediately on invalid UTF-8, which Marshal rewrites to
        U+FFFD. Seed replay cannot see that; only fuzzing the correct implementation can."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            for target in self._template_targets():
                with self.subTest(target=target):
                    self.assertEqual(
                        "", self._finding(mod, target, "5s"),
                        f"{target} FAILS under a 5s fuzz run against the correct stub "
                        f"implementation — a copied template would report a bug that is not there")

    def test_short_fuzz_check_would_catch_a_missing_domain_guard(self) -> None:
        """Anti-vacuity: prove the fuzz-clean check above can fail, by deleting the domain
        guard from the round-trip template — exactly the pre-fix shape."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            path = mod / "templates_test.go"
            src = path.read_text(encoding="utf-8")
            guard = "if !utf8.ValidString(a) {\n\t\t\tt.Skip()\n\t\t}"
            self.assertIn(guard, src, "round-trip template no longer carries a domain guard")
            # keep the import used so the file still compiles
            path.write_text(src.replace(guard, "_ = utf8.ValidString", 1), encoding="utf-8")
            self.assertIn(
                "Failing input written to", self._finding(mod, "FuzzRoundTripXxx", "10s"),
                "removing the domain guard did NOT make the round-trip template fail on the "
                "correct implementation — the fuzz-clean check is vacuous")

    def _template_targets(self) -> list[str]:
        return re.findall(r"func (Fuzz\w+)\(", "\n".join(fuzz_templates()))

    def test_seed_replay_would_catch_a_broken_implementation(self) -> None:
        """Anti-vacuity for the replay check: break the stub codec and require a red run.

        (The older form of this test injected an invalid-UTF-8 seed. Template B now carries
        a domain guard, so such a seed is SKIPPED rather than failed — which is the point of
        the guard. Dead seeds are covered by the next test instead.)"""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            stubs = mod / "stubs.go"
            src = stubs.read_text(encoding="utf-8")
            broken = src.replace(
                "func Decode(b []byte) (Obj, error)   { var o Obj; err := json.Unmarshal(b, &o); return o, err }",
                "func Decode(b []byte) (Obj, error)   { var o Obj; err := json.Unmarshal(b, &o); o.B = 0; return o, err }",
                1,
            )
            self.assertNotEqual(src, broken, "failed to break the stub decoder")
            stubs.write_text(broken, encoding="utf-8")
            proc = self._run(mod, "test", "-run=^Fuzz", "./...")
            self.assertNotEqual(
                0, proc.returncode,
                "seed replay passed against a decoder that drops a field — the check is vacuous")

    def test_no_template_seed_is_dead(self) -> None:
        """A seed the harness skips exercises nothing, yet still counts toward S1.

        Skips are invisible without `-v` (the package still prints `ok`), so this is the
        only place the shipped seeds are checked for actually running."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            proc = self._run(mod, "test", "-run=^Fuzz", "-v", "./...")
            self.assertEqual(0, proc.returncode, f"seed replay failed:\n{proc.stdout[-800:]}")
            skipped = re.findall(r"--- SKIP: (Fuzz\w+/seed#\d+)", proc.stdout)
            self.assertEqual([], skipped,
                             f"template seeds are skipped by their own guards (dead seeds): {skipped}")

    def test_dead_seed_detection_is_not_vacuous(self) -> None:
        """Prove the dead-seed check can fail: a guard-skipped seed must show up as SKIP."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp)
            path = mod / "templates_test.go"
            src = path.read_text(encoding="utf-8")
            poisoned = src.replace(
                'f.Add("seed", int32(1))',
                'f.Add("seed", int32(1))\n\tf.Add("dead\\xff", int32(7))',
                1,
            )
            self.assertNotEqual(src, poisoned, "failed to inject the dead seed")
            path.write_text(poisoned, encoding="utf-8")
            proc = self._run(mod, "test", "-run=^Fuzz", "-v", "./...")
            self.assertEqual(0, proc.returncode,
                             "the domain guard should SKIP an invalid-UTF-8 seed, not fail it")
            self.assertTrue(re.search(r"--- SKIP: Fuzz\w+/seed#\d+", proc.stdout),
                            "a guard-skipped seed produced no SKIP line — the dead-seed check "
                            "cannot detect one")

    # --- Scorecard S3, measured rather than estimated ---

    MIN_INPUTS = 1000  # fewer than this and a rate says nothing

    def _skip_rate(self, mod: Path, target: str, out: Path, fuzztime: str = "5s"):
        out.mkdir()
        proc = self._run(mod, "test", "-run=^$", f"-fuzz=^{target}$", f"-fuzztime={fuzztime}",
                         ".", extra_env={"SKIPRATE_DIR": str(out)})
        if proc.returncode != 0:
            self.skipTest(f"fuzzing {target} failed here: {(proc.stdout + proc.stderr)[-300:]}")
        runs, skips = skiprate.read_totals(out)
        if runs < self.MIN_INPUTS:
            self.skipTest(f"{target} ran only {runs} inputs here; too few for a rate")
        return skips / runs, runs

    def test_every_shipped_harness_keeps_its_skip_rate_under_s3(self) -> None:
        """S3 demands a skip rate under 50%, and the old Template D failed its own bar:
        it decoded the fuzz bytes as JSON and skipped on error, losing ~99% of its inputs.
        Nothing noticed, because go reports executions, never skips. Every harness the
        skill ships is now measured with the documented instrumentation."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp, instrumented=True)
            for target in self._template_targets():
                with self.subTest(target=target):
                    rate, runs = self._skip_rate(mod, target, Path(tmp) / f"out-{target}")
                    self.assertLess(
                        rate, skiprate.S3_MAX_SKIP_RATE,
                        f"{target} skips {rate:.1%} of {runs} inputs — the shipped harness "
                        f"fails scorecard S3 (<50%)")

    def test_documented_measurement_flags_a_decode_and_skip_harness(self) -> None:
        """Anti-vacuity for the test above, and the doc's command run as printed: the bash
        block in §Skip Rate Monitoring, aimed at the old Template D, must report the
        ≈99% the reference states."""
        if not shutil.which("bash"):
            self.skipTest("bash not available")
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp, harnesses=DECODE_AND_SKIP, instrumented=True)
            cmd = skiprate.measure_command("FuzzDecodeAndSkip", "5s")
            # mktemp's directory lands inside the temp tree, but not at the module root: go
            # ignores a go.mod that sits in the system temp root.
            scratch = Path(tmp) / "scratch"
            scratch.mkdir()
            env = {**_go_env(str(mod)), "TMPDIR": str(scratch)}
            try:
                proc = subprocess.run(["bash", "-c", cmd], cwd=mod, env=env,
                                      capture_output=True, text=True, timeout=180)
            except subprocess.TimeoutExpired:
                self.skipTest("the documented command exceeded 180s here")
            reported = skiprate.parse_reported_rate(proc.stdout)
            out = f"{proc.stdout}\n{proc.stderr}"
            if reported is None and proc.returncode != 0 and "Failing input written to" not in out:
                # The `&&` chain stops when `go test` fails. This harness cannot find a real
                # bug (the stub always answers 200), so a failure here is the machine, e.g.
                # "context deadline exceeded" under load — the suite's rule is to skip that.
                self.skipTest(f"go test failed without a finding: {out.strip()[-300:]}")
            self.assertIsNotNone(reported, f"the documented command printed no rate:\n{out}")
            rate, runs = reported
            if runs < self.MIN_INPUTS:
                self.skipTest(f"only {runs} inputs ran here; too few for a rate")
            self.assertGreater(
                rate, 0.9,
                f"decode-and-skip measured {rate:.1%} — advanced-tuning.md states ≈99%; "
                f"either the instrumentation stopped counting skips or the claim is wrong")

    def test_read_only_fuzz_cache_is_an_environment_failure_not_a_finding(self) -> None:
        """SKILL.md §Execution Integrity Gate: a read-only `$GOCACHE/fuzz` (the default under
        an agent sandbox) makes the run FAIL with no `Failing input written to` line, and a
        writable cache is the remedy. Both halves are executed here, and only the directory's
        mode differs between them.

        The run must find a new input to save (see GROWS_COVERAGE), or it never touches the cache
        and passes. The first saved input ends it, so the time budget is only an upper bound."""
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._module(tmp, harnesses=GROWS_COVERAGE)
            saved = Path(tmp) / "cache" / "fuzz"
            saved.mkdir(parents=True)

            def fuzz(budget: str) -> tuple[int, str]:
                proc = self._run(mod, "test", "-run=^$", "-fuzz=^FuzzGrowsCoverage$",
                                 f"-fuzztime={budget}", ".",
                                 extra_env={"GOCACHE": str(saved.parent)})
                return proc.returncode, proc.stdout + proc.stderr

            saved.chmod(0o555)
            try:
                status, out = fuzz("60s")
            finally:
                saved.chmod(0o755)
            self.assertNotEqual(0, status, f"fuzzing into a read-only cache succeeded:\n{out}")
            self.assertRegex(out, r"mkdir \S*/fuzz/\S*: (permission denied|operation not permitted)")
            self.assertNotIn("Failing input written to", out)

            status, out = fuzz("1000x")
            self.assertEqual(0, status, f"a writable cache did not fix the run:\n{out[-400:]}")
            self.assertGreater(skiprate.fuzzed_inputs(out), 0)
            self.assertTrue([f for f in saved.rglob("*") if f.is_file()],
                            "the run saved no input, so it does not show that the cache is used")


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class DocumentedFuzzRunTests(_GoModuleCase):
    """What the references say about `go test -fuzz` and its exit status, executed."""

    HARNESS = '''package %s

import (
	"testing"
	"time"
)

var pause time.Duration

func %s(f *testing.F) {
	f.Add([]byte("a"))
	f.Add([]byte("b"))
	f.Add([]byte("c"))
	f.Fuzz(func(t *testing.T, data []byte) {
		time.Sleep(pause)
		if len(data) > 1 {
			_ = data // CRASH
		}
	})
}
'''

    def _package(self, mod: Path, path: str, target: str, *edits: tuple) -> None:
        (mod / "go.mod").write_text("module docs\n\ngo 1.18\n", encoding="utf-8")
        directory = mod / path
        directory.mkdir(parents=True, exist_ok=True)
        src = self.HARNESS % (directory.name, target)
        for old, new in edits:
            self.assertIn(old, src)
            src = src.replace(old, new)
        (directory / "code.go").write_text(f"package {directory.name}\n", encoding="utf-8")
        (directory / "fuzz_test.go").write_text(src, encoding="utf-8")

    def test_go_passes_without_fuzzing_in_every_documented_case(self) -> None:
        """advanced-tuning.md §Passed Without Fuzzing, one run per table row. If go starts to
        fail one of these, the row and the checks built on it are out of date."""
        section = TUNING_REF.read_text(encoding="utf-8").split("### Passed Without Fuzzing", 1)[1]
        rows = [ln for ln in section.split("\n### ", 1)[0].splitlines() if ln.startswith("| ")][1:]
        skip = ('f.Add([]byte("a"))', 'f.Skip("not today")\n\tf.Add([]byte("a"))')
        cases = (  # words that the row and go's output share, edits to the harness, go flags
            ("no fuzz tests to fuzz", (), ("-fuzz=^FuzzParsee$",)),
            ("PASS", (skip,), ("-fuzz=^FuzzParse$",)),
            ("[no test files]", (("package", "//go:build fuzz\n\npackage"),), ("-fuzz=^FuzzParse$",)),
            ("[no tests to run]", (), ("-fuzz=",)),
            ("gathering baseline coverage", (("pause time.Duration", "pause = time.Second"),),
             ("-fuzz=^FuzzParse$", "-fuzztime=50ms")),
            ("new interesting: 0 (total: 3)", (), ("-fuzz=^FuzzParse$", "-fuzztime=3x")),
        )
        self.assertEqual(len(rows), len(cases), "a table row without a run, or the reverse")
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            for row, (words, edits, flags) in zip(rows, cases):
                with self.subTest(row=row):
                    self.assertIn(words, row)
                    self._package(mod, "p", "FuzzParse", *edits)
                    proc = self._run(mod, "test", "-run=^$", *flags, "./p")
                    out = proc.stdout + proc.stderr
                    # The row on an expired budget says that go may fail it this way instead.
                    if not ("context deadline exceeded" in out and "context deadline" in row):
                        self.assertEqual(0, proc.returncode, out)
                    self.assertIn(words, out)
                    self.assertEqual(0, skiprate.fuzzed_inputs(out), out)
            self._package(mod, "p", "FuzzParse")
            proc = self._run(mod, "test", "-run=^$", "-fuzz=^FuzzParse$", "-fuzztime=50x", "./p")
            self.assertGreater(skiprate.fuzzed_inputs(proc.stdout), 0,
                               f"the control run did not fuzz:\n{proc.stdout}{proc.stderr}")

    @staticmethod
    def _scripts(first_step: str) -> list[list[str]]:
        """The `run:` scripts of ci-strategy.md from `first_step` up to the crash upload."""
        steps = CI_REF.read_text(encoding="utf-8").split(f"- name: {first_step}\n", 1)[1]
        steps = steps.split("- name: Upload crash corpus\n", 1)[0]
        scripts = re.findall(r"(?m)^ {8}run: (?:\|\n((?: {10}.*\n|\n)+)|(.+)\n)", steps)
        # Without a `shell:` key, GitHub runs a script as `bash -e {0}`.
        return [["bash", "-e", "-c", textwrap.dedent(block or line)] for block, line in scripts]

    def _recipes(self):
        """(name, commands that CI runs in this order until one fails)."""
        yield "PR lane", self._scripts("Quick fuzz (low-cost target)")
        yield "nightly", self._scripts("Deep fuzz")
        if shutil.which("make"):
            yield "make", [["make", "fuzz-nightly"]]

    def test_documented_recipes_fail_when_nothing_was_fuzzed(self) -> None:
        """The recipes trusted the exit status of `go test -fuzz`, so a renamed target left a
        green step that fuzzed nothing. The added `| tee` must not hide a crash either."""
        if not (shutil.which("bash") and shutil.which("awk")):
            self.skipTest("bash or awk not available")
        def short(text: str) -> str:
            return re.sub(r"-fuzztime=\w+", "-fuzztime=200x", text)

        makefile = re.search(r"```make\n(.*?)```", CI_REF.read_text(encoding="utf-8"), re.S).group(1)
        crash = ("_ = data // CRASH", 't.Fatal("boom")')
        renamed = ("FuzzParseConfig(", "FuzzParseSettings(")
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "Makefile").write_text("GO ?= go\n" + short(makefile), encoding="utf-8")
            self._package(mod, "pkg/codec", "FuzzRoundTripEvent")
            for case, edits, expected in (("as written", (), "PASS"),
                                          ("target renamed", (renamed,),
                                           "FuzzParseConfig was not fuzzed"),
                                          ("crash", (crash,), "boom")):
                self._package(mod, "pkg/parser", "FuzzParseConfig", *edits)
                for recipe, commands in self._recipes():
                    with self.subTest(recipe=recipe, case=case):
                        out = ""
                        for argv in commands:
                            proc = self._exec(mod, *map(short, argv))
                            out += proc.stdout + proc.stderr
                            if proc.returncode:
                                break
                        self.assertEqual(case == "as written", proc.returncode == 0, out[-800:])
                        self.assertIn(expected, out)


if __name__ == "__main__":
    unittest.main()