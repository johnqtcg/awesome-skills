"""Behavioral (mutation-based) eval for the unit-test skill.

Every other test in this suite is a *documentation-contract* check: it asserts a
rule string is present in SKILL.md/references. None of them prove the skill's
central claim — that a killer case built to the skill's pattern actually catches
the defect it names, while a weak (existence-only) assertion does not.

This file closes that gap for the two headline claims, by executing real Go:

  1. A killer case (asserts count preservation + last-element identity) PASSES on
     a correct slice-transform and FAILS on an off-by-one mutation that drops the
     last element — i.e. the killer case really kills the mutation.
  2. A weak assertion (only `len != 0`) PASSES on the SAME mutation — demonstrating
     concretely why the skill mandates mutation-resistant assertions (Bug-Finding
     technique #1, Scorecard Critical #5).
  3. `go test -race` detects a genuine unsynchronised shared write — validating the
     mandatory `-race` guidance (go-core MUST #10) is not cargo-culted.
  4. The generated-style test compiles and vets cleanly.

Scope / honesty: this validates the *methodology the skill prescribes* on fixed
fixtures. It does NOT prove an LLM will emit such a test — that needs a behavioral
LLM eval, out of scope for this zero-LLM suite. See COVERAGE.md.

Skips (never fails) when `go` is absent or the environment denies a writable temp
dir (e.g. a sandbox), matching the skip discipline used elsewhere in this repo.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
import unittest


GO = shutil.which("go")
SKILL_MD = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir, "SKILL.md"))

# --- Fixtures (embedded so nothing lands in the repo tree) ---

_GO_MOD = "module killerfix\n\ngo 1.22\n"

_TRANSFORM_CORRECT = textwrap.dedent(
    """\
    package killerfix

    // Item is a minimal record with an ID we must not drop.
    type Item struct {
    \tID   string
    \tName string
    }

    // ExtractIDs maps every item to its ID, preserving order and count.
    func ExtractIDs(items []Item) []string {
    \tout := make([]string, 0, len(items))
    \tfor i := 0; i < len(items); i++ {
    \t\tout = append(out, items[i].ID)
    \t}
    \treturn out
    }
    """
)

# Off-by-one mutation: `< len-1` silently drops the last element.
_TRANSFORM_MUTATION = _TRANSFORM_CORRECT.replace(
    "for i := 0; i < len(items); i++ {",
    "for i := 0; i < len(items)-1; i++ {",
)

_TRANSFORM_TEST = textwrap.dedent(
    """\
    package killerfix

    import "testing"

    func inputItems() []Item {
    \treturn []Item{
    \t\t{ID: "1", Name: "first"},
    \t\t{ID: "2", Name: "middle"},
    \t\t{ID: "3", Name: "last"},
    \t}
    }

    // Killer case: count preservation AND last-element identity.
    // Kill check: with the dropped tail injected this test must fail. Either assertion
    // alone catches it, so neither is indispensable for this defect.
    func TestExtractIDs_Killer(t *testing.T) {
    \titems := inputItems()
    \tgot := ExtractIDs(items)
    \tif len(got) != len(items) {
    \t\tt.Fatalf("length = %d, want %d (element dropped?)", len(got), len(items))
    \t}
    \tif got[len(got)-1] != items[len(items)-1].ID {
    \t\tt.Fatalf("last ID = %q, want %q", got[len(got)-1], items[len(items)-1].ID)
    \t}
    }

    // Weak case (anti-example): existence-only. Passes even when the tail is dropped.
    func TestExtractIDs_Weak(t *testing.T) {
    \tif got := ExtractIDs(inputItems()); len(got) == 0 {
    \t\tt.Fatalf("expected non-empty result")
    \t}
    }
    """
)

# The same killer case with ONLY the length assertion removed. Used to show that
# injecting a defect and removing an assertion answer different questions.
_TRANSFORM_TEST_NO_LEN = _TRANSFORM_TEST.replace(
    """\tif len(got) != len(items) {
\t\tt.Fatalf("length = %d, want %d (element dropped?)", len(got), len(items))
\t}
""",
    "",
)

_RACE_MOD = "module racefix\n\ngo 1.22\n"

_RACE_SRC = textwrap.dedent(
    """\
    package racefix

    // RacyIncrement writes a shared counter from many goroutines with no
    // synchronisation — a genuine data race the -race detector must catch.
    func RacyIncrement() int {
    \tcounter := 0
    \tdone := make(chan struct{})
    \tfor i := 0; i < 100; i++ {
    \t\tgo func() {
    \t\t\tcounter++
    \t\t\tdone <- struct{}{}
    \t\t}()
    \t}
    \tfor i := 0; i < 100; i++ {
    \t\t<-done
    \t}
    \treturn counter
    }
    """
)

_RACE_TEST = textwrap.dedent(
    """\
    package racefix

    import "testing"

    func TestRace(t *testing.T) { _ = RacyIncrement() }
    """
)

# Trivial known-good program for the compile precheck (see _preflight).
_PREFLIGHT_MOD = "module preflight\n\ngo 1.22\n"
_PREFLIGHT_SRC = "package main\n\nfunc main() {}\n"

# --- Coverage-scope fixture: `lib` has NO _test.go, yet `app`'s tests fully cover it. ---
_COV_MOD = "module covfix\n\ngo 1.22\n"
_COV_LIB = "package lib\n\n// Add is exercised only through the app package's tests.\nfunc Add(a, b int) int { return a + b }\n"
_COV_APP = textwrap.dedent(
    """\
    package app

    import "covfix/lib"

    func Sum(xs []int) int {
    \ttotal := 0
    \tfor _, x := range xs {
    \t\ttotal = lib.Add(total, x)
    \t}
    \treturn total
    }
    """
)
_COV_APP_TEST = textwrap.dedent(
    """\
    package app

    import "testing"

    func TestSum(t *testing.T) {
    \tif got := Sum([]int{1, 2, 3}); got != 6 {
    \t\tt.Fatalf("Sum = %d, want 6", got)
    \t}
    }
    """
)


def _skill_recipe(section: str) -> str:
    """Return the first fenced ```bash block inside the named SKILL.md section.

    The coverage rule below is validated by executing the *shipped* recipe, not a
    hand-written copy of it. A second copy would keep passing after the documented
    commands drift — the reader runs the doc, so the doc is what must be tested."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index(section)
    m = re.search(r"```bash\s*\n(.*?)```", text[start:], re.S)
    if m is None:
        raise AssertionError(f"SKILL.md § {section} no longer ships a runnable bash recipe")
    return m.group(1)


PATTERNS_MD = os.path.abspath(os.path.join(
    os.path.dirname(__file__), os.pardir, os.pardir, "references", "killer-case-patterns.md"))


def _patterns_recipe(heading: str) -> str:
    """First ```bash block under `heading` in references/killer-case-patterns.md — the
    shipped kill-check recipe, executed as written rather than re-typed here."""
    with open(PATTERNS_MD, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index(heading)
    m = re.search(r"```bash\s*\n(.*?)```", text[start:], re.S)
    if m is None:
        raise AssertionError(f"killer-case-patterns.md § {heading} ships no bash recipe")
    return m.group(1)


def _bind_recipe(recipe: str) -> str:
    """Point the placeholders at the fixture, and give each `go test` line a marker so
    the two runs' outputs can be told apart."""
    bound = (recipe.replace("path/to/target_test.go", "transform_test.go")
                   .replace("path/to/target.go", "transform.go")
                   .replace("./path/to/pkg", ".")
                   .replace("TestXxx", "TestExtractIDs_Killer"))
    out = []
    for n, line in enumerate(bound.splitlines()):
        if line.startswith("go test"):
            out.append(f"echo '==RUN {n}=='")
        out.append(line)
    return "\n".join(out) + "\n"


REFERENCES = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir, "references"))


def _reference_example(filename: str, name: str) -> str:
    """The ```go block that follows `<!-- example: name -->` in references/<filename>.

    The time-dependent examples are run as shipped: a re-typed copy here would keep
    passing after the documented code drifted."""
    with open(os.path.join(REFERENCES, filename), encoding="utf-8") as fh:
        text = fh.read()
    marker = f"<!-- example: {name} -->"
    start = text.index(marker)
    m = re.search(r"```go\s*\n(.*?)```", text[start:], re.S)
    if m is None:
        raise AssertionError(f"{filename}: no go block after {marker}")
    return m.group(1)


def _reference_recipe(filename: str) -> str:
    """First ```bash block of a reference file."""
    with open(os.path.join(REFERENCES, filename), encoding="utf-8") as fh:
        m = re.search(r"```bash\s*\n(.*?)```", fh.read(), re.S)
    if m is None:
        raise AssertionError(f"{filename} ships no bash recipe")
    return textwrap.dedent(m.group(1))


def _skill_inline(pattern: str) -> str:
    """An inline-code command from SKILL.md matching `pattern` (the first match)."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        for code in re.findall(r"`([^`]+)`", fh.read()):
            if re.search(pattern, code):
                return code
    raise AssertionError(f"SKILL.md has no inline command matching {pattern!r}")


def _go_env(root: str) -> dict:
    """Isolate caches under `root`, pin the toolchain, and DROP any inherited
    GOROOT. A stale GOROOT — e.g. the shell exports one toolchain's stdlib while
    a different `go` binary is on PATH — makes correct fixtures fail to compile
    (`go env` still reports a version, so it can't be caught by a version probe).
    Removing it lets the `go` binary resolve its own baked-in, matching GOROOT."""
    env = dict(os.environ)
    env.pop("GOROOT", None)
    env["GOTOOLCHAIN"] = "local"
    env["GOFLAGS"] = "-count=1"
    env["GOCACHE"] = os.path.join(root, ".gocache")
    env["GOMODCACHE"] = os.path.join(root, ".gomod")
    env["GOPATH"] = os.path.join(root, ".gopath")
    return env


def _behind_symlink(testcase, root: str):
    """(cwd, env) that reach `root` through a symlink, with $PWD naming the link.

    That is the shape in which `$PWD` and `$(pwd -P)` differ — and go keys an overlay
    by the `$PWD` view. Run from the real path, the shipped recipe passed even after
    its `$PWD` was mutated to `$(pwd -P)` (2026-12-04 and 2026-12-14)."""
    holder = tempfile.mkdtemp(prefix="unittest-skill-recipe-")
    testcase.addCleanup(shutil.rmtree, holder, ignore_errors=True)
    link = os.path.join(holder, "link")
    try:
        os.symlink(root, link)
    except OSError as exc:
        testcase.skipTest(f"cannot create a symlink here: {exc}")
    return link, dict(_go_env(root), PWD=link)


@unittest.skipIf(GO is None, "go toolchain not installed")
class BehavioralKillerTests(unittest.TestCase):
    def _module(self, files: dict) -> str:
        try:
            root = tempfile.mkdtemp(prefix="unittest-skill-eval-")
        except OSError as exc:  # sandbox denies temp dirs
            self.skipTest(f"cannot create temp dir: {exc}")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for name, content in files.items():
            path = os.path.join(root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return root

    def _go(self, root: str, *args: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                [GO, *args],
                cwd=root,
                env=_go_env(root),
                capture_output=True,
                text=True,
                timeout=180,
            )
        except OSError as exc:  # exec denied by sandbox
            self.skipTest(f"cannot exec go: {exc}")

    def _preflight(self) -> None:
        """Prove the toolchain can actually COMPILE here — not merely report a
        version. `go env GOVERSION` succeeds even when a stale GOROOT or a broken
        cache makes real builds fail, so it is not a valid readiness check. This
        builds a trivial *known-good* program: if that fails the ENVIRONMENT is
        broken (skip); a later fixture build failure is therefore a real defect,
        never masked by an over-broad skip."""
        probe_root = self._module({"go.mod": _PREFLIGHT_MOD, "main.go": _PREFLIGHT_SRC})
        res = self._go(probe_root, "build", "./...")
        if res.returncode != 0:
            self.skipTest(f"go cannot compile in this environment: {res.stderr.strip()[:300]}")

    # 1. Generated-style test compiles and vets cleanly.
    def test_generated_test_compiles_and_vets(self):
        root = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_CORRECT,
             "transform_test.go": _TRANSFORM_TEST}
        )
        self._preflight()
        res = self._go(root, "vet", "./...")
        self.assertEqual(res.returncode, 0, f"go vet failed:\n{res.stderr}")

    # 2. Killer case PASSES against the correct implementation.
    def test_killer_case_passes_on_correct_impl(self):
        root = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_CORRECT,
             "transform_test.go": _TRANSFORM_TEST}
        )
        self._preflight()
        res = self._go(root, "test", "-run", "TestExtractIDs_Killer", "./...")
        self.assertEqual(res.returncode, 0,
                         f"killer case should pass on correct impl:\n{res.stdout}\n{res.stderr}")

    # 3. THE headline claim: killer case FAILS on the mutation (it kills it).
    def test_killer_case_kills_mutation(self):
        root = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_MUTATION,
             "transform_test.go": _TRANSFORM_TEST}
        )
        self._preflight()
        res = self._go(root, "test", "-run", "TestExtractIDs_Killer", "./...")
        self.assertNotEqual(res.returncode, 0,
                            "killer case failed to catch the dropped-tail mutation")
        self.assertIn("want 3", res.stdout + res.stderr)

    # 4. Why mutation-resistant assertions matter: the weak test MISSES the bug.
    def test_weak_assertion_misses_mutation(self):
        root = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_MUTATION,
             "transform_test.go": _TRANSFORM_TEST}
        )
        self._preflight()
        res = self._go(root, "test", "-run", "TestExtractIDs_Weak", "./...")
        self.assertEqual(res.returncode, 0,
                         "weak existence-only test should (regrettably) pass on the mutation — "
                         "this is the whole reason the skill mandates mutation-resistant assertions")

    # 5. `-race` detects a genuine data race (validates MUST #10).
    def test_race_detector_catches_real_race(self):
        root = self._module(
            {"go.mod": _RACE_MOD, "race.go": _RACE_SRC, "race_test.go": _RACE_TEST}
        )
        self._preflight()
        res = self._go(root, "test", "-race", "-run", "TestRace", "./...")
        combined = res.stdout + res.stderr
        if "-race requires cgo" in combined or "race detector not supported" in combined \
                or "requires cgo" in combined:
            self.skipTest("race detector unsupported in this environment")
        self.assertNotEqual(res.returncode, 0, "-race should have flagged the data race")
        self.assertIn("DATA RACE", combined)

    # 7. "The case kills the mutation" and "this assertion is indispensable" are DIFFERENT
    #    claims, and the skill used to treat injecting the defect and deleting the
    #    assertion as two routes to the same conclusion. They are not:
    #      * inject the defect  -> the test fails  => the TEST catches this defect;
    #      * delete the named assertion, defect still injected -> the test PASSES
    #                                              => that ASSERTION is what catches it.
    #    Here the length assertion is removed and the dropped-tail mutation is *still*
    #    caught, by the last-element identity assertion. So a mandatory "if this assertion
    #    is removed the bug escapes" statement was factually false for this very test.
    def test_removing_an_assertion_can_still_leave_the_mutation_caught(self):
        self._preflight()
        full = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_MUTATION,
             "transform_test.go": _TRANSFORM_TEST}
        )
        res = self._go(full, "test", "-run", "TestExtractIDs_Killer", "./...")
        self.assertNotEqual(res.returncode, 0, "baseline: the full case must kill the mutation")

        # Sanity: the removal really removed the length assertion and nothing else.
        self.assertNotIn("len(got) != len(items)", _TRANSFORM_TEST_NO_LEN)
        self.assertIn("got[len(got)-1]", _TRANSFORM_TEST_NO_LEN)

        without_len = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_MUTATION,
             "transform_test.go": _TRANSFORM_TEST_NO_LEN}
        )
        res = self._go(without_len, "test", "-run", "TestExtractIDs_Killer", "./...")
        combined = res.stdout + res.stderr
        self.assertNotEqual(
            res.returncode, 0,
            "removing the length assertion did NOT let the dropped-tail bug escape — the "
            "identity assertion still catches it, which is the whole point: 'kills the "
            "mutation' does not imply 'this assertion is indispensable'")
        self.assertIn("last ID", combined, f"a different assertion should fire:\n{combined}")

        # And it still passes on the correct implementation, so the failure above is the
        # mutation being caught, not a broken test.
        correct = self._module(
            {"go.mod": _GO_MOD, "transform.go": _TRANSFORM_CORRECT,
             "transform_test.go": _TRANSFORM_TEST_NO_LEN}
        )
        self.assertEqual(
            0, self._go(correct, "test", "-run", "TestExtractIDs_Killer", "./...").returncode)

    # 9. The kill check must not edit the file under test. The shipped recipe used to
    #    `cp` the source to /tmp, mutate it in place and copy it back: an interrupted
    #    session left the user's source mutated, and inside Claude Code's sandbox the
    #    /tmp backup is refused, so the "restore" restored nothing. The recipe now uses
    #    `go test -overlay`; this runs it as shipped.
    def test_shipped_overlay_kill_recipe_fails_the_mutant_and_never_edits_the_source(self):
        root = self._module({"go.mod": _GO_MOD, "transform.go": _TRANSFORM_CORRECT,
                             "transform_test.go": _TRANSFORM_TEST})
        self._preflight()
        with open(os.path.join(root, "transform.go"), "rb") as fh:
            before = fh.read()
        recipe = _bind_recipe(_patterns_recipe("### A. Kill check — mandatory"))
        # the one step the recipe leaves to the Write tool: the mutated copy
        mutate = ('sed "s/i < len(items); i++/i < len(items)-1; i++/" "$SRC" '
                  '> "$MUT/target.go"\n')
        recipe = recipe.replace("printf '{", mutate + "printf '{", 1)
        cwd, env = _behind_symlink(self, root)
        try:
            res = subprocess.run(["bash", "-c", recipe], cwd=cwd, env=env,
                                 capture_output=True, text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec bash/go: {exc}")
        runs = re.split(r"==RUN \d+==\n", res.stdout + res.stderr)
        self.assertEqual(3, len(runs), f"expected two go test runs:\n{res.stdout}{res.stderr}")
        self.assertIn("--- FAIL: TestExtractIDs_Killer", runs[1],
                      f"the overlaid mutant must fail:\n{runs[1]}")
        self.assertIn("ok", runs[2], f"the untouched source must pass:\n{runs[2]}")
        with open(os.path.join(root, "transform.go"), "rb") as fh:
            self.assertEqual(before, fh.read(), "the recipe edited the file under test")

    def test_shipped_overlay_necessity_recipe_replaces_the_test_file_too(self):
        root = self._module({"go.mod": _GO_MOD, "transform.go": _TRANSFORM_CORRECT,
                             "transform_test.go": _TRANSFORM_TEST})
        self._preflight()
        with open(os.path.join(root, "transform_test.go"), "rb") as fh:
            test_before = fh.read()
        setup = ('SRC="$PWD/transform.go"\n'
                 'MUT=$(mktemp -d "${TMPDIR:-/tmp}/kill.XXXXXX")\n'
                 'sed "s/i < len(items); i++/i < len(items)-1; i++/" "$SRC" > "$MUT/target.go"\n'
                 'cat > "$MUT/target_test.go" <<\'GO\'\n' + _TRANSFORM_TEST_NO_LEN + 'GO\n')
        recipe = setup + _bind_recipe(_patterns_recipe("### B. Assertion-necessity check"))
        cwd, env = _behind_symlink(self, root)
        try:
            res = subprocess.run(["bash", "-c", recipe], cwd=cwd, env=env,
                                 capture_output=True, text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec bash/go: {exc}")
        combined = res.stdout + res.stderr
        # the overlaid test has no length assertion, so the identity assertion must be the
        # one that fires — proof the _test.go replacement was actually applied
        self.assertIn("last ID", combined, combined)
        self.assertNotIn("length = ", combined, combined)
        with open(os.path.join(root, "transform_test.go"), "rb") as fh:
            self.assertEqual(test_before, fh.read(), "the recipe edited the test file")

    # 8. The coverage-scope fact behind § Multi-Package Coverage, executed rather than
    #    asserted: under -coverpkg a package with no _test.go prints 0.0% on the console
    #    while the MERGED PROFILE shows it fully covered by a sibling's tests. The skill
    #    used to tell the reader to exclude such a package from the gate "because it
    #    reports 0%" — that would have silently discarded 100%-covered code, and would
    #    equally have hidden a genuine gap. Both halves are pinned here.
    def test_coverpkg_console_line_lies_while_the_profile_tells_the_truth(self):
        root = self._module({
            "go.mod": _COV_MOD,
            "lib/lib.go": _COV_LIB,
            "app/app.go": _COV_APP,
            "app/app_test.go": _COV_APP_TEST,
        })
        self._preflight()
        recipe = _skill_recipe("#### Multi-Package Coverage")
        try:
            res = subprocess.run(
                ["bash", "-c", recipe],
                cwd=root, env=_go_env(root), capture_output=True, text=True, timeout=180,
            )
        except OSError as exc:
            self.skipTest(f"cannot exec bash/go: {exc}")
        combined = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, f"shipped coverage recipe failed:\n{combined}")

        # Half 1 — the misleading console line for the package with no test binary.
        self.assertRegex(
            combined, r"covfix/lib\s+coverage: 0\.0% of statements",
            f"expected the 0.0% console line for the test-less package:\n{combined}")
        # Half 2 — the profile reports that same package's function as fully covered.
        lib_lines = [ln for ln in combined.splitlines() if "lib/lib.go" in ln and "Add" in ln]
        self.assertTrue(lib_lines, f"cover -func did not report lib/lib.go:\n{combined}")
        self.assertRegex(
            lib_lines[0], r"100\.0%",
            f"lib.Add is covered only through app's tests and must read 100% in the merged "
            f"profile — this is why 'no _test.go' is not a valid exclusion:\n{lib_lines[0]}")


    # 11. Time-dependent code: the synctest and injected-wait examples in
    #     references/concurrency-testing.md must run as shipped, and each must catch the
    #     defect its comment names — quickly, never by hanging the suite.
    def _go_minor(self) -> int:
        probe = self._module({"go.mod": _PREFLIGHT_MOD})
        res = self._go(probe, "env", "GOVERSION")
        m = re.match(r"go1\.(\d+)", res.stdout.strip())
        if not m:
            self.skipTest(f"cannot read the go version: {res.stdout!r} {res.stderr!r}")
        return int(m.group(1))

    def _overlay_run(self, root: str, src: str, mutated: str) -> subprocess.CompletedProcess:
        mut = os.path.join(root, ".mut")
        os.makedirs(mut, exist_ok=True)
        with open(os.path.join(mut, "src.go"), "w", encoding="utf-8") as fh:
            fh.write(mutated)
        overlay = os.path.join(mut, "overlay.json")
        with open(overlay, "w", encoding="utf-8") as fh:
            json.dump({"Replace": {os.path.join(root, src): os.path.join(mut, "src.go")}}, fh)
        # The key is `root/<src>`, so go must see the directory as `root`: it takes the
        # path from $PWD when that is valid, and the inherited $PWD belongs to the runner.
        # Without this, a symlinked temp dir makes go use the resolved path, and the key
        # is ignored without a word (see test_overlay_key_must_match_gos_view_of_the_path).
        try:
            return subprocess.run([GO, "test", "-overlay=" + overlay, "./..."], cwd=root,
                                  env=dict(_go_env(root), PWD=root), capture_output=True,
                                  text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec go: {exc}")

    def test_synctest_timeout_example_runs_and_kills_a_missing_deadline(self):
        self._preflight()
        if self._go_minor() < 25:
            self.skipTest("testing/synctest needs Go 1.25+")
        code = _reference_example("concurrency-testing.md", "synctest/fetch.go")
        test = _reference_example("concurrency-testing.md", "synctest/fetch_test.go")
        root = self._module({"go.mod": "module fetch\n\ngo 1.25\n", "fetch.go": code,
                             "fetch_test.go": test})
        started = time.monotonic()
        res = self._go(root, "test", "-v", "./...")
        self.assertEqual(0, res.returncode, res.stdout + res.stderr)
        self.assertIn("--- PASS: TestFetch/killer:_slow_upstream_is_cut_off_at_the_deadline",
                      res.stdout)
        self.assertLess(time.monotonic() - started, 60,
                        "a one-hour fake wait must not take real time")

        mutated = code.replace("context.WithTimeout(ctx, d)", "context.WithCancel(ctx)")
        self.assertNotEqual(code, mutated, "the documented defect no longer applies")
        res = self._overlay_run(root, "fetch.go", mutated)
        self.assertNotEqual(0, res.returncode, "the killer case missed the dropped deadline")
        self.assertIn("err = <nil>, want context deadline exceeded", res.stdout + res.stderr)

    def test_synctest_turns_a_hang_into_a_deadlock_failure(self):
        """The doc claims an upstream that waits only on ctx.Done() fails fast when the
        deadline is dropped. Without the bubble, that test would block forever."""
        self._preflight()
        if self._go_minor() < 25:
            self.skipTest("testing/synctest needs Go 1.25+")
        code = _reference_example("concurrency-testing.md", "synctest/fetch.go")
        never_answers = textwrap.dedent("""\
            package fetch

            import (
            \t"context"
            \t"testing"
            \t"testing/synctest"
            \t"time"
            )

            func TestNeverAnswers(t *testing.T) {
            \tsynctest.Test(t, func(t *testing.T) {
            \t\t_, _ = Fetch(t.Context(), 5*time.Second, func(ctx context.Context) (string, error) {
            \t\t\t<-ctx.Done()
            \t\t\treturn "", ctx.Err()
            \t\t})
            \t})
            }
            """)
        root = self._module({"go.mod": "module fetch\n\ngo 1.25\n", "fetch.go": code,
                             "fetch_test.go": never_answers})
        res = self._overlay_run(root, "fetch.go",
                                code.replace("context.WithTimeout(ctx, d)", "context.WithCancel(ctx)"))
        self.assertNotEqual(0, res.returncode)
        self.assertIn("deadlock: all goroutines in bubble are blocked", res.stdout + res.stderr)

    def test_injected_wait_example_runs_and_kills_a_flat_backoff(self):
        self._preflight()
        code = _reference_example("concurrency-testing.md", "injected/retry.go")
        test = _reference_example("concurrency-testing.md", "injected/retry_test.go")
        root = self._module({"go.mod": "module retry\n\ngo 1.22\n", "retry.go": code,
                             "retry_test.go": test})
        res = self._go(root, "test", "./...")
        self.assertEqual(0, res.returncode, res.stdout + res.stderr)
        mutated = code.replace("base << i", "base")
        self.assertNotEqual(code, mutated, "the documented defect no longer applies")
        res = self._overlay_run(root, "retry.go", mutated)
        self.assertNotEqual(0, res.returncode)
        self.assertIn("waits = [1s 1s], want [1s 2s]", res.stdout + res.stderr)

    def test_overlay_key_must_match_gos_view_of_the_path(self):
        """killer-case-patterns.md: a key built from `$(pwd -P)` behind a symlink is
        skipped silently, while `$PWD` matches. Built with an explicit symlink so it
        holds on any OS, not only where /tmp is one."""
        self._preflight()
        real = self._module({"go.mod": _PREFLIGHT_MOD,
                             "main.go": "package main\n\nfunc main() {}\n",
                             "main_test.go": 'package main\n\nimport "testing"\n\nfunc TestMain(t *testing.T) {}\n'})
        holder = tempfile.mkdtemp(prefix="unittest-skill-link-")
        self.addCleanup(shutil.rmtree, holder, ignore_errors=True)
        link = os.path.join(holder, "link")
        try:
            os.symlink(real, link)
        except OSError as exc:
            self.skipTest(f"cannot create a symlink here: {exc}")
        script = textwrap.dedent("""\
            cd "$LINK"
            printf 'package main\\n\\nthis does not compile\\n' > "$HOLDER/broken.go"
            for key in "$PWD/main.go" "$(pwd -P)/main.go"; do
              printf '{"Replace":{"%s":"%s"}}' "$key" "$HOLDER/broken.go" > "$HOLDER/o.json"
              if go test -overlay="$HOLDER/o.json" ./... >/dev/null 2>&1; then echo IGNORED; else echo APPLIED; fi
            done
            """)
        env = dict(_go_env(real), LINK=link, HOLDER=holder, PATH=os.path.dirname(GO) + os.pathsep + os.environ.get("PATH", ""))
        try:
            res = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=180)
        except OSError as exc:
            self.skipTest(f"cannot exec bash/go: {exc}")
        self.assertEqual(["APPLIED", "IGNORED"], res.stdout.split(), res.stdout + res.stderr)

    # 12. The PR-discovery pipeline, run as shipped in references/pr-diff-scoping.md. Only
    #     its source of file names is swapped (there is no PR here); everything after the
    #     first stage is the documented text.
    def test_shipped_pr_discovery_pipeline_resolves_packages(self):
        root = self._module({
            "go.mod": "module prdisc\n\ngo 1.22\n",
            "internal/foo/foo.go": "package foo\n\nfunc F() int { return 1 }\n",
            "main.go": "package main\n\nfunc main() {}\n",
        })
        self._preflight()
        recipe = _reference_recipe("pr-diff-scoping.md")
        source = """git diff --name-only "$BASE...HEAD" -- '*.go' \\"""
        self.assertEqual(1, recipe.count(source), f"the shipped source stage changed:\n{recipe}")
        bound = recipe.replace(source, "printf 'internal/foo/foo.go\\nmain.go\\n' \\")
        try:
            res = subprocess.run(["bash", "-c", bound], cwd=root, env=_go_env(root),
                                 capture_output=True, text=True, timeout=120)
        except OSError as exc:
            self.skipTest(f"cannot exec bash/go: {exc}")
        self.assertEqual(["prdisc", "prdisc/internal/foo"], sorted(res.stdout.split()),
                         f"{res.stdout}\n{res.stderr}")

    # 13. The command SKILL.md gives for a target's missing blocks must list exactly the
    #     never-executed ones of that file.
    def test_uncovered_block_command_lists_only_the_missed_blocks(self):
        root = self._module({
            "go.mod": "module covblk\n\ngo 1.22\n",
            "target.go": textwrap.dedent("""\
                package covblk

                func Sign(n int) string {
                \tif n < 0 {
                \t\treturn "negative"
                \t}
                \treturn "non-negative"
                }
                """),
            "other.go": "package covblk\n\nfunc Other() int { return 1 }\n",
            "target_test.go": textwrap.dedent("""\
                package covblk

                import "testing"

                func TestSign(t *testing.T) {
                \tif got := Sign(1); got != "non-negative" {
                \t\tt.Fatalf("Sign(1) = %q", got)
                \t}
                }
                """),
        })
        self._preflight()
        res = self._go(root, "test", "-coverprofile=cover.out", "./...")
        self.assertEqual(0, res.returncode, res.stdout + res.stderr)
        cmd = _skill_inline(r"^awk .*cover\.out")
        try:
            out = subprocess.run(["bash", "-c", cmd], cwd=root, capture_output=True,
                                 text=True, timeout=30)
        except OSError as exc:
            self.skipTest(f"cannot exec bash: {exc}")
        lines = out.stdout.splitlines()
        self.assertEqual(1, len(lines), f"expected the one missed block of target.go:\n{out.stdout}")
        self.assertRegex(lines[0], r"/target\.go:4\.\d+,6\.\d+$")

    # 14. The same command on the merged `-coverpkg` profile SKILL.md recommends for
    #     multi-package runs. A block is listed once per test binary there. A package
    #     without tests has no test binary; `go test` writes one more record for each of
    #     its blocks, always 0, even when another package's tests fully exercise them.
    #     Reading single records listed all three blocks of a 100%-covered function as
    #     never executed.
    def test_uncovered_block_command_holds_on_a_merged_profile(self):
        root = self._module({
            "go.mod": "module covmerge\n\ngo 1.22\n",
            "lib/lib.go": textwrap.dedent("""\
                package lib

                func Twice(n int) int {
                \tif n < 0 {
                \t\treturn 0
                \t}
                \treturn n * 2
                }
                """),
            "app/app.go": 'package app\n\nimport "covmerge/lib"\n\nfunc Run(n int) int { return lib.Twice(n) + 1 }\n',
            "app/app_test.go": textwrap.dedent("""\
                package app

                import "testing"

                func TestRun(t *testing.T) {
                \tif Run(2) != 5 || Run(-1) != 1 {
                \t\tt.Fatal("Run")
                \t}
                }
                """),
        })
        self._preflight()
        res = self._go(root, "test", "-coverpkg=./...", "-coverprofile=cover.out",
                       "-covermode=atomic", "./...")
        self.assertEqual(0, res.returncode, res.stdout + res.stderr)
        with open(os.path.join(root, "cover.out"), encoding="utf-8") as fh:
            records = [l for l in fh if "/lib.go:" in l]
        self.assertGreater(len(records), 3, "the profile no longer repeats blocks; the case is moot")
        cmd = _skill_inline(r"^awk .*cover\.out").replace("/target.go:", "/lib.go:")
        try:
            out = subprocess.run(["bash", "-c", cmd], cwd=root, capture_output=True,
                                 text=True, timeout=30)
        except OSError as exc:
            self.skipTest(f"cannot exec bash: {exc}")
        self.assertEqual("", out.stdout, "a fully covered function was listed as never executed")


if __name__ == "__main__":
    unittest.main()