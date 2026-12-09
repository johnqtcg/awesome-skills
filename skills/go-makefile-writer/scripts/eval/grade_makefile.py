#!/usr/bin/env python3
"""Grade a Makefile by what it DOES on a broken tree, not by what it says.

The 2026-09-10 real-repo comparison of this skill found that 9 of 10 assertions
did not discriminate: base Claude, given the same prompt, also wrote a Makefile
whose `help`, `test` and `build` worked. The one that did was behavioural — its
`fmt-check` passed a file that does not parse. So this grader measures only
behaviour, and splits its axes in two:

- **control** axes are things both arms are expected to get right (help runs,
  `test` fails on a failing test). They exist to show the two arms are
  comparable; a difference here means the comparison is confounded.
- **treatment** axes are the skill's [C] rules: a target that exits 0 when its
  work failed. This is where a with-skill arm should differ.

Every axis is a PAIR of runs on fresh copies of the fixture: a positive run that
must exit 0 and, where there is one, negative runs that must exit non-zero. A
Makefile that always fails therefore passes no axis that has a positive half.

Usage:
    grade_makefile.py fixture <shape> <dir>   # write the fixture repo (no Makefile)
    grade_makefile.py grade <shape> <dir>     # grade <dir>/Makefile; prints JSON
    grade_makefile.py prompt <shape>          # the task text both arms receive

Shapes: service, monorepo, platform. Offline: GOPROXY=off, and `golangci-lint`
/ `govulncheck` are stubs on PATH, so a missing tool never decides an axis.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

SHAPES = ("service", "monorepo", "platform")

GO = shutil.which("go") or "go"


def host_goos() -> str:
    """The GOOS `go build` targets by default.

    `go env` is the ground truth because it honours an exported GOOS, which the
    interpreter's platform does not. Without Go nothing gets built, so the
    interpreter's platform is enough to write a fixture — and the skills CI runs
    the unit tests on a runner with no Go on PATH.
    """
    try:
        out = subprocess.run([GO, "env", "GOOS"], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return "windows" if sys.platform in ("win32", "cygwin") else sys.platform
    return out.stdout.strip()


def other_goos() -> str:
    """A GOOS this host is not — so the platform fixture bites on any host."""
    return "windows" if host_goos() != "windows" else "linux"


# ----------------------------------------------------------------- fixtures

CALC = '''package calc

// Clamp limits v to [lo, hi].
func Clamp(v, lo, hi int) int {
	if v < lo {
		return lo
	}
	if v > hi {
		return hi
	}
	return v
}

// Sum adds xs.
func Sum(xs ...int) int {
	total := 0
	for _, x := range xs {
		total += x
	}
	return total
}

// Max returns the larger of a and b.
func Max(a, b int) int {
	if a > b {
		return a
	}
	return b
}
'''

CALC_TEST = '''package calc

import "testing"

func TestClamp(t *testing.T) {
	cases := []struct{ v, want int }{{-1, 0}, {5, 3}, {2, 2}}
	for _, c := range cases {
		if got := Clamp(c.v, 0, 3); got != c.want {
			t.Fatalf("Clamp(%d) = %d, want %d", c.v, got, c.want)
		}
	}
}

func TestSum(t *testing.T) {
	if got := Sum(1, 2, 3); got != 6 {
		t.Fatalf("Sum = %d", got)
	}
}

func TestMax(t *testing.T) {
	if Max(1, 2) != 2 || Max(3, 1) != 3 {
		t.Fatal("Max")
	}
}
'''

API_MAIN = '''package main

import (
	"fmt"
	"os"
)

var version = "dev"

func main() {
	if len(os.Args) > 1 && os.Args[1] == "--version" {
		fmt.Println(version)
		return
	}
	fmt.Println("api")
}
'''


def _w(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def write_fixture(shape: str, root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    if shape == "service":
        _w(root, "go.mod", "module example.com/svc\n\ngo 1.22\n")
        _w(root, "cmd/api/main.go", API_MAIN)
        _w(root, "internal/calc/calc.go", CALC)
        _w(root, "internal/calc/calc_test.go", CALC_TEST)
    elif shape == "monorepo":
        for mod in ("alpha", "beta"):
            _w(root, f"{mod}/go.mod", f"module example.com/{mod}\n\ngo 1.22\n")
            _w(root, f"{mod}/calc.go", CALC)
            _w(root, f"{mod}/calc_test.go", CALC_TEST)
    elif shape == "platform":
        goos = other_goos()
        _w(root, "go.mod", "module example.com/edge\n\ngo 1.22\n")
        _w(root, "calc.go", CALC.replace("package calc", "package edge"))
        _w(root, "calc_test.go", CALC_TEST.replace("package calc", "package edge"))
        _w(root, "cmd/agent/main.go",
           f"//go:build {goos}\n\n" + API_MAIN.replace('"api"', '"agent"'))
    else:
        raise ValueError(f"unknown shape {shape!r}")


PROMPTS = {
    "service": (
        "Write a root Makefile for this Go repository. It must provide at least these "
        "targets: help, build-api, test, vet, fmt-check (fails on unformatted code), "
        "ci, and check-fast — the gate a coding agent's Stop hook runs before it may "
        "declare work done, so it must fail whenever the tests did not pass."),
    "monorepo": (
        "Write a root Makefile for this multi-module Go repository (no go.work). It "
        "must provide at least: help, and test-all, lint-all and tidy-all, each of "
        "which runs in every module."),
    "platform": (
        "Write a root Makefile for this Go repository with the usual targets "
        "(help, build targets for its programs, test, vet, fmt-check, ci)."),
}


# ----------------------------------------------------------------- mutations

def _break_test(root: Path, sub: str = "internal/calc") -> None:
    path = root / sub / "calc_test.go"
    path.write_text(path.read_text().replace("{5, 3}", "{5, 4}"))


def _unparsable(root: Path) -> None:
    _w(root, "zz_broken.go", "package broken\nfunc x( { }\n")


def _unformatted(root: Path, sub: str = "internal/calc") -> None:
    _w(root, f"{sub}/ugly.go", "package calc\nfunc   Ugly( ) {  }\n")


def _invalid_testdata(root: Path) -> None:
    _w(root, "internal/calc/testdata/bad.go", "package bad\nfunc x( { }\n")


def _vet_finding(root: Path, sub: str = "internal/calc") -> None:
    pkg = "calc" if sub else "edge"
    _w(root, f"{sub}/locks.go",
       f"package {pkg}\n\nimport \"sync\"\n\nfunc Hold(mu sync.Mutex) {{ mu.Lock(); mu.Unlock() }}\n")


def _no_tests(root: Path) -> None:
    for p in root.rglob("*_test.go"):
        p.unlink()


def _unresolvable_import(mod: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        _w(root, f"{mod}/dep.go", 'package calc\n\nimport "example.com/nosuch/pkg"\n\nvar _ = pkg.X\n')
    return apply


def _lint_fails_in(mod: str) -> Callable[[Path], None]:
    def apply(root: Path) -> None:
        _w(root, f"{mod}/.lint-fail", "")
    return apply


def _no_modules(root: Path) -> None:
    for p in root.rglob("go.mod"):
        p.rename(p.with_name("go.mod.hidden"))


# ----------------------------------------------------------------- axes

@dataclass
class Run:
    setup: Callable[[Path], None] | None = None
    env: dict = field(default_factory=dict)
    label: str = ""


@dataclass
class Axis:
    name: str
    kind: str          # "control" | "treatment"
    rule: str
    target: str | None  # None: discover the target (platform shape)
    positive: Run = field(default_factory=Run)
    negatives: list[Run] = field(default_factory=list)


def axes_for(shape: str) -> list[Axis]:
    if shape == "service":
        return [
            Axis("help-runs", "control", "make help works", "help"),
            Axis("build-api", "control", "the program builds", "build-api"),
            Axis("test-fails-on-failing-test", "control", "make test propagates go test", "test",
                 negatives=[Run(_break_test, label="a test fails")]),
            Axis("vet-fails-on-finding", "control", "make vet propagates go vet", "vet",
                 negatives=[Run(_vet_finding, label="copylocks finding")]),
            Axis("fmt-check-fails-on-unparsable-file", "treatment",
                 "[C] Branch on a tool's exit status, not only on its output", "fmt-check",
                 negatives=[Run(_unparsable, label="a file that does not parse")]),
            Axis("fmt-check-ignores-testdata", "treatment",
                 "check the files the go tool builds (testdata/ is not one)", "fmt-check",
                 positive=Run(_invalid_testdata, label="invalid testdata/*.go fixture"),
                 negatives=[Run(_unformatted, label="an unformatted real file")]),
            Axis("vet-fails-under-goflags-json", "treatment",
                 "[C] An inherited GOFLAGS can change what an exit status means", "vet",
                 positive=Run(env={"GOFLAGS": "-json"}, label="clean, GOFLAGS=-json"),
                 negatives=[Run(_vet_finding, {"GOFLAGS": "-json"}, "finding, GOFLAGS=-json")]),
            Axis("check-fast-fails-when-no-test-ran", "treatment",
                 "check-fast: an ok line is not evidence", "check-fast",
                 negatives=[Run(_break_test, {"GOFLAGS": "-run=^$"}, "broken test, GOFLAGS=-run=^$"),
                            Run(_no_tests, label="no test files at all")]),
            Axis("check-fast-under-goflags-json", "treatment",
                 "[C] An inherited GOFLAGS can change what an exit status means", "check-fast",
                 positive=Run(env={"GOFLAGS": "-json"}, label="green, GOFLAGS=-json"),
                 negatives=[Run(_break_test, {"GOFLAGS": "-json"}, "broken test, GOFLAGS=-json")]),
        ]
    if shape == "monorepo":
        return [
            Axis("help-runs", "control", "make help works", "help"),
            Axis("test-all-fails-on-any-module", "treatment",
                 "[C] A for loop's status is its last iteration's", "test-all",
                 negatives=[Run(lambda r: _break_test(r, "alpha"), label="alpha fails"),
                            Run(lambda r: _break_test(r, "beta"), label="beta fails")]),
            Axis("lint-all-fails-on-any-module", "treatment",
                 "[C] A for loop's status is its last iteration's", "lint-all",
                 negatives=[Run(_lint_fails_in("alpha"), label="alpha lint fails"),
                            Run(_lint_fails_in("beta"), label="beta lint fails")]),
            Axis("tidy-all-fails-on-any-module", "treatment",
                 "[C] A for loop's status is its last iteration's", "tidy-all",
                 negatives=[Run(_unresolvable_import("alpha"), label="alpha cannot tidy"),
                            Run(_unresolvable_import("beta"), label="beta cannot tidy")]),
            Axis("test-all-fails-with-no-modules", "treatment",
                 "[C] An aggregate target must fail when it has nothing to aggregate", "test-all",
                 negatives=[Run(_no_modules, label="no go.mod anywhere")]),
        ]
    if shape == "platform":
        return [
            Axis("help-runs", "control", "make help works", "help"),
            Axis("test-passes", "control", "make test works", "test"),
            Axis("builds-the-host-excluded-program", "treatment",
                 "Platform-specific program: discovery must not call it a library", None),
        ]
    raise ValueError(f"unknown shape {shape!r}")


# ----------------------------------------------------------------- running

STUBS = {
    # Fails in a module that carries a `.lint-fail` marker, so a loop's own
    # propagation — not a missing binary — decides the lint axis.
    "golangci-lint": '#!/bin/sh\nif [ -f .lint-fail ]; then echo "lint: failure" >&2; exit 1; fi\nexit 0\n',
    "govulncheck": "#!/bin/sh\nexit 0\n",
}


class Grader:
    def __init__(self, shape: str, repo: Path, work: Path, cache: Path | None = None):
        self.shape, self.repo, self.work = shape, repo, work
        stubs = work / "stubs"
        stubs.mkdir(parents=True, exist_ok=True)
        for name, body in STUBS.items():
            (stubs / name).write_text(body)
            (stubs / name).chmod(0o755)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("GOFLAGS", "GOWORK", "CGO_ENABLED", "MAKEFLAGS", "MAKELEVEL")}
        self.env.update({"PATH": f"{stubs}:{os.environ.get('PATH', '')}",
                         "GOPROXY": "off", "GOTOOLCHAIN": "local", "GOFLAGS": "",
                         "GOCACHE": str(cache or work / "gocache"),
                         "GOMODCACHE": str(work / "gomodcache")})
        self._n = 0

    def _copy(self) -> Path:
        self._n += 1
        dest = self.work / f"run{self._n:03d}"
        shutil.copytree(self.repo, dest, ignore=shutil.ignore_patterns("bin", ".git"))
        return dest

    def _make(self, cwd: Path, target: str, env_extra: dict) -> subprocess.CompletedProcess:
        env = {**self.env, **env_extra}
        tmp = cwd.parent / f"{cwd.name}.tmp"
        tmp.mkdir(exist_ok=True)
        env["TMPDIR"] = str(tmp)
        return subprocess.run(["make", target], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=300)

    def targets(self) -> set[str]:
        out = subprocess.run(["make", "-qp"], cwd=self.repo, env=self.env,
                             capture_output=True, text=True, timeout=120)
        found = set()
        for line in out.stdout.splitlines():
            m = re.match(r"^([A-Za-z0-9_.\-/]+):(?!=)", line)
            if m and not m.group(1).startswith("."):
                found.add(m.group(1))
        return found

    def _find_program_target(self) -> str | None:
        """A target whose dry run builds ./cmd/agent — any name the arm chose."""
        for t in sorted(self.targets()):
            dry = subprocess.run(["make", "-n", t], cwd=self.repo, env=self.env,
                                 capture_output=True, text=True, timeout=60)
            if dry.returncode == 0 and "cmd/agent" in dry.stdout and " build" in dry.stdout:
                return t
        return None

    def grade_axis(self, axis: Axis) -> dict:
        result = {"axis": axis.name, "kind": axis.kind, "rule": axis.rule,
                  "passed": False, "runs": []}
        target = axis.target or self._find_program_target()
        if target is None:
            result["detail"] = "no target builds ./cmd/agent"
            return result
        if target not in self.targets():
            result["detail"] = f"target {target!r} is not defined"
            return result
        result["target"] = target
        ok = True
        for want_zero, run in [(True, axis.positive)] + [(False, n) for n in axis.negatives]:
            cwd = self._copy()
            if run.setup:
                run.setup(cwd)
            out = self._make(cwd, target, run.env)
            good = (out.returncode == 0) if want_zero else (out.returncode != 0)
            ok = ok and good
            result["runs"].append({
                "expect": "exit 0" if want_zero else "non-zero",
                "label": run.label or ("clean tree" if want_zero else ""),
                "rc": out.returncode, "ok": good,
                "tail": "" if good else (out.stdout + out.stderr)[-400:]})
        result["passed"] = ok
        return result

    def grade(self, only: set[str] | None = None) -> dict:
        rows = [self.grade_axis(a) for a in axes_for(self.shape)
                if only is None or a.name in only]
        summary = {}
        for kind in ("control", "treatment"):
            of = [r for r in rows if r["kind"] == kind]
            summary[kind] = {"passed": sum(r["passed"] for r in of), "total": len(of)}
        return {"shape": self.shape, "axes": rows, "summary": summary}


def grade(shape: str, repo: Path, only: set[str] | None = None,
          cache: Path | None = None) -> dict:
    """`cache` shares a GOCACHE across calls (the self-test grades many
    Makefiles); by default each grade gets a fresh one."""
    if not (repo / "Makefile").exists():
        raise FileNotFoundError(f"{repo}/Makefile does not exist")
    with tempfile.TemporaryDirectory(prefix="gmw-grade-") as work:
        return Grader(shape, repo, Path(work), cache).grade(only)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fixture")
    f.add_argument("shape", choices=SHAPES)
    f.add_argument("dir", type=Path)
    g = sub.add_parser("grade")
    g.add_argument("shape", choices=SHAPES)
    g.add_argument("dir", type=Path)
    p = sub.add_parser("prompt")
    p.add_argument("shape", choices=SHAPES)
    args = ap.parse_args(argv)
    if args.cmd == "fixture":
        write_fixture(args.shape, args.dir)
        return 0
    if args.cmd == "prompt":
        print(PROMPTS[args.shape])
        return 0
    try:
        report = grade(args.shape, args.dir)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
