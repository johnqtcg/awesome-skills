"""Behavioral tests for scripts/discover_ci_needs.sh against real fixture repos.

The script is a probe: most probes are EXPECTED to find nothing. These tests
exist because the original version used `set -euo pipefail` and died mid-run
on any repo whose Makefile lacked ci targets or that had no scripts/
directory — emitting truncated TSV that a caller could mistake for a
complete discovery. Every scenario asserts exit code 0 AND output content.
"""

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "discover_ci_needs.sh"


def run_discovery(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), str(repo)],
        capture_output=True,
        text=True,
        timeout=30,
    )


def tsv_rows(proc: subprocess.CompletedProcess) -> list[tuple[str, ...]]:
    return [tuple(line.split("\t")) for line in proc.stdout.splitlines() if line]


def declared_categories() -> set[str]:
    """The category list in the script's header, the only place that spells it out."""
    header = re.search(r"^# Categories: (.+?)\n#\n", SCRIPT.read_text(), re.M | re.S)
    return set(re.findall(r"[a-z][a-z-]*", header.group(1)))


class DiscoverScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    # --- regression: the three repo shapes that killed the set -e version ---

    def test_makefile_without_ci_targets_survives(self) -> None:
        """A Makefile with no `ci` target must not abort the probe — and its targets
        are still reported. This test used to assert the opposite ("must yield no
        makefile-target rows"), which pinned the blind spot: `make build` / `make test`
        are exactly what a workflow delegates to when there is no `ci` target."""
        (self.repo / "Makefile").write_text("build:\n\techo hi\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn(("makefile-target", "build", "Makefile"), tsv_rows(proc))

    def test_repo_without_scripts_dir_runs_all_probes(self) -> None:
        (self.repo / "Makefile").write_text("ci:\n\techo ok\ndocker-build:\n\techo d\n")
        (self.repo / "go.mod").write_text("module x\n\ngo 1.22\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        categories = {r[0] for r in rows}
        # Probes AFTER the scripts/ probe must still have run (the original
        # bug truncated output here).
        self.assertIn(("makefile-target", "ci", "Makefile"), rows)
        self.assertIn(("shape", "single-root-module", "go.mod"), rows)
        self.assertIn("config", categories, "go-version probe must run")

    def test_gomod_only_repo_reports_shape(self) -> None:
        (self.repo / "go.mod").write_text("module y\n\ngo 1.22\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "single-root-module", "go.mod"), rows)
        self.assertIn(("config", "go-version", "go.mod (1.22)"), rows)

    def test_empty_repo_emits_only_the_completion_marker(self) -> None:
        """An empty repo must be distinguishable from a crash on line 1.

        The old contract was `stdout == ""`, which is exactly the fail-silent
        shape: "nothing found" and "died before producing anything" were
        byte-identical, and a caller had no positive signal that the probe ran
        at all. The script now always terminates with
        `meta<TAB>probe-complete<TAB>ok`, so absence of that line means a
        partial run."""
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertEqual([("meta", "probe-complete", "ok")], rows)

    def test_every_successful_run_ends_with_the_completion_marker(self) -> None:
        (self.repo / "go.mod").write_text("module x\n\ngo 1.23\n")
        (self.repo / "Makefile").write_text("ci:\n\techo ok\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        lines = [line for line in proc.stdout.splitlines() if line]
        self.assertEqual("meta\tprobe-complete\tok", lines[-1],
                         "completion marker must be the LAST line, or a truncated "
                         "run cannot be told from a complete one")

    # --- shape-detection accuracy (probe must not over-classify) ---

    def test_git_internals_are_never_cited_as_the_entrypoint(self) -> None:
        """`.git/` is in the prune list; the package-main probe once had its own
        hand-written copy that omitted it, so a blob checked out under `.git/`
        was reported as the application entrypoint."""
        (self.repo / "go.mod").write_text("module lib\n\ngo 1.23\n")
        stray = self.repo / ".git" / "x"
        stray.mkdir(parents=True)
        (stray / "leftover.go").write_text("package main\n\nfunc main() {}\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "likely-library-or-unknown", "no package main found"), rows)
        for row in rows:
            self.assertNotIn(".git", row[2], f"pruned tree cited as evidence: {row}")

    def test_apostrophe_in_a_path_does_not_zero_the_tool_probe(self) -> None:
        """BSD xargs treats `'` as a quote character. One such directory
        ANYWHERE aborted the whole tool probe with "unterminated quote" — the
        clean root Makefile's tools were lost too, with exit 0 and (stderr
        being discarded) no diagnostic at all."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.23\n")
        (self.repo / "Makefile").write_text("ci:\n\tfieldalignment ./...\n")
        odd = self.repo / "john's dir"
        odd.mkdir()
        (odd / "Makefile").write_text("ci:\n\tnilaway ./...\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("tool", "fieldalignment", "repo-scan"), rows)
        self.assertIn(("tool", "nilaway", "repo-scan"), rows)

    def test_unreadable_directory_does_not_produce_a_confident_verdict(self) -> None:
        """A permission-denied path is not evidence of absence.

        Every probe discarded stderr, so unreadable and absent were
        indistinguishable: an unreadable `cmd/` flipped the shape from
        `likely-application` to `likely-library-or-unknown` — a confidently
        WRONG answer feeding Gate 1, not an under-report."""
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n")
        cmd = self.repo / "cmd" / "app"
        cmd.mkdir(parents=True)
        (cmd / "main.go").write_text("package main\n\nfunc main() {}\n")

        rows = tsv_rows(run_discovery(self.repo))
        self.assertIn(("shape", "likely-application", "cmd/app/main.go"), rows)

        (self.repo / "cmd").chmod(0o000)
        self.addCleanup(lambda: (self.repo / "cmd").chmod(0o755))
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        shapes = {r[1] for r in rows if r[0] == "shape"}
        self.assertNotIn("likely-library-or-unknown", shapes,
                         "an unreadable tree must not yield a confident library verdict")
        self.assertIn("undetermined", shapes)
        self.assertTrue(any(r[:2] == ("meta", "partial-scan") for r in rows),
                        "a degraded scan must say so")

    def test_empty_and_dash_arguments_are_rejected(self) -> None:
        """`${1:-.}` treated "" as unset and scanned the CWD, producing a full,
        plausible report of the wrong repository. `-` reached bash's `cd -`
        (which `--` does not prevent) and scanned $OLDPWD."""
        for bad in ("", "-"):
            proc = subprocess.run(["bash", str(SCRIPT), bad],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(2, proc.returncode, f"{bad!r} was accepted as a root")
            self.assertEqual("", proc.stdout, f"{bad!r} produced a report")

    def test_gnumakefile_targets_are_found(self) -> None:
        """GNU make prefers GNUmakefile over Makefile; `-name Makefile` is an
        exact match and does not case-fold even on a case-insensitive volume,
        so such a repo reported zero targets."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.23\n")
        (self.repo / "GNUmakefile").write_text("ci:\n\tgosec ./...\n")
        rows = tsv_rows(run_discovery(self.repo))
        self.assertIn(("makefile-target", "ci", "GNUmakefile"), rows)
        self.assertIn(("tool", "gosec", "repo-scan"), rows)

    def test_ci_lane_targets_are_found(self) -> None:
        """The lanes call `test-api-integration`, `fuzz` and `vuln` — names
        outside the old `ci|ci-*|docker-build` filter, so discovery reported a
        repo that has them as having no integration/fuzz/vuln entrypoint."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.23\n")
        (self.repo / "Makefile").write_text(
            "test-api-integration:\n\t@true\nfuzz:\n\t@true\nvuln:\n\t@true\nlint:\n\t@true\n")
        rows = tsv_rows(run_discovery(self.repo))
        for target in ("test-api-integration", "fuzz", "vuln", "lint"):
            self.assertIn(("makefile-target", target, "Makefile"), rows)

    def test_every_entrypoint_the_rules_depend_on_is_reported(self) -> None:
        """SKILL.md says CI calls `make install-tools` when it exists and prefers Make
        targets over inline steps. The probe reported only an allow-list of CI lane
        names, so a Makefile with install-tools/test/lint/build/test-integration/e2e
        produced no makefile-target row at all."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.26\n")
        (self.repo / "Makefile").write_text(
            "install-tools:\n\tgo install x@v1\ntest:\n\tgo test ./...\nlint:\n\t@true\n"
            "build:\n\tgo build ./...\ntest-integration:\n\t@true\ne2e:\n\t@true\n")
        rows = tsv_rows(run_discovery(self.repo))
        for target in ("install-tools", "test", "lint", "build", "test-integration", "e2e"):
            with self.subTest(target=target):
                self.assertIn(("makefile-target", target, "Makefile"), rows)

    def test_non_targets_are_not_reported_as_targets(self) -> None:
        (self.repo / "Makefile").write_text(
            ".PHONY: ci test\n"
            "VERSION := 1.0\nGOFLAGS ?= -mod=readonly\nexport CGO_ENABLED:=0\n"
            "%.out: %.in\n\tcp $< $@\n"
            "$(BIN): main.go\n\tgo build\n"
            "build test: deps\n\techo \"a: b\"\n"
            "ci:: lint\n\t@true\n"
            "deps: GOFLAGS = -x\n"
            "POSIX ::= 1\nIMMEDIATE :::= 2\n")
        rows = tsv_rows(run_discovery(self.repo))
        targets = [r[1] for r in rows if r[0] == "makefile-target"]
        self.assertEqual(["build", "test", "ci", "deps"], targets)

    def test_build_tagged_tests_are_reported(self) -> None:
        """Integration and e2e tests usually sit beside their package behind a build
        tag, not under tests/integration. The probe saw only the directory layout."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.26\n")
        files = {
            "store/a_integration_test.go": "//go:build integration && !race\n\npackage store\n",
            "store/b_integration_test.go": "//go:build integration\n\npackage store\n",
            "app/e2e_test.go": "// Copyright\n\n// +build e2e\n\npackage app\n",
            "app/linux_test.go": "//go:build linux && amd64 && go1.22\n\npackage app\n",
            "app/body_test.go": "package app\n\n//go:build fake\n",
            "app/gen.go": "//go:build tools\n\npackage app\n",
            "vendor/x/v_test.go": "//go:build vendored\n\npackage x\n",
        }
        for rel, body in files.items():
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
        rows = [r for r in tsv_rows(run_discovery(self.repo)) if r[1].startswith("build-tag:")]
        self.assertEqual(
            [("test-type", "build-tag:e2e", "app/e2e_test.go"),
             ("test-type", "build-tag:integration", "store/a_integration_test.go")],
            sorted(rows))

    def test_mutable_installer_references_are_reported(self) -> None:
        """CI calls `make install-tools`, so a moving URL in that recipe is what CI
        runs, whatever the workflow pins. go-makefile-writer's golden Makefiles
        fetched golangci-lint's `HEAD/install.sh` and nothing reported it."""
        (self.repo / "Makefile").write_text(
            "# never curl https://raw.githubusercontent.com/o/r/HEAD/install.sh\n"
            "install-tools:\n"
            "\tcurl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/HEAD/install.sh -o \"$$s\"\n"
            "\tcurl -sSfL \"https://raw.githubusercontent.com/golangci/golangci-lint/$(V)/install.sh\" -o s\n"
            "\tgo install golang.org/x/vuln/cmd/govulncheck@latest\n"
            "\tgo install golang.org/x/vuln/cmd/govulncheck@latest\n"
            "\tcurl -L 'https://github.com/acme/t/raw/main/get.sh' -o g\n"
            "\tcurl -L https://github.com/acme/t/releases/latest/download/t.tgz | tar xz\n"
            "\tgo install golang.org/x/tools/cmd/goimports@v0.53.0\n")
        (self.repo / "build").mkdir()
        (self.repo / "build" / "tools.mk").write_text(
            "x:\n\tcurl https://raw.githubusercontent.com/a/b/master/i.sh -o i\n")
        (self.repo / "vendor" / "x").mkdir(parents=True)
        (self.repo / "vendor" / "x" / "Makefile").write_text("y:\n\tgo install a/b@latest\n")
        rows = [r for r in tsv_rows(run_discovery(self.repo)) if r[0] == "install-risk"]
        self.assertEqual(
            [("install-risk", "github.com/acme/t/raw/main/get.sh", "Makefile"),
             ("install-risk", "github.com/acme/t/releases/latest/download/t.tgz", "Makefile"),
             ("install-risk", "golang.org/x/vuln/cmd/govulncheck@latest", "Makefile"),
             ("install-risk", "raw.githubusercontent.com/a/b/master/i.sh", "build/tools.mk"),
             ("install-risk", "raw.githubusercontent.com/golangci/golangci-lint/HEAD/install.sh",
              "Makefile")],
            sorted(rows))

    def test_negated_build_tags_are_not_reported(self) -> None:
        """`//go:build !integration` marks the unit tests that must NOT run in the
        integration lane. The probe used to split on `!` and report it as
        `build-tag:integration`, which sends the skill off to add an integration
        job that runs no tagged test at all."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.26\n")
        files = {
            "a/unit_test.go": "//go:build !integration\n\npackage a\n",
            "a/group_test.go": "//go:build !(e2e || smoke) && linux\n\npackage a\n",
            "a/spaced_test.go": "//go:build ! nightly\n\npackage a\n",
            "a/old_test.go": "// +build !slow,fast\n\npackage a\n",
            "a/double_test.go": "//go:build !!chaos\n\npackage a\n",
            "a/mixed_test.go": "//go:build (load && !race) || !soak\n\npackage a\n",
        }
        for rel, body in files.items():
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
        rows = [r for r in tsv_rows(run_discovery(self.repo)) if r[1].startswith("build-tag:")]
        self.assertEqual(
            [("test-type", "build-tag:chaos", "a/double_test.go"),
             ("test-type", "build-tag:fast", "a/old_test.go"),
             ("test-type", "build-tag:load", "a/mixed_test.go")],
            sorted(rows))

    def test_a_tag_negated_in_one_file_and_required_in_another_is_reported(self) -> None:
        """The usual pair: unit tests say `!integration`, the integration tests say
        `integration`. The positive file is the one cited."""
        (self.repo / "go.mod").write_text("module x\n\ngo 1.26\n")
        (self.repo / "a").mkdir()
        (self.repo / "a" / "a_test.go").write_text("//go:build !integration\n\npackage a\n")
        (self.repo / "a" / "b_test.go").write_text("//go:build integration\n\npackage a\n")
        rows = [r for r in tsv_rows(run_discovery(self.repo)) if r[1].startswith("build-tag:")]
        self.assertEqual([("test-type", "build-tag:integration", "a/b_test.go")], rows)

    def test_vendored_go_mod_does_not_trigger_multi_module(self) -> None:
        """A vendored dependency's go.mod must not read as a nested module."""
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n")
        vendor = self.repo / "vendor" / "github.com" / "x" / "y"
        vendor.mkdir(parents=True)
        (vendor / "go.mod").write_text("module y\n\ngo 1.20\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "single-root-module", "go.mod"), rows)
        self.assertNotIn(("shape", "multi-module", "find go.mod"), rows)
        # the vendored go.mod must not appear as a discovered module version
        self.assertFalse(
            any(r[0] == "config" and r[1] == "go-version" and "vendor/" in r[2] for r in rows),
            "vendored go.mod leaked into go-version discovery",
        )

    def test_dependency_trees_leak_into_no_probe(self) -> None:
        """Pruning must apply to EVERY probe, not just the go.mod one.

        Regression: pruning was added to the module probe only, so a repo with
        `vendor/` reported its dependencies' `ci:` targets and their
        `test/integration` directories as first-party CI needs — feeding the
        Local Parity Gate targets the repo cannot actually run.
        """
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n")
        (self.repo / "Makefile").write_text("ci:\n\techo real\n")

        dep = self.repo / "vendor" / "github.com" / "dep"
        (dep / "test" / "integration").mkdir(parents=True)
        (dep / "Makefile").write_text("ci:\n\techo VENDORED\nci-deploy:\n\techo x\n")
        nm = self.repo / "node_modules" / "pkg"
        nm.mkdir(parents=True)
        (nm / "Makefile").write_text("docker-build:\n\techo NODEMODULES\n")
        (nm / "Dockerfile").write_text("FROM scratch\n")

        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)

        self.assertIn(("makefile-target", "ci", "Makefile"), rows)
        for row in rows:
            for field in row:
                self.assertNotIn("vendor/", field, f"vendored tree leaked: {row}")
                self.assertNotIn("node_modules/", field, f"dependency tree leaked: {row}")
        self.assertFalse(
            any(r[0] == "makefile-target" and r[1] == "ci-deploy" for r in rows),
            "a vendored Makefile target was reported as a first-party CI target",
        )

    def test_monorepo_dockerfiles_below_depth_two_are_found(self) -> None:
        """`services/<app>/Dockerfile` and `cmd/<app>/Dockerfile` are the
        canonical monorepo layout this skill documents. A -maxdepth 2 probe
        reported ZERO containers for them, so the docker-build job was silently
        dropped for exactly the shape the skill emphasises.
        """
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n")
        for sub in ("services/api", "cmd/gateway", "deployments/docker/worker"):
            (self.repo / sub).mkdir(parents=True)
            (self.repo / sub / "Dockerfile").write_text("FROM scratch\n")

        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        found = {r[1] for r in tsv_rows(proc) if r[0] == "container"}
        self.assertEqual(
            {
                "services/api/Dockerfile",
                "cmd/gateway/Dockerfile",
                "deployments/docker/worker/Dockerfile",
            },
            found,
        )

    def test_go_workspace_detected(self) -> None:
        (self.repo / "go.work").write_text("go 1.23\n\nuse (\n  .\n  ./svc/api\n)\n")
        (self.repo / "go.mod").write_text("module root\n\ngo 1.23\n")
        api = self.repo / "svc" / "api"
        api.mkdir(parents=True)
        (api / "go.mod").write_text("module root/api\n\ngo 1.23\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "go-workspace", "go.work"), rows)
        self.assertIn(("shape", "multi-module", "find go.mod"), rows)

    def test_toolchain_directive_detected(self) -> None:
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n\ntoolchain go1.23.4\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertIn(("config", "toolchain", "go.mod (go1.23.4)"), rows)

    def test_application_heuristic_flags_package_main(self) -> None:
        (self.repo / "go.mod").write_text("module app\n\ngo 1.23\n")
        (self.repo / "main.go").write_text("package main\n\nfunc main() {}\n")
        proc = run_discovery(self.repo)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "likely-application", "main.go"), rows)

    def test_library_heuristic_when_no_package_main(self) -> None:
        (self.repo / "go.mod").write_text("module lib\n\ngo 1.23\n")
        (self.repo / "lib.go").write_text("package lib\n\nfunc F() {}\n")
        proc = run_discovery(self.repo)
        rows = tsv_rows(proc)
        self.assertIn(("shape", "likely-library-or-unknown", "no package main found"), rows)

    # --- full-featured repo: every probe category fires ---

    def test_rich_repo_fires_all_categories(self) -> None:
        (self.repo / "scripts").mkdir()
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / "tests" / "integration").mkdir(parents=True)
        (self.repo / "tests" / "e2e").mkdir(parents=True)
        (self.repo / "svc" / "api").mkdir(parents=True)
        (self.repo / "Makefile").write_text(
            "ci:\n\techo ok\nci-e2e:\n\techo e\ndocker-build:\n\techo d\nlint:\n\tgolangci-lint run\n"
            "install-tools:\n\tgo install golang.org/x/vuln/cmd/govulncheck@latest\n"
        )
        (self.repo / "go.mod").write_text("module rich\n\ngo 1.22\n")
        (self.repo / "svc" / "api" / "go.mod").write_text("module rich/api\n\ngo 1.23\n")
        (self.repo / "scripts" / "sec.sh").write_text("gosec ./...\n")
        (self.repo / "Dockerfile").write_text("FROM scratch\n")
        (self.repo / ".golangci.yml").write_text("run: {}\n")
        (self.repo / ".github" / "workflows" / "old.yml").write_text("name: old\n")

        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode, proc.stderr)
        rows = tsv_rows(proc)
        self.assertEqual(declared_categories(), {r[0] for r in rows})
        self.assertIn(("makefile-target", "ci-e2e", "Makefile"), rows)
        self.assertIn(("repo-task", "script", "scripts/sec.sh"), rows)
        self.assertIn(("test-type", "e2e", "tests/e2e"), rows)
        self.assertIn(("shape", "multi-module", "find go.mod"), rows)
        self.assertIn(("config", "go-version", "svc/api/go.mod (1.23)"), rows)
        self.assertIn(("tool", "gosec", "repo-scan"), rows)
        self.assertIn(("tool", "golangci-lint", "repo-scan"), rows)
        self.assertIn(("workflow", "old.yml", ".github/workflows/old.yml"), rows)

    # --- output contract ---

    def test_every_output_row_has_three_tsv_fields(self) -> None:
        (self.repo / "Makefile").write_text("ci:\n\techo ok\n")
        (self.repo / "go.mod").write_text("module x\n\ngo 1.22\n")
        proc = run_discovery(self.repo)
        self.assertEqual(0, proc.returncode)
        for row in tsv_rows(proc):
            self.assertEqual(3, len(row), f"row is not 3-field TSV: {row}")

    def test_bad_root_exits_two(self) -> None:
        proc = run_discovery(self.repo / "does-not-exist")
        self.assertEqual(2, proc.returncode)
        self.assertEqual("", proc.stdout)


if __name__ == "__main__":
    unittest.main()