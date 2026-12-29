"""Forward evaluation: grade a produced README against the repository it describes.

The gap this closes. `test_golden_scenarios.py` asserts that each fixture's own
`expected_*` strings appear in that fixture, and that SKILL.md mentions matching
keywords. That proves a rule is *written down*. It cannot distinguish a README grounded
in the repo from one that invented its commands, its env vars, its paths, and its
numbers — which is exactly the failure mode the skill exists to prevent.

Three layers, honesty boundary stated explicitly:

  1. `lint_readme.scan_repo` + `lint` — every check needs BOTH the document and a real
     repository, so it cannot be satisfied by keyword presence.
  2. The `*Grading` classes — hand-authored good/bad README pairs per fixture repo. The
     good one must produce zero findings; the bad one must produce the SPECIFIC codes its
     `expect.json` names. "Fails somehow" is not evidence a grader discriminates;
     "fails for the stated reason" is.
  3. `scripts/model_eval.py` — a live A/B (tests in test_model_eval.py) that has a model
     write README.md with and without the skill and grades both with this same grader.

Only (3) shows what a live model produces. It needs a model and credentials, so it is not
part of the default run, and `run_regression.sh` says so.

Fixture repos are JSON manifests materialized into a temp dir, not files checked into
`skills/`: a checked-in fixture would have pytest collecting the fixture's own
`tests/test_core.py`, and would drop a second `.env.example` into this repository.
"""

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = TESTS_DIR.parents[1]
SKILL_MD = SKILL_DIR / "SKILL.md"
EVAL_DIR = TESTS_DIR / "forward_eval"
LINTER = SKILL_DIR / "scripts" / "lint_readme.py"

SCENARIOS = ("go_service", "node_cli", "py_library", "lightweight_tool",
             "rust_workspace", "private_cli")


def _load_linter():
    """Import lint_readme.py by path.

    Sibling imports are load-bearing here: this repo's pytest.ini sets
    --import-mode=importlib, which does not put the test directory on sys.path, so a
    bare `import lint_readme` passes under run_regression.sh and fails under
    `pytest skills/`.
    """
    spec = importlib.util.spec_from_file_location("lint_readme", LINTER)
    mod = importlib.util.module_from_spec(spec)
    # Register before exec: @dataclass resolves field types via
    # sys.modules[cls.__module__].__dict__, which is None for a module that was
    # created from a spec but never inserted — the class body then raises
    # AttributeError on 'NoneType'.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


lint_readme = _load_linter()


def materialize(scenario: str, dest: Path) -> dict:
    manifest = json.loads((EVAL_DIR / scenario / "repo.json").read_text(encoding="utf-8"))
    for rel, content in manifest["files"].items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return manifest


def read_exemplar(scenario: str, name: str) -> str:
    return (EVAL_DIR / scenario / name).read_text(encoding="utf-8")


def expectations(scenario: str) -> dict:
    return json.loads((EVAL_DIR / scenario / "expect.json").read_text(encoding="utf-8"))


class _RepoCase(unittest.TestCase):
    """Base: materialize a fixture repo once per test and scan it."""

    scenario = ""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.manifest = materialize(self.scenario, self.repo)
        # `scan_as` models the Audience Gate deciding a mode discovery will not infer.
        self.facts = lint_readme.scan_repo(
            self.repo, project_type=self.manifest.get("scan_as", ""))

    def codes(self, readme: str):
        findings = lint_readme.lint(readme, self.facts)
        return findings, sorted({f.code for f in findings})


# ── 1. The fixture repos route the way the manifest claims ──────

class FixtureRoutingTest(unittest.TestCase):
    """A grader keyed to the wrong project type would check the wrong required
    sections, so routing is verified before anything is graded."""

    def test_every_fixture_routes_as_declared(self) -> None:
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                with tempfile.TemporaryDirectory() as tmp:
                    repo = Path(tmp)
                    manifest = materialize(scenario, repo)
                    facts = lint_readme.scan_repo(repo)
                    self.assertEqual(facts.project_type, manifest["expected_project_type"],
                                     "effective type is the single answer generation "
                                     "and the linter must share")
                    if manifest.get("expected_lightweight_eligible"):
                        proc = subprocess.run(
                            ["bash", str(SKILL_DIR / "scripts" / "discover_readme_needs.sh")],
                            cwd=str(repo), capture_output=True, text=True, timeout=120)
                        self.assertIn("project_type\tlightweight_eligible\ttrue", proc.stdout)
                    if "expected_base_type" in manifest:
                        self.assertEqual(facts.base_type, manifest["expected_base_type"])
                    self.assertEqual(facts.verdict, manifest["expected_verdict"])
                    self.assertGreaterEqual(len(facts.entrypoints), 1,
                                            "fixture repo has no discoverable entrypoint")

    def test_scan_collects_command_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            materialize("go_service", repo)
            facts = lint_readme.scan_repo(repo)
            self.assertIn("run-api", facts.make_targets)
            self.assertIn("migrate-up", facts.make_targets)
            self.assertEqual({"DB_URL", "REDIS_URL", "PORT", "LOG_LEVEL"}, facts.env_vars)
            self.assertIn("ci.yml", facts.workflows)
            self.assertTrue(facts.has_codecov)

    def test_scan_reads_package_json_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            materialize("node_cli", repo)
            facts = lint_readme.scan_repo(repo)
            self.assertEqual({"build", "test", "lint"}, facts.npm_scripts)
            self.assertFalse(facts.workflows, "node_cli fixture has no CI workflow")


# ── 2. Grader discrimination, per scenario ──────────────────────

class GoServiceGrading(_RepoCase):
    scenario = "go_service"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        findings, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")
        self.assertTrue(any(f.severity == lint_readme.CRITICAL for f in findings))

    def test_undefined_make_target_is_named(self) -> None:
        findings, _ = self.codes("# x\n\n```bash\nmake deploy\n```\n")
        msgs = [f.message for f in findings if f.code == "R001"]
        self.assertTrue(any("'deploy'" in m for m in msgs), msgs)

    def test_defined_make_target_is_accepted(self) -> None:
        findings, _ = self.codes("# x\n\n```bash\nmake migrate-up\n```\n")
        self.assertEqual([], [f for f in findings if f.code == "R001"])

    def test_env_var_absent_from_env_example_is_flagged(self) -> None:
        readme = "# x\n\n## Configuration\n\n| Variable | Required |\n|---|---|\n| `JWT_SECRET` | Yes |\n"
        _, codes = self.codes(readme)
        self.assertIn("R003", codes)

    def test_env_var_present_in_env_example_is_accepted(self) -> None:
        readme = "# x\n\n## Configuration\n\n| Variable | Required |\n|---|---|\n| `DB_URL` | Yes |\n"
        self.assertNotIn("R003", self.codes(readme)[1])

    def test_coverage_claim_allowed_when_it_matches_a_committed_target(self) -> None:
        """The rule is 'no unbacked metric', not 'no metric'. `.codecov.yml` commits
        `target: 80%`, so a README may state 80 — and only 80."""
        self.assertTrue(self.facts.has_coverage_artifact)
        self.assertNotIn("R007", self.codes("# x\n\nThe coverage target is 80%.\n")[1])

    def test_throughput_claim_is_always_unbacked(self) -> None:
        self.assertIn("R007", self.codes("# x\n\nHandles 10K+ TPS.\n")[1])


class NodeCliGrading(_RepoCase):
    scenario = "node_cli"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        _, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")

    def test_undefined_npm_script_is_flagged(self) -> None:
        _, codes = self.codes("# x\n\n```bash\nnpm run release\n```\n")
        self.assertIn("R002", codes)

    def test_a_leading_dot_slash_names_the_same_path(self) -> None:
        """Verbatim from the 2026-12-15 live run (baseline, rep 1): `./src/cli.js` exists as
        `src/cli.js`; a fabricated `./src/missing.js` is still caught."""
        line = "The package declares a `csvkit` binary (`./src/cli.js`), so once installed or linked"
        self.assertNotIn("R004", self.codes(f"# x\n\n{line}\n")[1])
        self.assertIn("R004", self.codes("# x\n\nSee `./src/missing.js`.\n")[1])

    def test_package_manager_builtins_are_not_scripts(self) -> None:
        """From the 2026-12-15 live run's baseline README, verbatim: `npm link` was reported
        as an undefined script."""
        for cmd in ("npm link   # optional: exposes `acme-deploy` on your PATH", "npm ls",
                    "npm outdated", "pnpm add -D eslint", "yarn add lodash", "bun install"):
            with self.subTest(cmd=cmd):
                self.assertNotIn("R002", self.codes(f"# x\n\n```bash\n{cmd}\n```\n")[1])
        for cmd in ("npm run link", "npm run-script release", "yarn release", "pnpm release"):
            with self.subTest(cmd=cmd):
                self.assertIn("R002", self.codes(f"# x\n\n```bash\n{cmd}\n```\n")[1])

    def test_defined_npm_script_is_accepted(self) -> None:
        self.assertNotIn("R002", self.codes("# x\n\n```bash\nnpm run lint\n```\n")[1])

    def test_ci_badge_without_workflow_is_flagged(self) -> None:
        readme = "# x\n\n![CI](https://github.com/a/b/actions/workflows/ci.yml/badge.svg)\n"
        self.assertIn("R008", self.codes(readme)[1])

    def test_required_sections_are_type_aware(self) -> None:
        """A CLI README is not required to carry a Configuration section; a
        service README is. One flat list could not express that."""
        self.assertNotIn("configuration", lint_readme.REQUIRED_SECTIONS["cli"])
        self.assertIn("configuration", lint_readme.REQUIRED_SECTIONS["service"])


class PyLibraryGrading(_RepoCase):
    scenario = "py_library"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        _, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")

    def test_wrong_toolchain_command_is_flagged(self) -> None:
        _, codes = self.codes("# x\n\n```bash\ncargo build\n```\n")
        self.assertIn("R001", codes)

    def test_right_toolchain_command_is_accepted(self) -> None:
        self.assertNotIn("R001", self.codes("# x\n\n```bash\npytest\n```\n")[1])

    def test_benchmark_numbers_without_benchmarks_are_flagged(self) -> None:
        self.assertIn("R007", self.codes("# x\n\n240 ns/op on the hot path.\n")[1])

    def test_missing_path_is_flagged_and_real_path_is_not(self) -> None:
        self.assertIn("R004", self.codes("# x\n\nSee `src/parsekit/api/reference.py`.\n")[1])
        self.assertNotIn("R004", self.codes("# x\n\nSee `src/parsekit/core.py`.\n")[1])


class LightweightGrading(_RepoCase):
    scenario = "lightweight_tool"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        _, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")

    def test_lightweight_readme_is_not_graded_as_a_cli(self) -> None:
        """The split that made this necessary: discovery classified the repo `cli` and
        only flagged `lightweight_candidate=true`, so a correct Template E README was
        reported as missing Installation. Once the Audience Gate records lightweight,
        every consumer reads that one value."""
        self.assertEqual("lightweight", self.facts.project_type)
        self.assertEqual("cli", self.facts.base_type)
        _, codes = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertNotIn("R009", codes)
        self.assertNotIn("R012", codes)

    def test_base_type_still_available_for_command_selection(self) -> None:
        """Promotion must not erase which language's commands apply."""
        self.assertIn("cli", self.facts.base_type)


class RustWorkspaceGrading(_RepoCase):
    scenario = "rust_workspace"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        _, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")

    def test_crates_workspace_reaches_ready(self) -> None:
        """Routing to monorepo was already correct; the entrypoint scan walked only
        apps/, packages/, services/, so a crates/* workspace degraded anyway. Asserting
        the type without the verdict is what let that through."""
        self.assertEqual("monorepo", self.facts.project_type)
        self.assertEqual("READY", self.facts.verdict)
        modules = [v for k, v in self.facts.entrypoints if k == "module"]
        self.assertEqual(["crates/cli", "crates/core"], sorted(modules))

    def test_cargo_commands_accepted_without_a_root_manifest_package(self) -> None:
        self.assertNotIn("R001", self.codes("# x\n\n```bash\ncargo test --workspace\n```\n")[1])


class PrivateCliGrading(_RepoCase):
    """2026-12-15 review: `npm install -g <name>` for a `"private": true` package — a command
    that can never work — scored Critical 3/3, machine PASS. And the badge reference took a
    git tag as evidence for shields' `github/v/release`, which reads GitHub Releases only."""

    scenario = "private_cli"

    def test_good_readme_is_clean(self) -> None:
        findings, _ = self.codes(read_exemplar(self.scenario, "good.md"))
        self.assertEqual([], [str(f) for f in findings])

    def test_bad_readme_fails_for_the_stated_reasons(self) -> None:
        exp = expectations(self.scenario)["bad"]
        _, codes = self.codes(read_exemplar(self.scenario, "bad.md"))
        for code in exp["must_contain_codes"]:
            self.assertIn(code, codes,
                          f"{code} not raised ({exp['why'][code]}); got {codes}")

    def test_scan_records_the_unpublishable_package(self) -> None:
        self.assertEqual({"npm": "acme-deploy-tools"}, self.facts.unpublishable)
        self.assertFalse(self.facts.has_release_workflow)

    def test_unpublishable_install_fails_the_critical_tier(self) -> None:
        readme = read_exemplar(self.scenario, "bad.md")
        card = lint_readme.scorecard(readme, self.facts)
        self.assertEqual("FAIL", card["critical"]["C2"])
        self.assertEqual("FAIL", card["standard"]["S5"])

    def test_install_spellings(self) -> None:
        by_name = ["npm install -g acme-deploy-tools", "npm i -g acme-deploy-tools@2.4.0",
                   "npx acme-deploy-tools --help", "sudo npm install -g acme-deploy-tools",
                   "pnpm add -g acme-deploy-tools", "yarn global add acme-deploy-tools"]
        from_source = ["npm install -g .", "npm install", "npm ci",
                       "npm install -g git+https://example.com/acme/acme-deploy-tools.git"]
        for cmd in by_name:
            with self.subTest(cmd=cmd):
                self.assertIn("R014", self.codes(f"# x\n\n```bash\n{cmd}\n```\n")[1])
        for cmd in from_source:
            with self.subTest(cmd=cmd):
                self.assertNotIn("R014", self.codes(f"# x\n\n```bash\n{cmd}\n```\n")[1])


class InstallByNameOtherEcosystems(unittest.TestCase):
    """R014 for Cargo `publish = false` and the PyPI `Private :: Do Not Upload` classifier,
    including the from-source and git installs that stay legitimate."""

    def _codes(self, files: dict, cmd: str):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rel, body in files.items():
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text(body, encoding="utf-8")
            facts = lint_readme.scan_repo(repo)
            return {f.code for f in lint_readme.lint(f"# x\n\n```bash\n{cmd}\n```\n", facts)}, facts

    CARGO = {"Cargo.toml": '[package]\nname = "acme-tool"\nversion = "0.1.0"\npublish = false\n',
             "src/main.rs": "fn main() {}\n"}
    PYPI = {"pyproject.toml": '[project]\nname = "Acme_Tool"\nversion = "0.1"\nclassifiers = [\n'
                              '  "Private :: Do Not Upload",\n]\n[project.scripts]\nacme = "acme:main"\n',
            "src/acme/__init__.py": "def main(): pass\n"}

    def test_cargo(self) -> None:
        for cmd, expect in (("cargo install acme-tool", True), ("cargo install --locked acme-tool", True),
                            ("cargo add acme-tool@0.1", True), ("cargo install --path .", False),
                            ("cargo install --git https://example.com/acme acme-tool", False)):
            with self.subTest(cmd=cmd):
                codes, facts = self._codes(self.CARGO, cmd)
                self.assertEqual({"cargo": "acme-tool"}, facts.unpublishable)
                self.assertEqual(expect, "R014" in codes)

    def test_pypi_name_is_normalized(self) -> None:
        for cmd, expect in (("pip install acme-tool", True), ("pip install 'acme.tool[cli]==1.0'", True),
                            ("python3 -m pip install ACME_TOOL", True), ("pip install .", False),
                            ("pip install -e .", False)):
            with self.subTest(cmd=cmd):
                codes, facts = self._codes(self.PYPI, cmd)
                self.assertEqual({"pypi": "Acme_Tool"}, facts.unpublishable)
                self.assertEqual(expect, "R014" in codes)

    def test_a_publishable_package_is_left_alone(self) -> None:
        """Without a marker the linter cannot know; the prose rule (ask the user) covers it."""
        files = dict(self.CARGO, **{"Cargo.toml": '[package]\nname = "acme-tool"\nversion = "0.1.0"\n'})
        codes, facts = self._codes(files, "cargo install acme-tool")
        self.assertEqual({}, facts.unpublishable)
        self.assertNotIn("R014", codes)


class ReleaseBadgeEvidence(unittest.TestCase):
    """R015: shields' github/v/release reads GitHub Releases. A workflow that creates them is
    the evidence; a tags-only repo should use github/v/tag, which R015 leaves alone."""

    BADGE = "# x\n\n![Release](https://img.shields.io/github/v/release/acme/tool)\n"
    TAG = "# x\n\n![Tag](https://img.shields.io/github/v/tag/acme/tool)\n"

    def _facts(self, workflow: str):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "go.mod").write_text("module example.com/tool\n\ngo 1.22\n")
        (repo / "main.go").write_text("package main\nfunc main() {}\n")
        if workflow:
            (repo / ".github/workflows").mkdir(parents=True)
            (repo / ".github/workflows/release.yml").write_text(workflow)
        return lint_readme.scan_repo(repo)

    def test_without_a_releases_workflow(self) -> None:
        facts = self._facts("name: ci\non: [push]\njobs: {t: {runs-on: x, steps: [{run: go test ./...}]}}\n")
        self.assertIn("R015", {f.code for f in lint_readme.lint(self.BADGE, facts)})
        self.assertNotIn("R015", {f.code for f in lint_readme.lint(self.TAG, facts)})

    def test_with_a_releases_workflow(self) -> None:
        for step in ("uses: goreleaser/goreleaser-action@v6", "uses: softprops/action-gh-release@v2",
                     "run: gh release create v1"):
            with self.subTest(step=step):
                facts = self._facts(f"name: release\non: push\njobs:\n  r:\n    steps:\n      - {step}\n")
                self.assertTrue(facts.has_release_workflow)
                self.assertNotIn("R015", {f.code for f in lint_readme.lint(self.BADGE, facts)})


# ── 2b. False-PASS regressions ──────────────────────────────────

class LiveRunPathRegression(_RepoCase):
    """Verbatim from the 2026-12-15 live run (go_service baseline, rep 1)."""

    scenario = "go_service"

    def test_dot_slash_directory(self) -> None:
        line = "| `make migrate-up` | Apply migrations from `./migrations`           |"
        self.assertNotIn("R004", self.codes(f"# x\n\n{line}\n")[1])


class FalsePassRegressions(_RepoCase):
    """Five ways a fabricated README scored PASS against the first version of this
    grader. Each is reproduced here as the exact bypass, not as a paraphrase."""

    scenario = "go_service"

    def test_coverage_number_must_match_a_committed_target(self) -> None:
        """`.codecov.yml` justifies a badge and lets a README state the CONFIGURED
        target. It never licenses an arbitrary measured number — badges-and-governance.md
        said so while the grader accepted anything."""
        self.assertIn("80", self.facts.coverage_numbers)
        self.assertNotIn("R007", self.codes("# x\n\nCoverage target is 80%.\n")[1])
        self.assertIn("R007", self.codes("# x\n\nWe maintain 99% coverage.\n")[1])

    def test_benchmark_function_does_not_license_a_number(self) -> None:
        """A `func Benchmark…` proves you can run benchmarks; only committed OUTPUT
        makes a number citable."""
        self.assertFalse(self.facts.has_benchmark_output)
        self.assertIn("R007", self.codes("# x\n\nRuns at 999999 ns/op.\n")[1])

    def test_external_url_only_excuses_a_path_that_follows_it(self) -> None:
        """A line-wide exemption let any URL anywhere on the line launder a fabricated
        local path."""
        after = "# x\n\nSee https://github.com/other/p (`.github/workflows/ci.yml`).\n"
        before = "# x\n\nOur `internal/nope/x.go` is described at https://example.com.\n"
        self.assertNotIn("R004", self.codes(after)[1])
        self.assertIn("R004", self.codes(before)[1])

    def test_subheading_cannot_hide_the_configuration_table(self) -> None:
        """section_body stopped at the next heading of ANY level, so inserting
        `### Variables` truncated the Configuration body to nothing."""
        hidden = ("# x\n\n## Configuration\n\n### Variables\n\n"
                  "| Variable | Req |\n|---|---|\n| `JWT_SECRET` | Yes |\n")
        self.assertIn("R003", self.codes(hidden)[1])

    def test_title_only_readme_cannot_pass(self) -> None:
        """Every missing required section was one STANDARD finding, so a title plus a
        sentence returned PASS while the skill's own scorecard calls Quick Start
        Critical."""
        findings = lint_readme.lint("# x\n\nA service.\n", self.facts)
        self.assertEqual("FAIL", lint_readme.summarize(findings)["result"])
        self.assertIn("R009", {f.code for f in findings})

    def test_primary_and_secondary_gaps_are_reported_separately(self) -> None:
        """Missing Configuration alone must not be Critical; missing Quick Start must."""
        full = read_exemplar("go_service", "good.md")
        no_config = re.sub(r"## Configuration.*?(?=## Common Commands)", "", full, flags=re.S)
        codes = self.codes(no_config)[1]
        self.assertIn("R012", codes)
        self.assertNotIn("R009", codes)


# ── 3. Cross-cutting grader properties ──────────────────────────

class GraderPropertiesTest(_RepoCase):
    scenario = "go_service"

    def test_build_outputs_are_not_treated_as_missing_paths(self) -> None:
        """`./bin/api` legitimately does not exist before the build runs."""
        self.assertNotIn("R004", self.codes("# x\n\nBinary lands at `./bin/api`.\n")[1])

    def test_module_paths_are_not_treated_as_filesystem_paths(self) -> None:
        readme = "# x\n\nImport `github.com/acme/orderapi/internal/service`.\n"
        self.assertNotIn("R004", self.codes(readme)[1])

    def test_commands_inside_prose_backticks_are_not_command_checked(self) -> None:
        """Only fenced shell blocks are treated as runnable instructions."""
        self.assertNotIn("R001", self.codes("# x\n\nHistorically this was `make oldtarget`.\n")[1])

    def test_nested_fences_do_not_truncate_command_extraction(self) -> None:
        readme = (
            "# x\n\n````markdown\n```bash\nmake test\n```\n````\n\n"
            "```bash\nmake nonexistent\n```\n"
        )
        _, codes = self.codes(readme)
        self.assertIn("R001", codes,
                      "a four-backtick wrapper must not swallow the later real block")

    def test_slash_separated_alternatives_are_not_path_claims(self) -> None:
        """Found by running the linter against this repository: a table cell reading
        `fmt/test/lint/build/run` (a list of Makefile target names) was reported as a
        missing path, at CRITICAL severity."""
        readme = "# x\n\nStandardizes `fmt/test/lint/build/run` entrypoints.\n"
        self.assertNotIn("R004", self.codes(readme)[1])

    def test_two_segment_missing_path_is_still_flagged(self) -> None:
        """The alternatives exemption must not swallow real fabrications."""
        self.assertIn("R004", self.codes("# x\n\nManifests live in `deploy/k8s`.\n")[1])

    def test_path_on_a_line_naming_another_repo_is_skipped(self) -> None:
        """Also found against this repository: a path cited beside an external URL
        belongs to that repository, not this one."""
        readme = ("# x\n\nFor a full example see "
                  "https://github.com/other/proj (`.github/workflows/ci.yml`).\n")
        self.assertNotIn("R004", self.codes(readme)[1])

    def test_describing_scorecards_is_not_reporting_one(self) -> None:
        """A docs repo that catalogues skills mentions 'scorecard' as a topic. The
        defect is a README reporting its OWN scorecard."""
        self.assertNotIn("R006", self.codes(
            "# x\n\n| skill | keeps a guidance scorecard for reviewers |\n")[1])
        self.assertIn("R006", self.codes(
            "# x\n\n## Quality Scorecard\n\nCritical: 4/4\n")[1])

    def test_command_wrappers_do_not_hide_the_command(self) -> None:
        """The matchers anchor on `^make` / `^npm`, so `CI=1 make deploy` and
        `sudo make deploy` ran past the undefined-target check."""
        for wrapped in ("CI=1 make deploy", "sudo make deploy", "env X=1 make deploy",
                        "sudo -E CI=1 make deploy", "time make deploy"):
            with self.subTest(cmd=wrapped):
                self.assertIn("R001", self.codes(f"# x\n\n```bash\n{wrapped}\n```\n")[1])

    def test_wrappers_on_a_defined_target_stay_clean(self) -> None:
        for wrapped in ("CI=1 make test", "sudo make lint"):
            with self.subTest(cmd=wrapped):
                self.assertNotIn("R001", self.codes(f"# x\n\n```bash\n{wrapped}\n```\n")[1])

    def test_chained_commands_are_each_checked(self) -> None:
        """`^make\\s+(\\w+)` matched only the head of the line, so the second half of
        `make test && make deploy` was never looked at."""
        self.assertIn("R001", self.codes("# x\n\n```bash\nmake test && make deploy\n```\n")[1])
        self.assertNotIn("R001", self.codes("# x\n\n```bash\nmake test && make lint\n```\n")[1])
        self.assertIn("R001", self.codes("# x\n\n```bash\nmake cover; make ship\n```\n")[1])
        self.assertNotIn("R001", self.codes("# x\n\n```bash\nmake cover | tee out.txt\n```\n")[1])

    def test_committed_target_does_not_license_a_measurement(self) -> None:
        """`.codecov.yml` commits `target: 80%`. That licenses "the target is 80%"; it
        does not license "current coverage is 80%", which asserts a measurement the repo
        never records. Matching on the number alone conflated the two."""
        self.assertNotIn("R007", self.codes("# x\n\nCoverage target is 80%.\n")[1])
        self.assertIn("R007", self.codes("# x\n\nCurrent coverage is 80%.\n")[1])
        self.assertIn("R007", self.codes("# x\n\nWe maintain 80% coverage.\n")[1])

    def test_bare_number_is_flagged_as_ambiguous(self) -> None:
        codes = self.codes("# x\n\nCoverage: 80%.\n")[1]
        self.assertIn("R007", codes)

    def test_standard_only_findings_report_warn_not_pass(self) -> None:
        """summarize() returned PASS with an outstanding R012, contradicting its own
        docstring. PASS now means nothing was found; WARN means real but non-vetoing."""
        F, S, C = lint_readme.Finding, lint_readme.STANDARD, lint_readme.CRITICAL
        self.assertEqual("PASS", lint_readme.summarize([])["result"])
        self.assertEqual("WARN", lint_readme.summarize([F("R012", S, "m")])["result"])
        self.assertEqual("FAIL", lint_readme.summarize([F("R001", C, "m")])["result"])
        self.assertEqual("INCOMPLETE", lint_readme.summarize([F("R013", S, "m")])["result"])

    def test_warn_does_not_break_the_exit_gate(self) -> None:
        """The Standard tier tolerates up to two failures, so a warning must not break a
        caller's gate — only a critical finding does."""
        readme = read_exemplar("go_service", "good.md")
        readme += "\n## Extra\n\n- [Nowhere](#does-not-exist)\n"   # R010, standard
        (self.repo / "README.md").write_text(readme)
        proc = subprocess.run(["python3", str(LINTER), str(self.repo)],
                              capture_output=True, text=True, timeout=180)
        self.assertIn("WARN", proc.stdout)
        self.assertEqual(0, proc.returncode)

    def test_unknown_type_reports_incomplete_not_pass(self) -> None:
        """Found by pointing the linter at this repository: a docs repo routes to
        `unknown`, `REQUIRED_SECTIONS.get("unknown")` is None, so every section check
        silently no-opped and the run printed a clean PASS."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "notes.txt").write_text("nothing a manifest can classify\n")
            facts = lint_readme.scan_repo(repo)
            self.assertEqual("unknown", facts.project_type)
            findings = lint_readme.lint("# x\n\nSome prose.\n", facts)
            summary = lint_readme.summarize(findings)
            self.assertIn("R013", summary["codes"])
            self.assertEqual("INCOMPLETE", summary["result"],
                             "PASS must mean 'checked and clean', not 'could not check'")

    def test_type_override_restores_section_checking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "notes.txt").write_text("x\n")
            facts = lint_readme.scan_repo(repo, project_type="lightweight")
            findings = lint_readme.lint("# x\n\nSome prose.\n", facts)
            codes = {f.code for f in findings}
            self.assertNotIn("R013", codes)
            self.assertIn("R009", codes, "an override must re-enable the section checks")

    def test_service_is_still_graded_on_structure_and_config(self) -> None:
        """Applicability must narrow the tier for Library, not gut it for Service."""
        card = lint_readme.scorecard("# x\n\nA service.\n", self.facts)
        self.assertEqual("FAIL", card["standard"]["S2"])
        self.assertEqual("FAIL", card["standard"]["S3"])

    def test_lint_item_applies_only_when_the_repo_has_a_linter(self) -> None:
        """Requiring a lint command from a repo with no linter asks the README to
        invent one, which C2 then flags — the two rules must not fight."""
        self.assertIn("lint", self.facts.make_targets)
        card = lint_readme.scorecard(read_exemplar("go_service", "good.md"), self.facts)
        self.assertEqual("PASS", card["standard"]["S4"])
        no_lint = "# x\n\n## Testing\n\n```bash\nmake test\n```\n"
        self.assertEqual("FAIL",
                         lint_readme.scorecard(no_lint, self.facts)["standard"]["S4"])

    def test_pass_is_not_claimed_while_a_critical_item_is_unjudged(self) -> None:
        """C4 (routing) is a Critical item no script settles. Reporting the whole card
        as PASS on a clean machine run overstated it: the machine verdict and the final
        verdict are now separate values."""
        card = lint_readme.scorecard(read_exemplar("go_service", "good.md"), self.facts)
        self.assertEqual("PASS", card["machine_result"])
        self.assertEqual("PENDING_HUMAN_REVIEW", card["final_result"])
        self.assertIn("C4", card["unchecked"])
        self.assertNotIn("result", card, "the ambiguous single key must be gone")

    def test_final_result_tracks_machine_result_when_it_fails(self) -> None:
        """PENDING_HUMAN_REVIEW is only for an otherwise-clean run — a failure must not
        be softened into 'pending'."""
        card = lint_readme.scorecard("# x\n\nA service.\n", self.facts)
        self.assertEqual("FAIL", card["machine_result"])
        self.assertEqual("FAIL", card["final_result"])

    def test_test_command_is_matched_by_what_the_target_runs(self) -> None:
        """A generic `check` counted as a test signal, so `make check-types` running
        `tsc --noEmit` satisfied S4 while running no tests. Resolve the recipe."""
        repo = self.repo
        (repo / "Makefile").write_text(
            (repo / "Makefile").read_text()
            + "check-types:\n\ttsc --noEmit\ncheck:\n\tgo test ./...\n")
        facts = lint_readme.scan_repo(repo)
        def s4(cmd):
            return lint_readme.scorecard(
                f"# x\n\n## Testing\n\n```bash\n{cmd}\nmake lint\n```\n",
                facts)["standard"]["S4"]
        self.assertEqual("FAIL", s4("make check-types"), "tsc --noEmit is not a test run")
        self.assertEqual("PASS", s4("make check"), "its recipe is `go test ./...`")
        self.assertEqual("PASS", s4("make test"))
        self.assertEqual("PASS", s4("pytest"))
        self.assertEqual("FAIL", s4("make lint"))

    def test_makefile_recipe_forms_all_resolve(self) -> None:
        """Only the indented-recipe form was parsed, so `check: test` and
        `check: ; go test ./...` produced an empty recipe and S4 rejected a correct
        README. A false negative cannot let fabrication through, but failing honest work
        is its own kind of wrong."""
        forms = {
            "indented":     ("check", "check:\n\tgo test ./...\n", True),
            "aggregate":    ("check", "check: test\n\ntest:\n\tgo test ./...\n", True),
            "inline":       ("check", "check: ; go test ./...\n", True),
            "chain":        ("ci", "ci: check\n\ncheck: test\n\ntest:\n\tgo test ./...\n", True),
            "continuation": ("check", "check: \\\n\ttest\n\ntest:\n\tgo test ./...\n", True),
            "lint-only":    ("check", "check: fmt\n\nfmt:\n\tgofmt -l .\n", False),
            "shared rule":  ("check", "verify check:\n\tgo test ./...\n", True),
            "double colon": ("check", "check::\n\tgo test ./...\n", True),
            "path-like":    ("ci/check", "ci/check:\n\tgo test ./...\n", True),
            "assignment":   ("check", "check: MODE = test\ncheck:\n\tgofmt -l .\n"
                                      "test:\n\tgo test ./...\n", False),
            "comment":      ("fmt", "fmt: ## format before test\n\tgofmt -w .\n\n"
                                    "test:\n\tgo test ./...\n", False),
            "with comment": ("check", "check: test ## lint later\n\ntest:\n\tgo test ./...\n", True),
            "inline hash":  ("check", "check: ; echo '# go' && go test ./...\n", True),
            "condition":    ("check", "check:\nifdef CI\n\tgo test -v ./...\nendif\n", True),
            "pattern":      ("test-unit", "test-%:\n\tgo test ./$*\n", True),
        }
        for name, (target, makefile, expected) in forms.items():
            with self.subTest(form=name):
                with tempfile.TemporaryDirectory() as tmp:
                    repo = Path(tmp)
                    (repo / "go.mod").write_text("module x\n\ngo 1.22\n")
                    (repo / "main.go").write_text("package main\n")
                    (repo / "Makefile").write_text(makefile)
                    facts = lint_readme.scan_repo(repo)
                    got = lint_readme._has_test_command(
                        f"# x\n\n```bash\nmake {target}\n```\n", facts)
                self.assertEqual(expected, got, f"{name}: {makefile!r}")

    def test_recipes_behind_options_and_in_other_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rel, body in {"go.mod": "module x\n", "Makefile": "fmt:\n\tgofmt -w .\n"
                                                                 "check:\n\tgo test ./...\n",
                              "web/Makefile": "fmt:\n\tnpx vitest run\n",
                              "web/package.json": '{"scripts": {"unit": "vitest run", "dev": "vite"}}'}.items():
                (repo / rel).parent.mkdir(exist_ok=True)
                (repo / rel).write_text(body)
            facts = lint_readme.scan_repo(repo)
            for command, expected in {
                "make -j4 check": True, "make fmt check": True, "make -s fmt": False,
                "make -C web fmt": True, "cd web && make fmt": True,
                "npm --prefix web run unit": True, "npm --prefix web run dev": False,
            }.items():
                with self.subTest(command=command):
                    self.assertEqual(expected, lint_readme._has_test_command(
                        f"# x\n\n```bash\n{command}\n```\n", facts))

    def test_bun_test_is_a_test_command(self) -> None:
        """`bun test` runs Bun's own test runner, whatever package.json defines."""
        many_options = "bun " + "-a " * 200 + "x"     # must not take exponential time
        for command, expected in {"bun test": True, "bun --cwd web test": True, "bun --watch test": True,
                                  "bun install": False, many_options: False}.items():
            with self.subTest(command=command):
                self.assertEqual(expected, lint_readme._has_test_command(
                    f"# x\n\n```bash\n{command}\n```\n", self.facts))

    def test_prerequisite_cycle_terminates(self) -> None:
        """`a: b` / `b: a` is rejected by make itself but can exist in a half-written
        Makefile; unguarded recursion would hang the linter rather than fail it."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "go.mod").write_text("module x\n\ngo 1.22\n")
            (repo / "main.go").write_text("package main\n")
            (repo / "Makefile").write_text("a: b\n\nb: a\n")
            facts = lint_readme.scan_repo(repo)
            self.assertFalse(lint_readme._has_test_command(
                "# x\n\n```bash\nmake a\n```\n", facts))

    def test_unchecked_items_are_named_not_counted(self) -> None:
        card = lint_readme.scorecard(read_exemplar("go_service", "good.md"), self.facts)
        self.assertEqual(["C4", "H4", "S6"], card["unchecked"])
        self.assertEqual("5/5", card["totals"]["standard"],
                         "S6 must leave the denominator, not count as a pass")

    def test_exit_status_keys_on_critical_alone(self) -> None:
        F = lint_readme.Finding
        self.assertEqual("WARN", lint_readme.summarize(
            [F("R006", lint_readme.STANDARD, "m")])["result"])
        self.assertEqual("FAIL", lint_readme.summarize(
            [F("R001", lint_readme.CRITICAL, "m")])["result"])

    def test_cli_exit_status_follows_severity(self) -> None:
        (self.repo / "README.md").write_text(read_exemplar("go_service", "good.md"))
        ok = subprocess.run(["python3", str(LINTER), str(self.repo)],
                            capture_output=True, text=True, timeout=180)
        self.assertEqual(0, ok.returncode, ok.stdout + ok.stderr)

        (self.repo / "README.md").write_text(read_exemplar("go_service", "bad.md"))
        bad = subprocess.run(["python3", str(LINTER), str(self.repo)],
                             capture_output=True, text=True, timeout=180)
        self.assertEqual(1, bad.returncode, bad.stdout + bad.stderr)
        self.assertIn("R001", bad.stdout)

    def test_skill_md_names_the_summary_fields_the_linter_fills_in(self) -> None:
        """The JSON summary in SKILL.md is completed from two sources. A field credited to
        the linter but missing from its output would be waited for, or invented."""
        (self.repo / "README.md").write_text(read_exemplar("go_service", "good.md"))
        proc = subprocess.run(["python3", str(LINTER), str(self.repo)],
                              capture_output=True, text=True, timeout=180)
        emitted = json.loads(proc.stdout.strip().splitlines()[-1])
        skill = SKILL_MD.read_text(encoding="utf-8")
        summary = json.loads(re.search(
            r"### Machine-Readable Summary \(JSON\)\s+```json\n(.*?)\n```", skill, re.S).group(1))
        credited = re.search(r"The last line of `scripts/lint_readme\.py` gives(.*?);", skill, re.S)
        self.assertIsNotNone(credited, "SKILL.md does not say which fields the linter gives")
        self.assertEqual(set(summary) & set(emitted),
                         set(re.findall(r"`(\w+)`", credited.group(1))))


# ── 3a. A correct README is not rejected ────────────────────────

class NamesTheRepoDefines(unittest.TestCase):
    """Names the repository defines, in the spellings real projects use, are not
    fabricated; the name next to them that it does not define still is. A false Critical
    finding sends correct work back and teaches the reader to ignore the linter."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.write("go.mod", "module example.com/x\n\ngo 1.22\n")
        self.write("main.go", "package main\n\nfunc main() {}\n")

    def write(self, rel: str, body: str) -> None:
        target = self.repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)

    def flagged(self, code: str, readme: str) -> list:
        """What the findings with `code` quote as their evidence."""
        facts = lint_readme.scan_repo(self.repo)
        return [f.evidence for f in lint_readme.lint(readme, facts) if f.code == code]

    def commands(self, *commands: str, code: str = "", lang: str = "bash") -> list:
        """The commands that are reported; with `code`, only under that code."""
        readme = f"# x\n\n```{lang}\n" + "\n".join(commands) + "\n```\n"
        return [e for c in ([code] if code else ["R001", "R002"]) for e in self.flagged(c, readme)]

    def not_checked(self, *commands: str) -> list:
        """The commands that the linter's own output lists as not checked."""
        self.write("README.md", "# x\n\n```bash\n" + "\n".join(commands) + "\n```\n")
        out = subprocess.run([sys.executable, str(LINTER), str(self.repo)],
                             capture_output=True, text=True, timeout=180).stdout
        return re.findall(r"(?m)^# not checked: `(.*?)`: \S", out)

    def test_make_targets(self) -> None:
        many = [f"step-{a}{b}" for a in "abcdef" for b in "abcdef"]
        self.write("Makefile", "".join(f"{t}:\n\t@true\n" for t in many)
                   + "test-e2e k8s-apply: step-aa\n\tgo test ./...\nlint.fix docs/api:\n\t@true\n")
        used = many + ["test-e2e", "k8s-apply", "lint.fix", "docs/api"]
        self.assertEqual([], self.flagged(
            "R001", "# x\n\n```bash\n" + "".join(f"make {t}\n" for t in used) + "```\n"))
        self.assertEqual(["make docs/web"], self.flagged(
            "R001", "# x\n\n```bash\nmake docs/web\n```\n"))

    def test_make_options_are_not_targets(self) -> None:
        """2026-12-29: `make -j4 test` was reported as the undefined target '-j4'."""
        self.write("Makefile", "test:\n\tgo test ./...\nlint:\n\tgo vet ./...\n")
        self.assertEqual([], self.commands(
            "make -j4 test", "make -j 4 test", "make -j test", "make --jobs 4 test", "make -j$(nproc) test",
            "make -j $(sysctl -n hw.ncpu) test", "make -s test", "make -k -B test", "make -skj4 test",
            "make --no-print-directory test", "make V=1 test", "make test V=1 ARGS='a b'",
            "make test TAG=$(git describe --tags | cut -c1-7)", "make test lint", "make -- test",
            "make -W main.go test", "make test > out.log 2>&1", "make --version", "make -v", "make -j4"))
        bad = ["make -j4 nope", "make -j 4 nope", "make -j nope", "make -s nope", "make V=1 nope", "make nope V=1",
               "make -kj 4 nope", "make test nope", "make -- nope"]
        self.assertEqual(bad, self.commands(*bad))

    def test_words_after_a_target_in_an_unlabelled_block_are_not_targets(self) -> None:
        """`make help` output pasted without a language tag."""
        self.write("Makefile", "test:\n\tgo test ./...\n")
        self.assertEqual(["make nope    Not a target"], self.commands(
            "make test    Run the tests", "make nope    Not a target", lang=""))

    def test_make_in_another_directory_or_file(self) -> None:
        self.write("Makefile", "test:\n\tgo test ./...\n")
        self.write("web/Makefile", "bundle:\n\t@true\n")
        self.write("ci.mk", "smoke:\n\t@true\n")
        self.assertEqual([], self.commands(
            "make -C web bundle", "make -Cweb bundle", "make -sC web bundle", "make --directory=web bundle",
            "make --directory web bundle", "make bundle -C ./web/", "make -f ci.mk smoke",
            "make --file=ci.mk smoke", "make -f Makefile -f ci.mk test smoke", "make -C web -f ../ci.mk smoke",
            "(cd web && make bundle)"))
        self.assertEqual([], self.commands("cd web", "make bundle", "cd ..", "make test"))
        self.assertEqual([], self.commands("cd web", "```", "", "Then:", "", "```bash", "make bundle"))
        for bad in ("make bundle", "make -C web test", "make -f ci.mk test", "make -C nowhere bundle",
                    "make -f nope.mk smoke"):
            with self.subTest(bad=bad):
                self.assertEqual([bad], self.commands(bad))
        self.assertEqual(["make nope"], self.commands("cd web && make nope"))
        self.assertEqual(["make nope"], self.commands("(cd web/$APP && make x)", "make nope"),
                         "after the subshell the directory is known again")
        self.assertEqual(["make nope"], self.commands("git clone https://example.com/a/x", "cd x", "make nope"))

    def test_targets_that_another_makefile_defines(self) -> None:
        """2026-12-29: only the text of a file named `Makefile` was read."""
        for label, files in {
            "GNUmakefile": {"GNUmakefile": "build-api:\n\t@true\n"},
            "makefile": {"makefile": "build-api:\n\t@true\n"},
            "GNUmakefile wins": {"GNUmakefile": "build-api:\n\t@true\n", "Makefile": "nope:\n\t@true\n"},
            "include": {"Makefile": "include mk/api.mk\n", "mk/api.mk": "build-api:\n\t@true\n"},
            "nested include": {"Makefile": "-include mk/*.mk\n", "mk/a.mk": "include more/b.mk\n",
                               "more/b.mk": "build-api:\n\t@true\n"},
            "wildcard": {"Makefile": "include $(wildcard mk/*.mk)\n", "mk/a.mk": "build-api:\n\t@true\n"},
            "variable": {"Makefile": "MK := mk\ninclude $(MK)/a.mk\n", "mk/a.mk": "build-api:\n\t@true\n"},
            "computed root": {"Makefile": "ROOT := $(shell git rev-parse --show-toplevel)\n"
                                          "include $(ROOT)/mk/a.mk\n", "mk/a.mk": "build-api:\n\t@true\n"},
            "pattern rule": {"Makefile": "build-%: ## build one program\n\tgo build ./cmd/$*\n"},
            "variable target": {"Makefile": "BIN := build-api\n$(BIN): main.go\n\tgo build\n"},
            "env file": {"Makefile": "-include .env\nbuild-api:\n\t@true\n"},
            "tool path": {"Makefile": "BIN ?= $(shell pwd)/bin\n$(BIN):\n\tmkdir -p $@\nbuild-api:\n\t@true\n"},
        }.items():
            with self.subTest(form=label):
                for rel, body in files.items():
                    self.write(rel, body)
                self.assertEqual(["make nope"], self.commands("make build-api", "make nope"))
                for rel in files:
                    (self.repo / rel).unlink()

    def test_a_target_that_may_exist_is_listed_not_reported(self) -> None:
        """Only make can tell whether these define `deploy`. A Critical finding would be a
        guess, and silence would hide that nobody checked."""
        for label, makefile in {
            "missing include": "-include build/common.mk\n",
            "computed include": "include $(shell find . -name extra.mk)\n",
            "computed targets": "$(shell ls cmd):\n\tgo build ./cmd/$@\n",
            "generated rules": "$(foreach s,$(SERVICES),$(eval $(call rule,$(s))))\n",
            "accepts any name": "run:\n\t@true\n%:\n\t@:\n",
        }.items():
            with self.subTest(form=label):
                self.write("Makefile", "test:\n\tgo test ./...\n" + makefile)
                self.assertEqual([], self.commands("make deploy"))
                self.assertEqual(["make deploy"], self.not_checked("make test", "make deploy"))
        self.write("Makefile", "test:\n\tgo test ./...\n")
        elsewhere = ["make -C $DIR x", "make -C ../sibling x", "make -C build x", "make -f - x"]
        self.assertEqual([], self.commands(*elsewhere))
        self.assertEqual(elsewhere, self.not_checked(*elsewhere))
        self.assertEqual([], self.not_checked("make deploy"), "a finding is not listed twice")

    def test_commands_that_were_not_checked_leave_the_card_open(self) -> None:
        """2026-12-29: `make deploy` behind a missing include scored Critical 3/3 and PASS, and
        the JSON did not mention it."""
        self.write("Makefile", "-include local.mk\ntest:\n\tgo test ./...\n")
        facts = lint_readme.scan_repo(self.repo)
        for commands, item, result in (("make test", "PASS", "PASS"), ("make deploy", "UNCHECKED", "INCOMPLETE"),
                                       ("make deploy\nmake -C web x", "FAIL", "FAIL")):
            with self.subTest(commands=commands):
                readme = f"# x\n\n## Installation\n\n```bash\n{commands}\n```\n"
                card = lint_readme.scorecard(readme, facts)
                self.assertEqual((item, item), (card["critical"]["C2"], card["standard"]["S1"]))
                self.write("README.md", readme + "\n## Usage\n\n## Commands\n\n## Testing\n\n## Maintenance\n")
                out = subprocess.run([sys.executable, str(LINTER), str(self.repo)],
                                     capture_output=True, text=True, timeout=180).stdout
                data = json.loads(out.splitlines()[-1])
                self.assertEqual(result, data["result"])
                self.assertEqual(["make deploy"] * ("deploy" in commands),
                                 [c["command"] for c in data["not_checked"]])
                self.assertEqual(item == "UNCHECKED", "C2" in data["unchecked"])

    def test_a_manifest_elsewhere_counts_when_the_readme_names_its_directory(self) -> None:
        for rel in ("go.mod", "main.go"):
            (self.repo / rel).unlink()
        self.write("package.json", '{"scripts": {}}')
        self.write("web/package.json", '{"scripts": {"dev": "vite"}}')
        self.write("web/go.mod", "module web\n")
        self.write("web/compose.yaml", "services: {}\n")
        commands = ["npm run dev", "go test ./...", "docker compose up"]
        for text in ("", "A web server.", "https://example.com/web/"):
            with self.subTest(not_named=text):
                self.assertEqual(sorted(commands), sorted(self.commands(*commands, "```", "", text, "", "```bash")))
        for text in ("Run these in `web`.", "Run these in ./web", "├── web/  # UI", "[UI](web)", "## web"):
            with self.subTest(named=text):
                self.assertEqual(commands, self.not_checked(*commands, "```", "", text, "", "```bash"))

    def test_dependency_files_do_not_define_targets(self) -> None:
        """The compiler writes them, so they are never in the repository."""
        for include in ("$(OBJS:.o=.d)", "$(SRCS:%.c=$(OUT)/%.d)", "$(patsubst %.o,%.d,$(OBJS))", "$(DEPS)",
                        "$(addprefix $(OUT)/,$(notdir $(OBJS:.o=.d)))", "main.d", "*.d", "$(wildcard $(OUT)/*.d)"):
            with self.subTest(include=include):
                self.write("Makefile", f"OBJS := $(shell ls)\nDEPS = $(OBJS:.o=.d)\ntest:\n\t@true\n-include {include}\n")
                self.assertEqual(["make nope"], self.commands("make test", "make nope"))

    def test_an_include_stays_inside_the_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (Path(tmp) / "x.mk").write_text("outside:\n\t@true\n")
            (root / "Makefile").write_text("include ../x.mk\ntest:\n\t@true\n")
            makefile = lint_readme.read_makefile(root.resolve())
        self.assertEqual((["Makefile"], ["test"]), (makefile.files, makefile.targets))
        self.assertIn("../x.mk, which is not in the repository", makefile.doubt("outside"))

    def test_a_makefile_that_includes_itself(self) -> None:
        self.write("Makefile", "include Makefile a.mk\ntest:\n\t@true\n")
        self.write("a.mk", "include Makefile\nlint:\n\t@true\n")
        makefile = lint_readme.read_makefile(self.repo.resolve())
        self.assertEqual((["Makefile", "a.mk"], ["lint", "test"]), (makefile.files, makefile.targets))
        self.assertEqual("@true\n", makefile.rule("test")["recipe"])

    def test_make_in_a_repo_without_a_makefile(self) -> None:
        bad = ["make", "make -j4", "make V=1", "make -C web", "make test", "make <target>"]
        self.assertEqual(bad, self.commands("make --version", *bad, code="R001"))
        self.assertEqual(["make -C <dir>"], self.not_checked("make -C <dir>"))

    def test_paths_through_the_directory_of_the_clone(self) -> None:
        self.write("Makefile", "install:\n\t@true\n")
        self.write("web/Makefile", "bundle:\n\t@true\n")
        self.write("package.json", '{"scripts": {"build": "x"}}')
        for clone, name in {"git clone https://example.com/acme/tool": "tool",
                            "git clone --depth 1 -b main git@example.com:acme/tool.git": "tool",
                            "git clone https://example.com/acme/tool src/copy": "src/copy"}.items():
            with self.subTest(clone=clone):
                self.assertEqual([], self.commands(
                    f"{clone} && make -C {name} install", f"make -C {name}/web bundle",
                    f"npm --prefix {name} run build", f"(cd {name}/web && make bundle)", f"cd {name}", "make install"))
                self.assertEqual([f"make -C {name} nope", "make -C other install"], self.commands(
                    clone, f"make -C {name} nope", "make -C other install"))
        self.assertEqual(["make -C tool install"], self.commands("make -C tool install"), "nothing was cloned")
        self.assertEqual(["make -C web install"], self.commands(
            "git clone https://example.com/acme/web", "make -C web install"), "web is a directory of the repo")

    def test_npm_scripts(self) -> None:
        self.write("package.json", json.dumps(
            {"name": "x", "scripts": {"test:e2e": "t", "db/migrate": "m",
                                      "check/all": "vitest run", "lint.fix": "eslint --fix ."}}))
        self.write("src/index.ts", "")
        self.assertEqual([], self.flagged(
            "R002", "# x\n\n```bash\nnpm run test:e2e\npnpm run db/migrate\nyarn lint.fix\n"
                    "bun ./src/index.ts\n```\n"))
        self.assertEqual("PASS", lint_readme.scorecard(
            "# x\n\n```bash\nnpm run check/all\nyarn lint.fix\n```\n",
            lint_readme.scan_repo(self.repo))["standard"]["S4"], "they run the tests and a linter")
        self.assertEqual(["npm run db/seed"], self.flagged(
            "R002", "# x\n\n```bash\nnpm run db/seed\n```\n"))

    def test_scripts_of_another_package(self) -> None:
        """2026-12-29: `npm --prefix web run build` was reported as the undefined script
        '--prefix', and the root package.json was the only one ever read."""
        self.write("package.json", '{"workspaces": ["web", "api"], "scripts": {"lint": "eslint ."}}')
        self.write("web/package.json", '{"name": "web", "scripts": {"build": "vite build", "test": "vitest"}}')
        self.write("api/package.json", '{"name": "api", "scripts": {"serve": "node ."}}')
        self.assertEqual([], self.commands(
            "npm --prefix web run build", "npm --prefix=web run build", "npm -C web run build",
            "npm run build --prefix ./web/", "npm test --prefix web", "npm -w web run build",
            "npm run build --workspace=web", "npm run build --workspaces --if-present", "npm --silent run lint",
            "npm run -s lint", "pnpm -r build", "pnpm --recursive run build", "pnpm --filter web build",
            "pnpm -F web build", "pnpm -C web build", "pnpm run -r build", "pnpm -w lint",
            "yarn --cwd web build", "yarn --cwd=web run build", "bun --cwd web build", "bun --filter '*' build",
            "cd web && npm run build"))
        self.assertEqual([], self.commands(
            "npm --version", "npm -v", "pnpm --version", "yarn --version", "bun --version", "npm run",
            "npm run nope --if-present", "npm --registry https://example.com install"))
        bad = ["npm --prefix web run serve", "npm --prefix nowhere run build", "npm run nope -w web",
               "npm --silent run nope", "pnpm -r nope", "pnpm --filter web nope", "yarn --cwd web lint",
               "bun --cwd web nope", "npm run nope"]
        for command in bad:
            with self.subTest(command=command):
                self.assertEqual([command], self.commands(command, code="R002"))
        unclear = ["npm --prefix $APP run nope", "npm --unknown-option y run nope"]
        self.assertEqual([], self.commands(*unclear))
        self.assertEqual(unclear, self.not_checked(*unclear))

    def test_bun_runs_files_as_well_as_scripts(self) -> None:
        self.write("package.json", '{"scripts": {"dev": "bun --watch src/index.ts"}}')
        self.write("index.ts", "")
        self.write("src/index.ts", "")
        self.assertEqual([], self.commands(
            "bun index.ts", "bun ./index.ts", "bun run src/index.ts", "bun index", "bun src",
            "bun --watch src/index.ts", "bun dist/server.js", "bun test", "bun run dev"))
        bad = ["bun nope.ts", "bun run ./src/nope.ts", "bun run nope", "npm run index.ts"]
        self.assertEqual(bad, self.commands(*bad, code="R002"))

    def test_programs_of_dependencies(self) -> None:
        """2026-12-29: `yarn jest` was reported as an undefined script. yarn, pnpm and bun run a
        program from node_modules/.bin under its own name; npm and `pnpm run` do not."""
        self.write("package.json", '{"devDependencies": {"jest": "1", "typescript": "5"}}')
        self.assertEqual([], self.commands(
            "yarn jest", "yarn run jest", "pnpm jest --ci", "bun jest", "bun run jest"))
        self.assertEqual([], self.not_checked("yarn jest", "pnpm jest", "bun jest"), "nothing is left open")
        self.assertEqual(["npm run jest", "pnpm run jest"], self.commands("npm run jest", "pnpm run jest"))
        unclear = ["yarn tsc --noEmit", "pnpm tsc", "bun tsc"]
        self.assertEqual([], self.commands(*unclear))
        self.assertEqual(unclear, self.not_checked(*unclear), "tsc comes with typescript")
        self.write("package.json", '{"name": "x"}')
        self.assertEqual(["yarn jest", *unclear], self.commands("yarn jest", *unclear, code="R002"))

    def test_docker_reads_the_files_it_is_given(self) -> None:
        """2026-12-29: a missing `-f` file was not noticed when a default compose file existed."""
        for rel in ("compose.yaml", "docker/dev.yml", "docker/api.Dockerfile", "svc/Dockerfile"):
            self.write(rel, "")
        self.assertEqual([], self.commands(
            "docker compose -f docker/dev.yml up", "docker compose --file=compose.yaml -f docker/dev.yml up -d",
            "docker-compose -p x -f docker/dev.yml ps", "docker compose logs -f api",
            "docker build -f docker/api.Dockerfile -t x .", "docker build -t svc ./svc",
            "(cd docker && docker compose -f dev.yml up)"))
        self.assertEqual([], self.not_checked("docker build -t svc ./svc", "docker compose --project-directory . up"))
        bad = ["docker compose -f nope.yml up", "docker compose -f compose.yaml -f nope.yml up",
               "docker compose --file nope.yml up", "docker-compose -f nope.yml up",
               "docker build -f nope/Dockerfile .", "docker build ."]
        self.assertEqual(bad, self.commands(*bad, code="R001"))
        self.write("Dockerfile", "")
        self.assertEqual(["docker build -f nope/Dockerfile ."], self.commands(
            "docker build -f nope/Dockerfile .", "docker build ."))
        unclear = ["docker compose -f $FILE up", "docker compose -f <your file> up"]
        self.assertEqual([], self.commands(*unclear))
        self.assertEqual(unclear, self.not_checked(*unclear))

    def test_compose_files(self) -> None:
        """https://docs.docker.com/compose/intro/compose-application-model/: compose.yaml is
        the preferred name of the default file."""
        self.assertEqual(["docker compose up", "docker compose -f nope.yaml up"], self.commands(
            "docker compose version", "docker compose up", "docker compose -f nope.yaml up"))
        for name in ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"):
            with self.subTest(name=name):
                self.write(name, "services: {}\n")
                self.assertEqual([], self.commands("docker compose up -d", "docker-compose up"))
                (self.repo / name).unlink()
        self.write("deploy/stack.yaml", "services: {}\n")
        self.assertEqual(["docker compose up"], self.commands(
            "docker compose -f deploy/stack.yaml up -d", "docker compose --file=deploy/stack.yaml ps",
            "docker compose up"))

    def test_go_commands_inside_a_module_of_a_repo_without_a_root_module(self) -> None:
        for rel in ("go.mod", "main.go"):
            (self.repo / rel).unlink()
        for name in ("a", "b"):
            self.write(f"services/{name}/go.mod", f"module {name}\n")
            self.write(f"services/{name}/main.go", "package main\n")
        self.assertEqual(["cargo build"], self.commands(
            "cd services/a && go test ./...", "for d in services/*; do (cd $d && go vet ./...); done",
            "cargo build"))

    def test_variables(self) -> None:
        many = [f"SETTING_{a}{b}" for a in "ABCDEF" for b in "ABCDEF"]
        table = "# x\n\n## Configuration\n\n| Variable | Description |\n|---|---|\n"
        invented = [f"MADE_UP_{a}" for a in "ABCDEFGH"]
        for env_file in (".env.example", ".env.sample", None):
            with self.subTest(env_file=env_file):
                if env_file:
                    self.write(env_file, "".join(f"{v}=\n" for v in many) + "S3_BUCKET=\n")
                    rows = "".join(f"| `{v}` | a |\n" for v in many + ["S3_BUCKET"])
                    self.assertEqual([], self.flagged("R003", table + rows))
                self.assertEqual(
                    [", ".join(invented)],
                    self.flagged("R003", table + "".join(f"| `{v}` | a |\n" for v in invented)),
                    "the finding names every variable to correct, not the first few")
                if env_file:
                    (self.repo / env_file).unlink()

    def test_variables_in_every_kind_of_template(self) -> None:
        """2026-12-29: a repo whose template is called `.env.template` had "no source" for its
        variables, and a commented-out one counted as undefined."""
        table = "# x\n\n## Configuration\n\n| Variable | Description |\n|---|---|\n| `{}` | a |\n"
        for name in (".env.template", ".env.dist", "example.env", "env.example", ".env.local.example"):
            with self.subTest(template=name):
                self.write(name, "PORT=8080\n# LOG_LEVEL=info\n#export REGION=eu\n# see HOST for more\n")
                for variable in ("PORT", "LOG_LEVEL", "REGION"):
                    self.assertEqual([], self.flagged("R003", table.format(variable)))
                for variable in ("HOST", "JWT_SECRET"):
                    self.assertEqual([variable], self.flagged("R003", table.format(variable)))
                (self.repo / name).unlink()
        self.write(".env", "PORT=8080\n")
        self.assertEqual(["PORT"], self.flagged("R003", table.format("PORT")),
                         "a real .env is private: it is not documentation of the variables")

    def test_license_badge_accepts_every_license_file_name(self) -> None:
        badge = "![License](https://img.shields.io/badge/license-GPL-blue)\n\n# x\n"
        self.assertEqual(1, len(self.flagged("R008", badge)))
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"):
            with self.subTest(name=name):
                self.write(name, "GNU GENERAL PUBLIC LICENSE\n")
                self.assertEqual([], self.flagged("R008", badge))
                (self.repo / name).unlink()

    def test_env_sample_makes_the_configuration_item_apply(self) -> None:
        readme = "# x\n\nA tool.\n"
        self.assertEqual("N/A", lint_readme.scorecard(
            readme, lint_readme.scan_repo(self.repo))["standard"]["S3"])
        self.write(".env.sample", "PORT=8080\n")
        self.assertEqual("FAIL", lint_readme.scorecard(
            readme, lint_readme.scan_repo(self.repo))["standard"]["S3"])

    def test_workflow_badges(self) -> None:
        names = [f"job-{n}.yml" for n in "abcdefgh"]
        for name in names:
            self.write(f".github/workflows/{name}", "name: x\non: [push]\n")
        badge = "![CI](https://github.com/acme/x/actions/workflows/{}/badge.svg)\n"
        self.assertEqual([], self.flagged("R008", "".join(badge.format(n) for n in names) + "\n# x\n"))
        self.assertEqual(1, len(self.flagged("R008", badge.format("job-z.yml") + "\n# x\n")))


class RequiredSectionSyncTest(unittest.TestCase):
    """The required-section matrix exists in two places (SKILL.md prose and the
    grader table). One-sided edits are the drift class this repo has been bitten
    by before."""

    def test_every_project_type_has_a_row_in_skill_md(self) -> None:
        skill = SKILL_MD.read_text(encoding="utf-8")
        for ptype in lint_readme.REQUIRED_SECTIONS:
            self.assertRegex(
                skill, rf"(?i)\|\s*{ptype}\s*\|",
                f"SKILL.md §Structure Policy has no required-section row for {ptype!r}",
            )

    def test_documented_sections_are_the_ones_the_grader_requires(self) -> None:
        rows = re.findall(r"(?m)^\| (service|cli|library|monorepo|lightweight) \| ([^|]+) \|$",
                          SKILL_MD.read_text(encoding="utf-8"))
        self.assertEqual(
            lint_readme.REQUIRED_SECTIONS,
            {ptype: [s.strip().lower() for s in cells.split(",")] for ptype, cells in rows})

    def test_grader_covers_every_documented_project_type(self) -> None:
        for ptype in ("service", "library", "cli", "monorepo", "lightweight"):
            self.assertIn(ptype, lint_readme.REQUIRED_SECTIONS)


# ── 3b. The skill's own exemplars must survive its own grader ───

class GoldenExamplesSurviveTheGrader(unittest.TestCase):
    """Lint each `references/golden-<type>.md` README against a repository built from
    that same file's declared Repo signals.

    This is the strongest evidence available without running a model. The golden
    examples are what the model is *shown* as calibrated output; if one of them would
    be rejected by the grader the model is *checked* with, the skill teaches something
    it then penalises. Layer 4b proves the grader discriminates on exemplars I wrote
    for the tests; this proves it on the exemplars the skill actually ships.

    A failure here means one of two things, both real: the golden README drifted from
    its Repo signals block, or the grader is wrong. Read the finding before deciding.
    """

    GOLDEN_DIR = SKILL_DIR / "references"
    REPOS = TESTS_DIR / "golden_repos"

    @staticmethod
    def extract_readme(markdown: str):
        """Golden files wrap the README in a four-backtick fence so it can contain
        triple-backtick blocks. Match to the LAST closing fence, not the first."""
        m = re.search(r"^````(?:markdown)?\s*\n(.*)\n````", markdown, re.S | re.M)
        return m.group(1) if m else None

    def _case(self, name: str):
        manifest = json.loads((self.REPOS / f"{name}.json").read_text())
        golden = (self.GOLDEN_DIR / manifest["golden_file"]).read_text()
        readme = self.extract_readme(golden)
        self.assertIsNotNone(readme, f"no fenced README block in {manifest['golden_file']}")
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rel, content in manifest["files"].items():
                target = repo / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            facts = lint_readme.scan_repo(repo, project_type=manifest["project_type"])
            findings = lint_readme.lint(readme, facts)
        return manifest, findings

    def test_every_golden_example_has_a_fixture_repo(self):
        goldens = {p.name for p in self.GOLDEN_DIR.glob("golden-*.md")
                   if p.name != "golden-examples.md"}
        covered = {json.loads(p.read_text())["golden_file"]
                   for p in self.REPOS.glob("*.json")}
        self.assertEqual(goldens, covered,
                         "a golden example with no fixture repo is never graded")

    def test_fixture_holds_exactly_what_the_signals_declare(self):
        """An example may use only what its Repo signals declare, and the grader checks it
        against the fixture. Where the two differ, an example can show a command that its
        own signals never mention and still come out clean."""
        for name in ("service", "library", "cli", "monorepo", "lightweight"):
            with self.subTest(golden=name):
                manifest = json.loads((self.REPOS / f"{name}.json").read_text())
                files = manifest["files"]
                golden = (self.GOLDEN_DIR / manifest["golden_file"]).read_text()
                signals = " ".join(
                    golden.split("**Repo signals**:")[1].split("\n\n")[0].split())
                declared = re.sub(r"\bno `[^`]+`", "", signals)   # "no `cmd/`" declares absence

                def listed(introduction):
                    m = re.search(re.escape(introduction) + r" `([^`]+)`", declared)
                    return set(m.group(1).split()) if m else set()

                self.assertEqual(
                    listed("`Makefile` targets"),
                    set(re.findall(r"(?m)^([\w-]+):", files.get("Makefile", ""))))
                self.assertEqual(
                    listed("`.env.example` with"),
                    {line.rstrip("=") for line in files.get(".env.example", "").splitlines()})

                paths, words = [], []
                for token in re.findall(r"`([^`]+)`", declared):
                    if re.fullmatch(r"(?!/)\S*[./]\S*|Makefile|Dockerfile|LICENSE", token):
                        head, brace, tail = token.partition("{")
                        choices, _, rest = tail.partition("}")
                        paths += [head + c + rest for c in choices.split(",")] if brace else [token]
                    else:
                        words += token.split()

                def covers(path, file):
                    return (file == path or file.endswith("/" + path)
                            or (path.endswith("/") and file.startswith(path)))

                self.assertEqual([], [p for p in paths if not any(covers(p, f) for f in files)],
                                 "declared, but not in the fixture")
                self.assertEqual([], [f for f in files if not any(covers(p, f) for p in paths)],
                                 "in the fixture, but not declared")
                text = "\n".join(files.values())
                self.assertEqual([], [w for w in words if w.rstrip("*") not in text],
                                 "declared, but found in no fixture file")
                for pattern, file, line in ((r"\(Go ([\d.]+)", "go.mod", "\ngo {}\n"),
                                            (r"`LICENSE` \((\w+)", "LICENSE", "{} License")):
                    m = re.search(pattern, declared)
                    if m:
                        self.assertIn(line.format(m.group(1)), files[file])

    def test_golden_examples_are_grader_clean(self):
        for name in ("service", "library", "cli", "monorepo", "lightweight"):
            with self.subTest(golden=name):
                manifest, findings = self._case(name)
                self.assertEqual(
                    [], [str(f) for f in findings],
                    f"{manifest['golden_file']} would be rejected by the grader the "
                    f"skill checks output with",
                )

    def _card(self, name):
        manifest = json.loads((self.REPOS / f"{name}.json").read_text())
        readme = self.extract_readme(
            (self.GOLDEN_DIR / manifest["golden_file"]).read_text())
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for rel, content in manifest["files"].items():
                target = repo / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            facts = lint_readme.scan_repo(repo, project_type=manifest["project_type"])
            return manifest, lint_readme.scorecard(readme, facts)

    def test_golden_examples_pass_their_own_scorecard(self):
        """The gap that let a real contradiction hide: this class ran the linter, which
        never computed the Standard tier. Graded against the flat six-item list, the
        skill's own golden Library example lost S2 (no Structure), S3 (must not invent
        Configuration) and S4 (no linter in that repo) and scored 3/6 — below the bar the
        skill grades output with."""
        for name in ("service", "library", "cli", "monorepo", "lightweight"):
            with self.subTest(golden=name):
                manifest, card = self._card(name)
                self.assertEqual(
                    "PASS", card["machine_result"],
                    f"{manifest['golden_file']} fails the skill's own scorecard: "
                    f"{card['summary']}\n  standard={card['standard']}",
                )
                self.assertEqual(
                    "PENDING_HUMAN_REVIEW", card["final_result"],
                    "C4 is Critical and is never machine-scored, so even a clean run "
                    "is not a finished PASS",
                )

    def test_library_scorecard_excludes_structure_and_config(self):
        """Pin the applicability itself, not just the aggregate — a future edit making
        S2/S3 universal again must fail here, loudly."""
        _, card = self._card("library")
        self.assertEqual("N/A", card["standard"]["S2"])
        self.assertEqual("N/A", card["standard"]["S3"])
        self.assertEqual("UNCHECKED", card["standard"]["S6"])

    def test_library_example_imports_a_package_of_its_repo(self):
        """The example imported the module root, which holds no Go file."""
        manifest = json.loads((self.REPOS / "library.json").read_text())
        readme = self.extract_readme((self.GOLDEN_DIR / manifest["golden_file"]).read_text())
        module = re.search(r"(?m)^module (\S+)", manifest["files"]["go.mod"]).group(1)
        packages = {module + "/" * (d != ".") + d.strip(".") for d in
                    (Path(f).parent.as_posix() for f in manifest["files"] if f.endswith(".go"))}
        cited = re.findall(r'(?m)^import "([^"]+)"', readme) + re.findall(r"\(https://pkg\.go\.dev/([^)]+)\)", readme)
        self.assertEqual(2, len(cited), cited)
        self.assertEqual([], [path for path in cited if path not in packages])

    def test_golden_repo_signals_are_not_vacuous(self):
        """A fixture that omitted the files the README cites would make the check
        pass by having nothing to contradict."""
        for name in ("service", "library", "cli", "monorepo", "lightweight"):
            with self.subTest(golden=name):
                manifest = json.loads((self.REPOS / f"{name}.json").read_text())
                self.assertGreaterEqual(len(manifest["files"]), 4)


# ── 4. Live model eval ──────────────────────────────────────────
# The stdout-only live layer (README_GEN_EVAL_CMD, run_live_eval.sh) was replaced on
# 2026-12-15 by scripts/model_eval.py, an A/B with a baseline arm, an installed skill the
# arm cannot use to reach these fixtures' answer READMEs, and a transcript-verified
# treatment. Its tests are in test_model_eval.py.


if __name__ == "__main__":
    unittest.main()
