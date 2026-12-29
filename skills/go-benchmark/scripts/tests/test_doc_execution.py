"""Run what the docs tell the reader to run, and re-measure what they say was measured.

Every other layer of this suite read the Markdown. None of it executed a shell command, and all
of it ran on one toolchain. That is how two classes of defect reached a release:

* Ten `go test` profiling commands used `./pkg/...` or `./...`. Every profile flag refuses a
  multi-package pattern (`cannot use -cpuprofile flag with multiple packages`), so the skill's
  main profiling path stopped before running anything. A `-filter` example for benchstat was a
  syntax error. Both are caught here by running the command, not by matching its text.
* The `b.Loop` advice was measured on Go 1.26 and stated for Go >= 1.24. On 1.25 the same
  benchmark reports an allocation that does not exist. The table that now says so is re-measured
  here on every toolchain it names that the machine has cached.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gobench_docs as docs  # noqa: E402

BENCH_PATTERNS = docs.REF_DIR / "benchmark-patterns.md"
PPROF = docs.REF_DIR / "pprof-analysis.md"
OPT = docs.REF_DIR / "optimization-patterns.md"
BENCHSTAT_GUIDE = docs.REF_DIR / "benchstat-guide.md"

HAVE_GO = shutil.which("go") is not None


def _run(cmd, cwd, env, timeout=300):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=timeout, errors="replace")


# ---------------------------------------------------------------------------
# The module every documented `go test` command runs against. Its shape is the point: two
# packages under ./pkg, so a multi-package pattern there really matches several packages, and
# one at the root for commands that name `.` or no package at all.
# ---------------------------------------------------------------------------

ROOT_PKG = '''package benchdocs

import "testing"

var sink int

func BenchmarkEncode(b *testing.B) {
	for i := 0; i < b.N; i++ {
		sink += i
	}
}
'''

MYPKG = '''package mypkg

import (
	"strconv"
	"strings"
	"sync"
	"testing"
)

var (
	sinkString string
	sinkInt    int
)

func BenchmarkEncode(b *testing.B) {
	for _, n := range []int{64, 1024} {
		b.Run(strconv.Itoa(n)+"B", func(b *testing.B) {
			in := strings.Repeat("x", n)
			for b.Loop() {
				sinkString = strings.ToUpper(in)
			}
		})
	}
}

func BenchmarkCacheGet(b *testing.B) {
	var mu sync.Mutex
	m := map[int]int{}
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			mu.Lock()
			m[1]++
			mu.Unlock()
		}
	})
}

func BenchmarkConcat(b *testing.B) {
	b.Run("impl=plus", func(b *testing.B) {
		for i := 0; i < b.N; i++ {
			sinkString = "a" + strconv.Itoa(i)
		}
	})
	b.Run("impl=builder", func(b *testing.B) {
		for i := 0; i < b.N; i++ {
			var sb strings.Builder
			sb.WriteString("a")
			sinkString = sb.String()
		}
	})
}

func BenchmarkXxx(b *testing.B) {
	for b.Loop() {
		sinkInt++
	}
}
'''

OTHER = '''package other

import "testing"

func BenchmarkEncode(b *testing.B) {
	for b.Loop() {
	}
}
'''

# Inline spans that name the tool in prose rather than give a command to run. Each needs a
# reason; anything not listed here is executed.
NOT_COMMANDS = {
    "go test -bench": "names the tool in prose ('profiling `go test -bench`')",
    "benchstat -col /impl": "the Scope Gate table shows the flag; the file argument follows in the references",
    "benchstat -h": "help text, not a comparison",
}

PROFILE_FLAG = re.compile(r"-(cpu|mem|mutex|block)profile[= ](\S+)")


def documented(program: str) -> list[tuple[str, str]]:
    out = []
    for doc in docs.COMMAND_DOCS:
        text = doc.read_text(encoding="utf-8")
        for cmd in docs.fenced_commands(text, program) + docs.inline_commands(text, program):
            if cmd.strip() not in NOT_COMMANDS:
                out.append((doc.name, cmd))
    return out


def runnable(cmd: str, tmp: Path) -> str:
    """The documented command, made cheap: one iteration per benchmark, scratch paths."""
    cmd = cmd.replace("/tmp/", f"{tmp}/")
    if " -c " in f" {cmd} ":
        return cmd                      # compile only; test flags do not apply
    if re.search(r"-benchtime=\S+", cmd):
        return re.sub(r"-benchtime=\S+", "-benchtime=1x", cmd)
    return cmd.replace("go test", "go test -benchtime=1x", 1)


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class DocumentedGoTestCommandsRunTests(unittest.TestCase):
    """Each recommended `go test` command runs to exit 0 and writes the profiles it names."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)
        cls.mod = cls.tmp / "mod"
        (cls.mod / "pkg" / "mypkg").mkdir(parents=True)
        (cls.mod / "pkg" / "other").mkdir(parents=True)
        (cls.mod / "go.mod").write_text("module example.com/benchdocs\n\ngo 1.24\n")
        (cls.mod / "bench_test.go").write_text(ROOT_PKG)
        (cls.mod / "pkg" / "mypkg" / "mypkg_test.go").write_text(MYPKG)
        (cls.mod / "pkg" / "other" / "other_test.go").write_text(OTHER)
        cls.env = docs.go_env(cls.tmp)
        cls.env.pop("GOFLAGS")          # the documented flags, not ours

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _bash(self, cmd: str, timeout: int = 600):
        return _run(["bash", "-o", "pipefail", "-c", cmd], self.mod, self.env, timeout)

    def test_enough_commands_were_found(self) -> None:
        """Anti-vacuity: an extractor that silently finds nothing passes every test below."""
        found = documented("go test")
        self.assertGreaterEqual(len(found), 20, found)
        for name in ("SKILL.md", "pprof-analysis.md", "benchstat-guide.md",
                     "benchmark-patterns.md"):
            self.assertTrue(any(d == name for d, _ in found),
                            f"no go test command extracted from {name}")
        profiles = [c for _, c in found if PROFILE_FLAG.search(c)]
        self.assertGreaterEqual(len(profiles), 8, "the profiling commands were not extracted")

    def test_every_documented_command_runs(self) -> None:
        for doc, cmd in documented("go test"):
            with self.subTest(doc=doc, cmd=cmd):
                proc = self._bash(runnable(cmd, self.tmp))
                self.assertEqual(
                    0, proc.returncode,
                    f"{doc}: documented command fails:\n  {cmd}\n{proc.stderr[-1500:]}")
                for _, out in PROFILE_FLAG.findall(cmd):
                    path = self.mod / out
                    self.assertTrue(path.exists() and path.stat().st_size > 0,
                                    f"{doc}: `{cmd}` exited 0 but wrote no {out}")

    def test_the_module_rejects_the_shipped_multi_package_profile(self) -> None:
        """Proof that this harness can fail: the exact form the docs used to ship."""
        proc = self._bash("go test -bench=BenchmarkEncode -benchmem -count=1 -run='^$' "
                          "-cpuprofile cpu-encode-before.prof ./pkg/...")
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("cannot use -cpuprofile flag with multiple packages", proc.stderr)

    def test_the_doc_quotes_the_error_the_toolchain_prints(self) -> None:
        """The rule in SKILL.md cites an error message; it must be the one Go prints."""
        proc = self._bash("go test -bench=. -run='^$' -memprofile m.prof ./...")
        self.assertIn("cannot use -memprofile flag with multiple packages", proc.stderr)
        quoted = "cannot use -cpuprofile flag with multiple packages"
        for path in (docs.SKILL_MD, PPROF):
            with self.subTest(doc=path.name):
                self.assertIn(quoted, path.read_text(encoding="utf-8"))


def _benchstat() -> str | None:
    found = shutil.which("benchstat")
    if found:
        return found
    if HAVE_GO:
        gopath = subprocess.run(["go", "env", "GOPATH"], capture_output=True,
                                text=True).stdout.strip()
        cand = Path(gopath) / "bin" / "benchstat"
        if cand.exists():
            return str(cand)
    return None


def _write_bench(path: Path, rows: list[tuple[str, float, int, int]], n: int = 6) -> None:
    lines = ["goos: darwin", "goarch: arm64", "pkg: example/enc", "cpu: test"]
    for i in range(n):
        jitter = 1 + (i - n / 2) * 0.002
        for name, ns, by, allocs in rows:
            lines.append(f"Benchmark{name}-10\t1000000\t{ns * jitter:.2f} ns/op\t"
                         f"{by} B/op\t{allocs} allocs/op")
    path.write_text("\n".join(lines) + "\n")


@unittest.skipUnless(_benchstat(), "benchstat not installed "
                     "(go install golang.org/x/perf/cmd/benchstat@latest)")
class DocumentedBenchstatCommandsRunTests(unittest.TestCase):
    """Each recommended `benchstat` command runs against files shaped like real output."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        old = [("Encode/64B", 125.4, 64, 3), ("Encode/1024B", 1892.0, 1024, 3)]
        new = [("Encode/64B", 98.1, 64, 1), ("Encode/1024B", 1894.0, 1024, 3)]
        for name, rows in (("old.txt", old), ("new.txt", new), ("baseline.txt", old),
                           ("opt1.txt", new), ("opt2.txt", new)):
            _write_bench(cls.dir / name, rows)
        impl = [("Concat/impl=plus", 513.7, 5744, 9), ("Concat/impl=builder", 99.7, 1024, 1)]
        _write_bench(cls.dir / "concat.txt", impl)
        _write_bench(cls.dir / "file.txt",
                     [("Encode/impl=old", 300.0, 64, 2), ("Encode/impl=new", 200.0, 64, 1)])
        cls.env = dict(os.environ)
        cls.env["PATH"] = f"{Path(_benchstat()).parent}{os.pathsep}{cls.env.get('PATH', '')}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _bash(self, cmd: str):
        return _run(["bash", "-o", "pipefail", "-c", cmd], self.dir, self.env, 120)

    def test_enough_commands_were_found(self) -> None:
        found = documented("benchstat")
        self.assertGreaterEqual(len(found), 8, found)
        self.assertTrue(any("-filter" in c for _, c in found), "the -filter example is gone")
        self.assertTrue(any("-col" in c for _, c in found), "the -col example is gone")

    def test_every_documented_command_runs(self) -> None:
        for doc, cmd in documented("benchstat"):
            with self.subTest(doc=doc, cmd=cmd):
                proc = self._bash(cmd)
                self.assertEqual(0, proc.returncode,
                                 f"{doc}: `{cmd}` fails:\n{proc.stderr[-800:]}")
                self.assertNotIn("syntax error", proc.stderr)
                self.assertTrue(proc.stdout.strip(), f"{doc}: `{cmd}` printed nothing")

    def test_col_is_what_makes_one_file_a_comparison(self) -> None:
        """The docs claim: same file, `impl=` names — `-col /impl` compares, plain does not."""
        with_col = self._bash("benchstat -col /impl concat.txt")
        plain = self._bash("benchstat concat.txt")
        self.assertIn("vs base", with_col.stdout)
        self.assertRegex(with_col.stdout, r"p=0\.\d+")
        self.assertNotIn("vs base", plain.stdout,
                         "a single file now compares without -col; the docs are wrong")

    def test_the_documented_filter_keeps_only_its_rows(self) -> None:
        cmd = next(c for _, c in documented("benchstat") if "-filter" in c)
        out = self._bash(cmd).stdout
        self.assertIn("64B", out)
        self.assertNotIn("1024B", out, f"`{cmd}` did not filter")

    @unittest.skipUnless(HAVE_GO, "go toolchain not installed")
    def test_documented_template_and_command_compare_end_to_end(self) -> None:
        """The Concat template in benchmark-patterns.md, run for real, then the documented
        `benchstat -col /impl` on its output. Synthetic files cannot catch the template's
        sub-benchmark names drifting away from the `-col` key the command names."""
        text = BENCH_PATTERNS.read_text(encoding="utf-8")
        template = re.search(r"```go\n(func BenchmarkConcat.*?)```", text, re.DOTALL).group(1)
        cmd = next(c for c in docs.fenced_commands(text, "benchstat") if "-col" in c)
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module concat\n\ngo 1.24\n")
            (mod / "concat_test.go").write_text(
                'package concat\n\nimport (\n\t"strings"\n\t"testing"\n)\n\n'
                "var sinkString string\n\n" + template)
            run = _run(["go", "test", "-run=^$", "-bench=BenchmarkConcat", "-benchmem",
                        "-count=6", "-benchtime=2000x", "."], mod, docs.go_env(mod))
            self.assertEqual(0, run.returncode, run.stderr[-1500:])
            out = re.search(r"\S+\.txt", cmd).group(0)
            (mod / out).write_text(run.stdout)
            stat = _run(["bash", "-o", "pipefail", "-c", cmd], mod, self.env, 120)
        self.assertEqual(0, stat.returncode, stat.stderr)
        # The header alone proves nothing: with one variant renamed off the `impl=` key,
        # benchstat still prints "vs base" but puts the variants on different rows and compares
        # nothing (measured). A compared row carries a percentage and a p-value.
        self.assertRegex(stat.stdout, r"[-+][\d.]+% \(p=\d",
                         f"`{cmd}` does not compare the template's sub-benchmarks:\n{stat.stdout}")

    def test_the_shipped_filter_is_rejected(self) -> None:
        """Proof that this harness can fail: the form the docs used to ship."""
        proc = self._bash('benchstat -filter ".*/64B" old.txt new.txt')
        self.assertIn("syntax error", proc.stderr)


# ---------------------------------------------------------------------------
# Version-gated measurements
# ---------------------------------------------------------------------------

def _real_go_env(key: str) -> str:
    env = dict(os.environ)
    env.pop("GOROOT", None)
    return subprocess.run(["go", "env", key], capture_output=True, text=True,
                          env=env).stdout.strip()


def cached_toolchain(version: str) -> bool:
    """True when `GOTOOLCHAIN=<version>` can run offline from the module cache."""
    modcache, goos, goarch = (_real_go_env(k) for k in ("GOMODCACHE", "GOOS", "GOARCH"))
    root = Path(modcache) / "golang.org" / f"toolchain@v0.0.1-{version}.{goos}-{goarch}"
    return (root / "bin" / "go").exists()


ALLOCS = re.compile(r"^(Benchmark\w+)-\d+\s+\d+\s+[\d.]+ ns/op\s+(\d+) B/op\s+(\d+) allocs/op",
                    re.MULTILINE)
ROW = re.compile(r"^\| (go1\.\d+\.\d+) \| (\d+) B/op, (\d+) allocs/op \| (\d+) B/op, "
                 r"(\d+) allocs/op \|$", re.MULTILINE)


def measure_allocs(test_file: str, version: str | None = None) -> dict[str, tuple[int, int]]:
    """(B/op, allocs/op) of every benchmark in `test_file`, on the local toolchain or `version`."""
    with tempfile.TemporaryDirectory() as tmp:
        mod = Path(tmp)
        (mod / "go.mod").write_text("module probe\n\ngo 1.24\n")
        (mod / "probe_test.go").write_text(test_file)
        env = docs.go_env(mod)
        if version:
            env.update(GOTOOLCHAIN=version, GOMODCACHE=_real_go_env("GOMODCACHE"))
        proc = _run(["go", "test", "-run=^$", "-bench=.", "-benchmem", "-benchtime=100000x", "."],
                    mod, env)
    if proc.returncode:
        raise AssertionError(proc.stdout[-1500:] + proc.stderr[-1500:])
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in ALLOCS.finditer(proc.stdout)}


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class BLoopInliningTableTests(unittest.TestCase):
    """benchmark-patterns.md §Choosing the Loop Form, case 3: re-run the documented probe.

    B/op and allocs/op are deterministic for this probe, so the table's figures are asserted
    exactly. A toolchain the table names but the machine has not cached is skipped by name;
    the local toolchain always runs and is held to the row for its own minor version.
    """

    @classmethod
    def setUpClass(cls) -> None:
        text = BENCH_PATTERNS.read_text(encoding="utf-8")
        cls.probe = docs.go_fence_after_marker(text, "bloop-inlining")
        cls.rows = {m.group(1): tuple(int(x) for x in m.groups()[1:])
                    for m in ROW.finditer(text)}
        cls.local = _real_go_env("GOVERSION")

    def _measure(self, version: str | None) -> dict[str, tuple[int, int]]:
        return measure_allocs('package probe\n\nimport "testing"\n\nvar sinkInt int\n\n'
                              + self.probe, version)

    def _check(self, got: dict, expected: tuple[int, int, int, int], label: str) -> None:
        self.assertEqual(expected[:2], got.get("BenchmarkInlineLoop"),
                         f"{label}: b.Loop row of the table no longer matches")
        self.assertEqual(expected[2:], got.get("BenchmarkInlineClassic"),
                         f"{label}: classic row of the table no longer matches")

    def test_table_names_both_sides_of_the_gate(self) -> None:
        loop_allocs = {v: r[1] for v, r in self.rows.items()}
        self.assertTrue(any(a > 0 for a in loop_allocs.values()), "no pre-1.26 row left")
        self.assertTrue(any(a == 0 for a in loop_allocs.values()), "no 1.26+ row left")

    def test_local_toolchain_matches_its_row(self) -> None:
        minor = re.match(r"go1\.(\d+)", self.local)
        same = [v for v in self.rows if minor and v.startswith(f"go1.{minor.group(1)}.")]
        expected = self.rows.get(self.local) or (self.rows[same[0]] if same else None)
        if expected is None:
            self.skipTest(f"the table has no row for {self.local}'s minor version")
        self._check(self._measure(None), expected, self.local)

    def _check_cached(self, version: str) -> None:
        if version == self.local:
            self._check(self._measure(None), self.rows[version], version)
            return
        if not cached_toolchain(version):
            self.skipTest(f"{version} not in the module cache; "
                          f"GOTOOLCHAIN={version} would need the network")
        self._check(self._measure(version), self.rows[version], version)


# One test per toolchain row, generated from the table, so a skipped row is reported by name
# instead of vanishing inside a loop.
for _version in sorted(m.group(1) for m in ROW.finditer(BENCH_PATTERNS.read_text())):
    setattr(BLoopInliningTableTests,
            f"test_row_{_version.replace('.', '_')}",
            lambda self, v=_version: self._check_cached(v))


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class SinkAllocationTableTests(unittest.TestCase):
    """benchmark-patterns.md §When a Sink Changes `B/op`: run the loop bodies of its table.

    Both columns use the `newT` of the documented probe; the second only adds `//go:noinline`.
    """

    ROW = re.compile(r"^\| `(sink\w+ = newT\(i\)\S*)` \| (\d+) B/op, (\d+) allocs/op \| (\d+) B/op, "
                     r"(\d+) allocs/op \|$", re.MULTILINE)

    @classmethod
    def setUpClass(cls) -> None:
        text = BENCH_PATTERNS.read_text(encoding="utf-8")
        cls.rows = [(m.group(1), *(int(x) for x in m.groups()[1:]))
                    for m in cls.ROW.finditer(text)]
        probe = docs.go_fence_after_marker(text, "bloop-inlining")
        newt = re.search(r"(?ms)^func newT\(.*?^\}\n", probe).group()
        source = ['package probe\n\nimport "testing"\n\nvar (\n\tsinkT   *T\n\tsinkInt int\n)\n',
                  re.search(r"(?m)^type T .*\n", probe).group(), newt,
                  "//go:noinline\n" + newt.replace("func newT(", "func newTCalled(")]
        loop = "func Benchmark%s(b *testing.B) {\n\tfor i := 0; i < b.N; i++ {\n\t\t%s\n\t}\n}\n"
        for n, (body, *_) in enumerate(cls.rows):
            source.append(loop % (f"Inlined{n}", body))
            source.append(loop % (f"Called{n}", body.replace("newT(", "newTCalled(")))
        source.append("func BenchmarkLoopNoSink(b *testing.B) {\n\ti := 0\n\tfor b.Loop() {\n"
                      "\t\tnewT(i)\n\t\ti++\n\t}\n}\n")
        cls.source = "\n".join(source)

    def _check(self, version: str | None) -> None:
        got = measure_allocs(self.source, version)
        for n, (body, *figures) in enumerate(self.rows):
            with self.subTest(body=body):
                self.assertEqual((tuple(figures[:2]), tuple(figures[2:])),
                                 (got.get(f"BenchmarkInlined{n}"), got.get(f"BenchmarkCalled{n}")))
        minor = int(re.match(r"go1\.(\d+)", version or _real_go_env("GOVERSION")).group(1))
        if minor >= 26:
            self.assertEqual((0, 0), got.get("BenchmarkLoopNoSink"),
                             "`b.Loop()` without a sink no longer shows the local figure")

    def test_the_table_shows_a_sink_that_adds_an_allocation(self) -> None:
        inlined, called = {r[1:3] for r in self.rows}, {r[3:5] for r in self.rows}
        self.assertEqual(2, len(inlined), "the sinks no longer differ for the inlined call")
        self.assertEqual(1, len(called), "the sinks must agree for a call that is not inlined")

    def test_local_toolchain(self) -> None:
        self._check(None)

    def test_the_other_stamped_toolchains(self) -> None:
        section = BENCH_PATTERNS.read_text(encoding="utf-8").split("## When a Sink Changes", 1)[1]
        stamped = re.findall(r"go1\.\d+\.\d+", re.search(r"<!-- measured: (.*?) -->",
                                                         section).group(1))
        self.assertTrue(stamped)
        others = [v for v in stamped if v != _real_go_env("GOVERSION") and cached_toolchain(v)]
        if not others:
            self.skipTest(f"none of {stamped} besides the local one is in the module cache")
        for version in others:
            with self.subTest(toolchain=version):
                self._check(version)


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class RangeOverIntGateTests(unittest.TestCase):
    """`for range b.N` needs range-over-int; the doc names the version the compiler demands."""

    def test_documented_version_is_the_compilers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module r\n\ngo 1.21\n")
            (mod / "r_test.go").write_text(
                'package r\n\nimport "testing"\n\nfunc BenchmarkR(b *testing.B) {\n'
                "\tfor range b.N {\n\t}\n}\n")
            proc = _run(["go", "vet", "."], mod, docs.go_env(mod))
        self.assertNotEqual(0, proc.returncode, "range over int compiled on go 1.21")
        need = re.search(r"requires go1\.(\d+)", proc.stderr)
        self.assertIsNotNone(need, proc.stderr)
        doc = re.search(r"`for range b\.N` \(Go 1\.(\d+)\+", BENCH_PATTERNS.read_text())
        self.assertIsNotNone(doc, "the b.N row lost its version")
        self.assertEqual(need.group(1), doc.group(1),
                         f"doc says Go 1.{doc.group(1)}+, the compiler says go1.{need.group(1)}")


# ---------------------------------------------------------------------------
# Profile and UI facts, checked against the toolchain rather than restated
# ---------------------------------------------------------------------------

BLOCK_PROBE = '''package blk

import (
	"os"
	"sync"
	"testing"
	"time"
)

const pause = 300 * time.Microsecond

func sleepOnly() { time.Sleep(pause) }

func chanWait() {
	ch := make(chan int)
	go func() { time.Sleep(pause); ch <- 1 }()
	<-ch
}

func mutexWait() {
	var mu sync.Mutex
	mu.Lock()
	go func() { time.Sleep(pause); mu.Unlock() }()
	mu.Lock()
}

func wgWait() {
	var wg sync.WaitGroup
	wg.Add(1)
	go func() { time.Sleep(pause); wg.Done() }()
	wg.Wait()
}

func pipeRead(b *testing.B) {
	r, w, err := os.Pipe()
	if err != nil {
		b.Fatal(err)
	}
	defer r.Close()
	defer w.Close()
	go func() { time.Sleep(pause); _, _ = w.Write([]byte{1}) }()
	buf := make([]byte, 1)
	_, _ = r.Read(buf)
}

func BenchmarkBlockSources(b *testing.B) {
	for b.Loop() {
		sleepOnly()
		chanWait()
		mutexWait()
		wgWait()
		pipeRead(b)
	}
}
'''


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class BlockProfileClaimsTests(unittest.TestCase):
    """pprof-analysis.md's Block row and its `-blockprofilerate` comment, measured."""

    def test_what_a_block_profile_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module blk\n\ngo 1.24\n")
            (mod / "blk_test.go").write_text(BLOCK_PROBE)
            env = docs.go_env(mod)
            run = _run(["go", "test", "-run=^$", "-bench=BlockSources", "-benchtime=50x",
                        "-blockprofile", "blk.prof", "."], mod, env)
            self.assertEqual(0, run.returncode, run.stderr[-1500:])
            top = _run(["go", "tool", "pprof", "-top", "-unit=us", "-nodefraction=0",
                        "-nodecount=200", "blk.prof"], mod, env).stdout
        cum = {m.group(2): float(m.group(1)) for m in re.finditer(
            r"^\s*[\d.]+(?:us)?\s+[\d.]+%\s+[\d.]+%\s+([\d.]+)(?:us)?\s+[\d.]+%\s+blk\.(\w+)$",
            top, re.MULTILINE)}
        # Every helper waits `pause` per iteration. Each synchronization wait is recorded at
        # about that size; sleeping is not recorded at all, and the pipe read is not either —
        # closing the pipe can add a few microseconds of internal fd-lock contention under
        # pipeRead, which is why this compares sizes instead of testing for the name.
        waited = min(cum.get(f, 0.0) for f in ("chanWait", "mutexWait", "wgWait"))
        self.assertGreater(waited, 0, f"a synchronization wait was not recorded:\n{top[-2000:]}")
        self.assertNotIn("sleepOnly", cum, "time.Sleep showed up in the block profile")
        self.assertLess(cum.get("pipeRead", 0.0), waited / 100,
                        f"the pipe read's wait was recorded:\n{top[-2000:]}")
        row = next(l for l in PPROF.read_text().splitlines() if l.startswith("| Block |"))
        for word in ("channel", "`sync.Mutex`", "`WaitGroup`"):
            self.assertIn(word, row, "the Block row dropped a source the profile records")
        self.assertIn("**not** `time.Sleep`, file or network I/O", row)
        self.assertNotIn("syscall", row)

    def test_blockprofilerate_is_nanoseconds(self) -> None:
        helptext = _run(["go", "help", "testflag"], None, dict(os.environ)).stdout
        self.assertRegex(helptext, r"one blocking event every\s+n nanoseconds",
                         "go's own description of -blockprofilerate changed; re-check the doc")
        text = PPROF.read_text()
        self.assertRegex(text, r"-blockprofilerate is in NANOSECONDS")
        self.assertNotRegex(text, r"(?i)sample 1 blocking event in \d+")


class FlameGraphOrientationTests(unittest.TestCase):
    """The docs say pprof's web flame graph puts the root at the top. Check pprof itself."""

    def test_pprof_source_draws_callees_downward_from_a_top_root(self) -> None:
        if not HAVE_GO:
            self.skipTest("go toolchain not installed")
        goroot = _real_go_env("GOROOT")
        js = (Path(goroot) / "src/cmd/vendor/github.com/google/pprof/internal/driver/html"
              / "stacks.js")
        if not js.exists():
            self.skipTest(f"no vendored pprof stacks.js under {goroot}")
        src = js.read_text(encoding="utf-8")
        self.assertRegex(src, r"renderStacks\(0, xscale, x, y, places, \+1\);\s*// Callees")
        self.assertIn("zero is at top", src)

    def test_docs_state_the_same_orientation(self) -> None:
        for path in (PPROF, docs.SKILL_MD):
            with self.subTest(doc=path.name):
                text = " ".join(path.read_text().split())
                self.assertIn("root is at the **top**", text)
                self.assertNotIn("Bottom = entry point", text)
                self.assertNotIn("flat tops", text)


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class ShardIndexTests(unittest.TestCase):
    """optimization-patterns.md §6: the shard index must stay in range where `int` is 32 bits.

    The host is 64-bit, so the documented function is compiled with `int` rewritten to `int32`
    — exactly the type `int` is on 386, arm and mips — and driven over 10 000 keys.
    """

    def _block(self) -> str:
        blocks = re.findall(r"```go\n(.*?)```", OPT.read_text(), re.DOTALL)
        return next(b for b in blocks if "type ShardedCache" in b)

    def _run_as_32bit(self, block: str):
        fn = re.search(r"func \(c \*ShardedCache\) shard.*?\n}", block, re.DOTALL).group(0)
        block = block.replace(fn, re.sub(r"\bint\b", "int32", fn))
        main = ('package main\n\nimport (\n\t"fmt"\n\t"hash/fnv"\n\t"os"\n\t"sync"\n)\n\n'
                "var _ sync.Mutex\n\n" + block +
                '\nfunc main() {\n\tc := &ShardedCache{}\n\tfor i := 0; i < 10000; i++ {\n'
                '\t\tif s := c.shard(fmt.Sprintf("key-%d", i)); s < 0 || s >= numShards {\n'
                '\t\t\tfmt.Println("out of range:", i, s)\n\t\t\tos.Exit(1)\n\t\t}\n\t}\n'
                '\t_ = fnv.New32a\n}\n')
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module shard\n\ngo 1.24\n")
            (mod / "main.go").write_text(main)
            return _run(["go", "run", "."], mod, docs.go_env(mod))

    def test_documented_shard_stays_in_range_on_32_bit(self) -> None:
        proc = self._run_as_32bit(self._block())
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr[-800:])

    def test_the_shipped_expression_fails_this_check(self) -> None:
        shipped = self._block().replace("int(h.Sum32() % numShards)",
                                        "int(h.Sum32()) % numShards")
        self.assertNotEqual(0, self._run_as_32bit(shipped).returncode,
                            "the 32-bit simulation no longer catches the negative index")


@unittest.skipUnless(HAVE_GO, "go toolchain not installed")
class PoolRecipeTests(unittest.TestCase):
    """optimization-patterns.md §1, executed: the copy it returns is independent of the pooled
    buffer, and an oversized buffer is not put back (the `maxPooled` cap)."""

    TEST = """package pool

import (
	"bytes"
	"testing"
)

func TestRecipe(t *testing.T) {
	in := []byte("hello")
	out := process(in)
	if !bytes.Equal(out, in) {
		t.Fatalf("process returned %q", out)
	}
	big := make([]byte, 4*maxPooled)
	process(big)
	if b := bufPool.Get().(*bytes.Buffer); b.Cap() > maxPooled {
		t.Fatalf("an oversized buffer (cap %d) went back into the pool", b.Cap())
	}
}
"""

    def _run(self, block: str):
        with tempfile.TemporaryDirectory() as tmp:
            mod = Path(tmp)
            (mod / "go.mod").write_text("module pool\n\ngo 1.24\n")
            (mod / "pool.go").write_text('package pool\n\nimport (\n\t"bytes"\n\t"sync"\n)\n\n'
                                         + block)
            (mod / "pool_test.go").write_text(self.TEST)
            return _run(["go", "test", "-count=1", "."], mod, docs.go_env(mod))

    def _block(self) -> str:
        blocks = re.findall(r"```go\n(.*?)```", OPT.read_text(), re.DOTALL)
        return next(b for b in blocks if "sync.Pool{" in b)

    def test_recipe_runs_and_caps_the_pool(self) -> None:
        proc = self._run(self._block())
        self.assertEqual(0, proc.returncode, proc.stdout[-1500:] + proc.stderr[-800:])

    def test_an_uncapped_recipe_fails_this_check(self) -> None:
        uncapped = re.sub(r"if buf\.Cap\(\) <= maxPooled \{\s*bufPool\.Put\(buf\)\s*\}",
                          "bufPool.Put(buf)", self._block())
        self.assertNotEqual(uncapped, self._block(), "the cap check was not found to remove")
        self.assertNotEqual(0, self._run(uncapped).returncode,
                            "dropping the cap no longer fails; the test cannot see the leak")


class ArithmeticAndAttributionTests(unittest.TestCase):

    def test_throughput_line_is_consistent(self) -> None:
        text = BENCH_PATTERNS.read_text()
        size = re.search(r"data := makePayload\((\d+) \* (\d+)\)", text)
        line = re.search(r"BenchmarkCompress-\d+\s+\d+\s+(\d+) ns/op\s+([\d.]+) MB/s", text)
        self.assertIsNotNone(size)
        self.assertIsNotNone(line)
        nbytes = int(size.group(1)) * int(size.group(2))
        # testing.BenchmarkResult: MB/s = bytes/op / (ns/op) * 1e3, printed with %.2f
        self.assertEqual(f"{nbytes / int(line.group(1)) * 1e3:.2f}", line.group(2))

    def test_pool_cap_is_attributed_to_code_that_has_it(self) -> None:
        text = OPT.read_text()
        self.assertIn("fmt/print.go", text)
        self.assertNotIn("encoding/json's encoder pool", text)
        if HAVE_GO:
            src = Path(_real_go_env("GOROOT")) / "src" / "fmt" / "print.go"
            if src.exists():
                self.assertIn("cap(p.buf) > 64*1024", src.read_text(),
                              "fmt no longer caps its pool at 64 KiB; fix the attribution")


if __name__ == "__main__":
    unittest.main()
