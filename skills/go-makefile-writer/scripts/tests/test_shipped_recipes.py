"""Execute EVERY Makefile recipe this skill ships, from wherever it lives.

The skill ships the same capability more than once: `fmt-check` appears in both
golden templates and in the quality guide, `generate-check` in a golden template
and the guide, `install-tools` in three places. An agent reads whichever
reference the task steers it to, so a fix applied to one copy leaves the others
generating defective Makefiles. That is not a documentation-tidiness problem —
it is the same shipped defect, still shipped.

Earlier rounds tested one hand-written copy of a recipe and grepped the other
documents for a marker string. Both halves fail open: the hand-written copy can
be correct while the shipped one is not (this happened — the untracked-file hole
in `generate-check` survived a green test that held a hand-copied recipe), and a
marker string proves nothing about behaviour.

So this module does not read recipes. It extracts every one of them out of every
shipped asset, builds a Makefile around it, and runs it against fixtures where
the right answer is known — a positive case that must pass and a negative case
that must fail. A new copy of a recipe pasted into any document is picked up
automatically; a new recipe with no contract is caught by the coverage test at
the bottom, which derives what is uncovered rather than counting what is.

Every case runs on more than one shell, because the same recipe meets three:

- **as shipped** — the template's own `SHELL := bash` + `.SHELLFLAGS`. What that
  means depends on the make running it: GNU make < 3.82 (macOS's /usr/bin/make
  is 3.81) ignores `.SHELLFLAGS`, so there it is bash with NO `-e`/`pipefail`.
- **strict** — a real `bash -euo pipefail`, forced through a wrapper `SHELL` so
  it holds on every make version. This is what a Linux user (make 4.x) gets.
  Without this leg a suite run on macOS never sees `-e`, and once declared a
  diagnostic "measured to survive" that `-e` in fact swallows.
- **posix** (negative cases only) — plain `/bin/sh`. The templates exist to be
  copied, and a recipe that only propagates failure because `pipefail` happens
  to be set stops doing so the moment someone lifts it out of the header.

Requires `make`, `bash` and `git`; `go` for the cases that compile.
"""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
GO = shutil.which("go")
GIT = shutil.which("git")

# Every asset a reader could copy a Makefile recipe out of.
SHIPPED_SOURCES = [
    "references/golden/simple-project.mk",
    "references/golden/complex-project.mk",
    "SKILL.md",
    "references/makefile-quality-guide.md",
    "references/pr-checklist.md",
]

# `name:` or `name: deps ## comment`, but never `name := value`.
_TARGET_RE = re.compile(r"^([A-Za-z0-9_.%-]+)[ \t]*:(?!=)[^=\n]*$")

# Defaults for variables a recipe references but whose definition lives outside
# the extracted block. Written with `?=` and placed after the source's own
# header so a real definition always wins.
FALLBACK_PRELUDE = """
GO ?= go
BIN_DIR ?= bin
VERSION ?= v0.0.0-test
COMMIT ?= deadbeef
DATE ?= 1970-01-01T00:00:00Z
LDFLAGS ?= -X main.version=$(VERSION) -X main.commit=$(COMMIT)
BUILD_FLAGS ?= -ldflags "$(LDFLAGS)"
COVERAGE_THRESHOLD ?= 70
COVER_MIN ?= 70
GOLANGCI_LINT_VERSION ?= v2.1.0
SWAG_VERSION ?= v1.16.4
IMAGE_NAME ?= fixture
IMAGE_TAG ?= test
"""

# Forces the recipe out of bash and into a plain POSIX shell.
POSIX_SHELL_OVERRIDE = "\nSHELL := /bin/sh\n.SHELLFLAGS := -c\n"

BASH = shutil.which("bash")


def write_strict_shell(directory: Path) -> Path:
    """A SHELL that is `bash -euo pipefail` on every make version.

    `.SHELLFLAGS := -euo pipefail -c` alone does nothing on GNU make 3.81, so a
    wrapper that bakes the flags in is the only way to get the configuration a
    make 4.x user runs while the suite itself runs on macOS.
    """
    path = directory / "strict-bash"
    path.write_text(f'#!/bin/sh\nexec "{BASH}" -euo pipefail "$@"\n')
    path.chmod(0o755)
    return path


def strict_shell_override(wrapper: Path) -> str:
    return f"\nSHELL := {wrapper}\n.SHELLFLAGS := -c\n"


class Recipe:
    """One target's recipe, and where in the shipped assets it came from."""

    def __init__(self, source: str, block: int, name: str, header: str, text: str):
        self.source = source
        self.block = block
        self.name = name
        self.header = header
        self.text = text

    @property
    def origin(self) -> str:
        where = self.source if self.source.endswith(".mk") else f"{self.source} block {self.block}"
        return f"{self.name} @ {where}"

    @property
    def prereqs(self) -> list[str]:
        head = self.text.split("\n", 1)[0].split("##", 1)[0]
        return head.split(":", 1)[1].split()

    def makefile(self, prelude: str = "", shell_override: str = "") -> str:
        parts = [self.header, FALLBACK_PRELUDE, prelude, shell_override]
        # Pull in prerequisites from the SAME document. `cover-check: cover` is
        # only half a contract without the target that produces the profile it
        # reads, and hand-writing a stand-in for it would be the hand-copied
        # recipe problem all over again.
        for dep in self._resolved_prereqs(prelude):
            parts.append("\n" + dep + "\n")
        parts.append("\n" + self.text + "\n")
        return "\n".join(parts)

    def _resolved_prereqs(self, prelude: str) -> list[str]:
        out, seen, queue = [], {self.name}, list(self.prereqs)
        while queue:
            name = queue.pop(0)
            if name in seen or f"\n{name}:" in f"\n{prelude}":
                continue
            seen.add(name)
            # Same block first, then anywhere in the same document: the quality
            # guide splits `cover` and `cover-check` across two fenced blocks,
            # and a reader assembling a Makefile takes both.
            pool = ([r for r in ALL_RECIPES
                     if r.name == name and r.source == self.source and r.block == self.block]
                    or [r for r in ALL_RECIPES if r.name == name and r.source == self.source])
            if pool:
                out.append(pool[0].text)
                queue.extend(pool[0].prereqs)
        return out


def _blocks(source: str) -> list[str]:
    text = (SKILL_DIR / source).read_text()
    if source.endswith(".mk"):
        return [text]
    return re.findall(r"```make\n(.*?)```", text, re.S)


def _split_block(block: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (header, [(target_name, recipe_text), ...]) for one make block."""
    lines = block.split("\n")
    header_end = len(lines)
    recipes: list[tuple[str, str]] = []
    i = 0
    while i < len(lines):
        m = _TARGET_RE.match(lines[i])
        # A target line ending in a backslash is a CONTINUED DECLARATION, not a
        # rule — `.PHONY: a b \` wraps onto tab-indented lines that look exactly
        # like a recipe body, and used to be extracted as one.
        if (m and not lines[i].rstrip().endswith("\\")
                and i + 1 < len(lines) and lines[i + 1].startswith("\t")):
            if header_end == len(lines):
                header_end = i
            name = m.group(1)
            body = [lines[i]]
            i += 1
            while i < len(lines):
                if lines[i].startswith("\t"):
                    body.append(lines[i])
                    i += 1
                elif lines[i].strip() == "" and i + 1 < len(lines) and lines[i + 1].startswith("\t"):
                    body.append(lines[i])
                    i += 1
                else:
                    break
            recipes.append((name, "\n".join(body)))
        else:
            i += 1
    return "\n".join(lines[:header_end]), recipes


def shipped_recipes() -> list[Recipe]:
    out: list[Recipe] = []
    for source in SHIPPED_SOURCES:
        for bi, block in enumerate(_blocks(source)):
            header, recipes = _split_block(block)
            for name, text in recipes:
                out.append(Recipe(source, bi, name, header, text))
    return out


ALL_RECIPES = shipped_recipes()


def recipes_named(*names: str) -> list[Recipe]:
    return [r for r in ALL_RECIPES if r.name in names]


_GO_TEST_TAGS_RE = re.compile(r"(?:\$\(GO\)|\bgo)\s+test\b[^\n]*?\s-tags[= ](\S+)")


def tagged_test_copies(name: str) -> list[tuple[Recipe, str]]:
    """(copy of target `name`, tag) for every block whose own recipes run
    `go test -tags=<tag>`. Such a block describes a repository with test files
    behind that tag. A block without one (simple-project.mk) has no tag to pass."""
    out = []
    for r in recipes_named(name):
        tags = {tag
                for other in ALL_RECIPES if (other.source, other.block) == (r.source, r.block)
                for m in _GO_TEST_TAGS_RE.finditer(other.text)
                for tag in m.group(1).split(",")}
        out.extend((r, tag) for tag in sorted(tags))
    return out


def run_make(project: Path, target: str, env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.setdefault("GOCACHE", str(project / ".gocache"))
    env.setdefault("GOMODCACHE", str(project / ".gomodcache"))
    env["GOFLAGS"] = "-mod=mod"
    # `install-tools` calls mktemp; point it somewhere writable so the positive
    # case measures the recipe rather than the sandbox. A SUBDIRECTORY, not the
    # project itself: Go ignores a go.mod that sits in the system temp root
    # ("warning: ignoring go.mod in system temp root"), which silently broke
    # every build in the fixture.
    tmp = project / ".tmp"
    tmp.mkdir(exist_ok=True)
    env["TMPDIR"] = str(tmp)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(["make", target], cwd=project, env=env,
                          capture_output=True, text=True, timeout=120)


class RecipeExtractionTests(unittest.TestCase):
    """The extractor is the load-bearing part: if it finds nothing, every
    contract below passes vacuously."""

    def test_every_shipped_source_yields_recipes(self):
        for source in SHIPPED_SOURCES:
            with self.subTest(source=source):
                found = [r for r in ALL_RECIPES if r.source == source]
                if source == "references/pr-checklist.md":
                    continue  # prose-only today; kept in the list so a future block is picked up
                self.assertTrue(found, f"no recipes extracted from {source}")

    def test_recipe_bodies_are_tab_indented_and_non_empty(self):
        for r in ALL_RECIPES:
            with self.subTest(origin=r.origin):
                body = r.text.split("\n")[1:]
                self.assertTrue(body, f"{r.origin} has a target line but no recipe")
                for line in body:
                    if line.strip():
                        self.assertTrue(line.startswith("\t"),
                                        f"{r.origin}: recipe line not tab-indented: {line!r}")


def _fences(text: str) -> list[tuple[str, str]]:
    """(language, body) for every fenced block, paired line by line.

    A single regex with an optional language misaligns after the first untagged
    fence and reads prose as code; walking the lines keeps open and close paired.
    """
    out, lang, body = [], None, []
    for line in text.split("\n"):
        if line.startswith("```"):
            if lang is None:
                lang, body = line[3:].strip(), []
            else:
                out.append((lang, "\n".join(body)))
                lang = None
        elif lang is not None:
            body.append(line)
    return out


_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_SHELL_LOOP_RE = re.compile(r"\b(for|while)\b.*\bdo\b.*\bdone\b")


class RecipesLiveWhereTheyAreRunTests(unittest.TestCase):
    """A recipe written anywhere the extractor does not look is never run.

    SKILL.md's monorepo section carried `for m in $(MODULES); do (cd $$m && go
    mod tidy); done` as inline code in a bullet. It broke two [C] rules — no
    `|| exit 1`, no empty-list guard — and nothing noticed, because this module
    extracts ```make fences only. Measured on make 3.81: the first module's tidy
    failed and the target exited 0. So a make-escaped (`$$`) shell loop may only
    appear inside a ```make fence, and any fence that holds a recipe must be
    tagged `make` so the contracts above reach it.
    """

    DOCS = [s for s in SHIPPED_SOURCES if s.endswith(".md")]

    def test_no_make_escaped_loop_hides_in_inline_code(self):
        seen = 0
        for source in self.DOCS:
            text = (SKILL_DIR / source).read_text()
            prose = text
            for _, body in _fences(text):
                if body:
                    prose = prose.replace(body, "")
            for m in _INLINE_CODE_RE.finditer(prose):
                span = m.group(1)
                if "$$" not in span:
                    continue
                seen += 1
                with self.subTest(source=source, span=span):
                    self.assertIsNone(
                        _SHELL_LOOP_RE.search(span),
                        f"{source}: a Makefile loop in inline code is never executed by "
                        f"this suite — put it in a ```make block: `{span}`")
        self.assertGreater(seen, 0, "no make-escaped inline code found — the scanner matched nothing")

    def test_every_fence_holding_a_recipe_is_tagged_make(self):
        for source in self.DOCS:
            for lang, body in _fences((SKILL_DIR / source).read_text()):
                if lang == "make":
                    continue
                with self.subTest(source=source, lang=lang or "(untagged)"):
                    _, recipes = _split_block(body)
                    self.assertFalse(
                        recipes,
                        f"{source}: a ```{lang} block holds recipes {[n for n, _ in recipes]} "
                        "that the extractor skips — tag it ```make")


class _ContractCase(unittest.TestCase):
    """Shared fixture plumbing for the behavioural contracts."""

    NEGATIVE_LEGS = ("as shipped", "strict", "posix")
    POSITIVE_LEGS = ("as shipped", "strict")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.proj = Path(self._tmp.name)
        # Outside the project, so generate-check's git snapshots never see it.
        shell_dir = tempfile.TemporaryDirectory()
        self.addCleanup(shell_dir.cleanup)
        self.strict_shell = write_strict_shell(Path(shell_dir.name))

    def stand_ins(self, scripts: dict) -> str:
        """Write executable stand-ins for tools that CI does not have. Returns the PATH to
        use: the stand-ins, the system directories, and the bash the goldens ask for."""
        bindir = self.proj / "fakebin"
        bindir.mkdir()
        for tool, script in scripts.items():
            (bindir / tool).write_text(script)
            (bindir / tool).chmod(0o755)
        (bindir / "bash").symlink_to(BASH)
        return f"{bindir}:/usr/bin:/bin"

    def _override(self, leg: str) -> str:
        return {"as shipped": "",
                "strict": strict_shell_override(self.strict_shell),
                "posix": POSIX_SHELL_OVERRIDE}[leg]

    def _write(self, recipe: Recipe, prelude: str = "", leg: str = "as shipped") -> None:
        (self.proj / "Makefile").write_text(recipe.makefile(prelude, self._override(leg)))

    def assert_fails(self, recipe: Recipe, target: str, prelude: str = "",
                     env: dict | None = None, why: str = "", reset=None) -> None:
        """The negative case, run on every leg (see the module docstring).

        `reset` re-arms a fixture that its own first run consumes — a
        generate-check trigger, for instance, is a file the generator rewrites,
        so after one run the tree is already regenerated and the next run has
        nothing to detect. Without this the later legs silently measured a
        different, already-clean fixture.
        """
        for leg in self.NEGATIVE_LEGS:
            if reset is not None:
                reset()
            self._write(recipe, prelude, leg)
            out = run_make(self.proj, target, env)
            self.assertNotEqual(
                0, out.returncode,
                f"{recipe.origin} [{leg}] exited 0 although {why}\n"
                f"stdout: {out.stdout}\nstderr: {out.stderr}")

    def assert_passes(self, recipe: Recipe, target: str, prelude: str = "",
                      env: dict | None = None, why: str = "") -> None:
        """The positive case, as shipped and under strict bash: a recipe that
        works only without `-e`/`-u`/`pipefail` fails every make 4.x user."""
        for leg in self.POSITIVE_LEGS:
            self._write(recipe, prelude, leg)
            out = run_make(self.proj, target, env)
            self.assertEqual(
                0, out.returncode,
                f"{recipe.origin} [{leg}] failed although {why}\n"
                f"stdout: {out.stdout}\nstderr: {out.stderr}")


@unittest.skipUnless(GO, "requires the go toolchain")
class FmtCheckContractTests(_ContractCase):
    """`gofmt -l` reports unformatted files on stdout with status 0, and a parse
    error on stderr with status 2 and an EMPTY stdout. A recipe that reads only
    the output passes a tree that does not compile."""

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")

    def test_clean_tree_passes(self):
        (self.proj / "ok.go").write_text("package fixture\n\nfunc G() {}\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "fmt-check", why="the tree is gofmt-clean")

    def test_unformatted_source_fails(self):
        (self.proj / "ok.go").write_text("package fixture\n\nfunc G() {}\n")
        (self.proj / "ugly.go").write_text("package fixture\nfunc   H( ) {  }\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "fmt-check", why="a file is unformatted")

    def test_unparsable_source_fails(self):
        (self.proj / "broken.go").write_text("package fixture\nfunc broken( { }\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(
                    r, "fmt-check",
                    why="a file does not parse (gofmt exits 2 with empty stdout)")

    def test_unparsable_source_reports_which_file(self):
        """Exit code alone is not the whole contract — on EVERY shell.

        A live task run flagged this recipe as losing its diagnostic under
        `set -e`: `out=$(gofmt …); status=$?` aborts at the failing assignment,
        before `status=$?` runs, and the captured parse error is never printed.
        This test once "refuted" that by measuring on macOS, where GNU make 3.81
        ignores `.SHELLFLAGS` and `-e` was never on. The theory was right. The
        strict leg is what makes the claim falsifiable on any host.
        """
        (self.proj / "broken.go").write_text("package fixture\nfunc broken( { }\n")
        for r in recipes_named("fmt-check"):
            for leg in self.NEGATIVE_LEGS:
                with self.subTest(origin=r.origin, leg=leg):
                    self._write(r, leg=leg)
                    out = run_make(self.proj, "fmt-check")
                    combined = out.stdout + out.stderr
                    self.assertNotEqual(0, out.returncode, combined)
                    self.assertIn("broken.go", combined,
                                  f"{r.origin} [{leg}] failed without naming the file: {combined!r}")

    # Added 2026-12-07. `gofmt -l .` walks every directory, so the recipe failed on
    # files the go tool itself never builds: measured, a deliberately invalid
    # testdata fixture exited 2 and an unformatted vendor/ file exited 1, while
    # `go vet`, `go test` and `go fmt ./...` were all clean.

    def test_files_the_go_tool_skips_are_ignored(self):
        (self.proj / "ok.go").write_text("package fixture\n\nfunc G() {}\n")
        skipped = {
            "pkg/testdata/invalid_fixture.go": "package broken\n\nfunc {\n",
            "vendor/example.com/dep/dep.go": "package dep\nfunc  X( ) {}\n",
            "_scratch/s.go": "package s\nfunc  S( ) {}\n",
            ".hidden/h.go": "package h\nfunc  H( ) {}\n",
        }
        for rel, body in skipped.items():
            f = self.proj / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body)
        (self.proj / "pkg" / "pkg.go").write_text("package pkg\n\nfunc P() {}\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "fmt-check",
                                   why="the only bad files are in testdata/, vendor/, _scratch/ "
                                       "and .hidden/, which the go tool never builds")

    def test_a_real_package_next_to_testdata_is_still_checked(self):
        """The exclusion must not widen into the package that owns the fixture."""
        (self.proj / "pkg" / "testdata").mkdir(parents=True)
        (self.proj / "pkg" / "testdata" / "input.go").write_text("package broken\n\nfunc {\n")
        (self.proj / "pkg" / "broken.go").write_text("package pkg\nfunc broken( { }\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "fmt-check", why="pkg/broken.go does not parse")
        (self.proj / "pkg" / "broken.go").write_text("package pkg\nfunc   Ugly( ) {  }\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin, case="unformatted"):
                self.assert_fails(r, "fmt-check", why="pkg/broken.go is unformatted")

    def test_tree_without_go_files_passes(self):
        """`gofmt -l` with no file argument reads stdin; a recipe that could call it
        with an empty list would hang here until run_make's timeout."""
        (self.proj / "README.md").write_text("no Go here\n")
        for r in recipes_named("fmt-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "fmt-check", why="there is nothing to format")


class InstallToolsContractTests(_ContractCase):
    """`curl ... | sh` reports only sh's status, and sh given no input exits 0."""

    def _fake_curl(self, body: str) -> dict:
        bindir = self.proj / "fakebin"
        bindir.mkdir(exist_ok=True)
        (bindir / "curl").write_text(body)
        (bindir / "curl").chmod(0o755)
        # `install-tools` also runs `go install`; stub it so the contract under
        # test is the download, not network access to a module proxy.
        (bindir / "go").write_text('#!/bin/sh\ncase "$1" in env) echo "'
                                   + str(self.proj) + '";; *) exit 0;; esac\n')
        (bindir / "go").chmod(0o755)
        # BSD/macOS `mktemp` with no template ignores TMPDIR and uses the
        # Darwin per-user temp dir, which this sandbox denies — so the positive
        # case failed on the environment rather than on the recipe. The shim
        # delegates to the real mktemp with an explicit template, which BOTH
        # implementations honour, and is otherwise faithful: it creates a fresh
        # file with 0600 and prints its path.
        (bindir / "mktemp").write_text(
            '#!/bin/sh\n[ $# -gt 0 ] && exec /usr/bin/mktemp "$@"\n'
            'exec /usr/bin/mktemp "${TMPDIR:-/tmp}/tmp.XXXXXXXX"\n')
        (bindir / "mktemp").chmod(0o755)
        return {"PATH": f"{bindir}:{os.environ.get('PATH', '')}"}

    def _targets(self) -> list[Recipe]:
        return [r for r in recipes_named("install-tools") if "curl" in r.text]

    def test_download_failure_fails(self):
        env = self._fake_curl('#!/bin/sh\necho "curl: (22) 404" >&2\nexit 22\n')
        for r in self._targets():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "install-tools", env=env,
                                  why="the installer download failed (curl exit 22)")

    def test_empty_download_fails(self):
        """curl can exit 0 having written nothing — a proxy returning 204, a
        truncated transfer. Piping that into `sh` is a silent no-op."""
        env = self._fake_curl(
            '#!/bin/sh\nout=""\nwhile [ $# -gt 0 ]; do '
            'if [ "$1" = "-o" ]; then out="$2"; fi; shift; done\n'
            '[ -n "$out" ] && : > "$out"\nexit 0\n')
        for r in self._targets():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "install-tools", env=env,
                                  why="the download produced an empty installer")

    def test_installer_comes_from_the_binarys_own_tag(self):
        """Pinning the version argument while downloading `HEAD/install.sh` pins
        the binary and leaves the script that fetches it mutable. go-ci-workflow
        has CI call `make install-tools`, so the URL this recipe downloads is the
        one CI runs. Every shipped copy fetched HEAD until 2026-12-08."""
        log = self.proj / "calls.log"
        env = self._fake_curl(
            '#!/bin/sh\nout=""\n'
            f'for a in "$@"; do case "$a" in http*) echo "url $a" >> "{log}";; esac; done\n'
            'while [ $# -gt 0 ]; do if [ "$1" = "-o" ]; then out="$2"; fi; shift; done\n'
            "cat > \"$out\" <<'EOS'\n#!/bin/sh\n"
            f'for a in "$@"; do last="$a"; done\necho "version $last" >> "{log}"\nEOS\nexit 0\n')
        for r in self._targets():
            with self.subTest(origin=r.origin):
                log.unlink(missing_ok=True)
                self.assert_passes(r, "install-tools", env=env,
                                   why="the installer downloaded and ran cleanly")
                lines = log.read_text().splitlines()
                refs = {re.search(r"/golangci-lint/([^/]+)/install\.sh", l).group(1)
                        for l in lines if l.startswith("url ")}
                versions = {l.split(" ", 1)[1] for l in lines if l.startswith("version ")}
                self.assertTrue(refs and versions, f"no download or install recorded: {lines}")
                self.assertEqual(versions, refs,
                                 f"{r.origin}: installer fetched from {refs}, binary {versions}")

    def test_successful_download_passes(self):
        env = self._fake_curl(
            '#!/bin/sh\nout=""\nwhile [ $# -gt 0 ]; do '
            'if [ "$1" = "-o" ]; then out="$2"; fi; shift; done\n'
            '[ -n "$out" ] && printf \'#!/bin/sh\\nexit 0\\n\' > "$out"\nexit 0\n')
        for r in self._targets():
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "install-tools", env=env,
                                   why="the installer downloaded and ran cleanly")


@unittest.skipUnless(GIT, "requires git")
class GenerateCheckContractTests(_ContractCase):
    """`git status --porcelain` prints the same `?? path` line whatever an
    untracked file contains, and `git diff` skips untracked files, so comparing
    those two strings before and after cannot see a rewritten untracked file."""

    GENERATE = "generate:\n\t@%s\n"

    def setUp(self) -> None:
        super().setUp()
        subprocess.run(["git", "init", "-q", "."], cwd=self.proj, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.proj, check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=self.proj, check=True)
        (self.proj / "tracked.txt").write_text("base\n")
        subprocess.run(["git", "add", "tracked.txt"], cwd=self.proj, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=self.proj, check=True)

    def _prelude(self, generate_cmd: str) -> str:
        return self.GENERATE % generate_cmd

    def test_noop_generator_passes(self):
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "generate-check", self._prelude("true"),
                                   why="the generator changed nothing")

    def test_rewritten_tracked_file_fails(self):
        def reset():
            (self.proj / "tracked.txt").write_text("base\n")
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(
                    r, "generate-check",
                    self._prelude("printf 'regenerated\\\\n' > tracked.txt"),
                    why="the generator rewrote a tracked file", reset=reset)

    def test_rewritten_untracked_file_fails(self):
        def reset():
            (self.proj / "gen_out.txt").write_text("generated v1\n")
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(
                    r, "generate-check",
                    self._prelude("printf 'generated v2\\\\n' > gen_out.txt"),
                    why="the generator rewrote an already-untracked file", reset=reset)

    def test_failing_generator_fails(self):
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "generate-check",
                                  self._prelude("exit 1"),
                                  why="the generator itself failed")

    def test_preexisting_unrelated_dirt_is_not_flagged(self):
        """The other half of the contract, and the reason the check compares
        before/after instead of just asking whether the tree is clean: a
        developer's unrelated local edit must not be reported as stale codegen,
        or the target cries wolf and gets bypassed."""
        (self.proj / "tracked.txt").write_text("locally edited, nothing to do with codegen\n")
        (self.proj / "scratch.txt").write_text("untracked scratch file\n")
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "generate-check", self._prelude("true"),
                                   why="the dirt predates the generator and it changed nothing")

    def test_preexisting_deletion_with_a_noop_generator_passes(self):
        """`git ls-files --modified` lists DELETED files too.

        With `[ -f "$f" ] && echo …` as the loop body's last command, a deleted
        file makes the body exit non-zero, which becomes the `while`'s status,
        the pipeline's status and the snapshot function's status — and `set -e`
        then fails the check. One unrelated pre-existing deletion made every
        repo report stale codegen. The fix is an explicit `if`; the deletion is
        still visible because `git status --porcelain` reports it in both
        snapshots, and a deletion the generator CAUSES still differs.
        """
        (self.proj / "zzz_last.txt").write_text("committed\n")
        subprocess.run(["git", "add", "zzz_last.txt"], cwd=self.proj, check=True)
        subprocess.run(["git", "commit", "-qm", "add"], cwd=self.proj, check=True)
        (self.proj / "zzz_last.txt").unlink()
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "generate-check", self._prelude("true"),
                                   why="the deletion predates the generator, which changed nothing")

    def test_a_deletion_caused_by_the_generator_fails(self):
        """The other side of the same case — ignoring pre-existing deletions
        must not mean ignoring deletions."""
        def reset():
            (self.proj / "victim.txt").write_text("v1\n")
            subprocess.run(["git", "add", "victim.txt"], cwd=self.proj, check=True)
            subprocess.run(["git", "commit", "-qm", "victim", "--allow-empty"],
                           cwd=self.proj, check=True)
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "generate-check", self._prelude("rm -f victim.txt"),
                                  why="the generator deleted a tracked file", reset=reset)

    def test_change_to_an_already_dirty_tracked_file_is_detected(self):
        """`git status --porcelain` prints ` M tracked.txt` both before and
        after, so status alone cannot see this one either — the diff half of
        the snapshot is what catches it."""
        def reset():
            (self.proj / "tracked.txt").write_text("locally edited\n")
        for r in recipes_named("generate-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(
                    r, "generate-check",
                    self._prelude("printf 'more\\\\n' >> tracked.txt"),
                    why="an already-modified file was modified again", reset=reset)


# Every `for x in $(VAR)` loop the shipped assets contain, with a fixture whose
# FIRST item fails and whose LAST item succeeds. That ordering is the whole
# point: a loop's exit status is its last iteration's, so a fixture that fails
# on the last item passes whether or not the recipe propagates anything.
LOOP_FIXTURES = {
    "PLATFORMS": "PLATFORMS := linux/nosucharch linux/amd64\n",
    "BINARIES": "BINARIES := broken:cmd/broken fine:cmd/fine\n",
    "MODULES": "MODULES := broken-mod fine-mod\n",
}
_LOOP_VAR_RE = re.compile(r"for\s+\w+\s+in\s+\$\((\w+)\)")


def loop_recipes() -> list[tuple[Recipe, str]]:
    out = []
    for r in ALL_RECIPES:
        for var in _LOOP_VAR_RE.findall(r.text):
            out.append((r, var))
    return out


@unittest.skipUnless(GO, "requires the go toolchain")
class LoopFailurePropagationTests(_ContractCase):
    """A shell `for` loop's status is its LAST iteration's, so a broken first
    item is masked by a working second one."""

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")
        for d, src in (("cmd/api", "package main\n\nfunc main() {}\n"),
                       ("cmd/broken", "package main\nfunc main( { }\n"),
                       ("cmd/fine", "package main\n\nfunc main() {}\n")):
            (self.proj / d).mkdir(parents=True)
            (self.proj / d / "main.go").write_text(src)
        for mod, src in (("broken-mod", "package m\nfunc F( { }\n"),
                         ("fine-mod", "package m\n\nfunc F() {}\n")):
            (self.proj / mod).mkdir()
            (self.proj / mod / "go.mod").write_text(f"module example.com/{mod}\n\ngo 1.22\n")
            (self.proj / mod / "m.go").write_text(src)
        # `go mod tidy` does not parse function bodies, so the syntax error above
        # leaves it at exit 0 (measured, Go 1.26.1). What fails tidy is an import
        # it cannot resolve — offline, via GOPROXY=off below.
        (self.proj / "broken-mod" / "dep.go").write_text(
            'package m\n\nimport "example.com/nosuch/pkg"\n\nvar _ = pkg.X\n')
        # A linter that fails only in the first module, so the loop's own
        # propagation — not a missing binary — decides the outcome.
        bindir = self.proj / "fakebin"
        bindir.mkdir()
        (bindir / "golangci-lint").write_text(
            '#!/bin/sh\ncase "$PWD" in *broken-mod*) echo "lint failure" >&2; exit 1;; esac\nexit 0\n')
        (bindir / "golangci-lint").chmod(0o755)
        self.env = {"PATH": f"{bindir}:{os.environ.get('PATH', '')}", "GOPROXY": "off"}

    def test_every_loop_variable_has_a_fixture(self):
        """A new loop over a variable nobody fixtured would otherwise iterate
        zero times and pass."""
        seen = {var for _, var in loop_recipes()}
        self.assertTrue(seen, "no loops found — the loop detector matched nothing")
        missing = seen - set(LOOP_FIXTURES)
        self.assertFalse(missing, f"loop variables with no first-fails fixture: {sorted(missing)}")

    def test_first_item_failure_fails_the_target(self):
        cases = loop_recipes()
        self.assertTrue(cases, "no loop recipes extracted")
        for recipe, var in cases:
            with self.subTest(origin=recipe.origin, var=var):
                self.assert_fails(recipe, recipe.name, LOOP_FIXTURES[var], env=self.env,
                                  why=f"the first {var} item fails and a later one succeeds")

    def test_all_items_succeeding_passes(self):
        """The positive half — without it, a recipe that always fails would
        satisfy the negative case above."""
        good = {"PLATFORMS": "PLATFORMS := linux/amd64 linux/arm64\n",
                "BINARIES": "BINARIES := fine:cmd/fine\n",
                "MODULES": "MODULES := fine-mod\n"}
        for recipe, var in loop_recipes():
            with self.subTest(origin=recipe.origin, var=var):
                self.assert_passes(recipe, recipe.name, good[var], env=self.env,
                                   why=f"every {var} item succeeds")


@unittest.skipUnless(GO, "requires the go toolchain")
class AggregateEmptyListTests(_ContractCase):
    """An aggregate target whose input list comes back empty must fail. Zero
    iterations exiting 0 reads as 'every module passed' when what actually
    happened is that discovery broke."""

    def test_empty_module_list_fails(self):
        for recipe, var in loop_recipes():
            if var != "MODULES":
                continue
            with self.subTest(origin=recipe.origin):
                self.assert_fails(recipe, recipe.name, "MODULES :=\n",
                                  why="the module list is empty")


class RecipeContractCoverageTests(unittest.TestCase):
    """Every shipped recipe, COPY BY COPY, must fall into one accounted-for
    category — and each category's claim is itself checked.

    The previous version of this table asserted in prose that `cover-check` and
    `check-tools` were "covered by GoldenMakefileExecutionTests". Neither was:
    that class has no threshold test and no tool-presence test. A claim of
    coverage that nothing verifies is worse than no claim, because it stops the
    next reader from looking. So the categories below are checked, not asserted:
    a "single command" claim is rejected if the recipe composes commands, and a
    "covered by X" claim is rejected if class X does not exist or never
    mentions the recipe.
    """

    # Run against a positive and a negative fixture, every copy, in this module.
    # `build-linux` / `build-all-platforms` are NOT listed: their loop copies are
    # categorised (and run) as loop contracts first, and listing the names here
    # used to file complex-project.mk's non-loop `build-linux` as "contract"
    # although no test ever ran it. That copy is now judged as what it is — a
    # sequence of single commands, verified structurally below.
    CONTRACTED = {"fmt-check", "install-tools", "generate-check", "cover-check",
                  "check-tools", "lint", "swagger", "test-all", "lint-all", "check-fast",
                  "vuln", "fuzz", "test-api-integration", "vet"}

    # Claimed to be exercised by a class elsewhere in the suite.
    COVERED_BY = {
        "help": ("test_executable_assets", "GoldenMakefileExecutionTests"),
        "build-api": ("test_executable_assets", "RealBuildTests"),
        "clean": ("test_executable_assets", "CleanSafetyTests"),
        "version": ("test_executable_assets", "RealBuildTests"),
    }

    # No shell composition on any line, so make propagates each command's status
    # directly and there is no status to swallow. Verified structurally below.
    # Structure is not the whole story, though: `vet` used to sit here, and a
    # single command whose OWN exit status an inherited GOFLAGS=-json turns to 0
    # has nothing to swallow and still passes with findings. It has a contract now.
    SINGLE_COMMAND_OK = {
        "fmt", "tidy", "test", "test-norace", "test-short",
        "bench", "generate", "build-consumer-sync", "build-consumer-notify",
        "build-cron-cleanup", "build-migrate", "run-api", "run-consumer-sync",
        "run-consumer-notify", "run-cron-cleanup", "run-migrate",
    }

    # Genuinely not exercised here, each with the reason. No test-class claims.
    DECLARED = {
        "cover": "the only pipeline is the summary print on its own recipe line; "
                 "the test run that can fail is a separate line whose status make "
                 "propagates. Asserted below.",
        "docker-build": "needs a docker daemon",
        "docker-push": "needs a registry",
    }

    COMPOSITION = ("$$(", "|", "&&", "||", ";", "for ")

    def _category(self, r: Recipe) -> str | None:
        if _LOOP_VAR_RE.search(r.text):
            return "loop-contract"
        if r.name in self.CONTRACTED:
            return "contract"
        if not any(tok in line for line in r.text.split("\n")[1:] for tok in self.COMPOSITION):
            return "single-command"
        if r.name in self.COVERED_BY:
            return "covered-by"
        if r.name in self.DECLARED:
            return "declared"
        return None

    def test_no_shipped_recipe_is_unaccounted_for(self):
        orphans = [r.origin for r in ALL_RECIPES if self._category(r) is None]
        self.assertFalse(
            orphans,
            "shipped recipes with no contract, no structural justification and no "
            f"declared reason: {orphans}")

    def test_single_command_claims_hold(self):
        """Reject the claim if the recipe actually composes commands."""
        for r in ALL_RECIPES:
            if r.name not in self.SINGLE_COMMAND_OK:
                continue
            with self.subTest(origin=r.origin):
                for line in r.text.split("\n")[1:]:
                    for tok in self.COMPOSITION:
                        self.assertNotIn(
                            tok, line,
                            f"{r.origin} is listed as a single command but composes with {tok!r}: "
                            f"{line.strip()!r} — give it a contract instead")

    @staticmethod
    def _class_source(module_name: str, class_name: str) -> str | None:
        """Read the sibling test file rather than importing it.

        `importlib.import_module("test_executable_assets")` works under
        `python -m unittest` and fails under this repo's pytest, which runs
        with `--import-mode=importlib` and does not put the test directory on
        sys.path. Reading the file has no such dependency, and does not
        re-execute a module whose import side effects include spawning `go`.
        """
        path = pathlib.Path(__file__).with_name(f"{module_name}.py")
        if not path.exists():
            return None
        lines = path.read_text().splitlines()
        for i, line in enumerate(lines):
            if line.startswith(f"class {class_name}(") or line.startswith(f"class {class_name}:"):
                body = [line]
                for nxt in lines[i + 1:]:
                    if nxt and not nxt[0].isspace():
                        break
                    body.append(nxt)
                return "\n".join(body)
        return None

    def test_covered_by_claims_resolve_to_a_real_test(self):
        for name, (module_name, class_name) in self.COVERED_BY.items():
            with self.subTest(recipe=name):
                self.assertTrue(recipes_named(name), f"{name} is no longer shipped")
                source = self._class_source(module_name, class_name)
                self.assertIsNotNone(
                    source, f"{module_name}.{class_name} does not exist")
                self.assertIn(name, source,
                              f"{class_name} never mentions {name!r} — the coverage claim is empty")

    def test_covers_only_recipe_line_pipeline_claim(self):
        """`cover`'s exemption rests on the failing command being on its own
        line; check that rather than trusting the sentence."""
        for r in recipes_named("cover"):
            with self.subTest(origin=r.origin):
                lines = [l for l in r.text.split("\n")[1:] if l.strip()]
                self.assertNotIn("|", lines[0],
                                 f"{r.origin}: the test run must not be inside a pipeline")

    def test_no_stale_entries(self):
        shipped = {r.name for r in ALL_RECIPES}
        listed = (self.CONTRACTED | set(self.COVERED_BY) | self.SINGLE_COMMAND_OK
                  | set(self.DECLARED))
        stale = listed - shipped
        self.assertFalse(stale, f"listed but no longer shipped: {sorted(stale)}")

    def test_contracted_recipes_are_actually_reached(self):
        for name in self.CONTRACTED:
            with self.subTest(recipe=name):
                self.assertTrue(recipes_named(name), f"no shipped recipe named {name}")


class DuplicatedCapabilityTests(unittest.TestCase):
    """Where the same target is shipped in more than one document, the copies
    must not diverge on the parts that decide pass/fail."""

    #  target -> substrings every copy must contain, and why.
    INVARIANTS = {
        "fmt-check": [("2>&1", "gofmt's parse error goes to stderr"),
                      ("exit", "must exit non-zero, not just print"),
                      ("-name testdata", "gofmt walks testdata/; the go tool does not"),
                      ("-name vendor", "vendored code is not this repo's to format")],
        "generate-check": [("hash-object", "porcelain cannot see untracked content"),
                           ("--others", "untracked files must be in the snapshot")],
        "install-tools": [("-o", "download to a file rather than piping into sh")],
        "bench": [("-run=", "without it every unit test runs before the benchmarks")],
        "check-fast": [("'^--- PASS: '", "an ok line is printed even when no test ran"),
                       ("-count=1 -v", "a cached PASS is not a run, and --- PASS lines exist only under -v"),
                       ("-json=false", "inherited GOFLAGS=-json hides every --- PASS line")],
        "vet": [("-json=false", "inherited GOFLAGS=-json makes go vet exit 0 with findings")],
        "test-api-integration": [("INTERNAL_API_INTEGRATION=1", "invoking the target is the opt-in"),
                                 ("d <= depth) leaf()", "a parent test PASSes although all of its subtests skipped"),
                                 ("-json=false", "inherited GOFLAGS=-json hides every result line"),
                                 ("-count=1", "a cached PASS is not an integration run")],
        "fuzz": [("no Fuzz targets found", "an empty target list must fail"),
                 ("|| exit 1", "a failing target must stop the loop, not be followed by a passing one"),
                 ("-fuzztime=$(FUZZTIME)", "an unbounded fuzz run never ends in CI")],
    }

    def test_all_copies_share_the_deciding_construct(self):
        for name, invariants in self.INVARIANTS.items():
            copies = recipes_named(name)
            self.assertGreaterEqual(len(copies), 2, f"{name}: expected at least two copies")
            for r in copies:
                for needle, why in invariants:
                    with self.subTest(origin=r.origin, needle=needle):
                        self.assertIn(needle, r.text, f"{r.origin} is missing {needle!r} — {why}")

    def test_integration_recipe_is_the_one_api_integration_test_ships(self):
        """A repository can take `test-api-integration` from either skill, so the two
        publish one recipe under that name. The copies here are always compared with
        each other, the other skill's copy when that skill sits alongside."""
        copies = {r.origin: r.text for r in recipes_named("test-api-integration")}
        self.assertGreaterEqual(len(copies), 2, "expected the complex golden and the guide")
        expected = next(iter(copies.values()))
        sibling = SKILL_DIR.parent / "api-integration-test/references/advanced-patterns.md"
        if sibling.is_file():
            theirs = [text for block in re.findall(r"```makefile\n(.*?)```", sibling.read_text(), re.S)
                      for name, text in _split_block(block)[1] if name == "test-api-integration"]
            self.assertEqual(1, len(theirs), f"{sibling} no longer ships the target once")
            expected = theirs[0]
        for origin, text in copies.items():
            with self.subTest(origin=origin):
                self.assertEqual(expected, text)

    def test_every_go_build_uses_build_flags(self):
        """`-trimpath` lives in BUILD_FLAGS. A copy that passes
        `-ldflags "$(LDFLAGS)"` on its own builds fine and silently drops it, so
        the binary it ships is not checkout-location-independent."""
        seen = 0
        for r in ALL_RECIPES:
            for line in r.text.split("\n")[1:]:
                if re.search(r"(\$\(GO\)|\bgo)\s+build\b", line):
                    seen += 1
                    with self.subTest(origin=r.origin, line=line.strip()):
                        self.assertIn("$(BUILD_FLAGS)", line,
                                      f"{r.origin} builds without $(BUILD_FLAGS)")
        self.assertGreater(seen, 0, "no `go build` lines found — the matcher matched nothing")

    def test_cover_check_needs_no_bc(self):
        """`bc` is absent from Alpine and distroless CI images. With it missing,
        `… | bc -l || echo 1` fails the gate with a FALSE message
        ("coverage 85% < 80%") — closed, but lying about why."""
        copies = recipes_named("cover-check")
        self.assertTrue(copies)
        for r in copies:
            with self.subTest(origin=r.origin):
                self.assertIsNone(re.search(r"\bbc\b", r.text), f"{r.origin} still calls bc")


_GO_TEST_RE = re.compile(r"(\$\(GO\)|\bgo)\s+test\b")


def aggregate_targets(name: str) -> list[Recipe]:
    """Targets declared with prerequisites and NO recipe (`ci: a b c`). The
    extractor skips them — there is no body — so they are found here and given
    an empty body, which lets `_resolved_prereqs` walk them like any recipe."""
    out = []
    for source in SHIPPED_SOURCES:
        for bi, block in enumerate(_blocks(source)):
            header, _ = _split_block(block)
            for line in block.split("\n"):
                if re.match(rf"^{re.escape(name)}[ \t]*:(?!=)", line):
                    out.append(Recipe(source, bi, name, header, line + "\n\t@true"))
    return out


class CiRunsSuiteOnceTests(unittest.TestCase):
    """`ci: fmt-check lint test cover-check` with `cover-check: cover` runs the
    whole `-race` suite twice — once for `test`, again inside `cover`. Make runs
    each prerequisite once per invocation, so counting `go test` lines over
    `ci`'s prerequisite closure is what `make ci` executes."""

    def test_every_shipped_ci_runs_the_suite_once(self):
        cis = aggregate_targets("ci")
        self.assertGreaterEqual(len(cis), 3, "expected ci in both goldens and the guide")
        for r in cis:
            with self.subTest(origin=r.origin):
                closure = [r.text] + r._resolved_prereqs("")
                # Count recipe lines only: a target's `##` description that merely
                # mentions `go test` (vet's does) is not a run.
                runs = sum(len(_GO_TEST_RE.findall(line))
                           for t in closure for line in t.split("\n")[1:]
                           if not line.lstrip().startswith("#"))
                self.assertEqual(1, runs,
                                 f"{r.origin} runs `go test` {runs} times: {r.text.splitlines()[0]}")

    def test_static_count_agrees_with_make(self):
        """The closure walk above is a model of make; check it against make once."""
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(SKILL_DIR / "references/golden/simple-project.mk", Path(d) / "Makefile")
            out = subprocess.run(["make", "-n", "ci"], cwd=d, capture_output=True, text=True,
                                 timeout=60)
            self.assertEqual(0, out.returncode, out.stderr)
            self.assertEqual(1, len(_GO_TEST_RE.findall(out.stdout)), out.stdout)


class GoldenVariablesAreUsedTests(unittest.TestCase):
    """A variable a golden template defines and never reads is a promise the
    template does not keep — `PLATFORMS` sat in complex-project.mk with no
    target using it, so overriding it on the command line did nothing."""

    def test_every_defined_variable_is_referenced(self):
        for name in ("simple-project.mk", "complex-project.mk"):
            text = (SKILL_DIR / "references" / "golden" / name).read_text()
            defined = set(re.findall(r"^([A-Z][A-Z0-9_]*)\s*(?::=|\?=|\+=|=)", text, re.M))
            defined.discard("SHELL")  # read by make itself
            self.assertTrue(defined, f"{name}: no variables found — the matcher matched nothing")
            for var in sorted(defined):
                with self.subTest(golden=name, var=var):
                    self.assertRegex(text, rf"\$[({{]{var}[)}}]",
                                     f"{name} defines {var} but nothing reads it")


def gnu_make_version() -> tuple[int, int]:
    out = subprocess.run(["make", "--version"], capture_output=True, text=True).stdout
    m = re.search(r"GNU Make (\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


class ShellFlagsFactTests(unittest.TestCase):
    """SKILL.md says `.SHELLFLAGS` needs GNU make >= 3.82 and that 3.81 — the
    /usr/bin/make on every Mac — ignores it. That sentence decides how much of
    the error-propagation defence is real on a developer's laptop, so it is
    measured here against whatever make this host has, and the strict leg the
    contracts above rely on is checked to really switch pipefail on."""

    PROBE = "\nprobe:\n\t@false | true; echo pipefail-inactive\n"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _probe(self, header: str) -> subprocess.CompletedProcess:
        (self.dir / "Makefile").write_text(header + self.PROBE)
        return subprocess.run(["make", "probe"], cwd=self.dir, capture_output=True,
                              text=True, timeout=60)

    def test_shellflags_effect_matches_the_documented_version_rule(self):
        version = gnu_make_version()
        self.assertNotEqual((0, 0), version, "could not read the GNU make version")
        out = self._probe("SHELL := bash\n.SHELLFLAGS := -euo pipefail -c\n")
        if version >= (3, 82):
            self.assertNotEqual(0, out.returncode,
                                f"make {version} should honour .SHELLFLAGS: {out.stdout}")
        else:
            self.assertEqual(0, out.returncode, out.stderr)
            self.assertIn("pipefail-inactive", out.stdout,
                          f"make {version} unexpectedly honoured .SHELLFLAGS")

    def test_strict_leg_enables_pipefail_on_this_make(self):
        out = self._probe(strict_shell_override(write_strict_shell(self.dir)))
        self.assertNotEqual(0, out.returncode, out.stdout)
        self.assertNotIn("pipefail-inactive", out.stdout)

    def test_skill_md_states_the_version_requirement(self):
        text = (SKILL_DIR / "SKILL.md").read_text()
        self.assertIn("3.82", text, "SKILL.md must say .SHELLFLAGS needs GNU make >= 3.82")


@unittest.skipUnless(GO, "requires the go toolchain")
class CoverCheckContractTests(_ContractCase):
    """The coverage gate must fail below its threshold and pass above it.

    This class exists because the exemption table below used to claim
    `cover-check` was "covered by GoldenMakefileExecutionTests" — which has no
    threshold test at all. A written claim of coverage is not coverage.

    The fixture is a real module at a known coverage level rather than a stubbed
    `go tool cover`, so the awk/bc parsing of the `total:` line is under test too
    — that parsing is where the fragile-gsub defect lived historically.
    """

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")
        # Two statements, one covered: 50%.
        (self.proj / "lib.go").write_text(
            "package fixture\n\nfunc Covered() int {\n\treturn 1\n}\n\n"
            "func Uncovered() int {\n\treturn 2\n}\n")
        (self.proj / "lib_test.go").write_text(
            "package fixture\n\nimport \"testing\"\n\n"
            "func TestCovered(t *testing.T) {\n\tif Covered() != 1 {\n\t\tt.Fatal()\n\t}\n}\n")

    def test_coverage_below_the_threshold_fails(self):
        for r in recipes_named("cover-check"):
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "cover-check", "COVER_MIN := 90\nCOVERAGE_THRESHOLD := 90\n",
                                  why="coverage is 50%, below the 90% threshold")

    def test_coverage_above_the_threshold_passes(self):
        for r in recipes_named("cover-check"):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "cover-check", "COVER_MIN := 10\nCOVERAGE_THRESHOLD := 10\n",
                                   why="coverage is 50%, above the 10% threshold")


@unittest.skipUnless(GO, "requires the go toolchain")
class VetContractTests(_ContractCase):
    """`vet` is one command, so there is no status for the shell to swallow —
    which is why it used to be filed as SINGLE_COMMAND_OK. But its OWN status
    depends on the environment: with GOFLAGS=-json inherited, `go vet` prints the
    findings as JSON and exits 0 (measured, Go 1.26.1), and `make vet` / `make ci`
    passed a tree with a vet finding."""

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")
        (self.proj / "ok.go").write_text("package fixture\n\nfunc One() int { return 1 }\n")

    def _copies(self) -> list[Recipe]:
        copies = recipes_named("vet")
        self.assertGreaterEqual(len(copies), 3, "expected vet in both goldens and the guide")
        return copies

    def _add_finding(self) -> None:
        (self.proj / "vet.go").write_text(
            "package fixture\n\nimport \"sync\"\n\n"
            "func Hold(mu sync.Mutex) { mu.Lock(); mu.Unlock() }\n")

    def test_clean_tree_passes(self):
        for r in self._copies():
            for goflags in ("-mod=mod", "-mod=mod -json"):
                with self.subTest(origin=r.origin, goflags=goflags):
                    self.assert_passes(r, "vet", env={"GOFLAGS": goflags}, why="the tree is vet-clean")

    def test_finding_fails(self):
        self._add_finding()
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "vet", why="go vet reports a lock passed by value")

    def test_finding_fails_under_inherited_json_goflags(self):
        self._add_finding()
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "vet", env={"GOFLAGS": "-mod=mod -json"},
                                  why="go vet reports a finding; GOFLAGS=-json must not turn that into exit 0")

    def test_a_test_behind_a_build_tag_is_compiled(self):
        """`go vet` skips a file whose tag is not passed, so `make ci` passed a
        tagged test that no longer compiled. `TaggedTestsReachVetAndLintTests`
        checks the same with stand-ins where there is no Go."""
        copies = tagged_test_copies("vet")
        self.assertTrue(copies, "no shipped block with tagged tests has a vet target")
        for r, tag in copies:
            tagged = self.proj / "one_tagged_test.go"
            source = (f"//go:build {tag}\n\npackage fixture\n\nimport \"testing\"\n\n"
                      "func TestOneIntegration(t *testing.T) {\n\tif One() != 1 {\n\t\tt.Fatal()\n\t}\n}\n")
            with self.subTest(origin=r.origin, tag=tag, case="compiles"):
                tagged.write_text(source)
                self.assert_passes(r, "vet", why=f"the test behind {tag!r} compiles")
            with self.subTest(origin=r.origin, tag=tag, case="broken"):
                tagged.write_text(source.replace("One() != 1", "One(\"x\") != 1"))
                self.assert_fails(r, "vet", why=f"the test behind {tag!r} does not compile")


@unittest.skipUnless(GO, "requires the go toolchain")
class CheckFastContractTests(_ContractCase):
    """`check-fast` is what a coding agent's Stop hook runs before the agent may
    declare work done, so a false PASS here is a false "done".

    The negative that matters most is the one where every command exits 0:
    `go test ./...` on a module with no test files prints `[no test files]` and
    exits 0, so a recipe that trusts the exit status passes a change no test
    ever ran. An `ok` line is not enough either (2026-12-07): with `-run=^$` or
    `-skip=.` inherited through GOFLAGS go prints `ok  pkg  [no tests to run]`,
    and with `-bench` added it drops even that marker. The recipe must see a
    `--- PASS:` line, which only a test that ran prints.
    """

    SRC = ("package fixture\n\n// Clamp limits v to [lo, hi].\n"
           "func Clamp(v, lo, hi int) int {\n\tif v < lo {\n\t\treturn lo\n\t}\n"
           "\tif v > hi {\n\t\treturn hi\n\t}\n\treturn v\n}\n")
    TEST = ("package fixture\n\nimport \"testing\"\n\n"
            "func TestClamp(t *testing.T) {\n\tif got := Clamp(5, 0, 3); got != 3 {\n"
            "\t\tt.Fatalf(\"Clamp(5, 0, 3) = %d, want 3\", got)\n\t}\n}\n")

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")
        (self.proj / "clamp.go").write_text(self.SRC)
        (self.proj / "clamp_test.go").write_text(self.TEST)

    def _copies(self) -> list[Recipe]:
        copies = recipes_named("check-fast")
        self.assertTrue(copies, "no shipped check-fast recipe — every case below would pass vacuously")
        return copies

    def test_green_suite_passes(self):
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "check-fast", why="the tree is formatted, vet-clean and its test passes")

    def test_failing_test_fails(self):
        # A second, passing package prints an `ok` line, so this case fails only
        # if the recipe honours go test's exit status — the `ok` check alone
        # would wave it through.
        (self.proj / "clamp.go").write_text(self.SRC.replace("return hi", "return lo"))
        other = self.proj / "other"
        other.mkdir()
        (other / "other.go").write_text("package other\n\nfunc One() int { return 1 }\n")
        (other / "other_test.go").write_text(
            "package other\n\nimport \"testing\"\n\n"
            "func TestOne(t *testing.T) {\n\tif One() != 1 {\n\t\tt.Fatal(\"One() != 1\")\n\t}\n}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "check-fast", why="TestClamp fails although package other passes")

    def test_no_test_ran_fails(self):
        (self.proj / "clamp_test.go").unlink()
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "check-fast",
                                  why="go test exited 0 but no test ran — exit 0 alone is not evidence")

    def test_inherited_goflags_that_select_no_test_fail(self):
        """The failure the `ok`-line check shipped with: a broken test, a selection
        that runs none of it, exit 0, and an `ok` line on stdout."""
        (self.proj / "clamp.go").write_text(self.SRC.replace("return hi", "return lo"))
        for goflags in ("-mod=mod -run=^$", "-mod=mod -skip=.", "-mod=mod -run=^$ -bench=."):
            for r in self._copies():
                with self.subTest(origin=r.origin, goflags=goflags):
                    self.assert_fails(r, "check-fast", env={"GOFLAGS": goflags},
                                      why=f"GOFLAGS={goflags!r} runs no test, so nothing was verified")

    def test_failure_is_in_the_last_lines_a_stop_hook_shows(self):
        """The Stop hook that runs this target shows the agent the last 40 lines
        of its output. `-v` prints a RUN and a PASS line per test, so unfiltered,
        a later package with many tests pushes the failure out of that window."""
        (self.proj / "clamp.go").write_text(self.SRC.replace("return hi", "return lo"))
        zz = self.proj / "zz"
        zz.mkdir()
        (zz / "zz.go").write_text("package zz\n\nfunc One() int { return 1 }\n")
        # gofmt-clean on purpose: fmt-check is a prerequisite and would stop first.
        tests = "".join(f"\nfunc TestOne{i:03d}(t *testing.T) {{\n\tif One() != 1 {{\n"
                        f"\t\tt.Fatal(\"no\")\n\t}}\n}}\n" for i in range(60))
        (zz / "zz_test.go").write_text("package zz\n\nimport \"testing\"\n" + tests)
        for r in self._copies():
            for leg in self.POSITIVE_LEGS:
                with self.subTest(origin=r.origin, leg=leg):
                    self._write(r, leg=leg)
                    out = run_make(self.proj, "check-fast")
                    self.assertNotEqual(0, out.returncode)
                    tail = "\n".join((out.stdout + out.stderr).splitlines()[-40:])
                    self.assertIn("--- FAIL: TestClamp", tail,
                                  f"{r.origin} [{leg}]: the failure is not in the last 40 lines")

    def test_inherited_json_goflags_neither_hide_a_pass_nor_a_failure(self):
        """Under GOFLAGS=-json every line `go test` prints is a JSON object, so
        no `--- PASS:` line matches and a GREEN suite failed this gate; `go vet`
        meanwhile exits 0 with findings. A CI job that wants JSON test reports
        sets exactly this. Both directions are checked."""
        env = {"GOFLAGS": "-mod=mod -json"}
        for r in self._copies():
            with self.subTest(origin=r.origin, case="green"):
                self.assert_passes(r, "check-fast", env=env,
                                   why="the suite is green; GOFLAGS=-json only changes the output format")
        (self.proj / "clamp.go").write_text(self.SRC.replace("return hi", "return lo"))
        for r in self._copies():
            with self.subTest(origin=r.origin, case="red"):
                self.assert_fails(r, "check-fast", env=env, why="TestClamp fails under GOFLAGS=-json")

    def test_vet_finding_fails(self):
        # copylocks, deliberately: `go test` already runs a vet subset (printf
        # among it), so a printf finding fails the test step and would hide a
        # recipe that lost its `go vet` line. copylocks is outside that subset.
        (self.proj / "vet.go").write_text(
            "package fixture\n\nimport \"sync\"\n\n"
            "func Hold(mu sync.Mutex) { mu.Lock(); mu.Unlock() }\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "check-fast", why="go vet reports a lock passed by value")

    def test_unformatted_source_fails(self):
        (self.proj / "ugly.go").write_text("package fixture\nfunc   Ugly( ) {  }\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "check-fast", why="fmt-check is a prerequisite and the tree is unformatted")

    def test_prerequisites_include_format_and_vet(self):
        """Read the prerequisite list itself. The `##` description also says
        "fmt-check, vet", so a substring check passed with both prerequisites
        deleted."""
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assertTrue({"fmt-check", "vet"} <= set(r.prereqs),
                                f"{r.origin}: prerequisites are {r.prereqs}")

    def test_evidence_reader_never_exits_early(self):
        """`grep -q` stops reading at the first match; under pipefail the writer
        then dies of SIGPIPE and a passing run reports failure. Too timing-bound
        to provoke reliably in a fixture, so the construct itself is pinned."""
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assertNotIn("grep -q", r.text,
                                 f"{r.origin}: use `grep -c` or `grep ... >/dev/null`, not `grep -q`, behind a pipe")


@unittest.skipUnless(GO, "requires the go toolchain")
class FuzzContractTests(_ContractCase):
    """`fuzz` is the scheduled lane that actually searches; seed corpora already
    run in `test`. Two ways it can report success without fuzzing: a target list
    that came back empty (discovery broke, zero iterations), and a loop whose
    status is its LAST target's, so an early crash is followed by a clean target
    and forgotten. The crashing target is placed in the first package on purpose.
    """

    PRELUDE = "FUZZTIME := 20x\n"
    OK = ("package {pkg}\n\nimport \"testing\"\n\n"
          "func FuzzOK(f *testing.F) {{\n\tf.Add(1)\n\tf.Fuzz(func(t *testing.T, n int) {{ _ = n }})\n}}\n")
    BOOM = ("package {pkg}\n\nimport \"testing\"\n\n"
            "func FuzzBoom(f *testing.F) {{\n\tf.Add(1)\n"
            "\tf.Fuzz(func(t *testing.T, n int) {{\n\t\tt.Fatalf(\"boom on %d\", n)\n\t}})\n}}\n")

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")

    def _pkg(self, name: str, test_src: str) -> None:
        d = self.proj / name
        d.mkdir(exist_ok=True)
        (d / f"{name}.go").write_text(f"package {name}\n\nfunc V() int {{ return 1 }}\n")
        (d / f"{name}_test.go").write_text(test_src.format(pkg=name))

    def _copies(self) -> list[Recipe]:
        copies = recipes_named("fuzz")
        self.assertTrue(copies, "no shipped fuzz recipe — every case below would pass vacuously")
        return copies

    def test_clean_targets_pass(self):
        self._pkg("a", self.OK)
        self._pkg("b", self.OK)
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_passes(r, "fuzz", self.PRELUDE, why="both fuzz targets run clean")

    def test_crash_in_first_target_fails_although_a_later_one_passes(self):
        self._pkg("a", self.BOOM)
        self._pkg("b", self.OK)
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "fuzz", self.PRELUDE,
                                  why="FuzzBoom in the first package fails; FuzzOK after it passes")

    def test_no_fuzz_targets_fails(self):
        d = self.proj / "a"
        d.mkdir()
        (d / "a.go").write_text("package a\n\nfunc V() int { return 1 }\n")
        (d / "a_test.go").write_text(
            "package a\n\nimport \"testing\"\n\nfunc TestV(t *testing.T) {\n\tif V() != 1 {\n\t\tt.Fatal()\n\t}\n}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "fuzz", self.PRELUDE,
                                  why="there is no Fuzz target to run — zero iterations is not a pass")

    def test_no_fuzz_targets_names_the_reason(self):
        """Without the explicit check the empty list still fails, by accident:
        `printf '%s\\n' ""` feeds the loop one empty line and `go test ""` errors
        out with a message about a malformed path. The user must be told that
        discovery found nothing, not left to decode that."""
        d = self.proj / "a"
        d.mkdir()
        (d / "a.go").write_text("package a\n\nfunc V() int { return 1 }\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self._write(r, self.PRELUDE)
                out = run_make(self.proj, "fuzz")
                self.assertNotEqual(0, out.returncode, out.stdout + out.stderr)
                self.assertIn("no Fuzz targets found", out.stdout + out.stderr,
                              f"{r.origin}: an empty target list must say so")

    def test_listing_failure_fails(self):
        # The broken package is a DIFFERENT one from the fuzz target's, so the
        # listing still names FuzzOK: a recipe that ignores the listing's exit
        # status would fuzz it and pass. Breaking the target's own package would
        # leave the list empty and let the empty-list check mask that defect.
        self._pkg("a", self.OK)
        b = self.proj / "b"
        b.mkdir()
        (b / "b.go").write_text("package b\n\nfunc Broken() int { return \"x\" }\n")
        (b / "b_test.go").write_text("package b\n\nimport \"testing\"\n\nfunc TestB(t *testing.T) {}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "fuzz", self.PRELUDE, why="package b does not compile")


@unittest.skipUnless(GO, "requires the go toolchain")
class ApiIntegrationContractTests(_ContractCase):
    """`test-api-integration` is the one name the Makefile templates, the
    api-integration-test skill and the CI lane share. Invoking it is the opt-in,
    so it must set the run gate itself; and because `go test` exits 0 when every
    test skipped, it must also see a passing Integration test. Which result lines
    count as one is tested in IntegrationVerdictTests, without Go."""

    TAG = "//go:build integration\n\n"
    GATE_CHECKED = ("package fixture\n\nimport (\n\t\"os\"\n\t\"testing\"\n)\n\n"
                    "func TestHealthIntegration(t *testing.T) {\n"
                    "\tif os.Getenv(\"INTERNAL_API_INTEGRATION\") != \"1\" {\n"
                    "\t\tt.Fatal(\"run gate not set by the target\")\n\t}\n}\n")

    def setUp(self) -> None:
        super().setUp()
        (self.proj / "go.mod").write_text("module fixture\n\ngo 1.22\n")
        (self.proj / "fixture.go").write_text("package fixture\n")

    def _test_file(self, body: str) -> None:
        (self.proj / "health_integration_test.go").write_text(self.TAG + body)

    def _copies(self) -> list[Recipe]:
        copies = recipes_named("test-api-integration")
        self.assertTrue(copies, "no shipped test-api-integration recipe — every case would pass vacuously")
        return copies

    def test_passing_integration_test_passes(self):
        self._test_file(self.GATE_CHECKED)
        for r in self._copies():
            for goflags in ("-mod=mod", "-mod=mod -json"):
                with self.subTest(origin=r.origin, goflags=goflags):
                    self.assert_passes(r, "test-api-integration", env={"GOFLAGS": goflags},
                                       why="the target sets the gate and the Integration test passes")

    def test_all_skipped_fails(self):
        self._test_file("package fixture\n\nimport \"testing\"\n\n"
                        "func TestHealthIntegration(t *testing.T) { t.Skip(\"target env not configured\") }\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "test-api-integration",
                                  why="every Integration test skipped; go test still exits 0")

    def test_a_parent_whose_subtests_all_skipped_fails(self):
        self._test_file("package fixture\n\nimport \"testing\"\n\n"
                        "func TestHealthIntegration(t *testing.T) {\n"
                        "\tt.Run(\"live\", func(t *testing.T) { t.Skip(\"target env not configured\") })\n}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "test-api-integration",
                                  why="the only subtest skipped; go test still prints PASS for its parent")

    def test_no_integration_test_selected_fails(self):
        self._test_file("package fixture\n\nimport \"testing\"\n\nfunc TestHealth(t *testing.T) {}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "test-api-integration",
                                  why="-run Integration matches nothing; go test still exits 0")

    def test_failing_integration_test_fails(self):
        # A passing Integration test sits next to the failing one, so the
        # "an Integration test passed" check is satisfied: this case fails only
        # if the recipe honours go test's exit status.
        self._test_file(self.GATE_CHECKED + "\nfunc TestOrdersIntegration(t *testing.T) {\n"
                        "\tt.Fatal(\"upstream returned 500\")\n}\n")
        for r in self._copies():
            with self.subTest(origin=r.origin):
                self.assert_fails(r, "test-api-integration",
                                  why="TestOrdersIntegration fails although TestHealthIntegration passes")


class IntegrationVerdictTests(_ContractCase):
    """Which result lines mean "an Integration test passed". `go test` prints
    `--- PASS` for a parent test although all of its subtests skipped, so a recipe
    that accepts any such line reports a run that contacted nothing as a success.

    A stand-in `go` replays the result lines of go 1.26.1, because CI has no Go. Like
    the real tool it prints JSON events under GOFLAGS=-json unless -json=false is passed.
    """

    STAND_IN = r"""#!/bin/sh
case " $* " in *" -json=false "*) GOFLAGS= ;; esac
case "$GOFLAGS" in
  *-json*) sed 's/.*/{"Action":"output","Output":"&\\n"}/' "$RESULTS" ;;
  *) cat "$RESULTS" ;;
esac
"""
    TOP = "--- PASS: TestOrdersIntegration (0.00s)\n"
    END = "PASS\nok  \texample.com/orders\t0.331s\n"
    ALL_SKIPPED = (TOP + "    --- SKIP: TestOrdersIntegration/create (0.00s)\n"
                   "    --- SKIP: TestOrdersIntegration/list (0.00s)\n" + END)
    NOTHING_CONTACTED = {
        "every subtest skipped": ALL_SKIPPED,
        "the only subtest that passed is a parent too": (
            TOP + "    --- PASS: TestOrdersIntegration/v1 (0.00s)\n"
            "        --- SKIP: TestOrdersIntegration/v1/GET_/orders (0.00s)\n" + END),
    }
    PASSED = {
        "a test without subtests passed": TOP + END,
        "one subtest passed, another skipped": (
            TOP + "    --- SKIP: TestOrdersIntegration/create (0.00s)\n"
            "    --- PASS: TestOrdersIntegration/list (0.00s)\n" + END),
        "a test of the same name skipped its subtests in the next package": TOP + END + ALL_SKIPPED,
        "a subtest passed, a sibling whose name goes on skipped": (
            TOP + "    --- PASS: TestOrdersIntegration/GET_/orders (0.00s)\n"
            "    --- SKIP: TestOrdersIntegration/GET_/orders/42 (0.00s)\n" + END),
        "the test printed text without a final newline": '{"id":1}' + TOP + END,
    }

    def setUp(self) -> None:
        super().setUp()
        self.results = self.proj / "results.txt"
        self.env = {"PATH": self.stand_ins({"go": self.STAND_IN}), "RESULTS": str(self.results)}

    def test_a_parent_whose_subtests_all_skipped_is_not_a_pass(self):
        for run, lines in self.NOTHING_CONTACTED.items():
            self.results.write_text(lines)
            for r in recipes_named("test-api-integration"):
                with self.subTest(origin=r.origin, run=run):
                    self.assert_fails(r, r.name, env=self.env, why=run)

    def test_a_passing_test_or_subtest_is_a_pass(self):
        for run, lines in self.PASSED.items():
            self.results.write_text(lines)
            for r in recipes_named("test-api-integration"):
                for goflags in ("", "-json"):
                    with self.subTest(origin=r.origin, run=run, goflags=goflags):
                        self.assert_passes(r, r.name, env={**self.env, "GOFLAGS": goflags}, why=run)


class ToolPresenceGuardContractTests(_ContractCase):
    """A missing tool must stop the target, not be reported and skipped.

    Covers every recipe that guards on a tool being installed — `check-tools`,
    `lint`, `swagger` — because they share one shape and one failure mode. The
    guarded tool is READ OUT OF EACH RECIPE rather than assumed: a fixture that
    hides `golangci-lint` proves nothing about `swagger`, which guards `swag`,
    and a first version of this class passed it a PATH that still contained the
    very tool it was supposed to be missing.

    For a recipe guarding several tools, the fixture hides the FIRST and
    supplies the rest — a loop that reports each missing tool but never sets a
    failure flag exits with the last iteration's status, which is success.
    """

    GUARDED = ("check-tools", "lint", "swagger", "vuln")

    @staticmethod
    def _tools(recipe: Recipe) -> list[str]:
        found: list[str] = []
        for m in re.finditer(r"for\s+\w+\s+in\s+([a-zA-Z0-9_.\- ]+?);\s*do", recipe.text):
            found.extend(m.group(1).split())
        for m in re.finditer(r"command -v \$*\{?(\w[\w.-]*)\}?", recipe.text):
            name = m.group(1)
            if name not in ("tool",) and name not in found:
                found.append(name)
        return found

    def _path_with(self, present: list[str]) -> dict:
        bindir = self.proj / "fakebin"
        if bindir.exists():
            shutil.rmtree(bindir)
        bindir.mkdir()
        for tool in present:
            (bindir / tool).write_text("#!/bin/sh\nexit 0\n")
            (bindir / tool).chmod(0o755)
        # `SHELL := bash` in the golden headers is resolved through PATH, so the
        # real bash is linked in here rather than left to a directory that also
        # holds the tools being deliberately hidden (/opt/homebrew/bin has both).
        real_bash = shutil.which("bash")
        if real_bash:
            (bindir / "bash").symlink_to(real_bash)
        return {"PATH": f"{bindir}:/usr/bin:/bin"}

    def test_every_guard_recipe_names_a_tool(self):
        """Guards the fixture: an empty tool list would make both cases vacuous."""
        recipes = recipes_named(*self.GUARDED)
        self.assertTrue(recipes, "no tool-presence guards found")
        for r in recipes:
            with self.subTest(origin=r.origin):
                self.assertTrue(self._tools(r), f"{r.origin}: no guarded tool detected")

    def test_missing_first_tool_fails(self):
        for r in recipes_named(*self.GUARDED):
            with self.subTest(origin=r.origin, tools=self._tools(r)):
                self.assert_fails(r, r.name, env=self._path_with(self._tools(r)[1:]),
                                  why=f"{self._tools(r)[0]} is missing")

    def test_all_tools_present_passes(self):
        for r in recipes_named(*self.GUARDED):
            with self.subTest(origin=r.origin):
                self.assert_passes(r, r.name, env=self._path_with(self._tools(r)),
                                   why="every guarded tool is on PATH")


class TaggedTestsReachVetAndLintTests(_ContractCase):
    """`go vet` and golangci-lint skip a file whose build tag is not passed. A
    Makefile with a target for `-tags=integration` tests and a plain `vet` and
    `lint` therefore passes `make ci` although a tagged test no longer compiles
    (measured with go 1.26.1 and golangci-lint 2.16.0). go-ci-workflow relies on
    the two targets to catch it.

    Stand-in tools, because CI has neither Go nor golangci-lint. Each accepts only
    its own flag, as the real tool does, and reports the broken
    test exactly when the tag of its file is passed.
    """

    STAND_IN = r"""#!/bin/sh
tags=
while [ $# -gt 0 ]; do
  case "$1" in
    @FLAG@=*) tags="${1#*=}" ;;
    @FLAG@) shift; tags="$1" ;;
    *tags*) echo "unknown flag: $1" >&2; exit 2 ;;
  esac
  shift
done
case ",$tags," in
  *",$BROKEN_TAG,"*) echo "one_tagged_test.go:8: too many arguments in call to One" >&2; exit 1 ;;
esac
"""

    def setUp(self) -> None:
        super().setUp()
        self.path = self.stand_ins({tool: self.STAND_IN.replace("@FLAG@", flag) for tool, flag in
                                    (("go", "-tags"), ("golangci-lint", "--build-tags"))})

    def _env(self, broken_tag: str, **extra: str) -> dict:
        return {"PATH": self.path, "BROKEN_TAG": broken_tag, **extra}

    def _copies(self) -> list[tuple[Recipe, str]]:
        copies = tagged_test_copies("vet") + tagged_test_copies("lint")
        self.assertGreaterEqual(len(copies), 4, "expected vet and lint in the complex golden and the guide")
        return copies

    def test_a_broken_tagged_test_fails_both_targets(self):
        for r, tag in self._copies():
            with self.subTest(origin=r.origin, tag=tag):
                self.assert_fails(r, r.name, env=self._env(tag),
                                  why=f"a test file behind {tag!r} does not compile")

    def test_compiling_tagged_tests_pass(self):
        for r, tag in self._copies():
            with self.subTest(origin=r.origin, tag=tag):
                self.assert_passes(r, r.name, env=self._env("none"), why="every tagged test compiles")

    def test_an_exported_variable_does_not_change_what_is_compiled(self):
        """The tags are a fact about the repository, not a setting: with `?=` a
        TEST_TAGS left over in a shell or a CI job would switch the check off."""
        for r, tag in self._copies():
            with self.subTest(origin=r.origin, tag=tag):
                self.assert_fails(r, r.name, env=self._env(tag, TEST_TAGS="other"),
                                  why=f"a test file behind {tag!r} does not compile")

    def test_the_inline_commands_in_skill_md_work_and_match_the_golden(self):
        """SKILL.md states the rule with inline commands, which the extractor does
        not reach. They are run here for every tag of the example list, and have
        to be the lines complex-project.mk ships."""
        spans = [s for s in _INLINE_CODE_RE.findall((SKILL_DIR / "SKILL.md").read_text())
                 if "TEST_TAGS" in s]
        assignments = [s for s in spans if s.startswith("TEST_TAGS :=")]
        commands = [s for s in spans if "$(TEST_TAGS)" in s]
        self.assertEqual(1, len(assignments), f"expected one example assignment, found {assignments}")
        shipped = {line.strip(): r.name for r in recipes_named("vet", "lint")
                   if r.source.endswith("complex-project.mk") for line in r.text.split("\n")[1:]}
        self.assertEqual({"vet", "lint"}, {shipped.get(c, f"not in the golden: {c}") for c in commands})
        for command in commands:
            for tag in assignments[0].split(":=")[1].strip().split(","):
                for broken, ok in ((tag, False), ("none", True)):
                    with self.subTest(command=command, broken=broken):
                        (self.proj / "Makefile").write_text(
                            f"GO := go\n{assignments[0]}\nprobe:\n\t{command}\n")
                        out = run_make(self.proj, "probe", self._env(broken))
                        self.assertEqual(ok, out.returncode == 0, out.stdout + out.stderr)


@unittest.skipUnless(GO, "requires the go toolchain")
class ModuleListAgreementTests(unittest.TestCase):
    """The monorepo Makefile in SKILL.md and `discover_go_entrypoints.sh
    --modules` compute the same thing two ways, and cannot be merged into one:
    the script is a generation-time tool living in the skill directory, while
    the Makefile ships into the user's repo and has to stand alone there. So
    the two are held together by behaviour instead — same repo shapes, same
    answer.

    They had drifted. The script learned that `go env GOWORK` can print the
    literal string `off` and the Makefile did not, so on one monorepo the
    script listed both member modules and the Makefile listed none, silently.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.script = SKILL_DIR / "scripts" / "discover_go_entrypoints.sh"
        header = [r for r in ALL_RECIPES if r.source == "SKILL.md" and r.name == "test-all"]
        self.assertTrue(header, "SKILL.md no longer ships a monorepo example")
        self.header = header[0].header

    def _module(self, rel: str, pkg: str) -> None:
        d = self.repo / rel if rel != "." else self.repo
        d.mkdir(parents=True, exist_ok=True)
        (d / "go.mod").write_text(f"module example.com/{pkg}\n\ngo 1.22\n")
        (d / f"{pkg}.go").write_text(f"package {pkg}\n\nfunc F() {{}}\n")

    def _env(self, extra: dict | None = None) -> dict:
        env = {**os.environ,
               "GOCACHE": str(self.repo / ".gocache"),
               "GOMODCACHE": str(self.repo / ".gomodcache")}
        if extra:
            env.update(extra)
        return env

    def _from_makefile(self, env_extra: dict | None = None) -> set:
        (self.repo / "Makefile").write_text(
            self.header + "\n\nprint-modules:\n\t@echo $(MODULES)\n")
        out = subprocess.run(["make", "print-modules"], cwd=self.repo, env=self._env(env_extra),
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(0, out.returncode, out.stderr)
        return {str(Path(self.repo / p).resolve()) for p in out.stdout.split()}

    def _from_script(self, env_extra: dict | None = None) -> set:
        out = subprocess.run(["bash", str(self.script), "--modules"], cwd=self.repo,
                             env=self._env(env_extra), capture_output=True, text=True, timeout=60)
        self.assertEqual(0, out.returncode, f"{out.stdout}{out.stderr}")
        return {str(Path(self.repo / p).resolve()) for p in out.stdout.split()}

    def _assert_agree(self, label: str, env_extra: dict | None = None) -> None:
        script, makefile = self._from_script(env_extra), self._from_makefile(env_extra)
        self.assertTrue(script, f"{label}: the script found no modules")
        self.assertEqual(script, makefile,
                         f"{label}: script and SKILL.md Makefile disagree\n"
                         f"script:   {sorted(script)}\nmakefile: {sorted(makefile)}")

    def test_single_module(self):
        self._module(".", "one")
        self._assert_agree("single module")

    def test_multi_module_without_a_workspace(self):
        self._module("svc-a", "a")
        self._module("svc-b", "b")
        self._assert_agree("multi-module, no go.work")

    def test_workspace(self):
        self._module("svc-a", "a")
        self._module("svc-b", "b")
        (self.repo / "go.work").write_text("go 1.22\n\nuse (\n\t./svc-a\n\t./svc-b\n)\n")
        self._assert_agree("go.work active")

    def test_workspace_with_gowork_off(self):
        """The case that was silently wrong on the Makefile side."""
        self._module("svc-a", "a")
        self._module("svc-b", "b")
        (self.repo / "go.work").write_text("go 1.22\n\nuse (\n\t./svc-a\n\t./svc-b\n)\n")
        self._assert_agree("GOWORK=off", {"GOWORK": "off"})

    def test_vendor_and_testdata_modules_are_excluded_by_both(self):
        self._module("svc-a", "a")
        self._module("vendor/thing", "vendored")
        self._module("testdata/fixture", "fixturemod")
        self._assert_agree("vendor/testdata excluded")


if __name__ == "__main__":
    unittest.main()
