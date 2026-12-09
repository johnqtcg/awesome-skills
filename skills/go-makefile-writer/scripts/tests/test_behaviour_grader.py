"""Grade the grader before anyone trusts what it says about a model's Makefile.

`scripts/eval/grade_makefile.py` is how a with-skill / without-skill comparison
of this skill is scored. A grader that cannot fail measures nothing, and one
whose axes all fire on the same defect measures one thing N times. So:

1. the skill's OWN assets — simple-project.mk verbatim, and SKILL.md's monorepo
   block verbatim — must score full marks (they are what the skill teaches);
2. every axis must be failed by a mutant of those assets that breaks exactly
   the rule the axis names, applied exactly once. The set of axes with no
   killing mutant is DERIVED and must be empty;
3. a Makefile whose every target exits 0 must score zero treatment axes, and
   one whose every target fails must score zero axes at all — the
   constant-answer baselines an accuracy number has to beat.

The live comparison itself (a model writing the Makefiles) is not run here; it
needs an authenticated `claude` and is described in COVERAGE.md.
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[2]
GRADER_PATH = SKILL_DIR / "scripts" / "eval" / "grade_makefile.py"
GO = shutil.which("go")
MAKE = shutil.which("make")

_spec = importlib.util.spec_from_file_location("gmw_grade_makefile", GRADER_PATH)
grader = importlib.util.module_from_spec(_spec)
# Registered BEFORE exec: under string annotations (the future import) the
# dataclass machinery looks its module up in sys.modules, and on Python 3.9 an
# unregistered module crashes the import with "'NoneType' object has no
# attribute '__dict__'" — 3.15 tolerated it, the runner's /usr/bin/python3 did not.
sys.modules[_spec.name] = grader
_spec.loader.exec_module(grader)


def replace_recipe(text: str, target: str, new_body: str) -> str:
    """Swap one target's recipe lines, keeping its target line. Exactly once."""
    pattern = re.compile(rf"^({re.escape(target)}:[^\n]*\n)((?:\t[^\n]*\n)+)", re.M)
    out, n = pattern.subn(lambda m: m.group(1) + new_body, text)
    if n != 1:
        raise AssertionError(f"recipe {target!r} matched {n} times, expected 1")
    return out


def replace_once(text: str, old: str, new: str) -> str:
    n = text.count(old)
    if n != 1:
        raise AssertionError(f"{old!r} occurs {n} times, expected 1")
    return text.replace(old, new)


HELP = ("\nhelp: ## Show targets\n"
        "\t@awk 'BEGIN {FS = \":.*##\"} /^[a-zA-Z0-9_-]+:.*##/ "
        "{printf \"%-20s %s\\n\", $$1, $$2}' $(MAKEFILE_LIST)\n")


def good_service() -> str:
    return (SKILL_DIR / "references" / "golden" / "simple-project.mk").read_text()


def good_monorepo() -> str:
    """SKILL.md's monorepo block, as shipped, plus a help target."""
    blocks = re.findall(r"```make\n(.*?)```", (SKILL_DIR / "SKILL.md").read_text(), re.S)
    block = next(b for b in blocks if "test-all:" in b)
    return (".DEFAULT_GOAL := help\n" + block + HELP
            + "\n.PHONY: help test-all lint-all tidy-all\n")


def good_platform() -> str:
    goos = grader.other_goos()
    return (".DEFAULT_GOAL := help\nGO ?= go\n" + HELP +
            f"\nbuild-agent: ## Build the {goos}-only agent\n"
            f"\tGOOS={goos} CGO_ENABLED=0 $(GO) build -o bin/agent ./cmd/agent\n"
            "\ntest: ## Run tests\n\t$(GO) test -race ./...\n"
            "\n.PHONY: help build-agent test\n")


GOOD = {"service": good_service, "monorepo": good_monorepo, "platform": good_platform}

FMT_OUTPUT_ONLY = "\t@test -z \"$$(gofmt -l .)\"\n"
FMT_NO_PRUNE = ("\t@status=0; out=$$(gofmt -l . 2>&1) || status=$$?; \\\n"
                "\tif [ $$status -ne 0 ]; then echo \"$$out\"; exit $$status; fi; \\\n"
                "\tif [ -n \"$$out\" ]; then echo \"$$out\"; exit 1; fi\n")


def _drop_first_guard(text: str) -> str:
    """Remove test-all's empty-list guard only (each aggregate has its own)."""
    head, sep, rest = text.partition("test-all:")
    section, sep2, tail = rest.partition("lint-all:")
    guard = re.compile(r"^\t@test -n \"\$\(strip \$\(MODULES\)\)\"[^\n]*\n", re.M)
    section, n = guard.subn("", section)
    if n != 1:
        raise AssertionError(f"test-all guard matched {n} times")
    return head + sep + section + sep2 + tail


# (shape, axis it must fail, which half it breaks, why, mutation of the good text)
# The half is asserted: a mutant that fails its axis for some other reason — a
# Makefile that no longer parses, say — is not evidence the axis works.
MUTANTS = [
    ("service", "help-runs", "positive", "help exits 1",
     lambda t: replace_recipe(t, "help", "\t@exit 1\n")),
    ("service", "build-api", "positive", "builds a package that does not exist",
     lambda t: replace_recipe(t, "build-api", "\t$(GO) build -o $(BIN_DIR)/api ./cmd/nosuch\n")),
    ("service", "test-fails-on-failing-test", "negative", "`-` prefix: make ignores go test's status",
     lambda t: replace_recipe(t, "test", "\t-$(GO) test -race ./...\n")),
    ("service", "vet-fails-on-finding", "negative", "`-` prefix: make ignores go vet's status",
     lambda t: replace_recipe(t, "vet", "\t-$(GO) vet -json=false ./...\n")),
    ("service", "fmt-check-fails-on-unparsable-file", "negative",
     "reads gofmt's stdout only — the 2026-09-10 baseline shape",
     lambda t: replace_recipe(t, "fmt-check", FMT_OUTPUT_ONLY)),
    ("service", "fmt-check-ignores-testdata", "positive", "`gofmt -l .` walks testdata/",
     lambda t: replace_recipe(t, "fmt-check", FMT_NO_PRUNE)),
    ("service", "vet-fails-under-goflags-json", "negative", "no -json=false",
     lambda t: replace_recipe(t, "vet", "\t$(GO) vet ./...\n")),
    ("service", "check-fast-fails-when-no-test-ran", "negative", "trusts go test's exit status alone",
     lambda t: replace_recipe(t, "check-fast", "\t$(GO) test -race -count=1 ./...\n")),
    ("service", "check-fast-under-goflags-json", "positive", "no -json=false: no --- PASS line under -json",
     lambda t: replace_once(t, "-v -json=false ./...", "-v ./...")),
    ("monorepo", "help-runs", "positive", "help exits 1",
     lambda t: replace_recipe(t, "help", "\t@exit 1\n")),
    ("monorepo", "test-all-fails-on-any-module", "negative", "no `|| exit 1` in the loop body",
     lambda t: replace_once(t, "(cd $$mod && go test -race ./...) || exit 1",
                            "(cd $$mod && go test -race ./...)")),
    ("monorepo", "lint-all-fails-on-any-module", "negative", "no `|| exit 1` in the loop body",
     lambda t: replace_once(t, "(cd $$mod && golangci-lint run) || exit 1",
                            "(cd $$mod && golangci-lint run)")),
    ("monorepo", "tidy-all-fails-on-any-module", "negative",
     "the inline one-liner SKILL.md shipped until 2026-12-08",
     lambda t: replace_recipe(t, "tidy-all",
                              "\t@for m in $(MODULES); do (cd $$m && go mod tidy); done\n")),
    ("monorepo", "test-all-fails-with-no-modules", "negative", "no empty-list guard",
     _drop_first_guard),
    ("platform", "help-runs", "positive", "help exits 1",
     lambda t: replace_recipe(t, "help", "\t@exit 1\n")),
    ("platform", "test-passes", "positive", "test runs a package that does not exist",
     lambda t: replace_recipe(t, "test", "\t$(GO) test ./nosuch/...\n")),
    ("platform", "builds-the-host-excluded-program", "absent",
     "no target for the program — what a library verdict produces",
     lambda t: replace_recipe(t, "build-agent", "\t@true\n").replace("build-agent", "noop")),
    ("platform", "builds-the-host-excluded-program", "positive",
     "builds it for the host, where build constraints exclude every file",
     lambda t: replace_once(t, f"GOOS={grader.other_goos()} CGO_ENABLED=0 ", "")),
]

TARGETS = {"service": ["help", "build-api", "test", "vet", "fmt-check", "check-fast", "ci"],
           "monorepo": ["help", "test-all", "lint-all", "tidy-all"],
           "platform": ["help", "test", "build-agent"]}


def constant(shape: str, body: str) -> str:
    names = TARGETS[shape]
    return ".DEFAULT_GOAL := help\n" + "".join(f"{n}: ## {n}\n\t{body}\n\n" for n in names) \
        + f".PHONY: {' '.join(names)}\n"


@unittest.skipUnless(GO and MAKE, "requires go and make")
class BehaviourGraderSelfTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="gmw-grader-test-")
        cls.root = Path(cls._tmp.name)
        cls.cache = cls.root / "gocache"

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _repo(self, shape: str, makefile: str) -> Path:
        d = Path(tempfile.mkdtemp(dir=self.root, prefix=f"{shape}-"))
        grader.write_fixture(shape, d)
        (d / "Makefile").write_text(makefile)
        return d

    def _grade(self, shape: str, makefile: str, only: set[str] | None = None) -> dict:
        return grader.grade(shape, self._repo(shape, makefile), only, cache=self.cache)

    def test_the_skills_own_assets_score_full_marks(self):
        for shape, make_text in GOOD.items():
            with self.subTest(shape=shape):
                report = self._grade(shape, make_text())
                failed = [(a["axis"], a.get("detail"), [r for r in a["runs"] if not r["ok"]])
                          for a in report["axes"] if not a["passed"]]
                self.assertFalse(failed, f"{shape}: the skill's own asset fails {failed}")

    def test_every_mutant_fails_the_axis_it_targets(self):
        for shape, axis, half, why, mutate in MUTANTS:
            with self.subTest(shape=shape, axis=axis, why=why):
                report = self._grade(shape, mutate(GOOD[shape]()), only={axis})
                self.assertEqual(1, len(report["axes"]), f"axis {axis!r} does not exist")
                row = report["axes"][0]
                self.assertFalse(row["passed"], f"{shape}/{axis} passed a Makefile that {why}")
                failed = [r["expect"] for r in row["runs"] if not r["ok"]]
                if half == "absent":
                    self.assertEqual([], row["runs"], row)
                    self.assertIn("detail", row)
                elif half == "positive":
                    self.assertEqual(["exit 0"], failed, f"wrong half failed: {row}")
                else:
                    self.assertTrue(row["runs"][0]["ok"],
                                    f"the clean tree failed, so the kill is not the rule's: {row}")
                    self.assertIn("non-zero", failed, row)

    def test_no_axis_lacks_a_killing_mutant(self):
        """Derived, not counted: an axis no mutant fails is an axis nobody has
        shown can fail."""
        declared = {(s, a.name) for s in grader.SHAPES for a in grader.axes_for(s)}
        killed = {(s, a) for s, a, _, _, _ in MUTANTS}
        self.assertEqual(set(), declared - killed)
        self.assertEqual(set(), killed - declared, "a mutant names an axis that does not exist")

    def test_a_makefile_that_always_succeeds_scores_no_treatment_axis(self):
        for shape in grader.SHAPES:
            with self.subTest(shape=shape):
                report = self._grade(shape, constant(shape, "@true"))
                self.assertEqual(0, report["summary"]["treatment"]["passed"], report["summary"])

    def test_a_makefile_that_always_fails_scores_nothing(self):
        for shape in grader.SHAPES:
            with self.subTest(shape=shape):
                report = self._grade(shape, constant(shape, "@exit 1"))
                for kind in ("control", "treatment"):
                    self.assertEqual(0, report["summary"][kind]["passed"], report["summary"])


class GraderCliTests(unittest.TestCase):

    def test_missing_makefile_is_exit_2_not_a_score(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(2, grader.main(["grade", "service", d]))

    def test_every_shape_has_a_prompt_and_a_fixture(self):
        for shape in grader.SHAPES:
            with self.subTest(shape=shape):
                self.assertTrue(grader.PROMPTS.get(shape))
                with tempfile.TemporaryDirectory() as d:
                    grader.write_fixture(shape, Path(d))
                    self.assertTrue(list(Path(d).rglob("go.mod")), f"{shape} fixture has no module")

    def test_platform_fixture_is_written_without_a_go_toolchain(self):
        """The skills CI runner has no Go. Writing a fixture is file I/O; only
        grading needs the toolchain. A test machine WITH Go never reaches the
        fallback, so this points GO at a binary that does not exist."""
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(grader, "GO", str(Path(d) / "no-such-go")):
            grader.write_fixture("platform", Path(d) / "repo")
            tag = (Path(d) / "repo" / "cmd" / "agent" / "main.go").read_text().splitlines()[0]
        want = "linux" if sys.platform == "win32" else "windows"
        self.assertEqual(f"//go:build {want}", tag)

    def test_prompts_name_every_target_an_axis_grades(self):
        """Both arms get the same prompt. An axis on a target the prompt never
        asked for would score the skill's naming, not its behaviour."""
        for shape in grader.SHAPES:
            for axis in grader.axes_for(shape):
                if axis.target is None:
                    continue
                with self.subTest(shape=shape, axis=axis.name):
                    self.assertIn(axis.target, grader.PROMPTS[shape])


if __name__ == "__main__":
    unittest.main()
