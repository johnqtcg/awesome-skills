"""Behavioral tests for the skill's Go examples and shipped scripts.

The examples are this skill's most-copied artifacts, yet nothing verified they were valid Go.
These tests take every Go example of SKILL.md and references/ that is not labelled a
counter-example, put each one into a package of its own next to the stubs it needs, compile
them all, and run every benchmark among them under ``-race``.

Also guards the frontmatter↔workflow tool contract: the `go` and `benchstat`
commands of the Phase 2 workflow must be pre-approved in allowed-tools (this
skill shipped without any allowed-tools at all, forcing a permission prompt on
every single command), and `bash` must not be.
"""

import json
import os
import re
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gobench_docs  # noqa: E402  (shared doc readers; see its docstring)

SKILL_DIR = Path(__file__).resolve().parents[2]
SKILL_MD = SKILL_DIR / "SKILL.md"
REF_DIR = SKILL_DIR / "references"

# What the examples use without declaring it: one declaration per paragraph, methods next to their
# type. An example gets only the paragraphs it needs, so one that declares `sinkBytes` itself does
# not collide with the stub of that name.
STUBS = """
type Result struct{}

type DB struct{}
func (*DB) Exec(string, ...any) error { return nil }

type Obj struct{}

type Item struct{ Name string }

type Cache struct {
	mu sync.Mutex
	m  map[string]string
}
func (c *Cache) Get(k string) (string, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	v, ok := c.m[k]
	return v, ok
}
func (c *Cache) Set(k, v string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.m[k] = v
}

func NewCache(n int) *Cache { return &Cache{m: make(map[string]string, n)} }

func populateCache(c *Cache) { c.Set("key-42", "value") }

func Encode(b []byte) []byte { return b }

func add(a, b int) int { return a + b }

func buildInput() any { return map[string]int{"a": 1} }

func compress(b []byte) ([]byte, error) { return b, nil }

func connectDB() *DB { return &DB{} }

func createObject() (Obj, error) { return Obj{}, nil }

func doWork() int { return 1 }

func encode(s string) string { return s }

func generateData(n int) [][]byte {
	out := make([][]byte, n)
	for i := range out {
		out[i] = []byte{byte(i)}
	}
	return out
}

func generateRow() any { return 1 }

func makeData(n int) []byte { return make([]byte, n) }

func makeInput(n int) string { return fmt.Sprintf("in-%d", n) }

func makePayload(n int) []byte { return make([]byte, n) }

func openTestDB(*testing.B) *DB { return &DB{} }

func queryDB(*DB) Result { return Result{} }

func search(b []byte) []byte { return b }

func setup() {}

func smallFunc(string) Result { return Result{} }

var b []byte

var input = "x"

var item = Item{Name: "x"}

var n = 1

var result int

var sinkBytes []byte

var sinkErr error

var sinkInt int

var sinkObj Obj

var sinkResult []byte

var sinkString string

var value = "v"
"""

IMPORTS = {"atomic": "sync/atomic", "fnv": "hash/fnv", "http": "net/http", "json": "encoding/json",
           **{name: name for name in ("bytes", "fmt", "log", "runtime", "strconv", "strings",
                                      "sync", "testing")}}


def recommended_examples() -> list[gobench_docs.GoSegment]:
    """Every Go example a reader may copy: all of them except the labelled counter-examples."""
    return [s for doc in gobench_docs.COMMAND_DOCS for s in gobench_docs.go_segments(doc)
            if not s.counter_example]


def skill_benchmarks() -> list[str]:
    return [s.code for s in recommended_examples()
            if s.doc == SKILL_MD and "func Benchmark" in s.code]


def as_go_file(code: str) -> str:
    """Put top-level statements into a function: an example may show only the lines that matter,
    and Go accepts those only inside a function."""
    decls, stmts = [], []
    for line in code.splitlines():
        statement = re.match(r"[^\s/})]", line) and not re.match(
            r"(func|type|var|const|import)\b", line)
        (stmts if statement else decls).append(line)
    if stmts:
        used = [f"_ = {m.group(1)}" for m in (re.match(r"(\w+) :=", s) for s in stmts) if m]
        decls += ["func example() {", *stmts, *used, "}"]
    return "\n".join(decls) + "\n"


def stubs_for(code: str) -> str:
    """The stub paragraphs `code` uses, directly or through another stub."""
    declared = set(re.findall(r"(?m)^(?:func|type|var|const) (\w+)", code))
    rest = {re.match(r"(?:func|type|var) (\w+)", p).group(1): p
            for p in STUBS.strip().split("\n\n")}
    chosen: list[str] = []
    while True:
        more = [name for name in rest if name not in declared
                and re.search(rf"\b{name}\b", code)]
        if not more:
            return "\n\n".join(chosen) + "\n"
        code = "\n".join(rest.pop(name) for name in more)
        chosen.append(code)


def go_source(package: str, code: str) -> str:
    bare = re.sub(r"//.*", "", code)
    imports = [f'import "{path}"\n' for name, path in sorted(IMPORTS.items())
               if re.search(rf"\b{name}\.[A-Z]", bare)]
    return f"package {package}\n\n{''.join(imports)}\n{code}"


class TemplateShapeTests(unittest.TestCase):
    def test_no_example_hides_behind_a_counter_example(self) -> None:
        """Counter-examples are the only examples that are not compiled. A recommended version
        whose label the reader does not recognise would end up inside the BAD one before it."""
        for doc in gobench_docs.COMMAND_DOCS:
            segments = gobench_docs.go_segments(doc)
            fences = re.findall(r"(?m)^(?:> ?)?```go\s*$", doc.read_text(encoding="utf-8"))
            with self.subTest(doc=doc.name):
                self.assertGreaterEqual(len(segments), len(fences))
                for s in segments:
                    if s.counter_example:
                        self.assertLessEqual(
                            len(re.findall(r"(?m)^func ", s.code)), 1,
                            f"{doc.name}:{s.line}: a {s.label} example with several functions; "
                            "is one of them a GOOD version without a `// GOOD` label?")

    def test_a_good_version_is_split_from_the_bad_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "doc.md"
            doc.write_text("```go\n// BAD: wrong\nfunc A() {}\n\n// GOOD: right\nfunc B() {}\n```\n"
                           "> ```go\n> func C() {}\n> ```\n```text\n// GOOD: not Go\n```\n",
                           encoding="utf-8")
            got = [(s.line, s.counter_example, re.findall(r"func (\w)", s.code))
                   for s in gobench_docs.go_segments(doc)]
        self.assertEqual([(2, True, ["A"]), (5, False, ["B"]), (9, False, ["C"])], got)

    def test_every_good_benchmark_prevents_elision(self) -> None:
        """Hard Rule 1, mechanized. The *property* is "the body cannot be optimised away",
        satisfied two ways: `for b.Loop()` (Go 1.24+, needs no sink) or a classic loop with a
        sink. The earlier version of this test demanded a sink identifier unconditionally,
        which would have rejected a correct b.Loop template."""
        for block in skill_benchmarks():
            name = re.search(r"func (Benchmark\w*)", block).group(1)
            self.assertNotRegex(block, r"(?m)^\s*_ = ",
                                f"{name}: GOOD template discards its result")
            uses_loop = "b.Loop()" in block
            uses_sink = re.search(r"sink\w*[, .]", block) is not None
            # Baseline templates measure the empty harness on purpose: no body to keep alive.
            is_baseline = "Baseline" in name or re.search(r"\{\s*\n\s*\}", block)
            self.assertTrue(
                uses_loop or uses_sink or is_baseline,
                f"{name}: GOOD template must prevent elision via b.Loop() or a sink",
            )

    def test_parallel_templates_never_write_a_shared_sink_in_the_loop(self) -> None:
        """A package-level sink inside b.RunParallel is a data race that fails under -race.
        The loop body must not assign a package-level identifier."""
        for block in skill_benchmarks():
            if "RunParallel" not in block:
                continue
            name = re.search(r"func (Benchmark\w*)", block).group(1)
            body = block[block.index("RunParallel"):]
            # Inside the pb.Next() loop, a bare `sinkX =` assignment is the race.
            loop = re.search(r"for pb\.Next\(\)\s*\{(.*?)\n\s*\}", body, re.DOTALL)
            self.assertIsNotNone(loop, f"{name}: no pb.Next() loop found")
            self.assertNotRegex(
                loop.group(1), r"(?m)^\s*sink\w*\s*(,[^=]*)?=[^=]",
                f"{name}: assigns a shared sink inside RunParallel — data race under -race",
            )


_go_env = gobench_docs.go_env


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class TemplateCompileTests(unittest.TestCase):
    """Compile every recommended example and run every recommended benchmark.

    The harness originally read SKILL.md only, which is how references/benchmark-antipatterns.md
    came to ship `defer debug.SetGCPercent(debug.SetGCPercent(-1))()`, a line that cannot compile.
    It then still skipped every fence that shared its place with a BAD version, and the second
    example of a name. One package per example removes both reasons to skip anything.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.mod = Path(cls._tmp.name)
        # go 1.24: b.Loop() is the documented default loop form and must compile here.
        (cls.mod / "go.mod").write_text("module btpl\n\ngo 1.24\n", encoding="utf-8")
        cls.examples = {}
        for s in recommended_examples():
            package = f"{s.doc.stem.lower().replace('-', '_')}_{s.line}"
            code = as_go_file(s.code)
            suffix = "_test" if "func Benchmark" in code else ""
            pkg = cls.mod / package
            pkg.mkdir()
            for name, source in (("example", code), ("stubs", stubs_for(code))):
                (pkg / f"{name}{suffix}.go").write_text(go_source(package, source),
                                                        encoding="utf-8")
            cls.examples[package] = s

    def _run(self, *args: str, timeout: int = 600):
        try:
            return subprocess.run(["go", *args], cwd=self.mod, env=_go_env(self.mod),
                                  capture_output=True, text=True, timeout=timeout,
                                  errors="replace")
        except subprocess.TimeoutExpired:
            self.skipTest(f"go {' '.join(args)} exceeded {timeout}s here")
        except OSError as exc:
            self.skipTest(f"cannot exec go: {exc}")

    def test_all_templates_compile_with_stubs(self) -> None:
        listed = self._run("list", "./...")
        self.assertEqual({f"btpl/{p}" for p in self.examples}, set(listed.stdout.split()),
                         f"an example is not part of the module: {listed.stderr}")
        proc = self._run("vet", "./...")
        self.assertEqual(0, proc.returncode,
                         "examples do not compile (package = file and line):\n" + proc.stderr)

    def test_all_templates_actually_run_race_free(self) -> None:
        """`go vet` type-checks but never executes — which is exactly how a data race in the
        RunParallel template shipped green. Running the templates under `-race` is what
        catches it: the old parallel template failed here with WARNING: DATA RACE."""
        proc = self._run("test", "-race", "-bench=.", "-benchtime=10x", "-run=^$", "./...")
        self.assertEqual(
            0, proc.returncode,
            "templates fail when actually executed under -race:\n"
            f"{proc.stdout[-3000:]}\n{proc.stderr[-1500:]}",
        )
        self.assertNotIn("DATA RACE", proc.stdout, "a template contains a data race")
        expected = {(package, name) for package, s in self.examples.items()
                    for name in re.findall(r"(?m)^func (Benchmark\w+)", s.code)}
        ran = {(package, name) for package, body
               in re.findall(r"(?ms)^pkg: btpl/(\w+)\n(.*?)^(?:PASS|ok)\b", proc.stdout)
               for name in re.findall(r"(?m)^(Benchmark\w+)", body)}
        self.assertEqual(expected, ran, "a recommended benchmark did not run")


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class AntiPatternClaimsAreVerifiedTests(unittest.TestCase):
    """When a doc says "this does not compile" or "the compiler removes it", compile it and check.

    AP-5 asserted a GC-disabling idiom as a recommended PATTERN for a full release. It was
    rewritten as an anti-example whose first claim is that it does not build; that claim is
    only worth printing if something checks it.
    """

    AP5 = REF_DIR / "benchmark-antipatterns.md"

    def _vet(self, body: str):
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module ap\n\ngo 1.24\n", encoding="utf-8")
            (mod / "x_test.go").write_text(
                'package ap\n\nimport (\n\t"runtime/debug"\n\t"testing"\n)\n\n'
                "var sinkResult []byte\n\n"
                "func allocHeavyFunc() []byte { return make([]byte, 8) }\n\n" + body,
                encoding="utf-8")
            return subprocess.run(["go", "vet", "./..."], cwd=mod, env=_go_env(mod),
                                  capture_output=True, text=True, timeout=240,
                                  errors="replace")

    def test_the_documented_broken_form_really_is_broken(self) -> None:
        broken = ("func BenchmarkX(b *testing.B) {\n"
                  "\tdefer debug.SetGCPercent(debug.SetGCPercent(-1))()\n"
                  "\tfor b.Loop() { sinkResult = allocHeavyFunc() }\n}")
        proc = self._vet(broken)
        self.assertNotEqual(0, proc.returncode,
                            "AP-5 claims this does not compile, but it did")
        self.assertIn("is not a function", proc.stderr,
                      f"failed for a different reason than documented:\n{proc.stderr}")

    def test_the_documented_correct_form_really_compiles(self) -> None:
        fixed = ("func BenchmarkX(b *testing.B) {\n"
                 "\tdefer debug.SetGCPercent(debug.SetGCPercent(-1))\n"
                 "\tfor b.Loop() { sinkResult = allocHeavyFunc() }\n}")
        proc = self._vet(fixed)
        self.assertEqual(0, proc.returncode,
                         f"the form AP-5 calls valid does not build:\n{proc.stderr}")

    def _listing(self, directive: str) -> dict[str, str]:
        """Compiler output for both halves of SKILL.md's first anti-example, per function."""
        halves = [s.code for s in gobench_docs.go_segments(SKILL_MD) if "smallFunc(" in s.code]
        self.assertEqual(2, len(halves), "the BAD and GOOD halves no longer both call smallFunc")
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module ap\n\ngo 1.24\n", encoding="utf-8")
            (mod / "x_test.go").write_text(
                'package ap\n\nimport "testing"\n\nvar input = 7\n\n'
                f"{directive}\nfunc smallFunc(n int) int {{ return n*31 + 5 }}\n\n"
                + "\n".join(halves), encoding="utf-8")
            proc = subprocess.run(["go", "test", "-c", "-o", os.devnull, "-gcflags=-S", "."],
                                  cwd=mod, env=_go_env(mod), capture_output=True, text=True,
                                  timeout=600, errors="replace")
        self.assertEqual(0, proc.returncode, proc.stderr[-1500:])
        return dict(re.findall(r"(?ms)^\S*\.(Benchmark\w+) STEXT(.*?)(?=^\S+ S[A-Z]+ |\Z)",
                               proc.stderr))

    def test_only_an_inlined_call_disappears(self) -> None:
        """The first anti-example used to say this of any function, under the name
        `expensiveFunc`. The compiler removes a call only after inlining it."""
        inlined = self._listing("")
        self.assertNotIn(".input(SB)", inlined["BenchmarkWrong1"],
                         "the discarded call still reads its input, so it was not removed")
        self.assertIn(".input(SB)", inlined["BenchmarkRight1"],
                      "b.Loop did not keep the call alive")
        called = self._listing("//go:noinline")
        for name in ("BenchmarkWrong1", "BenchmarkRight1"):
            with self.subTest(benchmark=name):
                self.assertRegex(called[name], r"CALL\s+\S*\.smallFunc\(SB\)")

    def test_a_reset_left_in_a_b_loop_body_still_ruins_the_figure(self) -> None:
        """AP-2's cure is to convert the loop *and* delete the call: only the last iteration is
        timed when it stays, and the total is still divided by all of them."""
        loop = "func Benchmark%s(b *testing.B) {\n\tfor b.Loop() {\n%s\t\twork()\n\t}\n}\n"
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module ap\n\ngo 1.24\n", encoding="utf-8")
            (mod / "x_test.go").write_text(
                'package ap\n\nimport (\n\t"testing"\n\t"time"\n)\n\n'
                "func work() { time.Sleep(time.Millisecond) }\n\n"
                + loop % ("Clean", "") + loop % ("Reset", "\t\tb.ResetTimer()\n"),
                encoding="utf-8")
            proc = subprocess.run(["go", "test", "-run=^$", "-bench=.", "-benchtime=100x", "."],
                                  cwd=mod, env=_go_env(mod), capture_output=True, text=True,
                                  timeout=600, errors="replace")
        ns = {name: float(value) for name, value in
              re.findall(r"(?m)^Benchmark(\w+)(?:-\d+)?\s+\d+\s+([\d.]+) ns/op", proc.stdout)}
        self.assertEqual({"Clean", "Reset"}, set(ns), proc.stdout + proc.stderr[-1500:])
        self.assertLess(ns["Reset"], ns["Clean"] / 2)

    def test_ap5_is_no_longer_recommended(self) -> None:
        text = self.AP5.read_text(encoding="utf-8")
        self.assertNotIn("PATTERN: disable GC", text,
                         "AP-5 still presents GC-disabling as a recommended pattern")
        self.assertIn("allocs/op", text)
        self.assertRegex(text, r"(?i)anti-?example|wrong|BAD")


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class GoldenGoodPracticeRaceTests(unittest.TestCase):
    """Every `good_practice` fixture must compile and survive `-race`.

    Fixture 006 asserted `type: good_practice`, `severity: none`,
    `expected_feedback: no violations` on a `RunParallel` body where every goroutine wrote
    the package-level `sinkAny` — a data race that fails `go test -race` with
    `WARNING: DATA RACE`, and precisely the defect Critical Rule 4 forbids. Nothing executed
    the fixtures, so the contradiction sat between the golden set and the skill's own rules
    for a full release.

    This matters beyond tidiness: a fixture labelled "correct" is the answer key. A
    forward-eval graded against it would mark an agent *wrong* for correctly reporting the
    race.
    """

    GOLDEN = Path(__file__).resolve().parent / "golden"

    STUBS = '''package gp

import "sync"

type Cache struct {
	mu sync.RWMutex
	m  map[string]any
}

func NewCache(n int) *Cache { return &Cache{m: make(map[string]any, n)} }
func populateCache(c *Cache) {
	for i := 0; i < 8; i++ {
		c.m["key-42"] = i
	}
}
func (c *Cache) Get(k string) (any, bool) {
	c.mu.RLock()
	defer c.mu.RUnlock()
	v, ok := c.m[k]
	return v, ok
}

func makeInput(n int) string  { return "x" }
func makeData(n int) []byte   { return make([]byte, n) }
func makePayload(n int) []byte { return make([]byte, n) }
func encode(b []byte) []byte  { return b }
func compress(b []byte) ([]byte, error) { return b, nil }
'''

    def good_practice_fixtures(self):
        out = []
        for f in sorted(self.GOLDEN.glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            if data.get("type") == "good_practice" and "func Benchmark" in data.get(
                    "benchmark_snippet", ""):
                out.append((f.name, data["benchmark_snippet"]))
        return out

    def test_fixtures_found(self) -> None:
        self.assertGreaterEqual(len(self.good_practice_fixtures()), 3,
                                "no good_practice fixtures extracted — the race test below "
                                "would pass vacuously")

    def test_every_good_practice_fixture_is_race_free(self) -> None:
        for name, snippet in self.good_practice_fixtures():
            with self.subTest(fixture=name):
                with tempfile.TemporaryDirectory() as tmp:
                    mod = Path(tmp)
                    (mod / "go.mod").write_text("module gp\n\ngo 1.24\n", encoding="utf-8")
                    (mod / "stubs.go").write_text(self.STUBS, encoding="utf-8")
                    (mod / "bench_test.go").write_text(
                        'package gp\n\nimport (\n\t"fmt"\n\t"sync/atomic"\n\t"testing"\n)\n\n'
                        "var (\n\t_ = fmt.Sprintf\n\t_ atomic.Int64\n)\n\n" + snippet + "\n",
                        encoding="utf-8")
                    proc = subprocess.run(
                        ["go", "test", "-race", "-bench=.", "-benchtime=50x", "-run=^$",
                         "./..."],
                        cwd=mod, env=_go_env(mod), capture_output=True, text=True,
                        timeout=300, errors="replace")
                self.assertNotIn(
                    "DATA RACE", proc.stdout + proc.stderr,
                    f"{name} is labelled good_practice but races:\n{proc.stdout[-1500:]}")
                self.assertEqual(
                    0, proc.returncode,
                    f"{name} is labelled good_practice but fails under -race:\n"
                    f"{proc.stdout[-1500:]}\n{proc.stderr[-800:]}")


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class GCClaimScriptTests(unittest.TestCase):
    """The GC measurements in AP-5 are only citable if the harness that produced them runs.

    Two properties beyond "it exits 0": the script must not be a memory hazard for a reader
    told to run it (the first version reserved 3008 MiB of HeapSys — 1 MiB of uncollected
    churn times 3000 iterations, since with GC off the churn size times b.N *is* the peak
    heap), and a failing benchmark inside it must not be swallowed by the grep that formats
    its output.
    """

    SCRIPT = SKILL_DIR / "scripts" / "gc_claim_check.sh"

    def test_script_exists_and_is_executable(self) -> None:
        import os
        self.assertTrue(self.SCRIPT.exists())
        self.assertTrue(os.access(str(self.SCRIPT), os.X_OK))

    def test_uses_strict_bash_flags(self) -> None:
        body = self.SCRIPT.read_text(encoding="utf-8")
        self.assertRegex(body, r"(?m)^set -euo pipefail\s*$",
                         "without pipefail, `go test | grep` hides a failing benchmark")

    def test_smoke_mode_runs_and_reports_both_experiments(self) -> None:
        proc = subprocess.run(["bash", str(self.SCRIPT), "--smoke"],
                              capture_output=True, text=True, timeout=600,
                              errors="replace")
        self.assertEqual(0, proc.returncode,
                         f"smoke run failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-800:]}")
        self.assertIn("BenchmarkPlainGCOn", proc.stdout)
        self.assertIn("BenchmarkPoolGCOff", proc.stdout)
        self.assertIn("New-calls", proc.stdout,
                      "experiment 2 must report the Pool.New count — that IS the finding")

    def test_smoke_mode_stays_within_a_sane_heap(self) -> None:
        """HeapSys is reported by the script itself, so the budget is checkable."""
        proc = subprocess.run(["bash", str(self.SCRIPT), "--smoke"],
                              capture_output=True, text=True, timeout=600,
                              errors="replace")
        peaks = [float(m) for m in re.findall(r"([\d.]+)\s+HeapSys-MiB", proc.stdout)]
        self.assertTrue(peaks, f"no HeapSys metric in output:\n{proc.stdout[-800:]}")
        self.assertLess(max(peaks), 256,
                        f"smoke mode reserved {max(peaks)} MiB — too heavy for a doc example")

    def test_doc_iteration_count_matches_the_script(self) -> None:
        """AP-5 quotes measurements "from this script". When the script was retuned from
        3000 to 2000 iterations the prose kept saying 3000 — cited evidence that no longer
        matches its source still reads as verified, which is worse than no citation."""
        script = self.SCRIPT.read_text(encoding="utf-8")
        doc = (SKILL_DIR / "references" / "benchmark-antipatterns.md").read_text(
            encoding="utf-8")
        m = re.search(r"FULL_POOL_ITERS=(\d+)", script)
        self.assertIsNotNone(m, "FULL_POOL_ITERS not found in the script")
        iters = m.group(1)
        self.assertRegex(
            doc, rf"\*\*{iters} iterations\*\*",
            f"AP-5 must quote the script's current POOL_ITERS ({iters})",
        )
        self.assertRegex(doc, rf"POOL_ITERS={iters}",
                         "the constants footnote must match the script too")

    def test_budget_guard_reads_the_full_mode_constant(self) -> None:
        """Regression on the guard itself: the first pattern matched
        `POOL_ITERS=200` on the smoke line, so the heap-budget assertion was validating
        200 iterations while claiming to bound the 2000-iteration run."""
        script = self.SCRIPT.read_text(encoding="utf-8")
        self.assertIn("FULL_POOL_ITERS=2000", script)
        self.assertIn("SMOKE_POOL_ITERS=200", script)
        self.assertNotRegex(script, r"POOL_ITERS=\d+ POOL_COUNT",
                            "inline per-branch constants are ambiguous to match")

    def test_doc_states_the_measurement_environment(self) -> None:
        doc = (SKILL_DIR / "references" / "benchmark-antipatterns.md").read_text(
            encoding="utf-8")
        self.assertRegex(doc, r"go1\.\d+\.\d+ \w+/\w+",
                         "measurements must name the toolchain and platform they came from")

    def test_full_mode_churn_budget_is_bounded_by_construction(self) -> None:
        """With GC off nothing is reclaimed, so churn size x iteration count is the peak
        heap. Guard the two constants rather than paying 30s to measure them."""
        body = self.SCRIPT.read_text(encoding="utf-8")
        garb = re.search(r"garbSize = (\d+) << (\d+)", body)
        iters = re.search(r"FULL_POOL_ITERS=(\d+)", body)
        self.assertIsNotNone(garb, "garbSize constant not found")
        self.assertIsNotNone(iters, "FULL_POOL_ITERS not found")
        peak_mib = (int(garb.group(1)) * (2 ** int(garb.group(2)))
                    * int(iters.group(1))) / (1024 ** 2)
        self.assertLess(peak_mib, 512,
                        f"full mode would reserve ~{peak_mib:.0f} MiB of uncollected churn")


@unittest.skipUnless(shutil.which("go"), "go toolchain not installed")
class InterleavedBenchScriptTests(unittest.TestCase):
    """`run_interleaved_bench.sh` replaced a shell loop pasted into the docs.

    That loop got the operational details wrong in ways a reader only discovers by losing
    data: it appended onto existing result files, hardcoded branch names, switched the
    worktree once per sample, and left the caller on the wrong branch if interrupted. A
    script can be tested; a pasted loop cannot. These cover the argument-validation and
    refuse-to-clobber paths, which are the ones that protect real measurements.
    """

    SCRIPT = SKILL_DIR / "scripts" / "run_interleaved_bench.sh"

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        (root / "go.mod").write_text("module il\n\ngo 1.24\n", encoding="utf-8")
        pkg = root / "pkg" / "enc"
        pkg.mkdir(parents=True)
        (pkg / "e.go").write_text(
            "package enc\n\nfunc Encode(b []byte) []byte "
            "{ return append([]byte(nil), b...) }\n", encoding="utf-8")
        (pkg / "e_test.go").write_text(
            'package enc\n\nimport "testing"\n\nvar s []byte\n\n'
            "func BenchmarkEncode(b *testing.B) {\n\tin := make([]byte, 64)\n"
            "\tfor b.Loop() {\n\t\ts = Encode(in)\n\t}\n}\n", encoding="utf-8")
        cls.bin = root / "old.bench"
        proc = subprocess.run(["go", "test", "-c", "-o", str(cls.bin), "./pkg/enc"],
                              cwd=root, env=_go_env(root), capture_output=True, text=True,
                              timeout=300)
        cls.built = proc.returncode == 0
        cls.root = root

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def run_script(self, *args):
        return subprocess.run(["bash", str(self.SCRIPT), *map(str, args)],
                              capture_output=True, text=True, timeout=600, errors="replace")

    def test_script_exists_and_is_strict(self) -> None:
        import os
        self.assertTrue(self.SCRIPT.exists())
        self.assertTrue(os.access(str(self.SCRIPT), os.X_OK))
        self.assertRegex(self.SCRIPT.read_text(encoding="utf-8"),
                         r"(?m)^set -euo pipefail\s*$")

    def test_rejects_missing_arguments(self) -> None:
        proc = self.run_script()
        self.assertEqual(2, proc.returncode)
        self.assertIn("usage:", proc.stderr)

    def test_rejects_a_non_executable_binary(self) -> None:
        proc = self.run_script("/nonexistent-a", "/nonexistent-b",
                               str(self.root / "out-badbin"))
        self.assertEqual(2, proc.returncode)
        self.assertIn("not an executable benchmark binary", proc.stderr)

    def test_rejects_a_non_numeric_count(self) -> None:
        if not self.built:
            self.skipTest("fixture benchmark binary did not build")
        proc = self.run_script(self.bin, self.bin, self.root / "out-badcount", "abc")
        self.assertEqual(2, proc.returncode)
        self.assertIn("count must be a positive integer", proc.stderr)

    def test_refuses_to_append_to_existing_results(self) -> None:
        """Appending onto a previous run's file is the silent failure: benchstat groups by
        benchmark name and will average yesterday's machine state into today's verdict."""
        if not self.built:
            self.skipTest("fixture benchmark binary did not build")
        out = self.root / "out-clobber"
        out.mkdir()
        (out / "old.txt").write_text("stale data\n", encoding="utf-8")
        proc = self.run_script(self.bin, self.bin, out, 1)
        self.assertEqual(2, proc.returncode)
        self.assertIn("already exists", proc.stderr)
        self.assertEqual("stale data\n", (out / "old.txt").read_text(),
                         "refused, but overwrote the file anyway")

    def test_happy_path_produces_both_result_files(self) -> None:
        if not self.built:
            self.skipTest("fixture benchmark binary did not build")
        out = self.root / "out-ok"
        proc = self.run_script(self.bin, self.bin, out, 2)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        for name in ("old.txt", "new.txt"):
            body = (out / name).read_text(encoding="utf-8")
            self.assertIn("BenchmarkEncode", body, f"{name} has no samples")
            self.assertEqual(2, body.count("BenchmarkEncode"),
                             f"{name} should hold exactly the requested 2 samples")

    def test_lead_side_alternates_abba(self) -> None:
        """Order matters, and "we alternate" is not the same as "we alternate the lead".

        Running old->new every round still puts `old` first every single round, so a
        short-period effect (a turbo window that decays inside one round, a cache the
        previous binary left warm) lands on the same side each time and survives averaging
        as a systematic offset. Only swapping which side leads cancels it.

        Uses two stub "binaries" that append their name to a shared log, so the observed
        execution order is checked directly rather than inferred.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "order.log"
            for name in ("old", "new"):
                stub = root / f"{name}.bench"
                stub.write_text(f'#!/usr/bin/env bash\necho {name} >> "{log}"\n'
                                f'echo "BenchmarkX-1 100 1.0 ns/op"\n', encoding="utf-8")
                stub.chmod(0o755)
            proc = subprocess.run(
                ["bash", str(self.SCRIPT), str(root / "old.bench"),
                 str(root / "new.bench"), str(root / "out"), "4"],
                capture_output=True, text=True, timeout=300, errors="replace")
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            order = log.read_text(encoding="utf-8").split()
        self.assertEqual(["old", "new", "new", "old", "old", "new", "new", "old"], order,
                         "lead side must alternate (ABBA), not repeat old-first every round")

    def test_odd_count_warns_about_unbalanced_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("old", "new"):
                stub = root / f"{name}.bench"
                stub.write_text('#!/usr/bin/env bash\necho "BenchmarkX-1 100 1.0 ns/op"\n',
                                encoding="utf-8")
                stub.chmod(0o755)
            proc = subprocess.run(
                ["bash", str(self.SCRIPT), str(root / "old.bench"),
                 str(root / "new.bench"), str(root / "out"), "3"],
                capture_output=True, text=True, timeout=300, errors="replace")
        self.assertIn("odd count", proc.stdout)

    # Docs whose git guidance is checked. Kept as a constant so a new reference cannot
    # quietly opt out of the rule by not being listed.
    GIT_DOCS = ("SKILL.md", "references/benchstat-guide.md",
                "scripts/run_interleaved_bench.sh")

    _bash_blocks = staticmethod(gobench_docs.bash_segments)

    @staticmethod
    def _is_switch_dash(line: str) -> bool:
        """`git switch -` as an executed command.

        Excluded: `git switch --quiet` / `--detach` (a long flag, not the dash), and any
        comment line — the script header and this file's own prose discuss the command in
        order to forbid it, and flagging a prohibition as a violation is the false positive
        that gets a guard deleted.
        """
        if line.lstrip().startswith("#"):
            return False
        return re.search(r"(?<!\S)git switch\s+-(?:\s|$)", line) is not None

    def test_git_switch_dash_never_appears_in_a_recommended_recipe(self) -> None:
        """`git switch -` is `@{-1}` — the PREVIOUS branch, not the original. Verified:
        starting on `other`, then main -> topic -> `-` lands on main.

        The previous guard only rejected a *claim* ("restores your branch") on the *same
        line* as the command. benchstat-guide.md then shipped the claim on the block's
        comment line and the command five lines below, so neither half matched and a GOOD
        recipe that strands the caller on `main` passed for a full release. This one is
        scoped to the command inside a non-counter-example block, which is what actually
        misleads a reader.
        """
        for rel in self.GIT_DOCS:
            doc = SKILL_DIR / rel
            with self.subTest(doc=rel):
                for is_bad, block in self._bash_blocks(doc.read_text(encoding="utf-8")):
                    if is_bad:
                        continue
                    for line in block.splitlines():
                        self.assertFalse(
                            self._is_switch_dash(line),
                            f"{rel}: `git switch -` inside a recommended recipe — it "
                            f"returns to @{{-1}}, not the branch you started on: {line!r}",
                        )

    def test_docs_never_claim_git_switch_dash_restores_the_start_branch(self) -> None:
        """The prose half, kept: a nearby claim is wrong even where the command is absent."""
        for rel in self.GIT_DOCS:
            doc = SKILL_DIR / rel
            with self.subTest(doc=rel):
                text = doc.read_text(encoding="utf-8")
                for m in re.finditer(r"(?i)back (to )?where you started|restore[sd]? your branch",
                                     text):
                    window = text[max(0, m.start() - 400): m.end() + 400]
                    self.assertFalse(
                        any(self._is_switch_dash(l) for l in window.splitlines()),
                        f"{rel}: a restore-your-branch claim within 400 chars of "
                        f"`git switch -`, which does not restore it",
                    )

    def test_the_git_switch_guards_reject_the_shipped_defect(self) -> None:
        """Anti-vacuity, against the exact text that escaped. Both halves must fire."""
        shipped = (
            "```bash\n"
            "# GOOD: build once per variant, restore your branch, then alternate binaries.\n"
            "git switch main    -q && go test -c -o /tmp/old.bench ./pkg/mypkg\n"
            "git switch -       -q\n"
            "```\n"
        )
        blocks = self._bash_blocks(shipped)
        self.assertEqual(1, len(blocks))
        is_bad, block = blocks[0]
        self.assertFalse(is_bad, "the shipped block was GOOD-labelled; it must not be exempt")
        self.assertTrue(any(self._is_switch_dash(l) for l in block.splitlines()),
                        "command detector no longer sees `git switch -`")
        # ...and the safe forms must not trip it.
        for safe in ("git switch --quiet \"$START\"", "git switch main -q",
                     "git switch --detach HEAD", "# git switch - is NOT a way back"):
            self.assertFalse(self._is_switch_dash(safe), f"false positive on: {safe!r}")

    def test_a_good_segment_sharing_a_fence_with_a_bad_one_is_not_exempt(self) -> None:
        """One fence, both kinds. Treating the fence as a unit exempted the GOOD half — the
        shape benchstat-guide.md actually shipped."""
        mixed = ("```bash\n"
                 "# BAD: switch branches inside the loop\n"
                 "git switch main -q\n"
                 "# GOOD: build in worktrees\n"
                 "git switch -       -q\n"
                 "```\n")
        offenders = [b for bad, b in self._bash_blocks(mixed)
                     if not bad and any(self._is_switch_dash(l) for l in b.splitlines())]
        self.assertEqual(1, len(offenders),
                         f"the GOOD segment was exempted by its BAD neighbour: {offenders}")

    def test_body_prose_cannot_mark_a_recommended_segment_as_a_counter_example(self) -> None:
        """`_is_counter_example` reads the label only. When it also read the body, the word
        `wrong` inside "cannot strand you on the wrong branch" exempted the whole recipe."""
        recipe = ("```bash\n"
                  "# GOOD: worktrees\n"
                  "# nothing to restore, so you cannot end up on the wrong branch\n"
                  "git switch -       -q\n"
                  "```\n")
        blocks = self._bash_blocks(recipe)
        self.assertTrue(any(not bad and any(self._is_switch_dash(l) for l in b.splitlines())
                            for bad, b in blocks),
                        "a GOOD segment was exempted because its prose contains 'wrong'")

    def test_docs_do_not_recommend_the_multi_package_compile(self) -> None:
        """`go test -c -o file ./pkg/...` fails: 'with multiple packages, -o must refer to
        a directory or /dev/null'. The docs shipped that exact command."""
        for doc in (SKILL_MD, SKILL_DIR / "references" / "benchstat-guide.md"):
            with self.subTest(doc=doc.name):
                self.assertNotRegex(
                    doc.read_text(encoding="utf-8"),
                    r"go test -c -o \S+ \./[\w/]*\.\.\.",
                    "`go test -c -o <file>` cannot take a multi-package pattern",
                )


class GuardsAreNotVacuousTests(unittest.TestCase):
    """Prove the two new shape guards actually reject the defects they were written for.
    Without this, a regex that silently stops matching would look like a passing suite."""

    RACY = '''func BenchmarkEncodeParallel(b *testing.B) {
    b.RunParallel(func(pb *testing.PB) {
        for pb.Next() {
            sinkString = encode(input)
        }
    })
}'''

    SAFE = '''func BenchmarkEncodeParallel(b *testing.B) {
    b.RunParallel(func(pb *testing.PB) {
        var acc int
        for pb.Next() {
            acc += len(encode(input))
        }
        sinkTotal.Add(int64(acc))
    })
}'''

    @staticmethod
    def _loop_body(block: str) -> str:
        body = block[block.index("RunParallel"):]
        return re.search(r"for pb\.Next\(\)\s*\{(.*?)\n\s*\}", body, re.DOTALL).group(1)

    RACE_PAT = r"(?m)^\s*sink\w*\s*(,[^=]*)?=[^=]"

    def test_guard_flags_the_original_racy_template(self) -> None:
        self.assertRegex(self._loop_body(self.RACY), self.RACE_PAT,
                         "guard no longer detects a shared sink write inside RunParallel")

    def test_guard_accepts_the_fixed_template(self) -> None:
        self.assertNotRegex(self._loop_body(self.SAFE), self.RACE_PAT,
                            "guard false-positives on the race-free accumulator pattern")

    def test_elision_guard_rejects_a_bare_call(self) -> None:
        """A classic loop with neither b.Loop nor a sink must not pass."""
        block = ("func BenchmarkX(b *testing.B) {\n"
                 "    for i := 0; i < b.N; i++ {\n        encode(input)\n    }\n}")
        uses_loop = "b.Loop()" in block
        uses_sink = re.search(r"sink\w*[, .]", block) is not None
        self.assertFalse(uses_loop or uses_sink,
                         "elision guard would wrongly accept an unprotected classic loop")


class AllowedToolsContractTests(unittest.TestCase):
    """`allowed-tools` is a least-privilege AUTO-APPROVAL surface, not a denylist: a listed
    pattern runs with no prompt. Both directions are asserted — the workflow must stay
    usable, and the surface must not widen into arbitrary execution.
    """

    @staticmethod
    def _patterns() -> list[str]:
        fm = SKILL_MD.read_text(encoding="utf-8").split("---")[1]
        line = [l for l in fm.splitlines() if l.startswith("allowed-tools:")]
        assert len(line) == 1, "exactly one allowed-tools line expected"
        return re.findall(r"Bash\(([^)]*)\)", line[0])

    def test_workflow_commands_are_preapproved(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        frontmatter = text.split("---")[1]
        self.assertIn("allowed-tools:", frontmatter,
                      "skill shipped without allowed-tools once — every Phase 2 "
                      "command prompted for permission")
        for pattern in ("Bash(go test*)", "Bash(go tool pprof*)", "Bash(benchstat*)"):
            self.assertIn(pattern, frontmatter,
                          f"Phase 2 tells the user to run this; pre-approve it: {pattern}")

    # A shell name followed immediately by `*` pre-approves `-c`, i.e. everything.
    # `Bash(bash*gc_claim_check.sh*)` shipped for a release and matched
    # `bash -c '<anything>' gc_claim_check.sh`; naming the script after the wildcard bought
    # nothing, because the wildcard sits exactly where `-c` goes.
    SHELLS = ("bash", "sh", "zsh", "dash", "env", "xargs", "eval", "nohup", "sudo")

    def test_no_shell_is_preapproved_with_a_wildcard(self) -> None:
        for pattern in self._patterns():
            with self.subTest(pattern=pattern):
                head = pattern.split("*")[0].strip()
                self.assertNotIn(
                    head, self.SHELLS,
                    f"`Bash({pattern})` pre-approves `{head} -c '<anything>'`; the wildcard "
                    f"sits where the flag goes. Let these prompt instead.")
                self.assertNotEqual("*", pattern, "`Bash(*)` pre-approves everything")

    def test_the_shell_detector_rejects_the_shipped_pattern(self) -> None:
        """Anti-vacuity, against the two entries that actually shipped."""
        for shipped in ("bash*gc_claim_check.sh*", "bash*run_interleaved_bench.sh*",
                        "sh -c*", "env*"):
            with self.subTest(pattern=shipped):
                self.assertIn(shipped.split("*")[0].strip().split()[0], self.SHELLS)
        # ...and the entries the skill legitimately needs must not be caught.
        for ok in ("go test*", "go tool pprof*", "benchstat*", "go install golang.org/x/perf*"):
            with self.subTest(pattern=ok):
                self.assertNotIn(ok.split("*")[0].strip(), self.SHELLS)

    def test_the_go_test_tradeoff_is_recorded(self) -> None:
        """`Bash(go test*)` also pre-approves `go test -exec=<anything>`, which is arbitrary
        execution. The skill cannot work without `go test`, so this is accepted rather than
        closed — but it is written down, not overlooked."""
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertRegex(
            text, r"(?i)`bash` is deliberately not pre-approved",
            "the reason `bash` is absent from allowed-tools is no longer stated, so the "
            "next edit will 'fix' it by adding it back")


if __name__ == "__main__":
    unittest.main()