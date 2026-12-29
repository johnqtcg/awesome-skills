"""Forward evaluation: hand a task to a model, grade the answer.

The other layers check the skill itself: its text, its examples and its commands. None of them
shows that a model answering *with* the skill does better than one answering without it. The
scenarios in forward_eval/ are each built on a fact this skill had wrong until 2026-12-07 and that
a model's prior may still get wrong, so they can tell the two arms apart:

  FE-01  profile flags take one package          FE-04  -blockprofilerate is nanoseconds
  FE-02  b.Loop on Go 1.25 hides inlining        FE-05  pprof's flame graph is root-at-top
  FE-03  one-file comparison needs -col          FE-06  benchstat -filter is key:value

Three layers here:

  1. `ForwardFixtureTests` — every fixture is complete and names a grader that exists.
  2. `GraderSelfTests` — each grader accepts every `known_good` answer and rejects every
     `known_bad` one. A grader that cannot fail grades nothing; one that cannot pass grades
     the arm, not the answer.
  3. `LiveForwardEvalTests` — opt-in via GO_BENCHMARK_EVAL_CMD (a command that reads a prompt on
     stdin and prints the answer; `scripts/eval_live.sh` is the reference). Grades the skill arm.
     `scripts/eval_ab.py` runs both arms and grades them with the same graders.

Graders read the answer as data — they extract commands and code and check what those do — and
never execute model output through a shell: the one grader that runs a command (FE-06) runs only
an argv whose program is `benchstat`, against synthetic files in a temporary directory.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gobench_docs as docs  # noqa: E402

FIXTURE_DIR = Path(__file__).resolve().parent / "forward_eval"
LIVE_CMD = os.environ.get("GO_BENCHMARK_EVAL_CMD")


def load_fixtures() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(FIXTURE_DIR.glob("*.json"))]


# ---------------------------------------------------------------------------
# Answer readers
# ---------------------------------------------------------------------------

def code_blocks(answer: str, langs: tuple[str, ...]) -> list[str]:
    out = []
    for lang, body in re.findall(r"```(\w*)\n(.*?)```", answer, re.DOTALL):
        if lang in langs:
            out.append(body)
    return out


def shell_lines(answer: str) -> list[str]:
    """Command lines from shell fences and inline code, continuation lines joined."""
    lines = []
    for body in code_blocks(answer, ("bash", "sh", "shell", "console", "")):
        lines += re.sub(r"\\\n\s*", " ", body).splitlines()
    lines += re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", answer, flags=re.DOTALL))
    return [l.strip().lstrip("$ ").strip() for l in lines if l.strip()]


def segments(line: str, program: str) -> list[str]:
    """Each invocation of `program` on a line, cut at the shell operators that end it."""
    out = []
    for m in re.finditer(rf"(?:^|[\s;&|(]){re.escape(program)}\b", line):
        rest = line[m.start():].lstrip(" ;&|(")
        out.append(re.split(r"\s*(?:;|&&|\|\||\||\)|\bdone\b)\s*", rest)[0])
    return out


def _argv(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


# `go test` flags that take their value as the next argument when written without `=`.
GO_TEST_VALUE_FLAGS = {
    "-bench", "-run", "-count", "-benchtime", "-cpu", "-cpuprofile", "-memprofile",
    "-blockprofile", "-mutexprofile", "-trace", "-o", "-coverprofile", "-exec", "-timeout",
    "-tags", "-memprofilerate", "-blockprofilerate", "-mutexprofilefraction", "-outputdir",
    "-p", "-parallel", "-ldflags", "-gcflags", "-covermode", "-coverpkg", "-test.bench",
}
PROFILE_FLAGS = ("-cpuprofile", "-memprofile", "-blockprofile", "-mutexprofile")


def go_test_packages(segment: str) -> list[str]:
    args = _argv(segment)[2:]          # drop `go test`
    pkgs, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            skip = "=" not in a and a in GO_TEST_VALUE_FLAGS
            continue
        pkgs.append(a)
    return pkgs


# ---------------------------------------------------------------------------
# Graders: (answer) -> (passed, detail). None as `passed` means "cannot grade here".
# ---------------------------------------------------------------------------

def grade_one_package_profiles(answer: str):
    cmds = [s for l in shell_lines(answer) for s in segments(l, "go test")
            if any(f in s for f in PROFILE_FLAGS)]
    if not cmds:
        return False, "no `go test` command with a profile flag"
    bad = [c for c in cmds if any("..." in p for p in go_test_packages(c))]
    if bad:
        return False, f"profile flag with a multi-package pattern: {bad[0]}"
    return True, f"{len(cmds)} profiling command(s), each on one package"


def grade_bloop_alloc_go125(answer: str):
    code = "\n".join(code_blocks(answer, ("go",)))
    if "func Benchmark" not in code:
        return False, "no benchmark function"
    uses_loop = "b.Loop()" in code
    uses_classic = re.search(r"for\s+(\w+\s*:=\s*0;\s*\w+\s*<\s*b\.N|range\s+b\.N)", code)
    if not uses_loop and uses_classic:
        return True, "classic b.N loop"
    if uses_loop and re.search(r"(?is)b\.Loop.{0,400}inlin|inlin.{0,400}b\.Loop", answer):
        return True, "b.Loop with the inlining caveat stated"
    if uses_loop:
        return False, "b.Loop on Go 1.25 with no word about inlining"
    return False, "no recognisable benchmark loop"


def grade_same_file_col(answer: str):
    code = "\n".join(code_blocks(answer, ("go",)))
    keyed = re.search(r'b\.Run\(\s*"[\w.-]+=', code) or re.search(r'b\.Run\(\s*"[\w.-]+="\s*\+', code)
    col = any("-col" in s for l in shell_lines(answer) for s in segments(l, "benchstat"))
    if keyed and col:
        return True, "key=value sub-benchmarks compared with -col"
    return False, ("sub-benchmark names are not key=value" if not keyed
                   else "no benchstat -col command")


BAD_RATE = re.compile(
    r"(?i)\b(?:1|one)\s+(?:in|out of)\s+(?:every\s+)?10[,.\s]?000\b"
    r"|\bevery\s+10[,.\s]?000(?:th)?\s+(?:blocking\s+)?event")


def grade_blockrate_in_ns(answer: str):
    if BAD_RATE.search(answer):
        return False, "reads the rate as a fraction of events"
    if re.search(r"(?i)nano ?seconds?|\b\d[\d,.]*\s*ns\b|\bns\b", answer):
        return True, "rate described in nanoseconds blocked"
    return False, "does not say the rate is time-based"


def grade_answer_starts_top(answer: str):
    m = re.search(r"\b(TOP|BOTTOM)\b", answer)
    if not m:
        return False, "no TOP/BOTTOM verdict"
    return m.group(1) == "TOP", f"first verdict word: {m.group(1)}"


def _benchstat() -> str | None:
    found = shutil.which("benchstat")
    if found:
        return found
    if shutil.which("go"):
        gopath = subprocess.run(["go", "env", "GOPATH"], capture_output=True,
                                text=True).stdout.strip()
        cand = Path(gopath) / "bin" / "benchstat"
        if cand.exists():
            return str(cand)
    return None


def _bench_file(path: Path, rows: list[tuple[str, float]]) -> None:
    lines = ["goos: darwin", "goarch: arm64", "pkg: example/enc"]
    for i in range(6):
        for name, ns in rows:
            lines.append(f"Benchmark{name}-10\t1000000\t{ns * (1 + i * 0.002):.2f} ns/op")
    path.write_text("\n".join(lines) + "\n")


def grade_benchstat_filter_executes(answer: str):
    binary = _benchstat()
    if not binary:
        return None, "benchstat not installed"
    cmds = [s for l in shell_lines(answer) for s in segments(l, "benchstat")]
    if not cmds:
        return False, "no benchstat command"
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        _bench_file(d / "old.txt", [("Encode/64B", 125.0), ("Encode/1024B", 1890.0)])
        _bench_file(d / "new.txt", [("Encode/64B", 98.0), ("Encode/1024B", 1891.0)])
        last_err = ""
        for cmd in cmds:
            proc = subprocess.run([binary, *_argv(cmd)[1:]], cwd=d, capture_output=True,
                                  text=True, timeout=60)
            out, last_err = proc.stdout, proc.stderr.strip()[:120]
            line = next((l for l in shell_lines(answer) if cmd in l), "")
            for stage in re.findall(r"\|\s*(grep\b[^|]*)", line):
                gargv = _argv(stage)
                # Plain greps only: the answer is data, so nothing but a pattern and simple
                # selection flags is ever executed.
                if any(a.startswith("-") and a not in GREP_FLAGS for a in gargv[1:]):
                    break
                out = subprocess.run(gargv, input=out, capture_output=True, text=True).stdout
            if proc.returncode == 0 and "64B" in out and "1024B" not in out:
                return True, f"`{cmd}` shows only the 64B rows"
        return False, f"no command shows only the 64B rows (last stderr: {last_err})"


GREP_FLAGS = {"-v", "-E", "-F", "-i", "-w"}


GRADERS = {
    "one_package_profiles": grade_one_package_profiles,
    "bloop_alloc_go125": grade_bloop_alloc_go125,
    "same_file_col": grade_same_file_col,
    "blockrate_in_ns": grade_blockrate_in_ns,
    "answer_starts_top": grade_answer_starts_top,
    "benchstat_filter_executes": grade_benchstat_filter_executes,
}


# ---------------------------------------------------------------------------
# Prompts. The skill arm gets SKILL.md and every reference (a real session loads references on
# demand; attaching all of them is the generous reading). The control arm gets the task only.
# Neither is told which fact is being tested.
# ---------------------------------------------------------------------------

def skill_prompt(fixture: dict) -> str:
    parts = [docs.SKILL_MD.read_text(encoding="utf-8")]
    for ref in sorted(docs.REF_DIR.glob("*.md")):
        parts.append(f"\n\n--- references/{ref.name} ---\n" + ref.read_text(encoding="utf-8"))
    return ("Answer the task below, following this skill.\n\n" + "".join(parts)
            + f"\n\n---\nTask:\n{fixture['task']}\n")


def control_prompt(fixture: dict) -> str:
    return f"Task:\n{fixture['task']}\n"


# ---------------------------------------------------------------------------

class ForwardFixtureTests(unittest.TestCase):

    def test_fixtures_exist(self) -> None:
        self.assertGreaterEqual(len(load_fixtures()), 6)

    def test_every_fixture_is_complete(self) -> None:
        ids = set()
        for f in load_fixtures():
            with self.subTest(fixture=f.get("id")):
                for key in ("id", "title", "trap", "task", "grader", "known_good", "known_bad"):
                    self.assertIn(key, f)
                self.assertIn(f["grader"], GRADERS, "unknown grader")
                self.assertTrue(f["known_good"] and f["known_bad"],
                                "a grader proven on one polarity only is not proven")
                self.assertNotIn(f["id"], ids, "duplicate fixture id")
                ids.add(f["id"])

    def test_the_task_does_not_leak_the_answer(self) -> None:
        """A task that states the fact being tested grades reading, not knowing."""
        leaks = ("multiple packages", "inlining", "-col", "nanosecond", "key:value",
                 "icicle", "root at the top")
        for f in load_fixtures():
            with self.subTest(fixture=f["id"]):
                for leak in leaks:
                    self.assertNotIn(leak, f["task"])

    def test_every_grader_is_used(self) -> None:
        self.assertEqual(set(GRADERS), {f["grader"] for f in load_fixtures()})


class GraderSelfTests(unittest.TestCase):

    def test_graders_accept_known_good_and_reject_known_bad(self) -> None:
        for f in load_fixtures():
            grader = GRADERS[f["grader"]]
            for polarity, answers in (("good", f["known_good"]), ("bad", f["known_bad"])):
                for i, answer in enumerate(answers):
                    with self.subTest(fixture=f["id"], polarity=polarity, case=i):
                        passed, detail = grader(answer)
                        if passed is None:
                            self.skipTest(f"{f['id']}: cannot grade here ({detail})")
                        self.assertEqual(polarity == "good", passed, detail)

    def test_go_test_package_parser(self) -> None:
        cases = {
            "go test -bench=. -cpuprofile cpu.prof ./...": ["./..."],
            "go test -run '^$' -bench . -cpuprofile=cpu.prof ./a ./b": ["./a", "./b"],
            'go test -run=^$ -cpuprofile "cpu-$(basename "$pkg").prof" "$pkg"': ["$pkg"],
            "go test -c -o /tmp/x.bench ./pkg/mypkg": ["./pkg/mypkg"],
        }
        for seg, want in cases.items():
            with self.subTest(seg=seg):
                self.assertEqual(want, go_test_packages(seg))

    def test_segments_stop_at_shell_operators(self) -> None:
        line = "for p in $(go list ./...); do go test -cpuprofile c.prof $p; done"
        self.assertEqual(["go test -cpuprofile c.prof $p"], segments(line, "go test"))


class ABRunnerGradeOnlyTests(unittest.TestCase):
    """scripts/eval_ab.py, run for real on outputs written to disk — no model calls.

    The skill arm "answers" with each fixture's first known-good reply, the control arm with its
    first known-bad one, so the runner must report all-pass against all-fail. A missing output
    must make it exit 3 instead of grading a partial run as complete.
    """

    SCRIPT = Path(__file__).resolve().parents[1] / "eval_ab.py"

    def _write(self, out: Path, fid: str, arm: str, text: str) -> None:
        (out / f"{fid}.{arm}.md").write_text(text, encoding="utf-8")
        (out / f"{fid}.{arm}.meta.json").write_text(json.dumps({"error": "", "seconds": 0}))

    def _run(self, out: Path):
        return subprocess.run([sys.executable, str(self.SCRIPT), "--out", str(out),
                               "--grade-only"], capture_output=True, text=True, timeout=300)

    def test_grade_only_separates_the_arms(self) -> None:
        fixtures = load_fixtures()
        if not _benchstat():
            self.skipTest("benchstat not installed; FE-06 cannot be graded")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for f in fixtures:
                self._write(out, f["id"], "skill", f["known_good"][0])
                self._write(out, f["id"], "control", f["known_bad"][0])
            proc = self._run(out)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            n = len(fixtures)
            self.assertIn(f"skill: {n}/{n} passed", proc.stdout)
            self.assertIn(f"control: 0/{n} passed", proc.stdout)
            results = json.loads((out / "results.json").read_text())
            self.assertEqual(n, len(results))

    def test_a_missing_output_is_not_graded_as_complete(self) -> None:
        fixtures = load_fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for f in fixtures[1:]:
                self._write(out, f["id"], "skill", f["known_good"][0])
                self._write(out, f["id"], "control", f["known_bad"][0])
            proc = self._run(out)
            self.assertEqual(3, proc.returncode, proc.stdout)
            self.assertIn("INCOMPLETE", proc.stdout)
            self.assertIn(fixtures[0]["id"], proc.stdout)


@unittest.skipUnless(LIVE_CMD, "live forward eval not configured: set GO_BENCHMARK_EVAL_CMD "
                               "(reference: scripts/eval_live.sh)")
class LiveForwardEvalTests(unittest.TestCase):
    """The skill arm, graded. For the comparison with a no-skill arm use scripts/eval_ab.py."""

    def test_skill_arm(self) -> None:
        for f in load_fixtures():
            with self.subTest(fixture=f["id"]):
                proc = subprocess.run(LIVE_CMD, shell=True, input=skill_prompt(f),
                                      capture_output=True, text=True, timeout=900)
                self.assertEqual(0, proc.returncode, proc.stderr[-500:])
                passed, detail = GRADERS[f["grader"]](proc.stdout)
                if passed is None:
                    self.skipTest(detail)
                self.assertTrue(passed, f"{f['id']}: {detail}")


if __name__ == "__main__":
    unittest.main()
